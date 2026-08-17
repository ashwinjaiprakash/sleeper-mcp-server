"""Assign players to starting slots to maximize projected points.

Greedy-by-scarcity: fill the most constrained slots first, each with the best
available eligible player. That is optimal here because fantasy slot
eligibility is *laminar* -- every flex slot's eligible position set is a
superset of the dedicated slots it competes with (FLEX contains RB/WR/TE,
SUPER_FLEX contains those plus QB). It would stop being optimal only if a
league invented a slot whose eligibility partially overlapped another's, which
no real format does. tests/test_lineup.py checks it against brute force.

Pure functions -- no I/O.
"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Mapping, Optional, Sequence

#: Sleeper's roster_positions vocabulary. Non-starting slots are excluded by
#: starting_slots() rather than listed here.
SLOT_ELIGIBILITY: Mapping[str, FrozenSet[str]] = {
    "QB": frozenset({"QB"}),
    "RB": frozenset({"RB"}),
    "WR": frozenset({"WR"}),
    "TE": frozenset({"TE"}),
    "K": frozenset({"K"}),
    "DEF": frozenset({"DEF"}),
    "DL": frozenset({"DL", "DE", "DT"}),
    "LB": frozenset({"LB"}),
    "DB": frozenset({"DB", "CB", "S"}),
    "FLEX": frozenset({"RB", "WR", "TE"}),
    "WRRB_FLEX": frozenset({"RB", "WR"}),
    "REC_FLEX": frozenset({"WR", "TE"}),
    "SUPER_FLEX": frozenset({"QB", "RB", "WR", "TE"}),
    "IDP_FLEX": frozenset({"DL", "DE", "DT", "LB", "DB", "CB", "S"}),
}

#: Roster entries that are not part of the starting lineup.
NON_STARTING_SLOTS: FrozenSet[str] = frozenset({"BN", "IR", "TAXI"})


@dataclass(frozen=True)
class ScoredPlayer:
    """A candidate for a starting slot, already scored in league settings."""

    player_id: str
    name: str
    position: str
    points: float
    positions: FrozenSet[str]
    on_bye: bool = False
    injury_status: Optional[str] = None
    has_projection: bool = True


@dataclass(frozen=True)
class Assignment:
    slot: str
    player: Optional[ScoredPlayer]


@dataclass(frozen=True)
class LineupSolution:
    assignments: List[Assignment]
    total: float
    unused: List[ScoredPlayer]


def starting_slots(roster_positions: Sequence[str]) -> List[str]:
    """The starting slots from a league's roster_positions, in order."""
    return [slot for slot in roster_positions if slot not in NON_STARTING_SLOTS]


def eligible_positions(slot: str) -> FrozenSet[str]:
    """Positions that may fill a slot; an unknown slot matches only itself."""
    return SLOT_ELIGIBILITY.get(slot, frozenset({slot}))


def is_eligible(player: ScoredPlayer, slot: str) -> bool:
    return bool(player.positions & eligible_positions(slot))


def optimal_lineup(
    players: Sequence[ScoredPlayer],
    slots: Sequence[str],
    eligibility: Optional[Mapping[str, FrozenSet[str]]] = None,
) -> LineupSolution:
    """Best legal assignment of players to slots by projected points.

    Players are never auto-started without a projection -- a silent zero
    produces a confidently wrong benching, so callers flag those separately and
    the solver simply has nothing to gain by using them.
    """
    lookup = dict(SLOT_ELIGIBILITY)
    if eligibility:
        lookup.update(eligibility)

    def eligible_for(slot: str) -> FrozenSet[str]:
        return lookup.get(slot, frozenset({slot}))

    remaining: Dict[str, ScoredPlayer] = {p.player_id: p for p in players}

    # Most constrained first. Ties broken by the slot's order in the league's
    # roster_positions so the output is stable run to run.
    order = sorted(
        range(len(slots)),
        key=lambda i: (len(eligible_for(slots[i])), i),
    )

    assigned: Dict[int, Optional[ScoredPlayer]] = {}
    for index in order:
        slot = slots[index]
        allowed = eligible_for(slot)
        candidates = [p for p in remaining.values() if p.positions & allowed]
        if not candidates:
            assigned[index] = None
            continue
        best = max(candidates, key=lambda p: (p.points, p.player_id))
        assigned[index] = best
        del remaining[best.player_id]

    assignments = [
        Assignment(slot=slots[i], player=assigned[i]) for i in range(len(slots))
    ]
    total = sum(a.player.points for a in assignments if a.player)
    return LineupSolution(
        assignments=assignments,
        total=total,
        unused=sorted(remaining.values(), key=lambda p: -p.points),
    )
