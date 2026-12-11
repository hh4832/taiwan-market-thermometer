"""Exploratory paired shift contrast; date clusters, not independent votes."""
import numpy as np
import pandas as pd


def paired_shift(rows):
    keys = ['cohort','signal_date','economic_signal_id','direction','horizon']
    f = rows.loc[rows.common_matured & rows['shift'].isin([0,1])]
    wide = f.pivot(index=keys, columns='shift', values='directional_return')
    if not {0,1} <= set(wide.columns):
        return pd.DataFrame(columns=['cohort','signal_date','delta'])
    return (wide[1]-wide[0]).rename('delta').reset_index()


def paired_summary(rows):
    paired = paired_shift(rows)
    out = []
    for cohort, g in paired.groupby('cohort'):
        daily = g.groupby('signal_date').delta.mean().sort_index()
        x = daily.to_numpy(); n = len(x)
        # Calendar-year cluster bootstrap is descriptive; fewer than 5 clusters is insufficient.
        years = daily.index.year
        blocks = [x[years==y] for y in sorted(set(years))]
        lo = hi = np.nan
        if len(blocks) >= 5:
            rng = np.random.default_rng(20261209)
            draws = [np.concatenate([blocks[i] for i in rng.integers(len(blocks),size=len(blocks))]).mean() for _ in range(2000)]
            lo,hi = np.quantile(draws,[.025,.975])
        out.append(dict(cohort=cohort,N_events=len(g),N_dates=n,N_year_clusters=len(blocks),event_mean_delta=g.delta.mean(),date_mean_delta=x.mean(),year_cluster_ci_low=lo,year_cluster_ci_high=hi,status='EXPLORATORY_ONLY' if len(blocks)>=5 else 'INSUFFICIENT_YEAR_CLUSTERS'))
    return pd.DataFrame(out)
