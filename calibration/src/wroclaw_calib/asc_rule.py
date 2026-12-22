"""Damped step rule for the constants (ASCs) of walk, car, pt, bike and ride. Walk is fixed at 0.

It is an alternative to the matsim-tools ASCCalibrator used by `calibrate`, for the case where bike
and ride are both teleported at nearly the same cost per km. Which of the two an agent prefers then
depends on c_bike - c_ride alone, hundreds of trips flip at once, and a per-mode rule seesaws. The
rule therefore steers bike and ride through their difference u and mean v:

    coordinate  constant(s)              response it steers
    car         c_car                    ln(car / walk)
    pt          c_pt                     ln(pt / walk)
    u           c_bike - c_ride          ln(bike / ride)
    v           (c_bike + c_ride) / 2    ln((bike + ride) / walk)

Per coordinate: step = rate * (target response - simulated response), where
- the rate is 0.9 / slope when the last two trials give a slope (secant), otherwise it is halved on
  overshoot and grown while the sign of the gap holds;
- the step is limited by a cap that adapts the same way;
- once recent trials lie on both sides of the target, the next value stays between them.

Exception, the parity jump: if bike or ride has almost no trips (below MISSING of its target share) and
the lower constant of the two, it gets the constant of the other in one step. A mode that nobody chooses
keeps a floor of trips from random mode changes, so its share does not respond to the constant, and the
small steps in u would take dozens of trials to get out of that region.

One `StepRule` per chain of trials. The chain should keep one random seed, so that the map from
constants to shares is the same from trial to trial. Passing a tolerance check should be confirmed
with fresh seeds. Running the simulations is the caller's job.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MODES = ("walk", "car", "pt", "bike", "ride")
FIXED = "walk"
COORDS = ("car", "pt", "u", "v")

LR0, LR_MIN, LR_MAX, LR_GROW = 0.9, 0.25, 1.5, 1.5
GAP_NOISE = 0.05  # a response gap below this is treated as seed noise
SECANT_MIN_DC = 0.1  # move needed before a slope is trusted
CAP = {"car": 1.0, "pt": 1.0, "u": 0.05, "v": 0.3}
CAP_MIN = {"car": 0.05, "pt": 0.05, "u": 0.02, "v": 0.05}
CAP_GROW = 1.2
BRACKET_WINDOW = 3
MISSING = 0.1  # of the target share; below it bike or ride counts as missing


def within_tolerance(
    shares: dict, target: dict, max_pp: float = 1.0, max_rel: float = 0.10
) -> bool:
    """Every mode within min(max_pp percentage points, max_rel of its target share)."""
    return all(
        abs(shares[m] - target[m]) <= min(max_pp / 100, max_rel * target[m])
        for m in MODES
    )


def _coords(c: dict) -> dict[str, float]:
    return {
        "car": c["car"],
        "pt": c["pt"],
        "u": c["bike"] - c["ride"],
        "v": (c["bike"] + c["ride"]) / 2,
    }


def _constants(k: dict) -> dict[str, float]:
    return {
        FIXED: 0.0,
        "car": k["car"],
        "pt": k["pt"],
        "bike": k["v"] + k["u"] / 2,
        "ride": k["v"] - k["u"] / 2,
    }


def _responses(shares: dict) -> dict[str, float]:
    walk = math.log(shares[FIXED])
    return {
        "car": math.log(shares["car"]) - walk,
        "pt": math.log(shares["pt"]) - walk,
        "u": math.log(shares["bike"]) - math.log(shares["ride"]),
        "v": math.log(shares["bike"] + shares["ride"]) - walk,
    }


def _smoothed_shares(counts: dict) -> dict[str, float]:
    """Add half a trip per mode, so that a mode without trips still has a finite logarithm."""
    total = sum(counts[m] for m in MODES) + 0.5 * len(MODES)
    return {m: (counts[m] + 0.5) / total for m in MODES}


@dataclass
class Step:
    constants: dict[str, float]  # constants to run next
    gap: dict[str, float]  # per coordinate: target response - simulated response
    step: dict[str, float]  # per coordinate: change applied
    limited: dict[str, str | None]  # per coordinate: "cap", "bracket", "parity" or None


class StepRule:
    """Rates, caps and history of one chain of trials.

    `cap`: largest step per coordinate, where it should differ from `CAP`. The small default for u fits
    a model without taste variation, where ln(bike / ride) rises by about 20 per unit of u.
    """

    def __init__(self, cap: dict[str, float] | None = None):
        unknown = set(cap or {}) - set(COORDS)
        if unknown:
            raise ValueError(
                f"unknown coordinates {sorted(unknown)}, expected {COORDS}"
            )
        self.lr = dict.fromkeys(COORDS, LR0)
        self.cap_max = {**CAP, **(cap or {})}
        self.cap = dict(self.cap_max)
        self._history = []  # [(coords, responses, gap)] of all trials
        self._since = dict.fromkeys(COORDS, 0)  # first trial that still counts

    def step(self, constants: dict, counts: dict, target: dict) -> Step:
        """`counts`: trips per mode simulated with `constants`. `target`: share per mode."""
        k = _coords(constants)
        shares = _smoothed_shares(counts)
        y = _responses(shares)
        gap = {i: t - y[i] for i, t in _responses(target).items()}
        self._history.append((k, y, gap))
        for i in COORDS:
            if len(self._history) - self._since[i] > 1:
                self._adapt(i)

        step, limited, nk = {}, {}, {}
        for i in COORDS:
            raw = self.lr[i] * gap[i]
            step[i] = max(-self.cap[i], min(self.cap[i], raw))
            limited[i] = "cap" if abs(raw) > self.cap[i] else None
            inner = self._bracket(i)
            if inner:
                low, high, guess = inner
                if not low <= k[i] + step[i] <= high:
                    step[i] = min(high, max(low, guess)) - k[i]
                    limited[i] = "bracket"
            nk[i] = k[i] + step[i]

        parity = self._parity(constants, shares, target)
        if parity is not None:
            for i, value in (("u", 0.0), ("v", parity)):
                nk[i], step[i], limited[i] = value, value - k[i], "parity"
                # the trials before the jump say nothing about slopes and brackets after it
                self.lr[i], self.cap[i] = LR0, self.cap_max[i]
                self._since[i] = len(self._history)
        return Step(_constants(nk), gap, step, limited)

    @staticmethod
    def _parity(constants: dict, shares: dict, target: dict) -> float | None:
        """The common constant for bike and ride, if one of them is missing and has the lower constant."""
        for low, other in (("bike", "ride"), ("ride", "bike")):
            if (
                shares[low] < MISSING * target[low]
                and shares[other] >= MISSING * target[other]
                and constants[low] < constants[other]
            ):
                return constants[other]
        return None

    def _adapt(self, i: str) -> None:
        (prev_k, prev_y, prev_gap), (k, y, gap) = self._history[-2:]
        signal = abs(gap[i]) > GAP_NOISE and abs(prev_gap[i]) > GAP_NOISE
        overshoot = gap[i] * prev_gap[i] < 0
        if signal:
            self.cap[i] = (
                max(CAP_MIN[i], self.cap[i] / 2)
                if overshoot
                else min(self.cap_max[i], self.cap[i] * CAP_GROW)
            )
        moved = k[i] - prev_k[i]
        if abs(moved) >= min(SECANT_MIN_DC, self.cap_max[i] / 2):
            slope = (y[i] - prev_y[i]) / moved
            self.lr[i] = (
                LR_MAX
                if slope <= LR0 / LR_MAX
                else max(LR_MIN / 10, min(LR_MAX, LR0 / slope))
            )
        elif signal:
            self.lr[i] = (
                max(LR_MIN, self.lr[i] / 2)
                if overshoot
                else min(LR_MAX, self.lr[i] * LR_GROW)
            )

    def _bracket(self, i: str) -> tuple[float, float, float] | None:
        """(inner low, inner high, interpolated value) if recent trials straddle the target."""
        window = self._history[self._since[i] :][-BRACKET_WINDOW:]
        below = [(c[i], g[i]) for c, _, g in window if g[i] > GAP_NOISE]
        above = [(c[i], g[i]) for c, _, g in window if g[i] < -GAP_NOISE]
        if not below or not above:
            return None
        (x_lo, g_lo), (x_hi, g_hi) = max(below), min(above)
        if x_lo >= x_hi:
            return None
        width = x_hi - x_lo
        return (
            x_lo + 0.1 * width,
            x_hi - 0.1 * width,
            x_lo + width * g_lo / (g_lo - g_hi),
        )
