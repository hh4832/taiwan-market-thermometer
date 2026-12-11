import numpy as np
import pandas as pd
import pytest
from research.multi_signal_phase_c.analysis import prices_frame, evaluate, events_frame, regime, summarize

def fixture():
    s=pd.bdate_range('2025-01-01',periods=320).delete(5)
    p=prices_frame(pd.DataFrame({'date':s,'adjusted_open':np.arange(len(s))+100.,'adjusted_close':np.arange(len(s))+101.}))
    e=pd.DataFrame([{'signal_date':s[280],'signal_id':'a','economic_signal_id':'f','direction':'bullish','horizon':3,'event_origin':'PRODUCTION'}])
    return s,p,e

def test_shift_exact():
    s,p,e=fixture(); r=evaluate(e,p,s,str(s[-1].date())); a=r[r['shift']==1].iloc[0]
    assert a.entry_shifted==s[282] and a.target_shifted==s[284]
    assert a['return']==pytest.approx(p.adjusted_close.iloc[284]/p.adjusted_open.iloc[282]-1)

def test_common_maturity_and_missing():
    s,p,e=fixture(); r=evaluate(e,p,s,str(s[283].date())); assert not r.common_matured.any(); assert r.iloc[0].status=='MATURED'
    p.loc[s[282],'adjusted_open']=np.nan; r=evaluate(e,p,s,str(s[-1].date())); assert r.loc[r['shift']==1,'status'].item()=='DATA_UNAVAILABLE'; assert not r.common_matured.any()

def test_dedup_production():
    s,p,e=fixture(); other=e.assign(signal_id='0',event_origin='BACKFILL'); assert events_frame(pd.concat([e,other])).signal_id.item()=='a'

def test_future_mutation_does_not_change_d0_regime():
    s,p,e=fixture(); before=regime(p).loc[s[280]]; p.loc[s[281]:,'adjusted_close']*=20; after=regime(p).loc[s[280]]; pd.testing.assert_series_equal(before,after)

def test_duplicate_price_rejected():
    s,p,e=fixture(); a=p.reset_index(); a=pd.concat([a,a.iloc[:1]]); pytest.raises(ValueError,prices_frame,a)

def test_flat_not_hit():
    s,p,e=fixture(); p.loc[s[283],'adjusted_close']=p.loc[s[281],'adjusted_open']; r=evaluate(e,p,s,str(s[-1].date())); assert r.iloc[0].outcome=='FLAT'; assert summarize(r,['shift']).iloc[0].HIT==0

def test_no_calendar_gap_compression():
    s,p,e=fixture(); p=p.drop(s[282]); r=evaluate(e,p,s,str(s[-1].date())); assert r.loc[r['shift']==1,'status'].item()=='DATA_UNAVAILABLE'

def test_baseline_reconciliation_rejects_mismatch(monkeypatch):
    from research.multi_signal_phase_c import runner
    s,p,e=fixture(); e['target_date']=s[283].strftime('%Y-%m-%d'); e['entry_date']=s[281].strftime('%Y-%m-%d'); e['actual_return']=p.adjusted_close.iloc[283]/p.adjusted_open.iloc[281]-1; e['maturity']='MATURED'; e['outcome']='HIT'
    # Synthetic date is in January; November subset is empty.
    monkeypatch.setattr(runner,'EXPECTED',{'all':(1,1),'last20':(1,1),'november':(0,0),'production':(1,1)})
    # Explicitly set November expected count according to synthetic date.
    if pd.Timestamp(e.signal_date.iloc[0]).month==11: monkeypatch.setattr(runner,'EXPECTED',{'all':(1,1),'last20':(1,1),'november':(1,1),'production':(1,1)})
    rows=evaluate(e,p,s,str(s[-1].date())); assert runner.reconcile(e,rows)['pass'].all()
    e['actual_return']+=0.01
    with pytest.raises(ValueError,match='baseline reconciliation failed'): runner.reconcile(e,rows)
