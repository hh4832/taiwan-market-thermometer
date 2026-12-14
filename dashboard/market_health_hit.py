"""Frozen Phase E ALL/HIT comparison supplement; no forecast or vote changes.

Compact fields: ALL_n:HIT_n:HIT_min*1e8:HIT_max*1e8:HIT_low_tail:HIT_high_tail.
Blank HIT fields mean no direction-outcome definition, not zero. The original
ALL reference stays immutable. The HIT subset is descriptive only.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import math
from pathlib import Path

REFERENCE = Path(__file__).resolve().parents[1] / "data/reference/phase_e_health_hit_reference.csv"
HIT_SHA256 = "ef2b340ed0a98186bff629608d0529c0462518e59fcc94bb914b5cb5d05826d8"
ALL_SHA256 = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646"
FEATURES = ("return20", "return5", "bias20", "rv20", "er20", "up_ratio")
NOTE = ("HIT 只採固定參考期間原始方向命中事件；relative／conditional 無方向 HIT 定義，"
        "標為 UNKNOWN。HIT 範圍較窄受樣本數影響，並非失敗機率、有效性檢定或正式停用門檻。")


def load_hit_reference(path=REFERENCE):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != HIT_SHA256:
        raise ValueError("Phase E HIT reference checksum mismatch")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    if tuple(reader.fieldnames or ()) != ("signal_id", *FEATURES):
        raise ValueError("invalid HIT reference schema")
    out = {}
    for row in reader:
        sid = row["signal_id"]
        if sid in out:
            raise ValueError("duplicate HIT reference ID")
        parsed = {}
        for f in FEATURES:
            parts = row[f].split(":")
            if len(parts) != 6:
                raise ValueError("invalid HIT field")
            n, hn, lo, hi, nl, nh = [int(x) if x else None for x in parts]
            if n is None or n < 0:
                raise ValueError("invalid ALL sample size")
            if hn is None:
                if any(x is not None for x in (lo, hi, nl, nh)):
                    raise ValueError("undefined HIT has numeric support")
            elif not (0 <= hn <= n and nl is not None and nh is not None
                      and 0 <= nl <= hn and 0 <= nh <= hn
                      and ((hn == 0 and lo is None and hi is None)
                           or (hn > 0 and lo is not None and hi is not None and lo <= hi))):
                raise ValueError("invalid HIT range/support")
            parsed[f] = (n, hn, None if lo is None else lo / 1e8,
                         None if hi is None else hi / 1e8, nl, nh)
        out[sid] = parsed
    if len(out) != 59:
        raise ValueError("incomplete HIT reference")
    return out


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def hit_issue(row):
    return any("hit_outside_range" in f and f["hit_outside_range"] is not False
               for f in row.get("features", []))


def add_hit_reference(health: dict, *, path=REFERENCE, source="PRODUCTION_READ_ONLY") -> dict:
    """Extend the optional projection only; original ALL fields/status/outcomes stay unchanged.

    Original ALL bounds were emitted only after exact registry/version matching.
    Unknown ALL bounds or an incompatible reference checksum never authorize
    a HIT comparison.
    """
    try:
        refs = load_hit_reference(path)
        available = (health.get("reference_status") == "AVAILABLE"
                     and health.get("reference_sha256") == ALL_SHA256)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logging.warning("Optional HIT reference unavailable: %s", exc)
        refs, available = {}, False
    health["hit_reference_status"] = "AVAILABLE" if available else "UNKNOWN"
    health["hit_reference_sha256"] = HIT_SHA256 if available else None
    health["hit_projection_source"] = source
    if NOTE not in health.setdefault("notes", []):
        health["notes"].append(NOTE)
    for event in health.get("retrospective", []) + health.get("current_signals", []):
        for f in event.get("features", []):
            f.update(reference_n=None, hit_reference_min=None, hit_reference_max=None,
                     hit_reference_n=None, hit_tail_low=None, hit_tail_high=None,
                     hit_tail_nonoverlap=None, hit_outside_range=None,
                     hit_reference_reason="NO_EXACT_REFERENCE" if available else "REFERENCE_UNAVAILABLE")
            ref = refs.get(event.get("signal_id"), {}).get(f.get("feature"))
            if not (available and ref and event.get("coverage") != "NO_EXACT_REFERENCE"
                    and _finite(f.get("reference_min")) and _finite(f.get("reference_max"))):
                continue
            n, hn, lo, hi, nl, nh = ref
            f["reference_n"] = n
            if event.get("evidence_scope") != "absolute" or hn is None:
                f["hit_reference_reason"] = "HIT_NOT_DEFINED"
                continue
            if hn == 0:
                f.update(hit_reference_n=0, hit_tail_low=nl, hit_tail_high=nh,
                         hit_reference_reason="NO_HIT_SAMPLES")
                continue
            if not (f["reference_min"] <= lo <= hi <= f["reference_max"]):
                f["hit_reference_reason"] = "REFERENCE_MISMATCH"
                continue
            val = f.get("value")
            f.update(hit_reference_min=lo, hit_reference_max=hi, hit_reference_n=hn,
                     hit_tail_low=nl, hit_tail_high=nh,
                     hit_tail_nonoverlap=nl if f.get("fixed_band") == "P0-1" else nh if f.get("fixed_band") == "P99-100" else None,
                     hit_reference_reason="AVAILABLE" if _finite(val) else "MISSING_VALUE",
                     hit_outside_range=bool(val < lo or val > hi) if _finite(val) else None)
        comparisons = [f.get("hit_outside_range") for f in event.get("features", [])]
        event["hit_status"] = ("OUTSIDE" if any(v is True for v in comparisons)
                               else "UNKNOWN" if len(comparisons) != 6 or any(v is None for v in comparisons)
                               else "IN_RANGE")
    for row in health.get("market_features", []):
        for name, eligible in (("formal", True), ("research", False)):
            matches = [next((f for f in e.get("features", []) if f.get("feature") == row.get("feature")), {})
                       for e in health.get("current_signals", []) if e.get("formal_vote_eligible") is eligible]
            row[name + "_hit_outside"] = sum(f.get("hit_outside_range") is True for f in matches)
            row[name + "_hit_unknown"] = sum(f.get("hit_outside_range") is None for f in matches)
    return health
