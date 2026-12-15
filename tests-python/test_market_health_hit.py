"""Test frozen supplement parity, fail-closed behavior, and actual latest snapshot."""
import copy
import hashlib
import json
from pathlib import Path
import pytest
from dashboard.market_health import load_reference
from dashboard.research_registry import CANONICAL_SIGNALS
from dashboard.market_health_hit import (load_hit_reference, apply_hit_reference, safe_apply_hit_reference,
    HIT_REFERENCE, HIT_REFERENCE_SHA256)

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/"tests/fixtures/market-health-hit-2026-12-14.json"

def legacy_refs():
    a=load_reference(ROOT/"data/reference/phase_e_health_reference_59.csv")
    return a,load_hit_reference(a,ROOT/"data/reference/phase_e_health_hit_reference_59.csv")

def test_frozen_hit_reference_shape_and_subsets():
    a=load_reference(); h=load_hit_reference(a)
    assert hashlib.sha256(HIT_REFERENCE.read_bytes()).hexdigest()==HIT_REFERENCE_SHA256
    assert len(h)==67 and sum(len(x) for x in h.values())==402
    assert sum(v["up_ratio"]["hit_reference_n"] for v in h.values())==9288
    assert sum(v["up_ratio"]["all_reference_n"] for v in h.values())==16318
    assert sum(v["up_ratio"]["hit_unknown_n"] for v in h.values())==0
    registry={row.signal_id:row for row in CANONICAL_SIGNALS}
    split={"ABS_HIT":0,"REL_HIT":0,"COND_HIT":0}
    for sid,features in h.items():
        row=registry[sid]
        kind="COND_HIT" if row.direction_mode=="conditional" else "REL_HIT" if row.evidence_scope=="relative" else "ABS_HIT"
        split[kind]+=features["up_ratio"]["hit_reference_n"]
    assert split=={"ABS_HIT":4417,"REL_HIT":3908,"COND_HIT":963}
    for sid,rows in h.items():
        for f,r in rows.items():
            lo,hi,_,_=a[sid][f]
            assert lo<=r["hit_reference_min"]<=r["hit_reference_max"]<=hi

def test_actual_dec14_snapshot_exact_counts_and_no_vote_changes():
    fixture=json.loads(FIXTURE.read_text())
    original=fixture["health"]; health=copy.deepcopy(original)
    a,h=legacy_refs(); apply_hit_reference(health,a,h)
    assert health["hit_reference_status"]=="AVAILABLE"
    keys=("formal_hit_outside","research_hit_outside","formal_hit_unknown","research_hit_unknown")
    assert [[f[k] for k in keys] for f in health["market_features"]]==fixture["expected"]
    all_keys=("formal_outside","research_outside","formal_unknown","research_unknown")
    assert [[f[k] for k in all_keys] for f in health["market_features"]]==[
        [0,0,0,1], [0,1,0,1], [0,1,0,1], [5,2,0,1], [0,0,0,1], [0,0,0,1],
    ]
    for before,after in zip(original["current_signals"],health["current_signals"]):
        assert all(after[k]==v for k,v in before.items() if k!="features")
        for x,y in zip(before["features"],after["features"]):
            assert all(y[k]==v for k,v in x.items())
            assert not (x["outside_range"] is True and y["hit_outside_range"] is False)
    missing=next(r for r in health["current_signals"] if r["coverage"]=="NO_EXACT_REFERENCE")
    assert missing["hit_status"]=="UNKNOWN" and all(f["hit_outside_range"] is None for f in missing["features"])
    assert all(r["outcome"]=="RESEARCH_ONLY" for r in health["current_signals"] if not r["formal_vote_eligible"])
    json.dumps(health,allow_nan=False)

def test_checksum_failure_and_missing_values_preserve_all(tmp_path):
    a,h=legacy_refs()
    path=tmp_path/"bad.csv"; path.write_text("bad")
    with pytest.raises(ValueError): load_hit_reference(a,path)
    fixture=json.loads(FIXTURE.read_text()); health=fixture["health"]
    first=health["current_signals"][1]["features"][0]
    first["value"]=None
    apply_hit_reference(health,a,h)
    assert first["hit_outside_range"] is None
    apply_hit_reference(health,a,{})
    assert health["hit_reference_status"]=="UNKNOWN"
    assert all(f["hit_outside_range"] is None for r in health["current_signals"] for f in r["features"])
    assert health["market_features"][3]["formal_outside"]==5

def test_email_shows_all_hit_details_and_actual_numbers():
    from dashboard.daily_email import _market_health_html
    from dashboard.market_health import email_health_lines
    fixture=json.loads(FIXTURE.read_text()); health=fixture["health"]
    a,h=legacy_refs(); apply_hit_reference(health,a,h)
    body=_market_health_html(health); plain="\n".join(email_health_lines(health))
    assert "ALL範圍外 正/研" in body and "HIT範圍外 正/研" in body
    assert "ABS_HIT" in body and "REL_HIT" in body and "HIT上下限及支持" in body
    assert "HIT範圍外 4/1" in plain
    assert "HIT未能比較 0/1" in plain


def test_added_c3_actual_dec15_and_registry_version_guard():
    import pandas as pd
    from dataclasses import replace
    from test_market_health import event,SPECS
    from dashboard.market_health import diagnose_event,FEATURES,REFERENCE_SHA256
    from dashboard.market_health_hit import HIT_VERSION
    sid="futures_foreign_change_pr80_100_c3"
    a=load_reference(); h=load_hit_reference(a)
    olda,oldh=legacy_refs()
    assert all(a[k]==v and h[k]==oldh[k] for k,v in olda.items())
    values=pd.DataFrame([[-.095745,-.069003,-.074780,.039885,.164534,.221972]],columns=FEATURES,index=pd.to_datetime(["2026-12-15"]))
    e=event(sid,signal_date="2026-12-15",target_date="2026-12-18")
    row=diagnose_event(e,values,a,SPECS)
    assert row["coverage"]=="COMPLETE" and row["status"]=="CAUTION"
    assert row["formal_vote_eligible"] is False and row["research_status"]=="RETEST"
    health={"reference_sha256":REFERENCE_SHA256,"reference_status":"AVAILABLE","current_signals":[row],"retrospective":[],"market_features":[],"notes":[]}
    apply_hit_reference(health,a,h)
    assert health["hit_reference_version"]==HIT_VERSION
    assert row["hit_coverage"]=="COMPLETE" and row["hit_status"]=="CAUTION"
    rv=next(f for f in row["features"] if f["feature"]=="rv20")
    assert rv["outside_range"] is True and rv["hit_outside_range"] is True
    assert h[sid]["up_ratio"]["all_reference_n"]==537 and h[sid]["up_ratio"]["hit_reference_n"]==301
    bad=diagnose_event(replace(e,research_commit="mismatch"),values,a,SPECS)
    assert bad["coverage"]=="NO_EXACT_REFERENCE"
