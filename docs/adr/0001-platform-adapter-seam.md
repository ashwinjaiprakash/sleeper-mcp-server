# ADR-0001: Platform adapter seam

## Status

Accepted — 2026-08-17

## Context

The server reads one Sleeper league. We want the same analysis — league scouting and
start/sit optimization — over an ESPN private league as well.

Two shapes were considered:

1. **Platform-specific tools** — `get_league_rosters` beside `espn_get_league_rosters`, and
   so on.
2. **A normalized internal model behind a `Platform`/`FantasyProvider` protocol**, with one
   set of analysis tools on top.

Option 1 fails on the features we actually want. "Scout every roster" and "optimize this
lineup" are the *same analysis* over two sources; duplicating them per platform doubles
exactly the code that carries the value. Both platforms also model the same domain — league
→ teams → rostered players → weekly matchup — so normalization is cheap.

The constraint is that the 13 existing tools return hand-shaped dicts that are effectively
the public MCP contract, and tests assert on them.

## Decision

Introduce a `sleeper_mcp_server/providers/` package with a `FantasyProvider` protocol, a
normalized model (`NormLeague`, `NormTeam`, `NormPlayer`, `NormProjection`, `NormScoring`),
and `SleeperProvider` / `EspnProvider` implementations.

**The seam is additive and sits underneath new tools only.** The existing 13 tools keep
calling `SleeperClient` directly and never learn `providers/` exists. New analysis tools
consume providers exclusively.

`SleeperProvider` shares the process's single `SleeperClient` instance rather than
constructing its own — two clients would mean two independent rate-limit buckets and two
copies of the ~14 MB player catalog.

Player identity is **not** resolved across platforms in v1. Each provider supplies its own
projections and each tool operates within one league on one platform. See ADR-0003 for the
measurement that forced this.

## Consequences

- Existing tools and their tests are untouched by ESPN work.
- Analysis tools are written once.
- The provider boundary is also the escape hatch: swapping the ESPN transport (see ADR-0002)
  changes nothing above `EspnProvider`.
- Cost: one more layer, and two representations of a Sleeper league (legacy dicts from the
  old tools, `NormLeague` from the provider) coexist. That is deliberate — collapsing them
  would mean rewriting the public tool contract.
- The package keeps the name `sleeper_mcp_server` despite becoming multi-platform. Renaming
  would break the console script, the installed distribution, `known_first_party`, coverage
  config, and every user's client configuration, for no functional gain.
