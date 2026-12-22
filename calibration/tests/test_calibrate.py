import json
from types import SimpleNamespace

import pandas as pd
import pytest

from wroclaw_calib import calibrate, manifest

MODES = ["walk", "car", "pt", "bike", "ride"]


def test_target_dict_from_schema_csv(tmp_path):
    p = tmp_path / "mode_share.csv"
    pd.DataFrame(
        {
            "population": "residents",
            "mode_group": MODES,
            "share": [0.3, 0.3, 0.2, 0.1, 0.1],
            "n_trips_unweighted": 10,
            "source": "s",
            "definition": "d",
        }
    ).to_csv(p, index=False)
    assert calibrate.target_dict(p, "residents", MODES) == pytest.approx(
        {"walk": 0.3, "car": 0.3, "pt": 0.2, "bike": 0.1, "ride": 0.1}
    )
    with pytest.raises(ValueError, match="drt"):
        calibrate.target_dict(p, "residents", MODES + ["drt"])


def test_run_args_sets_iterations():
    assert calibrate.run_args(3, "") == "--config:controller.lastIteration=3"
    assert (
        calibrate.run_args(5, "--foo x")
        == "--config:controller.lastIteration=5 --foo x"
    )


def trial(**attrs):
    return SimpleNamespace(user_attrs=attrs, number=0, state=None)


def test_converged_uses_max_abs_error_over_modes():
    t = trial(
        walk_mae=0.001, car_mae=0.004, pt_mae=0.0, bike_mae=0.002, ride_mae=0.0049
    )
    assert calibrate.converged(t, MODES, 0.005)
    t.user_attrs["car_mae"] = 0.006
    assert not calibrate.converged(t, MODES, 0.005)
    assert not calibrate.converged(
        trial(walk_mae=0.0), MODES, 0.005
    )  # missing modes: not converged


CFG = """<?xml version="1.0" ?>
<config>
  <module name="global"><param name="randomSeed" value="4711" /></module>
  <module name="network"><param name="inputNetworkFile" value="{net}" /></module>
  <module name="plans"><param name="inputPlansFile" value="{plans}" /></module>
  <module name="controller"><param name="lastIteration" value="3" /></module>
</config>"""


def test_trial_manifest_records_effective_inputs(tmp_path):
    tpl_dir = tmp_path / "config"
    tpl_dir.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    (data / "net.xml.gz").write_bytes(b"net")
    chained = tmp_path / "runs" / "000" / "000.output_plans.xml.gz"
    chained.parent.mkdir(parents=True)
    chained.write_bytes(b"plans-chained")
    template = tpl_dir / "c.xml"
    template.write_text("<config/>")
    run = tmp_path / "runs" / "001"
    run.mkdir()
    (run / "001.output_config.xml").write_text(
        CFG.format(net="../data/net.xml.gz", plans=str(chained))
    )
    params = tmp_path / "params" / "run1.yaml"
    params.parent.mkdir()
    params.write_text("scoring: {}\n")
    jar = tmp_path / "x.jar"
    jar.write_bytes(b"jar")
    tm = tmp_path / "manifest.json"
    tm.write_text(json.dumps({"targets_version": "targets_v1", "sources": {}}))

    m = manifest.trial_manifest(
        run, params, template, jar, tm, tmp_path, java_version="21.0"
    )
    assert m["run_id"] == "001"
    assert m["params"]["sha256"] == manifest.sha256(params)
    assert m["params_content"] == {"scoring": {}}
    assert (
        m["plans"]["sha256"] == manifest.sha256(chained)
        and m["plans"]["chained"] is True
    )
    assert m["network"]["sha256"] == manifest.sha256(data / "net.xml.gz")
    assert m["config_template"]["sha256"] == manifest.sha256(template)
    assert m["output_config"]["sha256"] == manifest.sha256(
        run / "001.output_config.xml"
    )
    assert m["jar"]["sha256"] == manifest.sha256(jar)
    assert m["targets"]["targets_version"] == "targets_v1" and m["targets"]["manifest"][
        "sha256"
    ] == manifest.sha256(tm)
    assert m["seed"] == "4711" and m["java_version"] == "21.0"
    assert set(m["git"]) == {"commit", "dirty"}
    json.dumps(m)
