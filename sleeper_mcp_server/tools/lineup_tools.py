"""Start/sit optimization for one team.

Returns the comparison with its inputs attached -- projected points, who a
change displaces, injury status, opponent, bye state -- so the recommendation
is legible rather than oracular (docs/adr/0003).

Two behaviours are load-bearing:

* A player with no projection is never auto-started. A silent zero produces a
  confidently wrong benching, so those are excluded from the solver and
  reported in flags instead.
* Byes come from the NFL schedule, never from a missing projection row.
"""

import logging
from typing import Any, Dict, List, Optional

from ..cache import MATCHUP_LIVE_TTL, CacheManager
from ..lineup import ScoredPlayer, optimal_lineup, starting_slots
from ..providers.base import FantasyProvider
from ..providers.normalized import NormLeague, NormPlayer, NormProjection, NormTeam
from ..scoring import explain_score
from ..sleeper_client import SleeperAPIError

logger = logging.getLogger(__name__)

#: Statuses that make a player unstartable rather than merely risky.
OUT_STATUSES = frozenset({"Out", "IR", "PUP", "Suspended", "NA", "DNR"})
RISKY_STATUSES = frozenset({"Questionable", "Doubtful"})


class LineupTools:
    def __init__(
        self, providers: Dict[str, FantasyProvider], cache: CacheManager
    ) -> None:
        self.providers = providers
        self.cache = cache

    async def optimize_lineup(
        self,
        league_id: str,
        team_id: str,
        season: str,
        week: int,
        platform: str = "sleeper",
        include_questionable: bool = True,
    ) -> dict:
        provider = self.providers.get(platform)
        if provider is None:
            return _platform_error(platform, self.providers)

        cache_key = (
            f"lineup:optimal:{platform}:{league_id}:{team_id}:{season}:{week}"
            f":{int(include_questionable)}"
        )
        cached_result = self.cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            league = await provider.get_league(league_id, season, week)
            team = next((t for t in league.teams if t.team_id == str(team_id)), None)
            if team is None:
                return {
                    "error": f"Team '{team_id}' not found in league '{league_id}'",
                    "suggestions": [
                        "Use get_roster_user_mapping to list roster IDs",
                        f"This league has teams: "
                        f"{', '.join(t.team_id for t in league.teams)}",
                    ],
                }

            projections = await provider.get_projections(league, week)
            result = self._build(league, team, projections, week, include_questionable)
            self.cache.set(cache_key, result, MATCHUP_LIVE_TTL)
            return result

        except ValueError as e:
            return {"error": str(e), "suggestions": ["Check the league ID"]}
        except SleeperAPIError as e:
            logger.error(f"API error optimizing lineup for {league_id}/{team_id}: {e}")
            return {
                "error": f"Failed to optimize lineup: {e}",
                "retry_after": getattr(e, "retry_after", None),
            }
        except Exception as e:
            logger.error(f"Unexpected error optimizing lineup: {e}")
            return {
                "error": "An unexpected error occurred while optimizing the lineup",
                "suggestions": ["Try again in a few moments"],
            }

    def _build(
        self,
        league: NormLeague,
        team: NormTeam,
        projections: Dict[str, NormProjection],
        week: int,
        include_questionable: bool,
    ) -> dict:
        slots = starting_slots(league.roster_slots)
        weights = league.scoring.stat_weights
        flags: List[Dict[str, Any]] = []

        candidates: List[ScoredPlayer] = []
        for player in [*team.starters, *team.bench]:
            projection = projections.get(player.uid)
            reason = self._unstartable(player, projection, week, include_questionable)
            if reason:
                flags.append(reason)
                continue
            assert projection is not None  # _unstartable rejects a missing one
            candidates.append(
                ScoredPlayer(
                    player_id=player.uid,
                    name=player.name,
                    position=player.position,
                    points=projection.points or 0.0,
                    positions=player.positions or frozenset({player.position}),
                    on_bye=projection.on_bye,
                    injury_status=player.injury_status,
                )
            )

        solution = optimal_lineup(candidates, slots)
        by_uid = {p.uid: p for p in team.all_players}
        current = self._current_lineup(team, slots, projections)

        optimal_uids = {a.player.player_id for a in solution.assignments if a.player}
        current_uids = {p["uid"] for p in current["slots"] if p["uid"]}

        changes = []
        for assignment in solution.assignments:
            player = assignment.player
            if player is None or player.player_id in current_uids:
                continue
            projection = projections.get(player.player_id)
            displaced = self._displaced(
                current, assignment.slot, optimal_uids, projections
            )
            changes.append(
                {
                    "action": "start",
                    "slot": assignment.slot,
                    "player": self._describe(by_uid.get(player.player_id), projection),
                    "projected_points": player.points,
                    "over": displaced,
                    "why": [
                        {"stat": stat, "points": round(value, 2)}
                        for stat, value in explain_score(
                            projection.stats if projection else {}, weights
                        )
                    ],
                }
            )

        return {
            "platform": league.platform,
            "league_id": league.league_id,
            "league_name": league.name,
            "team_id": team.team_id,
            "team_name": team.display_name,
            "season": league.season,
            "week": week,
            "scoring": f"league_settings ({league.scoring.format})",
            "current_lineup": current,
            "optimal_lineup": {
                "slots": [
                    {
                        "slot": a.slot,
                        "uid": a.player.player_id if a.player else None,
                        "name": a.player.name if a.player else None,
                        "position": a.player.position if a.player else None,
                        "projected_points": a.player.points if a.player else None,
                    }
                    for a in solution.assignments
                ],
                "projected_total": round(solution.total, 2),
            },
            "delta": round(solution.total - current["projected_total"], 2),
            "changes": changes,
            "flags": flags,
            "caveats": [
                "Projections are Sleeper/Rotowire consensus, refreshed through the "
                "week; they are an input, not a verdict.",
                "Players with no projection are never auto-started -- see flags.",
                (
                    "Questionable players are included; pass "
                    "include_questionable=false to exclude them."
                    if include_questionable
                    else "Questionable players were excluded from consideration."
                ),
            ],
        }

    def _unstartable(
        self,
        player: NormPlayer,
        projection: Optional[NormProjection],
        week: int,
        include_questionable: bool,
    ) -> Optional[Dict[str, Any]]:
        """Why a player cannot be considered, or None if they can."""
        if projection is None:
            return {
                "kind": "no_projection",
                "uid": player.uid,
                "name": player.name,
                "message": (
                    "No projection available; excluded from the lineup rather than "
                    "scored as zero."
                ),
            }
        if projection.on_bye or player.bye_week == week:
            return {
                "kind": "bye",
                "uid": player.uid,
                "name": player.name,
                "nfl_team": player.nfl_team,
                "message": f"{player.nfl_team or 'Team'} is on bye in week {week}.",
            }
        status = player.injury_status
        if status in OUT_STATUSES:
            return {
                "kind": "injury",
                "uid": player.uid,
                "name": player.name,
                "status": status,
                "message": f"Listed {status}; excluded.",
            }
        if status in RISKY_STATUSES and not include_questionable:
            return {
                "kind": "injury",
                "uid": player.uid,
                "name": player.name,
                "status": status,
                "message": f"Listed {status}; excluded by include_questionable=false.",
            }
        return None

    @staticmethod
    def _describe(
        player: Optional[NormPlayer], projection: Optional[NormProjection]
    ) -> Dict[str, Any]:
        if player is None:
            return {}
        return {
            "uid": player.uid,
            "name": player.name,
            "position": player.position,
            "nfl_team": player.nfl_team,
            "opponent": projection.opponent if projection else None,
            "injury_status": player.injury_status,
        }

    def _current_lineup(
        self,
        team: NormTeam,
        slots: List[str],
        projections: Dict[str, NormProjection],
    ) -> Dict[str, Any]:
        rows = []
        total = 0.0
        for index, slot in enumerate(slots):
            player = team.starters[index] if index < len(team.starters) else None
            projection = projections.get(player.uid) if player else None
            points = projection.points if projection else None
            if points:
                total += points
            rows.append(
                {
                    "slot": slot,
                    "uid": player.uid if player else None,
                    "name": player.name if player else None,
                    "position": player.position if player else None,
                    "projected_points": points,
                    "injury_status": player.injury_status if player else None,
                    "on_bye": bool(projection.on_bye) if projection else None,
                }
            )
        return {"slots": rows, "projected_total": round(total, 2)}

    @staticmethod
    def _displaced(
        current: Dict[str, Any],
        slot: str,
        optimal_uids: set,
        projections: Dict[str, NormProjection],
    ) -> Optional[Dict[str, Any]]:
        """The starter this change benches, if any."""
        for row in current["slots"]:
            if row["slot"] == slot and row["uid"] and row["uid"] not in optimal_uids:
                return {
                    "uid": row["uid"],
                    "name": row["name"],
                    "projected_points": row["projected_points"],
                }
        return None


def _platform_error(platform: str, providers: Dict[str, Any]) -> dict:
    if platform == "espn":
        return {
            "error": "ESPN is not configured on this server.",
            "suggestions": [
                "Set ESPN_S2 and ESPN_SWID in the server's environment",
                "Both cookies must be copied from a browser logged into ESPN Fantasy",
                "Sleeper tools work without any credentials",
            ],
        }
    return {
        "error": f"Unknown platform '{platform}'",
        "suggestions": [f"Available platforms: {', '.join(sorted(providers))}"],
    }
