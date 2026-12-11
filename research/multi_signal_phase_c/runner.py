from __future__ import annotations
import argparse, hashlib, json, platform, subprocess, time, uuid, shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from .analysis import evaluate, events_frame, prices_frame, summarize, event_study
from .statistics import paired_shift, paired_summary
from .session_repair import repair_sessions
from .calendar_repair import reconcile_2026

BASE_SHA='b1e92486d5d49c497d8443877854140bcd0d8f2a'
AS_OF='2026-12-08'
EXPECTED={'all':(72,27),'last20':(20,7),'november':(27,6),'production':(49,17)}

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def log(stage, fn):
    start=time.monotonic(); print(f'{stage} START',flush=True)
    try: result=fn()
    except Exception as exc:
        print(f'{stage} FAIL {time.monotonic()-start:.2f}s {type(exc).__name__}',flush=True); raise
    print(f'{stage} DONE {time.monotonic()-start:.2f}s',flush=True); return result

def reconcile(formal, rows):
    f=rows.loc[rows['shift'].eq(0)].copy()
    expected=events_frame(formal)
    expected=expected.loc[expected.maturity.eq('MATURED')].copy()
    check=f.merge(expected[['signal_date','economic_signal_id','direction','horizon','actual_return','target_date','entry_date','outcome']],on=['signal_date','economic_signal_id','direction','horizon'],suffixes=('','_expected'),validate='one_to_one')
    check['error']=check['return']-check.actual_return_expected if 'actual_return_expected' in check else check['return']-check.actual_return
    check['pass']=check.status.eq('MATURED')&check.error.abs().le(1e-8)&check.target_shifted.eq(pd.to_datetime(check.target_date_expected))&check.entry_shifted.eq(pd.to_datetime(check.entry_date_expected))&check.outcome.eq(check.outcome_expected)
    if len(check)!=EXPECTED['all'][0] or not check['pass'].all(): raise ValueError(f'baseline reconciliation failed: N={len(check)}, PASS={check["pass"].sum()}')
    check=check.sort_values(['target_shifted','signal_date','signal_id'])
    groups={'all':check,'last20':check.tail(20),'november':check[check.signal_date.dt.month.eq(11)],'production':check[check.event_origin.eq('PRODUCTION')]}
    for k,g in groups.items():
        if (len(g),int(g.outcome.eq('HIT').sum()))!=EXPECTED[k]: raise ValueError(f'baseline count mismatch: {k}')
    return check

def run(args):
    root=Path(args.archive_root)
    if not root.is_dir(): raise ValueError('archive root must exist')
    git=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    if git!=args.pin: raise ValueError('checkout SHA differs from pin')
    inputs={k:Path(v) for k,v in {'phase_a':args.events,'payload':args.payload,'prices':args.prices,'sessions':args.sessions}.items()}
    if any(not p.is_file() for p in inputs.values()): raise ValueError('missing required input')
    provenance={k:{'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for k,p in inputs.items()}
    if args.events_sha and provenance['phase_a']['sha256']!=args.events_sha: raise ValueError('Phase A hash mismatch')
    if args.mode!='smoke' and not args.events_sha: raise ValueError('verified Phase A SHA required')
    if not args.calendar_verified and args.mode=='full': raise ValueError('full requires independently verified official sessions')
    payload=json.loads(inputs['payload'].read_text());
    if payload['provenance']['data_date']!=AS_OF: raise ValueError('unexpected payload vintage')
    formal=pd.DataFrame(payload['historical_validation']); hist=pd.read_csv(inputs['phase_a'])
    p=log('01 prices',lambda:prices_frame(pd.read_csv(inputs['prices'])))
    sf=pd.read_csv(inputs['sessions']); sessions=pd.DatetimeIndex(pd.to_datetime(sf['date'],errors='raise'))
    sessions, suspension_audit=log('01b suspension calendar',lambda:repair_sessions(sessions,p,calendar_verified=args.calendar_verified))
    if p.index.max()<pd.Timestamp(AS_OF): raise ValueError('prices end before baseline cutoff')
    # The repo calendar covers 2026; validate exact 2026 session coverage independently of price presence.
    from dashboard.trading_calendar import official_sessions
    expected=official_sessions('2026-01-01',AS_OF)
    sessions, closure_audit=log('01c calendar and price coverage',lambda:reconcile_2026(sessions,p,expected,AS_OF,calendar_verified=args.calendar_verified))
    if args.mode=='smoke': hist=hist.tail(100)
    elif args.mode=='pilot': hist=hist[pd.to_datetime(hist.signal_date).dt.year>=2024]
    formal_rows=log('02 formal shifts',lambda:evaluate(formal,p,sessions,AS_OF))
    baseline=log('03 baseline',lambda:reconcile(formal,formal_rows))
    common=formal_rows.loc[formal_rows.common_matured & formal_rows['shift'].eq(0)]
    coverage={'common_events':len(common),'classified':int(common.regime.notna().sum())}
    if coverage['common_events']!=68 or coverage['classified']!=68: raise ValueError(f'formal regime coverage failed: {coverage}')
    historical_rows=log('04 historical shifts',lambda:evaluate(hist,p,sessions,AS_OF))
    # Cohorts remain separate; no pooled OOS claim.
    formal_rows['cohort']='FORMAL_SNAPSHOT'; historical_rows['cohort']='PHASE_A_SELECTED_HISTORY'
    rows=pd.concat([formal_rows,historical_rows],ignore_index=True); rows['year']=rows.signal_date.dt.year; rows['month']=rows.signal_date.dt.strftime('%Y-%m'); rows['institutional_regime']=np.where(rows.signal_date<pd.Timestamp('2015-06-01'),'PRE_2015','POST_2015')
    tables={'market_closure_audit':closure_audit,'regime_coverage':pd.DataFrame([coverage]),'session_repair_audit':suspension_audit,'effective_sessions':pd.DataFrame({'date':sessions}),'baseline_reconciliation':baseline,'event_level_results':rows, 'paired_shift_delta':paired_shift(rows), 'paired_shift_summary':paired_summary(rows)}
    for name,cols in [('shift_summary',['cohort','shift']),('shift_by_signal',['cohort','economic_signal_id','horizon','shift']),('shift_by_year',['cohort','year','shift']),('shift_by_month',['cohort','month','shift']),('regime_summary',['cohort','institutional_regime','regime','shift']),('shift_by_origin',['cohort','event_origin','shift'])]:
        tables[name]=summarize(rows,cols)
    tables['event_study']=pd.concat([event_study(formal,p,sessions,AS_OF).assign(cohort='FORMAL_SNAPSHOT'),event_study(hist,p,sessions,AS_OF).assign(cohort='PHASE_A_SELECTED_HISTORY')],ignore_index=True)
    # Do not create a completed run until analysis is done; no overwrites.
    if not root.is_dir(): raise ValueError('archive root unavailable')
    if args.require_drive and not Path('/content/drive/MyDrive').is_dir(): raise ValueError('Drive unavailable')
    out=root/(datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y%m%d_%H%M%S')+'_'+git[:12]+'_'+uuid.uuid4().hex[:8]); out.mkdir(exist_ok=False)
    (out/'audit.json').write_text(json.dumps({'status':'INCOMPLETE','production_go':'NO_GO'}))
    for name,table in tables.items(): table.to_csv(out/(name+'.csv'),index=False)
    raw=out/'raw'; raw.mkdir()
    for name,path in inputs.items():
        dest=raw/(name+path.suffix); shutil.copyfile(path,dest)
        if sha(dest)!=provenance[name]['sha256']: raise ValueError('source changed during archive')
        provenance[name]['archived_path']=str(dest.relative_to(out))
    (out/'source_manifest.json').write_text(json.dumps(provenance,indent=2))
    (out/'run_info.json').write_text(json.dumps({'git_sha':git,'mode':args.mode,'python':platform.python_version(),'pandas':pd.__version__,'numpy':np.__version__,'as_of':AS_OF,'config':{'shifts':[0,1,2,3,5],'rv_window':20,'er_window':20,'reference_window':252}},indent=2))
    (out/'audit.json').write_text(json.dumps({'status':'EXPLORATORY_COMPLETE','production_go':'NO_GO','baseline':'PASS','calendar_2026':'CONFIG_AND_PRICE_COVERAGE_RECONCILED','formal_regime_coverage':coverage,'historical_calendar':'USER_ATTESTED_NOT_INDEPENDENTLY_VERIFIED' if args.calendar_verified else 'PROXY_ONLY','PIT':'NOT_PERFORMED','C4':'PARTIAL_EXPLORATORY_PAIRED_YEAR_CLUSTER_BOOTSTRAP_ONLY','untouched_OOS':'NOT_AVAILABLE','costs':'NOT_PERFORMED','rows':len(rows),'excluded_by_status':rows.status.value_counts().to_dict(),'outputs':{str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file() and p.name!='audit.json'}},indent=2))
    print('ARCHIVE:',out,flush=True)

def main():
    p=argparse.ArgumentParser();
    for name in ['events','payload','prices','sessions','archive-root','pin']: p.add_argument('--'+name,required=True)
    p.add_argument('--events-sha'); p.add_argument('--mode',choices=['smoke','pilot','validation','full'],default='smoke'); p.add_argument('--calendar-verified',action='store_true'); p.add_argument('--require-drive',action='store_true'); run(p.parse_args())
if __name__=='__main__': main()
