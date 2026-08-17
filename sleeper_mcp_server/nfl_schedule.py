"""NFL schedule, opponents and bye weeks, derived from /schedule/nfl.

Byes come from a team's absence in a week of the real schedule -- never from a
player missing from a projections payload. Absence and bye are different
failure modes, and conflating them produces confidently wrong lineup advice.
"""

from dataclasses import dataclass
from typing import (
    AbstractSet,
    Any,
    Dict,
    FrozenSet,
    List,
    Mapping,
    Optional,
    Set,
    Tuple,
)

# Sleeper and ESPN disagree on a handful of abbreviations, and relocated teams
# still appear in historical rows. Without this, bye lookups silently miss.
TEAM_ALIASES: Mapping[str, str] = {
    "JAC": "JAX",
    "WSH": "WAS",
    "LA": "LAR",
    "OAK": "LV",
    "SD": "LAC",
    "STL": "LAR",
    "ARZ": "ARI",
    "BLT": "BAL",
    "CLV": "CLE",
    "HST": "HOU",
}

NFL_TEAMS: FrozenSet[str] = frozenset(
    """ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV
       MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS""".split()
)


def normalize_team(abbr: Optional[str]) -> Optional[str]:
    """Canonicalize an NFL team abbreviation, or None if unrecognized."""
    if not abbr:
        return None
    key = abbr.strip().upper()
    key = TEAM_ALIASES.get(key, key)
    return key if key in NFL_TEAMS else None


@dataclass(frozen=True)
class Game:
    week: int
    home: str
    away: str
    game_id: Optional[str] = None
    date: Optional[str] = None
    status: Optional[str] = None


@dataclass(frozen=True)
class NflSchedule:
    """One season's games, with byes and opponents precomputed."""

    season: str
    games_by_week: Dict[int, List[Game]]
    bye_weeks: Dict[str, int]
    opponents: Dict[Tuple[str, int], str]

    def bye_week(self, team: Optional[str]) -> Optional[int]:
        canonical = normalize_team(team)
        return self.bye_weeks.get(canonical) if canonical else None

    def is_on_bye(self, team: Optional[str], week: int) -> bool:
        """True only when the team is known and demonstrably idle that week.

        An unknown team is not reported as on bye -- callers must not bench a
        player because we failed to recognize their abbreviation.
        """
        return self.bye_week(team) == week

    def opponent(self, team: Optional[str], week: int) -> Optional[str]:
        canonical = normalize_team(team)
        return self.opponents.get((canonical, week)) if canonical else None

    @property
    def weeks(self) -> List[int]:
        return sorted(self.games_by_week)


#: Weeks below this in a payload mean a partial fetch, not a short season.
_MIN_PLAUSIBLE_WEEKS = 14


def _looks_complete(played: Mapping[str, Any], all_weeks: AbstractSet[int]) -> bool:
    """Whether a schedule payload is whole enough to derive byes from."""
    return set(played) == set(NFL_TEAMS) and len(all_weeks) >= _MIN_PLAUSIBLE_WEEKS


def build_schedule(season: str, rows: List[Dict[str, Any]]) -> NflSchedule:
    """Build a schedule from /schedule/nfl rows.

    Rows look like {status, date, week, home, away, game_id}. Rows with an
    unrecognized team or no week are skipped rather than guessed at.
    """
    games_by_week: Dict[int, List[Game]] = {}
    opponents: Dict[Tuple[str, int], str] = {}
    played: Dict[str, Set[int]] = {}

    for row in rows:
        week = row.get("week")
        home = normalize_team(row.get("home"))
        away = normalize_team(row.get("away"))
        if not isinstance(week, int) or home is None or away is None:
            continue

        game = Game(
            week=week,
            home=home,
            away=away,
            game_id=row.get("game_id"),
            date=row.get("date"),
            status=row.get("status"),
        )
        games_by_week.setdefault(week, []).append(game)
        opponents[(home, week)] = away
        opponents[(away, week)] = home
        played.setdefault(home, set()).add(week)
        played.setdefault(away, set()).add(week)

    all_weeks = set(games_by_week)
    bye_weeks: Dict[str, int] = {}

    # Derive byes only from a schedule complete enough to trust. A truncated
    # response makes every absent team look like it has a bye, which would
    # bench real starters. Better to report no byes than invented ones.
    if _looks_complete(played, all_weeks):
        for team, team_weeks in played.items():
            idle = sorted(all_weeks - team_weeks)
            # Exactly one bye is the real-world case; anything else means the
            # data disagrees with the assumption, so record nothing.
            if len(idle) == 1:
                bye_weeks[team] = idle[0]

    return NflSchedule(
        season=season,
        games_by_week=games_by_week,
        bye_weeks=bye_weeks,
        opponents=opponents,
    )
