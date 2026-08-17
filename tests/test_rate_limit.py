import asyncio
import time

import pytest

from sleeper_mcp_server.sleeper_client import SleeperClient


@pytest.mark.asyncio
async def test_concurrent_waits_are_serialized_by_the_minimum_gap():
    """Three concurrent callers must not collapse into one burst.

    Before the lock, all three read the same _last_request_time, computed the
    same (zero) wait, and fired together.
    """
    client = SleeperClient(rate_limit_delay=0.2)
    try:
        # Prime _last_request_time so the first caller also has to wait.
        await client._wait_for_rate_limit()

        start = time.monotonic()
        await asyncio.gather(*(client._wait_for_rate_limit() for _ in range(3)))
        elapsed = time.monotonic() - start
    finally:
        await client.close()

    # Three sequential 0.2s gaps.
    assert elapsed >= 0.6


@pytest.mark.asyncio
async def test_request_count_is_not_lost_under_concurrency():
    """The counter increments once per caller, not once per scheduling race."""
    client = SleeperClient(rate_limit_delay=0.0)
    try:
        await asyncio.gather(*(client._wait_for_rate_limit() for _ in range(10)))
    finally:
        await client.close()

    assert client._request_count == 10
