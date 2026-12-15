"""Reproduce Phase E ALL and derive strictly past-only evidence HIT references.
Usage: python export_evidence_hit.py <extracted Phase E zip root> <output dir>
Source-eligible raw outcomes are original source returns, calendar-aligned; active
outcomes additionally reconcile to reconstructed Phase E common-price outcomes.
No production voting or outcome semantics are modified.
"""
from pathlib import Path
import hashlib, math, sys, json
import numpy as np
import pandas as pd

FEATURES = ['return20','return5','bias20','rv20','er20','up_ratio']
START=pd.Timestamp('2015-06-01'); END=pd.Timestamp('2026-01-01')
ALL_SHA='0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646'
REL_MIN=60; COND_HIGH_MIN=30; COND_LOW_MIN=60

def nonoverlap(g):
    n=0; last=np.iinfo(np.int64).min
    for a,b in g.sort_values(['exit','entry'])[['entry','exit']].to_numpy(dtype='datetime64[ns]').astype('int64'):
        if a>last: n+=1;last=b
    return n

def classify(g, eligible):
    scope=g.scope.iloc[0]; direction=g.direction.iloc[0]
    if scope=='absolute':
        return pd.DataFrame({'evidence_type':'ABS_HIT','evidence_outcome':np.where(g.signed.gt(0),'HIT',np.where(g.signed.lt(0),'MISS','FLAT')),'benchmark':np.nan,'predicted_effect':np.nan,'excess':g.signed,'train_n':np.nan,'train_high':np.nan,'train_low':np.nan,'train_max_exit':pd.NaT,'reason':'ORIGINAL_ABSOLUTE'},index=g.index)
    rows=[]
    # Past source-eligible dates including pre-reference history, only known at the trigger date.
    eligible=eligible.sort_values('exit_source')
    assert not eligible.signal_date.duplicated().any()
    for idx,r in g.iterrows():
        train=eligible.loc[eligible.exit_source.lt(r.signal_date)]
        if scope=='conditional': train=train.loc[train.prior5.notna()]
        a=train.active.to_numpy(dtype=bool); n=len(train); high=int(a.sum()); low=n-high
        z=dict(evidence_type='REL_HIT' if scope=='relative' else 'COND_HIT',evidence_outcome='UNKNOWN',benchmark=np.nan,predicted_effect=np.nan,excess=np.nan,train_n=n,train_high=high,train_low=low,train_max_exit=train.exit_source.max(),reason='INSUFFICIENT_TRAINING')
        if scope=='relative':
            baseline=train if r.module=='options' else train.loc[~train.active]
            z['train_n']=len(baseline);z['train_max_exit']=baseline.exit_source.max()
            if len(baseline)>=REL_MIN:
                z['benchmark']=float(baseline.raw_return_source.mean()); z['predicted_effect']=1. if direction=='bullish' else -1.
                z['reason']='PAST_ELIGIBLE_ALL' if r.module=='options' else 'PAST_ELIGIBLE_NON_GROUP'
        else:
            if not np.isfinite(r.return5): z['reason']='MISSING_PRIOR5'
            elif high>=COND_HIGH_MIN and low>=COND_LOW_MIN:
                p=train.prior5.to_numpy(float);f=a.astype(float)
                design=np.column_stack([np.ones(n),f,p,f*p]);y=train.raw_return_source.to_numpy(float)
                beta,_,rank,_=np.linalg.lstsq(design,y,rcond=None)
                if rank==4 and np.isfinite(beta).all():
                    z.update(benchmark=float(beta[0]+beta[2]*r.return5),predicted_effect=float(beta[1]+beta[3]*r.return5),reason='PAST_EXPANDING_INTERACTION',beta_interaction=float(beta[3]))
                else:z['reason']='RANK_DEFICIENT'
        if np.isfinite(z['benchmark']) and np.isfinite(z['predicted_effect']):
            z['excess']=float(r.raw_return-z['benchmark']); effect=z['predicted_effect']
            if effect==0:z['reason']='ZERO_PREDICTED_EFFECT'
            else:z['evidence_outcome']='FLAT' if z['excess']==0 else 'HIT' if np.sign(z['excess'])==np.sign(effect) else 'MISS'
        rows.append(z)
    return pd.DataFrame(rows,index=g.index)

def run(root,dest):
    root=Path(root);dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    p=root/'phase_e_extension_20261214';b=root/'phase_e1b_e3_20261214'
    e=pd.read_csv(p/'expanded_event_features.csv',parse_dates=['signal_date','entry','exit']);d=pd.read_csv(b/'daily_features_e1b.csv',parse_dates=['date']).set_index('date')
    src=pd.read_csv(p/'source_eligible_dates.csv',parse_dates=['signal_date','entry_source','exit_source'])
    r=e[e.cohort.eq('HISTORY')&e.matured&e.signal_date.ge(START)&e.signal_date.lt(END)&e.exit.lt(END)].copy();m=d.loc[(d.index>=START)&(d.index<END)]
    assert len(r)==13633 and r.signal_id.nunique()==59 and not r.duplicated(['signal_id','signal_date']).any()
    assert r.loc[r.scope.ne('absolute'),'hit'].isna().all() and r.loc[r.scope.eq('absolute'),'hit'].isin([0,1]).all()
    # No off-calendar / incomplete outcomes in training. Use original source-return values, not invented prices.
    dates=d.index.to_series(); src['entry_expected']=src.signal_date.map(dates.shift(-1));src['exit_expected']=pd.NaT
    for h,g in src.groupby('horizon'):src.loc[g.index,'exit_expected']=g.signal_date.map(dates.shift(-int(h)))
    valid=src.source_pass&src.source_matured&src.source_eligible&src.entry_expected.eq(src.entry_source)&src.exit_expected.eq(src.exit_source)&np.isfinite(src.raw_return_source)
    src=src.loc[valid].copy();src['prior5']=src.signal_date.map(d.return5)
    # Check active event returns against exact source record; compare cross-source same date/horizon returns.
    target=r.loc[r.scope.ne('absolute'),['signal_id','signal_date','entry','exit','raw_return','return5']].merge(src[['signal_id','signal_date','entry_source','exit_source','raw_return_source','active','prior5']],on=['signal_id','signal_date'],validate='one_to_one',how='left')
    assert len(target)==7738 and target.active.eq(True).all() and target.entry.eq(target.entry_source).all() and target.exit.eq(target.exit_source).all() and np.allclose(target.raw_return,target.raw_return_source,rtol=1e-9,atol=1e-10) and np.allclose(target.return5,target.prior5,equal_nan=True)
    key=['signal_date','horizon']; ranges=src.groupby(key).raw_return_source.agg(['min','max']); conflicts=ranges.loc[~np.isclose(ranges['min'],ranges['max'],rtol=1e-9,atol=1e-10)];print('source same-date horizon conflicts:',len(conflicts));
    if len(conflicts):
        conflict_set=set(conflicts.index);src=src.loc[~pd.MultiIndex.from_frame(src[key]).isin(conflict_set)].copy()
    # Validate any source outcome with available independent Phase E reconstructed active outcomes.
    common=e[e.matured & e.cohort.eq('HISTORY')].groupby(key).raw_return.agg(['min','max']); assert np.isclose(common['min'],common['max'],rtol=1e-9,atol=1e-10).all()
    test=src.join(common,on=key);bad=test['min'].notna()&~np.isclose(test.raw_return_source,test['min'],rtol=1e-9,atol=1e-10);print('source outcomes matched to common active return:',int(test['min'].notna().sum()),'mismatches:',int(bad.sum()));src=src.loc[~bad.to_numpy()].copy()
    # Strictly past-only even for the first reference-period signal; no use of final-period coefficients.
    classified=[]
    for sid,g in r.groupby('signal_id'):
        classified.append(classify(g,src.loc[src.signal_id.eq(sid)]))
    r=r.join(pd.concat(classified));assert r.evidence_outcome.notna().all()
    assert (r.train_max_exit.isna()|r.train_max_exit.lt(r.signal_date)).all()
    assert r.loc[r.scope.eq('absolute'),'evidence_outcome'].eq('HIT').equals(r.loc[r.scope.eq('absolute'),'hit'].eq(1))
    for f in FEATURES:
        a=np.sort(m[f].dropna().to_numpy());x=r[f].to_numpy();r[f+'_fixed']=(np.searchsorted(a,x,'left')+np.searchsorted(a,x,'right'))/(2*len(a));r.loc[r[f].isna(),f+'_fixed']=np.nan
    old=pd.read_csv(p/'signal_specific_raw_ranges.csv').set_index(['signal_id','feature']);support=pd.read_csv(p/'support_by_signal_state.csv').query('reference=="fixed"').set_index(['signal_id','feature','band'])
    all_lines=['signal_id,'+','.join(FEATURES)];hit_lines=['signal_id,'+','.join(FEATURES)];audit=[]
    for sid,g in r.groupby('signal_id'):
        aa=[sid];hh=[sid]
        for f in FEATURES:
            a=g[g[f].notna()];h=a[a.evidence_outcome.eq('HIT')];x=old.loc[(sid,f)];nl=nonoverlap(a[a[f+'_fixed'].le(.01)]);nh=nonoverlap(a[a[f+'_fixed'].ge(.99)])
            assert len(a)==x.n and np.isclose(a[f].min(),x.minimum,rtol=0,atol=1e-14) and np.isclose(a[f].max(),x.maximum,rtol=0,atol=1e-14)
            assert nl==support.loc[(sid,f,'P0-1'),'nonoverlap'] and nh==support.loc[(sid,f,'P99-100'),'nonoverlap']
            alo=math.floor(a[f].min()*1e8);ahi=math.ceil(a[f].max()*1e8);aa.append(f'{alo}:{ahi}:{nl}:{nh}')
            known=a.evidence_outcome.ne('UNKNOWN').sum();unknown=int(a.evidence_outcome.eq('UNKNOWN').sum());hn=len(h) if known else None;hl=nonoverlap(h[h[f+'_fixed'].le(.01)]) if known else None;hu=nonoverlap(h[h[f+'_fixed'].ge(.99)]) if known else None
            hmin=h[f].min() if len(h) else None;hmax=h[f].max() if len(h) else None
            # ALL N : evaluable N : UNKNOWN N : HIT N : HIT lo/hi : tail low/high. No empty sample range.
            hh.append(':'.join(str(v) if v is not None else '' for v in (len(a),int(known),unknown,hn,math.floor(hmin*1e8) if hmin is not None else None,math.ceil(hmax*1e8) if hmax is not None else None,hl,hu)))
            audit.append(dict(signal_id=sid,module=g.module.iloc[0],scope=g.scope.iloc[0],evidence_type=g.evidence_type.iloc[0],feature=f,all_n=len(a),all_min=a[f].min(),all_max=a[f].max(),all_tail_low=nl,all_tail_high=nh,evaluable_n=known,unknown_n=unknown,hit_n=hn,hit_min=hmin,hit_max=hmax,hit_tail_low=hl,hit_tail_high=hu))
        all_lines.append(','.join(aa));hit_lines.append(','.join(hh))
    raw=lambda lines: ('\n'.join(lines)+'\n').encode()
    assert hashlib.sha256(raw(all_lines)).hexdigest()==ALL_SHA
    (dest/'phase_e_health_hit_reference.csv').write_bytes(raw(hit_lines));pd.DataFrame(audit).to_csv(dest/'phase_e_all_hit_audit.csv',index=False)
    r.to_csv(dest/'evidence_hit_events.csv',index=False)
    summary=r.groupby(['module','scope','evidence_outcome']).size().unstack(fill_value=0);print(summary.to_string());print('all outcomes:',r.evidence_outcome.value_counts().to_dict());print('unknown reasons:',r.loc[r.evidence_outcome.eq('UNKNOWN'),'reason'].value_counts().to_dict());print('variants with HIT:',r.loc[r.evidence_outcome.eq('HIT'),'signal_id'].nunique());print('HIT SHA',hashlib.sha256(raw(hit_lines)).hexdigest());print(pd.DataFrame(audit).groupby('feature').agg(all_n=('all_n','sum'),evaluable_n=('evaluable_n','sum'),unknown_n=('unknown_n','sum'),hit_n=('hit_n','sum'),hit_low=('hit_tail_low','sum'),hit_high=('hit_tail_high','sum')).to_string());summary.to_csv(dest/'evidence_hit_summary.csv');print('conditional interaction signs by variant (exploratory):',r[r.scope.eq('conditional')].groupby('signal_id').beta_interaction.agg(['min','max']).to_string());
    info=dict(all_sha256=ALL_SHA,hit_sha256=hashlib.sha256(raw(hit_lines)).hexdigest(),relative_min=REL_MIN,conditional_high_min=COND_HIGH_MIN,conditional_low_min=COND_LOW_MIN,source_input_sha256={str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in [p/'expanded_event_features.csv',p/'source_eligible_dates.csv',b/'daily_features_e1b.csv',p/'signal_specific_raw_ranges.csv',p/'support_by_signal_state.csv']},source_conflict_date_horizon=len(conflicts),source_common_return_mismatches=int(bad.sum()),outcomes=r.evidence_outcome.value_counts().to_dict(),note='Exploratory new relative and conditional definitions, expanding past-mature source-eligible returns, no independent PIT price re-verification for non-trigger dates.')
    (dest/'audit.json').write_text(json.dumps(info,indent=2)+'\n')

if __name__=='__main__':run(sys.argv[1],sys.argv[2])
