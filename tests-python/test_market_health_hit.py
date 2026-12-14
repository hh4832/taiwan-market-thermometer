"""ALL/HIT subset regression, including the actual 2026-12-14 published projection."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from dashboard.market_health import load_reference
from dashboard.market_health_hit import add_hit_reference, load_hit_reference, FEATURES, HIT_SHA256
from dashboard.daily_email import _market_health_html
from dashboard.market_health import email_health_lines

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/market-health-hit-20261214.json"


def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_frozen_hit_reference_is_exact_id_subset_of_frozen_all_reference():
    all_ref, hit_ref = load_reference(), load_hit_reference()
    assert set(all_ref) == set(hit_ref)
    assert len(hit_ref) == 59
    defined = set()
    for sid, features in hit_ref.items():
        for key, (n, hn, lo, hi, nl, nh) in features.items():
            all_lo, all_hi, all_nl, all_nh = all_ref[sid][key]
            assert n > 0
            if hn is None:
                assert all(x is None for x in (lo, hi, nl, nh))
            else:
                defined.add(sid)
                assert 0 < hn <= n
                assert all_lo <= lo <= hi <= all_hi
                assert 0 <= nl <= all_nl and 0 <= nh <= all_nh
    assert len(defined) == 24
    assert sum(hit_ref[sid]["up_ratio"][1] or 0 for sid in hit_ref) == 3551


def test_latest_actual_published_run_all_hit_counts_and_exact_id():
    f = fixture()
    original = deepcopy(f["health"])
    h = add_hit_reference(deepcopy(original))
    assert h["mode"] == "READ_ONLY_SHADOW"
    assert h["hit_reference_sha256"] == HIT_SHA256
    assert h["as_of_date"] == f["provenance"]["data_date"] == "2026-12-14"
    assert len(h["current_signals"]) == 9
    for row in h["market_features"]:
        assert [row[k] for k in f["expected_count_keys"]] == f["expected_counts"][row["feature"]]
    for old, new in zip(original["current_signals"], h["current_signals"]):
        for key, val in old.items():
            if key != "features":
                assert new[key] == val
        for a, b in zip(old["features"], new["features"]):
            assert all(b[k] == v for k, v in a.items())
    breadth = next(e for e in h["current_signals"] if e["signal_date"] == "2026-12-14"
        and e["signal_id"] == "breadth_big_up_ratio_5d_pr126_60_80_c3")
    r = breadth["features"][0]
    assert r["outside_range"] is False and r["hit_outside_range"] is True
    assert r["reference_n"] == 484 and r["hit_reference_n"] == 291
    assert r["hit_reference_min"] == pytest.approx(-.08374385)
    assert breadth["features"][3]["hit_tail_nonoverlap"] == 0
    opt = next(e for e in h["current_signals"] if e["source"] == "options")
    assert all(x["hit_outside_range"] is None and x["hit_reference_reason"] == "HIT_NOT_DEFINED"
               and x["hit_reference_n"] is None for x in opt["features"])
    unknown = next(e for e in h["current_signals"] if e["coverage"] == "NO_EXACT_REFERENCE")
    assert all(x["hit_outside_range"] is None and x["reference_n"] is None for x in unknown["features"])
    assert "HIT 範圍外" in "\n".join(email_health_lines(h))
    html = _market_health_html(h)
    assert "HIT 範圍外 正/研" in html and "HIT 未能比較 正/研" in html
    assert "-8.3744%" in html and "N=291" in html and "HIT_NOT_DEFINED" in html
    assert "正式票不變" in html
    json.dumps(h, allow_nan=False)


def test_missing_value_reference_and_checksum_fail_closed(tmp_path):
    h = fixture()["health"]
    first = next(e for e in h["current_signals"] if e["formal_vote_eligible"])
    first["features"][0]["value"] = None
    result = add_hit_reference(h)
    r = first["features"][0]
    assert r["hit_reference_n"] is not None
    assert r["hit_outside_range"] is None and r["hit_reference_reason"] == "MISSING_VALUE"
    broken = tmp_path / "corrupt.csv"
    broken.write_text("wrong", encoding="utf-8")
    result = add_hit_reference(fixture()["health"], path=broken)
    assert result["hit_reference_status"] == "UNKNOWN"
    assert all(x["formal_hit_unknown"] == 5 and x["research_hit_unknown"] == 4
               and x["formal_hit_outside"] == 0 and x["research_hit_outside"] == 0
               for x in result["market_features"])
    result = fixture()["health"]
    result["reference_sha256"] = "mismatch"
    result = add_hit_reference(result)
    assert result["hit_reference_status"] == "UNKNOWN"
    assert all(x["formal_hit_unknown"] == 5 for x in result["market_features"])
