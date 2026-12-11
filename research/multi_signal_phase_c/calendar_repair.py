"""Repair the known stale 2026 session snapshot without inferring closures from prices."""
import pandas as pd

CLOSURE = pd.Timestamp('2026-07-10')
SOURCE = 'https://www.cna.com.tw/news/afe/202607090360.aspx'


def reconcile_2026(sessions, prices, expected, as_of, *, calendar_verified=False):
    s = pd.DatetimeIndex(sessions)
    cutoff = pd.Timestamp(as_of)
    if s.empty or s.has_duplicates or not s.is_monotonic_increasing:
        raise ValueError('invalid session index')
    expected = pd.DatetimeIndex(expected)
    actual = s[(s.year == 2026) & (s <= cutoff)]
    removed = actual.difference(expected)
    added = expected.difference(actual)
    allowed = pd.DatetimeIndex([CLOSURE])
    if len(added) or len(removed.difference(allowed)) or (calendar_verified and len(removed)):
        raise ValueError('unreviewed 2026 session mismatch')
    if CLOSURE in expected or prices.reindex(allowed)[['adjusted_open','adjusted_close']].notna().any().any():
        raise ValueError('closure conflicts with calendar or prices')
    fixed = s.difference(removed)
    observed = prices.loc[(prices.index.year == 2026) & (prices.index <= cutoff), ['adjusted_open','adjusted_close']]
    if not observed.dropna().index.equals(expected) or observed.isna().any().any():
        raise ValueError('2026 price coverage mismatch; investigate, never infer closure')
    audit = pd.DataFrame({'date':allowed,'reason':'TYPHOON_MARKET_CLOSURE', 'removed_session':allowed.isin(removed),'source':SOURCE})
    return fixed, audit
