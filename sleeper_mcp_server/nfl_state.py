"""Season/week resolution helpers built on /state/nfl."""

from .models import NflState


def resolve_default_season(state: NflState) -> str:
    """Resolve the season tools should default to.

    During the offseason the calendar season often has no leagues yet
    (e.g., in June 2026 a user's 2026 leagues don't exist), so fall back
    to the most recent completed season.
    """
    if state.season_type == "off" and state.previous_season:
        return state.previous_season
    return state.season


def resolve_default_week(state: NflState) -> int:
    """Resolve the week tools should default to.

    display_week is what Sleeper shows the user and stays sensible between
    games; week goes to 0 outside the regular season. Fall back through both
    and never return a week below 1, since every endpoint rejects that.
    """
    for candidate in (state.display_week, state.week):
        if candidate and candidate >= 1:
            return candidate
    return 1
