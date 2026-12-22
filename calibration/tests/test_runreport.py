import gzip
import shutil

import pandas as pd
import yaml

from conftest import TRIPS, write_run
from wroclaw_calib import runreport, scorer, simwrapper

MODES = ["walk", "car", "pt", "bike", "ride"]
S = {
    "population": {"name": "residents", "column": "subpopulation", "value": "person"},
    "modes": MODES,
}


def targets(tmp_path):
    """targets_v1 layout: <dir>/targets/mode_share.csv and <dir>/aux/distance_duration_by_mode.csv."""
    (tmp_path / "tv1" / "targets").mkdir(parents=True)
    (tmp_path / "tv1" / "aux").mkdir()
    tp = tmp_path / "tv1" / "targets" / "mode_share.csv"
    pd.DataFrame(
        {
            "population": "residents",
            "mode_group": MODES,
            "share": [0.4, 0.2, 0.2, 0.1, 0.1],
            "n_trips_unweighted": 10,
            "source": "s",
            "definition": "d",
        }
    ).to_csv(tp, index=False)
    pd.DataFrame(
        {
            "grp": [*MODES, "all"],
            "dist_km_wmean": 1.0,
            "dist_km_wmedian": 1.0,
            "dur_min_wmean": 20.0,
            "dur_min_wmedian": 20.0,
        }
    ).to_csv(tmp_path / "tv1" / "aux" / "distance_duration_by_mode.csv", index=False)
    return tp


def add_iteration(run_dir, it: int, trips: str = TRIPS, prefix: str = ""):
    d = run_dir / "ITERS" / f"it.{it}"
    d.mkdir(parents=True, exist_ok=True)
    with gzip.open(d / f"{prefix}{it}.trips.csv.gz", "wt") as f:
        f.write(trips)


def session(tmp_path):
    """A session directory runs/<id>/: two seeds of A, one run of B, one unfinished run."""
    s = tmp_path / "session"
    for rid, last in (("A-s1", 3), ("A-s2", 3), ("B", 3)):
        d = write_run(s / "runs" / rid, prefix=f"{rid}.", last=last, frac="0.5")
        for it in (0, 1, 3):
            add_iteration(d, it, prefix=f"{rid}.")
    (s / "runs" / "C-running").mkdir(parents=True)
    return s


def test_iteration_shares_read_like_final(run_dir):
    add_iteration(run_dir, 3)
    it = scorer.iteration_mode_shares(run_dir, S).set_index("mode_group").share
    final = scorer.mode_share_metrics(run_dir, S).set_index("mode_group").share
    pd.testing.assert_series_equal(it, final)


def test_iteration_shares_follow_each_file(run_dir):
    add_iteration(
        run_dir,
        0,
        TRIPS.replace("r1;2;r1_2;5000;4000;car;car", "r1;2;r1_2;5000;4000;walk;walk"),
    )
    add_iteration(run_dir, 3)
    df = scorer.iteration_mode_shares(run_dir, S).pivot(
        index="iteration", columns="mode_group", values="share"
    )
    assert list(df.index) == [0, 3]
    assert df.loc[0, "car"] == 0 and abs(df.loc[3, "car"] - 1 / 7) < 1e-12


def test_group_and_arm():
    assert runreport.group_of("C003-s20261122") == "C003"
    assert runreport.group_of("A1-bm0.10-s2") == "A1-bm0.10"
    assert runreport.group_of("S0-bp0.5") == "S0-bp0.5"
    assert runreport.arm_of("A1-bm0.10-s2") == "A1"


def test_cliff_needs_switch_off_iteration():
    it = pd.DataFrame(
        {
            "iteration": [0, 50, 100],
            "walk_res": [40.0, 41.0, 46.0],
            "walk_all": [40.0, 41.0, 46.0],
        }
    )
    assert runreport.cliff(it, 90, 100, ["walk"], "res") is None  # no trips file at 90
    it.loc[1, "iteration"] = 90
    assert runreport.cliff(it, 90, 100, ["walk"], "res") == 5.0
    assert (
        runreport.cliff(it, None, 100, ["walk"], "res") is None
    )  # innovation never switched off


def test_build_session(tmp_path):
    rep = runreport.build(
        [session(tmp_path)], S, targets(tmp_path), progress=lambda m: None
    )
    s = rep.summary.set_index("run")
    assert list(s.index) == ["A-s1", "A-s2", "B"]
    assert [why for p, why in rep.skipped if p.name == "C-running"]
    assert s.loc["A-s1", "group"] == "A" and s.loc["B", "group"] == "B"
    assert s.loc["A-s1", "walk_pct"] == round(100 * 3 / 7, 2)
    assert s.loc["A-s1", "walk_diff_pp"] == round(100 * (3 / 7 - 0.4), 2)
    assert s.loc["A-s1", "innovation_off_after"] == 1
    g = rep.groups.set_index("group")
    assert g.loc["A", "seeds"] == 2 and g.loc["A", "walk_diff_pp_sd"] == 0
    d = rep.distance.set_index(["run", "mode"])
    assert (
        d.loc[("A-s1", "car"), "dist_km_mean"] == 4.0
    )  # residents only (r1's car trip), straight line
    assert d.loc[("A-s1", "car"), "dur_min_mean"] == 10.0
    v = rep.visitors.set_index("run")
    assert v.loc["A-s1", "subpopulation"] == "external" and v.loc["A-s1", "trips"] == 2
    assert v.loc["A-s1", "share_car"] == 100.0
    it = rep.iterations["A-s1"]
    assert list(it.dropna(subset=["walk_res"]).iteration) == [0, 1, 3]


def test_write_dashboards(tmp_path):
    rep = runreport.build(
        [session(tmp_path)], S, targets(tmp_path), progress=lambda m: None
    )
    out = tmp_path / "out"
    files = simwrapper.write(rep, out, network_run=None)
    titles = [yaml.safe_load(f.read_text())["header"]["title"] for f in files]
    assert titles == [
        "Overview",
        "Iterations",
        "Seeds and arms",
        "Distance and duration",
        "Visitors",
    ]
    for f in files:  # every dataset a dashboard names exists
        doc = yaml.safe_load(f.read_text())
        for row in doc["layout"].values():
            for panel in row:
                for ds in [
                    panel.get("dataset"),
                    *(panel.get("datasets") or {}).values(),
                ]:
                    if ds:
                        assert (out / ds).is_file(), (f.name, ds)
    res = pd.read_csv(out / simwrapper.DATA / "iterations" / "A-s1_res.csv")
    assert res.iteration.tolist() == [0, 1, 2, 3] and res.walk_res.isna().tolist() == [
        False,
        False,
        True,
        False,
    ]
    # rewriting replaces the old dashboards
    shutil.copy(files[0], out / "dashboard-calib-9.yaml")
    assert len(simwrapper.write(rep, out, network_run=None)) == 5
    assert not (out / "dashboard-calib-9.yaml").exists()
