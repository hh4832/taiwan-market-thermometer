"""Read-only market applicability / observed performance, not a vote engine.

Fixed Phase E research reference; no KNN, IQR tuning, trade filtering or
calibrated performance alert. Retrospective data may have been revised.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .research_registry import CANONICAL_SIGNALS
from .signal_engine import matched_visible_events, is_production_vote
from .signal_presentation import historical_validation_results
from .market_health_hit import safe_apply_hit_reference, affected_evidence

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "data/reference/phase_e_health_reference.csv"
REFERENCE_SHA256 = "fb97c27d865dbeebec18f9442de70fb6aaa60f4217bd846ced0ca2c4d56df00b"
LEGACY_REFERENCE_SHA256 = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646"
REGISTRY_BLOBS = {
    "dashboard/research_registry.py": "dbaa704d19fcf5c0ea004a900b3f004844137c15",
    "data/reference/options_canonical_candidates.csv": "117a79deae1d7ec5fc020c3d9c7d6adad2215168",
}
REFERENCE_PERIOD = "2015-06-01–2025-12-31"
RETRO_START = "2026-09-01"
FEATURES = ("return20", "return5", "bias20", "rv20", "er20", "up_ratio")
LABELS = dict(zip(FEATURES, ("20日報酬", "5日報酬", "20日均線乖離", "20日波動", "20日效率比", "上漲家數比例")))
MODULES = {"futures": "外資期貨及背離", "market_breadth": "市場廣度", "spot_flow": "法人現貨", "options": "選擇權", "margin_short": "融資融券"}
BANDS = ("P0-1", "P1-5", "P5-20", "P20-80", "P80-95", "P95-99", "P99-100")
# Exact empirical midrank band boundaries from the frozen Phase E daily frame.
# Each pair is (boundary value, equality belongs to the lower band).
CUTS = {
    "return20": [(-0.1311852704257766, True),(-0.0727837185236287, False),(-0.0272628135223553, False),(0.0538319280341543, True),(0.1018867924528301, True),(0.1499813918868628, False)],
    "return5": [(-0.0690931523750769, True),(-0.0392681838464971, True),(-0.0142405063291137, False),(0.0227703984819735, True),(0.0433244916003539, False),(0.0639324487334138, False)],
    "bias20": [(-0.0732496229397973, True),(-0.0433121327174675, False),(-0.0151954529636932, True),(0.0273763794890555, False),(0.050696890794915, True),(0.0793789634813031, False)],
    "rv20": [(0.0045236987470035, True),(0.0056193185044208, False),(0.0072233463166128, False),(0.0134222213454581, True),(0.0185311211719399, True),(0.0338320907603424, False)],
    "er20": [(0.0045662100456634, True),(0.0221187427240984, False),(0.0871794871794857, False),(0.4152700186219749, True),(0.5858708891595631, True),(0.6960276338514684, False)],
    "up_ratio": [(0.0637681159420289, True),(0.1554702495201535, False),(0.3217623497997329, False),(0.6591873862947241, True),(0.7933425797503467, True),(0.8902027027027027, False)],
}
NOTES = [
    "CAUTION 僅表示觸發日超出歷史範圍或處於市場 P1/P99 極端尾端，不是預測失效、機率或交易指令。正式票不變。",
    "固定參考為2015-06-01至2025-12-31已成熟研究事件；尾端案例數為各特徵各期限非重疊事件，不能跨特徵或期限相加。",
    "即時廣度使用既有 universe 與品質欄位；與原始研究 universe/PIT 尚未獨立核對，廣度適用範圍僅供描述。",
    "Retrospective 自2026-09-01起依目前 ledger 與可能修訂的歷史價格重算，非當時發出的警報；未驗證的變體與缺值保持 UNKNOWN。",
    "績效按正式訊號日等權、同日不同期限先平均，PRODUCTION/BACKFILL 分開；20日僅描述，未校準告警門檻，未做交易成本或獨立PIT驗證。",
]


def _finite(x: object) -> float | None:
    try:
        val = float(x)
        return val if math.isfinite(val) else None
    except (TypeError, ValueError):
        return None


def _dates(index) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(index, errors="raise")).tz_localize(None).normalize()


def _date(value) -> str:
    return str(pd.Timestamp(value).date())


def _series(values) -> pd.Series:
    out = pd.to_numeric(pd.Series(values).copy(), errors="coerce")
    out.index = _dates(out.index)
    if out.index.has_duplicates:
        raise ValueError("duplicate daily observation dates")
    return out.sort_index().replace([np.inf, -np.inf], np.nan)


def feature_frame(adjusted_close, breadth, trading_sessions, data_date) -> pd.DataFrame:
    """Use canonical session index; never use observations after the report date."""
    cutoff = pd.Timestamp(data_date).normalize()
    sessions = _dates(trading_sessions).drop_duplicates().sort_values()
    sessions = sessions[sessions <= cutoff]
    result = pd.DataFrame(index=sessions, columns=FEATURES, dtype=float)
    if adjusted_close is not None:
        close = _series(adjusted_close).reindex(sessions)
        close = close.where(close > 0)
        delta = close.diff()
        daily = close / close.shift(1) - 1
        result["return5"] = (close / close.shift(5) - 1).where(close.rolling(6).count() == 6)
        result["return20"] = (close / close.shift(20) - 1).where(close.rolling(21).count() == 21)
        result["bias20"] = close / close.rolling(20, min_periods=20).mean() - 1
        result["rv20"] = daily.rolling(20, min_periods=20).std(ddof=1)
        denominator = delta.abs().rolling(20, min_periods=20).sum()
        result["er20"] = (close - close.shift(20)).abs() / denominator.where(denominator > 0)
    if breadth is not None and "up_ratio" in breadth and "breadth_quality_ok" in breadth:
        ratio = _series(breadth["up_ratio"]).reindex(sessions)
        quality = breadth["breadth_quality_ok"].copy()
        quality.index = _dates(quality.index)
        if quality.index.has_duplicates:
            raise ValueError("duplicate breadth quality dates")
        quality = quality.reindex(sessions).eq(True)
        result["up_ratio"] = ratio.where(quality & ratio.between(0, 1))
    return result.replace([np.inf, -np.inf], np.nan)


def band(feature: str, value) -> str:
    number = _finite(value)
    if number is None:
        return "UNKNOWN"
    for label, (edge, inclusive) in zip(BANDS, CUTS[feature]):
        if number < edge or (inclusive and number == edge):
            return label
    return BANDS[-1]


def _git_blob(path: Path) -> str:
    raw = path.read_bytes()
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()


def load_reference(path: Path = REFERENCE, *, verify_registry: bool = True) -> dict:
    """Fail closed if fixed reference bytes or registry definition changed."""
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != REFERENCE_SHA256 and not (path != REFERENCE and digest == LEGACY_REFERENCE_SHA256):
        raise ValueError("Phase E reference checksum mismatch")
    if verify_registry and any(_git_blob(ROOT / p) != sha for p, sha in REGISTRY_BLOBS.items()):
        raise ValueError("Phase E reference registry version mismatch")
    rows = {}
    for row in csv.DictReader(raw.decode("utf-8").splitlines()):
        sid = row["signal_id"]
        if sid in rows:
            raise ValueError("duplicate Phase E signal ID")
        rows[sid] = {}
        for f in FEATURES:
            low, high, tail_low, tail_high = map(int, row[f].split(":"))
            if low > high or min(tail_low, tail_high) < 0:
                raise ValueError("invalid reference range/support")
            rows[sid][f] = (low / 1e8, high / 1e8, tail_low, tail_high)
    if len(rows) != (67 if digest == REFERENCE_SHA256 else 59):
        raise ValueError("incomplete Phase E reference")
    if digest == REFERENCE_SHA256 and set(rows) != {s.signal_id for s in CANONICAL_SIGNALS}:
        raise ValueError("Phase E registry coverage mismatch")
    return rows


def feature_rows(values: pd.Series | dict, reference: dict | None = None) -> list[dict]:
    rows = []
    for f in FEATURES:
        val = _finite(values.get(f))
        b = band(f, val)
        extreme = b in {"P0-1", "P99-100"}
        low, high, nl, nh = reference[f] if reference and f in reference else (None, None, None, None)
        outside = None if val is None or low is None else bool(val < low or val > high)
        support = (nl if b == "P0-1" else nh if b == "P99-100" else None)
        rows.append(dict(feature=f, label=LABELS[f], value=val, fixed_band=b, extreme=extreme,
                         reference_min=low, reference_max=high, outside_range=outside,
                         tail_nonoverlap=support))
    return rows


def _event_key(event) -> tuple:
    return (event.signal_date, event.signal_id, int(event.horizon), event.target_date or "")


def diagnose_event(event, features: pd.DataFrame, references: dict, specs: dict) -> dict:
    spec = specs.get(event.signal_id)
    compatible = bool(spec and spec.source == event.source and spec.horizon == event.horizon
                      and spec.research_commit == event.research_commit
                      and spec.evidence_scope == event.evidence_scope)
    ref = references.get(event.signal_id) if compatible else None
    stamp = pd.Timestamp(event.signal_date).normalize()
    vals = features.loc[stamp] if stamp in features.index else {}
    rows = feature_rows(vals, ref)
    reasons = []
    for row in rows:
        if row["outside_range"] or row["extreme"]:
            reason = row["label"] + f" {row['fixed_band']}"
            if row["outside_range"]:
                reason += "・歷史範圍外"
            if row["tail_nonoverlap"] is not None:
                reason += f"・尾端非重疊 {row['tail_nonoverlap']} 筆"
            reasons.append(reason)
    missing = [row["label"] for row in rows if row["value"] is None]
    if ref is None:
        status = "UNKNOWN"
        coverage = "NO_EXACT_REFERENCE"
        reasons.insert(0, "缺少相同研究變體／版本的固定參考")
    else:
        status = "CAUTION" if reasons else "UNKNOWN" if missing else "NO_RANGE_ALERT"
        coverage = "PARTIAL" if missing else "COMPLETE"
    if missing:
        reasons.append("缺值：" + "、".join(missing))
    return dict(signal_date=event.signal_date, target_date=event.target_date, signal_id=event.signal_id,
                source=event.source, module=MODULES.get(event.source, event.source), horizon=int(event.horizon),
                direction=event.direction, evidence_scope=event.evidence_scope,
                research_status=event.research_status, event_origin=event.event_origin,
                formal_vote_eligible=bool(is_production_vote(event)), status=status, coverage=coverage,
                reasons="；".join(reasons) or "未發現範圍警示（不代表模型有效）", features=rows)


def observed_performance(validation: pd.DataFrame, cutoff: str, specs) -> list[dict]:
    """Complete signal-day summaries. Not E7 rules; no hypothetical research hits."""
    frame = historical_validation_results(validation) if validation is not None else pd.DataFrame()
    result = []
    formal_specs = {s.signal_id: s for s in specs if s.research_status == "RETAINED" and s.activation_ready and s.evidence_scope == "absolute"}
    formal_ids = set(formal_specs)
    for source, label in MODULES.items():
        for origin in ("PRODUCTION", "BACKFILL"):
            base = dict(source=source, module=label, origin=origin, complete_days=0, matured_count=0,
                        hit_count=0, latest20_hit=None, latest20_directional_return=None, latest20_es10=None,
                        status="UNKNOWN")
            source_formal = any(s.signal_id in formal_ids and s.source == source for s in specs)
            if not source_formal:
                base.update(status="RESEARCH_ONLY", hit_count=None, matured_count=None)
            elif not frame.empty:
                subset = frame.loc[frame["source"].eq(source) & frame["event_origin"].eq(origin)
                                   & frame["signal_id"].isin(formal_ids) & frame["signal_date"].astype(str).le(cutoff)].copy()
                # Do not silently pool changed research definitions under an old ID.
                if not subset.empty:
                    compatible = subset.apply(lambda row: str(row["research_commit"]) == formal_specs[row["signal_id"]].research_commit
                                              and int(row["horizon"]) == formal_specs[row["signal_id"]].horizon
                                              and row["direction"] == formal_specs[row["signal_id"]].direction, axis=1)
                    # Incompatible variants invalidate their signal day rather than quietly disappearing.
                else:
                    compatible = pd.Series(False, index=subset.index, dtype=bool)
                # Count matured forecasts only; do not let an impossible future target become observed.
                valid = compatible & subset["maturity"].eq("MATURED") & subset["target_date"].astype(str).le(cutoff) & subset["directional_return"].notna()
                base["matured_count"] = int(valid.sum())
                base["hit_count"] = int((valid & subset["outcome"].eq("HIT")).sum())
                subset["complete"] = valid
                subset["hit"] = subset["outcome"].eq("HIT").astype(float)
                if not subset.empty:
                    days = subset.groupby("signal_date").agg(complete=("complete", "all"), hit=("hit", "mean"), signed=("directional_return", "mean"))
                    days = days.loc[days["complete"]].sort_index()
                    base["complete_days"] = len(days)
                    if len(days) >= 20:
                        latest = days.tail(20)
                        base.update(status="OBSERVED_UNCALIBRATED", latest20_hit=float(latest.hit.mean()),
                                    latest20_directional_return=float(latest.signed.mean()),
                                    latest20_es10=float(latest.signed.nsmallest(2).mean()))
            result.append(base)
    return result


def build_market_health(adjusted_close, breadth, trading_sessions, data_date, events, ledger, historical_validation) -> dict:
    """The only projection consumed by email, Streamlit and Work Site."""
    cutoff = _date(data_date)
    if cutoff < "2026-01-01":
        return unknown_health(cutoff, "固定參考尚未結束，禁止用於歷史即時預測")
    features = feature_frame(adjusted_close, breadth, trading_sessions, cutoff)
    current = features.loc[pd.Timestamp(cutoff)] if pd.Timestamp(cutoff) in features.index else {}
    market = feature_rows(current)
    any_extreme = any(row["extreme"] for row in market)
    known = sum(row["value"] is not None for row in market)
    market_state = "EXTREME" if any_extreme else "NO_EXTREME_OBSERVED" if known == 6 else "UNKNOWN"
    try:
        references = load_reference()
        ref_status = "AVAILABLE"
    except (OSError, ValueError, KeyError) as exc:
        logging.warning("Market health reference unavailable: %s", exc)
        references = {}
        ref_status = "UNKNOWN"
    specs = {s.signal_id: s for s in CANONICAL_SIGNALS}
    chosen = {}
    for event in matched_visible_events(tuple(ledger) + tuple(events)):
        if not (RETRO_START <= event.signal_date <= cutoff):
            continue
        key = _event_key(event)
        if key not in chosen or event.event_origin == "PRODUCTION":
            chosen[key] = event
    validation = historical_validation_results(historical_validation) if historical_validation is not None else pd.DataFrame()
    outcomes = {}
    for row in validation.to_dict("records"):
        key = (str(row["signal_date"]), str(row["signal_id"]), int(row["horizon"]), str(row["target_date"]))
        observed = row["maturity"] == "MATURED" and str(row["target_date"]) <= cutoff
        outcomes[key] = dict(outcome=str(row["outcome"]) if observed else "PENDING" if str(row["target_date"]) > cutoff else str(row["maturity"]),
                             directional_return=_finite(row.get("directional_return")) if observed else None)
    retrospective = []
    for key, event in sorted(chosen.items(), reverse=True):
        diag = diagnose_event(event, features, references, specs)
        # Research-only variants must not inherit another variant's outcome.
        default = "NOT_IN_FORMAL_LEDGER" if diag["formal_vote_eligible"] else "RESEARCH_ONLY"
        diag.update(outcomes.get(key, dict(outcome=default, directional_return=None)) if diag["formal_vote_eligible"] else dict(outcome=default, directional_return=None))
        retrospective.append(diag)
    sessions = _dates(trading_sessions).drop_duplicates().sort_values()
    future = sessions[sessions > pd.Timestamp(cutoff)]
    next_target = _date(future[0]) if len(future) else None
    current_signals = [r for r in retrospective if r["signal_date"] == cutoff or (next_target and r["target_date"] == next_target)]
    # Impact counts refer to exact triggered variants, never votes or causal effects.
    for feature in market:
        key = feature["feature"]
        for name, eligible in (("formal", True), ("research", False)):
            selected = [r for r in current_signals if r["formal_vote_eligible"] == eligible]
            diagnosed = [(r, next(f for f in r["features"] if f["feature"] == key)) for r in selected]
            feature[name + "_outside"] = sum(f["outside_range"] is True for r, f in diagnosed)
            feature[name + "_extreme"] = sum(f["extreme"] for r, f in diagnosed)
            feature[name + "_unknown"] = sum(f["outside_range"] is None for r, f in diagnosed)
    modules = []
    for source, label in MODULES.items():
        spec_rows = [s for s in CANONICAL_SIGNALS if s.source == source]
        eligible = sum(s.research_status == "RETAINED" and s.activation_ready and s.evidence_scope == "absolute" for s in spec_rows)
        daily = sum(s.daily_evaluation_ready for s in spec_rows)
        module_events = [e for e in events if e.source == source and e.signal_date == cutoff]
        daily_eval = [e for e in module_events if getattr(e, "daily_evaluation_ready", True) and e.research_status != "REJECTED"]
        evaluations_ok = bool(daily_eval) and all(e.evaluation_status in {"MATCHED", "VALID_NO_SIGNAL"} and e.availability_status == "KNOWN" and e.source_data_date == cutoff for e in daily_eval)
        affected = [r for r in current_signals if r["source"] == source]
        formal_ledger = validation.loc[validation["source"].eq(source) & validation["event_origin"].eq("PRODUCTION") & validation["signal_date"].astype(str).le(cutoff)] if not validation.empty else validation
        ledger_count = len(formal_ledger)
        ledger_state = "OBSERVED_FORMAL" if ledger_count else "NO_FORMAL_IN_LEDGER" if eligible else "NOT_FORMAL_ENABLED"
        modules.append(dict(source=source, module=label, registry_variants=len(spec_rows), formal_variants=int(eligible), daily_variants=int(daily),
                            production_ledger_count=ledger_count, production_ledger_state=ledger_state,
                            data_status="NOT_ACTIVATED" if not daily else "OBSERVED" if evaluations_ok else "UNKNOWN",
                            current_matched_variants=len(affected), caution_variants=sum(r["status"] == "CAUTION" for r in affected),
                            unknown_variants=sum(r["status"] == "UNKNOWN" or r["coverage"] != "COMPLETE" for r in affected)))
    health = dict(schema_version=1, mode="READ_ONLY_SHADOW", as_of_date=cutoff, reference_period=REFERENCE_PERIOD,
                reference_status=ref_status, reference_sha256=REFERENCE_SHA256, retrospective_since=RETRO_START,
                status="AVAILABLE" if known == 6 and references else "PARTIAL" if known else "UNKNOWN",
                market_state=market_state, market_features=market, next_target_date=next_target,
                current_signals=current_signals, retrospective=retrospective, modules=modules,
                performance=observed_performance(historical_validation, cutoff, CANONICAL_SIGNALS), notes=NOTES)
    return safe_apply_hit_reference(health, references)


def unknown_health(data_date: str, reason: str) -> dict:
    return dict(schema_version=1, mode="READ_ONLY_SHADOW", as_of_date=str(data_date), reference_period=REFERENCE_PERIOD,
                reference_status="UNKNOWN", hit_reference_status="UNKNOWN", status="UNKNOWN", market_state="UNKNOWN", market_features=[],
                next_target_date=None, current_signals=[], retrospective=[], modules=[], performance=[],
                retrospective_since=RETRO_START, notes=[reason] + NOTES)


def safe_market_health(adjusted_close, breadth, trading_sessions, data_date, events, ledger, historical_validation) -> dict:
    try:
        return build_market_health(adjusted_close, breadth, trading_sessions, data_date, events, ledger, historical_validation)
    except Exception as exc:
        logging.exception("Optional read-only market health calculation failed")
        return unknown_health(str(data_date), "監控資料不可用：" + type(exc).__name__)


def email_health_lines(health: dict) -> list[str]:
    lines = [f"市場健康監控（唯讀）｜{health.get('market_state', 'UNKNOWN')}｜資料/參考 {health.get('status', 'UNKNOWN')}"]
    if not health.get("market_features"):
        return lines + ["監控不可用，不可解讀為無警示。" + str(health.get("notes", [""])[0]), "正式票不變。"]
    if health.get("market_features"):
        lines.append("歷史區間（固定2015–2025）：" + "；".join(
            f"{r['label']} {r['value']:.2%} ({r['fixed_band']})" if r["value"] is not None else f"{r['label']} UNKNOWN"
            for r in health["market_features"]
        ))
    lines.append("ALL＝所有歷史樣本；HIT＝ABS/REL/COND 成功樣本（描述性，不改正式票）｜HIT 參考 " + str(health.get("hit_reference_status", "UNKNOWN")))
    for r in health["market_features"]:
        pair = lambda key: f"{r.get('formal_' + key, 'UNKNOWN')}/{r.get('research_' + key, 'UNKNOWN')}"
        lines.append(f"異常影響範圍｜{r['label']}：ALL範圍外 {pair('outside')}；ALL未能比較 {pair('unknown')}；HIT範圍外 {pair('hit_outside')}；HIT未能比較 {pair('hit_unknown')}；極端尾端 {pair('extreme')}（正式/研究，各自觸發日）")
    for label, eligible in (("正式資格", True), ("研究（不計票）", False)):
        affected = [r for r in health.get("current_signals", []) if r["formal_vote_eligible"] == eligible and affected_evidence(r)]
        lines.append(f"{label}｜今日/下一目標日觸發日證據：{len(affected)} 變體需保守解讀或資料不足（非票數）")
        for row in affected:
            lines.append(f"{row['signal_date']}→{row['target_date']}｜{row['signal_id']}｜{row['status']}/{row['coverage']}｜{row['reasons']}｜{row.get('hit_evidence_type', 'UNKNOWN')} {row.get('hit_status', 'UNKNOWN')}")
            for f in row["features"]:
                if not (f.get("extreme") or f.get("outside_range") is not False or f.get("hit_outside_range") is not False):
                    continue
                fmt = lambda x: f"{x:.4%}" if x is not None else "UNKNOWN"
                bounds = lambda prefix: f"{fmt(f.get(prefix+'reference_min'))}～{fmt(f.get(prefix+'reference_max'))}"
                lines.append(f"  {f['label']} 觸發值 {fmt(f.get('value'))}｜ALL {bounds('')} N={f.get('all_reference_n', 'UNKNOWN')} 範圍外={f.get('outside_range')}｜HIT {bounds('hit_')} N={f.get('hit_reference_n', 'UNKNOWN')} 範圍外={f.get('hit_outside_range')}｜HIT尾端低/高 {f.get('hit_tail_low')}/{f.get('hit_tail_high')}")
    if health.get("modules"):
        lines.append("模組資料：" + "；".join(f"{r['module']} {r['data_status']}" for r in health["modules"]))
    if health.get("modules"):
        lines.append("實際正式 ledger（PRODUCTION，含未成熟）：" + "；".join(f"{r['module']} {r.get('production_ledger_count', '—')}筆／{r.get('production_ledger_state', 'UNKNOWN')}" for r in health["modules"]))
    lines.append("警示不等於模型失效、方向反轉或部位建議；正式票不變。")
    return lines


def email_performance_lines(health: dict) -> list[str]:
    lines = ["模型績效監控（觀察值，非校準警報；完整成熟訊號日等權）："]
    if not health.get("performance"):
        return lines + ["UNKNOWN：監控資料不足。"]
    for r in health.get("performance", []):
        if r["origin"] != "PRODUCTION":
            continue
        if r["status"] == "RESEARCH_ONLY":
            lines.append(f"{r['module']}：僅研究，不製造正式方向命中率。")
        elif r["latest20_hit"] is None:
            lines.append(f"{r['module']}：UNKNOWN，完整成熟日 {r['complete_days']}/20；已成熟 {r['matured_count']} 筆。")
        else:
            lines.append(f"{r['module']}：最近20日 HIT {r['latest20_hit']:.2%}；平均方向報酬 {r['latest20_directional_return']:+.3%}；ES10 {r['latest20_es10']:+.3%}。")
    return lines


def valid_health_payload(health: object, data_date: str) -> bool:
    """Version/date/shape gate for the optional, checksummed presentation artifact."""
    return (isinstance(health, dict) and health.get("schema_version") == 1
            and health.get("mode") == "READ_ONLY_SHADOW" and health.get("as_of_date") == str(data_date)
            and health.get("status") in {"AVAILABLE", "PARTIAL", "UNKNOWN"}
            and health.get("market_state") in {"EXTREME", "NO_EXTREME_OBSERVED", "UNKNOWN"}
            and all(isinstance(health.get(k), list) for k in ("market_features", "current_signals", "retrospective", "modules", "performance", "notes")))
