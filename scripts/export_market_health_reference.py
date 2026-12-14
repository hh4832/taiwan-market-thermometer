"""Reproduce the compact aggregate reference from immutable Phase E output.

Usage: python scripts/export_market_health_reference.py <extension-dir> <output.csv>
Do not use current outcomes or re-fit the reference from the production ledger.
"""
from pathlib import Path
import hashlib
import math
import sys
import pandas as pd

FEATURES = ['return20', 'return5', 'bias20', 'rv20', 'er20', 'up_ratio']
EXPECTED = '0f8f5f34fe0be46d25c90fc8517370c648c26af857be023fdef1e6c8fde95646'


def export(source: Path, destination: Path) -> None:
    ranges = pd.read_csv(source/'signal_specific_raw_ranges.csv').set_index(['signal_id','feature'])
    support = pd.read_csv(source/'support_by_signal_state.csv').query('reference == "fixed"').set_index(['signal_id','feature','band'])
    if len(ranges) != 354 or ranges.index.has_duplicates or support.index.has_duplicates:
        raise ValueError('Phase E reference shape mismatch')
    rows = ['signal_id,' + ','.join(FEATURES)]
    for sid in ranges.index.get_level_values(0).unique():
        row=[sid]
        for f in FEATURES:
            x=ranges.loc[(sid,f)]
            lo=math.floor(x.minimum*1e8);hi=math.ceil(x.maximum*1e8)
            nl=int(support.loc[(sid,f,'P0-1'),'nonoverlap']);nh=int(support.loc[(sid,f,'P99-100'),'nonoverlap'])
            row.append(f'{lo}:{hi}:{nl}:{nh}')
        rows.append(','.join(row))
    raw=('\n'.join(rows)+'\n').encode('utf-8')
    if hashlib.sha256(raw).hexdigest()!=EXPECTED:
        raise ValueError('reference does not reproduce the frozen SHA256; do not overwrite')
    destination.write_bytes(raw)


if __name__ == '__main__':
    export(Path(sys.argv[1]),Path(sys.argv[2]))
