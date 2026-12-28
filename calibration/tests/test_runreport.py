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
    assert status["Natężenia w obszarach, godzina po godzinie"] == verdict.UNKNOWN


def test_report_command_prints_the_verdicts_and_writes_the_dashboards(
    run, targets, monkeypatch, capsys
):
    monkeypatch.setattr(cli.settings, "load", lambda p: REPORT_SETTINGS)
    monkeypatch.setattr(cli, "target_path", lambda s: targets)
    cli.main(["report", str(run)])
    out = capsys.readouterr().out
    assert "Udziały środków transportu" in out and "Gotowość popytu na auta" in out
    assert (run / "dashboard-calib-1.yaml").exists() and "local network" in out


def flows(area, **by_hour):
    """Cars counted 100 in each hour; `by_hour`: h7=(all cars, of them background)."""
    return pd.DataFrame(
        [(area, int(h[1:]), 100.0, *v) for h, v in by_hour.items()],
        columns=["area", "hour", "counted", "simulated", "background"],
    )


def ranges(h):
    t = runreport.volume_ranges(h, REPORT_SETTINGS).set_index(["area", "hour"])
    return t[["low", "high", "status"]]


def test_a_good_daily_total_does_not_hide_a_bad_peak():
    # 150 + 50 cars against 200 counted: the day is perfect, no hour is
    t = ranges(flows("Ring 1", h7=(150.0, 0.0), h11=(50.0, 0.0)))
    assert t.status[("Ring 1", 7)] == t.status[("Ring 1", 11)] == verdict.NOT_USABLE


def test_at_the_peak_the_range_starts_without_background():
    t = ranges(flows("Ring 1", h7=(120.0, 50.0), h11=(120.0, 50.0)))
    assert t.loc[("Ring 1", 7)].tolist() == [0.7, 1.2, verdict.DEPENDS]
    # in an anchor hour the background is fitted, so only the sum counts
    assert t.loc[("Ring 1", 11)].tolist() == [1.2, 1.2, verdict.USABLE]


def test_at_the_cordon_the_background_is_in_both_ends():
    t = ranges(flows("Kordon Wrocławia", h7=(120.0, 50.0)))
    assert t.loc[("Kordon Wrocławia", 7)].tolist() == [1.2, 1.2, verdict.USABLE]


def test_hours_without_a_count_are_not_left_out():
    t = ranges(flows("Ring 1", h7=(100.0, 0.0)))
    assert len(t) == 15 and t.status[("Ring 1", 8)] == verdict.NOT_COUNTED


def test_the_report_judges_volumes_by_hour(report):
    rep = report()
    t = rep.volume_ranges.set_index(["area", "hour"])
    assert set(rep.volume_ranges.area) == {"Ring 1", "Ring 3"}
    # P2 has no link, so nothing is known about its area
    assert t.status[("Ring 1", 7)] == verdict.NOT_COUNTED
    assert t.counted[("Ring 3", 7)] == 4


def test_matsims_own_hours_are_preferred_to_the_rebuilt_ones(run, report):
    assert report().hours_from_matsim is False
    cols = [f"HRS{h}-{h + 1}avg" for h in range(24)]
    own = pd.DataFrame(0, index=["a", "b", "c", "back"], columns=cols)
    own.loc["b", "HRS7-8avg"] = 2
    own.rename_axis("LINK").to_csv(
        run / "ITERS" / "it.3" / "3.linkstats.txt.gz", sep="\t"
    )
    rep = report()
    assert rep.hours_from_matsim is True
    h = rep.count_hours.dropna(subset=["simulated"]).set_index("hour").simulated
    assert h.to_dict() == {7: 4.0, 8: 0.0}  # 2 cars of a 50% sample


def test_the_low_end_can_come_from_a_run_of_its_own():
    high = flows("Ring 1", h7=(140.0, 50.0), h11=(120.0, 50.0))
    low = flows("Ring 1", h7=(160.0, 30.0), h11=(300.0, 0.0))
    t = runreport.volume_ranges(high, REPORT_SETTINGS, low)
    t = t.set_index(["area", "hour"])[["low", "high", "status"]]
    # residents drive more when no assumed background slows them down
    assert t.loc[("Ring 1", 7)].tolist() == [1.3, 1.4, verdict.NOT_USABLE]
    assert t.loc[("Ring 1", 11)].tolist() == [1.2, 1.2, verdict.USABLE]


def test_the_report_reads_the_low_run(run, report):
    rep = report(low_run=run)
    pd.testing.assert_frame_equal(rep.volume_ranges, report().volume_ranges)
    assert dict(rep.details)["Run dla szczyt-niski"] == str(run.resolve())
