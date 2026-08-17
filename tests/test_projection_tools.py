from unittest.mock import AsyncMock, MagicMock

import pytest

from sleeper_mcp_server.tools.projection_tools import ProjectionTools

HALF_PPR = {"rec": 0.5, "rec_yd": 0.1, "rec_td": 6.0, "rush_yd": 0.1, "rush_td": 6.0}


def _row(pid, first, last, pos, team, stats, opponent="SEA", injury=None):
    return {
        "player_id": pid,
        "team": team,
        "opponent": opponent,
        "stats": stats,
        "player": {
            "first_name": first,
            "last_name": last,
            "position": pos,
            "injury_status": injury,
        },
    }


def _tools(league=None, index=None, season_rows=None):
    client = MagicMock()
    client.get_league = AsyncMock(return_value=league)
    client.get_projections_index = AsyncMock(return_value=index or {})
    client.get_season_projections = AsyncMock(return_value=season_rows or [])
    cache = MagicMock()
    cache.get.return_value = None
    return ProjectionTools(client, cache)


def _league(scoring=None, positions=None, num_teams=12):
    league = MagicMock()
    league.scoring_settings = scoring if scoring is not None else HALF_PPR
    league.roster_positions = positions or ["QB", "RB", "WR", "FLEX", "BN"]
    league.total_rosters = num_teams
    return league


@pytest.mark.asyncio
async def test_weekly_projections_are_scored_in_league_settings():
    index = {
        "1": _row("1", "A", "Back", "RB", "SF", {"rush_yd": 100.0, "rec": 6.0}),
        "2": _row("2", "B", "Wide", "WR", "LAR", {"rec_yd": 90.0, "rec": 8.0}),
    }
    tools = _tools(league=_league(), index=index)
    out = await tools.get_player_projections("2026", 1, league_id="L1")

    points = {p["name"]: p["projected_points"] for p in out["players"]}
    assert points["A Back"] == pytest.approx(13.0)  # 10 rush + 3 rec
    assert points["B Wide"] == pytest.approx(13.0)  # 9 rec_yd + 4 rec
    assert out["scoring"] == "league_settings (half_ppr)"


@pytest.mark.asyncio
async def test_reception_value_reorders_the_board():
    """The reason we read settings instead of assuming PPR."""
    index = {
        "1": _row("1", "Volume", "Catcher", "WR", "SF", {"rec": 10.0, "rec_yd": 60.0}),
        "2": _row("2", "Big", "Play", "WR", "LAR", {"rec": 3.0, "rec_yd": 100.0}),
    }
    half = await _tools(_league(HALF_PPR), index).get_player_projections(
        "2026", 1, league_id="L1"
    )
    full = await _tools(
        _league({**HALF_PPR, "rec": 1.0}), index
    ).get_player_projections("2026", 1, league_id="L1")

    assert [p["name"] for p in half["players"]] == ["Big Play", "Volume Catcher"]
    assert [p["name"] for p in full["players"]] == ["Volume Catcher", "Big Play"]


@pytest.mark.asyncio
async def test_projections_carry_injury_and_opponent():
    index = {
        "1": _row(
            "1", "A", "Back", "RB", "SF", {"rush_yd": 50.0}, injury="Questionable"
        )
    }
    out = await _tools(_league(), index).get_player_projections(
        "2026", 1, league_id="L1"
    )

    player = out["players"][0]
    assert player["injury_status"] == "Questionable"
    assert player["opponent"] == "SEA"
    assert player["team"] == "SF"


@pytest.mark.asyncio
async def test_why_shows_the_operands():
    index = {
        "1": _row("1", "A", "Back", "RB", "SF", {"rush_yd": 100.0, "rush_td": 1.0})
    }
    out = await _tools(_league(), index).get_player_projections(
        "2026", 1, league_id="L1"
    )

    why = {entry["stat"]: entry["points"] for entry in out["players"][0]["why"]}
    assert why == {"rush_td": 6.0, "rush_yd": 10.0}


@pytest.mark.asyncio
async def test_positions_filter_is_applied():
    index = {
        "1": _row("1", "A", "Back", "RB", "SF", {"rush_yd": 100.0}),
        "2": _row("2", "B", "Wide", "WR", "LAR", {"rec_yd": 100.0}),
    }
    out = await _tools(_league(), index).get_player_projections(
        "2026", 1, league_id="L1", positions=["RB"]
    )
    assert [p["position"] for p in out["players"]] == ["RB"]
    assert out["total_matching"] == 1


@pytest.mark.asyncio
async def test_invalid_week_is_rejected_before_any_fetch():
    tools = _tools(_league())
    out = await tools.get_player_projections("2026", 0)

    assert "error" in out
    tools.client.get_projections_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_league_is_reported_not_guessed():
    tools = _tools(league=None)
    out = await tools.get_player_projections("2026", 1, league_id="nope")
    assert "not found" in out["error"]


@pytest.mark.asyncio
async def test_draft_board_picks_the_adp_column_from_league_scoring():
    rows = [
        _row(
            "1",
            "A",
            "Back",
            "RB",
            "SF",
            {"rush_yd": 1000.0, "adp_half_ppr": 5.0, "adp_ppr": 40.0},
        ),
    ]
    out = await _tools(_league(HALF_PPR), season_rows=rows).get_draft_board(
        "2026", league_id="L1"
    )

    assert out["adp_column"] == "adp_half_ppr"
    assert out["players"][0]["adp"] == 5.0


@pytest.mark.asyncio
async def test_value_vs_adp_is_a_stated_rank_difference():
    rows = [
        _row(
            "1",
            "Under",
            "Valued",
            "RB",
            "SF",
            {"rush_yd": 1500.0, "adp_half_ppr": 20.0},
        ),
        _row(
            "2", "Over", "Valued", "RB", "LAR", {"rush_yd": 500.0, "adp_half_ppr": 1.0}
        ),
    ]
    out = await _tools(_league(HALF_PPR), season_rows=rows).get_draft_board(
        "2026", league_id="L1"
    )
    by_name = {p["name"]: p for p in out["players"]}

    # Projects 1st, drafted 2nd -> +1. Projects 2nd, drafted 1st -> -1.
    assert by_name["Under Valued"]["value_vs_adp"] == 1
    assert by_name["Over Valued"]["value_vs_adp"] == -1


@pytest.mark.asyncio
async def test_undrafted_players_are_counted_not_ranked():
    rows = [
        _row("1", "A", "Back", "RB", "SF", {"rush_yd": 900.0, "adp_half_ppr": 10.0}),
        _row(
            "2", "Deep", "Bench", "RB", "LAR", {"rush_yd": 50.0, "adp_half_ppr": 999.0}
        ),
    ]
    out = await _tools(_league(HALF_PPR), season_rows=rows).get_draft_board(
        "2026", league_id="L1"
    )
    by_name = {p["name"]: p for p in out["players"]}

    assert by_name["Deep Bench"]["adp"] is None
    assert by_name["Deep Bench"]["value_vs_adp"] is None
    assert out["undrafted_count"] == 1


@pytest.mark.asyncio
async def test_cached_result_short_circuits_the_client():
    tools = _tools(_league())
    tools.cache.get.return_value = {"cached": True}
    out = await tools.get_draft_board("2026", league_id="L1")

    assert out == {"cached": True}
    tools.client.get_season_projections.assert_not_awaited()
