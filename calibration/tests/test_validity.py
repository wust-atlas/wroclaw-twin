import pandas as pd
import pytest

from wroclaw_calib import runreport, validity
from wroclaw_calib.targets import microdata


def test_bands_include_trips_inside_one_zone():
    assert list(validity.band(pd.Series([0.0, 0.5, 0.6, 9.0]))) == [
        "0-0.5",
        "0-0.5",
        "0.5-1",
        "8-100",
    ]


def test_band_table_and_misplaced_share():
    trips = pd.DataFrame(
        {"main_mode": ["bike"] * 4, "euclidean_distance": [300, 1500, 1600, 1700]}
    )
    kbr = pd.DataFrame(
        {
            "grp": "bike",
            "band": ["0-0.5", "1-2", "3-5"],
            "share_of_mode": [0.25, 0.25, 0.5],
        }
    )
    t = validity.band_table(trips, ["bike"], kbr)
    got = t.set_index("band_km").model_share
    assert got["0-0.5"] == 0.25 and got["1-2"] == 0.75 and got["3-5"] == 0
    assert validity.misplaced(t).misplaced_share[0] == pytest.approx(0.5)


def test_distance_is_compared_as_a_straight_line():
    """KBR distance is a straight line, so the longer travelled distance must not be used."""
    trips = pd.DataFrame(
        {
            "main_mode": ["bike"],
            "traveled_distance": [1300],
            "euclidean_distance": [1000],
            "trav_time": ["00:10:00"],
        }
    )
    kbr = pd.DataFrame(
        {
            "grp": ["bike"],
            "dist_km_wmean": [1.0],
            "dist_km_wmedian": [1.0],
            "dur_min_wmean": [20.0],
            "dur_min_wmedian": [20.0],
        }
    )
    t = runreport.distance_table(trips, "r", ["bike"], kbr).set_index("mode")
    assert t.loc["bike", "dist_ratio"] == 1.0 and t.loc["bike", "dur_ratio"] == 0.5


def test_kbr_bands_are_weighted_and_small_cells_are_hidden():
    t = pd.DataFrame(
        {
            "grp": ["bike"] * 4,
            "odleglosc": [0.2, 1.5, 1.5, None],
            "w": [1.0, 1.0, 2.0, 9.0],
        }
    )
    b = microdata.distance_bands(t, min_n=2).set_index("band")
    assert b.loc["1-2", "share_of_mode"] == 0.75
    assert pd.isna(b.loc["0-0.5", "share_of_mode"])
