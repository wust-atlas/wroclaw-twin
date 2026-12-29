# Does the population base explain the peak conflict? (2026-12-29)

Status: **criteria written before the runs; fresh-seed runs not read yet.** This is a scenario and not a new default.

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
