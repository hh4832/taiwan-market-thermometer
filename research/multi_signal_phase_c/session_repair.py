"""Research-only repair for documented 0050 suspension; not a TWSE calendar."""
import pandas as pd

SUSPENSION_DATES = pd.DatetimeIndex(pd.to_datetime([
    '2025-06-11','2025-06-12','2025-06-13','2025-06-16','2025-06-17']))
SOURCE = 'https://wwwc.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20250509&fund=0050&seq=1&type=other'


def repair_sessions(sessions, prices, *, calendar_verified=False):
    s = pd.DatetimeIndex(sessions)
    if s.empty or s.has_duplicates or not s.is_monotonic_increasing:
        raise ValueError('invalid session index')
    dates = SUSPENSION_DATES[(SUSPENSION_DATES >= s[0]) & (SUSPENSION_DATES <= s[-1])]
    if prices.reindex(dates)[['adjusted_open','adjusted_close']].notna().any().any():
        raise ValueError('unexpected 0050 prices during documented suspension')
    missing = dates.difference(s)
    if calendar_verified and len(missing):
        raise ValueError('verified market calendar omits documented suspension sessions')
    return s.union(dates).sort_values(), pd.DataFrame({
        'date': dates, 'reason': '0050_SPLIT_SUSPENSION',
        'restored_session': dates.isin(missing), 'source': SOURCE})
