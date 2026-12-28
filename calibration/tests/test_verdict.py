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


BAND = [0.8, 1.25]


@pytest.mark.parametrize(
    "low, high, status",
    [
        (0.9, 1.2, verdict.USABLE),
        (0.8, 1.25, verdict.USABLE),
        (0.7, 1.0, verdict.DEPENDS),  # one end inside
        (1.0, 1.4, verdict.DEPENDS),
        (0.7, 1.4, verdict.DEPENDS),  # the band lies between the ends
        (1.3, 1.5, verdict.NOT_USABLE),
        (0.5, 0.7, verdict.NOT_USABLE),
        (float("nan"), float("nan"), verdict.NOT_COUNTED),
    ],
)
def test_an_hour_is_judged_at_both_ends_of_the_range(low, high, status):
    assert verdict.hour_status(low, high, BAND) == status


def hourly(**areas):
    """area -> {hour: status}; hours not given are usable."""
    return pd.DataFrame(
        [
            (a.replace("_", " "), h, given.get(h, verdict.USABLE))
            for a, given in areas.items()
            for h in range(6, 21)
        ],
        columns=["area", "hour", "status"],
    )


@pytest.mark.parametrize(
    "ring1, status",
    [
        ({}, verdict.OK),
        ({8: verdict.DEPENDS}, verdict.CAUTION),
        ({8: verdict.DEPENDS, 9: verdict.NOT_COUNTED}, verdict.UNKNOWN),
        ({7: verdict.NOT_USABLE}, verdict.BAD),
    ],
)
def test_one_bad_hour_in_one_area_decides(ring1, status):
    v = verdict.volumes(hourly(Ring_1=ring1, Ring_2={}), [10, 13])
    assert v.status == status


def test_volumes_name_the_area_and_the_hours():
    bad = dict.fromkeys((6, 7, 9), verdict.NOT_USABLE)
    v = verdict.volumes(hourly(Ring_1=bad, Ring_2={8: verdict.DEPENDS}), [10, 13])
    assert "Ring 1: nie nadaje się 6-7, 9" in v.result
    assert "Ring 2: zależy od tła 8" in v.result
    assert "10-13: nadaje się w każdym obszarze" in v.result

    v = verdict.volumes(hourly(Ring_1={11: verdict.DEPENDS}), [10, 13])
    assert "10-13: nie nadaje się w każdym obszarze" in v.result


def test_without_counts_the_volumes_are_not_checked():
    assert verdict.volumes(None, [10, 13]).status == verdict.UNKNOWN


def test_sumo_verdict_is_the_worst_part_and_needs_the_shares():
    def v(status):
        return verdict.Verdict("a", status, "", "", "")

    def sumo(shares=verdict.OK, hours=verdict.OK, distance=1.0, volumes=verdict.OK):
        return verdict.sumo(v(shares), v(hours), distance, v(volumes), BAND).status

    assert sumo() == verdict.OK
    assert sumo(hours=verdict.CAUTION) == verdict.CAUTION
    assert sumo(distance=0.5) == verdict.BAD
    assert sumo(distance=None) == verdict.UNKNOWN
    assert sumo(volumes=verdict.BAD) == verdict.BAD
    # out of tolerance is not ready, even where the shares alone get "caution"
    assert sumo(shares=verdict.CAUTION) == verdict.BAD
