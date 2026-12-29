# Capacities and lane counts of the network (2026-12-29)

Status: **criteria written before the runs**, results at the end when they exist.

No figure derived from the KBR counts, drives or microdata is in this file. They are in `runs/network-capacity-2026-12-29/` on the
machine that made the runs. OSM data: © OpenStreetMap contributors, ODbL.

## Why

MATSim and SUMO will share one base network. Before anything is calibrated again, wrong capacities and lane counts have to go,
otherwise the constants and the background cars absorb them.

## Audit, before any run

Every link was traced over the OSM ways between its end nodes (extract of 2026-10-23). A path exists for 99.8% of the links.

| Kind of error | Finding |
|---|---|
| **Capacity rule (conversion)** | The main one. Every link has 900 veh/h per lane up to 50 km/h and 1800 above, whatever the road class or the junction. So a street loses half of its capacity where the limit changes, a lane between two junctions carries no more than a signal approach, and a tertiary street without a `maxspeed` tag (default 80 km/h) gets 1800 |
| Missing `lanes` tag | Few on main roads, but heavy in effect: one carriageway of al. Kromera and Krzywoustego has no tag, so it became one lane between stretches of two |
| Bus lanes | Counted as car lanes: about 200 links |
| Lanes against the tags | Agree on 99% of the tagged links of main roads. Most of the rest are lanes that `netconvert` guessed at ramps |
| Real narrowings | Most drops of capacity straight ahead with fewer lanes are the end of a widened junction approach. Correct |

## The fix

1. **Patch file** `calibration/configs/network_lanes.yaml`: lanes per OSM way and direction, each with evidence from the map. It is
   applied to the MATSim network and, as `lanes` tags, to the OSM file from which SUMO is built.
2. **Rule for bus lanes:** lanes tagged for buses only are not car lanes. MATSim only; for SUMO the option `--osm.lane-access`
   of `netconvert` closes them, and without it cars use them.
3. **Rule for capacity per lane** (MATSim only; SUMO has signals and right of way). The two existing values stay, the criterion changes from the speed limit to the junction:
   - 1800 on motorways, primary, secondary and tertiary roads and their links, where nothing interrupts the traffic at the end of the link.
     About the saturation flow of a lane (the base value of the HCM is 1900) and the capacity of one direction of a two-lane road (1700).
   - 900, half of it, about a half of green: where the link ends at a traffic signal or a signalled crossing, at `stop` or `give_way`, at the entry of a
     roundabout, or at a crossing with a road of a higher or the same class without known control.
   - 900 on all lower classes.

The counts were not used to set any value. Speeds do not change here. That tertiary streets without a tag are driven at 80 km/h is a separate error, reported and not fixed.

## Runs

10%, seeds 7001-7003, constants and centre charge of the final configuration of [car volumes](2026-12-28-car-volumes.md), measured speeds as there.
Three networks: **A** as before, **B** patch and bus lanes, **C** B and the capacity rule. Each without background and with `bg5`, the background of that configuration.
`bg5` was fitted on A and is not fitted again.

## Criteria

*Saturated*: at least 95% of capacity in an hour. *Delay*: car hours above free flow. Means over the seeds. C is judged against A; B shows how much is due to lanes alone.

- **C1, bottlenecks go:** saturated link-hours and total delay both fall by at least a quarter, with and without background.
- **C2, no new ones:** no link whose capacity was lowered is among the 20 links with the most delay in C.
- **C3, no gridlock:** fewer than 1% of car trips have not arrived.
- **C4, midday:** with background each calibration area stays within 0.8-1.25 in the hours 10-13.
- **C5, shares:** every mode within min(1 pp, 10% of target). A failure means that the constants must be recalibrated, not that the network is wrong.
- **Ring 1 peak (6, 7, 15, 16):** *affected* in an hour if the ratio changes by at least 0.05 with the same sign on every seed, and otherwise not.

The network is chosen on evidence from the map. **Agreement with counts does not decide**: a wrong bottleneck can hide too much demand, so the
ratio at the peaks may get worse with a better network. If C2 or C3 fails, the capacity rule is not proposed as the default. Speeds against the drives, GEH and all area-hours are
reported without a criterion. Ring 3 is reported and was not used to choose links. Nothing is tuned after the first run.

## Results (18 runs, seeds 7001-7003)

Verdicts only: simulated volumes and their ratios to counts stay in the local report.

| Criterion | Verdict for C against A |
|---|---|
| C1 bottlenecks go | **Met** by a wide margin, with and without background |
| C2 no new ones | **Not met.** Lowered links are among the 20 with the most delay: with background ul. Lotnicza (186973313, 186973312, 188148321, primary, 60 km/h, signals), without it two more |
| C3 no gridlock | **Met**: every car trip arrived |
| C4 midday | **Met** |
| C5 shares | **Met** with background. **Not met** without it: car is just above its tolerance |
| Ring 1 peak | **Affected**, the ratio goes **up**: with background in all four hours, without it at 6:00, 7:00 and 15:00 |

- **The capacity rule is not proposed as the default**, as set in advance. It is behind `--capacity-rule`, off unless given. The defect it aims at is real: capacity follows
  the speed limit. It also moves the queue to the next weak place, for example ul. Strachocińska and al. Kaczorowskiego, where priority is a guess or a single tag.
- **Lanes alone (B)** remove the queues on al. Kromera and most of them on ul. Krzywoustego, lower the total delay a little and leave the number of saturated link-hours, the
  shares and the Ring 1 peak practically as they were. One bus lane creates a new
  bottleneck: way 30999141 (51.1086, 17.0502) gets one lane for cars as tagged and is then among the three links with the most delay, so its tags need a check. B is what `network-fix` does by default.
- **The old network held cars back.** Without the wrong bottlenecks more cars reach the centre at the peaks, so the peak excess on Ring 1 is not caused by them; they hid a part of it.
- Speeds against the drives hardly change in the median. Between 2.5 and 5 km from the centre the afternoon becomes too fast with the rule. GEH gets slightly worse with it.
- **Limits:** the patch rests on neighbouring OSM ways and nobody has checked it on the ground or on an orthophoto. The background was fitted on A. Constants were not recalibrated.
- **Still open:** the control of junctions with the most delay in C, and the default of 80 km/h on tertiary streets without `maxspeed` (about 190 km).

## Second round: the network for calibration

Status: **done; F meets the criteria and is the calibration default**, with one speed limit left open. The criteria were written before the runs.

The fixed network, **F**, is made from the base network in this order: `network-fix` (lanes, bus lanes, limits), then `network` (measured speeds). The capacity rule stays off.
Changes against B:

- **Lanes checked on the orthophoto.** Every entry of the patch file says what was seen. The file also lists what was checked and needs no change, and what the image does not settle.
- **Bus lanes only where the lane is known.** 170 of the 179 links with bus lanes had tags for each lane, and the busiest of them agree with the orthophoto. The other nine had only a
  number (`lanes:bus=1`), which does not say whether `lanes` counts the bus lane. Such a number closes nothing now. Six of these ways were settled on the image and stand in the patch file; three
  were not.
  Way 30999141 has two lanes for cars again.
- **Tertiary streets without a limit** get 50 km/h, or what their tags imply (`PL:rural` 90). It was 80, the default of `netconvert`. 840 links, 185 km. Their capacity follows the limit,
  as everywhere in this network: 900 per lane instead of 1800. Most of these streets lie more than 12 km from the centre, where some are rural roads on which 90 is legal.
- **Measured speeds rebuilt.** The factors did not change: they are medians, and the limit changed in very few of the measured sections. The streets with a new limit are scaled now; at 80 km/h they were left out.

### Runs

10%, fresh seeds 8001-8003, constants and centre charge as above, not recalibrated. **A**: the current calibration network. **F**: the fixed one. Each without background and with `bg5`, which is not fitted again.
Counts are compared with the corrected matches for both networks.

### Criteria

F becomes the calibration default if all four hold.

- **S1, no gridlock:** fewer than 1% of car trips have not arrived, on every seed, with and without background.
- **S2, shares:** no mode moves by more than 1 pp against A. A share outside its tolerance is reported: it calls for new constants, not for the old network.
- **S3, volumes by area and hour:** with background each calibration area stays within 0.8-1.25 in the hours 10-13. No area-hour from 6 to 20 changes by more than 0.10 against A without an explanation from the map.
- **S4, no false bottleneck:** a changed link among the 20 with the most delay is looked at on the map. If its lanes or limit turn out wrong, F fails.

Agreement with counts at the peaks does not decide, as before. Ring 3 is reported only.

### Results

| Criterion | Verdict |
|---|---|
| S1, no gridlock | **Met.** On all twelve runs every car trip arrived; no vehicle was stuck or removed |
| S2, shares | **Met.** Every mode is also within its tolerance on every seed, on both networks |
| S3, volumes by area and hour | **Met**, with and without background. No area-hour needed an explanation |
| S4, no false bottleneck | **Not failed, one limit open.** Three changed links are among the 20 with the most delay. The orthophoto confirms the lanes of all three |

The three links of S4: 1284838796 (Krzywoustego, 2 lanes) and 553134953 (Buforowa, 1 lane and a bus lane) are right. 126668204 (near Ramiszów, outside the city) has the right lanes, but no `maxspeed`
and no sign in OSM. It gets 50 km/h by the rule for tertiary streets. If its part through the fields is outside the built-up area, 90 is legal, and its capacity here is too low as well. It is a bottleneck in
the morning only since this change, so the limit should be checked on site.

What this does not say: the constants and the background still come from network A. They pass here, but they were not calibrated on F and have to be redone with the final inputs. The runs do not show that F
agrees better with the counts, and were not meant to: F is the default because its lanes and limits are better supported by the map.
