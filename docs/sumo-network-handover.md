# SUMO network: lane patch and build recipe (handover)

State of 2026-12-29, for the owner of the SUMO network. **The patch is ready to use. The build recipe is a proposal**: you own the network and decide.

## What you get

- [`network_lanes.yaml`](../calibration/configs/network_lanes.yaml): lanes per OSM way and direction where OSM has none or the wrong ones, each with its evidence and what the orthophoto
  shows. It ends with a list of what was checked and is right, and what the image does not settle.
- `wroclaw-calib network-fix --osm … --osm-out …`: copies the OSM file and writes the patch into it as tags, plus a `maxspeed` on tertiary streets that have none (50, or what their tags imply).
  870 ways change, nothing else. It stops if OSM no longer matches an entry.
- MATSim gets the same lanes and limits from the same patch.

## Options that matter

| Topic | Why |
|---|---|
| `--osm.lane-access` | Without it cars drive on bus lanes |
| Per-lane tags | `netconvert` reads `bus:lanes` and `vehicle:lanes`, but not `motor_vehicle:lanes`. For a bare `lanes:bus=1` it closes the **right** lane, even if the bus lane is on the left or in the middle, or is not counted in `lanes`. The patch replaces such tags where the image is clear |
| Default speeds | A street without `maxspeed` gets the speed of its type: 80 km/h tertiary, 100 km/h primary and secondary. The patch covers tertiary only. For the rest (151 edges) add the type map `osmNetconvertUrbanDe.typ.xml` after `osmNetconvert.typ.xml`: it sets 50 km/h and does not move edge ids. It is meant for the city, not for roads outside it |
| `--geometry.remove`, `--junctions.join`, `--ramps.guess` | They decide where edges are split, so the `#n` in edge ids and the `cluster_` nodes |

## What must be pinned

The OSM extract (file and hash), the filter and box, the version of `osmium` and of `netconvert`, **all** options and type maps, and the commit of this repository. A small change moves ids without an error: the same
extract with and without railways gives two networks that differ in about 250 of 40 thousand edge ids. Link id = edge id holds only for the same net file ([contract](sumo-demand-contract.md#link-ids-when-may-link-id--edge-id)).

## Proposed recipe

Tested here with osmium 1.16.0 and SUMO 1.29.0. Two builds gave the same network, apart from the header with date and paths.

```bash
curl -LO https://download.geofabrik.de/europe/poland/dolnoslaskie-261023.osm.pbf   # if it is gone, take the team copy; never "latest"
echo "4b708241a7b9af4170e8dc2c11ba94b86154791a6d5f437b6bf27d5a5f4689db  dolnoslaskie-261023.osm.pbf" | sha256sum -c
osmium tags-filter dolnoslaskie-261023.osm.pbf w/highway w/railway r/type=restriction -o roads.osm.pbf
osmium extract -s complete_ways -b 16.75,50.98,17.25,51.25 roads.osm.pbf -o roads.osm
# in calibration/, with absolute paths of the two files; no MATSim data needed
uv run wroclaw-calib network-fix --osm /path/roads.osm --osm-out /path/roads_fixed.osm
netconvert --osm-files roads_fixed.osm -o wroclaw.net.xml --proj.utm --geometry.remove --junctions.join --ramps.guess \
  --tls.discard-simple --tls.guess-signals --no-turnarounds --keep-edges.by-vclass passenger --osm.lane-access
sed '1,/^-->/d' wroclaw.net.xml | sha256sum   # 2eccb48425828839df23d9370b2099fbb57cbe8fd1944ede8457019631434266
```

The last hash holds for the patch file of 2026-12-29. After any change write the new one next to the net file. The options are a guess at what the current network used, whose recipe is not known here.

## To decide

1. **One net file for both models, or two and a mapping?** One file saves the mapping, but MATSim then has to move to it and its constants must be calibrated again.
2. **The box and the edges.** Cars only (`passenger`), or also buses, trams, bicycles and footways?
3. **Signals and right of way.** The recipe guesses them. The patch does not touch them.
4. **Lanes that the image does not settle**, listed at the end of the patch file: ul. Pułaskiego under the railway (may cars use the tram lane?), three streets with `lanes:bus=1` and no visible mark (SUMO closes their right lane,
   MATSim does not), and streets that were being rebuilt.
5. **Limits outside the city.** Tertiary roads without `maxspeed` get 50 km/h. Most of them lie more than 12 km from the centre, where some may legally have 90.
