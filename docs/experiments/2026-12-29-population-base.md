# Does the population base explain the peak conflict? (2026-12-29)

Status: **finished. The population base does not explain the peak conflict**, by the criteria written before the runs ([results](#results)).
This is a scenario and not a new default.

Figures derived from the KBR microdata, the counts and the runs are not in this file. They are in `runs/population-base-2026-12-29/` on the
machine that made the runs. Continues section S of the [car volumes experiment](2026-12-28-car-volumes.md).

## The lead, checked first

- **Published:** annex 2.2 expands households to 280.4 thousand with 0.794 cars each, about 222.5 thousand cars. GUS has 284.6 thousand households
  of 2.3 persons (Report II, p. 13), so about 655 thousand people. Persons are expanded to the estimate of 893.5 thousand.
- **Confirmed for the stock:** the synthetic population is built on the person base and has clearly more households and cars than annex 2.2.
- **To be corrected:** it does not follow that the survey leaves the added residents without car *trips*. The published trips (1,397,390, Report II, p. 49)
  use the person weights, so the added residents travel like the respondents there too. The plans agree with that side of the survey.
  The survey contradicts itself, and the plans follow one of its two sides.
- So the scenario asks: what if both trips and cars had been expanded to the household base?

## Scenario

- **RED:** residents cut to 655/893.5 = 73.3%, whole households at a time, systematic within household size and number of cars, ordered by zone, one fixed seed.
  Visitors unchanged. Every remaining agent still stands for ten people; network, capacities, charge and constants as in section S.
- **BASE:** the plans as they are.
- The factor comes from published figures only and is not changed after the first run.

## Background: the same method for both

The fit of section S with two differences, for both populations:

1. The correction for simulated against static volumes comes from a run of the same population with a background of the same structure.
2. The anchor hours are fixed to 9-13 and 19-20 for both, although fewer residents could make more hours qualify.

Order: a run with the background of section S (for BASE it exists), a **blind** fit on it, a run with that background, then the final fits. Seed 3001 only. Three variants:

- **blind:** only observations of the anchor hours enter the fit, for levels, pattern and hourly profile. At the peaks the profile is what the smoothness term
  gives between its limits. This is the prediction of the peak hours, made before any fit that uses them. It is not entirely blind: the limits of the
  profile are the city-wide daily shapes of counted cars and vans, and through traffic is 10% of the cars at the cordon in every hour. No area's level at
  a peak hour is used.
- **high:** the full fit, which sees the peak counts (peak-high).
- **low:** the high background without its departures outside the anchor hours. Inside the city only residents and visitors count (peak-low).
  At the cordon the high value is used, as in section S.

## Criteria

10% sample, fresh seeds 6001-6003 for both populations and all variants. Band 0.8-1.25, area totals. *Inner areas*: Ring 1, Ring 2, outside the rings.
Morning: 6-8. Afternoon: 14-18. Error: mean of |model / count - 1| over areas and hours.

For the hypothesis:

- **H1, certain excess:** the low end on Ring 1 at 6:00 and 7:00 is no longer above the band.
- **H2, blind prediction:** RED has at least 7 of the 9 morning cells of the inner areas in the band and at most half of the error of BASE. The afternoon is
  judged separately: 12 of 15 cells and half of the error.
- **H3, after the refit:** the high end has at least 13 of 15 hours in the band in every calibration area, and the anchor hours still meet S3.
- **H4, held out:** Ring 3 is in the band at 6-8 in the blind variant, and the error at the left-out points in the peak hours is below that of BASE.
- **H5, the size of the cut:** static, blind fit repeated for factors from 0.5 to 1. The factors that bring an inner area into the band in the morning
  include 0.73 for each of the three areas.
- **H6, shares:** residents' mode shares within tolerance *before* any recalibration.

Against it:

- **A1:** H1 fails.
- **A2:** the blind error does not fall in one of the inner areas in the morning.
- **A3, too few cars:** blind below 0.8, or both ends below 0.8, in any area and hour where BASE was in the band.
- **A4:** no single factor suits the three inner areas in the morning.
- **A5:** the refit still presses the profile inside the city to its lower limit in the morning, so the counts still ask for fewer cars than a believable background brings.

**Verdict, per part of the day:** *explains* if H1 to H5 hold and none of A1 to A5 does; *explains in part* if H1 holds and the blind error falls in all three
inner areas, but something else fails; otherwise *does not explain*. H6 decides about use for SUMO and not about the hypothesis.

### Added after the preparation runs, before any fresh-seed result was read

On seed 3001 the blind background slowed BASE so much that the car share fell far below the target. Jammed streets let fewer cars pass, so a model with too many
cars can come close to the counts for the wrong reason, and the error of BASE is flattered. Reported next to H2, without a criterion of its own: simulated against
measured speed on the sections of the KBR drives (annex 3.11) at 7-8 and 15-16, and the static ratios, which do not have this effect.

## What this cannot show

- Counts see cars. **Fewer residents and residents who drive less look the same**, so a good result supports "too many car trips of residents", by about this much, and not a population of 655 thousand.
- Any cut lowers the peaks. That alone is no evidence. Evidence is that a factor fixed in advance fits several areas and hours at once.
- Agreement in the anchor hours is no evidence either: the background fills whatever the cut removes.
- The cut is even across the city. Where the added residents live is not known.

## Rules

Ring 3 is never fitted. Nothing is tuned after the first run on a fresh seed. A variant with recalibrated constants is allowed only as a separate, labelled result, after the
shares have been reported. Runs stop by 08:00.

## Results

18 runs: BASE and RED, each blind, high and low, seeds 6001-6003. All cars arrived.

**The peak hours before any fit that uses them (blind).** RED is closer to the counts than BASE in all three inner areas and at the left-out points, but the
gain is small. In the morning only the points outside the rings come into the band; Ring 1 and Ring 2 stay above it from 6 to 8. In the afternoon as many
hours are in the band as in BASE. The static ratios, which congestion cannot flatter, lead to the same
conclusion. The speed comparison shows only small differences and rests on few sections in the centre.

| Criterion | Result |
|---|---|
| H1 certain excess on Ring 1 | **not met, by a hair**: 6:00 comes into the band, 7:00 ends at its upper limit, with seeds on both sides |
| H2 blind prediction | **not met**, morning and afternoon, by a wide margin |
| H3 after the refit | **not met**: Ring 1 and Ring 2 have too few hours in the band; the anchor hours hold |
| H4 held out | met, but Ring 3 is in the band in BASE too |
| H5 size of the cut | **not met** (static): no factor from 0.5 to 1 brings Ring 1 or Ring 2 into the band in the morning |
| H6 shares before recalibration | not met with the background at the peaks (car too low, pt too high, less so than in BASE); met without it |
| A1, A4, A5 against | **hold**: A1 follows from H1, A4 from H5; the refit still puts the profile inside the city at its lower limit at 7:00 |
| A2, A3 against | do not hold |

**Verdict: does not explain, morning and afternoon.** H1 only separates this from "explains in part"; "explains" is ruled out by H2, H3 and H5 as well.

*Added after the results were read; it does not change the verdict:* three other random draws of the households, low end, one seed each. Ring 1 at 7:00 stays at the
upper limit of the band, two draws just inside and one just above. So H1 is a tie, not a clear failure. Had it been met, the verdict for both parts of the day would be
"explains in part". The low end outside the rings at 6:00 also lies on the edge, just below the band in all three draws.

**Does a background with a believable daily profile now fit the peaks?** Not in the morning on Ring 1 and Ring 2. In the afternoon the refit
comes close, except on Ring 1 at 15 and 16, but it presses the profile to its lower limit from 14 to 17, and the blind prediction for 15 to 17 is too high on Ring 1 and Ring 2.

**SUMO verdict**, area totals, between the low and the high end. Changes against BASE on the same seeds are in the last column. Single streets are not covered, and the overall
verdict stays *not ready*.

| Area | Usable | Depends on the assumed background | Not usable | Change |
|---|---|---|---|---|
| Cordon | all hours | - | - | none |
| Ring 1 | 9-13, 19-20; 9 at the edge | 6, 8, 14-18 | 7, at the edge | 6 and 9 better |
| Ring 2 | 9-13, 19 | 6-8, 14-18 | 20 | none |
| Outside the rings | 6, 7, 9-13, 19; 6 at the edge | 8, 14-18 | 20 | 6 and 7 better, 16 worse |
| Ring 3 (check) | 7, 9-13, 19-20 | 6, 8, 14-18 | - | 6 worse |

At 20:00 Ring 2 and the points outside the rings are too low in both populations.

**Reading.** Fewer car trips of residents lower the peaks in every area, so too many trips can be a part of the cause. It is not enough. The background
fitted between the peaks grows and replaces more than half of the removed cars there inside the city, and a smaller part of them in the morning. Even without any
background Ring 1 only just reaches the band at 7:00. Less congestion probably also lets more of the remaining cars through. What is left concerns when and where the trips go, or an uneven excess of trips, which an even cut cannot show.

**No recalibrated variant was run.** The shares hold at the low end and miss at the high end, so new constants would depend on the assumed background. A higher car share could not
lower the morning either.
