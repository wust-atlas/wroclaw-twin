# Car volumes against the KBR 2024 counts: where the gap comes from and how far it can be closed (2026-12-28)

Status: **finished**. The criteria below were committed before the runs they judge. Later sections say when and why they were added.

Figures derived from the KBR microdata, the KBR drive records, the counts and the run reports are not in this file. They are in
`runs/car-volumes-2026-12-28/` and, for section S, `runs/background-structure-2026-12-28/` on the machine that made the runs.

## Why

In the best run so far (`g-s1202-s3001`, 10%) mode shares match KBR but volumes at the count points do not, and
the mismatch changes sign: too many cars in the centre in the morning peak, far too few everywhere between the
peaks. No single factor can repair that. SUMO cannot use the car demand until it is explained.

## Diagnosis before any new run

Done on the existing run and with a static hourly assignment (same network, same trips, 4-6 iterations with a BPR curve).
A static assignment is good for ranking causes and not for final volumes.

| Candidate | Test | Finding |
|---|---|---|
| Wrong matches | ratios without doubtful matches; links used twice; counted flow against link capacity | small. A few matches are wrong (one-way streets, capacity far below the count), without a common direction |
| Hours rebuilt from routes | compare with the hourly link volumes that MATSim writes itself | small between the peaks and in most areas, larger around the morning peak at the cordon, where cars queue. Since then MATSim's own volumes are used whenever a run wrote them; `report` still rebuilds the hours |
| Network speeds | measured drives from KBR annex 3.11 against the speed in the network on the same sections | **large in the centre.** The network lets cars drive at the speed limit everywhere. Measured daytime speeds fall far below the limit in the centre and are close to it at the edge of the city |
| Routes through the centre | origin and destination of the cars on the Ring 1 count links | more than half of the morning traffic there neither starts nor ends in the centre |
| Car trips to the centre | destination zones of residents' car trips, model against microdata | too many car trips end in the centre; trips by public transport do not. The model has no reason not to park there |
| Trip lengths | mean straight-line distance per hour, model against microdata | midday car trips are too short, and all trips are somewhat too short. Survey lengths would still leave most of the midday gap |
| Demand missing from the plans | assign the car trips of the survey itself instead of the plans | **the main cause between the peaks.** The survey has as few midday car trips as the plans, so even a perfect copy of the survey would miss most of the counted midday traffic |

## Changes, in the order in which they are tested

1. **N, network speeds.** `wroclaw-calib network` writes a copy of the network in which streets with a limit up to 70 km/h
   get the limit times a factor that depends on the distance to the centre: up to 2.5 km, 2.5-5 km, further out. The factor is the
   median over the measured sections (weekdays 9:00-14:00) of measured speed / network speed, at most 1. The counts are not used.
2. **P, parking in the centre.** Residents pay a charge for each arrival by car within 1.5 km of the centre, except at home
   (`centreParking`, off by default). The charge is set so that the share of residents' car trips ending in the centre zones
   equals the one in the microdata. The counts are not used.
3. **Constants** recalibrated to the mode shares with the present step rule, on top of N and P.
4. **B, background cars.** Whatever is still missing at the counts is filled by a separate car demand (`backgroundDemand`,
   subpopulation `background`, off by default), made by `wroclaw-calib background`.

### How B is fitted

- It is a **statistical fit to counts**. It does not say who drives or why, and it must not be read as survey-based demand.
- Candidate trips: between cells of a 1 km hexagon grid (weight: number of activities of residents there, decreasing with distance), and between the
  cordon count points and the cells or each other. One agent makes one trip, with a random departure time within its hour.
- Routes and the time to reach each count point come from the link travel times of the previous simulation. The path is the cheapest one by time
  and distance, with the weights of the scoring. (The first fits used time alone, which put cars on longer and faster roads than the simulation did.)
- The trips per pair and hour (5:00-20:59) are scaled to fit the residual (count minus simulated residents and visitors), with a penalty for moving
  away from the starting pattern. Where residents alone exceed the count the residual is negative, and B can only be zero there.
- **Saturated hours:** where counted cars and vans reach 90% of the link capacity, the count is a lower bound. A model value
  above it costs nothing.
- **Ring 3 is not used** in the fit, in the choice of any parameter, or in the decision when to stop.
- 20% of the other count points, drawn once with a fixed seed and stratified by area, are left out to choose the strength of the penalty and the distance decay (two values). The final fit uses all
  calibration points.
- The totals per area and hour count as extra observations with ten times the weight of a single count. Added after the first static fit
  and before any run with B: the penalty pulled every point down a little, so whole areas came out too low. The price is a somewhat
  larger error at the left-out points.
- Count points with a doubtful match are left out of the fit but stay in K2.
- When a run with B is fitted again, the difference between the volumes of B in the simulation and in the fit is added to the
  residual, because simulated cars do not all take the shortest path.

## Criteria

For the final configuration, 10% sample, mean over at least three seeds that were not used in the fit or in the calibration.
"In the band" is model / count within 0.8-1.25, the band already used by `wroclaw-calib report`.

- **K1, shares:** every mode of the residents within min(1 pp, 10% of target).
- **K2, volumes by hour and area:** for each of the four calibration areas (cordon, Ring 1, Ring 2, outside the rings) at least 13 of the 15 hours
  6:00-20:59 are in the band. Four areas, judged one by one.
- **K3, held-out area:** Ring 3 has at least 12 of the 15 hours in the band. Reported whatever it is; nothing is changed because of it.
- **K4, held-out points:** in the static fit, the error at the left-out 20% of points falls against no background at all.
- **K5, no gridlock:** fewer than 1% of car trips have not arrived by the end of the simulated day.
- **K6, stability:** the ratios of K2 differ between seeds by less than 0.05.

Reported without a criterion: the share of directions and hours with GEH below 5, the size of B against residents' car traffic, the
hours in which residents alone exceed the count, mean speeds and distances.

If K2 fails in hours where residents alone already exceed the counts, B cannot repair it. That is then reported as a limit of the
present plans and not tuned away.

## Results

Sample 10%. The final configuration is N + P + recalibrated constants + B. It was chosen on seeds 3001 and 3002 by a rule set before that run (shares within
tolerance on the mean of both) and judged on the fresh seeds 4001-4003.

| Criterion | Met? | |
|---|---|---|
| K1 shares | **yes** | every mode, on each of the three seeds |
| K2 volumes by hour and area | **no, in one area** | cordon, Ring 2 and outside the rings pass. Ring 1 narrowly does not: too many cars in the morning and afternoon peak |
| K3 Ring 3, held out | **yes** | |
| K4 left-out points | **yes** | in every fit |
| K5 no gridlock | **yes** | all car trips arrive |
| K6 stability | **yes** | |

What this means:

- **Between the peaks the gap was missing demand.** Without B the same configuration has the same midday gap as before.
- **The peak excess in the centre was partly ours.** Real speeds and a price for parking reduce it, but not enough. The rest is spread over most Ring 1 points and
  also appears when the survey's own trips are assigned. In the morning residents and visitors alone exceed the band. In the
  afternoon they alone exceed the counts but stay just inside the band, and the few background cars that cross the ring then push it out. B cannot remove cars, so by the rule above this is a
  limit of the present plans and was not tuned away. Two explanations were checked
  afterwards. Departure times in the plans do not cluster on full hours. Simulated morning speeds on the measured sections agree with the drives; in the
  afternoon the model is faster than the drives in the centre, but only a few sections were measured there. **The cause of the morning excess is unknown.**
- **Totals per area agree, single points do much less.** Many directions and hours do not reach GEH below 5. The result supports volumes by area
  and hour, not flows on a given street.
- **B is not a small correction:** it is a large part of all car traffic in the model. Nothing in the survey says who these drivers are. The fit
  also absorbs every other error of the model, for instance trips that residents did not report.
- Agreement at the calibration points is a result of the fit. Independent evidence is K3 and K4 only, and Ring 3 lies between areas that were fitted.
- The charge was fixed by its rule before the last change of the constants. After it the share of car trips to the centre is again slightly above the survey's.

Limits: temporary plans and network, three seeds, one count day per point, matches not checked by hand, no vans or lorries.

### What did not work

- **One slowdown for the whole network** instead of slower streets in the centre hardly moved the excess (static assignment only).
- **A charge chosen by interpolation in one step.** It shifts the car constant, which shifts the trips to the centre back. It took four rounds.
- **Paths by time alone** in the fit: the simulated cars missed the cordon points that the fit had counted on.
- **Weak penalties** fit the used points better and the left-out points far worse, so they were rejected by the left-out points.

## T. Realistic pt and ride times (separate experiment)

Written before its runs; run only after the car volumes are settled, on top of the final configuration, so that the effects do not mix.

`pt` and `ride` are teleported at a fixed speed without access, waiting or egress. `extraTravelTime` (off by default) adds a fixed number
of minutes per trip. The minutes and the speed of each mode come from a weighted least-squares line through the KBR trips of the
residents, reported duration against straight-line distance (trips inside one zone left out). The constants are then recalibrated. Nothing is fitted to the counts,
and the background cars stay as they are.

- **T1:** mean duration of pt and of ride, model / KBR, within 0.8-1.25.
- **T2:** mode shares within tolerance after recalibration.
- **T3:** the share of trips in the wrong distance band rises by no more than 0.05 for any mode.
- **T4:** the volumes still meet whatever K2 met before.

### Results of T

Constants recalibrated on seeds 3001 and 3002 in four rounds and interpolated between the last two. That last step was judged directly on seeds 4001-4003.

| Criterion | Met? | |
|---|---|---|
| T1 durations | **no, narrowly, for ride** | pt is in the band, ride just below it: the durations per kilometre are right, but the model's ride trips are too short |
| T2 shares | **yes** | every mode, on each of the three seeds |
| T3 distance bands | **yes** | the largest rise is for pt |
| T4 volumes | **yes** | the same areas pass and fail as before |

Mean distances of car and pt move further away from KBR. Realistic times make short trips by pt and ride unattractive, and residents then take the car for them.
`extraTravelTime` therefore stays off. The time model itself works and can be used once destinations are right.

## S. A background with a believable structure (separate experiment)

Criteria written before any run with the new background. The diagnosis and static fits below came first.

### What was wrong with the background above (`bg5`)

It changed its nature from hour to hour: almost only through traffic at the peaks, almost none of it between them. Checked on the inputs of that
fit, which the diagnosis reproduces exactly:

- **Hours were fitted independently.** One hour fitted alone gives nearly the same mix as the joint fit.
- **The mix was decided before the main fit**, when the starting number of trips was set per type and hour by non-negative least squares. That
  picks single types and sets the others to zero.
- **At the peaks only through traffic had room.** Residents and visitors already reach the counts inside the city, and trips that avoid it
  are the only ones that still fill the cordon. This is not only the centre: without the Ring 1 points the mix still flips, because Ring 2 and the
  points outside the rings have hardly any gap either.

So the good agreement at the peaks was partly bought with a background nobody would believe.

### Evidence and assumptions

| Question | Evidence in the KBR files | Used as |
|---|---|---|
| Inbound against outbound | cordon counts by direction, 24 h; report of stage III, table 3.7: 49.9% in, 50.1% out | as many background trips in as out over the day |
| How the missing traffic varies over the day | annex 3.3 counts cars and vans by hour. Cars at the outer cordon, mostly drivers the survey does not cover, do not disappear at the peaks and lie mostly between the profiles of vans and cars | the profile of each type lies between vans and cars at the same kind of points |
| Through traffic | none directly: there is no roadside interview. The survey has a few trips of outskirts residents across the city, too few for an estimate by hour | **assumption**: 10% of the cars at the cordon, in every hour. The counts cannot tell: with any share from 0 to 30% the error at the left-out points is practically the same |
| Who the missing drivers are inside the city | none | **assumption**: vans and cars limit the profile here as well |

### Changed fit

- Trips = size (type, hour) x share (pair within its type). The shares do not change over the day.
- Sizes of the other three types: a level per type times a profile between those of vans and cars. A small price on jumps between the two.
- Levels and shares come only from the **anchor hours**, in which residents and visitors are below half of the counted cars in every area. In the
  other hours the profile may go down to its lower limit and no further. (Read the excess at the peaks as the upper end of a range, see the changes below.)
- Ring 3 is not read, as before. Strength and distance decay are chosen on the same left-out points, in the anchor hours.

### Criteria

10% sample, three fresh seeds (5001-5003). The previous version (same constants as in its final configuration, `bg5`) runs on the same seeds.

- **S1, structure:** no type's share of the background trips changes by more than 10 percentage points from one hour to the next, and trips in and out
  differ by less than 5% over the day.
- **S2, shares of residents:** as K1.
- **S3, volumes in the anchor hours:** in each of the four areas at most one anchor hour is outside the band 0.8-1.25.
- **S4, Ring 3 in the anchor hours:** the same. Nothing is changed because of it.
- **S5, left-out points:** in the anchor hours the error is below that without background.
- **S6:** fewer than 1% of car trips have not arrived at the end of the day; ratios differ between seeds by less than 0.05.

Volumes outside the anchor hours are **reported, not judged**: there the comparison measures the plans. Constants may be recalibrated on seeds 3001 and 3002 if
S2 fails there; nothing else is tuned after the first run.

**Recommendation rule:** the new version is preferred if S1 to S6 hold, even where all-day agreement is worse. If S2 or S6 fails, it is not.

### What makes the peak too high: tests

Static, on the executed routes of the residents and visitors, with the new background added. Peaks: hours that are not anchor hours.

- **Timing.** Sum over a window that contains the peak and its shoulders. Moving departures inside the window cannot change that sum. Timing is
  *sufficient* if spreading the departures brings every area into the band in every hour of the window, *impossible as the only cause* if the
  window as a whole is above 1.25.
- **Number.** One factor on all residents' and visitors' trips per window. The number is a *consistent* explanation if one factor
  brings every area, with Ring 3 only as a check, into the band. Separately: plans against the survey, trips by hour.
- **Routes.** Routes move cars between areas and do not remove them. They cannot be the main cause if all areas are above the counts together.
  In addition: cheapest paths with the centre made twice as slow; how far does Ring 1 fall and what do the others gain?

### Changes made after the static fit and before the fresh-seed runs

Decided in a review of the static fit. At that time the new background had also been run on the calibration seeds 3001 and 3002, so those results
were known. No run on a fresh seed had started. Where these points differ from the text above, they replace it.

1. **The peak conflict is a range, not a cautious estimate.** Vans are a small part of the traffic inside the city, while the missing cars are most of it,
   so vans are thin evidence for how the rest behaves in the morning. The missing cars could also be trips that residents did not
   report and that nearly vanish at the peaks.
   - *Lower end:* no background inside the city outside the anchor hours, so residents and visitors alone. Taken from the runs of the previous
     version, whose peak background avoids the inner city.
   - *Upper end:* the background at the lower edge of its profile, as fitted.
   - The plans are called too high only where the lower end is above the band. Where only the upper end is, the answer depends on
     an assumption nobody can check yet.
   - At the cordon the background stays in both ends: it is measured there by direction.
   - The cause tests are run at both ends.
2. **Constants are not recalibrated**, although S2 failed on seeds 3001 and 3002: the car share is too low, because the assumed background slows the
   peak. Recalibrating would build the effect of an assumption into the constants. Two recalibration runs had been started and were stopped
   unfinished; they are not used. S2 is reported as it comes out.
3. **S1 to S6 test the structure, not the use.** S1 holds almost by construction: the profile limits, the price on jumps and the balance of
   trips in and out are part of the fit. Use for SUMO gets a verdict of its own per area and hour, all 15 hours included:
   - *usable as an area total:* the ratio is in the band 0.8-1.25; outside the anchor hours at both ends of the range;
   - *depends on the assumed background:* one end is in the band, or the band lies between the ends;
   - *not usable:* both ends are outside, on the same side.
   - The overall verdict cannot be "ready" while S2 fails, or while any area is not usable at a peak hour. Single streets are not covered.
4. **Through traffic** stays at 10%. Its effect on the volumes of Ring 1 and Ring 2 with 0% and 30% is added (static).

### Results

Ratios and car numbers are in the local run folder. Six runs, seeds 5001-5003 for each version.

| Criterion | New background | Previous (`bg5`), same seeds |
|---|---|---|
| S1 structure | met, almost by construction | not met |
| S2 residents' shares | **not met**: car too low, pt too high, on every seed | met |
| S3 anchor hours | met; 9:00 is too high on Ring 1 and Ring 2 | met |
| S4 Ring 3, anchor hours | met | met |
| S5 left-out points | met in the static fit | - |
| S6 arrivals, spread | **not met, by a hair**: all cars arrive, but one hour on Ring 1 reaches the limit for the spread | met |

Agreement with the counts is worse in the new version: fewer hours in the band on Ring 1, Ring 2 and outside the rings, lower GEH shares everywhere, larger errors at
left-out and fitted points, at the peaks and between them. The cordon and Ring 3 stay in the band in all 15 hours in both.

**Recommendation.** By the rule set in advance the new version is **not accepted**. The better agreement of `bg5` is no reason to return to it: at the
peaks it rests on through traffic that fills gaps. S2 fails because the assumed peak background slows the cars, so the failure depends on
that assumption; without background inside the city at the peaks the shares hold. The new fit is the one to develop, and neither version is ready for use.

**Verdict for SUMO: not ready.** Per area, hours 6 to 20, as area totals:

| Area | Usable | Depends on the assumed background | Not usable |
|---|---|---|---|
| Cordon | all hours; 14:00 at the edge | - | - |
| Ring 1 | 10-13, 19-20 | 8, 14-18 | 6, 7, 9 |
| Ring 2 | 10-13, 19-20 | 6-8, 14-18 | 9 |
| Outside the rings | 9-13, 19-20 | 6-8, 14-18 | - |
| Ring 3 (check) | 6, 7, 9-13, 19-20 | 8, 14-18 | - |

At 9:00 the previous version is in the band, so the excess there probably comes from the assumed morning background.

**Peak conflict.** Certain only for **Ring 1 at 6:00 and 7:00**: there residents and visitors alone exceed the band. In every other area and peak
hour only the upper end does, or neither.

| Cause | Lower end | Upper end |
|---|---|---|
| Timing | not sufficient: spreading departures by up to 90 minutes does not bring Ring 1 into the band | morning: impossible as the only cause, the whole window is above the band in three areas. Afternoon: a spread of 90 minutes would do |
| Number | a moderate cut brings Ring 1 at 6 and 7 into the band without pushing the others out in these hours. Over the whole window no single factor fits all areas | no single factor fits; the areas need very different ones |
| Routes | cannot be ruled out: Ring 2 has some room at 6:00, but too little at 7:00 to take what Ring 1 has too much | cannot be the main cause in the morning, all areas are above the counts together |

So no single cause explains it. At 7:00 the number of trips has to be part of the answer for Ring 1, or their destinations, which were not tested. The plans do not add
these trips: residents' car trips by hour in the plans are close to those of the survey. The survey's expansion is therefore worth checking. The
report of stage III gives a third more trips by residents in 2024 than in 2018 (1,063,650 and 1,397,390, p. 49), with a population raised to an estimate and almost the same car
share, while cars fell on four of the five streets it compares (table 3.12). That is a hint, not proof.

**Through traffic** of 0% or 30% instead of 10% hardly changes Ring 1 and Ring 2 in any hour (static). Only the cordon reacts.

**The cordon at 14:00.** The dip of the static fit has two parts:

- *Artefact:* the fit corrects for the difference between simulated and static volumes, taken from a run with an older background whose mix flipped at 14-15.
  Recomputed from a run with the new background, the correction at 14:00 is about half as large and the dip in the simulation is smaller. To fix: take the
  correction from a run with a background of the same structure. Not done here, because nothing was tuned after the first run.
- *Real:* counted cars leaving the city rise strongly from 13:00 to 14:00, those of residents and visitors only an hour later. A smooth background cannot
  fill this. That the plans start the way home too late is a hypothesis.

### Closing the round (after the results, no new runs)

Decided 2026-12-28:

- Neither `bg5` nor the new background is accepted. The new fit is the one to develop; it is experimental and off by default.
- The peaks stay open, as two named scenarios. **peak-low**: no background inside the city outside the anchor hours, the lower end above.
  **peak-high**: the background at the lower edge of its profile, the upper end. In the report they are called `szczyt-niski` and `szczyt-wysoki`.
  The constants are not recalibrated for either.
- The window for building the SUMO handoff is **10 to 13**, where every area is usable and both scenarios are the same. It holds for area totals, not for single streets, and it does not make the demand ready.

`wroclaw-calib report` now judges the volumes by these rules, per area and hour. With `--low-run` it takes peak-low from a separate run, as here.
Averaged over seeds 5001-5003 it gives the same verdict as the table above in all 75 cells. Without `--low-run` the lower end comes from the same
run, whose residents are slowed down by the background, so it is too low: Ring 1 at 6:00 and 7:00 then reads "depends" and not "not usable".

A lead on the number of trips, found after the results: the growth since 2018 equals the growth of the population the survey is expanded to.
It is described in the [brief](../matsim.md#lead-the-population-behind-the-survey). It is not tested.
