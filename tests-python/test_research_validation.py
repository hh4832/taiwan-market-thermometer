"""Research outcomes: scope-aware scoring, no look-ahead, idempotent backfill."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from dashboard.google_sheet_service import sync_research_validation
from dashboard.research_validation import (
    RESEARCH_VALIDATION_COLUMNS,
    build_research_validation,
    research_performance_lines,
    summarize_research_validation,
)
from dashboard.signal_engine import events_from_frame, is_production_vote

RUN = Path(__file__).resolve().parents[1] / "tests/fixtures/daily-report-2026-11-04/run"
SESSIONS = pd.bdate_range("2026-12-01", periods=30)
OPEN = pd.Series(100.0, index=SESSIONS)


def _template():
    ledger = events_from_frame(pd.read_csv(RUN / "signal_events.csv"))
    return next(e for e in ledger if e.matched and e.evaluation_status == "MATCHED"
                and e.research_status == "RETEST" and not is_production_vote(e))


def _event(day=0, scope="absolute", direction="bullish", horizon=2, **changes):
    signal_date = str(SESSIONS[day].date())
    values = dict(
        signal_id="custom_research", economic_signal_id="custom", signal_date=signal_date,
        source_data_date=signal_date, horizon=horizon, target_date=str(SESSIONS[day + horizon].date()),
        evidence_scope=scope, direction=direction, research_status="RETEST",
        historical_mean_return=0.01, relative_mean_return=-0.02, event_origin="PRODUCTION",
    )
    return replace(_template(), **{**values, **changes})


def _build(events, close=101.0, as_of=SESSIONS[-1]):
    prices = close if isinstance(close, pd.Series) else pd.Series(close, index=SESSIONS)
    return build_research_validation(tuple(events), OPEN, prices, SESSIONS, as_of_date=as_of)


def test_relative_weak_can_hit_while_market_rises():
    # Baseline is 1% - (-2%) = 3%. The market gains 1%, i.e. 2 pp below baseline.
    row = _build([_event(scope="relative", direction="bearish")]).iloc[0]
    assert row["actual_return"] == pytest.approx(0.01)
    assert row["baseline_return"] == pytest.approx(0.03)
    assert row["excess_return"] == pytest.approx(-0.02)
    assert row["outcome"] == "HIT"


def test_absolute_bearish_misses_the_same_rise():
    row = _build([_event(direction="bearish")]).iloc[0]
    assert row["outcome"] == "MISS"
    assert pd.isna(row["baseline_return"])


def test_missing_baseline_is_not_scored_against_zero():
    row = _build([_event(scope="relative", relative_mean_return=None)]).iloc[0]
    assert row["maturity"] == "MATURED" and row["outcome"] == "BASELINE_UNAVAILABLE"


def test_future_target_is_pending_and_ignores_future_prices():
    row = _build([_event()], as_of=SESSIONS[1]).iloc[0]
    assert row["outcome"] == "PENDING" and pd.isna(row["actual_return"])


def test_missing_price_and_superseded_target_are_unavailable():
    close = pd.Series(101.0, index=SESSIONS)
    close.iloc[2] = float("nan")
    assert _build([_event()], close).iloc[0]["outcome"] == "DATA_UNAVAILABLE"
    moved = _event(target_date=str(SESSIONS[5].date()))
    assert _build([moved]).iloc[0]["outcome"] == "DATA_UNAVAILABLE"


def test_formal_rejected_and_unmatched_events_are_excluded():
    formal = _event(research_status="RETAINED")
    assert is_production_vote(formal)
    unmatched = _event(matched=False, evaluation_status="VALID_NO_SIGNAL")
    frame = _build([formal, _event(day=1, research_status="REJECTED"), unmatched])
    assert frame.empty and list(frame.columns) == RESEARCH_VALIDATION_COLUMNS


def test_summary_deduplicates_variants_and_separates_overlap_and_direction():
    events = [
        _event(day=0), _event(day=1),  # one overlapping episode
        _event(day=0, signal_id="custom_variant"),  # robustness variant, same hypothesis
        _event(day=0, direction="bearish", signal_id="other", economic_signal_id="other"),
    ]
    summary = summarize_research_validation(_build(events)).set_index("direction")
    assert summary.loc["bullish", ["matured", "hit", "episodes", "episode_hit"]].tolist() == [2, 2, 1, 1]
    assert summary.loc["bearish", ["matured", "hit"]].tolist() == [1, 0]


def test_performance_lines_distinguish_unavailable_from_empty():
    assert "資料不可用" in research_performance_lines(None)[0]
    assert "無紀錄" in research_performance_lines(_build([]))[0]
    lines = research_performance_lines(_build([_event(scope="relative", direction="bearish")]))
    assert "相對偏弱：1/1" in lines[0] and "不計票" in lines[0]


class _Sheet:
    def __init__(self):
        self.values = [RESEARCH_VALIDATION_COLUMNS]

    def get_all_values(self):
        return [[str(cell) for cell in row] for row in self.values]

    def update(self, matrix, *_args, **_kwargs):
        self.values = matrix

    def freeze(self, rows):
        pass


def test_sheet_rerun_is_idempotent_and_pending_row_matures_in_place():
    sheet, outcome = _Sheet(), RESEARCH_VALIDATION_COLUMNS.index("outcome")
    sync_research_validation(sheet, _build([_event()], as_of=SESSIONS[1]))
    assert sheet.values[1][outcome] == "PENDING"
    for _ in range(2):
        sync_research_validation(sheet, _build([_event()]))
        assert len(sheet.values) == 2 and sheet.values[1][outcome] == "HIT"
