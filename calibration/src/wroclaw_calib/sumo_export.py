"""Car demand of one run for the SUMO model inside Ring 2: `wroclaw-calib sumo-export`.

The format, its guarantees and its limits are in docs/sumo-demand-contract.md; a change of the files changes VERSION.

A link belongs to the ring if at least one of its end nodes lies in the polygon (as in D3). A trip is cut into its *parts*,
the longest stretches of its route on links of the ring, so a trip that leaves and comes back has two. Every link of the
ring that the trip drives is then in exactly one part, and nothing is lost or counted twice at the boundary.

One car of the sample stands for `weight` cars. The full traffic is that many copies on the same route, one in each of
`weight` equal slices of `spread_s` around the time of the sampled car. The draw belongs to the trip and not to the part or
the boundary, so all parts of a copy move together and a new polygon does not change it.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from . import background, manifest, scorer, traffic

NAME = "wroclaw-matsim-demand"
VERSION = "0.1"
CRS, LONLAT = "EPSG:2180", "EPSG:4326"
FILES = ("links.csv", "trips.csv.gz", "vehicles.csv.gz", "check.csv.gz")
_LINK = re.compile(r"(-?)(\d+)(?:#(\d+))?(?:-Added(On|Off)RampEdge)?")
LIMITS = [
    "valid as totals per area, not for single streets",
    "valid for the hours of the window only",
    "background cars are an experimental fit to counts, not accepted; they have no known purpose",
    "passengers (ride), public transport, bicycles, pedestrians and freight are not included",
]


def parse_link_id(link: str) -> tuple[str, str, str, str]:
    """(OSM way, direction along the way, segment, ramp) of an id written by netconvert; empty where it says nothing."""
    m = _LINK.fullmatch(link)
    if m is None:
        return "", "", "", ""
    direction = "backward" if m[1] else "forward"
    return m[2], direction, m[3] or "", (m[4] or "").lower()


# ---------------------------------------------------------------- boundary


def provisional_ring(counts: pd.DataFrame, area: str, margin_m: float):
    """Convex hull of the count points of an area, moved outwards."""
    from shapely import MultiPoint

    p = counts[counts.area == area].dropna(subset=["x2180", "y2180"])
    if p.empty:
        raise ValueError(f"no count points in {area}")
    return MultiPoint(p[["x2180", "y2180"]].to_numpy()).convex_hull.buffer(margin_m)


def write_boundary(path: Path, polygon, properties: dict) -> None:
    """`polygon` in EPSG:2180 -> GeoJSON in lon/lat."""
    from pyproj import Transformer
    from shapely import get_coordinates

    lon, lat = Transformer.from_crs(CRS, LONLAT, always_xy=True).transform(
        *get_coordinates(polygon.exterior).T
    )
    ring = [[round(a, 7), round(b, 7)] for a, b in zip(lon, lat)]
    feature = {
        "type": "Feature",
        "properties": properties,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))


def read_boundary(path: Path) -> tuple:
    """(polygon in EPSG:2180, properties) of a GeoJSON file with one polygon in lon/lat."""
    from pyproj import Transformer
    from shapely import transform
    from shapely.geometry import shape

    if not Path(path).exists():
        raise FileNotFoundError(
            f"{path}: no boundary; `wroclaw-calib ring2` makes a provisional one"
        )
    d = json.loads(Path(path).read_text())
    features = d.get("features", [d])
    if len(features) != 1 or features[0]["geometry"]["type"] != "Polygon":
        raise ValueError(f"{path}: expected exactly one polygon")
    p = shape(features[0]["geometry"])
    if not p.is_valid or max(map(abs, p.bounds)) > 180:
        raise ValueError(f"{path}: not a valid polygon in lon/lat")
    to = Transformer.from_crs(LONLAT, CRS, always_xy=True)
    p = transform(p, lambda c: np.column_stack(to.transform(c[:, 0], c[:, 1])))
    return p, features[0].get("properties") or {}


def build_ring(s, out: Path | None = None) -> dict:
    c = s["sumo_export"]
    counts = pd.read_csv(s.path(s["targets"]["dir"]) / "targets" / "counts.csv")
    counts = counts.drop_duplicates("point_id")
    area, margin = c["provisional"]["area"], c["provisional"]["margin_m"]
    p = provisional_ring(counts, area, margin)
    out = Path(out) if out else s.path(c["boundary"])
    method = f"convex hull of the {area} count points, moved outwards by {margin} m"
    write_boundary(out, p, {"name": area, "status": "provisional", "method": method})
    from shapely import points

    inside = p.contains(points(counts.x2180, counts.y2180))
    return {
        "file": str(out),
        "method": method,
        "km2": round(p.area / 1e6, 2),
        "count_points_inside": counts[inside].groupby("area").size().to_dict(),
    }


def roles(links: pd.DataFrame, polygon) -> np.ndarray:
    """inside, entry, exit, or empty for a link that is not in the ring."""
    from shapely import covers, points, prepare

    prepare(polygon)
    a = covers(polygon, points(links.x0, links.y0))
    b = covers(polygon, points(links.x1, links.y1))
    return np.select([a & b, b, a], ["inside", "entry", "exit"], "")


# ---------------------------------------------------------------- parts, copies, volumes


def cut(on: np.ndarray) -> list[tuple[int, int]]:
    """[first, last + 1) of each run of True."""
    edges = np.flatnonzero(np.diff(np.r_[False, on, False].astype(np.int8)))
    return list(zip(edges[::2], edges[1::2]))


def parts(links, legs, routes, role, seconds) -> tuple[pd.DataFrame, dict]:
    """One row per part of a car trip inside the ring, over the whole day, and what was left out."""
    index = {k: i for i, k in enumerate(links.link)}
    names, on = links.link.to_numpy(), role != ""
    rows, missing, still = [], 0, 0
    for person, d in legs.groupby("person", sort=False):
        mine = routes.get(person, [])
        missing += max(0, len(d) - len(mine))
        for trip, dep, trav, kind, route in zip(d.index, d.dep_s, d.trav_s, d.group, mine):  # fmt: skip
            i = np.fromiter((index[k] for k in route), dtype=np.int64, count=len(route))
            if len(i) < 2:
                still += bool(on[i].any())
                continue
            if not on[i].any():
                continue
            left = traffic.leave_times(dep, trav, i, seconds)
            for n, (a, b) in enumerate(cut(on[i]), 1):
                start, end = a == 0, b == len(i)
                rows.append(
                    {
                        "trip_id": trip,
                        "part": n,
                        "trip_type": kind,
                        "relation": {(True, True): "inside", (False, True): "in", (True, False): "out"}.get((start, end), "through"),
                        "entry_link": names[i[a]],
                        "entry_s": int(left[max(a - 1, 0)]),
                        "exit_link": names[i[b - 1]],
                        "exit_s": int(left[b - 1]),
                        "route": " ".join(names[i[a:b]]),
                        "leave_s": " ".join(map(str, left[a:b].astype(np.int64))),
                    }
                )  # fmt: skip
    out = {
        "trips_without_a_route": missing,
        "trips_that_never_leave_their_link": still,
    }
    return pd.DataFrame(rows).sort_values(["trip_id", "part"], ignore_index=True), out


def copies(trips: pd.DataFrame, n_trips: int, weight: int, spread: float, seed: int, window) -> pd.DataFrame:  # fmt: skip
    """The full traffic: `weight` cars per part, those that are in the ring during the window."""
    u = np.random.default_rng(seed).random((n_trips, weight))
    shift = ((np.arange(weight) + u) / weight - 0.5) * spread
    k = np.tile(np.arange(weight), len(trips))
    t = trips.loc[np.repeat(np.arange(len(trips)), weight)].reset_index(drop=True)
    start = (t.entry_s + shift[t.trip_id, k]).round(1)
    end = start + t.exit_s - t.entry_s
    v = pd.DataFrame(
        {
            "vehicle_id": [f"{a}_{b}_{c}" for a, b, c in zip(t.trip_id, t.part, k)],
            "trip_id": t.trip_id,
            "part": t.part,
            "copy": k,
            "depart_s": start,
        }
    )
    v = v[(end >= window[0]) & (start < window[1])]
    return v.sort_values(["depart_s", "vehicle_id"], ignore_index=True)


def volumes_of(trips: pd.DataFrame, vehicles: pd.DataFrame | None = None) -> pd.Series:
    """Cars leaving each link per hour, from the files alone: sampled cars x weight, or the single vehicles.

    A trip that ends in the ring does not leave its last link, as in MATSim.
    """
    t = trips
    if vehicles is not None:
        t = vehicles.merge(trips, on=["trip_id", "part"], validate="many_to_one")
    ends = t.relation.isin(["inside", "in"]).to_numpy()
    link = [r.split()[: -1 if e else None] for r, e in zip(t.route, ends)]
    left = [r.split()[: -1 if e else None] for r, e in zip(t.leave_s, ends)]
    n = np.fromiter(map(len, link), dtype=np.int64, count=len(t))
    at = np.array([x for r in left for x in r], dtype=float)
    cars = np.repeat(t.weight.to_numpy(), n)
    if vehicles is not None:
        at += np.repeat((t.depart_s - t.entry_s).to_numpy(), n)
        cars = np.ones(len(at), dtype=np.int64)
    d = pd.DataFrame(
        {
            "link_id": [x for r in link for x in r],
            "hour": (at // 3600).astype(np.int64),
            "cars": cars,
        }
    )
    return d.groupby(["link_id", "hour"]).cars.sum()


def verify(volume: pd.Series, check: pd.DataFrame) -> None:
    """Stop unless the volumes equal those of the whole routes of the run, link by link and hour by hour."""
    c = check.set_index(["link_id", "hour"]).run
    wrong = volume.reindex(c.index, fill_value=0) != c
    if wrong.any():
        raise ValueError(
            f"{wrong.sum()} pairs of link and hour differ from the run, e.g. {c.index[wrong][0]}"
        )


# ---------------------------------------------------------------- command


def link_table(links: pd.DataFrame, role: np.ndarray) -> pd.DataFrame:
    from pyproj import Transformer

    k = links[role != ""]
    to = Transformer.from_crs(CRS, LONLAT, always_xy=True)
    (lon0, lat0), (lon1, lat1) = to.transform(k.x0, k.y0), to.transform(k.x1, k.y1)
    ids = pd.DataFrame(
        [parse_link_id(i) for i in k.link],
        columns=["osm_way_id", "direction", "segment", "ramp"],
        index=k.index,
    )
    return pd.concat(
        [
            k.link.rename("link_id"),
            ids,
            pd.DataFrame(
                {
                    "role": role[role != ""],
                    "from_node": k.from_node,
                    "to_node": k.to_node,
                    "from_x": k.x0,
                    "from_y": k.y0,
                    "to_x": k.x1,
                    "to_y": k.y1,
                    "from_lon": np.round(lon0, 7),
                    "from_lat": np.round(lat0, 7),
                    "to_lon": np.round(lon1, 7),
                    "to_lat": np.round(lat1, 7),
                    "length_m": k.length,
                    "lanes": k.lanes,
                    "freespeed_ms": k.freespeed,
                }
            ),
        ],
        axis=1,
    )


def left_beside(links: pd.DataFrame, role: np.ndarray, polygon) -> np.ndarray:
    """Links that cross the polygon with both ends outside; they are not in the ring."""
    from shapely import intersects, linestrings

    xy = links[["x0", "y0", "x1", "y1"]].to_numpy(float).reshape(-1, 2, 2)
    return (role == "") & intersects(polygon, linestrings(xy))


def build(s, run_dir: Path, out: Path, boundary: Path | None = None, sample: float | None = None, progress=print) -> dict:  # fmt: skip
    from .runreport import sample_size

    c, run_dir, out = s["sumo_export"], Path(run_dir), Path(out)
    share = sample_size(run_dir, sample)
    weight = round(1 / share)
    if abs(weight * share - 1) > 1e-6:
        raise ValueError(f"sample {share:g}: 1 / sample must be a whole number")
    area = Path(boundary) if boundary else s.path(c["boundary"])
    polygon, about = read_boundary(area)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty; give a new folder")
    first, last = s["report"]["handoff_hours"]
    window = (first * 3600, (last + 1) * 3600)

    progress("run")
    crs = manifest._config_param(scorer._find(run_dir, "output_config.xml"), "global", "coordinateSystem")  # fmt: skip
    if crs != CRS:
        raise ValueError(f"the run uses {crs}, expected {CRS}")
    persons = pd.read_csv(scorer._find(run_dir, "output_persons.csv.gz"), sep=";", low_memory=False)  # fmt: skip
    legs = traffic.read_car_legs(run_dir, persons, s["population"]["column"])
    legs["group"] = legs.group.map(c["trip_types"])
    if legs.group.isna().any():
        raise ValueError("a car trip of a subpopulation that is not in trip_types")
    routes = traffic.selected_car_routes(scorer._find(run_dir, "output_plans.xml.gz"))
    links = traffic.read_links(run_dir)
    exact = background.counted_by_matsim(run_dir, links)
    # without linkstats the travel time of a trip is spread in proportion to free flow
    seconds = None if exact is None else background.travel_times(run_dir, links)
    free = (links.length / links.freespeed).to_numpy()

    progress("trips in the ring")
    role = roles(links, polygon)
    trips, left_out = parts(links, legs, routes, role, free if seconds is None else seconds)  # fmt: skip
    trips.insert(4, "weight", weight)
    near = (trips.exit_s >= window[0] - c["spread_s"] / 2) & (trips.entry_s < window[1] + c["spread_s"] / 2)  # fmt: skip
    trips = trips[near].reset_index(drop=True)
    vehicles = copies(trips, len(legs), weight, c["spread_s"], c["seed"], window)

    progress("files")
    out.mkdir(parents=True, exist_ok=True)
    table = link_table(links, role)
    for name, d in zip(FILES, (table, trips, vehicles)):
        d.to_csv(out / name, index=False)
    shutil.copyfile(area, out / "boundary.geojson")

    progress("check")
    whole = traffic.hourly_volumes(links, legs, routes, seconds)
    ring = np.flatnonzero(role != "")
    hours = np.arange(first, last + 1)
    e = read(out, check=False)
    check = pd.DataFrame(
        {
            "link_id": np.repeat(links.link.to_numpy()[ring], len(hours)),
            "hour": np.tile(hours, len(ring)),
            "run": (whole.hourly[ring][:, hours] * weight).ravel(),
        }
    )
    at = pd.MultiIndex.from_frame(check[["link_id", "hour"]])
    check["export"] = volumes_of(e.trips).reindex(at, fill_value=0).to_numpy()
    check["vehicles"] = volumes_of(e.trips, e.vehicles).reindex(at, fill_value=0).to_numpy()  # fmt: skip
    if exact is not None:
        check["matsim"] = (exact[ring][:, hours] * weight).round().astype(int).ravel()
    verify(volumes_of(e.trips), check)
    check.to_csv(out / FILES[3], index=False)

    beside = left_beside(links, role, polygon)
    # a trip outside the window that no copy reaches is in `trips` only for the shift of its copies
    used = trips.merge(vehicles[["trip_id", "part"]].drop_duplicates())
    by_type = vehicles.merge(trips, on=["trip_id", "part"])
    info = {
        "format": {"name": NAME, "version": VERSION},
        "created": manifest.now(),
        "code": manifest.git_info(s.repo_root),
        "run": {
            "id": scorer.run_info(run_dir)["run_id"] if _iterations(run_dir) else run_dir.name,
            "sample": share,
            "network_sha256": _network_hash(run_dir),
            "times_from": "free flow" if seconds is None else "linkstats of the last iteration",
        },
        "weight": weight,
        "window_s": [int(w) for w in window],
        "copies": {"spread_s": c["spread_s"], "seed": c["seed"]},
        "crs": CRS,
        "boundary": {"file": "boundary.geojson", "sha256": manifest.sha256(area), **about},
        "counts": {
            "links": len(table),
            "links_without_osm_way": int((table.osm_way_id == "").sum()),
            "trips": int(trips.trip_id.nunique()),
            "parts": len(trips),
            "parts_with_a_vehicle_in_the_window": len(used),
            "trips_with_several_parts": int((trips.groupby("trip_id").size() > 1).sum()),
            "vehicles": len(vehicles),
            "vehicles_by_type": by_type.trip_type.value_counts().sort_index().to_dict(),
            "vehicles_by_relation": by_type.relation.value_counts().sort_index().to_dict(),
        },
        "left_out": left_out
        | {
            "links_across_the_ring_with_both_ends_outside": int(beside.sum()),
            "cars_on_them_in_the_window": int(whole.hourly[beside][:, hours].sum() * weight),
        },
        "check": _summary(check),
        "limits": LIMITS,
        "files": {f: manifest.sha256(out / f) for f in FILES},
    }  # fmt: skip
    (out / "manifest.json").write_text(json.dumps(info, indent=2))
    return info


def _iterations(run_dir: Path) -> bool:
    cfg = scorer._find(run_dir, "output_config.xml")
    return manifest._config_param(cfg, "controller", "lastIteration") is not None


def _network_hash(run_dir: Path) -> str | None:
    try:
        return manifest.sha256(scorer._find(run_dir, "output_network.xml.gz"))
    except FileNotFoundError:
        return None


def _summary(check: pd.DataFrame) -> dict:
    """Totals over links and hours, and how far each column is from the run, as a share of the run's total."""
    total = float(check.run.sum())
    out = {
        "link_hours": len(check),
        "link_hours_that_differ": int((check.export != check.run).sum()),
        "link_passages_run": int(total),
        "link_passages_export": int(check.export.sum()),
    }
    for column in ("vehicles", "matsim"):
        if column in check and total:
            hour = check.groupby("hour")[["run", column]].sum()
            out[f"{column}_total_against_run"] = round(check[column].sum() / total - 1, 4)  # fmt: skip
            out[f"{column}_largest_hour_total_difference"] = round(float((hour[column] / hour.run - 1).abs().max()), 4)  # fmt: skip
            out[f"{column}_mean_link_hour_difference"] = round(float((check[column] - check.run).abs().sum() / total), 4)  # fmt: skip
    return out


def read(folder: Path, check: bool = True) -> SimpleNamespace:
    """links, trips, vehicles and check of an export, ids as text."""
    text = dict.fromkeys(("link_id", "osm_way_id", "segment", "ramp", "from_node", "to_node", "entry_link", "exit_link", "route", "leave_s"), str)  # fmt: skip
    names = FILES if check else FILES[:3]
    d = [pd.read_csv(Path(folder) / f, dtype=text, keep_default_na=False) for f in names]  # fmt: skip
    return SimpleNamespace(**dict(zip(("links", "trips", "vehicles", "check"), d)))
