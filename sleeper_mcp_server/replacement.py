"""Replacement level: what a position is worth *relative to what you could
otherwise start*.

Raw projected points are not comparable across positions. In a 14-team league
starting one quarterback, the ninth-best QB is freely available while the
ninth-best running back is not, so ranking a draft board by raw points puts
nine quarterbacks in the top twelve and is simply wrong.

Value over replacement fixes that by subtracting, from each player, the points
of the worst player at their position who would still be starting somewhere in
the league. Both operands stay visible in the output -- this is a stated
subtraction, not a proprietary rating (docs/adr/0003).
"""

from typing import Dict, List, Mapping, Sequence, Tuple

from .lineup import eligible_positions, starting_slots


def starter_counts(
    roster_positions: Sequence[str], num_teams: int
) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Dedicated and flex starting slots league-wide, by position.

    Returns (dedicated, flex_pool) where dedicated maps position -> number of
    league-wide starters at that position, and flex_pool maps position -> the
    number of flex slots that position competes for.
    """
    dedicated: Dict[str, int] = {}
    flex_pool: Dict[str, int] = {}

    for slot in starting_slots(roster_positions):
        eligible = eligible_positions(slot)
        if len(eligible) == 1:
            position = next(iter(eligible))
            dedicated[position] = dedicated.get(position, 0) + num_teams
        else:
            for position in eligible:
                flex_pool[position] = flex_pool.get(position, 0) + num_teams

    return dedicated, flex_pool


def replacement_ranks(
    points_by_position: Mapping[str, Sequence[float]],
    roster_positions: Sequence[str],
    num_teams: int,
) -> Dict[str, int]:
    """The 1-based rank at each position that counts as replacement level.

    Dedicated slots set a floor. Flex slots are then handed to the best players
    still available across the flex-eligible positions -- which is what a draft
    actually does -- extending those positions' baselines by however many they
    genuinely win.
    """
    dedicated, flex_pool = starter_counts(roster_positions, num_teams)
    ranks: Dict[str, int] = {
        position: dedicated.get(position, 0) for position in points_by_position
    }

    flex_slots = max(flex_pool.values()) if flex_pool else 0
    if flex_slots:
        # Take the next-best player from each eligible position repeatedly,
        # awarding each flex slot to whoever is worth the most.
        cursors = {p: ranks.get(p, 0) for p in flex_pool if p in points_by_position}
        for _ in range(flex_slots):
            best_position = None
            best_points = float("-inf")
            for position, cursor in cursors.items():
                pool = points_by_position[position]
                if cursor < len(pool) and pool[cursor] > best_points:
                    best_points = pool[cursor]
                    best_position = position
            if best_position is None:
                break
            cursors[best_position] += 1
            ranks[best_position] = cursors[best_position]

    # A position nobody starts still needs a defined baseline; use its best
    # player so value over replacement comes out at zero rather than negative.
    for position in ranks:
        if ranks[position] < 1:
            ranks[position] = 1

    return ranks


def replacement_points(
    points_by_position: Mapping[str, Sequence[float]],
    ranks: Mapping[str, int],
) -> Dict[str, float]:
    """Points scored by the replacement-level player at each position."""
    baselines: Dict[str, float] = {}
    for position, pool in points_by_position.items():
        if not pool:
            continue
        index = min(ranks.get(position, 1), len(pool)) - 1
        baselines[position] = pool[max(index, 0)]
    return baselines


def group_points(players: Sequence[Mapping[str, object]]) -> Dict[str, List[float]]:
    """Descending projected points per position, for baseline lookups."""
    grouped: Dict[str, List[float]] = {}
    for player in players:
        position = player.get("position")
        points = player.get("projected_points")
        if not isinstance(position, str) or not isinstance(points, (int, float)):
            continue
        grouped.setdefault(position, []).append(float(points))
    for pool in grouped.values():
        pool.sort(reverse=True)
    return grouped
