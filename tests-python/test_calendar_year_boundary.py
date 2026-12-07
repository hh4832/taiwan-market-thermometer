from __future__ import annotations

import logging
import pandas as pd
import pytest

from dashboard.trading_calendar import (
    configured_holidays, expected_latest_trading_date, extend_future_sessions,
    official_sessions, target_session,
)


@pytest.mark.parametrize("date,expected", [
    ("2026-12-03", "2027-01-04"),
    ("2026-12-04", "2027-01-05"),
    ("2026-12-31", "2027-01-29"),
])
def test_cross_year_c20(date, expected):
    sessions = extend_future_sessions([date])
    assert target_session(date, 20, sessions) == pd.Timestamp(expected)
    assert pd.Timestamp("2027-01-01") not in sessions


def test_lunar_new_year_sessions():
    sessions = official_sessions("2027-02-01", "2027-02-12")
    assert list(sessions.strftime("%Y-%m-%d")) == ["2027-02-01", "2027-02-11", "2027-02-12"]


def test_coverage_thresholds(caplog):
    closed = configured_holidays()
    closed = closed[closed.year == 2026]
    with caplog.at_level(logging.WARNING):
        extend_future_sessions(["2026-11-04"], holidays=closed)
        assert "CALENDAR_COVERAGE_LOW" not in caplog.text
        extend_future_sessions(["2026-11-05"], holidays=closed)
        assert "39 future sessions" in caplog.text
        extend_future_sessions(["2026-12-02"], holidays=closed)
        assert "20 future sessions" in caplog.text
    with pytest.raises(LookupError, match="only 19 future sessions"):
        extend_future_sessions(["2026-12-03"], holidays=closed)


def test_calendar_cannot_jump_over_missing_year():
    closed = configured_holidays()
    closed = closed[closed.year == 2026].union(pd.DatetimeIndex(["2028-01-01"]))
    with pytest.raises(LookupError, match="only 18 future sessions"):
        extend_future_sessions(["2026-12-04"], holidays=closed)


def test_freshness_crosses_year_boundary():
    assert expected_latest_trading_date("2027-01-04 20:00+08:00", ["2026-12-31"]) == pd.Timestamp("2027-01-04")
