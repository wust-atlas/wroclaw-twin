import pandas as pd
import pytest

from wroclaw_calib import verdict


@pytest.mark.parametrize(
    "diff, status", [(1.0, verdict.OK), (-1.9, verdict.CAUTION), (2.1, verdict.BAD)]
)
def test_share_verdict(diff, status):
    t = pd.DataFrame(
        {"mode": ["car", "pt"], "diff_pp": [diff, 0.0], "tolerance_pp": 1.0}
    )
    assert verdict.shares(t, 2, {"max_pp": 1.0, "max_rel": 0.1}).status == status


@pytest.mark.parametrize(
    "gap, status",
    [
        (0.05, verdict.OK),
        (0.07, verdict.CAUTION),
        (0.2, verdict.BAD),
        (None, verdict.UNKNOWN),
    ],
)
def test_hour_verdict(gap, status):
    assert verdict.hours(gap, {"ok": 0.05, "caution": 0.10}).status == status


@pytest.mark.parametrize(
    "ratio, status",
    [
        ({"car": 1.0, "pt": 0.8, "bike": 1.25}, verdict.OK),
        ({"car": 1.0, "pt": 0.9, "bike": 0.4}, verdict.CAUTION),
        ({"car": 0.5, "pt": 0.9, "bike": 1.0}, verdict.BAD),
        ({"bike": 0.4}, verdict.BAD),  # the needed modes are not there
        ({}, verdict.UNKNOWN),
    ],
)
def test_ratio_verdict(ratio, status):
    r = pd.Series(ratio, dtype=float)
    assert (
        verdict.ratios("a", r, [0.8, 1.25], ["car", "pt"], "t", "każdy").status
        == status
    )


def test_sumo_verdict_is_the_worst_of_three():
    def v(status):
        return verdict.Verdict("a", status, "", "", "")

    band = [0.8, 1.25]
    assert verdict.sumo(v(verdict.OK), 1.0, v(verdict.OK), band).status == verdict.OK
    assert (
        verdict.sumo(v(verdict.CAUTION), 1.0, v(verdict.OK), band).status
        == verdict.CAUTION
    )
    assert verdict.sumo(v(verdict.OK), 0.5, v(verdict.OK), band).status == verdict.BAD
    assert (
        verdict.sumo(v(verdict.CAUTION), 1.0, v(verdict.UNKNOWN), band).status
        == verdict.UNKNOWN
    )
