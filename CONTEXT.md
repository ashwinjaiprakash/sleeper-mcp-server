# CONTEXT

Domain vocabulary for `sleeper-mcp-server`. Output and code should use these terms as
defined here. A term that is missing is a signal — either invented language, or a real gap
worth recording.

See `docs/adr/` for the decisions behind these.

## Platforms and access

**Platform** — a fantasy football service that hosts leagues: Sleeper or ESPN. Sleeper is
read without credentials; ESPN private leagues need `espn_s2` + `SWID` browser cookies.

**Provider** — the adapter that turns one platform's API into the normalized model. See
ADR-0001. `SleeperProvider` shares the process's single `SleeperClient`.

**Normalized league** (`NormLeague`) — a platform-independent view of a league: teams,
rosters, roster slots, scoring, current week. What analysis tools consume.

**Legacy tool dicts** — the hand-shaped dicts returned by the original 13 MCP tools. These
are effectively the public contract and are deliberately *not* normalized.

## League structure

**Roster** — every player a team holds: starters, bench, reserve/IR, taxi.

**Slot** — one starting-lineup position a league requires (`QB`, `RB`, `WR`, `TE`, `FLEX`,
`SUPER_FLEX`, `K`, `DEF`), plus non-starting `BN` / `IR` / `TAXI`. A league's
`roster_positions` is an ordered list of these.

**Eligibility** — which positions may fill a slot. Fantasy eligibility sets are *nested*
(every FLEX-eligible set contains the dedicated ones), which is why greedy-by-scarcity
lineup assignment is optimal here.

**Scoring settings** — the league's own points-per-stat mapping. The reason a tool's answer
is specific to *this* league rather than generic advice.

## Data

**Stat line** — a dict of stat key → value for one player in one week. Sleeper's vocabulary
is canonical internally (ADR-0003).

**Projection** — a forecast stat line, sourced from RotoWire via Sleeper. One request
returns every NFL player for a week.

**ADP** — average draft position, per scoring format (`adp_ppr`, `adp_half_ppr`, `adp_std`,
`adp_2qb`, `adp_rookie`, `adp_dynasty_*`).

**Bye week** — the week an NFL team does not play. Derived from the NFL schedule, never from
a player's absence from a projections payload: absence and bye are different failure modes.

**Bye exposure** — how many of a team's starters idle in a given future week.

## Analysis

**Evidence tool** — a tool that returns measured quantities with their inputs visible, and
lists what it could not score. The opposite is a *cosmetic tool*, which computes an
authoritative-looking number from arbitrary weights. See ADR-0003 and commit `79a6362`.

**Bench regret** — points a manager left on the bench, computed after the fact from actual
per-player scoring.

**Trade fit** — a complementary-need match: one team's measured surplus at a position
against another's measured need. Deliberately not a trade *value*.
