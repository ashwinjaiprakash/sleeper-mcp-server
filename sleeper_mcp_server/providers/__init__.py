"""Platform providers: normalized reads over Sleeper and (later) ESPN.

See docs/adr/0001-platform-adapter-seam.md.
"""

from .base import FantasyProvider
from .normalized import (
    NormLeague,
    NormPlayer,
    NormProjection,
    NormScoring,
    NormTeam,
    Platform,
)
from .registry import build_providers
from .sleeper_provider import SleeperProvider

__all__ = [
    "FantasyProvider",
    "NormLeague",
    "NormPlayer",
    "NormProjection",
    "NormScoring",
    "NormTeam",
    "Platform",
    "SleeperProvider",
    "build_providers",
]
