import pytest
from unittest.mock import AsyncMock

from sleeper_mcp_server.sleeper_client import SleeperClient


@pytest.mark.asyncio
async def test_get_projections_uses_sleeper_com_and_browser_ua():
    client = SleeperClient()
    client._make_request = AsyncMock(
        return_value=[{"player_id": "1", "stats": {"adp_dd_ppr": 3.0}}]
    )
    out = await client.get_projections("2026", week=1)
    await client.close()

    args, kwargs = client._make_request.await_args
    assert args[1] == "/projections/nfl/2026/1"
    assert kwargs["base_url"] == "https://api.sleeper.com"
    assert "Mozilla" in kwargs["headers"]["User-Agent"]
    assert kwargs["params"]["season_type"] == "regular"
    assert out[0]["player_id"] == "1"


@pytest.mark.asyncio
async def test_get_season_projections_is_position_scoped():
    """Season-level endpoint: no week in the path, positions unioned in one request."""
    client = SleeperClient()
    client._make_request = AsyncMock(
        return_value=[{"player_id": "1", "stats": {"adp_half_ppr": 3.0}}]
    )
    out = await client.get_season_projections("2026", ["QB", "DEF"])
    await client.close()

    args, kwargs = client._make_request.await_args
    assert args[1] == "/projections/nfl/2026"
    assert kwargs["base_url"] == "https://api.sleeper.com"
    assert "Mozilla" in kwargs["headers"]["User-Agent"]
    assert kwargs["params"] == {"season_type": "regular", "position[]": ["QB", "DEF"]}
    assert out[0]["stats"]["adp_half_ppr"] == 3.0


def test_package_reexports_client():
    import sleeper_mcp_server as pkg
    assert pkg.SleeperClient is SleeperClient


@pytest.mark.asyncio
async def test_projections_index_is_keyed_by_player_and_fetched_once():
    """~5.6MB per week, so a second lookup must not refetch."""
    client = SleeperClient()
    client._make_request = AsyncMock(
        return_value=[
            {"player_id": "4046", "stats": {"pts_ppr": 18.0}},
            {"player_id": 10881, "stats": {"pts_ppr": 4.0}},
            {"stats": {"pts_ppr": 1.0}},  # no player_id -> dropped
        ]
    )
    index = await client.get_projections_index("2026", 3)
    again = await client.get_projections_index("2026", 3)
    await client.close()

    assert set(index) == {"4046", "10881"}
    assert index["4046"]["stats"]["pts_ppr"] == 18.0
    assert again is index
    client._make_request.assert_awaited_once()


@pytest.mark.asyncio
async def test_projections_index_separates_weeks():
    client = SleeperClient()
    client._make_request = AsyncMock(return_value=[{"player_id": "1", "stats": {}}])
    await client.get_projections_index("2026", 1)
    await client.get_projections_index("2026", 2)
    await client.close()

    assert client._make_request.await_count == 2


@pytest.mark.asyncio
async def test_get_schedule_uses_sleeper_com_and_browser_ua():
    client = SleeperClient()
    client._make_request = AsyncMock(
        return_value=[{"week": 1, "home": "CAR", "away": "CHI", "game_id": "x"}]
    )
    out = await client.get_schedule("2026")
    await client.close()

    args, kwargs = client._make_request.await_args
    assert args[1] == "/schedule/nfl/regular/2026"
    assert kwargs["base_url"] == "https://api.sleeper.com"
    assert "Mozilla" in kwargs["headers"]["User-Agent"]
    assert out[0]["home"] == "CAR"
