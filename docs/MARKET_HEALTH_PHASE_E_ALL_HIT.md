# Phase E ALL / HIT reference extension

## Frozen data and verification

- Source: original phase_e_extension_20261214_research.zip; extracted expanded_event_features.csv and daily_features_e1b.csv.
- Fixed sample 2015-06-01 through 2025-12-31, HISTORY, matured, signal and exit before 2026-01-01, 13,633 events and 59 exact variants.
- Recomputed 354 ALL finite feature sample sizes, ranges, low/high non-overlapping event counts; reproduced frozen ALL CSV SHA-256 0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646 byte-for-byte.
- 24 absolute variants: 5,895 outcome-defined events, of which 3,551 HIT. 35 relative/conditional variants: outcome undefined, HIT UNKNOWN, no fabricated counts.
- Supplement SHA-256 ef2b340ed0a98186bff629608d0529c0462518e59fcc94bb914b5cb5d05826d8. Each feature stores ALL finite N, HIT finite N, outward-rounded HIT min/max at 1e-8, low-tail and high-tail non-overlap. Blank HIT values are undefined, not zero.
- The P1/P99 tails reuse the original fixed daily ECDF; greedy non-overlap uses entry > prior exit, separately by exact variant and feature.
- Reproduce: python scripts/export_market_health_hit_reference.py <extracted-zip-root> <output-dir>.

## Latest replay

Source run 20261214T201341+0800_49283514762, source Git commit ebf2acc89492da9442e1cdd7247bd0db882a787d, publication commit 793008da5cf97d73f8f690b006a99faff6b6a0f3. Nine current matched variant events, five formal-eligible and four research. Counts are event/feature observations, not votes; original as-of date and trigger feature values remain unchanged.

| Feature | ALL outside formal/research | HIT outside formal/research | ALL unknown formal/research | HIT unknown formal/research |
|---|---|---|---|---|
| return20 | 0/0 | 4/0 | 0/1 | 0/2 |
| return5 | 0/1 | 1/0 | 0/1 | 0/2 |
| bias20 | 0/1 | 0/1 | 0/1 | 0/2 |
| rv20 | 5/2 | 5/1 | 0/1 | 0/2 |
| er20 | 0/0 | 0/1 | 0/1 | 0/2 |
| up_ratio | 0/0 | 0/0 | 0/1 | 0/2 |

The Python live projection loads the checksum-verified supplement only after the original compatible ALL reference. The optional API legacy replay uses the same verified bytes and existing exact variant bounds; it is separately labeled and never edits the canonical payload. New production runs take precedence. Missing or incompatible data are UNKNOWN, and never cause the optional supplement to invalidate a forecast. The original ALL status remains unchanged, with independent HIT status.

This is an outcome-conditioned historical range, not a calibrated error predictor. A narrower interval can arise simply because the HIT subset has fewer observations; zero historical support is not proof of future failure. No change to production eligibility, research thresholds, formal votes, outcomes, execution, or delivery schedule.
