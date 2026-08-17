"""Projection and draft-preparation tools.

The client already knew how to fetch projections; nothing exposed them. These
tools do, and score them in a league's own settings rather than assuming PPR.

Every number here shows its operands: value-vs-ADP is a stated subtraction of
two ranks, not a proprietary score. See docs/adr/0003.
"""

import logging
from typing import Any, Dict, List, Optional, Sequence

from ..cache import PROJECTIONS_TTL, CacheManager
from ..lineup import eligible_positions, starting_slots
from ..replacement import (
    group_points,
    replacement_points,
    replacement_ranks,
)
from ..scoring import explain_score, score_stat_line, scoring_format
from ..sleeper_client import SleeperAPIError, SleeperClient

logger = logging.getLogger(__name__)

DEFAULT_POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")

#: Sleeper omits an ADP for players it does not expect to be drafted.
UNDRAFTED_ADP = 999.0


class ProjectionTools:
    """Weekly projections and a season-long draft board."""

    def __init__(self, client: SleeperClient, cache: CacheManager) -> None:
        self.client = client
        self.cache = cache

    async def _league_scoring(self, league_id: str) -> Optional[Dict[str, float]]:
        league = await self.client.get_league(league_id)
        return dict(league.scoring_settings) if league else None

    @staticmethod
    def _league_positions(league: Any) -> List[str]:
        """Positions a league actually starts, from its roster_positions.

        A league with no K slot should not be shown kickers; a superflex league
        should weight quarterbacks differently. Reading the slots is the only
        way to get either right.
        """
        positions: List[str] = []
        for slot in starting_slots(list(league.roster_positions)):
            for position in sorted(eligible_positions(slot)):
                if position not in positions:
                    positions.append(position)
        return positions or list(DEFAULT_POSITIONS)

    async def get_player_projections(
        self,
        season: str,
        week: int,
        league_id: Optional[str] = None,
        positions: Optional[Sequence[str]] = None,
        limit: int = 50,
    ) -> dict:
        """Weekly projections, scored in a league's settings when given one."""
        if week < 1 or week > 22:
            return {
                "error": "Week number must be between 1 and 22",
                "suggestions": [
                    "Use weeks 1-18 for the regular season",
                    "Use weeks 19-22 for playoffs",
                ],
            }

        wanted = tuple(positions) if positions else DEFAULT_POSITIONS
        cache_key = (
            f"projections:week:{season}:{week}:{league_id or 'none'}"
            f":{','.join(sorted(wanted))}:{limit}"
        )
        cached_result = self.cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            weights: Optional[Dict[str, float]] = None
            if league_id:
                weights = await self._league_scoring(league_id)
                if weights is None:
                    return {
                        "error": f"League '{league_id}' not found",
                        "suggestions": ["Check the league ID with get_user_leagues"],
                    }

            index = await self.client.get_projections_index(season, week)

            players: List[Dict[str, Any]] = []
            for row in index.values():
                player = row.get("player") or {}
                position = player.get("position")
                if position not in wanted:
                    continue

                stats = row.get("stats") or {}
                entry = self._describe(row, player, stats, weights)
                if entry["projected_points"] is None:
                    continue
                players.append(entry)

            players.sort(key=lambda p: p["projected_points"], reverse=True)
            result = {
                "season": season,
                "week": week,
                "league_id": league_id,
                "scoring": self._scoring_label(weights),
                "positions": list(wanted),
                "players": players[:limit],
                "total_matching": len(players),
            }
            self.cache.set(cache_key, result, PROJECTIONS_TTL)
            return result

        except SleeperAPIError as e:
            logger.error(f"API error getting projections for {season} week {week}: {e}")
            return {
                "error": f"Failed to retrieve projections: {e}",
                "retry_after": getattr(e, "retry_after", None),
            }
        except Exception as e:
            logger.error(f"Unexpected error getting projections: {e}")
            return {
                "error": "An unexpected error occurred while retrieving projections",
                "suggestions": ["Try again in a few moments"],
            }

    async def get_draft_board(
        self,
        season: str,
        league_id: Optional[str] = None,
        positions: Optional[Sequence[str]] = None,
        limit: int = 100,
    ) -> dict:
        """Season-long projections joined to ADP, ranked, with value stated.

        The ADP column is chosen from the league's own reception value, because
        a half-PPR league drafting off a full-PPR board is being told the wrong
        thing about every pass catcher.
        """
        cache_key = (
            f"draft_board:{season}:{league_id or 'none'}"
            f":{','.join(sorted(positions)) if positions else 'auto'}:{limit}"
        )
        cached_result = self.cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            weights: Optional[Dict[str, float]] = None
            roster_positions: Optional[List[str]] = None
            num_teams = 0

            if league_id:
                league = await self.client.get_league(league_id)
                if league is None:
                    return {
                        "error": f"League '{league_id}' not found",
                        "suggestions": ["Check the league ID with get_user_leagues"],
                    }
                weights = dict(league.scoring_settings)
                roster_positions = list(league.roster_positions)
                num_teams = league.total_rosters
                default_positions = self._league_positions(league)
            else:
                default_positions = list(DEFAULT_POSITIONS)

            wanted = tuple(positions) if positions else tuple(default_positions)
            fmt = scoring_format(weights) if weights else "ppr"
            adp_key = f"adp_{fmt}"

            rows = await self.client.get_season_projections(season, list(wanted))

            players: List[Dict[str, Any]] = []
            for row in rows:
                player = row.get("player") or {}
                if player.get("position") not in wanted:
                    continue

                stats = row.get("stats") or {}
                entry = self._describe(row, player, stats, weights)
                if entry["projected_points"] is None:
                    continue

                adp = stats.get(adp_key)
                entry["adp"] = adp if adp and adp < UNDRAFTED_ADP else None
                entry["adp_column"] = adp_key
                players.append(entry)

            baselines = self._apply_replacement_level(
                players, roster_positions, num_teams
            )

            # Rank by value over replacement when we know the league's shape.
            # Raw points are not comparable across positions: in a one-QB
            # league the ninth-best quarterback is free and the ninth-best
            # running back is not.
            rank_key = "value_over_replacement" if baselines else "projected_points"
            players.sort(key=lambda p: p[rank_key], reverse=True)
            for rank, entry in enumerate(players, start=1):
                entry["projection_rank"] = rank

            drafted = [p for p in players if p["adp"] is not None]
            drafted.sort(key=lambda p: p["adp"])
            for rank, entry in enumerate(drafted, start=1):
                entry["adp_rank"] = rank
                # Stated subtraction, both operands visible: positive means the
                # projections like the player more than the draft room does.
                entry["value_vs_adp"] = rank - entry["projection_rank"]

            for entry in players:
                entry.setdefault("adp_rank", None)
                entry.setdefault("value_vs_adp", None)

            result = {
                "season": season,
                "league_id": league_id,
                "scoring": self._scoring_label(weights),
                "adp_column": adp_key,
                "ranked_by": rank_key,
                "positions": list(wanted),
                "replacement_level": baselines,
                "players": players[:limit],
                "total_matching": len(players),
                "undrafted_count": len(players) - len(drafted),
                "notes": self._board_notes(bool(baselines)),
            }
            self.cache.set(cache_key, result, PROJECTIONS_TTL)
            return result

        except SleeperAPIError as e:
            logger.error(f"API error building draft board for {season}: {e}")
            return {
                "error": f"Failed to retrieve season projections: {e}",
                "retry_after": getattr(e, "retry_after", None),
            }
        except Exception as e:
            logger.error(f"Unexpected error building draft board: {e}")
            return {
                "error": "An unexpected error occurred while building the draft board",
                "suggestions": ["Try again in a few moments"],
            }

    @staticmethod
    def _apply_replacement_level(
        players: List[Dict[str, Any]],
        roster_positions: Optional[List[str]],
        num_teams: int,
    ) -> Dict[str, float]:
        """Annotate each player with value over replacement, in place.

        Returns the per-position baselines, or {} when the league's shape is
        unknown and cross-position comparison would be guesswork.
        """
        if not roster_positions or num_teams < 2:
            return {}

        pools = group_points(players)
        ranks = replacement_ranks(pools, roster_positions, num_teams)
        baselines = replacement_points(pools, ranks)

        for entry in players:
            baseline = baselines.get(entry["position"])
            if baseline is None:
                entry["value_over_replacement"] = entry["projected_points"]
                entry["replacement_points"] = None
                continue
            entry["replacement_points"] = round(baseline, 2)
            entry["value_over_replacement"] = round(
                entry["projected_points"] - baseline, 2
            )

        return {
            position: round(points, 2) for position, points in sorted(baselines.items())
        }

    @staticmethod
    def _board_notes(has_replacement: bool) -> List[str]:
        notes = [
            "value_vs_adp = adp_rank - projection_rank; positive means the "
            "projections rank the player higher than the draft room does.",
            "Projections are Sleeper/Rotowire consensus and are an input, "
            "not a verdict.",
        ]
        if has_replacement:
            notes.insert(
                0,
                "Ranked by value_over_replacement = projected_points - "
                "replacement_points, where replacement is the worst player at "
                "that position still starting somewhere in the league. Raw "
                "points are not comparable across positions.",
            )
        else:
            notes.append(
                "No league_id given, so players are ranked on raw projected "
                "points, which overrates quarterbacks. Pass a league_id for "
                "scarcity-adjusted ranking."
            )
        return notes

    @staticmethod
    def _scoring_label(weights: Optional[Dict[str, float]]) -> str:
        if weights is None:
            return "sleeper_default_ppr"
        return f"league_settings ({scoring_format(weights)})"

    @staticmethod
    def _describe(
        row: Dict[str, Any],
        player: Dict[str, Any],
        stats: Dict[str, float],
        weights: Optional[Dict[str, float]],
    ) -> Dict[str, Any]:
        """One player's projection row, scored and flattened."""
        if weights:
            points: Optional[float] = round(score_stat_line(stats, weights), 2)
            why = [
                {"stat": stat, "points": round(value, 2)}
                for stat, value in explain_score(stats, weights)
            ]
        else:
            raw = stats.get("pts_ppr")
            points = round(raw, 2) if isinstance(raw, (int, float)) else None
            why = []

        name = " ".join(
            part for part in (player.get("first_name"), player.get("last_name")) if part
        )
        return {
            "player_id": str(row.get("player_id")),
            "name": name or str(row.get("player_id")),
            "position": player.get("position"),
            "team": row.get("team") or player.get("team"),
            "opponent": row.get("opponent"),
            "injury_status": player.get("injury_status"),
            "injury_notes": player.get("injury_notes"),
            "projected_points": points,
            "why": why,
        }
