import pandas as pd
import pytest
from research.multi_signal_phase_c.calendar_repair import CLOSURE, reconcile_2026


def test_archived_closure_repair():
    s = pd.bdate_range('2026-07-08','2026-07-14')
    expected = s.difference([CLOSURE])
    p = pd.DataFrame({'adjusted_open':100.,'adjusted_close':101.},index=expected)
    fixed,audit = reconcile_2026(s,p,expected,'2026-07-14')
    assert fixed.equals(expected) and audit.removed_session.item()
    assert not reconcile_2026(fixed,p,expected,'2026-07-14')[1].removed_session.item()
    with pytest.raises(ValueError,match='unreviewed'):
        reconcile_2026(s,p,expected,'2026-07-14',calendar_verified=True)
    with pytest.raises(ValueError,match='coverage'):
        reconcile_2026(s,p.iloc[1:],expected,'2026-07-14')
    with pytest.raises(ValueError,match='closure conflicts'):
        reconcile_2026(s,p.reindex(s).fillna(100),expected,'2026-07-14')
