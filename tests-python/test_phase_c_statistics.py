import pandas as pd
import pytest
from research.multi_signal_phase_c.statistics import paired_shift, paired_summary


def test_shift_pairing_and_cluster():
    rows = pd.DataFrame([dict(cohort='A', signal_date=pd.Timestamp('2026-11-05'),economic_signal_id='f',direction='bearish',horizon=3,shift=s,directional_return=r,common_matured=True) for s,r in [(0,-.1),(1,.02)]])
    assert paired_shift(rows).delta.item() == pytest.approx(.12)
    summary = paired_summary(rows).iloc[0]
    assert summary.N_dates == 1
    assert summary.status == 'INSUFFICIENT_YEAR_CLUSTERS'
    rows.loc[1,'common_matured']=False
    assert paired_shift(rows).empty
