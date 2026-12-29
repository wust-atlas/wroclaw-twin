# MATSim part of the Wrocław twin: project brief

**State of 2026-12-29.** Start here to learn where the MATSim work stands; details are in the
linked documents. How to keep this file current: [last section](#keeping-this-file-current).

This repository is public. Figures derived from the KBR 2024 microdata (targets, simulated shares, calibrated
constants, comparisons with counts) may not be published, so this file says *whether* a check passed and leaves the
numbers out. They are in the local run reports.

## In short

- MATSim simulates one day of travel for a synthetic population of Wrocław until people's choices settle. We want from
  it the **car demand** for a SUMO model of the inner city, where traffic signals will be controlled.
- The mode constants can be calibrated reliably to the KBR 2024 mode shares on a 1% sample. Constants tuned at 10%
  also hold there, on three fresh seeds.
- **Car volumes per area agree with the KBR 2024 counts between the peaks, not reliably at the peaks.** Most cars counted between the peaks are in neither
  the plans nor the survey, so they are added as **background cars fitted to the counts**. How many of them drive at the peaks is an assumption.
- **The earlier good agreement at the peaks was partly an artefact**: that background (`bg5`) turned into pure through traffic there. The new one has a believable
  structure and a worse fit, and it pushes the car share out of tolerance. Neither is accepted. The new one is developed further, as an experiment.
- **The car demand is not ready for SUMO.** The handoff can be built on the hours **10 to 13**, with area totals only. Single streets still disagree with
  their counts, and trip durations are too short.
- **The population base does not explain the peaks.** The plans give the residents added by the 2024 estimate households and cars that the survey's own household
  table does not have. Cutting the residents to that table lowers the peaks everywhere, but not enough ([below](#lead-the-population-behind-the-survey)).
- **The peak question now waits for ITS data** with detector occupancy (next step 2). Until it arrives there are no more runs, fits or recalibrations to settle the peaks.
- **The network has corrected lanes, bus lanes and limits**, checked on an orthophoto. It passed a 10% check and is the calibration default; the constants still come from the old one.
  The same patch fits the SUMO build ([handover](sumo-network-handover.md)). A rule for the capacities failed a criterion and stays off ([experiment](experiments/2026-12-29-network-capacity.md)).
  None of this explains the peaks: the wrong bottlenecks hid a part of the excess.
- The inputs (plans, network) are temporary. Every calibrated constant is tied to them and will have to be redone.

## Decisions

Only the first of these has an entry in [`decisions.md`](decisions.md). "Stated" means: from the project owner's notes, with no other
record in this repository.

| Decision | Basis |
|---|---|
| MATSim covers the whole city; the SUMO model ends at Ring 2 | decided 2026-11-12, [D12](decisions.md#d12-matsim-area-and-sumo-boundary) |
| MATSim gives demand, SUMO does the traffic and signals. MATSim's queue model has no intersection dynamics fit for signal control | stated |
| Traffic from outside enters as demand at the city boundary; nobody is modelled outside the city | stated; in the plans as subpopulation `external` |
| MATSim and SUMO networks are built separately and their edges mapped to each other | stated 2026-12-07; the mapping does not exist. Open again: with the same net file link id = edge id, with any other build it is not ([test](sumo-demand-contract.md#link-ids-when-may-link-id--edge-id)) |
| The export gives SUMO full traffic: every sampled car becomes 10 on the same route, spread over ten minutes. The Ring 2 polygon is provisional | proposed 2026-12-29; [contract](sumo-demand-contract.md), [D14](decisions.md#d14-provisional-ring-2-boundary) |
| Calibrate to KBR 2024, residents only. Ring 3 counts are held out for validation | [`calibration.yaml`](../calibration/configs/calibration.yaml) |
| No freight; only passenger cars are compared with counts | `calibration.yaml`, `counts.py` |
| Calibration uses the network with corrected lanes and limits (`network-fix`), then measured speeds; the capacity rule stays off | stated 2026-12-29, after the [check](experiments/2026-12-29-network-capacity.md#second-round-the-network-for-calibration) |
| The parking charge in the centre stays off and goes only with the constants calibrated with it | stated 2026-12-28; `calibration.yaml` |
| Demand that the plans lack is a separate subpopulation `background`, fitted to the counts and off by default. It is a statistical fit, not survey-based demand | stated 2026-12-28; [car volumes](experiments/2026-12-28-car-volumes.md) |
| Neither background is accepted. The new fit is the one to develop: experimental, off by default | stated 2026-12-28; [S](experiments/2026-12-28-car-volumes.md) |
| The background at the peaks stays open, as two scenarios: **peak-low** (none inside the city) and **peak-high** (lower edge of the assumed profile). The constants are recalibrated for neither | stated 2026-12-28; same |
| The peak question is on hold until ITS data with detector occupancy arrives: the counts alone cannot settle it, and the population base did not | stated 2026-12-29; [population base](experiments/2026-12-29-population-base.md) |
| The SUMO handoff is built on 10–13, as area totals, not for single streets | stated 2026-12-28; `report.handoff_hours` in `calibration.yaml` |
| Residents choose plans with `ChangeExpBeta` and annealed innovation | [sweep, 2026-12-14](experiments/2026-12-14-anneal-sweep.md) |
| Calibrate with our own step rule, not the per-mode update of matsim-tools | [first calibration](experiments/2026-12-14-asc-calibration.md), [reliability](experiments/2026-12-22-asc-rule-reliability.md) |
| KBR data and anything computed from it stay out of git, except figures published in the report, with their source | [`calibration/README.md`](../calibration/README.md) |

## What exists

| What | Where |
|---|---|
| Building and running a 1% simulation | [`matsim-uruchomienie.md`](matsim-uruchomienie.md) |
| Scenario class, one-thread engine for small samples; off by default: taste variation, parking charge in the centre, background cars, extra time for teleported modes | `src/main/java/` |
| Demo config; calibration config | `config/config_1pct_run.xml`; `config/config_1pct_calib.xml` |
| `wroclaw-calib`: `targets`, `calibrate`, `evaluate`, `validate`, `report` and others; `network` (measured speeds), `volumes` (model against counts), `background` (background cars, experimental), `sumo-export` (car trips inside Ring 2, 10–13) | [`calibration/README.md`](../calibration/README.md) |
| `wroclaw-calib network-fix`: lanes, bus lanes and missing limits, for the network and as tags for `netconvert`; `--capacity-rule` is experimental | [`calibration/README.md`](../calibration/README.md) |
| Format of the demand for SUMO, draft 0.1, with a synthetic example that runs in SUMO | [`sumo-demand-contract.md`](sumo-demand-contract.md) |
| Handover for the SUMO network: patch, `netconvert` options, proposed build recipe | [`sumo-network-handover.md`](sumo-network-handover.md) |
| Experiment protocols and results | [`experiments/`](experiments/) |
| Plans and network (1% and 10%), KBR files, targets, run outputs, calibrated constants | **not in git**: `data/`, `runs/` |

Does not exist: a 10% config in the repository, public transport on the network, the MATSim to SUMO link mapping,
an accepted Ring 2 polygon.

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

### Car volumes (2026-12-28, 10%, three fresh seeds)

All from [the experiment](experiments/2026-12-28-car-volumes.md), with the temporary plans.

| Finding | Status |
|---|---|
| Between the peaks the counted traffic is missing from the plans, and from the KBR survey as well | Verified: the survey's own trips, assigned to the network, leave most of the gap |
| Part of the peak excess in the centre came from streets at the speed limit and free parking | Verified |
| The background `bg5` changed its nature from hour to hour, because hours were fitted independently and only through traffic still had room at the peaks | Verified, reproduced exactly. Its agreement at the peaks is not evidence for the model |
| The new background has a steady mix; in the anchor hours (9–13, 19–20) areas and the held-out Ring 3 meet the criterion | Verified on three fresh seeds. The steady mix holds almost by construction |
| With it the car share is too low and pt too high | Verified on each seed. Depends on the assumed background at the peaks; constants deliberately not recalibrated |
| Residents and visitors alone are too many on Ring 1 at 6:00 and 7:00 | Verified. Elsewhere the excess depends on the assumed background |
| Cause of that excess | **Unknown.** Timing alone does not explain it, nor does an even cut of the residents to the household base ([2026-12-29](experiments/2026-12-29-population-base.md)). Left: the number of trips together with their timing, destinations or place of residence |
| Share of through traffic | **Unknown**: the counts cannot tell. 10% is assumed; Ring 1 and Ring 2 hardly react to it |
| Wrong matches of count points are not the main cause | Supported: ratios hardly change without the suspicious ones. Three were checked on the map: one was wrong and is corrected. The rest are not checked |
| Capacity per lane follows the speed limit, not the junctions, so short links between junctions became bottlenecks | Verified on the network file. A rule by junction removes most of them but makes a few new ones ([2026-12-29](experiments/2026-12-29-network-capacity.md)) |
| Wrong bottlenecks do not cause the excess on Ring 1 at the peaks | Verified on three fresh seeds: without them it grows. Constants not recalibrated |
| Volumes on single streets | **Do not use**: many points are far from their count |

Verdicts of `wroclaw-calib report` for a run with the new background: shares, volumes, durations and car demand for SUMO **Do not use**; departure times and
distances Caution. Volumes are judged per area and hour, so a good sum over the day no longer hides a bad peak. The demand is not ready while one hour in one
area is not usable or the shares miss their tolerance.

### Lead: the population behind the survey

**Tested on 2026-12-29 as a scenario** ([protocol and results](experiments/2026-12-29-population-base.md)), 10%, three fresh seeds: residents cut to 73%, whole
households, background fitted again. By the criteria set in advance the base **does not explain the peak conflict**, in the morning or in the afternoon. It
lowers the error in every area, and only a tie on one criterion separates this from "explains in part". The published figures were checked in the KBR reports.

| | KBR 2018 | KBR 2024 | Growth | Source |
|---|---|---|---|---|
| Trips of residents per day | 1,063,650 | 1,397,390 | 31% | Report II 2024 (stage III), p. 49 |
| Residents aged 6 or more | 635,701 | 838,476 | 32% | stage VI synthesis 2018; Report I 2024, table 3.1 |
| Trips per person | 1.7 | 1.7 | none | Report II 2024, table 2.5 |

- **The growth in trips is the growth of the population base.** Trips per person did not change.
- **The 2024 base is an estimate of the University of Wrocław**: 893,506 residents of all ages at the end of 2022, against 674,079 by GUS, so about 220
  thousand more ([city](https://www.wroclaw.pl/dla-mieszkanca/wroclaw-ma-ponad-893-tysiace-mieszkancow)). It includes people who are not registered.
- **The 2018 base is an estimate too**, from mobile phone data (567,532 by the PESEL register). Part of the growth may be a change of method, not of the city.
- **Weights** use household size, sex and age, by transport zone (Report I, 3.2.3; Report II, 2.3). Car ownership, nationality and registration are not
  mentioned there, although the questionnaire asks for all three.
- **Persons and households have different bases.** Persons are expanded to the estimate. Annex 2.2 expands households to 280.4 thousand with about 222.5 thousand
  cars, close to the 284.6 thousand of GUS with 2.3 persons each (Report II, p. 13), so room for some 655 thousand people.
- **The survey contradicts itself about the added residents.** Its household table has no households or cars for them. Its published trips use the person weights, so
  there they do travel and drive like the respondents.
- **The synthetic population follows the person side**: it has clearly more households and cars than annex 2.2. Which side is right is not known.
- **What the cut does:** too many cars remain on Ring 1 and Ring 2 in the morning even in the prediction made without the peak counts. Ring 1 at 7:00 stays at
  the edge of the band with no background at all. Outside the rings 7:00 becomes usable, 6:00 is at the edge. The refitted background replaces part of the removed cars.
- **What it cannot tell:** counts do not separate fewer residents from residents who drive less. Only an even cut was tested; where the added residents live is not known.
- **Foreigners** are a far smaller share of the respondents (annex 2.2) than of the city in its
  [2022 estimate](https://www.wroclaw.pl/dla-mieszkanca/ilu-ukraincow-zyje-we-wroclawiu-raport), which dates from the first weeks of the war.

## Where numbers come from

| Source | What |
|---|---|
| **matsim-berlin v7.1.1** (compared with the tag on 2026-12-28) | travel utilities and distance costs; starting constants `run_config` (1% config) and `berlin_initial` (`calibrate.py`); the idea of annealing innovation from 0.45 to 0.01 |
| **Not taken from Berlin**, so its constants do not fit our model and serve only as a start | daily costs, `performing`, income dependence, its taste variation and random error; `marginalUtilityOfMoney` is the MATSim default |
| **Author of the synthetic population** | plans, households, network; teleport speeds, storage capacity and strategy weights in the config |
| **Ours** | step rule, tolerance min(1 pp, 10% of target), annealing shape 0.1 (Berlin: 0.01), `brainExpBeta` 0.5, sigma, verdict rules |
| **KBR 2024** | mode-share targets and the level of the parking charge (microdata), traffic counts and the background cars fitted to them (annex 3.3), street speeds (annex 3.11) |

According to the code headers no Berlin code was copied, only numbers and patterns. MATSim here is 2025.0-PR3653,
older than Berlin's 2026.0-PR3947, so newer Berlin code may need an upgrade first.

## Open questions and risks

- **Plans and network are not final.** No date is known for final versions.
- **Lane patch** (`network_lanes.yaml`): the imagery is probably from April 2024, the service does not give a date. The end of the file lists what it does not settle.
- **Speed limits.** Tertiary streets without a tag get 50 km/h; some outside the city may have 90. Primary and secondary links without a tag (about 9 km) still run at 100. Not fixed.
- **Roads closed to cars in OSM** (`access=no` and similar, about 20 km) are open in the MATSim network. Not fixed.
- **Background cars** have no known purpose, cannot change mode and absorb every other error of the model. They are tied to the plans, the network and the
  constants, and must be fitted again after any change of these.
- **The population base** is unresolved, although it is not the cause of the peaks alone, see the [lead](#lead-the-population-behind-the-survey). It affects the size of the background.
- **Traffic from outside** in the plans covers only survey respondents from the surroundings; the rest is background cars. These visitors cannot change mode.
- **Passengers (`ride`) put no car on the road**, so SUMO needs an explicit rule for them. The same holds for pt vehicles.
- **Outputs exist on one computer.** Constants, targets and the 623 runs of 2026-12-22 are not backed up by this repository.
- **No CI and no independent review.** Tests run only when someone starts them.
- **Licences.** KBR states none. The repository has no licence file, and what GPL v2 of matsim-berlin means for us has
  not been settled with the supervisor.
- **Mode definitions** (scooter counts as bike, taxi as ride, motorcycle and van as car) are working choices, not
  confirmed by the team.
- **Format of the export to SUMO** is a draft that the owner of the SUMO network has not agreed yet. It has no `ride`, public transport or bicycles.
- **The build of the MATSim network is unknown**: OSM extract, `netconvert` version and options. A reproducible recipe is [proposed](sumo-network-handover.md#proposed-recipe), not agreed.

## Next steps, in order

Proposed order, not yet agreed by the team.

1. **Ask about the population.** The author of the synthetic population: which totals of persons, households and cars it was fitted to, where the added residents were
   placed, and whose trips and cars they got. The KBR authors: why persons and households have different bases, whether the weights considered car
   ownership, foreigners or unregistered residents, and whether trips can be expanded to the GUS population for comparison.
2. **Get ITS data for 2024 with detector occupancy** to settle the peaks. Occupancy tells a street with little traffic from a jammed one, which
   the counts alone cannot. Then choose between peak-low and peak-high, or replace both, and refit the background (correction taken from a run with
   the new background). Recalibrate the constants only after that.
3. **Finish the SUMO handoff on 10–13.** The export exists. Left: agree the [contract](sumo-demand-contract.md), agree the proposed [build recipe](sumo-network-handover.md) of the network, choose the same net file or a mapping,
   replace the provisional polygon. It needs no answer about the peaks, but nothing from it holds for single streets.
4. **Get final plans and the final network.** Ask for: destinations at realistic
   distances, residents' trips out of the city, midday and business trips, and a decision on through traffic. The last three make the background smaller.
5. **Repeat with the final inputs**: `network-fix` (after a check of what the patch file leaves open), `network`, realistic pt and ride times (`extraTravelTime`, see [T](experiments/2026-12-28-car-volumes.md)), calibration
   (choose sigma first), `background`, then judge at 10% on several fresh seeds. Check the suspicious count points by hand before that, Ring 1 and the cordon first.

## Keeping this file current

- A PR that changes a decision, a finding, what exists, a risk or the next steps edits this file **in the same PR** and
  updates the date at the top. Other PRs leave it alone.
- Describe the present. Replace what is out of date; git keeps the history.
- One row or bullet per fact, with a link to the evidence. Methods and results belong in `experiments/`.
- Raise a finding to "Verified" only with a link to the check. State its scope (sample, seeds, plans).
- No figures derived from KBR microdata or from the run reports. If unsure, leave the number out and ask.
- If it grows past about 170 lines, shorten it.
