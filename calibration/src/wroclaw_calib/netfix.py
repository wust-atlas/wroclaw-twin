"""Capacities and lane counts of the base network: `wroclaw-calib network-fix`.

The network has 900 veh/h per lane up to 50 km/h and 1800 above, so capacity follows the speed limit and not the junctions. Here
(4 only with `--capacity-rule`: experimental, see docs/experiments/2026-12-29-network-capacity.md)

1. lanes that OSM lacks or has wrong come from a patch file (configs/network_lanes.yaml), by OSM way and direction;
2. lanes for buses only are not car lanes, where OSM or the patch says which lane it is. A bare `lanes:bus=1` closes nothing;
3. tertiary streets without a speed limit get the urban one, unless their tags say otherwise. netconvert gives them 80 km/h;
4. a lane carries `free` where nothing interrupts the traffic at the end of the link, and `interrupted` where it ends at a signal, a yield
   sign, a roundabout or a crossing with a road of a higher or the same class. Lower classes always get `interrupted`.

A link is traced over the OSM ways between its end nodes, because one link often covers several ways and its id names only one.
The patch and the limits can also be written as tags into the OSM file, which is what SUMO needs: it has the junctions, and
`netconvert --osm.lane-access` closes the bus lanes. Without that option cars get them. Road counts are not used anywhere here.
Measured speeds (`wroclaw-calib network`) come after this command: they are derived from the limits.
"""

from __future__ import annotations

import gzip
import heapq
import json
import math
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

from .sumo_export import parse_link_id

DIRECTIONS = ("forward", "backward")
MAJOR = ("motorway", "trunk", "primary", "secondary", "tertiary")
RANK = {"motorway": 6, "trunk": 6, "primary": 5, "secondary": 4, "tertiary": 3, "unclassified": 2, "residential": 1, "living_street": 0}  # fmt: skip
NOT_ROADS = {"footway", "cycleway", "path", "steps", "platform", "bridleway", "corridor", "elevator", "raceway"}  # fmt: skip
STOP_M = 30.0  # a stop or yield sign this close to the end of the link belongs to its junction
TURN_DEG = 45.0  # links that meet at a smaller angle merge, they do not cross
OPPOSITE_DEG = 150.0
CONVERTER_MS = 22.22  # what netconvert gives a tertiary street without a limit
IMPLIED_KMH = {"rural": 90, "zone30": 30, "zone:30": 30, "living_street": 20}
URBAN_KMH = 50
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_TAG = re.compile(r'<tag k="([^"]*)"')


# ---------------------------------------------------------------- OSM


@dataclass
class Osm:
    ways: dict[str, tuple[dict, list[str]]]  # id -> tags, node ids
    nodes: dict[str, tuple[float, float]]  # id -> x, y in EPSG:2180
    tags: dict[str, dict]  # node id -> tags, only nodes that have some
    graph: dict = field(default_factory=lambda: defaultdict(list))

    def __post_init__(self):
        for way, (tags, nodes) in self.ways.items():
            if tags.get("highway", "footway") in NOT_ROADS:
                continue
            for a, b in zip(nodes, nodes[1:]):
                if a not in self.nodes or b not in self.nodes:
                    continue
                m = math.dist(self.nodes[a], self.nodes[b])
                if tags.get("oneway") != "-1":
                    self.graph[a].append((b, m, way, "forward"))
                if not one_way(tags) or tags.get("oneway") == "-1":
                    self.graph[b].append((a, m, way, "backward"))


def read_osm(path: Path) -> Osm:
    """Roads of an .osm file, or of a .pbf file through `osmium`."""
    from pyproj import Transformer

    path = Path(path)
    if path.suffix == ".pbf":
        cmd = ["osmium", "cat", "-f", "osm", "-o", "-", str(path)]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
            ways, lonlat, tags = _parse(p.stdout)
        if p.returncode:
            raise RuntimeError(f"osmium could not read {path}")
    else:
        with open(path, "rb") as f:
            ways, lonlat, tags = _parse(f)
    used = {n for _, nodes in ways.values() for n in nodes if n in lonlat}
    ids = sorted(used)
    tr = Transformer.from_crs(4326, 2180, always_xy=True)
    x, y = tr.transform([lonlat[n][0] for n in ids], [lonlat[n][1] for n in ids])
    return Osm(ways, dict(zip(ids, zip(x, y))), {n: t for n, t in tags.items() if n in used})  # fmt: skip


def _parse(stream):
    ways, lonlat, tags = {}, {}, {}
    for _, e in ET.iterparse(stream):
        if e.tag == "node":
            lonlat[e.get("id")] = float(e.get("lon")), float(e.get("lat"))
            t = {k.get("k"): k.get("v") for k in e.findall("tag")}
            if t:
                tags[e.get("id")] = t
            e.clear()
        elif e.tag == "way":
            t = {k.get("k"): k.get("v") for k in e.findall("tag")}
            if "highway" in t:
                ways[e.get("id")] = t, [n.get("ref") for n in e.findall("nd")]
            e.clear()
    return ways, lonlat, tags


def one_way(tags: dict) -> bool:
    if tags.get("oneway") in ("yes", "1", "true", "-1"):
        return True
    ring = tags.get("junction") in ("roundabout", "circular")
    return (ring or tags.get("highway") in ("motorway", "motorway_link")) and tags.get("oneway") != "no"  # fmt: skip


def _side(tags: dict, direction: str) -> str:
    return "" if one_way(tags) and f"lanes:{direction}" not in tags else f":{direction}"


def bus_lanes(tags: dict, direction: str, lanes: int) -> int:
    """Lanes of one direction that cars may not use. 0 where the tags do not describe each of exactly `lanes` lanes.

    A bare count (`lanes:bus=1`) closes nothing: mappers use it both with and without the bus lane in `lanes`.
    """
    side = _side(tags, direction)
    for key, closed in (
        ("bus:lanes", ("designated", "only")),
        ("psv:lanes", ("designated", "only")),
        ("vehicle:lanes", ("no",)),
        ("motor_vehicle:lanes", ("no",)),
    ):
        v = tags.get(key + side)
        if v:
            v = v.split("|")
            return sum(x in closed for x in v) if len(v) == lanes else 0
    return 0


def direction_lanes(tags: dict, direction: str) -> int | None:
    """Lanes of one direction as OSM has them, None where the tags do not say."""
    n = {k: int(tags[k]) for k in ("lanes", "lanes:forward", "lanes:backward") if tags.get(k, "").isdigit()}  # fmt: skip
    if f"lanes:{direction}" in n:
        return n[f"lanes:{direction}"]
    if "lanes" not in n:
        return None
    if one_way(tags):
        return n["lanes"]
    other = n.get("lanes:backward" if direction == "forward" else "lanes:forward")
    if other is not None:
        return n["lanes"] - other
    return n["lanes"] // 2 if n["lanes"] % 2 == 0 else None


def missing_limit(tags: dict) -> int | None:
    """The limit (km/h) of a tertiary street whose tags have no number; None for every other way."""
    if tags.get("highway", "").removesuffix("_link") != "tertiary":
        return None
    if any(k in tags for k in ("maxspeed", "maxspeed:forward", "maxspeed:backward")):
        return None
    for key in ("maxspeed:type", "source:maxspeed", "zone:maxspeed", "zone:traffic"):
        kind = tags.get(key, "").split(":", 1)[-1]
        if kind in IMPLIED_KMH:
            return IMPLIED_KMH[kind]
    return URBAN_KMH


# ---------------------------------------------------------------- patch


@dataclass(frozen=True)
class Entry:
    lanes: int  # in this direction, bus lanes included
    vehicle_lanes: str = ""  # per lane from left to right, "no" = closed to cars
    osm_lanes: int | None = None  # what OSM has and the entry replaces

    @property
    def car_lanes(self) -> int | None:
        """None where the entry leaves it to the tags."""
        v = self.vehicle_lanes
        return self.lanes - v.split("|").count("no") if v else None


def read_patch(path: Path) -> dict[tuple[str, str], Entry]:
    out = {}
    for e in yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []:
        key = str(e["way"]), e["direction"]
        n, access = e["lanes"], e.get("vehicle_lanes", "")
        per_lane = access.split("|") if access else []
        if (
            key[1] not in DIRECTIONS
            or not isinstance(n, int)
            or not 1 <= n <= 6
            or per_lane
            and (
                len(per_lane) != n
                or set(per_lane) - {"yes", "no"}
                or "yes" not in per_lane
            )  # fmt: skip
        ):
            raise ValueError(f"{path}: bad entry for way {key[0]}")
        if not e.get("evidence"):
            raise ValueError(f"{path}: way {key[0]} has no evidence")
        if key in out:
            raise ValueError(f"{path}: way {key[0]} {key[1]} stands twice")
        out[key] = Entry(n, access, e.get("osm_lanes"))
    return out


def check_patch(patch: dict, ways: dict) -> None:
    """Stops where OSM is no longer what the entry was written for: an unknown way, a new tag or another number of lanes."""
    for (way, direction), entry in patch.items():
        if way not in ways:
            raise ValueError(f"patch: way {way} is not in the OSM file")
        tags = ways[way][0]
        if direction == "backward" and one_way(tags):
            raise ValueError(f"patch: way {way} is one-way")
        now = direction_lanes(tags, direction)
        if entry.osm_lanes is None and ("lanes" in tags or f"lanes:{direction}" in tags):  # fmt: skip
            raise ValueError(f"patch: way {way} has a lanes tag now, remove the entry")
        if entry.osm_lanes is not None and entry.osm_lanes != now:
            raise ValueError(f"patch: way {way} should have {entry.osm_lanes} lanes, OSM has {now or 'none'}: check the entry")  # fmt: skip


def patch_tags(tags: dict, entries: dict[str, Entry]) -> dict[str, str]:
    """The tags of a way after the patch. `entries`: direction -> entry."""
    out = {}
    if one_way(tags):
        out["lanes"] = str(entries["forward"].lanes)
    else:
        n = {d: entries[d].lanes if d in entries else direction_lanes(tags, d) for d in DIRECTIONS}  # fmt: skip
        if None in n.values():
            raise ValueError("a two-way street needs entries for both directions")
        out["lanes"] = str(sum(n.values()))
        out |= {f"lanes:{d}": str(entries[d].lanes) for d in DIRECTIONS if d in entries}
    for d, e in entries.items():
        if e.vehicle_lanes:
            side = "" if one_way(tags) else f":{d}"
            out[f"vehicle:lanes{side}"] = e.vehicle_lanes
            out[f"bus:lanes{side}"] = e.vehicle_lanes.replace("no", "designated")
    return out


def osm_changes(patch: dict, ways: dict) -> dict[str, tuple[dict, set]]:
    """Way -> (tags to set, tags to drop): the patch, and the limits of `missing_limit`."""
    by_way = defaultdict(dict)
    for (way, direction), entry in patch.items():
        by_way[way][direction] = entry
    out = {}
    for way, entries in by_way.items():
        tags = ways[way][0]
        drop = set()
        for d, e in entries.items():
            if (
                e.vehicle_lanes
            ):  # the older tags say something else about the same lanes
                ends = ("", f":{d}", f":{d}:conditional")
                drop |= {k + x for k in ("lanes:bus", "lanes:psv", "bus:lanes", "psv:lanes", "vehicle:lanes", "motor_vehicle:lanes", "access:lanes") for x in ends}  # fmt: skip
            if one_way(tags):
                drop |= {"lanes:forward", "lanes:backward"}
        out[way] = patch_tags(tags, entries), drop
    for way, (tags, _) in ways.items():
        limit = missing_limit(tags)
        if limit:
            new, drop = out.get(way, ({}, set()))
            out[way] = {**new, "maxspeed": str(limit)}, drop
    return out


def write_osm(src: Path, out: Path, changes: dict) -> int:
    """Copy of an .osm file with other tags on some ways; every other line stays as it is. Returns the number of ways changed."""
    current, done = None, 0
    with open(src, encoding="utf-8") as f, open(out, "w", encoding="utf-8") as g:
        for line in f:
            if "<way " in line:
                current = changes.get(dict(_ATTR.findall(line)).get("id"))
            elif "</way>" in line and current:
                for k, v in current[0].items():
                    g.write(f'    <tag k="{k}" v="{v}"/>\n')
                current, done = None, done + 1
            elif current and (m := _TAG.search(line)):
                if m[1] in current[0] or m[1] in current[1]:
                    continue
            g.write(line)
    if done != len(changes):
        raise ValueError(f"{src}: {len(changes) - done} ways to change were not found")
    return done


# ---------------------------------------------------------------- links


def read_links(path: Path) -> tuple[pd.DataFrame, dict[str, tuple[float, float]]]:
    links, xy = [], {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if "<node " in line:
                a = dict(_ATTR.findall(line))
                xy[a["id"]] = float(a["x"]), float(a["y"])
            elif "<link " in line:
                links.append(dict(_ATTR.findall(line)))
    d = pd.DataFrame(links).rename(columns={"from": "a", "to": "b"})
    d = d.astype({"length": float, "freespeed": float, "capacity": float, "permlanes": float})  # fmt: skip
    ids = [parse_link_id(i) for i in d.id]
    d["way"], d["direction"] = [i[0] for i in ids], [i[1] for i in ids]
    d["heading"] = [
        math.degrees(math.atan2(xy[b][0] - xy[a][0], xy[b][1] - xy[a][1]))
        for a, b in zip(d.a, d.b)
    ]
    return d.set_index("id"), xy


def osm_nodes(node: str) -> list[str]:
    """netconvert joins nodes into cluster_<id>_<id>."""
    return [n for n in node.split("_") if n.isdigit()]


def trace(link, osm: Osm) -> list[tuple[str, float, str, str]]:
    """Steps (node reached, metres, way, direction) of the shortest way over OSM between the ends of a link; empty if none."""
    goal = set(osm_nodes(link.b))
    limit = 1.15 * link.length + 60
    queue = [(0.0, n, None) for n in osm_nodes(link.a) if n in osm.nodes]
    heapq.heapify(queue)
    came = {}
    while queue:
        cost, node, step = heapq.heappop(queue)
        if node in came:
            continue
        came[node] = step
        if node in goal and step:
            steps = []
            while came[node]:
                before, m, way, direction = came[node]
                steps.append((node, m, way, direction))
                node = before
            return steps[::-1]
        for to, m, way, direction in osm.graph.get(node, ()):
            own = way == link.way and direction == link.direction
            c = cost + m * (1.0 if own else 1.02)
            if to not in came and c <= limit:
                heapq.heappush(queue, (c, to, (node, m, way, direction)))
    return []


def _faces(tags: dict, direction: str) -> bool:
    d = tags.get("traffic_signals:direction") or tags.get("direction")
    return d in (None, "both", direction)


def control(link, steps, osm: Osm) -> str:
    """Tagged control at the end of the link, or empty."""
    if any(osm.tags.get(n, {}).get("highway") == "traffic_signals" for n in osm_nodes(link.b)):  # fmt: skip
        return "signal"
    total = left = sum(s[1] for s in steps)
    for node, m, _, direction in steps[:-1]:
        left -= m
        t = osm.tags.get(node, {})
        kind = t.get("highway")
        if left <= max(
            total / 2, STOP_M
        ):  # the first half belongs to the junction behind
            if kind == "traffic_signals" and _faces(t, direction):
                return "signal"
            if kind == "crossing" and (t.get("crossing") == "traffic_signals" or t.get("crossing:signals") == "yes"):  # fmt: skip
                return "signalled crossing"
        if left <= STOP_M and kind in ("stop", "give_way") and _faces(t, direction):
            return "yield sign"
    return ""


def interruptions(links: pd.DataFrame, traces: dict, osm: Osm) -> pd.Series:
    """Why the traffic at the end of each link is interrupted; empty where it is not."""
    rank, ring, name = {}, {}, {}
    for r in links.itertuples():
        tags = osm.ways.get(r.main_way, ({}, []))[0]
        cls = tags.get("highway", "")
        rank[r.Index] = RANK.get(cls.removesuffix("_link"), 0) - 0.5 * cls.endswith("_link")  # fmt: skip
        ring[r.Index] = tags.get("junction") in ("roundabout", "circular")
        name[r.Index] = tags.get("name")
    into = links.groupby("b").groups
    out = {}
    for r in links.itertuples():
        i = r.Index
        why = control(r, traces[i], osm) if traces[i] else ""
        others = [
            (j, abs((links.at[j, "heading"] - r.heading + 180) % 360 - 180))
            for j in into[r.b]
            if j != i
            and links.at[j, "a"] not in (r.a, r.b)
            and links.at[j, "main_way"] != r.main_way  # fmt: skip
        ]
        if not why and not ring[i] and any(ring[j] for j, _ in others):
            why = "roundabout entry"
        if not why and any(rank[j] > rank[i] + 0.6 and t > TURN_DEG for j, t in others):
            why = "higher class"
        if not why and not ring[i]:
            for j, t in others:
                same_street = name[i] and name[i] == name[j]
                if abs(rank[i] - rank[j]) < 0.6 and TURN_DEG < t < OPPOSITE_DEG and not same_street:  # fmt: skip
                    why = "same class"
        out[i] = why
    return pd.Series(out)


def fixed_links(links: pd.DataFrame, osm: Osm, patch: dict, free: float, interrupted: float, capacities=True) -> pd.DataFrame:  # fmt: skip
    """Per link: new lanes, speed and capacity, and what changed them. Links that cannot be traced keep their lanes."""
    d = links.copy()
    traces = {r.Index: trace(r, osm) for r in d.itertuples()}
    main, direction = [], []
    for r in d.itertuples():
        metres = defaultdict(float)
        for _, m, way, di in traces[r.Index]:
            metres[way, di] += m
        w, di = max(metres, key=metres.get) if metres else (r.way, r.direction)
        main.append(w)
        direction.append(di)
    d["main_way"], d["main_direction"] = main, direction
    d["class"] = [osm.ways.get(w, ({}, []))[0].get("highway", "") for w in main]
    lanes, reason, limits = [], [], []
    for r in d.itertuples():
        n, why = int(r.permlanes), ""
        tags = osm.ways.get(r.main_way, ({}, []))[0]
        entry = patch.get((r.main_way, r.main_direction))
        if entry and entry.car_lanes is not None:
            new = entry.car_lanes
        else:
            total = entry.lanes if entry else n
            bus = bus_lanes(tags, r.main_direction, total)
            new = total - bus if bus < total else total
        if new != n:
            why = "patch" if entry else "bus lane"
        lanes.append(new)
        reason.append(why)
        limits.append(missing_limit(tags) if r.freespeed == CONVERTER_MS else None)
    d["new_lanes"], d["lane_reason"] = lanes, reason
    limits = pd.Series(limits, index=d.index, dtype=float)
    d["new_speed"] = (limits / 3.6).round(2).fillna(d.freespeed)
    d["interrupted"] = interruptions(d, traces, osm)
    if capacities:
        major = d["class"].str.removesuffix("_link").isin(MAJOR)
        per_lane = pd.Series(interrupted, index=d.index, dtype=float)
        per_lane[major & (d.interrupted == "")] = free
    else:
        # the rule of the network: capacity follows the limit
        per_lane = (d.capacity / d.permlanes).where(limits.isna(), 1800.0)
        per_lane[limits <= URBAN_KMH] = 900.0
    d["new_capacity"] = per_lane * d.new_lanes
    return d


def _differs(d):
    """For one link or for the whole table."""
    return (d.new_capacity != d.capacity) | (d.new_lanes != d.permlanes) | (d.new_speed != d.freespeed)  # fmt: skip


def write_network(src: Path, out: Path, fixed: pd.DataFrame) -> int:
    """Copy of the network with new capacity, lanes and speed; nothing else changes. Returns the number of links changed."""
    changed = 0
    with (
        gzip.open(src, "rt", encoding="utf-8") as f,
        gzip.open(out, "wt", encoding="utf-8") as g,
    ):
        for line in f:
            if "<link " in line:
                r = fixed.loc[dict(_ATTR.findall(line))["id"]]
                if _differs(r):
                    line = re.sub(r'\bcapacity="[^"]*"', f'capacity="{r.new_capacity:g}"', line)  # fmt: skip
                    line = re.sub(r'\bpermlanes="[^"]*"', f'permlanes="{r.new_lanes:g}"', line)  # fmt: skip
                    if r.new_speed != r.freespeed:
                        line = re.sub(r'\bfreespeed="[^"]*"', f'freespeed="{r.new_speed:g}"', line)  # fmt: skip
                    changed += 1
            g.write(line)
    return changed


def build(s, osm_path: Path, src: Path | None, out: Path | None, osm_out: Path | None = None, capacities=False) -> dict:  # fmt: skip
    """Writes the fixed network to `out`, the fixed OSM file to `osm_out`, or both."""
    c = s["network_fix"]
    if not out and not osm_out:
        raise ValueError("nothing to write: give --out, --osm-out or both")
    if out and Path(out).resolve() == Path(src).resolve():
        raise ValueError("the fixed network needs a file of its own")
    if osm_out and Path(osm_path).suffix == ".pbf":
        raise ValueError("--osm-out needs an .osm file as --osm: osmium cat x.pbf -o x.osm")  # fmt: skip
    osm, patch = read_osm(osm_path), read_patch(s.path(c["lanes"]))
    check_patch(patch, osm.ways)
    done = {}
    if osm_out:
        changes = osm_changes(patch, osm.ways)
        done["osm_ways_changed"] = write_osm(osm_path, Path(osm_out), changes)
    if not out:
        return done
    out = Path(out)
    links, _ = read_links(src)
    fixed = fixed_links(links, osm, patch, c["free"], c["interrupted"], capacities)
    out.parent.mkdir(parents=True, exist_ok=True)
    changed = write_network(src, out, fixed)
    table = fixed[_differs(fixed)]
    cols = ["main_way", "main_direction", "class", "permlanes", "new_lanes", "lane_reason", "capacity", "new_capacity", "freespeed", "new_speed", "interrupted"]  # fmt: skip
    table[cols].to_csv(out.parent / "network_fix.csv")
    hit = set(zip(fixed.main_way, fixed.main_direction))
    info = {
        "links_changed": changed,
        "lanes_from_patch": int((fixed.lane_reason == "patch").sum()),
        "bus_lanes_taken_out": int((fixed.lane_reason == "bus lane").sum()),
        "limits_filled_in": int((fixed.new_speed != fixed.freespeed).sum()),
        "capacity_up": int((fixed.new_capacity > fixed.capacity).sum()),
        "capacity_down": int((fixed.new_capacity < fixed.capacity).sum()),
        "patch_ways_inside_a_longer_link": sorted(
            w for w, di in patch if (w, di) not in hit
        ),  # fmt: skip
        "capacity_rule": capacities,
        **done,
    }
    (out.parent / "network_fix.json").write_text(json.dumps(info, indent=2))
    return info
