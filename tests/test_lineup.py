import itertools

import pytest

from sleeper_mcp_server.lineup import (
    ScoredPlayer,
    eligible_positions,
    is_eligible,
    optimal_lineup,
    starting_slots,
)


def _p(pid, pos, pts, positions=None):
    return ScoredPlayer(
        player_id=pid,
        name=f"player-{pid}",
        position=pos,
        points=pts,
        positions=frozenset(positions or [pos]),
    )


def _brute_force_best(players, slots):
    """Exhaustive best total, for checking the greedy solver."""
    best = 0.0
    for combo in itertools.permutations(players, len(slots)):
        if all(is_eligible(p, s) for p, s in zip(combo, slots)):
            best = max(best, sum(p.points for p in combo))
    return best


def test_starting_slots_excludes_bench_and_reserve():
    positions = ["QB", "RB", "RB", "WR", "FLEX", "BN", "BN", "IR", "TAXI"]
    assert starting_slots(positions) == ["QB", "RB", "RB", "WR", "FLEX"]


def test_flex_takes_the_best_leftover_not_the_best_overall():
    players = [
        _p("rb1", "RB", 20.0),
        _p("rb2", "RB", 18.0),
        _p("wr1", "WR", 19.0),
    ]
    sol = optimal_lineup(players, ["RB", "FLEX"])
    picked = {a.slot: a.player.player_id for a in sol.assignments}

    assert picked == {"RB": "rb1", "FLEX": "wr1"}
    assert sol.total == pytest.approx(39.0)


def test_superflex_prefers_a_quarterback_when_it_scores_more():
    players = [_p("qb1", "QB", 25.0), _p("qb2", "QB", 22.0), _p("rb1", "RB", 15.0)]
    sol = optimal_lineup(players, ["QB", "SUPER_FLEX"])
    assert {a.player.player_id for a in sol.assignments} == {"qb1", "qb2"}


@pytest.mark.parametrize(
    "slots",
    [
        ["QB", "RB", "WR", "FLEX"],
        ["RB", "WR", "TE", "FLEX"],
        ["QB", "RB", "FLEX", "SUPER_FLEX"],
        ["WR", "WRRB_FLEX", "REC_FLEX"],
    ],
)
def test_matches_brute_force(slots):
    """The laminar-eligibility assumption, checked exhaustively.

    Kept small on purpose -- permutations blow up factorially, and these
    rosters already exercise every flex/dedicated interaction.
    """
    players = [
        _p("qb1", "QB", 21.3),
        _p("qb2", "QB", 17.9),
        _p("rb1", "RB", 18.2),
        _p("rb2", "RB", 14.6),
        _p("wr1", "WR", 17.4),
        _p("wr2", "WR", 15.8),
        _p("te1", "TE", 12.9),
    ]
    sol = optimal_lineup(players, slots)
    assert sol.total == pytest.approx(_brute_force_best(players, slots))


def test_multi_position_eligibility_is_respected():
    players = [_p("x", "RB", 12.0, positions=["RB", "WR"]), _p("w", "WR", 10.0)]
    sol = optimal_lineup(players, ["WR", "FLEX"])
    assert sol.total == pytest.approx(22.0)


def test_unfillable_slot_yields_none_rather_than_a_wrong_player():
    players = [_p("rb1", "RB", 12.0)]
    sol = optimal_lineup(players, ["QB", "RB"])
    picked = {
        a.slot: (a.player.player_id if a.player else None) for a in sol.assignments
    }

    assert picked == {"QB": None, "RB": "rb1"}
    assert sol.total == pytest.approx(12.0)


def test_leftovers_are_reported_best_first():
    players = [_p("rb1", "RB", 20.0), _p("rb2", "RB", 18.0), _p("rb3", "RB", 5.0)]
    sol = optimal_lineup(players, ["RB"])
    assert [p.player_id for p in sol.unused] == ["rb2", "rb3"]


def test_assignments_preserve_league_slot_order():
    players = [_p("qb1", "QB", 20.0), _p("rb1", "RB", 10.0), _p("k1", "K", 8.0)]
    slots = ["QB", "RB", "K"]
    sol = optimal_lineup(players, slots)
    assert [a.slot for a in sol.assignments] == slots


def test_empty_roster_scores_zero_without_crashing():
    sol = optimal_lineup([], ["QB", "RB"])
    assert sol.total == 0.0
    assert all(a.player is None for a in sol.assignments)


def test_unknown_slot_matches_only_its_own_name():
    assert eligible_positions("WEIRD") == frozenset({"WEIRD"})
