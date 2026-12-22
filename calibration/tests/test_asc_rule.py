"""Step rule for the constants. All shares here are made up; they are not survey targets."""

import math

import pytest

from wroclaw_calib import asc_rule
from wroclaw_calib.asc_rule import StepRule

MODES = ["walk", "car", "pt", "bike", "ride"]
TARGET = {"walk": 0.30, "car": 0.35, "pt": 0.20, "bike": 0.06, "ride": 0.09}
START = {"walk": 0.0, "car": 0.5, "pt": -1.0, "bike": -1.0, "ride": -1.2}


def counts(shares, n=1_000_000):
    """Trip counts large enough that smoothing does not matter."""
    return {m: shares[m] * n for m in MODES}


def shifted(**change):
    """TARGET with some shares changed; walk takes up the difference."""
    s = dict(TARGET, **change)
    s["walk"] = 1 - sum(v for m, v in s.items() if m != "walk")
    return s


def test_no_step_at_the_target():
    res = StepRule().step(START, counts(TARGET), TARGET)
    assert res.constants == pytest.approx(START, abs=1e-4)


def test_walk_stays_fixed_at_zero():
    res = StepRule().step(START, counts(shifted(car=0.20, pt=0.35)), TARGET)
    assert res.constants["walk"] == 0.0


def test_mode_below_target_gets_a_higher_constant_and_above_a_lower_one():
    res = StepRule().step(START, counts(shifted(car=0.25, pt=0.30)), TARGET)
    assert res.constants["car"] > START["car"]
    assert res.constants["pt"] < START["pt"]


def test_bike_ride_imbalance_moves_their_difference_only():
    """Same bike+ride total, split the wrong way: only bike - ride changes, by opposite halves."""
    res = StepRule().step(START, counts(shifted(bike=0.09, ride=0.06)), TARGET)
    d_bike = res.constants["bike"] - START["bike"]
    d_ride = res.constants["ride"] - START["ride"]
    assert d_bike < 0 < d_ride
    assert d_bike == pytest.approx(-d_ride, abs=1e-3)


def test_step_is_capped():
    res = StepRule().step(START, counts(shifted(car=0.01)), TARGET)
    assert res.step["car"] == pytest.approx(1.0)
    assert res.limited["car"] == "cap"


def test_cap_can_be_set_per_coordinate():
    far = counts(shifted(bike=0.02, ride=0.13))
    default = StepRule().step(START, far, TARGET)
    wide = StepRule(cap={"u": 1.0}).step(START, far, TARGET)
    assert default.step["u"] == pytest.approx(0.05)
    assert wide.step["u"] == pytest.approx(1.0)
    assert wide.step["car"] == default.step["car"]
    with pytest.raises(ValueError, match="bike"):
        StepRule(cap={"bike": 1.0})


def test_overshoot_halves_rate_and_cap():
    rule = StepRule()
    first = rule.step(START, counts(shifted(car=0.25)), TARGET)
    lr, cap = rule.lr["car"], rule.cap["car"]
    # constants barely moved (no secant), gap changed sign
    nudged = dict(START, car=START["car"] + 0.01)
    rule.step(nudged, counts(shifted(car=0.45)), TARGET)
    assert first.gap["car"] > 0
    assert rule.lr["car"] == pytest.approx(lr / 2)
    assert rule.cap["car"] == pytest.approx(cap / 2)


def test_rate_follows_the_measured_slope():
    """Two trials with car moved by 0.5 and ln(car/walk) moved by 1.0: slope 2, rate 0.9 / 2."""
    rule = StepRule()
    z = math.log(TARGET["car"] / TARGET["walk"])

    def with_response(y):
        car_over_walk = math.exp(y)
        rest = 1 - TARGET["pt"] - TARGET["bike"] - TARGET["ride"]
        walk = rest / (1 + car_over_walk)
        return counts(dict(TARGET, walk=walk, car=rest - walk))

    rule.step(dict(START, car=0.0), with_response(z - 1.5), TARGET)
    rule.step(dict(START, car=0.5), with_response(z - 0.5), TARGET)
    assert rule.lr["car"] == pytest.approx(0.45, rel=1e-3)


def test_bracketed_value_is_not_left():
    """Car was below target at 0.0 and above at 1.0: the next value stays inside that interval."""
    rule = StepRule()
    rule.step(dict(START, car=0.0), counts(shifted(car=0.20)), TARGET)
    res = rule.step(dict(START, car=1.0), counts(shifted(car=0.45)), TARGET)
    assert 0.1 <= res.constants["car"] <= 0.9


def test_mode_without_any_trip_still_gives_a_finite_step():
    res = StepRule().step(
        START, {"walk": 50, "car": 40, "pt": 10, "bike": 0, "ride": 0}, TARGET
    )
    assert all(math.isfinite(v) for v in res.constants.values())
    assert res.constants["bike"] + res.constants["ride"] > START["bike"] + START["ride"]


def test_tolerance_is_the_smaller_of_absolute_and_relative():
    assert asc_rule.within_tolerance(
        shifted(car=0.359), TARGET
    )  # 0.9 pp < min(1 pp, 3.5 pp)
    assert not asc_rule.within_tolerance(shifted(car=0.362), TARGET)  # 1.2 pp
    assert not asc_rule.within_tolerance(
        shifted(bike=0.067), TARGET
    )  # 0.7 pp > 10 % of 6 %


def test_converges_on_a_logit_model():
    """A toy multinomial logit as the simulator: the rule finds constants that give the target."""
    base = {"walk": 0.0, "car": -0.8, "pt": 0.6, "bike": -0.4, "ride": -1.0}

    def simulate(c):
        e = {m: math.exp(base[m] + c[m]) for m in MODES}
        return {m: e[m] / sum(e.values()) for m in MODES}

    rule, c = StepRule(), dict.fromkeys(MODES, 0.0)
    for _ in range(40):
        s = simulate(c)
        if asc_rule.within_tolerance(s, TARGET):
            break
        c = rule.step(c, counts(s, 20_000), TARGET).constants
    assert asc_rule.within_tolerance(simulate(c), TARGET)


def simulate_with_twins(c, floor=0.002):
    """Toy model with the two features that make bike and ride hard: they are near-perfect substitutes
    (a nest with slope 20), and a mode that nobody wants still gets `floor` of the trips."""
    base = {"walk": 0.0, "car": -0.8, "pt": 0.6}
    e = {m: math.exp(base[m] + c[m]) for m in base}
    b, r = 20 * (c["bike"] - 0.02), 20 * c["ride"]
    top = max(b, r)
    log_nest = top + math.log(math.exp(b - top) + math.exp(r - top))
    nest = math.exp(-0.5 + log_nest / 20)
    e["bike"] = nest * math.exp(b - top) / (math.exp(b - top) + math.exp(r - top))
    e["ride"] = nest - e["bike"]
    total = sum(e.values())
    return {m: floor + (1 - 5 * floor) * e[m] / total for m in MODES}


@pytest.mark.parametrize("missing, other", [("ride", "bike"), ("bike", "ride")])
def test_missing_twin_is_raised_to_the_constant_of_the_other(missing, other):
    """At the floor the share does not respond, so small steps would take dozens of trials."""
    c = dict(START, **{missing: -6.0, other: -1.0})
    res = StepRule().step(c, counts(shifted(**{missing: 0.002, other: 0.12})), TARGET)
    assert res.constants[missing] == pytest.approx(-1.0)
    assert res.constants[other] == pytest.approx(-1.0)
    assert res.limited["u"] == "parity"


def test_no_parity_jump_when_the_missing_twin_is_not_the_lower_one():
    c = dict(START, bike=-1.0, ride=-0.9)
    res = StepRule().step(c, counts(shifted(ride=0.002, bike=0.12)), TARGET)
    assert res.limited["u"] == "cap"
    assert res.step["u"] == pytest.approx(-0.05)


def test_history_before_a_parity_jump_is_not_used_for_bike_and_ride():
    rule = StepRule()
    c = dict(START, ride=-6.0)
    c = rule.step(c, counts(shifted(ride=0.002, bike=0.12)), TARGET).constants
    res = rule.step(c, counts(shifted(ride=0.12, bike=0.05)), TARGET)
    assert rule.lr["u"] == asc_rule.LR0 and rule.lr["v"] == asc_rule.LR0
    assert res.limited["u"] != "bracket" and res.limited["v"] != "bracket"


@pytest.mark.parametrize(
    "bike, ride", [(-1.2, -5.1), (-1.2, -6.2), (-6.0, -1.0), (0.0, 0.0), (-3.0, -3.0)]
)
def test_converges_with_twins_from_far_starts(bike, ride):
    rule, c = (
        StepRule(),
        {"walk": 0.0, "car": 0.0, "pt": 0.0, "bike": bike, "ride": ride},
    )
    for trial in range(20):
        s = simulate_with_twins(c)
        if asc_rule.within_tolerance(s, TARGET):
            break
        c = rule.step(c, counts(s, 20_000), TARGET).constants
    assert asc_rule.within_tolerance(simulate_with_twins(c), TARGET), (trial, s)
