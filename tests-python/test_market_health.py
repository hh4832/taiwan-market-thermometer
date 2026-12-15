"""Read-only market health regression checks; no changes to vote/outcome semantics."""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dashboard.market_health import (band, feature_frame, load_reference, diagnose_event,
    build_market_health, observed_performance, unknown_health, email_health_lines,
    email_performance_lines, FEATURES)
from dashboard.research_registry import CANONICAL_SIGNALS
from dashboard.signal_engine import SignalEvent, production_events
from dashboard.historical_validation import HISTORICAL_VALIDATION_COLUMNS, empty_historical_validation
from dashboard.forecast_calendar import build_forecast_calendar
from dashboard.dashboard_source import write_current_run_artifacts, load_current_run_artifacts
from dashboard.daily_email import build_vnext_report
from dashboard.work_site_publication import build_work_site_payload

SPECS = {s.signal_id: s for s in CANONICAL_SIGNALS}
FUTURE = "futures_foreign_change_pr0_20_c1"
OPTION = "options_volume_pcr_w252_5_20_c2"


def event(sid=FUTURE, signal_date="2026-11-06", target_date="2026-11-09", **changes):
    s = SPECS[sid]
    values = dict(signal_date=signal_date, signal_id=sid, economic_signal_id=s.economic_signal_id,
        source=s.source, subject=s.subject, direction=s.direction, horizon=s.horizon, target_date=target_date,
        matched=True, evaluation_status="MATCHED", research_status=s.research_status,
        evidence_grade=s.evidence_grade, raw_value=1., normalized_value=10., threshold="test",
        historical_mean_return=s.mean_return, historical_median_return=s.median_return,
        historical_win_rate=s.win_rate, relative_mean_return=s.relative_mean_return, sample_size=s.sample_size,
        global_fdr=s.global_fdr, family_fdr=s.family_fdr, plain_definition=s.plain_definition,
        market_mechanism=s.market_mechanism, risks=s.risks, research_commit=s.research_commit,
        research_run=s.research_run, calculation_timestamp=f"{signal_date}T20:00:00+08:00",
        source_data_date=signal_date, evidence_scope=s.evidence_scope, activation_ready=s.activation_ready,
        daily_evaluation_ready=s.daily_evaluation_ready, event_origin="PRODUCTION")
    values.update(changes)
    return SignalEvent(**values)


def validation_row(e, actual=-.01, maturity="MATURED"):
    return dict(signal_date=e.signal_date, signal_id=e.signal_id, economic_signal_id=e.economic_signal_id,
        source=e.source, direction=e.direction, horizon=e.horizon, entry_date=e.target_date,
        target_date=e.target_date, actual_return=actual, maturity=maturity, event_origin=e.event_origin,
        research_status=e.research_status, research_commit=e.research_commit)


def test_frozen_reference_checksum_exact_ids_and_tail_count():
    refs = load_reference()
    assert len(refs) == 67
    assert set(refs) == set(SPECS)
    assert refs[FUTURE]["return20"][2] == 3
    assert refs["futures_foreign_change_pr0_20_c3"]["return20"][2] == 1
    assert refs["futures_foreign_change_pr0_20_c5"]["return20"][2] == 1
    assert band("return20", -.206009) == "P0-1"
    assert band("return20", np.nan) == "UNKNOWN"


def test_market_features_no_future_data_or_missing_session_fill():
    sessions = pd.bdate_range("2026-09-01", periods=60)
    closes = pd.Series(np.arange(100,160,dtype=float), index=sessions)
    breadth = pd.DataFrame(dict(up_ratio=.55,breadth_quality_ok=True),index=sessions)
    day = sessions[40]
    expected = feature_frame(closes,breadth,sessions,day)
    assert expected.index.max() == day
    assert expected.iloc[-1].return20 == pytest.approx(140/120-1)
    assert expected.iloc[-1].er20 == pytest.approx(1.)
    altered = closes.copy(); altered.iloc[41:] *= 100
    pd.testing.assert_frame_equal(expected,feature_frame(altered,breadth,sessions,day))
    altered.loc[sessions[39]] = np.nan
    missing = feature_frame(altered,breadth,sessions,day)
    assert pd.isna(missing.iloc[-1].return20)
    assert pd.isna(missing.iloc[-1].rv20)
    breadth.loc[day,"breadth_quality_ok"] = False
    assert pd.isna(feature_frame(closes,breadth,sessions,day).iloc[-1].up_ratio)
    assert pd.isna(feature_frame(closes,None,sessions,day).iloc[-1].up_ratio)


def test_signal_range_and_trigger_date_not_report_date():
    refs = load_reference()
    values = pd.DataFrame([[-.206009,-.118628,-.135999,.016104,.766773,np.nan], [.01,.01,.01,.01,.2,.5]], columns=FEATURES, index=pd.to_datetime(["2026-11-06","2026-11-09"]))
    e = event()
    diag = diagnose_event(e,values,refs,SPECS)
    assert diag["status"] == "CAUTION" and diag["coverage"] == "PARTIAL"
    assert diag["features"][0]["outside_range"] is True
    assert diag["features"][0]["tail_nonoverlap"] == 3
    assert diag["features"][-1]["outside_range"] is None
    old = diagnose_event(replace(e,research_commit="different"),values,refs,SPECS)
    assert old["status"] == "UNKNOWN" and old["coverage"] == "NO_EXACT_REFERENCE"
    assert old["features"][0]["outside_range"] is None


def test_shadow_projection_uses_canonical_vote_and_never_research_hits():
    sessions = pd.bdate_range("2026-09-01","2026-12-01")
    close = pd.Series(100.,index=sessions);close.loc["2026-11-06":] = 75.
    b = pd.DataFrame(dict(up_ratio=.5,breadth_quality_ok=True),index=sessions)
    e = event(); opt = event(OPTION,target_date="2026-11-10")
    frame = pd.DataFrame([validation_row(e)],columns=HISTORICAL_VALIDATION_COLUMNS)
    events = (e,opt); before=build_forecast_calendar(events)
    health=build_market_health(close,b,sessions,"2026-11-09",(),events+events,frame)
    assert len(health["retrospective"]) == 2
    assert all("formal_outside" in f and "research_unknown" in f for f in health["market_features"])
    spot = next(r for r in health["modules"] if r["source"] == "spot_flow")
    assert spot["production_ledger_count"] == 0 and spot["production_ledger_state"] == "NO_FORMAL_IN_LEDGER"
    byid={r["signal_id"]:r for r in health["retrospective"]}
    assert byid[FUTURE]["status"] == "CAUTION" and byid[FUTURE]["outcome"] == "HIT"
    assert byid[OPTION]["formal_vote_eligible"] is False
    assert byid[OPTION]["outcome"] == "RESEARCH_ONLY" and byid[OPTION]["directional_return"] is None
    assert [r["signal_id"] for r in health["current_signals"]] == [OPTION]
    assert len(production_events(events)) == 1
    pd.testing.assert_frame_equal(before,build_forecast_calendar(events))
    json.dumps(health,allow_nan=False)


def test_performance_complete_days_origin_and_pending():
    d=pd.bdate_range("2026-09-01",periods=22)
    e=event(); rows=[]
    for i,day in enumerate(d):
        sd=str(day.date()); td=str((day+pd.offsets.BDay(1)).date()); current=replace(e,signal_date=sd,target_date=td)
        rows.append(validation_row(current,actual=None if i==21 else -.01,maturity="PENDING" if i==21 else "MATURED"))
    backfill=replace(e,signal_date=str(d[0].date()),target_date=str(d[1].date()),event_origin="BACKFILL")
    rows.append(validation_row(backfill,actual=.01))
    table=pd.DataFrame(rows,columns=HISTORICAL_VALIDATION_COLUMNS)
    result=observed_performance(table,str(d[-1].date()),CANONICAL_SIGNALS)
    future=[r for r in result if r["source"]=="futures"]
    assert future[0]["complete_days"]==21 and future[0]["matured_count"]==21
    assert future[0]["latest20_hit"]==1. and future[0]["latest20_directional_return"]==pytest.approx(.01)
    assert future[1]["complete_days"]==1 and future[1]["latest20_hit"] is None
    assert all(r["hit_count"] is None for r in result if r["source"]=="options")


def test_optional_health_artifact_is_checksummed_and_backward_compatible(tmp_path: Path):
    e=event(); before=build_forecast_calendar((e,)); day=e.signal_date
    now=pd.Timestamp(day+" 20:30",tz="Asia/Taipei")
    health=unknown_health(day,"test missing")
    folder=tmp_path/"current"
    write_current_run_artifacts(folder,(e,),before,run_id="health-test",git_commit="test",calculated_at=now.isoformat(),actual_data_date=day,historical_validation=empty_historical_validation(),run_mode="cloud_daily",market_health=health)
    source=load_current_run_artifacts(folder,now)
    assert source.market_health==health
    published=build_work_site_payload(folder,generated_at=now)
    assert published["market_health"]==health
    assert len(published["latest_signals"])==1
    (folder/"market_health.json").write_text("{}",encoding="utf-8")
    bad=load_current_run_artifacts(folder,now)
    assert bad.market_health["status"]=="UNKNOWN"
    pd.testing.assert_frame_equal(bad.calendar,source.calendar)
    assert bad.evaluation_result==source.evaluation_result


def test_email_health_append_only_and_unknown_explicit():
    from test_daily_report_simplification import _fixture_inputs, SESSIONS
    current,ledger,historical,manifest,context,opens,closes=_fixture_inputs()
    day=manifest["actual_data_date"]
    kwargs=dict(target_events=ledger,historical_validation=historical,adjusted_open=opens,adjusted_close=closes,trading_sessions=SESSIONS,snapshot=context)
    args=(current,build_forecast_calendar(current),day,"run","test","SUCCESS")
    _,old,_=build_vnext_report(*args,**kwargs)
    health=unknown_health(day,"test unavailable")
    _,new,html=build_vnext_report(*args,**kwargs,market_health=health)
    assert "市場健康監控（唯讀）" in new and "市場健康監控（唯讀）" in html
    assert "監控不可用，不可解讀為無警示" in new
    for line in email_health_lines(health)+email_performance_lines(health):
        new=new.replace(line+"\n","")
    assert old==new


def test_html_monitor_distinguishes_market_and_signal_warnings():
    from dashboard.daily_email import _market_health_html
    from dashboard.market_health import feature_rows
    refs = load_reference()
    values = dict(return20=-.206009, return5=-.118628, bias20=-.135999,
                  rv20=.016104, er20=.766773, up_ratio=None)
    market = feature_rows(values)
    for row in market:
        row.update(formal_outside=0, research_outside=0, formal_extreme=0,
                   research_extreme=0, formal_unknown=0, research_unknown=0)
    market[0]["formal_outside"] = 1
    market[0]["formal_extreme"] = 1
    health = unknown_health("2026-11-06", "test")
    health.update(market_features=market, market_state="EXTREME", status="PARTIAL")
    stamp = pd.Timestamp("2026-11-06")
    diag = diagnose_event(event(), pd.DataFrame([values], index=[stamp]), refs, SPECS)
    health["current_signals"] = [diag]
    rendered = _market_health_html(health)
    assert all(row["label"] in rendered for row in market)
    assert "範圍外 正/研" in rendered and "極端 正/研" in rendered
    assert "未能比較 正/研" in rendered and "各自觸發日" in rendered
    assert all(color in rendered for color in ("#9f2822", "#925000", "#59636e"))
    assert "尾端非重疊 3 筆" in rendered
    assert "正式票不變" in rendered and "資料不足" in rendered
    health["current_signals"][0]["signal_id"] = "<unsafe>"
    assert "&lt;unsafe&gt;" in _market_health_html(health)


def test_html_separates_extreme_from_signal_range():
    from dashboard.daily_email import _market_health_html
    from dashboard.market_health import feature_rows
    h = unknown_health("2026-11-06", "test")
    h["market_features"] = feature_rows(dict(return20=-.206009))
    f = pd.DataFrame([dict(return20=-.206009)], index=[pd.Timestamp("2026-11-06")])
    h["current_signals"] = [diagnose_event(event(), f, load_reference(), SPECS)]
    rendered = _market_health_html(h)
    assert "市場極端</th>" in rendered and "訊號範圍</th>" in rendered
    assert "P0-1｜極端</td>" in rendered and "範圍外</td>" in rendered
