# ASC calibration: reliability of the step rule, transfer to 10%, and checks beyond mode shares (2026-12-22)

Status: **finished**. Each protocol section was written and committed before the runs it describes; sections E to H were
added during the session, with the reason stated in each.

Mode-share targets, simulated shares and calibrated constants are not in this file: they are derived from the
KBR microdata, which may not be published.

## Why

The step rule (`wroclaw_calib.asc_rule.StepRule`) was changed several times on 2026-12-14 while it ran, on
the same four chains it was then judged on. How it does from a fresh start is not known. The same session
left two open points: the car constant ended 0.24 apart between chains, and nothing but mode shares was checked.

## A. How reliably does the frozen rule converge?

`asc_rule.py` is frozen: its hash is in each session's `session.json`, and a session refuses to go on with another.

| | |
|---|---|
| Runs | 1%, 100 iterations, `config/config_1pct_calib.xml`, one thread per run |
| Starts | `run_config` and `berlin_initial` (used in tuning); `zero` (all constants 0) and `car_heavy` (car 3, pt 0, bike -3, ride -3), both new |
| Chain seeds | 1001, 1002, 1003: new. 4 starts x 3 seeds = 12 chains |
| Validation seeds | 2001, 2002 |
| Limit | 20 trials per chain |
| Tolerance | every mode within min(1 pp, 10% of target) |

A chain passes when a trial and both validation runs are within tolerance on every mode. Criteria:

- **A1, reliability:** at least 10 of the 12 chains pass.
- **A2, speed:** the median number of trials to a pass is at most 12, counting chains that never pass as above 20.
- **A3, no luck:** a chain stops at the first trial that looks good, so its own runs flatter it. The constants of
  each passed chain are run with 4 more seeds (3001-3004) that nothing else used. The mean share over these 4 is
  within tolerance on every mode, for at least 90% of the passed chains.

Reported without a criterion: spread of the constants between passed chains, failed validations, results for
the two new starts on their own.

## B. Do 1% constants work at 10%?

The 10% plans with capacity factors 0.1 (flow) and 0.1778 (storage), 100 iterations. Constants: the passed chains
with the lowest and the highest car constant, seed 3001 (a second seed if time allows).

- **B1:** every mode at 10% is within tolerance of the target.
- **B2:** every mode at 10% is within the same tolerance of the mean of the 1% runs with these constants.

## C. Does the calibrated model match KBR beyond mode shares?

Residents' trips of the A3 runs against the weighted KBR trips, per mode: mean and median distance and duration.

- **C1:** the ratio model / KBR of the mean is within 0.8-1.25, for each mode, separately for distance and duration.

Bike and ride are also compared by distance band. No parameter is changed on the basis of C.

## D. Why is the car constant poorly identified?

Hypothesis: the car share is close to its ceiling. Only residents with a car available can drive
(`considerCarAvailability`), so above some constant nearly everyone who can drive does, and the share stops
responding. Sweep of the car constant (0, 0.75, 1.5, 2.5, 4, 8), the other constants fixed at those of one passed
chain, seed 3001.

- **D1, supported if** the car share at the calibrated constant is at least 90% of the share at 8, and the slope
  of ln(car/walk) per unit of constant around the calibrated value is less than a third of the slope below 0.75.

## E. Does taste variation fix the bike/ride swap and the distances?

Added at 02:40, before any result of A-D was read; the reason is in the outputs of 2026-12-14. There, trips are sorted by
distance almost without overlap: short ones walk, a narrow band around 1-2 km goes to bike and ride, the rest to pt and
car. In KBR every mode is spread over all distances. With the same constants for everyone, choice depends on trip
length alone. This would explain both the bike/ride swap and wrong distances.

Test: each resident gets a personal deviation N(0, sigma) from the constant of car, pt, bike and ride, drawn once
(`tasteVariation` module, off by default). Sigma 1 and 2 utils, each with starts `run_config` and `zero` and chain
seeds 1001 and 1002: 8 chains, up to 20 trials, same tolerance and validation as in A. The cap on the step of u and v
is 1 instead of 0.05 and 0.3, because those small caps were made for the steep response without taste variation.
Then the A3 evaluation (seeds 3001-3004) and the comparison of C, against the passed chains of A.

- **E1, easier to calibrate:** the median number of trials to a pass is at least a third lower than in A.
- **E2, better distances:** the share of trips in the wrong distance band (half the sum of absolute differences
  between the band profiles of model and KBR) falls by at least 0.10 for bike and for ride, and rises by no more than
  0.05 for any other mode.

Sigma is not fitted here. Two values only show whether the direction is right.

## F. The revised rule from new starts and seeds

Added at 04:19, after seeing part of A: all chains from `run_config` and `berlin_initial` were stuck. Those starts put
`ride` so low that nobody chooses it; its share then sits at a floor made by random mode changes and does not respond to
the constant, while the rule moves c_bike - c_ride by at most 0.05 per trial. A keeps its verdict for the old rule.

Change (`asc_rule.py`, "parity jump"): if bike or ride has less than 10% of its target share and the lower constant of
the two, it gets the constant of the other in one step. Nothing else in the rule changed. The change was designed on
the A chains and a toy model, so it is judged on seeds that neither saw, and mostly on starts that neither saw:

| | |
|---|---|
| Starts | `run_config`, `berlin_initial` (known to fail with the old rule); new: `bike_missing` (car 0, pt -1, bike -6, ride -1), `random_1`, `random_2` (drawn once with `numpy.random.default_rng(20261222)`, uniform, in the order car [-3, 3], pt [-3, 1], bike [-6, 0], ride [-6, 0]) |
| Chain seeds | 1101, 1102: 10 chains |
| Validation seeds | 2101, 2102 |
| Everything else | as in A |

- **F1:** at least 9 of the 10 chains pass.
- **F2:** the median number of trials to a pass is at most 12, chains that never pass counted as above 20.
- **F3:** as A3, with seeds 3101-3104.

The runs of E use the old rule with the wider caps, as written above.

## G. Is congestion in the small sample the reason why the constants do not transfer?

Added at 06:33, after B had failed: at 10% the car share is higher and the pt share lower than at 1%, and with the
same constants and seed cars are about 40% faster at 10%. Hypothesis: at 1% one simulated car stands for 100, so with
flow capacity scaled to 0.01 links with little capacity let a car through only every few minutes. That delay comes from
the sample size, not from demand.

Test: 1% runs with the constants of the B chain with the lowest car constant, seeds 3001 and 3002, flow capacity factor
0.02, 0.04 and 1 (storage = flow^0.75, as in the present configs). Compared with the 10% run of the same constants.

- **G1, supported if** car speed (km travelled / time) rises with the factor, and at one of the factors both the speed
  is within 10% of the 10% run and every mode share is within the tolerance of A of the 10% run.

## H. Does a corrected capacity factor make 1% constants transfer?

Added at 06:45, after G: at 0.01 cars at 1% are slower than at 10%, at 0.02 already faster. Linear interpolation of the
speed gives a flow factor of 0.016 (storage 0.045). That value was read off one set of constants and seeds 3001 and
3002, so it is tested on others:

- **H1:** at 0.016, with the constants of the *other* B chain and seeds 3003 and 3004, car speed is within 10% and every
  mode within tolerance of the 10% run of those constants.
- **H2:** two chains (seeds 1201 and 1202, validation 2201 and 2202) calibrate at 0.016, starting from the constants
  used in G. The first to pass is run at 10% (seed 3001): every mode is within tolerance of the target. This is what
  B1 asked, with the corrected factor. If time runs out before the 10% run is over, H2 is reported as not tested.

## Results

| | Criterion | Result | Met |
|---|---|---|---|
| A1 | 10 of 12 chains pass | 6 of 12 (95% interval 25-75%) | **no** |
| A2 | median trials at most 12 | 20.5 | **no** |
| A3 | mean of 4 fresh seeds within tolerance, 90% of passed chains | 6 of 6; 21 of 24 single runs | yes |
| B1 | 10% within tolerance of the target | car too high and pt too low by 2.2-2.6 pp, both sets of constants | **no** |
| B2 | 10% within tolerance of 1% | same direction, 2.2-3.0 pp | **no** |
| C1 | mean distance and duration within 0.8-1.25 of KBR | no mode meets both; every mode is too fast | **no** |
| D1 | share at the calibrated constant at least 90% of the share at 8, and slope below a third | 86%; slope ratio 0.32 | **no** |
| E1 | trials down by a third against A | median 9.5 (sigma 1), 13 (sigma 2), against 20.5 | yes |
| E2 | misplaced share down by 0.10 for bike and ride, up at most 0.05 elsewhere | met at sigma 1; at sigma 2 bike and ride also improve enough, but pt gets worse by 0.07 | sigma 1 only |
| F1 | 9 of 10 chains pass | 10 of 10 (95% interval 72-100%) | yes |
| F2 | median trials at most 12 | 10 (8 to 13) | yes |
| F3 | as A3 | 10 of 10; 36 of 40 single runs | yes |
| G1 | one factor matches both speed and shares of the 10% run | none of the three does | **no** |
| H1 | factor 0.016 matches the 10% run, other constants and seeds | speed ratio 1.01; walk 1.08 and car 1.07 pp off, limit 1.00 | **no** |
| H2 | constants calibrated at 0.016 hold at 10% | every mode within tolerance, largest error 0.7 pp | yes (one run) |

### A and F: convergence

The old rule passed from both new starts (6 of 6 chains) and from neither of the starts it was tuned on (0 of 6). There
`ride` begins so low that its share is only the floor left by random mode changes. The share does not respond, and at
0.05 per trial the gap between the two constants takes far more than 20 trials to close. On 2026-12-14 the rule was changed
while these chains ran, which is probably why it did not show. With the parity jump all 10 chains of F pass, including the four
from those two starts. All five starts of F have bike or ride far too low, the case the jump was made for, and
two seeds each; the new rule was not run from `zero` or `car_heavy`. On the recorded trials of those chains it takes the
same steps as the old rule.

A pass is worth what it claims: the means over fresh seeds were within tolerance for all 16 passed chains of A and F. A
single run is not: 7 of 64 were outside, so a constant should not be judged on one run.

### B, G and H: transfer to 10%

Constants from 1% do not hold at 10%. With the same constants and seed, cars at 1% are 28% slower. Raising the flow
capacity factor of the 1% runs moves speed and shares towards the 10% run and past it: the speed ratio is 0.72 at 0.01,
1.16 at 0.02, 1.48 at 0.04, 1.61 at 1, and the car share goes from 3 pp too low to 1.2-1.4 pp too high. So the main cause is
delay that comes from the sample size. At 0.016 the speed matches (1.01), but walk and car miss the tolerance by less
than 0.1 pp: the car share, 2.2 pp too low at 0.01 with these constants, is now 1.1 pp too high. Average speed alone
therefore does not fix the factor.

Calibrating at 0.016 does help: both chains passed (8 and 13 trials), and the first one, run at 10%, is within tolerance on
every mode, where constants from 0.01 were 2.2-2.6 pp off. This is one chain and one seed at 10%, and H1 failed narrowly, so
0.016 is a candidate and not yet the setting: `config_1pct_calib.xml` still has 0.01.

### C: distances and durations

Mode shares can be right while trips are not. Walk, bike and ride trips are too short, pt trips too long, and all modes
too fast. For the teleported modes the reason is in the config: `ride` moves at 30 km/h and `pt` at 18 km/h with no
access, waiting or parking time. No constant can correct this. KBR distances are between zone centroids and its
durations are rounded by respondents, so the comparison is rough, but the differences are far larger than that.

### D: the car constant

D1 is not supported as written: the car share is not close enough to a ceiling and keeps creeping up to a constant
of 8. What does hold is that the response is weak: ln(car/walk) rises by about 0.09 per unit around the calibrated value
and by 0.27 below 0.75. A tolerance of 1 pp on car then covers about 0.3 units to each side. Chains stop at the edge
from which they come, and that is the spread of 0.60 seen in A (0.26 in F, where all chains come from below).

### E: taste variation

All 8 chains pass, and their constants hold on fresh seeds (8 of 8 chains, 27 of 32 single runs). Taste variation breaks up
the sorting of trips by distance: at sigma 1 the bike and ride profiles come much closer to KBR, at sigma 2 pt drifts away
from it. Two caveats. The gain in trials is measured against A, where half of the chains never passed; against F the
median (10) is about the same, so the parity jump alone gives the same speed. And durations still fail C1 for every mode
at sigma 1, because the speeds are too high. Sigma was not fitted: these two values say that the direction is right, not
which value to use.

### Runs

620 runs of 100 iterations at 1% and 3 at 10%, no failed run. Outputs are in `runs/asc-e2e-2026-12-22/`, not in git.
