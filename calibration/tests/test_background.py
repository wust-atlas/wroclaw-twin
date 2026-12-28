import numpy as np
import pandas as pd
import pytest
from wroclaw_calib import background as bg
from wroclaw_calib import volumes


def test_share_change_between_hours():
    t = pd.DataFrame({"in": [50, 80], "out": [50, 20]}, index=[7, 8])
    assert bg.share_change(t) == pytest.approx(0.3)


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


def test_mix_by_hour_counts_the_trips_of_each_type():
    legs = pd.DataFrame(
        {
            "person": ["bg_0", "bg_1", "r"],
            "dep_s": [7.5 * 3600, 8 * 3600, 7 * 3600],
            "group": ["background", "background", "person"],
        }
    )
    persons = pd.DataFrame({"person": ["bg_0", "bg_1", "r"]})
    assert bg.mix_by_hour(legs, persons, 10) is None
    persons["backgroundType"] = ["in", "through", None]
    t = bg.mix_by_hour(legs, persons, 10)
    assert t.loc[7].to_dict() == {"inside": 0, "in": 10, "out": 0, "through": 0}
    assert t.loc[8, "through"] == 10 and t.to_numpy().sum() == 20
