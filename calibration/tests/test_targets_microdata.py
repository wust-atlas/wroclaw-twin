import pandas as pd
import pytest

from wroclaw_calib import schema
from wroclaw_calib.targets import microdata as md

MAPPING = {
    "pieszo": "walk",
    "rowerem": "bike",
    "autobusem/tramwajem": "pt",
    "samochodem osobowym": "car",
    "taxi/uberem/boltem": "ride",
    "inne": "other",
}
PASSENGER = "samochodem osobowym jako pasażer"
MODES = ["walk", "car", "pt", "bike", "ride"]


def trips(rows):
    """rows: (STagr1, ST1, n, weight per trip)."""
    out = []
    for stagr1, st1, n, w in rows:
        out += [dict(STagr1=stagr1, ST1=st1, w=w)] * n
    return pd.DataFrame(out)


def test_check_safe_rejects_address_columns():
    for code in ["DOMul", "DOMnr", "STARTul", "STOPmsc", "STARTnr", "pkt_start", "r41"]:
        with pytest.raises(SystemExit):
            md.check_safe(code)
    md.check_safe("DOMrejon")
    md.check_safe("STARTrejon")
    for code in md.COLS:
        md.check_safe(code)


def test_assign_group_splits_car_driver_and_passenger():
    t = trips(
        [
            ("samochodem osobowym", "samochodem osobowym jako kierowca", 1, 1.0),
            ("samochodem osobowym", PASSENGER, 1, 1.0),
            ("pieszo", None, 1, 1.0),
            ("nieznany", None, 1, 1.0),
        ]
    )
    g = md.assign_group(t, MAPPING, PASSENGER)
    assert list(g) == ["car", "ride", "walk", "other"]


def test_group_shares_suppresses_small_cells():
    t = trips([("pieszo", None, 20, 1.0), ("rowerem", None, 5, 1.0)])
    t["grp"] = md.assign_group(t, MAPPING, PASSENGER)
    s = md.group_shares(t, min_n=10)
    assert s.loc["walk", "share_pct"] == 80.0
    assert pd.isna(s.loc["bike", "share_pct"])
    assert s.loc["bike", "n"] == 5


def test_mode_share_target_drops_other_and_renormalises():
    t = trips(
        [
            ("pieszo", None, 40, 2.0),
            ("samochodem osobowym", "x", 20, 3.0),
            ("autobusem/tramwajem", None, 10, 1.0),
            ("rowerem", None, 10, 1.0),
            ("taxi/uberem/boltem", None, 10, 1.0),
            ("inne", None, 10, 2.0),
        ]
    )
    t["grp"] = md.assign_group(t, MAPPING, PASSENGER)
    tgt = md.mode_share_target(t, MODES, min_n=10, source="KBR")
    schema.mode_share_target(tgt)
    # weights excl. other: walk 80, car 60, pt 10, bike 10, ride 10 = 170
    got = tgt.set_index("mode_group")["share"]
    assert got["walk"] == pytest.approx(80 / 170)
    assert got["car"] == pytest.approx(60 / 170)
    assert set(tgt.mode_group) == set(MODES)
    assert tgt.set_index("mode_group").loc["walk", "n_trips_unweighted"] == 40
    assert (tgt.population == "residents").all()
    assert "other" in tgt.definition.iloc[0] and "10.53" in tgt.definition.iloc[0]


def test_mode_share_target_refuses_suppressed_mode():
    t = trips(
        [
            ("pieszo", None, 40, 1.0),
            ("samochodem osobowym", "x", 20, 1.0),
            ("autobusem/tramwajem", None, 10, 1.0),
            ("rowerem", None, 3, 1.0),
            ("taxi/uberem/boltem", None, 10, 1.0),
        ]
    )
    t["grp"] = md.assign_group(t, MAPPING, PASSENGER)
    with pytest.raises(ValueError, match="bike"):
        md.mode_share_target(t, MODES, min_n=10, source="KBR")


def test_validate_fails_outside_tolerance():
    t = trips([("pieszo", None, 50, 1.0), ("rowerem", None, 50, 1.0)])
    ok = md.validate(t, {"pieszo": 50.0, "rowerem": 50.0}, 1.0, 100, 1)
    assert ok["diff_pp"].abs().max() == 0
    with pytest.raises(SystemExit, match="validation failed"):
        md.validate(t, {"pieszo": 60.0, "rowerem": 40.0}, 1.0, 100, 1)
    with pytest.raises(SystemExit, match="validation failed"):
        md.validate(t, {"pieszo": 50.0, "rowerem": 50.0}, 1.0, 200, 1)
