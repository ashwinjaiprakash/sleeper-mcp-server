# ADR-0003: Sleeper's stat vocabulary is canonical; evidence over verdicts

## Status

Accepted — 2026-08-17

## Context

Scoring a projection against a league's settings requires both sides to speak the same stat
vocabulary. Sleeper's weekly projections payload keys its `stats` dict with **exactly** the
keys used in a league's `scoring_settings` (`rec`, `rec_yd`, `pass_td`, `bonus_rec_te`,
`pts_allow_14_20`, `fum_lost`, …). Custom-scored projected points is therefore a dot product
of two dicts that already agree.

ESPN expresses scoring as numeric `statId` items, in a different vocabulary.

Separately: commit `79a6362` removed `tools/trade_tools.py` (739 lines) as "cosmetic trade
tools and dead trade code", and `tests/test_server_integration.py` now asserts
`analyze_trade_targets` and `evaluate_roster_needs` do not return. The failure mode was
computing authoritative-looking numbers from arbitrary weights.

## Decision

**1. Sleeper's stat vocabulary is the canonical internal dialect.** `NormScoring.stat_weights`
is keyed in it. `EspnProvider` translates ESPN's `statId` scoring items into it. We do not
invent a third, "neutral" vocabulary — no data source speaks one, so it would add a
translation on both sides and buy nothing.

**2. Tools return evidence, not verdicts.** A tool may rank by a quantity it actually
measured and must show that quantity's inputs. A tool may not invent a quantity.

Concretely:

- The scouting tool reports positional strength as projected points **in that league's own
  scoring**, with within-league rank and gap-to-median. It surfaces surplus and need and
  lets the caller reason. It does **not** emit a trade value or a team grade.
- The optimizer returns each recommendation with its projected points, the player it
  displaces, and a `why` breakdown of the largest scoring contributions.
- The draft board reports value-vs-ADP as a stated subtraction with both operands visible,
  not as a proprietary score.
- Anything a tool could not score is listed explicitly (`unscored_players`, `flags`), never
  silently defaulted. A silently zeroed player becomes a confidently wrong benching.

## Consequences

- Scoring is correct for TE-premium, superflex, and other non-standard leagues, because it
  reads the league's own settings instead of assuming PPR. This is the main thing that
  distinguishes these tools from generic fantasy advice.
- `score_stat_line` and `explain_score` are pure functions with no I/O, so the hardest logic
  in the package is testable without mocks.
- The ESPN scoring-item translation table is the fiddly part and gets its own fixture-based
  test. Where translation is not worth it, `EspnProvider` may report ESPN's own projected
  points with `scoring_source: "platform_projected_points"` and omit the `why` field, rather
  than fake a breakdown it cannot derive.
- Reviewers have a concrete test to apply: *does this number have visible operands?* If not,
  it is the thing `79a6362` deleted.
