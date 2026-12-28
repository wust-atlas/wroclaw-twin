import numpy as np
import pandas as pd
import pytest
from wroclaw_calib import volumes


def test_volume_table_and_band():
    def run(v):
        return pd.DataFrame(
            {"area": "A", "hour": [7, 8], "counted": [100.0, 100.0], "simulated": v}
        )

    t = volumes.hour_table({"s1": run([90.0, 20.0]), "s2": run([110.0, 40.0])})
    assert list(t.ratio) == pytest.approx([1.0, 0.3])
    assert list(t.spread) == pytest.approx([0.2, 0.2])
    a = volumes.in_band(t, [0.8, 1.25], range(6, 21)).iloc[0]
    assert (a.hours, a.hours_in_band) == (2, 1)


def test_geh_share_per_area():
    h = pd.DataFrame(
        {
            "area": ["A", "A", "B"],
            "hour": 7,
            "counted": [1000.0, 1000.0, 500.0],
            "simulated": [1010.0, 100.0, np.nan],
        }
    )
    assert volumes.geh_share(h, [7]).to_dict() == {"A": 0.5}
