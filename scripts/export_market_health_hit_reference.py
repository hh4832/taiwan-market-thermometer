"""Reproduce ALL byte-for-byte, then export the HIT subset from Phase E events.

Usage: python scripts/export_market_health_hit_reference.py <extracted-zip-root> <output-dir>
Requires original phase_e_extension_20261214 and phase_e1b_e3_20261214 folders.
"""
from pathlib import Path
import hashlib
import math
import sys
import numpy as np
import pandas as pd

F = ["return20", "return5", "bias20", "rv20", "er20", "up_ratio"]
ALL_SHA = "0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646"
HIT_SHA = "ef2b340ed0a98186bff629608d0529c0462518e59fcc94bb914b5cb5d05826d8"
START, STOP = pd.Timestamp("2015-06-01"), pd.Timestamp("2026-01-01")


def nonoverlap(g):
    n = 0
    last = np.iinfo(np.int64).min
    for a, b in g.sort_values(["exit", "entry"])[["entry", "exit"]].to_numpy(dtype="datetime64[ns]").astype("int64"):
        if a > last:
            n += 1
            last = b
    return n


def export(root, dest):
    root, dest = Path(root), Path(dest)
    p = root / "phase_e_extension_20261214"
    daily = root / "phase_e1b_e3_20261214/daily_features_e1b.csv"
    e = pd.read_csv(p / "expanded_event_features.csv", parse_dates=["signal_date", "entry", "exit"])
    d = pd.read_csv(daily, parse_dates=["date"])
    r = e[e.cohort.eq("HISTORY") & e.matured & e.signal_date.ge(START) & e.signal_date.lt(STOP) & e.exit.lt(STOP)].copy()
    m = d[d.date.ge(START) & d.date.lt(STOP)]
    assert len(r) == 13633 and r.signal_id.nunique() == 59
    assert not r.duplicated(["signal_id", "signal_date"]).any()
    assert r.loc[r.scope.ne("absolute"), "hit"].isna().all()
    assert r.loc[r.scope.eq("absolute"), "hit"].isin([0, 1]).all()
    for f in F:
        a = np.sort(m[f].dropna().to_numpy())
        x = r[f].to_numpy()
        r[f+"_fixed"] = (np.searchsorted(a, x, "left") + np.searchsorted(a, x, "right")) / (2*len(a))
        r.loc[r[f].isna(), f+"_fixed"] = np.nan
    old = pd.read_csv(p / "signal_specific_raw_ranges.csv").set_index(["signal_id", "feature"])
    support = pd.read_csv(p / "support_by_signal_state.csv").query('reference == "fixed"').set_index(["signal_id", "feature", "band"])
    all_lines = ["signal_id," + ",".join(F)]
    hit_lines = all_lines.copy()
    audit = []
    for sid, g in r.groupby("signal_id"):
        assert g.scope.nunique() == 1
        aa, hh = [sid], [sid]
        for f in F:
            a = g[g[f].notna()]
            h = a[a.hit.eq(1)]
            x = old.loc[(sid, f)]
            nl = nonoverlap(a[a[f+"_fixed"].le(.01)])
            nh = nonoverlap(a[a[f+"_fixed"].ge(.99)])
            assert len(a) == x.n
            assert np.isclose(a[f].min(), x.minimum, rtol=0, atol=1e-14)
            assert np.isclose(a[f].max(), x.maximum, rtol=0, atol=1e-14)
            assert nl == support.loc[(sid,f,"P0-1"),"nonoverlap"]
            assert nh == support.loc[(sid,f,"P99-100"),"nonoverlap"]
            alo, ahi = math.floor(a[f].min()*1e8), math.ceil(a[f].max()*1e8)
            aa.append(f"{alo}:{ahi}:{nl}:{nh}")
            known = g.scope.iloc[0] == "absolute"
            hn = len(h) if known else None
            hl = nonoverlap(h[h[f+"_fixed"].le(.01)]) if known else None
            hu = nonoverlap(h[h[f+"_fixed"].ge(.99)]) if known else None
            hmin, hmax = (h[f].min(), h[f].max()) if len(h) else (None, None)
            hh.append(":".join(str(v) if v is not None else "" for v in (
                len(a), hn, math.floor(hmin*1e8) if hmin is not None else None,
                math.ceil(hmax*1e8) if hmax is not None else None, hl, hu)))
            audit.append(dict(signal_id=sid, module=g.module.iloc[0], scope=g.scope.iloc[0],
                feature=f, all_n=len(a), all_min=a[f].min(), all_max=a[f].max(),
                all_tail_low=nl, all_tail_high=nh, hit_n=hn, hit_min=hmin,
                hit_max=hmax, hit_tail_low=hl, hit_tail_high=hu))
        all_lines.append(",".join(aa))
        hit_lines.append(",".join(hh))
    def raw(lines):
        return ("\n".join(lines)+"\n").encode()
    if hashlib.sha256(raw(all_lines)).hexdigest() != ALL_SHA:
        raise ValueError("ALL reference parity failure; no export")
    if hashlib.sha256(raw(hit_lines)).hexdigest() != HIT_SHA:
        raise ValueError("HIT reference checksum failure; no export")
    dest.mkdir(parents=True, exist_ok=True)
    (dest/"phase_e_health_reference.csv").write_bytes(raw(all_lines))
    (dest/"phase_e_health_hit_reference.csv").write_bytes(raw(hit_lines))
    pd.DataFrame(audit).to_csv(dest/"phase_e_all_hit_audit.csv", index=False)
    print("ALL and HIT checksums verified", ALL_SHA, HIT_SHA)


if __name__ == "__main__":
    export(sys.argv[1], sys.argv[2])
