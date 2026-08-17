import json
from pathlib import Path

import pytest

from sleeper_mcp_server.models import NflState
from sleeper_mcp_server.nfl_schedule import (
    NFL_TEAMS,
    build_schedule,
    normalize_team,
)
from sleeper_mcp_server.nfl_state import resolve_default_week

FIXTURE = Path(__file__).parent / "fixtures" / "schedule_nfl_2026.json"


def _schedule():
    return build_schedule("2026", json.loads(FIXTURE.read_text()))


def test_real_schedule_covers_every_team_and_week():
    sched = _schedule()
    teams = {g.home for w in sched.games_by_week.values() for g in w}
    teams |= {g.away for w in sched.games_by_week.values() for g in w}

    assert teams == set(NFL_TEAMS)
    assert sched.weeks == list(range(1, 19))
    assert sum(len(g) for g in sched.games_by_week.values()) == 273


def test_every_team_has_exactly_one_bye():
    sched = _schedule()
    assert set(sched.bye_weeks) == set(NFL_TEAMS)


def test_week_six_byes_match_the_published_schedule():
    """Pinned against live data, cross-checked against projections absence."""
    sched = _schedule()
    on_bye = {t for t, w in sched.bye_weeks.items() if w == 6}
    assert on_bye == {"CIN", "DET", "MIA", "MIN"}


def test_is_on_bye_and_opponent_agree():
    sched = _schedule()
    bye = sched.bye_week("CIN")

    assert sched.is_on_bye("CIN", bye) is True
    assert sched.opponent("CIN", bye) is None
    # A week they do play resolves to a real opponent.
    playing = next(w for w in sched.weeks if w != bye)
    assert sched.opponent("CIN", playing) in NFL_TEAMS


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("JAC", "JAX"),
        ("WSH", "WAS"),
        ("LA", "LAR"),
        ("OAK", "LV"),
        ("SD", "LAC"),
        ("STL", "LAR"),
        ("kc", "KC"),
        (" SF ", "SF"),
        ("XXX", None),
        (None, None),
        ("", None),
    ],
)
def test_normalize_team_resolves_aliases(raw, expected):
    assert normalize_team(raw) == expected


def test_aliases_reach_bye_lookups():
    """WSH/JAC must not silently miss -- that is the bug this table prevents."""
    sched = _schedule()
    assert sched.bye_week("WSH") == sched.bye_week("WAS")
    assert sched.bye_week("JAC") == sched.bye_week("JAX")


def test_unknown_team_is_never_reported_as_on_bye():
    sched = _schedule()
    assert sched.is_on_bye("XXX", 6) is False
    assert sched.bye_week(None) is None


def test_partial_schedule_yields_no_byes_rather_than_wrong_ones():
    """A truncated fetch would otherwise make absent teams look idle."""
    rows = [
        {"week": 1, "home": "KC", "away": "BUF"},
        {"week": 2, "home": "KC", "away": "SF"},
    ]
    sched = build_schedule("2026", rows)

    assert sched.bye_weeks == {}
    assert sched.bye_week("BUF") is None
    # Opponents are still usable -- only the bye inference is withheld.
    assert sched.opponent("KC", 1) == "BUF"


def test_truncated_real_schedule_yields_no_byes():
    rows = json.loads(FIXTURE.read_text())
    sched = build_schedule("2026", [r for r in rows if r["week"] <= 10])
    assert sched.bye_weeks == {}


def test_malformed_rows_are_skipped():
    rows = [
        {"week": 1, "home": "KC", "away": "BUF"},
        {"week": None, "home": "KC", "away": "SF"},
        {"week": 2, "home": "KC"},
        {"week": 3, "home": "NOPE", "away": "KC"},
    ]
    sched = build_schedule("2026", rows)
    assert sched.weeks == [1]


@pytest.mark.parametrize(
    "display_week,week,expected",
    [(3, 3, 3), (0, 5, 5), (0, 0, 1), (1, 0, 1)],
)
def test_resolve_default_week(display_week, week, expected):
    state = NflState(
        season="2026", season_type="regular", week=week, display_week=display_week
    )
    assert resolve_default_week(state) == expected
