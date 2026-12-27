# Selector sweep with annealed innovation, 2026-12-14

Question: with MATSim 2025.0-PR3653, can mode shares respond to the mode constants smoothly and predictably,
with no step when innovation stops? An earlier local test changed two things at once, the selector and the
innovation share. Here all arms use the same innovation schedule, so the selector is the only difference.

The runner script, the per-arm config XMLs and the raw outputs are not in this repository. The setup below is
enough to rebuild the configs from `config/config_1pct_run.xml`.

## Verdict

**No arm meets all four criteria. All three fail criterion 1 (linearity) and pass criteria 2, 3 and 4.**

- **The switch-off step is gone in every arm.** Annealing innovation from 45% to 1% before the switch-off
  brings the change between iterations 90 and 100 down to at most 0.48 pp. The earlier test had up to
  13.5 pp. The step was caused by the hard cutoff, not by the selector.
- **The response is convex in every arm.** Up to about 7–8% bike share, ln(bike/walk) is close to linear
  with a slope near 1. Above that, bike jumps: the local slope is 3–5.6 per unit of constant. The jump
  appears with `BestScore` and both β values, so it does not come from the selector.
- **β 0.5 and β 0.3 behave almost the same.** The earlier hypothesis "slope ∝ β" is not confirmed.

## Design

| | |
|---|---|
| Sample, iterations | 1%, 100; constants from `calibration.initial` (Berlin v7.1.1 values), bike swept |
| A1 | `BestScore` |
| A2 | `ChangeExpBeta`, `brainExpBeta` 0.5 |
| A3 | `ChangeExpBeta`, `brainExpBeta` 0.3 |
| Innovation, all arms | annealer on `globalInnovationRate` (persons): sigmoid 0.45 → 0.01, halfLife 0.5, shapeFactor 0.1. It reaches 0.015 at iteration 90 and 0 from iteration 91. |
| Per arm | 2 pilot runs; 5 grid points placed by a logit line through the pilot to span 1–10% bike; 2 extra seeds at the grid centre. 9 runs per arm, 27 in total. |

Criteria, fixed before the runs. All shares are residents' shares, ln(bike/walk) at iteration 100.

1. All runs of the arm: the quadratic term of the fit is not significant, max |residual| ≤ max(3σ_seed, 0.10),
   and bike shares cover ≤ 1.5% to ≥ 8%.
2. Every run and every mode: |share at 90 − share at 100| ≤ 1 pp.
3. Over the 5 grid points: bike share and ln(bike/walk) strictly increase, every step is ≥ 2σ_seed, and the
   slope's lower 95% bound is > 0.
4. No mode is above 60% in any run.

## Results

| Arm | C1 linear | C2 switch-off | C3 monotone > noise | C4 ≤ 60% | Slope, 95% CI (all runs) | σ_seed |
|---|---|---|---|---|---|---|
| A1 | **FAIL**: quadratic t 6.1; residual up to 0.94; range 0.96–46% | pass (0.29 pp) | pass (min step 24σ) | pass (pt 51.5%) | 2.08 [1.29, 2.87] | 0.018 |
| A2 | **FAIL**: quadratic t 3.7; residual up to 0.30; range 1.8–18% | pass (0.48 pp) | pass (11σ) | pass (pt 47.8%) | 1.45 [1.16, 1.75] | 0.025 |
| A3 | **FAIL**: quadratic t 8.2; residual up to 0.40; range 1.7–30% | pass (0.44 pp) | pass (4.4σ) | pass (pt 47.8%) | 1.49 [1.12, 1.87] | 0.042 |

The slopes come from straight-line fits to curves that are not straight, so their intervals understate the
uncertainty.

Exploratory (decided after seeing the data), runs with bike ≤ 8% only:

| Arm | Slope [95% CI] | Quadratic t (critical value) | Max \|residual\| |
|---|---|---|---|
| A1 | 1.12 [0.91, 1.32] | 0.6 (2.78) | 0.10 |
| A2 | 1.15 [1.04, 1.26] | 1.1 (2.57) | 0.08 |
| A3 | 0.98 [0.79, 1.17] | 2.6 (2.57): borderline convex at the low end | 0.11 |

## Runtime

53 minutes for 27 runs, all ok, 4 in parallel with 4 threads and `-Xmx4g` each. One run took about 450 s
(4.2–4.4 s per iteration). Peak RSS 1.2–1.5 GB, 5 GB of disk.

## Still open

*State of 2026-12-14. Taste variation has since been added without MATSim 2026.0 (`tasteVariation` module, off by
default) and tried in [the experiments of 2026-12-22](2026-12-22-asc-rule-reliability.md), section E.*

1. **Why bike jumps above about 7%.** Bike takes its share mostly from pt; walk barely moves. The likely
   cause is agents with nearly identical utility, which flip in blocks once the constant crosses a
   threshold. Not tested. Berlin's remedy (per-person pseudo-random error and taste variation) needs
   MATSim 2026.0 and a Java change.
2. **The low end (about 1% bike) was not reached by A2 and A3.** The grid misjudged the convex curve.
3. **The innovation share itself was not varied**, so the size of its effect is not measured.
4. **β between 0.3 and 0.5 makes no measurable difference** in slope. β ≥ 1 was not tried in this design.
5. Only the 1% sample and one machine. Seed noise is small (σ_seed 0.02–0.04 in ln(bike/walk), about
   0.1 pp of bike).
