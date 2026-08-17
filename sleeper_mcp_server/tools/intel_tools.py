"""League scouting: where every team is strong, thin, and exposed.

Reports measured quantities with their operands visible -- projected points in
this league's scoring, within-league rank, gap to the league median, how many
starters idle in each future week. It surfaces surplus and need and lets the
caller reason about them.

It deliberately does not emit a trade value or a team grade. That is what
commit 79a6362 removed as cosmetic, and docs/adr/0003 explains why.
"""

import logging
from collections import defaultdict
from statistics import median
from typing import Any, Dict, List, Optional

from ..cache import ROSTER_TTL, CacheManager
from ..lineup import eligible_positions, starting_slots
from ..providers.base import FantasyProvider
from ..providers.normalized import NormLeague, NormProjection, NormTeam
from ..sleeper_client import SleeperAPIError
from .lineup_tools import OUT_STATUSES, RISKY_STATUSES, _platform_error

logger = logging.getLogger(__name__)

#: How far ahead bye exposure is reported.
BYE_HORIZON = 18


class IntelTools:
    def __init__(
        self, providers: Dict[str, FantasyProvider], cache: CacheManager
    ) -> None:
        self.providers = providers
        self.cache = cache

    async def scout_league(
        self,
        league_id: str,
        season: str,
        week: int,
        platform: str = "sleeper",
        focus_team_id: Optional[str] = None,
    ) -> dict:
        provider = self.providers.get(platform)
        if provider is None:
            return _platform_error(platform, self.providers)

        cache_key = (
            f"intel:scout:{platform}:{league_id}:{season}:{week}:{focus_team_id or '-'}"
        )
        cached_result = self.cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            league = await provider.get_league(league_id, season, week)
            projections = await provider.get_projections(league, week)
            result = self._build(league, projections, week, focus_team_id)
            self.cache.set(cache_key, result, ROSTER_TTL)
            return result

        except ValueError as e:
            return {"error": str(e), "suggestions": ["Check the league ID"]}
        except SleeperAPIError as e:
            logger.error(f"API error scouting league {league_id}: {e}")
            return {
                "error": f"Failed to scout league: {e}",
                "retry_after": getattr(e, "retry_after", None),
            }
        except Exception as e:
            logger.error(f"Unexpected error scouting league: {e}")
            return {
                "error": "An unexpected error occurred while scouting the league",
                "suggestions": ["Try again in a few moments"],
            }

    def _build(
        self,
        league: NormLeague,
        projections: Dict[str, NormProjection],
        week: int,
        focus_team_id: Optional[str],
    ) -> dict:
        positions = self._started_positions(league)
        unscored: List[Dict[str, Any]] = []

        teams = [
            self._team_report(team, projections, positions, week, unscored)
            for team in league.teams
        ]

        medians = {
            position: round(
                median(
                    [
                        t["positional_strength"][position]["starter_points"]
                        for t in teams
                    ]
                ),
                2,
            )
            for position in positions
            if teams
        }

        # Within-league ranks, and the gap that justifies calling something a
        # weakness. Both operands stay in the output.
        for position in positions:
            ordered = sorted(
                teams,
                key=lambda t: t["positional_strength"][position]["starter_points"],
                reverse=True,
            )
            for rank, team in enumerate(ordered, start=1):
                cell = team["positional_strength"][position]
                cell["rank"] = rank
                cell["gap_to_median"] = round(
                    cell["starter_points"] - medians.get(position, 0.0), 2
                )

        for team in teams:
            strength = team["positional_strength"]
            team["weaknesses"] = [
                {
                    "position": position,
                    "rank": cell["rank"],
                    "gap_to_median": cell["gap_to_median"],
                    "starter_points": cell["starter_points"],
                }
                for position, cell in sorted(
                    strength.items(), key=lambda kv: kv[1]["rank"], reverse=True
                )
                if cell["gap_to_median"] < 0
            ][:3]
            team["surpluses"] = [
                {
                    "position": position,
                    "rank": cell["rank"],
                    "gap_to_median": cell["gap_to_median"],
                    "startable_depth": cell["startable_depth"],
                }
                for position, cell in sorted(
                    strength.items(), key=lambda kv: kv[1]["rank"]
                )
                if cell["gap_to_median"] > 0 and cell["startable_depth"] > 0
            ][:3]

        result: Dict[str, Any] = {
            "platform": league.platform,
            "league_id": league.league_id,
            "league_name": league.name,
            "season": league.season,
            "week": week,
            "scoring": f"league_settings ({league.scoring.format})",
            "positions": positions,
            "league_medians": medians,
            "teams": teams,
            "unscored_players": unscored,
            "notes": [
                "Positional strength is projected points for this week in this "
                "league's own scoring; rank and gap_to_median are within-league.",
                "Trade fits state one team's measured surplus against another's "
                "measured need. They are not trade values.",
            ],
        }

        if focus_team_id:
            result["trade_fits"] = self._trade_fits(teams, str(focus_team_id))
        return result

    @staticmethod
    def _started_positions(league: NormLeague) -> List[str]:
        positions: List[str] = []
        for slot in starting_slots(league.roster_slots):
            for position in sorted(eligible_positions(slot)):
                if position not in positions:
                    positions.append(position)
        return positions

    def _team_report(
        self,
        team: NormTeam,
        projections: Dict[str, NormProjection],
        positions: List[str],
        week: int,
        unscored: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        by_position: Dict[str, List[float]] = defaultdict(list)
        injuries: List[Dict[str, Any]] = []
        bye_counts: Dict[int, List[str]] = defaultdict(list)
        starter_uids = {p.uid for p in team.starters}

        for player in team.all_players:
            projection = projections.get(player.uid)
            if projection is None:
                unscored.append(
                    {
                        "team_id": team.team_id,
                        "uid": player.uid,
                        "name": player.name,
                        "position": player.position,
                        "reason": "no projection row for this week",
                    }
                )
            elif player.position in positions:
                by_position[player.position].append(projection.points or 0.0)

            if player.bye_week and player.bye_week <= BYE_HORIZON:
                if player.uid in starter_uids:
                    bye_counts[player.bye_week].append(player.position)

            if player.injury_status in OUT_STATUSES | RISKY_STATUSES:
                injuries.append(
                    {
                        "uid": player.uid,
                        "name": player.name,
                        "position": player.position,
                        "status": player.injury_status,
                        "is_starter": player.uid in starter_uids,
                        "projected_points": projection.points if projection else None,
                    }
                )

        strength = {}
        for position in positions:
            points = sorted(by_position.get(position, []), reverse=True)
            strength[position] = {
                "starter_points": round(points[0], 2) if points else 0.0,
                "depth_points": round(sum(points[1:3]), 2),
                "rostered": len(points),
                # Anyone beyond the best at the position who still projects
                # above half of that best -- a measured, stated threshold.
                "startable_depth": sum(
                    1 for p in points[1:] if points and p >= points[0] * 0.5
                ),
            }

        return {
            "team_id": team.team_id,
            "display_name": team.display_name,
            "owner_name": team.owner_name,
            "record": (
                f"{team.wins}-{team.losses}"
                if team.wins is not None and team.losses is not None
                else None
            ),
            "points_for": team.points_for,
            "points_against": team.points_against,
            "roster_size": len(team.all_players),
            "positional_strength": strength,
            "bye_exposure": [
                {
                    "week": bye_week,
                    "starters_on_bye": len(slots),
                    "positions": sorted(slots),
                }
                for bye_week, slots in sorted(bye_counts.items())
                if bye_week >= week
            ],
            "injury_exposure": sorted(
                injuries, key=lambda i: (not i["is_starter"], i["name"])
            ),
        }

    @staticmethod
    def _trade_fits(
        teams: List[Dict[str, Any]], focus_team_id: str
    ) -> List[Dict[str, Any]]:
        """Complementary-need matches, stated as surplus against need."""
        focus = next((t for t in teams if t["team_id"] == focus_team_id), None)
        if focus is None:
            return []

        my_needs = {w["position"] for w in focus["weaknesses"]}
        my_surplus = {s["position"] for s in focus["surpluses"]}

        fits = []
        for team in teams:
            if team["team_id"] == focus_team_id:
                continue
            their_needs = {w["position"] for w in team["weaknesses"]}
            their_surplus = {s["position"] for s in team["surpluses"]}

            they_need = sorted(my_surplus & their_needs)
            you_need = sorted(my_needs & their_surplus)
            if not (they_need and you_need):
                continue

            fits.append(
                {
                    "partner_team_id": team["team_id"],
                    "partner_name": team["display_name"],
                    "they_need": they_need,
                    "you_need": you_need,
                    "evidence": {
                        "their_rank_at_your_surplus": {
                            position: next(
                                w["rank"]
                                for w in team["weaknesses"]
                                if w["position"] == position
                            )
                            for position in they_need
                        },
                        "their_rank_at_your_need": {
                            position: next(
                                s["rank"]
                                for s in team["surpluses"]
                                if s["position"] == position
                            )
                            for position in you_need
                        },
                    },
                }
            )
        return fits
