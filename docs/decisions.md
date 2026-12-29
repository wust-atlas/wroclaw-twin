# Decisions

Choices that will have to be defended before the supervisor or a reviewer. Decisions inside the MATSim part are in the
[project brief](matsim.md#decisions).

Add an entry in the PR that makes the decision; new numbers continue from D14. Fields: date, status,
decision, rationale, alternatives. Do not delete old entries: mark them SUPERSEDED.

Status values: DECIDED, PROPOSED, OPEN, PROVISIONAL, and SUPERSEDED (the decision is kept as history; the entry names the decision that replaces it).

Entries superseded on 2026-11-12 were condensed. D1-D13 were written on a branch that is not on `main`: branches, reports, scripts and data files they name are not in this repository.

## D1: Signalised pedestrian crossings in the model
- Status: OPEN
- Question: are `highway=crossing` + `crossing=traffic_signals` nodes signals in the SUMO model?
- Context: pedestrians are out of the model; 2012 such nodes exist in RING 1–3.
- Options: (a) exclude them, (b) keep them as signals.
- Decision / date / who: -

## D2: RING 1 polygon definition

- **Date:** 2026-10-25
- **Status:** DECIDED (the polygon is kept; its cleaning purpose is SUPERSEDED by D13)
- **Decision:** RING 1 is a coarse hand-digitised polygon enclosing all 23 KBR 2018
  RING 1 counters (r1_01-r1_23) and their junctions. It was the working area of the
  OSM cleaning split into 11 zones (dropped, see D13).
- **Rule:** boundary drawn just outside the counters; counter junctions fully
  inside; minor side streets near the boundary may be cut (139 junction clusters
  lie within 30 m of the boundary and were reviewed manually); the boundary does
  not follow the moat, railway or river closely (23 straight segments).
- **Margin:** minimum ~55 m (r1_19), then r1_20 ~71 m and r1_11 ~85 m; 18 of 23
  counters are more than 150 m from the boundary. Area ~7.1 km2. ~1.51 times bigger
  than the polygon connecting all the KBR points. 6% of points are >300m far from the KBR.
- **Verification:** Select by Location (KBR points `Kordon = 'R1'` within `ring1`)
  returns 23/23.
- **Files:** `data/derived/ring_polygons.gpkg` (layer `ring1`, EPSG:2177),
  `data/derived/ring1.geojson` (EPSG:4326, for sharing), `qgis/ring1.qgz`.
- **Not decided here:** the junction membership rule (see D3).

## D3: Junction membership rule for the RING 1 / RING 2 split

- **Date:** 2026-10-25
- **Status:** DECIDED (the membership rule); the freeze point is SUPERSEDED by D13
- **Decision:** a junction cluster belongs to RING 1 iff its centroid lies inside the RING 1 polygon (D2). A road segment between junction clusters belongs to RING 1 iff at least one of its end clusters does. Everything else is handled in the RING 2 stage.
- **Rationale:** junction clusters are atomic; the polygon is a selector and need not follow streets; segments with one end outside ("boundary stubs") give a natural one-segment overlap at the seam.
- **Alternatives:** any member node inside (larger area, ambiguous); all member nodes inside (large junctions on the boundary fall out).
- **Checks:** all 23 counter junctions are inside; sensitivity of cluster counts to the three rules reported in `reports/02_ring1_membership.md`.
- **Polygon freeze point (SUPERSEDED by D13):** was "before OSM cleaning starts (zones get owners)". Cleaning is dropped, so there is no freeze point for this reason.

## D4: Validation tiers (work depth per road segment)

- **Date:** 2026-10-25
- **Status:** SUPERSEDED by D13 (validation tiers were the depth of manual cleaning)
- **Decision (historical):** use the `tier_tag` variant. Tram tracks are a separate category measured in km, not part of tier A.
- **Tiers (historical):** A = full validation (secondary and above, links, cycleway); B = basic validation (residential, living_street, unclassified, and through service/path edges not tagged driveway, parking_aisle, alley or emergency_access); C = imported without edge-by-edge validation, checked by sampling (tagged driveways and parking aisles, dead-end spurs, track, footway, pedestrian).
- **RING 1 km (`tier_tag`):** A 119.4 (of which tram 43.3), B 85.3, C 86.5.
- **Rejected:** `tier` (B 127.6 km, of which 50.9% service-through including 32.7 km of driveways); `tier_topo` (barely differs from `tier`: 2003 of 7767 C-base components have two or more attachments and hold 76% of C-base km).
- **Known gap (historical):** 22.85 km of untagged `service` edges stay in tier B.

## D6: Pilot zones (frozen)

- **Date:** 2026-10-25
- **Status:** SUPERSEDED by D13 (the pilot is closed)
- **Decision (historical):** v0.2 zones 3 and 4 were frozen and assigned to the two pilot raters (one each).
- **Rationale (historical):** neighbours with a shared seam (21 edges, 1.14 km); together 3 of the 14 large sites, 16 of 76 sites with a tram crossing, and enough edges in every stratum (361 A, 167 B-core, 206 B-service, 416 C, 81 tram ways).
- **Known (historical):** zone 3 is the heaviest zone (2219 S0 minutes, 112% of the mean), zone 4 the third (108%); weights are guesses. Zone 3 owns 7 bridge groups and 4 islands.

## D7: RING 1 zone partition v0.2

- **Date:** 2026-10-25
- **Status:** SUPERSEDED by D13 (the split existed only for manual cleaning). The partition work is kept on `banacchini/sumo-setup`.
- **Decision (historical):** RING 1 is split into 11 zones built from street blocks, with the Odra as a barrier. A bridge group has exactly one owner and its strip never reaches the other bank. Zones 8 + 3 across the two banks (the smaller bank holds zones 1, 2, 11).
- **Rationale (historical):** v0 zones had tongues, crossed the Odra and cut through large junctions.
- **Balance (historical):** max/mean 1.094 on faces, 1.116 after ownership.
- **Cost (historical):** seam edges grew from 101 (9.4 km) to 252 (16.7 km).

## D8: Ownership of OSM objects

- **Date:** 2026-10-25
- **Status:** SUPERSEDED by D13 (ownership existed only to split manual cleaning)
- **Decision (historical):** every OSM object inside RING 1 had exactly one owner zone, with the rules for way, node, relation and seam edge as in the partition work.
- **Checked (historical):** 223 spanning ways (1.3%) and 614 shared nodes across all zones; for the pilot pair 22 ways and 66 nodes.

## D9: JOSM runs offline on a frozen snapshot

- **Date:** 2026-10-28
- **Status:** SUPERSEDED by D13 (JOSM was used only for manual cleaning)
- **Decision (historical):** cleaners started JOSM with `--offline=osm_api` and never used File > Update data or Download. A saved file with server metadata, invisible objects, versions different from the base, or positive-id objects absent from the base was rejected, not repaired.
- **Evidence (historical):** an accidental Update data in the zone 4 test added 6 upstream deletions (26-27 Oct, after the 23 Oct snapshot) and server metadata to over 10,000 objects.

## D10: netconvert import configuration

- **Date:** 2026-10-28
- **Status:** OPEN
- **Question:** which type map and options for the model network (urban speed defaults, bicycle import, removal of pedestrian edges).
- **New evidence (report 09):** a tertiary way with only `maxspeed:type=PL:urban` gets 22.22 m/s (80 km/h) in the default import; ways with a numeric `maxspeed` get that value.
- **Consequence:** a numeric `maxspeed` still changes the import result for the SUMO network. The cleaning check built on it (counting defects per zone) is SUPERSEDED by D13.
- **New evidence (2026-12-29):** `network-fix --osm-out` writes `maxspeed` on tertiary ways without one (50, or what the tags imply). Primary and secondary ways without it still get 100 km/h; adding the urban type map
  sets 50 on 151 edges and keeps all edge ids. Proposed recipe: [`sumo-network-handover.md`](sumo-network-handover.md).
- **Next:** the owner of the SUMO network accepts or changes the recipe.

## D11: Sources for imagery

- **Date:** 2026-11-01
- **Status:** PROVISIONAL (to be confirmed with the supervisor); scope changed by D13
- **Decision:** imagery is used only to check the state on the ground; no data is copied from Google products. Imagery from polska.geoportal2.pl (GEOBID) may be used for viewing. Its terms present the content as informational, compiled from several providers, and say nothing about reuse. Nothing derived from imagery is published or contributed to OpenStreetMap until the provider and licence of every layer used are known.
- **Scope (D13):** the rule now applies to the planned pipeline that detects traffic signals and speed-reducing features from imagery and city data, not to manual edits of OSM.
- **Addition (2026-12-29):** the project owner had lane counts checked on the orthophoto of the national geoportal (WMS `HighResolution`, `mapy.geoportal.gov.pl`; provider GUGiK, PZGiK resource; the service states no restrictions
  on public access and refers to the terms of the portal). What was seen is recorded as text in `calibration/configs/network_lanes.yaml`. No image is stored and nothing goes to OpenStreetMap. The terms have not been reviewed with the supervisor.
- **Next:** check which layers of Geoportal2 would be used and who provides them; check the licence of the providers (for example the national geodetic authority and the city); decide with the supervisor.

## D12: MATSim area and SUMO boundary

- **Date:** 2026-11-12
- **Status:** DECIDED
- **Decision:** the MATSim area is the whole city of Wrocław. The SUMO model boundary is RING 2.
- **Consequence:** the RING 2 polygon has to be digitised (`data/derived/ring_polygons.gpkg` currently contains only layer `ring1`). The RING 3 polygon is not required by this decision.
- **Open:** the source of the city boundary for the MATSim area. The OSM extract filter drops administrative boundaries (see `docs/SETUP.md`), so the boundary must come from another source. Not decided.

## D13: Manual OSM cleaning dropped; signals and speed-reducing features from imagery

- **Date:** 2026-11-12
- **Status:** DECIDED
- **Decision:** manual cleaning of OSM is dropped and the timing pilot is closed. The only OSM content we need is traffic signals and real speed-reducing features (stop signs, speed bumps). They will be detected later from oblique imagery of Wrocław and city data, then overlaid on OSM. That pipeline is not started.
- **Supersedes:** D4, D6, D7, D8 and D9 in full; the cleaning parts of D2 and D3; the cleaning parts of D10 and D11 (see the status line of each).
- **Where the cleaning work is:** the pilot, the zone partition, and the ownership and JOSM scripts are on `banacchini/sumo-setup`. A new cleaning effort, if any, starts from that branch.

## D14: Provisional RING 2 boundary

- **Date:** 2026-12-29
- **Status:** PROVISIONAL (until the RING 2 polygon required by D12 is digitised and accepted by the owner of the SUMO network)
- **Decision:** for the first demand export RING 2 is the convex hull of the KBR 2024 count points of Ring 2, moved outwards by 200 m. A link belongs to it if at least one of its end nodes lies inside, the rule of D3 for segments.
- **Rationale:** it can be made again with one command (`wroclaw-calib ring2`), encloses all count points of Ring 1 and Ring 2, and gives entry and exit links that reach one segment out.
- **Not claimed:** it does not follow streets, the river or the railway, and nobody has checked its junctions. Some trips leave it and come back.
- **Alternatives:** a concave hull (cuts deep between distant points); a hand-drawn polygon like RING 1 (better, needs the network owner).
- **To replace it:** put one polygon in lon/lat into a GeoJSON file and set `sumo_export.boundary` in `calibration/configs/calibration.yaml`, or pass `--boundary`. The file stays out of git, because it is computed from KBR data.
