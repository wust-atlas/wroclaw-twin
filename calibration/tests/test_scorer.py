import gzip
import json

import pandas as pd
import pytest

from conftest import TRIPS, write_run
from wroclaw_calib import schema, scorer

S = {
    "population": {"name": "residents", "column": "subpopulation", "value": "person"},
    "modes": ["walk", "car", "pt", "bike", "ride"],
}


def target(shares):
    return pd.DataFrame(
        {
            "population": "residents",
            "mode_group": list(shares),
            "share": list(shares.values()),
            "n_trips_unweighted": 100,
            "source": "test",
            "definition": "test",
        }
    )


def test_residents_only_shares_use_library_semantics(run_dir):
    m = scorer.mode_share_metrics(run_dir, S, residents_only=True)
    schema.mode_share_metric(m)
    got = m.set_index("mode_group")
    # r1: walk car pt ; r2: walk bike ride + missing main_mode -> longest (walk); freight dropped; v1 excluded
    assert got.n_trips.to_dict() == {"walk": 3, "car": 1, "pt": 1, "bike": 1, "ride": 1}
    assert got.share["walk"] == pytest.approx(3 / 7)
    assert (m.population == "residents").all() and (m.iteration == 3).all()


def test_all_agents_and_zero_share_modes(tmp_path):
    d = write_run(tmp_path / "r")
    m = scorer.mode_share_metrics(
        d, {**S, "modes": S["modes"] + ["drt"]}, residents_only=False
    )
    got = m.set_index("mode_group")
    assert got.n_trips["car"] == 3 and got.n_trips["drt"] == 0 and got.share["drt"] == 0
    assert (m.population == "all").all()
    assert got.share.sum() == pytest.approx(1)


def test_prefixed_outputs_and_run_id(run_dir_prefixed):
    info = scorer.run_info(run_dir_prefixed)
    assert info["run_id"] == "007"
    m = scorer.mode_share_metrics(run_dir_prefixed, S)
    assert (m.run_id == "007").all()


def test_run_info_innovation(tmp_path):
    a = scorer.run_info(write_run(tmp_path / "a", last=3, frac="0.9"))
    assert a["iteration"] == 3 and a["innovation_switch_off_iteration"] == 2
    assert (
        a["iterations_without_innovation"] == 1
        and a["innovation_disabled_in_final_iterations"]
    )
    b = scorer.run_info(write_run(tmp_path / "b", last=3, frac="1.0"))
    assert (
        b["iterations_without_innovation"] == 0
        and not b["innovation_disabled_in_final_iterations"]
    )


def test_loss_is_target_vs_metric_in_pp():
    tgt = target({"walk": 0.5, "car": 0.5})
    met = pd.DataFrame(
        {
            "run_id": "x",
            "iteration": 3,
            "population": "residents",
            "mode_group": ["walk", "car"],
            "share": [0.45, 0.55],
            "n_trips": [45, 55],
        }
    )
    res = scorer.loss(tgt, met)
    assert res["diff_pp"] == pytest.approx({"walk": -5.0, "car": 5.0})
    assert res["sum_abs_pp"] == pytest.approx(10.0) and res[
        "max_abs_pp"
    ] == pytest.approx(5.0)
    assert res["iteration"] == 3


def test_loss_refuses_mismatched_modes():
    with pytest.raises(ValueError, match="pt"):
        scorer.loss(
            target({"walk": 0.5, "pt": 0.5}),
            pd.DataFrame(
                {
                    "run_id": "x",
                    "iteration": 3,
                    "population": "residents",
                    "mode_group": ["walk", "car"],
                    "share": [0.5, 0.5],
                    "n_trips": [1, 1],
                }
            ),
        )


def test_score_writes_metrics_and_loss(run_dir, tmp_path):
    tp = tmp_path / "mode_share.csv"
    target({"walk": 0.4, "car": 0.2, "pt": 0.2, "bike": 0.1, "ride": 0.1}).to_csv(
        tp, index=False
    )
    result = scorer.score(run_dir, S, tp)
    out = run_dir / "calib"
    assert (out / "metrics_mode_share.csv").exists()
    res = json.loads((out / "loss.json").read_text())
    assert res == result
    assert (
        res["iteration"] == 3
        and res["innovation"]["iterations_without_innovation"] == 1
    )
    assert res["diff_pp"]["walk"] == pytest.approx(100 * (3 / 7 - 0.4), abs=1e-4)
    assert res["population"] == "residents" and res["target"] == str(tp)


def add_iteration(run_dir, it: int, trips: str = TRIPS):
    d = run_dir / "ITERS" / f"it.{it}"
    d.mkdir(parents=True, exist_ok=True)
    with gzip.open(d / f"{it}.trips.csv.gz", "wt") as f:
        f.write(trips)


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
