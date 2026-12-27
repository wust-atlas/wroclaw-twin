"""The report of one run, on a made-up town: every number here is invented."""

import pandas as pd
import pytest

from conftest import REPORT_SETTINGS, TOWN_CONFIG
from wroclaw_calib import cli, runreport, scorer, verdict


def test_sample_comes_from_the_plans_file_not_from_the_capacity_factor(run):
    assert runreport.sample_size(run) == 0.5
    assert runreport.sample_size(run, 0.01) == 0.01


def test_unknown_sample_is_an_error(run):
    (run / "output_config.xml").write_text(TOWN_CONFIG.format(plans="plans.xml.gz"))
    with pytest.raises(ValueError, match="--sample"):
        runreport.sample_size(run)
    with pytest.raises(ValueError, match="--sample"):
        runreport.sample_size(run, 10)


def test_hours_after_midnight_wrap_and_hidden_cells_stay_empty(report):
    h = report().hours.set_index(["mode", "hour"])
    assert h.loc[("walk", 0), "model_trips"] == 2
    assert (
        pd.isna(h.loc[("bike", 7), "kbr_pct"]) and h.loc[("bike", 8), "kbr_pct"] == 100
    )
    assert h.loc[("car", 7), "kbr_pct"] == pytest.approx(40)
    assert h.loc[("car", 7), "model_pct"] == 50  # residents only


def test_misplaced_hours_is_half_the_absolute_difference(report):
    t = report().hour_summary.set_index("mode")
    # model 50/0/50, KBR 40/20/40 at 7, 8 and 16
    assert t.loc["car", "misplaced_pct"] == pytest.approx(20)
    assert pd.isna(t.loc["walk", "misplaced_pct"])


def test_shares_are_the_scorers(run, report):
    rep = report()
    want = scorer.mode_share_metrics(run, REPORT_SETTINGS).set_index("mode_group").share
    got = rep.shares.set_index("mode")
    assert got.loc["car", "model_pct"] == pytest.approx(100 * want["car"])
    assert got.loc["bike", "tolerance_pp"] == pytest.approx(1.0)
    assert list(rep.iterations.iteration) == [1, 3]
    assert rep.cliff_pp == pytest.approx(100 / 7)


def test_cliff_needs_both_iterations():
    it = pd.DataFrame({"iteration": [0, 50, 100], "walk": [40.0, 41.0, 46.0]})
    assert runreport.cliff(it, 90, 100, ["walk"]) is None
    assert runreport.cliff(it, None, 100, ["walk"]) is None
    assert runreport.cliff(it, 50, 100, ["walk"]) == 5.0


def test_mode_facts_and_constants(run, report):
    f = report().mode_facts.set_index("mode")
    assert f.loc["car", "on_network"] and not f.loc["pt", "on_network"]
    assert f.loc["pt", "speed_kmh"] == 18 and not f.loc["pt", "access"]
    assert runreport.constants(run / "output_config.xml", "person") == {"car": 0.5}


def test_without_counts_and_hours_the_report_says_not_checked(targets, report):
    (targets.parent / "counts.csv").unlink()
    (targets.parent.parent / "aux" / "mode_group_shares_by_hour.csv").unlink()
    rep = report()
    status = {v.aspect: v.status for v in rep.verdicts}
    assert status["Godziny odjazdów autem"] == verdict.UNKNOWN
    assert status["Natężenia w punktach pomiarowych"] == verdict.UNKNOWN


def test_report_command_prints_the_verdicts_and_writes_the_dashboards(
    run, targets, monkeypatch, capsys
):
    monkeypatch.setattr(cli.settings, "load", lambda p: REPORT_SETTINGS)
    monkeypatch.setattr(cli, "target_path", lambda s: targets)
    cli.main(["report", str(run)])
    out = capsys.readouterr().out
    assert "Udziały środków transportu" in out and "Gotowość popytu na auta" in out
    assert (run / "dashboard-calib-1.yaml").exists() and "local network" in out
