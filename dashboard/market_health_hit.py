"""Frozen Phase E evidence HIT supplement. Presentation only.

ALL range compatibility is mandatory; missing or invalid supplement does not
invalidate original ALL diagnostics. ABS/REL/COND labels never change outcomes.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import math
from pathlib import Path

HIT_REFERENCE = Path(__file__).resolve().parents[1] / "data/reference/phase_e_health_hit_reference.csv"
HIT_REFERENCE_SHA256 = "db3a456dfd3b5167286c2444dafdf19091ec62a6b8dd5057bc814a36c263ae83"
LEGACY_HIT_REFERENCE_SHA256 = "119ab712fb120ac6f2f8d54176db78ea5c48e4e6c04a55f882913a2d2b5743cc"
ALL_REFERENCE_SHA256 = "fb97c27d865dbeebec18f9442de70fb6aaa60f4217bd846ced0ca2c4d56df00b"
LEGACY_ALL_REFERENCE_SHA256 = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646"
HIT_VERSION = "PHASE_E_EVIDENCE_HIT_V2"
FEATURES = ("return20", "return5", "bias20", "rv20", "er20", "up_ratio")
HIT_TYPES = {"absolute": "ABS_HIT", "relative": "REL_HIT", "conditional": "COND_HIT"}
CONDITIONAL_IDS = {
    "margin_sell_prior5_c3", "margin_sell_prior5_c5", "margin_buy_prior5_c5",
    "margin_buy_prior5_c10", "margin_buy_prior5_c20", "margin_sell_prior5_k5_c10",
    "margin_sell_prior5_k5_c20", "short_repayment_prior5_c5",
    "short_repayment_prior5_c10", "short_cover_prior5_c5", "short_cover_prior5_c10",
    "short_cover_prior5_k3_c20", "short_repayment_prior5_k10_w126_c20",
    "short_sell_prior5_c5",
}
HIT_NOTE = "HIT 為各研究類型成功案例的描述性子集（ABS_HIT／REL_HIT／COND_HIT），非正式勝率、非因果效果、非校準告警；落在 HIT 範圍內不代表較高命中機率。"


def load_hit_reference(all_refs: dict, path: Path = HIT_REFERENCE) -> dict:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != HIT_REFERENCE_SHA256 and not (path != HIT_REFERENCE and digest == LEGACY_HIT_REFERENCE_SHA256):
        raise ValueError("Phase E HIT checksum mismatch")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    if reader.fieldnames != ["signal_id", *FEATURES] or len(all_refs) != (67 if digest == HIT_REFERENCE_SHA256 else 59):
        raise ValueError("invalid Phase E reference schema")
    result = {}
    for row in reader:
        sid = row["signal_id"]
        if sid in result or sid not in all_refs:
            raise ValueError("unexpected HIT reference ID")
        result[sid] = {}
        for f in FEATURES:
            parts = row[f].split(":")
            if len(parts) != 8:
                raise ValueError("invalid HIT fields")
            an, en, un, hn, lo, hi, nl, nh = [int(x) if x != "" else None for x in parts]
            alo, ahi, aln, ahn = all_refs[sid][f]
            if None in (an, en, un) or min(an, en, un) < 0 or en + un != an:
                raise ValueError("invalid HIT sample accounting")
            if hn is None:
                if en != 0 or any(x is not None for x in (lo, hi, nl, nh)):
                    raise ValueError("undefined HIT reference has values")
            elif not 0 <= hn <= en or nl is None or nh is None or not 0 <= nl <= min(hn, aln) or not 0 <= nh <= min(hn, ahn):
                raise ValueError("invalid HIT counts")
            elif hn == 0:
                if lo is not None or hi is not None:
                    raise ValueError("empty HIT reference has bounds")
            elif lo is None or hi is None or not alo <= lo / 1e8 <= hi / 1e8 <= ahi:
                raise ValueError("HIT bounds not contained in ALL")
            result[sid][f] = dict(all_reference_n=an, hit_evaluable_n=en, hit_unknown_n=un,
                hit_reference_n=hn, hit_reference_min=lo / 1e8 if lo is not None else None,
                hit_reference_max=hi / 1e8 if hi is not None else None,
                hit_tail_low=nl, hit_tail_high=nh, all_tail_low=aln, all_tail_high=ahn)
    if result.keys() != all_refs.keys():
        raise ValueError("incomplete HIT reference")
    return result


def apply_hit_reference(health: dict, all_refs: dict, hit_refs: dict) -> dict:
    """Add shadow-only fields, retaining all existing statuses/counts/outcomes."""
    legacy = len(all_refs) == 59 and len(hit_refs) == 59
    expected_all = LEGACY_ALL_REFERENCE_SHA256 if legacy else ALL_REFERENCE_SHA256
    available = bool(hit_refs and all_refs and health.get("reference_sha256") == expected_all
                     and health.get("reference_status") == "AVAILABLE")
    health.update(hit_reference_version="PHASE_E_EVIDENCE_HIT_V1" if legacy else HIT_VERSION, hit_reference_status="AVAILABLE" if available else "UNKNOWN",
                  hit_reference_sha256=(LEGACY_HIT_REFERENCE_SHA256 if legacy else HIT_REFERENCE_SHA256) if available else None)
    for group in ("current_signals", "retrospective"):
        for event in health.get(group, []):
            kind = ("COND_HIT" if event.get("signal_id") in CONDITIONAL_IDS else
                    HIT_TYPES.get(event.get("evidence_scope"), "UNKNOWN"))
            event["hit_evidence_type"] = kind
            comparable = available and kind != "UNKNOWN" and event.get("coverage") != "NO_EXACT_REFERENCE"
            sid = event["signal_id"]
            for f in event["features"]:
                name = f["feature"]
                a = all_refs.get(sid, {}).get(name) if comparable else None
                ref = hit_refs.get(sid, {}).get(name) if a and f.get("reference_min") == a[0] and f.get("reference_max") == a[1] else None
                if ref is None:
                    ref = dict.fromkeys(("all_reference_n", "hit_evaluable_n", "hit_unknown_n", "hit_reference_n",
                        "hit_reference_min", "hit_reference_max", "hit_tail_low", "hit_tail_high", "all_tail_low", "all_tail_high"))
                f.update(ref)
                lo, hi, val = f["hit_reference_min"], f["hit_reference_max"], f.get("value")
                f["hit_outside_range"] = bool(val < lo or val > hi) if lo is not None and hi is not None and isinstance(val, (int, float)) and math.isfinite(val) else None
                f["hit_tail_nonoverlap"] = f["hit_tail_low"] if f["fixed_band"] == "P0-1" else f["hit_tail_high"] if f["fixed_band"] == "P99-100" else None
            flags = [f["hit_outside_range"] for f in event["features"]]
            event["hit_status"] = "CAUTION" if any(x is True for x in flags) else "UNKNOWN" if not flags or any(x is None for x in flags) else "NO_RANGE_ALERT"
            event["hit_coverage"] = "UNKNOWN" if not flags or all(x is None for x in flags) else "PARTIAL" if any(x is None for x in flags) else "COMPLETE"
    for market in health.get("market_features", []):
        for name, eligible in (("formal", True), ("research", False)):
            flags = [next((f.get("hit_outside_range") for f in r["features"] if f["feature"] == market["feature"]), None)
                     for r in health.get("current_signals", []) if r["formal_vote_eligible"] == eligible]
            market[name + "_hit_outside"] = sum(x is True for x in flags)
            market[name + "_hit_unknown"] = sum(x is None for x in flags)
    health["notes"] = list(dict.fromkeys([*health.get("notes", []), HIT_NOTE]))
    return health


def safe_apply_hit_reference(health: dict, all_refs: dict) -> dict:
    try:
        refs = load_hit_reference(all_refs) if all_refs else {}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logging.warning("Market health HIT reference unavailable: %s", exc)
        refs = {}
    return apply_hit_reference(health, all_refs, refs)


def affected_evidence(row: dict) -> bool:
    return (row.get("status") != "NO_RANGE_ALERT" or row.get("coverage") != "COMPLETE"
            or row.get("hit_status", "UNKNOWN") != "NO_RANGE_ALERT")
