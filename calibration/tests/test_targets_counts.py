import datetime as dt

import pandas as pd
import pytest

from wroclaw_calib import schema
from wroclaw_calib.targets import counts

CFG = {
    "keep_areas": ["Ring 1", "Ring 3", "Kordon Wrocławia"],
    "excluded_areas": ["AOW"],
    "validation_areas": ["Ring 3"],
    "gateway_areas": ["Kordon Wrocławia"],
    "weekdays": [1, 2, 3],
}
TUE, WED, SAT = dt.date(2024, 3, 19), dt.date(2024, 3, 20), dt.date(2024, 3, 23)


def pts():
    return pd.DataFrame(
        dict(
            point=["P1", "P3", "K1", "A1"],
            area=["Ring 1", "Ring 3", "Kordon Wrocławia", "AOW"],
            lon=[17.0] * 4,
            lat=[51.1] * 4,
            x2180=[0.0] * 4,
            y2180=[0.0] * 4,
        )
    )


def row(point, date, interval, cat, veh, src="A", dst="B"):
    return dict(
        point=point,
        src=src,
        dst=dst,
        date=date,
        interval=interval,
        cat=cat,
        centre=None,
        veh=veh,
    )


def test_hourly_targets_mean_over_valid_weekdays():
    rows = []
    for date, v in [(TUE, 10), (WED, 20), (SAT, 1000)]:  # Saturday is excluded
        for q in range(4):  # four 15-min intervals of hour 0
            rows.append(row("P1", date, q, "d", v))
            rows.append(row("P1", date, q, "e", 1))
    rows.append(row("A1", TUE, 0, "d", 99))  # excluded area
    rows.append(row("P3", TUE, 4, "d", 7))  # Ring 3 -> validation, hour 1
    rows.append(row("K1", WED, 0, "d", 5, src="X", dst="Y"))
    res = counts.hourly_targets(pd.DataFrame(rows), pts(), CFG, visum={})
    schema.check_columns(res, schema.COUNT_TARGET, "counts")
    p1 = res[res.point_id == "P1"].iloc[0]
    assert p1.hour == 0
    assert p1.target_d == pytest.approx(60.0)  # mean(4*10, 4*20)
    assert p1.target_e == pytest.approx(4.0)
    assert p1.n_dates == 2 and p1.min_d == 40 and p1.max_d == 80
    assert p1.direction == "A->B" and p1.split == "calibration" and not p1.gateway
    p3 = res[res.point_id == "P3"].iloc[0]
    assert p3.hour == 1 and p3.split == "validation"
    assert bool(res[res.point_id == "K1"].iloc[0].gateway)
    assert "A1" not in set(res.point_id)


def test_points_without_coords_are_counted():
    p = pts()
    p.loc[0, "lon"] = None
    assert counts.missing_coords(p) == 1
