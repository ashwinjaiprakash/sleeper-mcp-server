from unittest.mock import AsyncMock, MagicMock

import pytest

from sleeper_mcp_server.providers.normalized import (
    NormLeague,
    NormPlayer,
    NormProjection,
    NormScoring,
    NormTeam,
)
from sleeper_mcp_server.tools.intel_tools import IntelTools

SLOTS = ["QB", "RB", "WR", "TE", "BN", "BN"]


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


def _team(team_id, players, starters=None, wins=0, losses=0):
    starters = starters if starters is not None else players
    bench = [p for p in players if p not in starters]
    return NormTeam(
        team_id=team_id,
        display_name=f"Team {team_id}",
        owner_name=f"owner{team_id}",
        starters=starters,
        bench=bench,
        wins=wins,
        losses=losses,
    )


def _league(teams):
    return NormLeague(
        platform="sleeper",
        league_id="L1",
        name="Test League",
        season="2026",
        num_teams=len(teams),
        roster_slots=SLOTS,
        scoring=NormScoring(stat_weights={"rec": 0.5}, format="half_ppr"),
        teams=teams,
    )


def _tools(league, projections):
    provider = MagicMock()
    provider.get_league = AsyncMock(return_value=league)
    provider.get_projections = AsyncMock(return_value=projections)
    cache = MagicMock()
    cache.get.return_value = None
    return IntelTools({"sleeper": provider}, cache)


def _two_team_league():
    """Team 1 is deep at RB and weak at WR; team 2 is the reverse.

    Each strong position carries a real second startable body -- a single
    player is not a surplus you could trade from, and the tool says so.
    """
    t1 = [
        _player("sleeper:1", "Good RB", "RB"),
        _player("sleeper:5", "Good RB2", "RB"),
        _player("sleeper:2", "Bad WR", "WR"),
    ]
    t2 = [
        _player("sleeper:3", "Bad RB", "RB"),
        _player("sleeper:4", "Good WR", "WR"),
        _player("sleeper:6", "Good WR2", "WR"),
    ]
    points = {"1": 25.0, "5": 20.0, "2": 4.0, "3": 5.0, "4": 22.0, "6": 18.0}
    projections = {
        f"sleeper:{pid}": NormProjection(uid=f"sleeper:{pid}", week=1, points=pts)
        for pid, pts in points.items()
    }
    return _league([_team("1", t1), _team("2", t2)]), projections


@pytest.mark.asyncio
async def test_positional_strength_uses_league_scoring_and_ranks_within_league():
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league("L1", "2026", 1)

    by_id = {t["team_id"]: t for t in out["teams"]}
    assert by_id["1"]["positional_strength"]["RB"]["rank"] == 1
    assert by_id["2"]["positional_strength"]["RB"]["rank"] == 2
    assert by_id["1"]["positional_strength"]["WR"]["rank"] == 2
    assert out["scoring"] == "league_settings (half_ppr)"


@pytest.mark.asyncio
async def test_weaknesses_and_surpluses_carry_their_operands():
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league("L1", "2026", 1)
    team1 = next(t for t in out["teams"] if t["team_id"] == "1")

    weakness = next(w for w in team1["weaknesses"] if w["position"] == "WR")
    assert weakness["gap_to_median"] < 0
    assert "starter_points" in weakness
    assert "rank" in weakness


@pytest.mark.asyncio
async def test_no_team_grade_or_trade_value_is_emitted():
    """The 79a6362 guard, asserted on the payload itself."""
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league(
        "L1", "2026", 1, focus_team_id="1"
    )

    blob = str(out).lower()
    for banned in ("trade_value", "team_grade", "overall_score", "confidence"):
        assert banned not in blob


@pytest.mark.asyncio
async def test_trade_fits_match_surplus_to_need_with_evidence():
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league(
        "L1", "2026", 1, focus_team_id="1"
    )

    fits = out["trade_fits"]
    assert len(fits) == 1
    assert fits[0]["partner_team_id"] == "2"
    assert fits[0]["they_need"] == ["RB"]
    assert fits[0]["you_need"] == ["WR"]
    assert fits[0]["evidence"]["their_rank_at_your_surplus"]["RB"] == 2


@pytest.mark.asyncio
async def test_trade_fits_absent_without_a_focus_team():
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league("L1", "2026", 1)
    assert "trade_fits" not in out


@pytest.mark.asyncio
async def test_bye_exposure_counts_only_starters_and_only_future_weeks():
    players = [
        _player("sleeper:1", "Bye RB", "RB", bye=9),
        _player("sleeper:2", "Bye WR", "WR", bye=9),
        _player("sleeper:3", "Past Bye", "TE", bye=2),
    ]
    bench = [_player("sleeper:4", "Bench Bye", "RB", bye=9)]
    team = _team("1", players + bench, starters=players)
    projections = {
        f"sleeper:{i}": NormProjection(uid=f"sleeper:{i}", week=5, points=10.0)
        for i in range(1, 5)
    }
    out = await _tools(_league([team]), projections).scout_league("L1", "2026", 5)

    exposure = {e["week"]: e for e in out["teams"][0]["bye_exposure"]}
    assert 2 not in exposure  # already passed
    assert exposure[9]["starters_on_bye"] == 2  # bench player not counted
    assert exposure[9]["positions"] == ["RB", "WR"]


@pytest.mark.asyncio
async def test_injuries_are_listed_starters_first():
    players = [
        _player("sleeper:1", "Hurt Starter", "RB", injury="Questionable"),
        _player("sleeper:2", "Healthy", "WR"),
    ]
    bench = [_player("sleeper:3", "Hurt Bench", "RB", injury="Out")]
    team = _team("1", players + bench, starters=players)
    projections = {
        f"sleeper:{i}": NormProjection(uid=f"sleeper:{i}", week=1, points=10.0)
        for i in range(1, 4)
    }
    out = await _tools(_league([team]), projections).scout_league("L1", "2026", 1)

    injuries = out["teams"][0]["injury_exposure"]
    assert [i["name"] for i in injuries] == ["Hurt Starter", "Hurt Bench"]
    assert injuries[0]["is_starter"] is True


@pytest.mark.asyncio
async def test_unscored_players_are_surfaced_not_hidden():
    players = [
        _player("sleeper:1", "Scored", "RB"),
        _player("sleeper:2", "Missing", "WR"),
    ]
    team = _team("1", players)
    projections = {"sleeper:1": NormProjection(uid="sleeper:1", week=1, points=10.0)}

    out = await _tools(_league([team]), projections).scout_league("L1", "2026", 1)

    assert [u["name"] for u in out["unscored_players"]] == ["Missing"]
    assert out["unscored_players"][0]["team_id"] == "1"


@pytest.mark.asyncio
async def test_espn_without_credentials_degrades_gracefully():
    league, projections = _two_team_league()
    out = await _tools(league, projections).scout_league(
        "L1", "2026", 1, platform="espn"
    )
    assert "ESPN is not configured" in out["error"]


@pytest.mark.asyncio
async def test_cache_short_circuits_the_provider():
    league, projections = _two_team_league()
    tools = _tools(league, projections)
    tools.cache.get.return_value = {"cached": True}

    out = await tools.scout_league("L1", "2026", 1)
    assert out == {"cached": True}
    tools.providers["sleeper"].get_league.assert_not_awaited()
