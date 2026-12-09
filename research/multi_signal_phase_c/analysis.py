from __future__ import annotations
import numpy as np
import pandas as pd

SHIFTS = (0, 1, 2, 3, 5)
KEYS = ['signal_date','economic_signal_id','direction','horizon']


def prices_frame(frame: pd.DataFrame) -> pd.DataFrame:
    f = frame.rename(columns={'adj_open':'adjusted_open','adj_close':'adjusted_close'}).copy()
    required = ['date','adjusted_open','adjusted_close']
    if not set(required)<=set(f): raise ValueError('missing price columns')
    f['date'] = pd.to_datetime(f.date, errors='raise')
    if f.date.isna().any() or f.date.duplicated().any() or (f.date != f.date.dt.normalize()).any():
        raise ValueError('invalid/duplicate session dates')
    f = f.set_index('date').sort_index()
    for c in required[1:]:
        f[c] = pd.to_numeric(f[c], errors='raise')
        if ((f[c].notna()) & ((~np.isfinite(f[c])) | (f[c]<=0))).any(): raise ValueError('invalid price')
    if f.empty: raise ValueError('empty prices')
    return f


def events_frame(frame: pd.DataFrame) -> pd.DataFrame:
    f=frame.rename(columns={'family':'economic_signal_id'}).copy()
    if not set(KEYS+['signal_id'])<=set(f): raise ValueError('missing event columns')
    if f[KEYS+['signal_id']].isna().any().any(): raise ValueError('missing event identity')
    f['signal_date']=pd.to_datetime(f.signal_date,errors='raise')
    f['horizon']=pd.to_numeric(f.horizon,errors='raise')
    if not f.horizon.isin([1,2,3,5,10,20]).all() or not f.direction.isin(['bullish','bearish']).all(): raise ValueError('invalid horizon/direction')
    f['horizon']=f.horizon.astype(int)
    if 'event_origin' not in f: f['event_origin']='PHASE_A_HISTORICAL'
    if not f.event_origin.isin(['PRODUCTION','BACKFILL','PHASE_A_HISTORICAL']).all(): raise ValueError('invalid origin')
    if f.duplicated(KEYS+['signal_id','event_origin']).any(): raise ValueError('duplicate source event')
    f['_priority']=f.event_origin.map({'PRODUCTION':0,'BACKFILL':1,'PHASE_A_HISTORICAL':2})
    return f.sort_values(KEYS+['_priority','signal_id']).drop_duplicates(KEYS).drop(columns='_priority').reset_index(drop=True)


def regime(p: pd.DataFrame) -> pd.DataFrame:
    close=p.adjusted_close
    rv=close.pct_change(fill_method=None).rolling(20,min_periods=20).std()
    path=close.diff().abs().rolling(20,min_periods=20).sum()
    er=(close-close.shift(20)).abs()/path.where(path>0)
    rv_ref=rv.shift(1).rolling(252,min_periods=252).median()
    er_ref=er.shift(1).rolling(252,min_periods=252).median()
    valid=rv.notna()&er.notna()&rv_ref.notna()&er_ref.notna()
    label=pd.Series(pd.NA,index=p.index,dtype='string')
    label.loc[valid]=np.char.add(np.char.add(np.where(rv[valid]>=rv_ref[valid],'HIGH_VOL','LOW_VOL'),'_'),np.where(er[valid]>=er_ref[valid],'HIGH_ER','LOW_ER'))
    return pd.DataFrame({'rv20':rv,'er20':er,'regime':label})


def evaluate(events: pd.DataFrame, prices: pd.DataFrame, sessions: pd.DatetimeIndex, as_of: str, shifts=SHIFTS) -> pd.DataFrame:
    e=events_frame(events); s=pd.DatetimeIndex(sessions)
    if s.empty or not s.is_monotonic_increasing or s.has_duplicates: raise ValueError('invalid session index')
    if not prices.index.isin(s).all(): raise ValueError('prices outside supplied sessions')
    p=prices.reindex(s); cutoff=pd.Timestamp(as_of)
    if (e.signal_date>cutoff).any(): raise ValueError('future signal in as-of snapshot')
    p.loc[p.index>cutoff,:]=np.nan
    pos=s.get_indexer(e.signal_date)
    if (pos<0).any(): raise ValueError('signal outside sessions')
    o=p.adjusted_open.to_numpy(); c=p.adjusted_close.to_numpy(); out=[]
    reg=regime(p).reindex(e.signal_date).reset_index(drop=True)
    for shift in shifts:
        if shift<0: raise ValueError('negative executable shift')
        a=pos+1+shift; b=pos+e.horizon.to_numpy()+shift
        known=(a<len(s))&(b<len(s)); safea=np.minimum(a,len(s)-1); safeb=np.minimum(b,len(s)-1)
        due=known&(s[safeb]<=cutoff)
        valid=due&np.isfinite(o[safea])&np.isfinite(c[safeb])
        r=np.full(len(e),np.nan); r[valid]=c[safeb[valid]]/o[safea[valid]]-1
        f=e.copy(); f['shift']=shift; f['entry_shifted']=pd.Series(s[safea]).where(known); f['target_shifted']=pd.Series(s[safeb]).where(known)
        f['status']=np.where(~known,'CALENDAR_UNAVAILABLE',np.where(~due,'PENDING',np.where(valid,'MATURED','DATA_UNAVAILABLE')))
        f['return']=r; f['directional_return']=r*np.where(e.direction.eq('bullish'),1,-1)
        f['outcome']=np.where(~valid,f.status,np.where(f.directional_return>0,'HIT',np.where(f.directional_return<0,'MISS','FLAT')))
        f['regime']=reg.regime; f['rv20']=reg.rv20; f['er20']=reg.er20; out.append(f)
    result=pd.concat(out,ignore_index=True)
    good=result.status.eq('MATURED').groupby([result[k] for k in KEYS]).transform('all')
    result['common_matured']=good
    return result


def summarize(rows: pd.DataFrame, groups: list[str], common=True) -> pd.DataFrame:
    f=rows.loc[rows.common_matured if common else rows.status.eq('MATURED')].copy()
    f['hit']=f.outcome.eq('HIT'); f['miss']=f.outcome.eq('MISS'); f['flat']=f.outcome.eq('FLAT'); f['always_long']=f['return']>0; f['always_short']=f['return']<0
    summary=f.groupby(groups,dropna=False).agg(N=('hit','size'),HIT=('hit','sum'),MISS=('miss','sum'),FLAT=('flat','sum'),mean_directional_return=('directional_return','mean'),median_directional_return=('directional_return','median'),distinct_signal_days=('signal_date','nunique'),always_long_hits=('always_long','sum'),always_short_hits=('always_short','sum')).reset_index().assign(hit_rate=lambda x:x.HIT/x.N,reverse_hit_rate=lambda x:x.MISS/x.N,reverse_mean=lambda x:-x.mean_directional_return)
    # Greedy interval scheduling: a conservative count of disjoint holding intervals, not effective N.
    counts=[]
    for key, group in f.groupby(groups,dropna=False):
        key=key if isinstance(key,tuple) else (key,)
        end=None; n=0
        for start,stop in group.sort_values(['target_shifted','entry_shifted'])[['entry_shifted','target_shifted']].itertuples(index=False,name=None):
            if end is None or start>end: n+=1; end=stop
        counts.append(dict(zip(groups,key))|{'N_nonoverlap_greedy':n})
    if not counts:
        return summary.assign(N_nonoverlap_greedy=pd.Series(dtype=int),evidence_status=pd.Series(dtype=str))
    return summary.merge(pd.DataFrame(counts),on=groups,how='left',validate='one_to_one').assign(evidence_status=lambda x:np.where(x.N_nonoverlap_greedy<30,'INSUFFICIENT_EVIDENCE','DESCRIPTIVE_ONLY'))


def event_study(events, prices, sessions, as_of):
    e=events_frame(events); p=prices.reindex(sessions).copy(); p.loc[p.index>pd.Timestamp(as_of),:]=np.nan
    c=p.adjusted_close; o=p.adjusted_open
    daily=pd.DataFrame({'close_close':c/c.shift(1)-1,'overnight':o/c.shift(1)-1,'intraday':c/o-1})
    pos=sessions.get_indexer(e.signal_date); out=[]
    for lag in range(-5,11):
        ix=pos+lag; ok=(pos>=0)&(ix>=0)&(ix<len(sessions)); f=e.loc[ok,KEYS].reset_index(drop=True); f['lag']=lag
        f=pd.concat([f,daily.iloc[ix[ok]].reset_index(drop=True)],axis=1); out.append(f)
    return pd.concat(out,ignore_index=True)
