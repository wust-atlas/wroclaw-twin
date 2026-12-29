# Car demand from MATSim to SUMO: contract, format 0.1

Made by `wroclaw-calib sumo-export`. For the owner of the SUMO network and of the link mapping. **Status: draft**, open points at the end.

**What it is:** every car that is inside Ring 2 between 10:00 and 14:00 (hours 10, 11, 12, 13) in one MATSim run, with its route inside the ring.
The files come from KBR data: **they stay out of git and are not published.**

## Files

| File | One row is | Fields |
|---|---|---|
| `manifest.json` | the export | format version, run, network hash, `weight`, window, boundary and its status, counts, check result, file hashes |
| `links.csv` | a MATSim link of the ring | `link_id`; `osm_way_id`, `direction` (along or against the OSM way), `segment` (the `#n`), `ramp`; `role` (inside, entry, exit); nodes; ends in EPSG:2180 and lon/lat; `length_m`, `lanes`, `freespeed_ms` |
| `trips.csv.gz` | a part of a **sampled** car trip | `trip_id`, `part`; `trip_type` (resident, visitor, background); `relation`; `weight`; `entry_link`, `entry_s`, `exit_link`, `exit_s`; `route` (link ids); `leave_s` (when the car leaves each link) |
| `vehicles.csv.gz` | a car of the **full** traffic | `vehicle_id`, `trip_id`, `part`, `copy`, `depart_s`. Route: join `trips` on `trip_id`, `part` |
| `check.csv.gz` | link and hour | cars in the run, in `trips`, in `vehicles`, and as counted by MATSim. A checksum for the mapping, not a target for streets |
| `boundary.geojson` | the ring | polygon in lon/lat; replace it with `--boundary` or `sumo_export.boundary` |

Times are seconds after midnight. `relation`: *inside* starts and ends in the ring, *in* only ends there, *out* only starts there, *through* neither.

## Guarantees (the command stops if the third does not hold)

1. **A link is in the ring if one of its end nodes is in the polygon.** Entry and exit links therefore reach one segment out.
2. **A trip that leaves the ring and returns has several parts**, numbered in order. All parts of a copy move in time together.
3. **Nothing lost or doubled:** per link and hour, `trips` × `weight` equals the cars on the whole routes of the run, entry and exit links included.
4. A car counts on a link when it leaves it. A trip ending in the ring does not leave its last link, and a trip starting there starts at the **end** of its first link.
5. Same run, boundary and settings give the same tables. A new boundary does not change the draw of the copies.

**From 10% to full traffic.** Load `vehicles`, not `trips`, and do not use `sumo --scale`. A sampled car becomes 10 cars on the **same route**, one in each minute of the ten
minutes around its own time. So there are only a tenth as many different routes as cars, a link with few cars gets them in tens, and departure times mean nothing below ten minutes.
Hour totals stay nearly the same. Cars already inside at 10:00 depart before 10:00: start SUMO at the first `depart_s`.

## Link ids: when may link id = edge id?

The MATSim network was written by `netconvert`: the ids and nodes are of its kind, and practically only roads without `service` were imported. The original build, its OSM extract and its options are not known here.
Test on 2026-12-29: a throwaway build from the frozen extract of 2026-10-23, SUMO 1.29 and guessed options, against the links of the ring.

| Links of the ring | Share |
|---|---|
| Same id, ends within 20 m | 77% |
| **Same id, but another piece of road** | **3%** |
| OSM way and direction exist, id differs | 17% |
| OSM way or direction missing | 3% |

- **The same net file: ids can be used directly.** This is the only safe case.
- **Any other build: map, do not copy.** `#n` counts splits, so another extract, version or option moves it without an error. With default options half of the equal ids were other pieces of road.
  Accept an id only if both ends agree, otherwise match on OSM way, direction and geometry. The rest needs a route search between matched links.
- The way id is not enough alone: about a fifth of the test edges cover several OSM ways. Links are straight lines between their ends; `length_m` is the real length.
- **Keep fixed and write down:** the OSM extract (hash), the road filter, the `netconvert` version, all options (`--geometry.remove`, `--junctions.join`, `--ramps.guess`, type maps) and patches.

- **Lanes that OSM lacks** are in [`network_lanes.yaml`](../calibration/configs/network_lanes.yaml), by OSM way and direction. `wroclaw-calib network-fix --osm-out` writes them as tags into the
  OSM file for `netconvert`. Use `--osm.lane-access`: without it cars drive on bus lanes. A changed lane count can move the `#n` of an edge.

## Limits

- **Area totals only.** Single streets do not agree with their counts.
- **10 to 13 only.** The peaks are open, and the demand as a whole is judged *not ready*.
- **Background cars are an experimental fit** without known purpose. The polygon is **provisional** ([D14](decisions.md#d14-provisional-ring-2-boundary)).
- **Take `depart_s` as demand, not `exit_s` and `leave_s` as travel times.** They contain the queues of the MATSim run, some of them long, and the way through a trip is rebuilt from
  its total time, so a car can be in the neighbouring hour. A later part of a trip starts late if the car queued before it. MATSim knows no turn bans: routes contain U-turns and may use turns that SUMO does not have.
- **Not included, open:** passengers (`ride`, no car of their own in MATSim), public transport, bicycles, pedestrians, freight.

## Synthetic example

Made-up streets and cars. A sample of 50%, so `weight` 2: one car through the ring, one that ends in it. A test reads these tables and runs them in SUMO.

`links.csv`

```csv
link_id,osm_way_id,direction,segment,ramp,role,from_node,to_node,from_x,from_y,to_x,to_y,from_lon,from_lat,to_lon,to_lat,length_m,lanes,freespeed_ms
10#0,10,forward,0,,entry,100,101,360000.0,362000.0,360500.0,362000.0,16.9995166,51.1076546,17.0066566,51.1077766,500,1,13.89
10#1,10,forward,1,,inside,101,102,360500.0,362000.0,361000.0,362000.0,17.0066566,51.1077766,17.0137966,51.1078981,500,1,13.89
10#2,10,forward,2,,inside,102,103,361000.0,362000.0,361500.0,362000.0,17.0137966,51.1078981,17.0209366,51.1080193,500,1,13.89
10#3,10,forward,3,,exit,103,104,361500.0,362000.0,362000.0,362000.0,17.0209366,51.1080193,17.0280767,51.1081399,500,1,13.89
-20,20,backward,,,inside,102,105,361000.0,362000.0,361000.0,362400.0,17.0137966,51.1078981,17.0136424,51.111494,400,1,13.89
```

`trips.csv`

```csv
trip_id,part,trip_type,relation,weight,entry_link,entry_s,exit_link,exit_s,route,leave_s
0,1,background,through,2,10#0,37200,10#3,37296,10#0 10#1 10#2 10#3,37224 37248 37272 37296
1,1,resident,in,2,10#0,39900,-20,39990,10#0 10#1 -20,39932 39964 39990
```

`vehicles.csv`

```csv
vehicle_id,trip_id,part,copy,depart_s
0_1_0,0,1,0,37047.3
0_1_1,0,1,1,37473.4
1_1_0,1,1,0,39872.5
1_1_1,1,1,1,40019.9
```

The first vehicle in SUMO, if edge id = link id: `<vehicle id="0_1_0" depart="37047.3"><route edges="10#0 10#1 10#2 10#3"/></vehicle>`

## To agree

1. Same net file, or a mapping? Who keeps the net and its build recipe?
2. The final Ring 2 polygon, and the rule for links on the boundary.
3. Which share of unmapped routes is acceptable, and whether they are rerouted or dropped.
