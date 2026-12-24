"""Realized outcomes for non-voting research evidence.

A projection rebuilt from the cumulative ``signal_events`` ledger on every run,
so evidence recorded before this module existed is scored on the first run and
reruns are idempotent. Nothing here enters formal votes or formal validation.

Scoring depends on evidence scope:

* absolute: the direction is compared with the sign of the O1→Cn return.
* relative: the direction is compared with the return *minus the research
  baseline*. "相對偏弱" is not a forecast that the market falls.

The baseline is ``historical_mean_return - relative_mean_return``, the frozen
in-sample benchmark of the originating study for that horizon. It is fixed
before the outcome and does not adapt to the current regime.
"""
from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

from .outcomes import outcome_for_signal
from .report_analytics import build_episode_index
from .research_registry import CANONICAL_SIGNALS
from .signal_engine import SignalEvent, is_production_vote, matched_visible_events
from .trading_calendar import normalize_sessions, target_session

RESEARCH_VALIDATION_COLUMNS = [
    "signal_date", "signal_id", "economic_signal_id", "source", "direction", "evidence_scope",
    "horizon", "entry_date", "target_date", "actual_return", "baseline_return", "excess_return",
    "maturity", "outcome", "episode_start", "event_origin", "research_status", "research_commit",
]
_REGISTRY = {signal.signal_id: signal for signal in CANONICAL_SIGNALS}


def _finite(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return number if np.isfinite(number) else None


def research_baseline(event: SignalEvent) -> float | None:
    """Benchmark mean for one signal; never invented when statistics are missing."""
    mean, relative = _finite(event.historical_mean_return), _finite(event.relative_mean_return)
    if mean is None or relative is None:
        # Early ledger rows predate the statistics backfill for the same rule.
        spec = _REGISTRY.get(event.signal_id)
        mean = _finite(spec.mean_return) if spec else None
        relative = _finite(spec.relative_mean_return) if spec else None
    return None if mean is None or relative is None else mean - relative


def _score(direction: str, value: float) -> str:
    signed = value if direction == "bullish" else -value if direction == "bearish" else None
    if signed is None:
        return "N/A"
    return "HIT" if signed > 0 else "MISS" if signed < 0 else "FLAT"


def build_research_validation(
    ledger_events: Iterable[SignalEvent],
    adjusted_open: pd.Series,
    adjusted_close: pd.Series,
    trading_sessions: pd.Index | list[object],
    *,
    as_of_date: object,
) -> pd.DataFrame:
    events = tuple(
        event for event in matched_visible_events(tuple(ledger_events)) if not is_production_vote(event)
    )
    if not events:
        return pd.DataFrame(columns=RESEARCH_VALIDATION_COLUMNS)
    sessions = normalize_sessions(trading_sessions)

    def aligned(values: pd.Series) -> pd.Series:
        result = pd.to_numeric(pd.Series(values).copy(), errors="coerce")
        result.index = pd.DatetimeIndex(pd.to_datetime(result.index)).normalize()
        # Keep session positions and leave gaps as NaN; prices are never filled.
        return result.sort_index().reindex(sessions)

    opens, closes = aligned(adjusted_open), aligned(adjusted_close)
    as_of = pd.Timestamp(as_of_date).normalize()
    _episodes, episode_start = build_episode_index(events, sessions)
    rows: list[dict[str, object]] = []
    for event in sorted(events, key=lambda e: (e.signal_date, e.signal_id, e.horizon)):
        try:
            entry = target_session(event.signal_date, 1, sessions)
            target = target_session(event.signal_date, event.horizon, sessions)
        except LookupError:
            entry = target = None
        recorded = pd.Timestamp(event.target_date).normalize() if event.target_date else None
        actual = excess = None
        baseline = research_baseline(event) if event.evidence_scope == "relative" else None
        if recorded is not None and recorded > as_of:
            maturity = outcome = "PENDING"
        elif recorded is None or target != recorded:
            # A forecast stored under a superseded calendar is not re-targeted.
            maturity = outcome = "DATA_UNAVAILABLE"
        else:
            actual = outcome_for_signal(event.signal_date, opens, closes, event.horizon)
            if actual is None:
                maturity = outcome = "DATA_UNAVAILABLE"
            else:
                maturity = "MATURED"
                if event.evidence_scope != "relative":
                    outcome = _score(event.direction, actual)
                elif baseline is None:
                    outcome = "BASELINE_UNAVAILABLE"
                else:
                    excess = actual - baseline
                    outcome = _score(event.direction, excess)
        rows.append({
            "signal_date": event.signal_date, "signal_id": event.signal_id,
            "economic_signal_id": event.economic_signal_id, "source": event.source,
            "direction": event.direction, "evidence_scope": event.evidence_scope,
            "horizon": event.horizon, "entry_date": str(entry.date()) if entry is not None else None,
            "target_date": event.target_date, "actual_return": actual, "baseline_return": baseline,
            "excess_return": excess, "maturity": maturity, "outcome": outcome,
            "episode_start": episode_start.get((event.signal_id, event.signal_date)),
            "event_origin": event.event_origin, "research_status": event.research_status,
            "research_commit": event.research_commit,
        })
    return pd.DataFrame(rows, columns=RESEARCH_VALIDATION_COLUMNS)


def summarize_research_validation(frame: pd.DataFrame) -> pd.DataFrame:
    """Hit counts per scope and direction, at the formal-vote economic-vintage unit.

    Directions stay separate: in a one-way market one side scores well and the
    other badly, and a pooled rate would hide that the regime did the work.
    """
    columns = ["evidence_scope", "direction", "matured", "hit", "episodes", "episode_hit", "mean_directional", "unscored"]
    if frame is None or frame.empty:
        return pd.DataFrame(columns=columns)
    keys = ["signal_date", "economic_signal_id", "direction", "target_date"]
    unique = frame.sort_values(keys + ["signal_id"]).drop_duplicates(keys, keep="first")
    rows = []
    for (scope, direction), group in unique.groupby(["evidence_scope", "direction"]):
        scored = group.loc[group["outcome"].isin({"HIT", "MISS", "FLAT"})]
        # Consecutive triggers overlap; episode starts are closer to independent trials.
        first = scored.loc[scored["signal_date"].eq(scored["episode_start"])]
        value = scored["excess_return" if scope == "relative" else "actual_return"].astype(float)
        signed = value.where(scored["direction"].eq("bullish"), -value)
        rows.append({
            "evidence_scope": scope, "direction": direction, "matured": len(scored), "hit": int(scored["outcome"].eq("HIT").sum()),
            "episodes": len(first), "episode_hit": int(first["outcome"].eq("HIT").sum()),
            "mean_directional": float(signed.mean()) if len(signed) else None,
            "unscored": int(group["outcome"].isin({"BASELINE_UNAVAILABLE", "DATA_UNAVAILABLE"}).sum()),
        })
    return pd.DataFrame(rows, columns=columns)


def research_performance_lines(frame: pd.DataFrame | None) -> list[str]:
    if frame is None:
        return ["研究追蹤（不計票）：資料不可用"]
    summary = summarize_research_validation(frame)
    if summary.empty:
        return ["研究追蹤（不計票）：無紀錄"]
    labels = {
        ("absolute", "bullish"): "偏多", ("absolute", "bearish"): "偏空",
        ("relative", "bullish"): "相對偏強", ("relative", "bearish"): "相對偏弱",
    }
    lines = []
    for row in summary.to_dict("records"):
        relative = row["evidence_scope"] == "relative"
        name = labels.get((row["evidence_scope"], row["direction"]), "方向未確認")
        mean = "—" if pd.isna(row["mean_directional"]) else f"{row['mean_directional']:+.2%}"
        lines.append(
            f"研究追蹤（不計票）｜{name}：{row['hit']}/{row['matured']}（HIT/N）"
            f"｜獨立事件 {row['episode_hit']}/{row['episodes']}"
            f"｜{'平均方向超額（對研究基準）' if relative else '平均方向報酬'} {mean}"
            + (f"｜無法評分 {row['unscored']} 筆" if row["unscored"] else "")
        )
    lines.append("研究追蹤的連續觸發期間重疊，且受單一行情主導；獨立事件數不足前不作升級或淘汰依據。")
    return lines
