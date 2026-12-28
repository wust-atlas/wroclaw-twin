# MATSim part of the Wrocław twin: project brief

**State of 2026-12-28.** Start here to learn where the MATSim work stands; details are in the
linked documents. How to keep this file current: [last section](#keeping-this-file-current).

This repository is public. Figures derived from the KBR 2024 microdata (targets, simulated shares, calibrated
constants, comparisons with counts) may not be published, so this file says *whether* a check passed and leaves the
numbers out. They are in the local run reports.

## In short

- MATSim simulates one day of travel for a synthetic population of Wrocław until people's choices settle. We want from
  it the **car demand** for a SUMO model of the inner city, where traffic signals will be controlled.
- The mode constants can be calibrated reliably to the KBR 2024 mode shares on a 1% sample, and one 10% run with such
  constants also matches the shares.
- **The car demand is not yet usable for SUMO.** In that best run the volumes at the count points and the hourly
  profile do not match KBR 2024, and trip durations are wrong. Matching mode shares does not show that the traffic is right.
- The inputs (plans, network) are temporary. Every calibrated constant is tied to them and will have to be redone.

## Decisions

Only the first of these has an entry in [`decisions.md`](decisions.md). "Stated" means: from the project owner's notes, with no other
record in this repository.

| Decision | Basis |
|---|---|
| MATSim covers the whole city; the SUMO model ends at Ring 2 | decided 2026-11-12, [D12](decisions.md#d12-matsim-area-and-sumo-boundary) |
| MATSim gives demand, SUMO does the traffic and signals. MATSim's queue model has no intersection dynamics fit for signal control | stated |
| Traffic from outside enters as demand at the city boundary; nobody is modelled outside the city | stated; in the plans as subpopulation `external` |
| MATSim and SUMO networks are built separately and their edges mapped to each other | stated 2026-12-07; the mapping does not exist |
| Calibrate to KBR 2024, residents only. Ring 3 counts are held out for validation | [`calibration.yaml`](../calibration/configs/calibration.yaml) |
| No freight; only passenger cars are compared with counts | `calibration.yaml`, `counts.py` |
| Residents choose plans with `ChangeExpBeta` and annealed innovation | [sweep, 2026-12-14](experiments/2026-12-14-anneal-sweep.md) |
| Calibrate with our own step rule, not the per-mode update of matsim-tools | [first calibration](experiments/2026-12-14-asc-calibration.md), [reliability](experiments/2026-12-22-asc-rule-reliability.md) |
| KBR data and anything computed from it stay out of git, except figures published in the report, with their source | [`calibration/README.md`](../calibration/README.md) |

## What exists

| What | Where |
|---|---|
| Building and running a 1% simulation | [`matsim-uruchomienie.md`](matsim-uruchomienie.md) |
| Scenario class, taste variation (off by default), one-thread engine for small samples | `src/main/java/` |
| Demo config; calibration config | `config/config_1pct_run.xml`; `config/config_1pct_calib.xml` |
| `wroclaw-calib`: `targets`, `calibrate`, `evaluate`, `validate`, `report` and others | [`calibration/README.md`](../calibration/README.md) |
| Experiment protocols and results | [`experiments/`](experiments/) |
| Plans and network (1% and 10%), KBR files, targets, run outputs, calibrated constants | **not in git**: `data/`, `runs/` |

Does not exist: a 10% config in the repository, public transport on the network, the MATSim to SUMO link mapping,
the demand export for SUMO, calibration of the traffic from outside.

## Findings and how solid they are

**Verified** = tested against a criterion or checked directly, at the scope given. **Supported** = the evidence points
that way, but the test as written was not met or is too small. **Hypothesis** = plausible, not tested. **Unknown** = no
answer yet. The PRs with the code and the experiments have no recorded reviews.

| Finding | Status | Evidence |
|---|---|---|
| The current step rule converges: 10 of 10 chains on new seeds, five starts, median 10 trials; the constants hold on fresh seeds | Verified at 1%, with the temporary plans | [reliability, F](experiments/2026-12-22-asc-rule-reliability.md) |
| A single run is not enough to judge constants: 7 of 64 missed the tolerance although every chain's mean met it | Verified | same, A and F |
| Constants calibrated at 1% with `flowCapacityFactor` 0.01 do not hold at 10%: car too high, pt too low by 2.2–2.6 pp | Verified, two sets of constants | same, B |
| Main cause: in the small sample cars are slowed down by the sample size itself | Supported: the test as written was not met | same, G |
| With factor 0.016 the constants do hold at 10% (largest error 0.7 pp) | Supported: one chain, one seed at 10%. A candidate, **not** the default, which is still 0.01 | same, H |
| Mean distances and durations per mode do not match KBR | Verified. No constant can fix the durations of pt and ride: they are teleported at a fixed speed, without access, waiting or parking | same, C |
| Taste variation puts bike and ride trips into better distance bands | Verified for sigma 1, not for sigma 2; sigma is not fitted | same, E |
| The car constant is poorly determined: the car share hardly responds around the calibrated value | Verified; the ceiling explanation was not supported | same, D |
| Without taste variation bike and ride are near-perfect substitutes, so their constants are a statistical fit, not behaviour | Verified | [first calibration](experiments/2026-12-14-asc-calibration.md) |

### The best run so far

Run `g-s1202-s3001` (10%, one seed, no taste variation, constants from factor 0.016), judged by the fixed rules of
`wroclaw-calib report`:

| Question | Verdict |
|---|---|
| Mode shares | OK, every mode within tolerance |
| Car volumes at count points | **Do not use.** Too low at Ring 3 (the held-out area) and at the cordon, both outside the accepted band of 0.8–1.25 |
| Hourly profile of cars | **Caution** for departure times against the survey. At the count points far too few cars between the two peaks |
| Car demand for SUMO | **Do not use**, because of the counts |

How far to trust these verdicts: count points are matched to links automatically and nobody has checked the matches;
each point was counted on one day only; the limits for departure times are our convention.

Why volumes are too low: **unknown**. Hypotheses: traffic that the plans lack (through traffic, business
trips, and residents leaving the city: no resident trip in the current plans touches an `outside` activity), survey
under-reporting of midday trips, routes that avoid the counted roads, and wrong matches.

## Where numbers come from

| Source | What |
|---|---|
| **matsim-berlin v7.1.1** (compared with the tag on 2026-12-28) | travel utilities and distance costs; starting constants `run_config` (1% config) and `berlin_initial` (`calibrate.py`); the idea of annealing innovation from 0.45 to 0.01 |
| **Not taken from Berlin**, so its constants do not fit our model and serve only as a start | daily costs, `performing`, income dependence, its taste variation and random error; `marginalUtilityOfMoney` is the MATSim default |
| **Author of the synthetic population** | plans, households, network; teleport speeds, storage capacity and strategy weights in the config |
| **Ours** | step rule, tolerance min(1 pp, 10% of target), annealing shape 0.1 (Berlin: 0.01), `brainExpBeta` 0.5, sigma, verdict rules |
| **KBR 2024** | mode-share targets (microdata), traffic counts (annex 3.3) |

According to the code headers no Berlin code was copied, only numbers and patterns. MATSim here is 2025.0-PR3653,
older than Berlin's 2026.0-PR3947, so newer Berlin code may need an upgrade first.

## Open questions and risks

- **Plans and network are not final.** No date is known for final versions.
- **Traffic from outside** covers only survey respondents from the surroundings. It has not been calibrated to the
  cordon counts, and these visitors cannot change mode.
- **Passengers (`ride`) put no car on the road**, so SUMO needs an explicit rule for them. The same holds for pt vehicles.
- **Outputs exist on one computer.** Constants, targets and the 623 runs of 2026-12-22 are not backed up by this repository.
- **No CI and no independent review.** Tests run only when someone starts them.
- **Licences.** KBR states none. The repository has no licence file, and what GPL v2 of matsim-berlin means for us has
  not been settled with the supervisor.
- **Mode definitions** (scooter counts as bike, taxi as ride, motorcycle and van as car) are working choices, not
  confirmed by the team.
- **Format of the export to SUMO** is undefined.

## Next steps, in order

Proposed order, not yet agreed by the team.

1. **Explain the missing car traffic.** Check the matches at Ring 3 and the cordon by hand, then see how much of the gap
   is demand that the plans lack. The answer decides what to ask for in the final plans.
2. **Get final plans and the final network**, including residents' trips out of the city and a decision on through traffic.
3. **Make pt and ride times realistic** (access, waiting, speed, or pt from the timetable). This moves the constants, so it
   comes before the next calibration.
4. **Fix the calibration settings:** confirm factor 0.016 with more chains and seeds at 10%; choose sigma.
5. **Recalibrate, then judge at 10%** on several seeds with `evaluate`, `validate` and `report`.
6. **Export to SUMO** once the car-demand verdict is at least "Caution". The link mapping and the format can be designed
   earlier, in parallel.

## Keeping this file current

- A PR that changes a decision, a finding, what exists, a risk or the next steps edits this file **in the same PR** and
  updates the date at the top. Other PRs leave it alone.
- Describe the present. Replace what is out of date; git keeps the history.
- One row or bullet per fact, with a link to the evidence. Methods and results belong in `experiments/`.
- Raise a finding to "Verified" only with a link to the check. State its scope (sample, seeds, plans).
- No figures derived from KBR microdata or from the run reports. If unsure, leave the number out and ask.
- If it grows past about 170 lines, shorten it.
