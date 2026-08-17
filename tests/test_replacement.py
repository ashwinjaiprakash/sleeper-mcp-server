import pytest

from sleeper_mcp_server.replacement import (
    group_points,
    replacement_points,
    replacement_ranks,
    starter_counts,
)

# The user's real league: 14 teams, two flex, no kicker.
FRIENDSHIP = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX", "DEF"] + ["BN"] * 6


def test_starter_counts_separate_dedicated_from_flex():
    dedicated, flex = starter_counts(FRIENDSHIP, 14)

    assert dedicated == {"QB": 14, "RB": 28, "WR": 28, "TE": 14, "DEF": 14}
    # Two flex slots per team, contested by RB/WR/TE.
    assert flex == {"RB": 28, "WR": 28, "TE": 28}


def test_bench_slots_do_not_create_starters():
    dedicated, _ = starter_counts(["QB", "BN", "BN", "IR", "TAXI"], 10)
    assert dedicated == {"QB": 10}


def test_flex_slots_go_to_whichever_position_is_worth_most():
    pools = {
        "RB": [30.0, 20.0, 19.0, 18.0],  # deep
        "WR": [30.0, 10.0, 9.0, 8.0],  # top-heavy
        "TE": [12.0, 5.0, 4.0, 3.0],
    }
    ranks = replacement_ranks(pools, ["RB", "WR", "FLEX", "FLEX"], 1)

    # Dedicated RB and WR take one each; both flex slots then go to RB (19, 18)
    # because they outscore WR's and TE's next men.
    assert ranks["RB"] == 3
    assert ranks["WR"] == 1
    assert ranks["TE"] == 0 or ranks["TE"] == 1


def test_replacement_points_read_the_baseline_rank():
    pools = {"RB": [30.0, 25.0, 20.0, 15.0]}
    assert replacement_points(pools, {"RB": 3}) == {"RB": 20.0}


def test_baseline_clamps_to_a_short_pool_rather_than_failing():
    pools = {"TE": [10.0, 8.0]}
    assert replacement_points(pools, {"TE": 14}) == {"TE": 8.0}


def test_quarterbacks_lose_their_raw_points_advantage():
    """The bug this module exists to fix, in miniature."""
    pools = {
        # QBs score more in absolute terms but are one-per-team.
        "QB": [360.0, 330.0, 320.0, 310.0, 300.0],
        "RB": [300.0, 250.0, 200.0, 150.0, 100.0],
    }
    ranks = replacement_ranks(pools, ["QB", "RB", "RB"], 2)
    baselines = replacement_points(pools, ranks)

    top_qb_vor = pools["QB"][0] - baselines["QB"]
    top_rb_vor = pools["RB"][0] - baselines["RB"]

    assert pools["QB"][0] > pools["RB"][0]  # raw points favour the QB
    assert top_rb_vor > top_qb_vor  # scarcity favours the RB


def test_group_points_sorts_descending_and_skips_unscored():
    players = [
        {"position": "RB", "projected_points": 10.0},
        {"position": "RB", "projected_points": 30.0},
        {"position": "WR", "projected_points": None},
        {"position": None, "projected_points": 5.0},
    ]
    assert group_points(players) == {"RB": [30.0, 10.0]}


def test_position_nobody_starts_gets_a_defined_baseline():
    pools = {"K": [10.0, 9.0]}
    ranks = replacement_ranks(pools, ["QB", "RB"], 12)
    assert ranks["K"] >= 1
    assert replacement_points(pools, ranks)["K"] == pytest.approx(10.0)
