"""The provider protocol every platform implements.

Narrow on purpose. Widening it is cheap later; unwinding a speculative
abstraction is not.
"""

from typing import Dict, List, Protocol, runtime_checkable

from .normalized import NormLeague, NormProjection


@runtime_checkable
class FantasyProvider(Protocol):
    """Read-only access to one platform's league data."""

    platform: str

    async def get_league(self, league_id: str, season: str, week: int) -> NormLeague:
        """Full league with every team's roster."""
        ...

    async def get_projections(
        self, league: NormLeague, week: int
    ) -> Dict[str, NormProjection]:
        """Projections for every player on any roster, keyed by uid.

        Players with no projection are simply absent -- callers must flag them
        rather than treat a missing projection as a zero.
        """
        ...

    async def close(self) -> None: ...


__all__: List[str] = ["FantasyProvider"]
