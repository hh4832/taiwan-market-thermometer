import pandas as pd
import pytest
from research.multi_signal_phase_c.analysis import evaluate, prices_frame
from research.multi_signal_phase_c.session_repair import repair_sessions, SUSPENSION_DATES


def test_suspension_repair_preserves_market_clock():
    s = pd.bdate_range('2025-06-09','2025-06-30').difference(SUSPENSION_DATES)
    p = prices_frame(pd.DataFrame({'date':s,'adjusted_open':100.,'adjusted_close':101.}))
    fixed, audit = repair_sessions(s,p)
    assert len(fixed)==len(s)+5 and audit.restored_session.all()
    assert repair_sessions(fixed,p)[0].equals(fixed)
    e=pd.DataFrame([dict(signal_date='2025-06-10',signal_id='a',economic_signal_id='a',direction='bullish',horizon=1),dict(signal_date='2025-06-17',signal_id='a',economic_signal_id='a',direction='bullish',horizon=1)])
    r=evaluate(e,p,fixed,'2025-06-30',shifts=(0,))
    assert r.status.tolist()==['DATA_UNAVAILABLE','MATURED']
    assert r.entry_shifted.tolist()==list(pd.to_datetime(['2025-06-11','2025-06-18']))
    with pytest.raises(ValueError,match='verified market calendar'):
        repair_sessions(s,p,calendar_verified=True)
    p.loc[SUSPENSION_DATES[0],'adjusted_open']=100
    with pytest.raises(ValueError,match='unexpected 0050 prices'):
        repair_sessions(s,p)
