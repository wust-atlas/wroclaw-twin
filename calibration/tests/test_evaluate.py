"""Evaluation of fixed constants, with the stand-in for java of conftest."""

import pytest
import yaml
from conftest import BASE, CONSTANTS, MODES

from wroclaw_calib import cli, evaluate, settings
from wroclaw_calib.simulation import Job, Result, params_with_constants


def test_evaluate_runs_every_seed_once(project, tmp_path):
    params = tmp_path / "c.yaml"
    params.write_text(yaml.safe_dump(params_with_constants(BASE, CONSTANTS)))
    w = tmp_path / "eval"
    t, failed = evaluate.run(project, {"a": params}, [1, 2], w)
    assert not failed and set(t.seeds) == {2} and list(t["mode"]) == MODES
    evaluate.run(project, {"a": params}, [1, 2, 3], w)
    assert len((w / "results.jsonl").read_text().splitlines()) == 3


def test_evaluate_command_exits_non_zero_when_a_run_failed(
    project, tmp_path, monkeypatch, capsys
):
    """Seed 13 fails in the stand-in for java. The table of the other runs is still printed."""
    params = tmp_path / "c.yaml"
    params.write_text(yaml.safe_dump(params_with_constants(BASE, CONSTANTS)))
    monkeypatch.setattr(settings, "load", lambda _: project)
    command = ["evaluate", "--workdir", str(tmp_path / "eval"), f"a={params}"]
    cli.main([*command, "--seeds", "1"])
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        cli.main([*command, "--seeds", "1", "13"])
    assert e.value.code not in (0, None) and "a-s13" in str(e.value.code)
    assert "error_pp" in capsys.readouterr().out


def test_summary_gives_mean_error_and_interval():
    target = {"walk": 0.3, "car": 0.3, "pt": 0.2, "bike": 0.1, "ride": 0.1}
    rs = []
    for seed, extra in ((1, 0), (2, 40)):
        n = {
            "walk": 300 - extra,
            "car": 300 + extra,
            "pt": 200,
            "bike": 100,
            "ride": 100,
        }
        rs.append(Result(Job(f"a-s{seed}", CONSTANTS, seed, "a"), "ok", n))
    t = evaluate.summarise(rs, target, {"max_pp": 1.0, "max_rel": 0.1}).set_index(
        "mode"
    )
    assert t.loc["car", "error_pp"] == pytest.approx(2.0)
    assert t.loc["car", "ci95_half_pp"] == pytest.approx(
        12.71 * 2.828 / 2**0.5, rel=1e-3
    )
    assert t.loc["car", "runs_within_all_modes"] == "1/2"
    assert not t.loc["car", "mean_within"] and t.loc["bike", "mean_within"]


def test_evaluation_refuses_other_plans_in_the_same_workdir(project, tmp_path):
    params = tmp_path / "c.yaml"
    params.write_text(yaml.safe_dump(params_with_constants(BASE, CONSTANTS)))
    evaluate.run(project, {"a": params}, [1], tmp_path / "eval")
    (tmp_path / "p.xml").write_text("other plans")
    with pytest.raises(RuntimeError, match="different inputs"):
        evaluate.run(project, {"a": params}, [2], tmp_path / "eval")
