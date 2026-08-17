"""Sleeper implementation of FantasyProvider.

Shares the process's SleeperClient rather than making its own -- two clients
would mean two rate-limit buckets and two copies of the ~14MB player catalog.
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional

from ..models import League, Player, Roster, User
from ..nfl_schedule import NflSchedule, build_schedule, normalize_team
from ..scoring import score_stat_line, scoring_format
from ..sleeper_client import SleeperClient
from .normalized import NormLeague, NormPlayer, NormProjection, NormScoring, NormTeam

logger = logging.getLogger(__name__)


class SleeperProvider:
    """Normalized reads over the Sleeper API."""

    platform = "sleeper"

    def __init__(self, client: SleeperClient) -> None:
        self.client = client
        self._schedules: Dict[str, NflSchedule] = {}

    async def schedule(self, season: str) -> Optional[NflSchedule]:
        """Season schedule, memoized. Built lazily so a Sleeper outage cannot
        prevent the server from starting."""
        if season in self._schedules:
            return self._schedules[season]
        try:
            rows = await self.client.get_schedule(season)
        except Exception as e:  # a missing schedule must not break scouting
            logger.warning(f"Schedule unavailable for {season}: {e}")
            return None
        schedule = build_schedule(season, rows)
        self._schedules[season] = schedule
        return schedule

    async def get_league(self, league_id: str, season: str, week: int) -> NormLeague:
        league, rosters, users, catalog = await asyncio.gather(
            self.client.get_league(league_id),
            self.client.get_league_rosters(league_id),
            self.client.get_league_users(league_id),
            self.client.get_players(),
        )
        if league is None:
            raise ValueError(f"League '{league_id}' not found")

        schedule = await self.schedule(season or league.season)
        owners = {user.user_id: user for user in (users or [])}

        teams = [
            self._team(roster, owners, catalog or {}, schedule, week)
            for roster in (rosters or [])
        ]
        teams.sort(key=lambda t: t.team_id)

        weights = dict(league.scoring_settings)
        return NormLeague(
            platform="sleeper",
            league_id=league.league_id,
            name=league.name,
            season=league.season,
            num_teams=league.total_rosters,
            roster_slots=list(league.roster_positions),
            scoring=NormScoring(stat_weights=weights, format=scoring_format(weights)),
            teams=teams,
        )

    def _team(
        self,
        roster: Roster,
        owners: Dict[str, User],
        catalog: Dict[str, Player],
        schedule: Optional[NflSchedule],
        week: int,
    ) -> NormTeam:
        owner = owners.get(roster.owner_id)
        starters = set(roster.starters or [])
        reserve = set(roster.reserve or []) | set(roster.taxi or [])

        def build(player_ids: Any) -> List[NormPlayer]:
            return [
                self._player(pid, catalog, schedule)
                for pid in player_ids
                if pid and pid != "0"
            ]

        bench_ids = [
            pid
            for pid in (roster.players or [])
            if pid not in starters and pid not in reserve
        ]
        settings = roster.settings or {}

        return NormTeam(
            team_id=str(roster.roster_id),
            display_name=(owner.display_name if owner else None)
            or f"Roster {roster.roster_id}",
            owner_name=owner.username if owner else None,
            starters=build(roster.starters or []),
            bench=build(bench_ids),
            reserve=build(sorted(reserve)),
            wins=settings.get("wins"),
            losses=settings.get("losses"),
            points_for=self._decimal_points(settings, "fpts"),
            points_against=self._decimal_points(settings, "fpts_against"),
        )

    @staticmethod
    def _decimal_points(settings: Dict[str, Any], key: str) -> Optional[float]:
        """Sleeper splits points into whole and decimal parts."""
        whole = settings.get(key)
        if whole is None:
            return None
        decimal = settings.get(f"{key}_decimal", 0) or 0
        return float(whole) + float(decimal) / 100.0

    def _player(
        self,
        player_id: str,
        catalog: Dict[str, Player],
        schedule: Optional[NflSchedule],
    ) -> NormPlayer:
        player = catalog.get(player_id)
        team = normalize_team(player.team if player else None)
        positions = set(player.fantasy_positions or []) if player else set()
        position = (player.position if player else None) or "UNKNOWN"
        positions.add(position)

        return NormPlayer(
            uid=f"sleeper:{player_id}",
            platform="sleeper",
            platform_player_id=player_id,
            name=(player.full_name if player else None) or f"Unknown ({player_id})",
            position=position,
            positions=frozenset(positions),
            nfl_team=team,
            injury_status=player.injury_status if player else None,
            bye_week=schedule.bye_week(team) if schedule else None,
        )

    async def get_projections(
        self, league: NormLeague, week: int
    ) -> Dict[str, NormProjection]:
        index = await self.client.get_projections_index(league.season, week)
        schedule = await self.schedule(league.season)
        weights = league.scoring.stat_weights

        projections: Dict[str, NormProjection] = {}
        for team in league.teams:
            for player in team.all_players:
                row = index.get(player.platform_player_id)
                if row is None:
                    continue
                stats = row.get("stats") or {}
                projections[player.uid] = NormProjection(
                    uid=player.uid,
                    week=week,
                    stats={
                        k: float(v)
                        for k, v in stats.items()
                        if isinstance(v, (int, float))
                    },
                    points=round(score_stat_line(stats, weights), 2),
                    opponent=row.get("opponent"),
                    on_bye=(
                        schedule.is_on_bye(player.nfl_team, week) if schedule else False
                    ),
                )
        return projections

    async def close(self) -> None:
        """The client is owned by the app context, not by this provider."""
        return None
