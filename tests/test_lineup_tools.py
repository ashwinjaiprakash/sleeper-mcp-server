from unittest.mock import AsyncMock, MagicMock

import pytest

from sleeper_mcp_server.providers.normalized import (
    NormLeague,
    NormPlayer,
    NormProjection,
    NormScoring,
    NormTeam,
)
from sleeper_mcp_server.tools.lineup_tools import LineupTools

SLOTS = ["QB", "RB", "WR", "FLEX", "BN", "BN"]


def _player(uid, name, pos, team="SF", injury=None, bye=None):
    return NormPlayer(
        uid=uid,
        platform="sleeper",
        platform_player_id=uid.split(":")[1],
        name=name,
        position=pos,
        positions=frozenset({pos}),
        nfl_team=team,
        injury_status=injury,
        bye_week=bye,
    )


def _proj(uid, points, on_bye=False, stats=None):
    return NormProjection(
        uid=uid, week=1, points=points, on_bye=on_bye, stats=stats or {}, opponent="SEA"
    )


def _league(starters, bench, slots=None):
    team = NormTeam(team_id="1", display_name="My Team", starters=starters, bench=bench)
    return NormLeague(
        platform="sleeper",
        league_id="L1",
        name="Test League",
        season="2026",
        num_teams=12,
        roster_slots=slots or SLOTS,
        scoring=NormScoring(
            stat_weights={"rec": 0.5, "rush_yd": 0.1}, format="half_ppr"
        ),
        teams=[team],
    )


def _tools(league, projections):
    provider = MagicMock()
    provider.get_league = AsyncMock(return_value=league)
    provider.get_projections = AsyncMock(return_value=projections)
    cache = MagicMock()
    cache.get.return_value = None
    return LineupTools({"sleeper": provider}, cache)


@pytest.mark.asyncio
async def test_recommends_swapping_in_a_better_bench_player():
    starters = [
        _player("sleeper:1", "Starter QB", "QB"),
        _player("sleeper:2", "Weak RB", "RB"),
        _player("sleeper:3", "Starter WR", "WR"),
        _player("sleeper:4", "Weak Flex", "WR"),
    ]
    bench = [_player("sleeper:5", "Strong RB", "RB")]
    projections = {
        "sleeper:1": _proj("sleeper:1", 20.0),
        "sleeper:2": _proj("sleeper:2", 5.0),
        "sleeper:3": _proj("sleeper:3", 14.0),
        "sleeper:4": _proj("sleeper:4", 6.0),
        "sleeper:5": _proj("sleeper:5", 18.0),
    }
    out = await _tools(_league(starters, bench), projections).optimize_lineup(
        "L1", "1", "2026", 1
    )

    assert out["delta"] > 0
    started = {c["player"]["name"] for c in out["changes"]}
    assert "Strong RB" in started


@pytest.mark.asyncio
async def test_no_change_when_the_lineup_is_already_optimal():
    starters = [
        _player("sleeper:1", "QB", "QB"),
        _player("sleeper:2", "RB", "RB"),
        _player("sleeper:3", "WR", "WR"),
        _player("sleeper:4", "Flex", "WR"),
    ]
    bench = [_player("sleeper:5", "Scrub", "RB")]
    projections = {
        "sleeper:1": _proj("sleeper:1", 20.0),
        "sleeper:2": _proj("sleeper:2", 15.0),
        "sleeper:3": _proj("sleeper:3", 14.0),
        "sleeper:4": _proj("sleeper:4", 12.0),
        "sleeper:5": _proj("sleeper:5", 1.0),
    }
    out = await _tools(_league(starters, bench), projections).optimize_lineup(
        "L1", "1", "2026", 1
    )

    assert out["changes"] == []
    assert out["delta"] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_a_player_with_no_projection_is_flagged_not_zeroed():
    """A silent zero would produce a confidently wrong benching."""
    starters = [_player("sleeper:1", "QB", "QB")]
    bench = [_player("sleeper:9", "Unknown Rookie", "RB")]
    projections = {"sleeper:1": _proj("sleeper:1", 20.0)}

    out = await _tools(
        _league(starters, bench, ["QB", "BN"]), projections
    ).optimize_lineup("L1", "1", "2026", 1)

    flags = {f["kind"]: f for f in out["flags"]}
    assert flags["no_projection"]["name"] == "Unknown Rookie"
    assert "sleeper:9" not in str(out["optimal_lineup"])


@pytest.mark.asyncio
async def test_bye_week_players_are_excluded_and_flagged():
    starters = [_player("sleeper:1", "Bye QB", "QB", bye=1)]
    bench = [_player("sleeper:2", "Playing QB", "QB")]
    projections = {
        "sleeper:1": _proj("sleeper:1", 25.0, on_bye=True),
        "sleeper:2": _proj("sleeper:2", 12.0),
    }
    out = await _tools(
        _league(starters, bench, ["QB", "BN"]), projections
    ).optimize_lineup("L1", "1", "2026", 1)

    assert any(f["kind"] == "bye" for f in out["flags"])
    # The lower projection starts, because the higher one cannot play.
    assert out["optimal_lineup"]["slots"][0]["name"] == "Playing QB"


@pytest.mark.asyncio
async def test_players_listed_out_are_excluded():
    starters = [_player("sleeper:1", "Hurt QB", "QB", injury="Out")]
    bench = [_player("sleeper:2", "Healthy QB", "QB")]
    projections = {
        "sleeper:1": _proj("sleeper:1", 30.0),
        "sleeper:2": _proj("sleeper:2", 10.0),
    }
    out = await _tools(
        _league(starters, bench, ["QB", "BN"]), projections
    ).optimize_lineup("L1", "1", "2026", 1)

    assert out["optimal_lineup"]["slots"][0]["name"] == "Healthy QB"
    assert any(f["kind"] == "injury" and f["status"] == "Out" for f in out["flags"])


@pytest.mark.asyncio
async def test_questionable_is_included_by_default_and_excludable():
    starters = [_player("sleeper:1", "Q QB", "QB", injury="Questionable")]
    bench = [_player("sleeper:2", "Backup QB", "QB")]
    projections = {
        "sleeper:1": _proj("sleeper:1", 30.0),
        "sleeper:2": _proj("sleeper:2", 10.0),
    }
    league = _league(starters, bench, ["QB", "BN"])

    included = await _tools(league, projections).optimize_lineup("L1", "1", "2026", 1)
    excluded = await _tools(league, projections).optimize_lineup(
        "L1", "1", "2026", 1, include_questionable=False
    )

    assert included["optimal_lineup"]["slots"][0]["name"] == "Q QB"
    assert excluded["optimal_lineup"]["slots"][0]["name"] == "Backup QB"


@pytest.mark.asyncio
async def test_changes_show_who_they_displace_and_why():
    starters = [_player("sleeper:2", "Weak RB", "RB")]
    bench = [_player("sleeper:5", "Strong RB", "RB")]
    projections = {
        "sleeper:2": _proj("sleeper:2", 4.0, stats={"rush_yd": 40.0}),
        "sleeper:5": _proj("sleeper:5", 18.0, stats={"rush_yd": 180.0}),
    }
    out = await _tools(
        _league(starters, bench, ["RB", "BN"]), projections
    ).optimize_lineup("L1", "1", "2026", 1)

    change = out["changes"][0]
    assert change["over"]["name"] == "Weak RB"
    assert change["projected_points"] == pytest.approx(18.0)
    assert change["why"][0]["stat"] == "rush_yd"


@pytest.mark.asyncio
async def test_unknown_team_lists_the_valid_ids():
    out = await _tools(_league([], []), {}).optimize_lineup("L1", "99", "2026", 1)
    assert "not found" in out["error"]
    assert "1" in out["suggestions"][1]


@pytest.mark.asyncio
async def test_espn_without_credentials_degrades_gracefully():
    out = await _tools(_league([], []), {}).optimize_lineup(
        "L1", "1", "2026", 1, platform="espn"
    )
    assert "ESPN is not configured" in out["error"]
    assert any("ESPN_S2" in s for s in out["suggestions"])
