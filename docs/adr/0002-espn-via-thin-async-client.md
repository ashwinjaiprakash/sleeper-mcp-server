# ADR-0002: ESPN access via a thin async client, not `espn_api`

## Status

Accepted — 2026-08-17

## Context

ESPN private-league reads require two browser cookies, `espn_s2` and `SWID`, which cannot be
obtained programmatically. `cwendt94/espn-api` (MIT, PyPI `espn_api`) is the mature Python
library for this and is read-only.

The alternative is a thin async `httpx` client against ESPN's undocumented v3 read API. The
v1 feature set needs exactly three endpoints under
`lm-api-reads.fantasy.espn.com/apis/v3/games/ffl`:

- `?view=mSettings` — settings, scoring, roster slots
- `?view=mRoster&view=mTeam&scoringPeriodId={wk}` — all teams' rosters
- `?view=mMatchupScore&scoringPeriodId={wk}` — matchups

## Decision

Write `sleeper_mcp_server/espn_client.py` as a thin async client. Do not add `espn_api`.

Reasons specific to this codebase:

- **`espn_api` is synchronous with lazy blocking I/O inside attribute access.** Wrapping
  calls in `asyncio.to_thread` only protects the calls we remember to wrap; a lazy fetch
  behind an attribute blocks the event loop and surfaces in production. This package's
  entire runtime surface is async.
- **It has no rate limiting, retry, or cache**, so we would rebuild `_make_request`'s
  429/5xx/timeout backoff ladder anyway — on the outside of a library we do not control.
- It returns rich objects that we would translate into the normalized model regardless, so
  the mapping work is identical either way. Only the transport differs.
- Adding a synchronous dependency (which pulls `requests`) to a package whose runtime deps
  are four async-friendly libraries is an architectural regression.

## Consequences

- **The real cost:** ESPN's v3 API is undocumented and changes without notice. `espn_api`
  would have absorbed those breaks for us; now we absorb them.
- Mitigations: keep the client to the three endpoints above; parse through Pydantic with
  `extra="ignore"` so *added* fields never break us (only removed ones do); return the
  repo's standard `{"error", "suggestions"}` dicts rather than raising.
- **Escape hatch:** if ESPN's response shapes defeat us, fall back to `espn_api` behind
  `asyncio.to_thread` *inside `EspnProvider` only*. The ADR-0001 seam means nothing above it
  changes. This is the main reason to build the seam before the ESPN client.
- Map HTTP 401 to a distinct `EspnAuthError`. Expired cookies are the most common ESPN
  failure mode and deserve their own actionable message.

## Rejected

Automating cookie acquisition (headless browser login, prompting for an ESPN password). It
violates ESPN's terms, breaks constantly, and turns a read-only tool into something that
holds a user's credentials.
