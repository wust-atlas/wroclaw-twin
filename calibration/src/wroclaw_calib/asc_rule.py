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
    limited: dict[str, str | None]  # per coordinate: "cap", "bracket" or None


class StepRule:
    """Rates, caps and history of one chain of trials."""

    def __init__(self):
        self.lr = dict.fromkeys(COORDS, LR0)
        self.cap = dict(CAP)
        self._prev = None  # (coords, responses, gap) of the previous trial
        self._history = []  # [(coords, gap)] of all trials

    def step(self, constants: dict, counts: dict, target: dict) -> Step:
        """`counts`: trips per mode simulated with `constants`. `target`: share per mode."""
        k = _coords(constants)
        y = _responses(_smoothed_shares(counts))
        gap = {i: t - y[i] for i, t in _responses(target).items()}
        if self._prev:
            for i in COORDS:
                self._adapt(i, k, y, gap)
        self._prev = (k, y, gap)
        self._history.append((k, gap))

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
        return Step(_constants(nk), gap, step, limited)

    def _adapt(self, i: str, k: dict, y: dict, gap: dict) -> None:
        prev_k, prev_y, prev_gap = self._prev
        signal = abs(gap[i]) > GAP_NOISE and abs(prev_gap[i]) > GAP_NOISE
        overshoot = gap[i] * prev_gap[i] < 0
        if signal:
            self.cap[i] = (
                max(CAP_MIN[i], self.cap[i] / 2)
                if overshoot
                else min(CAP[i], self.cap[i] * CAP_GROW)
            )
        moved = k[i] - prev_k[i]
        if abs(moved) >= min(SECANT_MIN_DC, CAP[i] / 2):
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
        window = self._history[-BRACKET_WINDOW:]
        below = [(c[i], g[i]) for c, g in window if g[i] > GAP_NOISE]
        above = [(c[i], g[i]) for c, g in window if g[i] < -GAP_NOISE]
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
