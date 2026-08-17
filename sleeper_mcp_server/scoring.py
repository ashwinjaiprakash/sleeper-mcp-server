"""Score a projected stat line against a league's own scoring settings.

Sleeper's projections keep their stats in the same vocabulary a league keeps
its scoring_settings in (``rec``, ``rec_yd``, ``pass_td``, ``bonus_rec_te``,
``pts_allow_14_20``, ...), so scoring is a dot product of two dicts that
already agree. See docs/adr/0003.

Pure functions -- no I/O, no clients, no cache. This is the part that makes an
answer specific to *this* league rather than generic PPR advice, so it is
deliberately the easiest thing in the package to test.
"""

from typing import List, Mapping, Tuple

#: Reception values that identify a league's format, for choosing an ADP column.
_PPR_FORMATS: Tuple[Tuple[float, str], ...] = (
    (1.0, "ppr"),
    (0.5, "half_ppr"),
    (0.0, "std"),
)


def score_stat_line(stats: Mapping[str, float], weights: Mapping[str, float]) -> float:
    """Points a stat line is worth under these scoring settings.

    Stat keys with no matching weight contribute nothing, and weights with no
    matching stat contribute nothing. Both are normal: projections carry stats
    a league does not score, and leagues score stats a projection omits.
    """
    return sum(
        value * weights[key]
        for key, value in stats.items()
        if key in weights and isinstance(value, (int, float))
    )


def explain_score(
    stats: Mapping[str, float],
    weights: Mapping[str, float],
    top_n: int = 5,
) -> List[Tuple[str, float]]:
    """The largest contributing (stat, points) pairs, biggest magnitude first.

    This is what keeps a recommendation legible rather than oracular -- the
    caller can see *why* a player projects well, in this league's scoring.
    """
    contributions = [
        (key, value * weights[key])
        for key, value in stats.items()
        if key in weights and isinstance(value, (int, float))
    ]
    contributions = [c for c in contributions if c[1]]
    contributions.sort(key=lambda pair: abs(pair[1]), reverse=True)
    return contributions[:top_n]


def scoring_format(weights: Mapping[str, float]) -> str:
    """Classify a league as ppr / half_ppr / std from its reception value.

    Used to pick the matching ADP column, since assuming PPR is wrong for a
    large share of real leagues.
    """
    rec = float(weights.get("rec", 0.0) or 0.0)
    nearest = min(_PPR_FORMATS, key=lambda pair: abs(pair[0] - rec))
    return nearest[1]


def points_key(weights: Mapping[str, float]) -> str:
    """The projections payload's precomputed points key for this format.

    A fallback for when a full stat line is unavailable; prefer
    score_stat_line, which honours the league's actual settings including
    bonuses and non-standard values.
    """
    return f"pts_{scoring_format(weights)}"
