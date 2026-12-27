from datetime import datetime

import pandas as pd
import pytest

from dashboard.cloud_daily import TAIPEI, build_snapshot


def _snapshot(last_session: str, now: datetime) -> dict[str, object]:
    index = pd.bdate_range(end=last_session, periods=5)
    breadth = pd.DataFrame(
        {"breadth_rebound_score": 50.0, "down_ratio": 0.5, "coverage_ratio": 0.97}, index=index
    )
    futures = pd.DataFrame(
        {
            "foreign_direction_score": 50.0,
            "foreign_oi_ratio": 0.0,
            "foreign_oi_change_ratio": 0.0,
            "foreign_long_change_ratio": 0.0,
            "foreign_short_change_ratio": 0.0,
            "foreign_net_oi": 0.0,
        },
        index=index,
    )
    close = pd.Series(100.0, index=index, name="0050_adj_close")
    return build_snapshot(breadth, futures, close, now)


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 22, 20, 13, tzinfo=TAIPEI),
        datetime(2026, 12, 23, 3, 40, tzinfo=TAIPEI),
        datetime(2026, 12, 23, 11, 46, tzinfo=TAIPEI),
    ],
)
def test_same_session_stays_complete_when_fallback_runs_next_day(now: datetime) -> None:
    assert _snapshot("2026-12-22", now)["data_status"] == "資料完成"


def test_missing_latest_session_is_reported() -> None:
    now = datetime(2026, 12, 23, 20, 13, tzinfo=TAIPEI)
    assert _snapshot("2026-12-22", now)["data_status"] == "資料日期未齊"
