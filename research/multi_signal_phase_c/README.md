# Phase C — exploratory research

See [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md) for the development prompt and locked research scope. Apply these additions at repository root on a clean branch based on `b1e92486d5d49c497d8443877854140bcd0d8f2a`. No production files are modified. Do not commit/push before authorization. For a local review, `git apply --check phase_c.patch` and `git apply phase_c.patch` (from the parent repository).

## Run

After authorized push, open `notebooks/Phase_C_Signal_Timing_Regime_Study.ipynb` from the research branch in Colab and set its reviewed full commit SHA. First code cell concentrates Drive mount, source/path checks, secrets, authentication and version sync. Default smoke includes the entire formal baseline but only the last 100 Phase A events; pilot uses 2024 onward. Validation uses all Phase A events with a verified source hash; full additionally requires separately reviewed historic official sessions. A non-smoke run requires explicit approval. The first version fetches canonical adjusted Open/Close using the existing FinLab price loader. High/Low and ATR/ADX are deferred. No write to the production Sheet or mail service occurs.

CLI uses explicit CSV, frozen payload and session file, and an existing archive root:

```sh
python -m research.multi_signal_phase_c.runner --events /path/signal_events.csv --payload /path/work_site_payload.json --prices /path/prices.csv --sessions /path/sessions.csv --archive-root /path/PhaseC --pin REVIEWED_FULL_SHA --mode smoke
```

Use `--events-sha` with a separately verified SHA256 for validation/full. `--calendar-verified` records user attestation, not independent verification by this runner. Never substitute weekday arithmetic. Historical price proxy is a limitation. No silent fills. Outputs are timestamped and retain raw snapshots and hashes.

## Tests

`python -m pytest tests-python/test_phase_c_timing.py -q` — synthetic smoke only. Before remote delivery, run the complete repo test suite on Python 3.11 and inspect git diff/secret exclusions. The local draft has not executed Colab, real-data C0, full CI, or confirmatory C4. The existing CI includes `tests-python/**` for PRs, so the new test file should trigger it once an authorized PR exists. Separate manual research CI and expanded version-sync tests are pending. Existing repository requirements and AGENTS.md remain unchanged; this research-specific protocol adds scoped constraints.

Do not interpret the results as actionable signals, change weights or update the canonical registry. C4, untouched OOS, independent PIT/calendar checks, archived old-price reconciliation and complete Google Sheet ledger export remain pending.

## Draft update
Paired shift +1 vs 0 is reported with equal-date means and exploratory calendar-year cluster bootstrap (minimum five year clusters). HAC, FDR, regime interaction inference, purge/embargo and confirmatory OOS remain pending. Source event CSV hash independently captured from the existing Phase A Drive file. Notebook pins the reviewed code commit in a subsequent notebook-only commit. No production changes.

## v4 frozen replay

The 2026-07-10 Bavi typhoon closure is explicitly configured (https://www.cna.com.tw/news/afe/202607090360.aspx). The replay accepts this one documented stale session in the unverified archived calendar; unexpected gaps fail closed. 2025 ETF suspension remains separate. The 2026 calendar is reconciled against observed price coverage through 2026-12-08, not claimed independently certified for all dates. Formal common-event regime coverage must be 68/68. The notebook reuses the immutable 2026-12-11 v3 raw snapshot and checks all four SHA-256 hashes before running. No FinLab calls or production signal changes. Local regression: 72/72 baseline, 6,985 historical events, 6,968 common events, 9 synthetic tests in local subset. Full CI and notebook replay are separate gates.
