# Market Health Monitor v1 — read-only Phase E operationalization

**Research status:** exploratory / read-only shadow. This PR changes no registry thresholds, vote eligibility, deduplication, outcomes, positions or automated abstention. KNN/IQR engineering, shift, reversal and oversold cutoff optimization remain closed. No M1 calibrated degradation rule is activated.

## Why this monitor exists

There are three distinct questions: (1) data/ledger integrity, (2) market-state applicability, (3) observed performance. A market state beyond prior experience is a caution about external validity, **not** a proof of model failure. A lack of warning is not evidence that the forecast is accurate. The diagnostic module intentionally uses only the six prior Phase E features. Raw range and fixed empirical P1/P99 bands are separate observations. `CAUTION` is a descriptive union, **not the former E5 IQR/range rule**. It does not enter the signal engine.

## Current canonical scope (2026-12-11 published run)

| module | registry | eligible absolute formal variants | daily evaluation enabled |
|---|---:|---:|---:|
| Futures / divergence | 8 | 6 | 8 |
| Market breadth | 5 | 4 | 5 |
| Institutional spot | 21 | 7 | 21 |
| Options | 19 | 0 | 19 |
| Margin/short | 14 | 0 | 0 |
| Total | 67 | 17 | 53 |

Source: `public/data/work_site_payload.json`, data date 2026-12-11, run commit `7da13df9e6de933040c17b7fd0738e092c080658`. Eligibility is RETAINED, activation-ready, absolute evidence. Options are research-only relative evidence; margin/short remains activation-disabled. Formal variants are not daily vote counts. The 12/11 email had 2 bullish target-date votes from breadth; the four new PCR horizons were research-only. The email's mature ledger had 30/77 HIT (54 PRODUCTION rows, 23 BACKFILL rows); 8/20 most recent event rows. These are counts, not independent samples.

## Frozen reference and calculations

- Source: `phase_e_extension_20261214_research.zip` (`signal_specific_raw_ranges.csv`, `support_by_signal_state.csv` fixed bands, `expanded_event_features.csv`), `phase_e1b_e3_20261214/daily_features_e1b.csv` (source SHA256 `8cb46aefc86f5eb032e7a9e3d46d1be12036a295959eb4cc130fd7b5a27bf333`).
- 13,633 mature reference events, 59 exact registered research variants, 2015-06-01–2025-12-31. No event-level market history is added to the reference file. Each compact aggregate field `min:max:n_low:n_high` has min/max in units of 1e-8, outward rounded; n_low/high are non-overlapping counts in **P0–1/P99–100** for that exact feature and variant, not P5/P95. Reference SHA256 `0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646`. Registry blob `dbaa704d19fcf5c0ea004a900b3f004844137c15`, options candidate blob `117a79deae1d7ec5fc020c3d9c7d6adad2215168`. A reference version/hash mismatch yields UNKNOWN, never approximate ID matching.
- Return5/20, BIAS20, unannualized sample daily RV20, ER20, and Up ratio (up/(up+down), excluding flat). Adjusted 0050 prices; complete session windows required. Breadth requires the current canonical `breadth_quality_ok` flag; its universe comparability with the archived research and PIT are not independently validated. Missing input stays UNKNOWN. Fixed band cutpoints reproduce the archived empirical midrank bands; the UI shows bands, not an invented exact percentile.
- For a matched exact variant, compare its **signal date** to the frozen reference. `CAUTION` if a known feature is outside that variant's observed min/max or in the fixed extreme market tails. `UNKNOWN` for missing exact reference or missing values with no known caution. A caution and partial coverage can coexist. `NO_RANGE_ALERT` does not mean model validated. Counts are variant events, not votes or independent observations.
- Current signal views include today's matched variants and next target date evidence from the ledger. Retrospective covers visible matched ledger rows from 2026-09-01 to the run date, reconstructed with current historical data; not a claim that alerts were issued contemporaneously. The formal outcome is attached only to its exact historical-validation key. Relative/conditional research events never receive invented HIT/MISS.
- Performance rows are descriptive formal maturity counts and last 20 complete signal-date means, stratified by source and PRODUCTION/BACKFILL, with within-day averaging. Incomplete dates excluded from the rolling window, 20-day insufficient sample stays UNKNOWN. No empirical P5 trigger, false alarm calibration or automatic downgrade. This is not the final E7 M1 specification; no base-rate test in this PR.

## Retrospective: November 2026 — archived research, not live revised history

Phase E archive: 72 mature formal events / 27 HIT by 2026-12-09; November 27 events / 6 HIT over 11 trigger days. The table below applies the simplified raw-range / fixed-tail labeling to the archived five price features; Up ratio was missing for all 27 events. It is not the E5 IQR alert table.

| Signal date | Matured variants | HIT | Raw-range outside | P1/P99 any | Simplified CAUTION |
|---|---:|---:|---:|---:|---:|
| 11/05 | 3 | 0 | 3 | 3 | 3 |
| 11/06 | 3 | 0 | 3 | 3 | 3 |
| 11/09 | 6 | 2 | 5 | 6 | 6 |
| 11/10 | 3 | 1 | 0 | 3 | 3 |
| 11/13 | 2 | 1 | 2 | 2 | 2 |
| 11/16 | 3 | 0 | 2 | 0 | 2 |
| 11/23 | 1 | 0 | 0 | 1 | 1 |
| 11/24 | 1 | 1 | 1 | 1 | 1 |
| 11/25 | 3 | 0 | 3 | 3 | 3 |
| 11/26 | 1 | 1 | 1 | 1 | 1 |
| 11/30 | 1 | 0 | 1 | 1 | 1 |
| Total | 27 | 6 | 21 | 24 | 26 |

Futures: 18 events, 2 HIT; 13 raw-range outside, 17 simplified cautions. Breadth: 9 events, 4 HIT; 8 raw-range outside, 9 cautions. The remaining 11/16 futures bullish C1 has no known price warning but missing breadth, therefore UNKNOWN rather than normal. All 27 have partial feature coverage. On 11/06, Return20 ≈ −20.60%, fixed P0–1; futures bearish C1/C3/C5 had 3/1/1 historical nonoverlapping events in that tail, all concentrated within a limited historical regime. The simplified marker captures nearly every event in this stressed episode; **it cannot discriminate good/bad forecasts here and must not be used to abstain**. Existing E5 combined IQR/range had 22/27 warnings, not the same definition. Historical E6 absolute alert-vs-normal comparisons had no FDR-significant findings; futures −11.59 pp HIT estimate was imprecise. Options 2026 relative underperformance remains descriptive. Other modules' old research archives ended Sep/Oct, not November.

## Deployment and next work

A single optional checksummed `market_health.json` is calculated from the same cloud run inputs as the existing publication. Email and both dashboard consumers read the same projection. Legacy artifacts lacking health remain supported and display UNKNOWN. If this optional projection fails it must not change the canonical forecast or masquerade as zero warnings. Published health is tied to the run's actual data date and is included in archived Work Site payload. No new FinLab data requests or Gmail recipient changes are needed. Do not trigger a real email or merge before review/CI. Independent PIT/calendar/breadth reconstruction, actual cloud smoke run, baseline (base-rate and in-sample vs prospective) evaluation and frozen E7 M1 rule are still outstanding. Margin and options remain non-voting. Fubon strategy integration is out of scope.
