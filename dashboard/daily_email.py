from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sys
import html
from typing import Mapping

import pandas as pd

from dashboard.data_service import load_live_0050_prices, load_live_breadth, load_live_futures
from dashboard.market_health import safe_market_health, email_health_lines, email_performance_lines
from dashboard.canonical_pipeline import build_canonical_events
from dashboard.conclusion_engine import formal_vote_state, legacy_futures_note
from dashboard.forecast_calendar import build_forecast_calendar
from dashboard.forecast_presentation import build_forecast_presentation
from dashboard.historical_validation import empty_historical_validation
from dashboard.options_service import load_live_options
from dashboard.trading_calendar import extend_future_sessions
from dashboard.spot_flow_service import SpotFlowReport, load_live_spot_flow
from dashboard.email_service import EmailSettings, send_gmail, simple_html
from dashboard.research_validation import research_performance_lines
from dashboard.signal_engine import SignalEvent
from dashboard.report_analytics import (
    build_episode_index,
    formal_hit_records,
    market_position,
    status_changes,
)
from dashboard.signal_presentation import event_audit_record, research_direction_label

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "email_notification.json"
LOG_DIR = ROOT / "logs"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
KEYRING_SERVICE = "taiwan-market-thermometer"
TAIPEI = timezone(timedelta(hours=8), name="Asia/Taipei")


def _value(value: object, percent: bool = False) -> str:
    if value is None or value == "":
        return "無法判定"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return html.escape(str(value))
    return f"{number:.2%}" if percent else f"{number:g}"


def _report_pct(value: object, *, points: bool = False, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number * 100:+.{digits}f}{' pp' if points else '%'}"


def _direction(direction: object) -> str:
    return {"bullish": "偏多", "bearish": "偏空"}.get(str(direction), "方向未確認")


def _clean_text(value: object) -> str:
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return "—" if text in {"", "無法判定", "DEFINITION_UNAVAILABLE", "nan", "None"} else text


def _short_date(value: object) -> str:
    if value is None or value == "":
        return "—"
    try:
        return pd.Timestamp(value).strftime("%m/%d")
    except (TypeError, ValueError):
        return "—"


def _event_key(record: Mapping[str, object]) -> tuple[str, str, int, str]:
    return (
        str(record.get("signal_date", "")),
        str(record.get("signal_id", "")),
        int(record.get("horizon", 0) or 0),
        str(record.get("target_date", "")),
    )


def _canonical_direction(record: Mapping[str, object]) -> str:
    label = research_direction_label(
        str(record.get("signal_id", "")),
        str(record.get("canonical_direction") or ""),
        str(record.get("evidence_scope") or "absolute"),
    )
    return {"多": "偏多", "空": "偏空"}.get(label, label)


def _research_tendency(
    records: list[Mapping[str, object]], bullish: int | None, bearish: int | None
) -> list[str]:
    """Describe research evidence for the target day without turning it into votes.

    One class is one economic signal, direction and scope; several vintages or
    horizons maturing on the same day are shown as a record count, not as votes.
    """
    classes: dict[tuple[str, str], dict[str, list[int]]] = {}
    absolute: set[str] = set()
    for record in records:
        if record.get("formal_vote_eligible"):
            continue
        direction = _canonical_direction(record)
        key = (str(record.get("evidence_scope") or "absolute"), direction)
        if key[0] != "relative":
            absolute.add(str(record.get("canonical_direction") or ""))
        name = _clean_text(record.get("signal_identity"))
        members = classes.setdefault(key, {})
        # Same display name can cover distinct hypotheses, so count by economic id.
        members.setdefault(f"{record.get('economic_signal_id')}\t{name}", [0])[0] += 1
    if not classes:
        return ["研究傾向（不計票）：無"]
    parts = []
    for (_scope, direction), members in sorted(classes.items()):
        detail = "、".join(f"{key.split(chr(9), 1)[1]} {count[0]} 筆" for key, count in sorted(members.items()))
        parts.append(f"{direction} {len(members)} 類（{detail}）")
    lines = ["研究傾向（不計票）：" + "；".join(parts)]
    if bullish is not None and bearish is not None and bullish != bearish:
        opposite = "bearish" if bullish > bearish else "bullish"
        # Relative evidence is not an up/down call, so it cannot contradict votes.
        if opposite in absolute:
            lines.append("研究訊號不一致：有絕對方向研究訊號與正式淨票相反；不改變正式結論。")
    return lines


def _event_stats(
    record: Mapping[str, object], event_lookup: Mapping[tuple[str, str, int, str], SignalEvent]
) -> tuple[str, str, str, str, str]:
    event = event_lookup.get(_event_key(record))
    if event is None:
        return "—", "—", "—", "—", "—"
    return (
        _report_pct(event.historical_mean_return),
        _report_pct(event.historical_median_return),
        _report_pct(event.relative_mean_return, points=True),
        _report_pct(event.historical_win_rate),
        "—" if event.sample_size is None else str(event.sample_size),
    )


def _raw_definition(record: Mapping[str, object]) -> str:
    formula = _clean_text(record.get("raw_metric_formula"))
    definition = _clean_text(record.get("metric_definition"))
    lookback = record.get("lookback_days")
    period = (
        "當日" if lookback is not None and pd.notna(lookback) and int(lookback) == 0
        else f"{int(lookback)}交易日" if lookback is not None and pd.notna(lookback)
        else "—"
    )
    window = record.get("rolling_window")
    normalization = _clean_text(record.get("normalization_type"))
    norm_window = f"W{int(window)} {normalization}" if window is not None and pd.notna(window) else normalization
    return (
        f"定義：{definition}\n公式：{formula}｜計算期間 {period}｜標準化視窗 {norm_window}｜"
        f"Raw {_clean_text(record.get('raw_value_display'))}｜標準化 {_clean_text(record.get('normalized_value'))}｜"
        f"Threshold {_clean_text(record.get('threshold'))}｜"
        f"{'命中' if record.get('matched') is True else '未命中' if record.get('matched') is False else '—'}"
    )


def _interpretation(records: list[Mapping[str, object]], events: Mapping[tuple[str, str, int, str], SignalEvent]) -> list[str]:
    numeric: list[tuple[float | None, float | None, float | None]] = []
    scopes: set[str] = set()
    flags: set[str] = set()
    risks: set[str] = set()
    for record in records:
        event = events.get(_event_key(record))
        if event is None:
            continue
        numeric.append((event.historical_mean_return, event.historical_median_return, event.relative_mean_return))
        scopes.add(event.evidence_scope)
        audit = event_audit_record(event)
        if audit.get("research_flag"):
            flags.add(str(audit["research_flag"]))
        risk = _clean_text(audit.get("risks"))
        if risk != "—":
            risks.add(risk)
    lines: list[str] = []
    available = [item for item in numeric if item[0] is not None and item[1] is not None]
    if available:
        means = [item[0] for item in available]
        medians = [item[1] for item in available]
        if all(value is not None and value > 0 for value in means + medians):
            lines.append("歷史 Mean、Median 均正，代表樣本中的絕對報酬平均與中位數為正；不代表未來必然上漲。")
        elif any(value is not None and value > 0 for value in means + medians) and any(value is not None and value < 0 for value in means + medians):
            lines.append("歷史 Mean、Median 正負相反，提示報酬分布可能偏斜；不代表未來方向。")
        elif all(value is not None and value < 0 for value in means + medians):
            lines.append("歷史 Mean、Median 均負，代表樣本中的絕對報酬平均與中位數為負；不等同本次預測跌幅。")
    rel = [item[2] for item in numeric if item[2] is not None]
    if rel and all(value < 0 for value in rel):
        lines.append("Relative Mean 為負：歷史表現弱於對照基準，不代表絕對報酬必然為負。")
    elif rel and all(value > 0 for value in rel):
        lines.append("Relative Mean 為正：歷史表現優於對照基準，不代表未來必然上漲。")
    if "PARAMETER_ISLAND" in flags:
        lines.append("風險：PARAMETER_ISLAND，鄰近參數支持不一致。")
    if risks:
        # Variants commonly share one canonical warning; keep it once per group.
        lines.append("風險：" + "；".join(sorted(risks)))
    return lines


def _formal_records(historical: pd.DataFrame, data_date: str) -> pd.DataFrame:
    records = formal_hit_records(historical, data_date)
    if records.empty:
        return records
    from dashboard.signal_presentation import historical_validation_results

    projected = historical_validation_results(historical)
    valid = projected.loc[
        projected["maturity"].eq("MATURED")
        & projected["actual_return"].notna()
        & projected["outcome"].isin({"HIT", "MISS", "FLAT"})
        & projected["target_date"].astype(str).le(data_date)
    ].copy()
    if valid.empty:
        return valid
    keys = ["signal_date", "economic_signal_id", "direction", "target_date"]
    valid = valid.sort_values(keys + ["signal_id"])
    valid = valid.drop_duplicates(keys, keep="first")
    return valid


# Presentation-only palette; direction, eligibility, and outcomes are distinct.
_EMAIL_PALETTE = {
    "normal": ("#17302f", "#ffffff"),
    "header": ("#17302f", "#eef4f2"),
    "bull": ("#176c60", "#e8f3ed"),
    "bear": ("#9f2822", "#fff0ee"),
    "research": ("#405b70", "#edf3f7"),
    "unknown": ("#59636e", "#eef1f4"),
    "warning": ("#925000", "#fff4df"),
}


def _signal_tone(eligible: bool, direction: str) -> str:
    if not eligible:
        return "research"
    return {"偏多": "bull", "偏空": "bear"}.get(direction, "unknown")


def _outcome_tone(outcome: str) -> str:
    return {"HIT": "bull", "MISS": "bear"}.get(outcome, "unknown")


def _table_html(headers: list[str], rows: list[list[str]], tones=None) -> str:
    def cell(value, tone="normal", header=False):
        fg, bg = _EMAIL_PALETTE[tone]
        tag = "th" if header else "td"
        return (f"<{tag} style='padding:8px 6px;border:1px solid #dce4e2;"
                f"color:{fg};background-color:{bg};text-align:left;vertical-align:top;"
                "overflow-wrap:anywhere;word-break:break-word'>"
                + html.escape(str(value)) + f"</{tag}>")
    th = "".join(cell(value, "header", True) for value in headers)
    body = "".join(
        "<tr>" + "".join(cell(value, tones[i][j] if tones is not None else "normal")
                         for j, value in enumerate(row)) + "</tr>"
        for i, row in enumerate(rows)
    )
    return (
        "<table width='100%' cellpadding='0' cellspacing='0' "
        "style='border-collapse:collapse;width:100%;font-size:13px;line-height:1.45'>"
        f"<thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"
    )


def _html_paragraph(value: str) -> str:
    return "<p style='margin:6px 0;white-space:pre-line'>" + html.escape(value) + "</p>"


def _html_callout(value: str, tone="normal") -> str:
    fg, bg = _EMAIL_PALETTE[tone]
    return (f"<p style='margin:10px 0 6px;padding:10px 12px;color:{fg};"
            f"background-color:{bg};border:1px solid #dce4e2;border-radius:6px;"
            "font-weight:600;white-space:pre-line'>"
            + html.escape(value) + "</p>")


def _html_section(title: str) -> str:
    return ("<h3 style='margin:24px 0 12px;padding:10px 12px;"
            "background-color:#eef4f2;color:#17302f;border-left:4px solid #176c60;"
            "font-size:17px'>" + html.escape(title) + "</h3>")


def _market_health_html(health: dict) -> str:
    """Gmail-compatible inline styles; same projection as the plain-text report."""
    esc = lambda value: html.escape(str(value))
    palette = {
        "outside": ("#9f2822", "#fff0ee"),
        "extreme": ("#925000", "#fff4df"),
        "unknown": ("#59636e", "#eef1f4"),
        "normal": ("#17302f", "#ffffff"),
    }

    def cell(value, tone="normal", header=False):
        fg, bg = palette[tone]
        tag = "th" if header else "td"
        return (f"<{tag} style='padding:8px 6px;border:1px solid #dce4e2;"
                f"color:{fg};background-color:{bg};text-align:left;vertical-align:top;"
                "overflow-wrap:anywhere;word-break:break-word'>"
                + esc(value) + f"</{tag}>")

    def table(headers, rows):
        return ("<table width='100%' cellpadding='0' cellspacing='0' "
                "style='width:100%;border-collapse:collapse;font-size:12px;line-height:1.45'>"
                "<thead><tr>" + "".join(cell(x, "unknown", True) for x in headers)
                + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(cell(value, tone) for value, tone in row)
                          + "</tr>" for row in rows) + "</tbody></table>")

    def count_pair(row, key):
        return f"{row.get('formal_' + key, 'UNKNOWN')}/{row.get('research_' + key, 'UNKNOWN')}"

    features = health.get("market_features", [])
    if not features:
        return "".join(_html_paragraph(line) for line in email_health_lines(health))

    parts = [
        "<h4 style='margin:16px 0 6px'>市場健康監控（唯讀）</h4>",
        _html_paragraph(f"市場 {health.get('market_state', 'UNKNOWN')}｜資料/參考 {health.get('status', 'UNKNOWN')}｜固定2015–2025"),
        "<p style='font-size:12px;margin:6px 0'>"
        "<b style='color:#9f2822'>紅：訊號範圍外</b>　"
        "<b style='color:#925000'>橘：市場極端</b>　"
        "<b style='color:#59636e'>灰：資料不足</b></p>",
    ]
    rows = []
    for r in features:
        value = r.get("value")
        band = r.get("fixed_band", "UNKNOWN")
        tone = "unknown" if value is None else "extreme" if r.get("extreme") else "normal"
        status = "資料不足" if value is None else "極端" if r.get("extreme") else "非極端"
        rows.append([
            (r["label"], tone),
            (f"{value:.2%}" if value is not None else "—", tone),
            (f"{band}｜{status}", tone),
        ])
    parts.append(table(["市場面向", "今日數值", "固定歷史區間"], rows))
    parts.append("<h4 style='margin:14px 0 6px'>異常影響範圍</h4>")
    parts.append(_html_paragraph("今日新觸發及下一目標日證據，按各自觸發日比較；正式資格/研究變體數可重疊，不是票數或因果影響。"))
    parts.append(_html_paragraph("ALL 全樣本／HIT 成功樣本（ABS/REL/COND）；HIT 參考 " + str(health.get("hit_reference_status", "UNKNOWN")) + "。成功範圍不代表命中機率。"))
    impact = []
    for r in features:
        outside = bool(r.get("formal_outside") or r.get("research_outside"))
        extreme = bool(r.get("formal_extreme") or r.get("research_extreme"))
        unknown = bool(r.get("formal_unknown") or r.get("research_unknown"))
        impact.append([
            (r["label"], "outside" if outside else "extreme" if extreme else "unknown" if unknown else "normal"),
            (count_pair(r, "outside"), "outside" if outside else "normal"),
            (count_pair(r, "extreme"), "extreme" if extreme else "normal"),
            (count_pair(r, "unknown"), "unknown" if unknown else "normal"),
            (count_pair(r, "hit_outside"), "outside" if r.get("formal_hit_outside") or r.get("research_hit_outside") else "unknown" if "formal_hit_outside" not in r else "normal"),
            (count_pair(r, "hit_unknown"), "unknown" if r.get("formal_hit_unknown") or r.get("research_hit_unknown") or "formal_hit_unknown" not in r else "normal"),
        ])
    parts.append(table(["觸發日面向", "ALL範圍外 正/研", "極端 正/研", "ALL未能比較 正/研", "HIT範圍外 正/研", "HIT未能比較 正/研"], impact))
    for label, eligible in (("正式資格", True), ("研究（不計票）", False)):
        affected = [r for r in health.get("current_signals", [])
                    if r["formal_vote_eligible"] == eligible
                    and (r["status"] != "NO_RANGE_ALERT" or r["coverage"] != "COMPLETE" or r.get("hit_status", "UNKNOWN") != "NO_RANGE_ALERT")]
        parts.append(_html_paragraph(f"{label}｜{len(affected)} 變體需保守解讀或資料不足（非票數）"))
        for r in affected:
            parts.append("<p style='margin:9px 0 3px;font-weight:bold'>"
                         + esc(f"{r['signal_date']}→{r['target_date']}｜{r['signal_id']}｜{r['status']}/{r['coverage']}｜{r.get('hit_evidence_type', 'UNKNOWN')} {r.get('hit_status', 'UNKNOWN')}") + "</p>")
            if r.get("coverage") == "NO_EXACT_REFERENCE":
                parts.append(_html_paragraph("缺少相同研究變體／版本的固定參考"))
            details = []
            for f in r.get("features", []):
                outside = f.get("outside_range")
                extreme = f.get("extreme")
                missing = f.get("value") is None
                hit_outside = f.get("hit_outside_range")
                if not (outside or extreme or outside is None or missing or hit_outside is not False):
                    continue
                market_label = "未知" if missing else f"{f.get('fixed_band', '—')}｜" + ("極端" if extreme else "非極端")
                range_label = "未能比較" if outside is None or missing else "範圍外" if outside else "範圍內"
                support = f"尾端非重疊 {f['tail_nonoverlap']} 筆" if f.get("tail_nonoverlap") is not None else "—"
                fmt = lambda x: f"{x:.4%}" if x is not None else "UNKNOWN"
                bounds = lambda prefix: f"{fmt(f.get(prefix+'reference_min'))}～{fmt(f.get(prefix+'reference_max'))}"
                hit_label = "UNKNOWN" if hit_outside is None else "範圍外" if hit_outside else "範圍內"
                details.append([
                    (f["label"] + " " + fmt(f.get("value")), "normal"),
                    (market_label, "unknown" if missing else "extreme" if extreme else "normal"),
                    (range_label, "unknown" if outside is None or missing else "outside" if outside else "normal"),
                    (support, "normal"),
                    (bounds("") + " N=" + str(f.get("all_reference_n") if f.get("all_reference_n") is not None else "UNKNOWN"), "normal"),
                    (hit_label, "unknown" if hit_outside is None else "outside" if hit_outside else "normal"),
                    (bounds("hit_") + " N=" + str(f.get("hit_reference_n") if f.get("hit_reference_n") is not None else "UNKNOWN") + "；低/高尾非重疊 " + str(f.get("hit_tail_low") if f.get("hit_tail_low") is not None else "UNKNOWN") + "/" + str(f.get("hit_tail_high") if f.get("hit_tail_high") is not None else "UNKNOWN"), "normal"),
                ])
            if details:
                parts.append(table(["異常面向／觸發值", "市場極端", "訊號範圍", "歷史支持", "ALL上下限", "HIT範圍", "HIT上下限及支持"], details))
            else:
                parts.append(_html_paragraph(r["reasons"]))
    for line in email_health_lines(health):
        if line.startswith(("模組資料：", "實際正式 ledger", "警示不等於")):
            parts.append(_html_paragraph(line))
    return "".join(parts)


def build_vnext_report(
    events: tuple[SignalEvent, ...],
    calendar: pd.DataFrame,
    data_date: str,
    run_id: str,
    git_commit: str,
    pipeline_status: str,
    dashboard_url: str = "",
    target_events: tuple[SignalEvent, ...] | None = None,
    target_calendar: pd.DataFrame | None = None,
    historical_validation: pd.DataFrame | None = None,
    publication_status: str = "UNKNOWN",
    snapshot: Mapping[str, object] | None = None,
    adjusted_open: pd.Series | None = None,
    adjusted_close: pd.Series | None = None,
    trading_sessions: pd.Index | list[object] | None = None,
    live_track_record: pd.DataFrame | None = None,
    previous_events: tuple[SignalEvent, ...] = (),
    spreadsheet_url: str = "",
    sheet_write_note: str = "",
    market_health: dict | None = None,
    research_validation: pd.DataFrame | None = None,
) -> tuple[str, str, str]:
    """Render the four-section email from canonical presentation projections."""
    if pipeline_status != "SUCCESS":
        raise RuntimeError("DATA_UNAVAILABLE：非SUCCESS pipeline不得寄送正常市場預測信")
    ledger = target_events if target_events is not None else events
    projection = build_forecast_presentation(
        events,
        ledger,
        historical_validation if historical_validation is not None else empty_historical_validation(),
        data_date,
    )
    next_view = projection["next_trading_day_forecast"]
    post_close = projection["post_close_forward_signals"]
    subject = f"【{pd.Timestamp(data_date):%m/%d} 台股市場溫度計】"
    prices = market_position(adjusted_close)
    historical = historical_validation if historical_validation is not None else empty_historical_validation()
    formal = _formal_records(historical, data_date)
    event_lookup = {
        (event.signal_date, event.signal_id, int(event.horizon), event.target_date or ""): event
        for event in tuple(ledger) + tuple(events)
    }
    target_date = next_view.get("target_date")
    production_bull = next_view.get("production_bullish_count")
    production_bear = next_view.get("production_bearish_count")
    projection_available = next_view.get("status") != "DATA_UNAVAILABLE"
    ledger_complete = next_view.get("status") != "LEDGER_INCOMPLETE"
    research_today = [
        group for group in post_close.get("signal_groups", [])
        if not group.get("production_eligible")
    ]
    research_class_count = len({str(group.get("economic_signal_id")) for group in research_today})
    today_rows = [event for event in events if event.signal_date == data_date]
    today_incomplete = not today_rows or any(
        event.matched and (
            event.availability_status != "KNOWN"
            or event.evaluation_status in {"DATA_UNAVAILABLE", "ROLLING_WARMUP"}
        )
        for event in today_rows
    )

    section1 = [f"資料日：{_short_date(data_date)}｜下一交易日 Target Date：{_short_date(target_date)}"]
    state = formal_vote_state(
        production_bull, production_bear,
        available=projection_available, ledger_complete=ledger_complete,
    )
    legacy_note = legacy_futures_note((snapshot or {}).get("foreign_direction_score"))
    research_lines = (
        _research_tendency(list(next_view.get("signals", [])), production_bull, production_bear)
        if projection_available else ["研究傾向（不計票）：—（資料不可用）"]
    )
    if projection_available and production_bull is not None and production_bear is not None:
        bull, bear = int(production_bull), int(production_bear)
        vote_line = f"正式票：{bull} 多／{bear} 空｜淨票 {bull - bear:+d}"
        if bull == 0 and bear == 0 and research_class_count:
            vote_line += f"；另有研究訊號 {research_class_count} 類"
    else:
        reason = "LEDGER_INCOMPLETE" if projection_available and not ledger_complete else "資料不可用"
        vote_line = f"正式票：—（{reason}）"
    section1.extend([
        f"市場狀態：{state}",
        vote_line,
        *research_lines,
        *([legacy_note] if legacy_note else []),
        f"0050：距 60 日高點 {_report_pct(prices['distance_from_60d_high'])}｜MA60 {_clean_text(prices['vs_ma60'])}｜MA120 {_clean_text(prices['vs_ma120'])}",
        f"今日新觸發研究訊號類別：{'—' if today_incomplete else research_class_count}",
    ])
    alerts = status_changes(previous_events, events)
    if publication_status != "SUCCESS":
        alerts.append(f"Publication Status={publication_status}")
    if trading_sessions is not None and ledger:
        _episode_frame, episode_lookup = build_episode_index(ledger, trading_sessions)
        first_trigger_ids = {
            str(event.economic_signal_id)
            for event in events
            if event.signal_date == data_date
            and event.matched
            and episode_lookup.get((event.signal_id, event.signal_date)) == data_date
        }
        alerts.extend(f"首次觸發：{signal_id}" for signal_id in sorted(first_trigger_ids))
    if alerts:
        section1.append("⚠️ " + "；".join(dict.fromkeys(alerts)))
    if next_view.get("status") == "LEDGER_INCOMPLETE":
        section1.append("⚠️ LEDGER_INCOMPLETE：目標日歷史 ledger 不完整，缺項不可視為沒有訊號。")

    if market_health is not None:
        section1.extend(email_health_lines(market_health))

    section2_groups = []
    for group in post_close.get("signal_groups", []):
        records = [r for r in group.get("horizons", []) if r.get("matched") is True]
        if records:
            section2_groups.append({
                **group,
                "horizons": sorted(records, key=lambda r: (int(r.get("horizon", 0)), str(r.get("signal_id", "")))),
            })
    section2_note = (
        "今日訊號資料不完整；未將缺值視為無訊號。"
        if today_incomplete else "今日無新觸發訊號。" if not section2_groups else ""
    )

    target_records = list(next_view.get("signals", []))
    target_rows = []
    definition_notes = []
    for record in target_records:
        stats = _event_stats(record, event_lookup)
        label = _clean_text(record.get("signal_identity"))
        status = _clean_text(record.get("research_status"))
        vote_label = "正式票" if record.get("formal_vote_eligible") else f"研究／{status}（不計票）"
        target_rows.append([
            f"{_short_date(record.get('signal_date'))}｜{label}｜C{record.get('horizon', '—')}",
            "｜".join([
                _clean_text(record.get("raw_metric_formula")),
                f"Raw {_clean_text(record.get('raw_value_display'))}",
                _clean_text(record.get("normalized_value")),
                f"門檻 {_clean_text(record.get('threshold'))}",
            ]),
            stats[0], stats[1], stats[2], f"{vote_label}｜{_canonical_direction(record)}",
        ])
        definition_notes.append(
            f"{_short_date(record.get('signal_date'))} {label} C{record.get('horizon', '—')}：{_clean_text(record.get('metric_definition'))}"
        )
    formal_text = (
        "—／—" if not projection_available
        else f"{int(production_bull or 0)} 多／{int(production_bear or 0)} 空"
    )
    research_target_count = sum(not bool(record.get("formal_vote_eligible")) for record in target_records)
    if next_view.get("status") == "LEDGER_INCOMPLETE":
        target_summary = f"⚠️ LEDGER_INCOMPLETE｜正式：{formal_text}（目前 ledger 可確認票數）｜研究訊號：{research_target_count} 筆；以下僅列 ledger 內可確認項目。"
    elif not projection_available:
        target_summary = "正式：—｜研究訊號：—（資料不可用）"
    else:
        target_summary = f"正式：{formal_text}｜研究訊號：{research_target_count} 筆"

    due_all = formal.loc[formal["target_date"].astype(str).eq(data_date)] if not formal.empty else formal
    due_rows = []
    for row in due_all.to_dict("records"):
        due_rows.append([
            f"{_short_date(row.get('signal_date'))}｜{_clean_text(row.get('signal_id'))}｜C{row.get('horizon', '—')}",
            f"{_direction(row.get('direction'))}｜{_report_pct(row.get('actual_return'))}",
            str(row.get("outcome", "—")),
            _clean_text(row.get("event_origin")),
        ])
    due_unavailable = 0
    if not historical.empty and {"target_date", "maturity", "research_status"} <= set(historical.columns):
        due_unavailable = int((
            historical["target_date"].astype(str).eq(data_date)
            & historical["maturity"].eq("DATA_UNAVAILABLE")
            & historical["research_status"].eq("RETAINED")
        ).sum())
    valid_n = len(formal)
    hit_n = int(formal["outcome"].eq("HIT").sum()) if valid_n else 0
    recent20 = formal.sort_values(["target_date", "signal_date", "signal_id"], ascending=False).head(20) if valid_n else formal
    recent_hits = int(recent20["outcome"].eq("HIT").sum()) if len(recent20) else 0
    origin_counts = formal["event_origin"].astype(str).value_counts().to_dict() if valid_n and "event_origin" in formal else {}
    coverage = f"{_short_date(formal['target_date'].min())}–{_short_date(formal['target_date'].max())}" if valid_n else "—"
    if due_rows:
        due_summary = f"資料日到期正式預測：{len(due_rows)} 筆有效結果。"
    elif due_unavailable:
        due_summary = f"資料日到期正式預測：0 筆有效結果；另有 DATA_UNAVAILABLE {due_unavailable} 筆。"
    else:
        due_summary = "資料日到期正式預測：0 筆有效結果。"
    section4 = [
        due_summary,
        f"累積已成熟正式預測：{valid_n} 筆（PRODUCTION {int(origin_counts.get('PRODUCTION', 0))}｜BACKFILL {int(origin_counts.get('BACKFILL', 0))}）。",
        f"最近 20 筆方向命中率：{recent_hits}/{len(recent20)}（HIT/N）；全部：{hit_n}/{valid_n}（HIT/N）。",
        f"驗證涵蓋目標日期：{coverage}；BACKFILL 與 PRODUCTION 已分列。",
    ]
    if research_validation is not None:
        section4.extend(research_performance_lines(research_validation))

    if market_health is not None:
        section4.extend(email_performance_lines(market_health))

    lines = [subject, "① 今日市場結論", *section1, "", "② 今日 → 未來（當日新觸發訊號）"]
    html_parts = [f"<h2 style='color:#17302f;font-size:21px'>{html.escape(subject)}</h2>", _html_section("① 今日市場結論")]
    # Plain text retains the full existing monitor; HTML uses compact tables instead.
    html_section1 = section1[:-len(email_health_lines(market_health))] if market_health is not None else section1
    html_parts.extend(_html_callout(line, "warning") if line.startswith("⚠️") else _html_paragraph(line) for line in html_section1)
    if projection_available and production_bull is not None and production_bear is not None:
        html_parts.append(_table_html(["正式多票", "正式空票", "正式淨票"],
                                     [[str(bull), str(bear), f"{bull-bear:+d}"]],
                                     [["bull", "bear", "bull" if bull > bear else "bear" if bear > bull else "normal"]]))
    if market_health is not None:
        html_parts.append(_market_health_html(market_health))
    html_parts.append(_html_section("② 今日 → 未來（當日新觸發訊號）"))
    if section2_note:
        lines.append(section2_note)
        html_parts.append(_html_paragraph(section2_note))
    for group in section2_groups:
        records = list(group["horizons"])
        first = records[0]
        name = _clean_text(first.get("signal_identity"))
        directions = {_canonical_direction(record) for record in records}
        direction = next(iter(directions)) if len(directions) == 1 else "方向分歧"
        header = f"{name}｜{direction}｜{_clean_text(first.get('research_status'))}"
        lines.extend([header, _raw_definition(first)])
        group_eligible = all(bool(r.get("formal_vote_eligible")) for r in records)
        html_parts.append(_html_callout(header, _signal_tone(group_eligible, direction)))
        html_parts.extend(_html_paragraph(part) for part in _raw_definition(first).splitlines())
        table_rows = []
        for record in records:
            mean, median, relative, win, n = _event_stats(record, event_lookup)
            table_rows.append([f"C{record.get('horizon', '—')}｜{_short_date(record.get('target_date'))}", mean, median, relative, win, n])
        headers = ["Horizon／目標日", "Mean", "Median", "Relative Mean", "Win Rate", "N"]
        lines.extend(["｜".join(headers), *["｜".join(row) for row in table_rows]])
        html_parts.append(_table_html(headers, table_rows))
        explanations = _interpretation(records, event_lookup) or ["歷史統計缺值以 — 顯示；方向沿用 canonical direction／evidence_scope。"]
        for explanation in explanations:
            lines.append(f"判讀：{explanation}")
            html_parts.append(_html_paragraph(f"判讀：{explanation}"))
        lines.append("")

    lines.extend(["③ 過去 → 下一交易日", f"下一交易日：{_short_date(target_date)}", target_summary])
    html_parts.append(_html_section("③ 過去 → 下一交易日"))
    html_parts.extend(_html_paragraph(line) for line in [f"下一交易日：{_short_date(target_date)}", target_summary])
    target_headers = ["Signal Date／訊號名稱／Horizon", "原始條件與當次數值", "Mean", "Median", "Relative Mean", "判斷"]
    lines.extend(["｜".join(target_headers), *["｜".join(row) for row in target_rows]])
    target_tones = [["normal"] * 5 + [_signal_tone(bool(r.get("formal_vote_eligible")), _canonical_direction(r))] for r in target_records]
    html_parts.append(_table_html(target_headers, target_rows, target_tones))
    if definition_notes:
        lines.append("原始定義：")
        html_parts.append(_html_paragraph("原始定義："))
        for note in dict.fromkeys(definition_notes):
            lines.append(note)
            html_parts.append(_html_paragraph(note))
    if next_view.get("status") == "LEDGER_INCOMPLETE":
        warning = "LEDGER_INCOMPLETE：歷史 ledger 未涵蓋全部 canonical horizons；不以缺失推論無訊號。"
        lines.append(warning)
        html_parts.append(_html_callout(warning, "warning"))

    lines.extend(["", "④ 過去結果驗證", *section4])
    html_parts.append(_html_section("④ 過去結果驗證"))
    html_parts.extend(_html_paragraph(line) for line in section4)
    due_headers = ["到期訊號", "方向／實際報酬", "HIT／MISS／FLAT", "來源"]
    if due_rows:
        lines.extend(["｜".join(due_headers), *["｜".join(row) for row in due_rows]])
        due_tones = [["normal", "normal", _outcome_tone(row[2]), "unknown" if row[3] == "BACKFILL" else "normal"] for row in due_rows]
        html_parts.append(_table_html(due_headers, due_rows, due_tones))
    elif due_unavailable:
        unavailable = f"資料日到期但無有效報酬：{due_unavailable} 筆 DATA_UNAVAILABLE（不計為失敗或零報酬）。"
        lines.append(unavailable)
        html_parts.append(_html_callout(unavailable, "unknown"))
    lines.extend([
        "",
        f"試算表：{spreadsheet_url or '—'}",
        "完整 variants、FDR、threshold 見 signal_events 分頁。",
        "多空票數不是上漲機率；歷史勝率不是本次命中機率。",
    ])
    html_parts.extend([
        _html_paragraph(f"試算表：{spreadsheet_url or '—'}"),
        _html_paragraph("完整 variants、FDR、threshold 見 signal_events 分頁。"),
        _html_paragraph("多空票數不是上漲機率；歷史勝率不是本次命中機率。"),
    ])
    if dashboard_url:
        lines.insert(-1, f"儀表板：{dashboard_url}")
        html_parts.insert(-1, _html_paragraph(f"儀表板：{dashboard_url}"))
    plain = "\n".join(lines)
    html_body = (
        "<!doctype html><html><body style='font-family:Arial,sans-serif;color:#17302f;max-width:900px;margin:24px auto;line-height:1.6;background-color:#ffffff'>"
        + "".join(html_parts) + "</body></html>"
    )
    return subject, plain, html_body


def configure_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(LOG_DIR / "daily_email.log", encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def load_settings() -> tuple[EmailSettings, str]:
    import keyring

    if not CONFIG_PATH.exists():
        raise RuntimeError("尚未完成Email設定；請先執行 setup_daily_email.bat。")
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    sender = str(config["sender_email"]).strip()
    recipient = str(config.get("recipient_email", sender)).strip()
    app_password = keyring.get_password(KEYRING_SERVICE, "gmail_app_password")
    finlab_token = keyring.get_password(KEYRING_SERVICE, "finlab_token")
    if not app_password:
        raise RuntimeError("Windows認證管理員中找不到Gmail應用程式密碼。")
    if not finlab_token:
        raise RuntimeError("Windows認證管理員中找不到FinLab Token。")
    return EmailSettings(sender, recipient, app_password), finlab_token


def _percent(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}%}"


def _spot_light(item: object) -> tuple[str, str, str]:
    status = getattr(item, "a_grade_status")
    direction = getattr(item, "direction")
    research_status = getattr(item, "research_status", "RETAINED")
    evidence_scope = getattr(item, "evidence_scope", "absolute")
    if research_status != "RETAINED" or evidence_scope != "absolute":
        return "⚪", f"{research_status}／{evidence_scope}（不計正式票）", "#5f6368"
    if status == "matched" and direction == "bullish":
        return "🟢", "A級偏多命中", "#137333"
    if status == "matched" and direction == "bearish":
        return "🔴", "A級偏空命中", "#b3261e"
    if status in {"insufficient_data", "suspended"}:
        return "🟡", "資料不足／暫停", "#8a5a00"
    return "⚪", "A級條件未命中", "#5f6368"


def _number(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "—"
    return f"{value:,.{digits}f}"


def _spot_plain_lines(spot: SpotFlowReport) -> list[str]:
    lines = [
        "法人現貨 canonical 診斷（DEPRECATED legacy view；正式預測以 SignalEvent 為準）：",
        f"資料日 {spot.data_date}；偏多family {spot.bullish_family_count}個；偏空family {spot.bearish_family_count}個；混合family {spot.mixed_family_count}個；整體資料品質 {spot.data_quality}。",
        "燈號：🟢偏多A級命中；🔴偏空A級命中；⚪未命中；🟡資料不足或品質警告。",
    ]
    for item in spot.evidence:
        light, status, _ = _spot_light(item)
        lines.extend([
            f"{light} {item.label}｜{status}｜{item.research_status}｜family={item.family}｜觀察期={item.horizon}",
            f"  原始：Buy={_number(item.raw_buy_amount, 0)}；Sell={_number(item.raw_sell_amount, 0)}；Turnover={_number(item.market_turnover, 0)}",
            f"  指標：{item.accumulation_days}日正式比例={_number(item.current_value, 6)}；{item.normalization.upper()}={_number(item.normalized_value, 2)}；A級門檻={item.threshold_label}；視窗={item.reference_window}日",
            f"  品質：{item.data_quality}" + (f"（{'; '.join(item.quality_flags)}）" if item.quality_flags else ""),
            f"  證據：{item.evidence_statement}",
        ])
    return lines


def _spot_html(spot: SpotFlowReport) -> str:
    rows = []
    for item in spot.evidence:
        light, status, color = _spot_light(item)
        quality = item.data_quality + (f" ({'; '.join(item.quality_flags)})" if item.quality_flags else "")
        cells = [
            f"<span style='font-size:20px'>{light}</span><br><strong style='color:{color}'>{html.escape(status)}</strong>",
            f"<strong>{html.escape(item.label)}</strong><br><small>{html.escape(item.family)}｜{html.escape(item.horizon)}</small>",
            f"Buy {_number(item.raw_buy_amount, 0)}<br>Sell {_number(item.raw_sell_amount, 0)}<br>Turnover {_number(item.market_turnover, 0)}",
            f"比例 {_number(item.current_value, 6)}<br>{item.normalization.upper()} {_number(item.normalized_value, 2)}<br>門檻 {html.escape(item.threshold_label)}／{item.reference_window}日",
            f"{html.escape(quality)}<br><small>{html.escape(item.evidence_statement)}</small>",
        ]
        rows.append("<tr>" + "".join(f"<td style='padding:10px;border:1px solid #d7dedc;vertical-align:top'>{cell}</td>" for cell in cells) + "</tr>")
    return (
        "<h3>法人現貨 canonical 診斷（legacy view）</h3>"
        f"<p>資料日 {html.escape(spot.data_date)}；🟢偏多 family {spot.bullish_family_count}；"
        f"🔴偏空 family {spot.bearish_family_count}；混合 family {spot.mixed_family_count}。"
        "此區由 canonical registry / SignalEvent 投影；RETEST、REJECTED 與 relative 證據不計正式票。</p>"
        "<div style='overflow-x:auto'><table style='border-collapse:collapse;width:100%;font-size:14px'>"
        "<thead><tr style='background:#eef4f2'><th>燈號</th><th>定義</th><th>原始累積值</th><th>衍生指標</th><th>品質與證據</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def build_daily_report(
    breadth: pd.DataFrame,
    futures: pd.DataFrame,
    now: datetime,
    spot: SpotFlowReport | None = None,
) -> tuple[str, str, str, bool]:
    """Disabled legacy report; all user-facing email must use SignalEvent."""
    raise RuntimeError(
        "Legacy daily report is disabled; use build_vnext_report with canonical SignalEvent data"
    )


def run(send_test: bool = False) -> int:
    configure_logging()
    settings, finlab_token = load_settings()
    if send_test:
        title = "【臺股市場溫度計】Email設定測試成功"
        body = "Gmail寄送設定已完成。每日交易日20:00將由Windows工作排程執行。"
        send_gmail(settings, title, body, simple_html(title, [body]))
        logging.info("Test email sent to %s", settings.recipient_email)
        return 0

    try:
        from dashboard.finlab_auth import authenticate_finlab_headless

        authenticate_finlab_headless(legacy_token=finlab_token)
        now = datetime.now(TAIPEI)
        breadth, futures, spot = load_live_breadth(), load_live_futures(), load_live_spot_flow()
        try:
            options = load_live_options()
        except Exception as exc:
            options = None
            logging.warning("Optional options evidence unavailable: %s: %s", type(exc).__name__, exc)
        _, adjusted_close = load_live_0050_prices()
        data_dates = {str(pd.Timestamp(frame.index[-1]).date()) for frame in (breadth, futures, adjusted_close.to_frame())}
        if len(data_dates) != 1:
            raise RuntimeError("DATA_UNAVAILABLE：市場資料日期未對齊")
        data_date = data_dates.pop()
        if options is not None and str(pd.Timestamp(options.index[-1]).date()) != data_date:
            logging.warning(
                "Optional options evidence date mismatch: options=%s signal=%s",
                pd.Timestamp(options.index[-1]).date(), data_date,
            )
            options = None
        sessions = extend_future_sessions(adjusted_close.index)
        events = build_canonical_events(
            breadth, futures, spot, sessions, now,
            options=options,
        )
        health = safe_market_health(adjusted_close, breadth, sessions, data_date, events, events, pd.DataFrame())
        subject, plain, html_body = build_vnext_report(
            events, build_forecast_calendar(events), data_date,
            f"local_{now:%Y%m%dT%H%M%S}", "local", "SUCCESS",
            adjusted_close=adjusted_close, trading_sessions=sessions, market_health=health,
        )
        send_gmail(settings, subject, plain, html_body)
        logging.info("Daily vNext report sent; data_date=%s", data_date)
        return 0
    except Exception as exc:
        logging.exception("Daily update failed")
        title = f"【臺股市場溫度計】{datetime.now(TAIPEI):%Y-%m-%d} 更新失敗"
        body = f"自動更新失敗：{type(exc).__name__}: {exc}\n請開啟 logs\\daily_email.log 檢查。"
        try:
            send_gmail(settings, title, body, simple_html(title, body.splitlines()))
        except Exception:
            logging.exception("Failure notification email also failed")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="臺股市場溫度計每日Email")
    parser.add_argument("--send-test", action="store_true", help="只寄送設定測試信")
    args = parser.parse_args()
    return run(send_test=args.send_test)


if __name__ == "__main__":
    raise SystemExit(main())
