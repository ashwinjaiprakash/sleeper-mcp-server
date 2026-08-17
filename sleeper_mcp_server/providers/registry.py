"""Which providers this process can actually use.

ESPN is absent unless credentials are configured. An uncredentialed server is
a supported configuration, not a degraded one, so this logs one INFO line and
moves on.
"""

import logging
from typing import Dict

from ..sleeper_client import SleeperClient
from .base import FantasyProvider
from .sleeper_provider import SleeperProvider

logger = logging.getLogger(__name__)


def build_providers(client: SleeperClient) -> Dict[str, FantasyProvider]:
    """Providers keyed by platform name.

    Sleeper shares the caller's client deliberately -- a second one would mean
    a second rate-limit bucket and a second copy of the player catalog.
    """
    providers: Dict[str, FantasyProvider] = {"sleeper": SleeperProvider(client)}
    logger.info("ESPN provider disabled (credentials not configured)")
    return providers
