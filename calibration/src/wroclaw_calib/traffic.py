"""Car traffic of one run: hourly link volumes, cars on the road, where car trips start and end.

Calibration runs write no events and only daily link volumes, so hourly volumes are rebuilt from the
routes of the selected plans and the executed departure and travel times in output_legs. Within a trip
the travel time is spread over the links in proportion to free-flow time, so a car can land in the wrong
hour near the full hour or in a queue. Daily volumes are exact and are checked against output_links.
A rebuilt hour can exceed the link capacity; the simulated one cannot.
"""

from __future__ import annotations

import gzip
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import scorer

HOURS = 24
SLOT_S = 900
_PERSON = re.compile(r'<person id="([^"]*)"')
_ROUTE = re.compile(r'<route type="links"[^>]*>([^<]*)<')
_XY = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass
class Links:
    table: pd.DataFrame  # link, x0, y0, x1, y1, capacity, vol_car
    hourly: np.ndarray  # links x 24, cars of the sample leaving the link in that hour
    unmatched_legs: int  # car legs without a route, not in `hourly`

    @property
    def daily_mismatch(self) -> float:
        """Share of the volume in output_links that the rebuilt volumes miss or add."""
        total = self.table.vol_car.sum()
        diff = np.abs(self.hourly.sum(axis=1) - self.table.vol_car).sum()
        return float(diff / total) if total else 0.0


def seconds(t: pd.Series) -> pd.Series:
    return pd.to_timedelta(t).dt.total_seconds()


def read_links(run_dir: Path) -> pd.DataFrame:
    df = pd.read_csv(
        scorer._find(run_dir, "output_links.csv.gz"), sep=";", dtype={"link": str}
    )
    xy = [[float(v) for v in _XY.findall(g)] for g in df.geometry]
    df["x0"], df["y0"] = [p[0] for p in xy], [p[1] for p in xy]
    df["x1"], df["y1"] = [p[-2] for p in xy], [p[-1] for p in xy]
    if "vol_car" not in df:
        df["vol_car"] = 0
    return df


def read_car_legs(run_dir: Path, persons: pd.DataFrame, column: str) -> pd.DataFrame:
    """Executed car legs in the order they were made, with the subpopulation of the driver."""
    legs = pd.read_csv(
        scorer._find(run_dir, "output_legs.csv.gz"),
        sep=";",
        dtype={"person": str},
        low_memory=False,
    )
    legs = legs[legs["mode"] == "car"]
    group = persons.assign(person=persons.person.astype(str)).set_index("person")[
        column
    ]
    return pd.DataFrame(
        {
            "person": legs.person,
            "dep_s": seconds(legs.dep_time),
            "trav_s": seconds(legs.trav_time),
            "start_x": legs.start_x,
            "start_y": legs.start_y,
            "end_x": legs.end_x,
            "end_y": legs.end_y,
            "group": legs.person.map(group),
        }
    ).reset_index(drop=True)


def selected_car_routes(plans: Path) -> dict[str, list[list[str]]]:
    """person -> link ids of each car leg of the selected plan. Streams the file line by line."""
    routes: dict[str, list[list[str]]] = {}
    person, selected = None, False
    with gzip.open(plans, "rt", encoding="utf-8") as f:
        for line in f:
            if "<person " in line:
                person = _PERSON.search(line).group(1)
            elif "<plan " in line:
                selected = 'selected="yes"' in line
            elif selected and '<route type="links"' in line:
                m = _ROUTE.search(line)
                if m is None:
                    raise ValueError(f"{plans}: route of {person} is not on one line")
                routes.setdefault(person, []).append(m.group(1).split())
    return routes


def leave_times(
    dep: float, trav: float, route: np.ndarray, seconds: np.ndarray
) -> np.ndarray:
    """When the car leaves each link of its route (row numbers); the last value is the arrival.

    The travel time is spread over the links in proportion to `seconds`: per link (free flow), or link x hour of the day.
    The car starts at the end of the first link, then drives the others to their end.
    """
    if seconds.ndim == 1:
        passed = np.concatenate([[0.0], np.cumsum(seconds[route[1:]])])
        return dep + trav * passed / passed[-1]
    hour = np.full(len(route) - 1, int(dep // 3600) % HOURS)
    for _ in range(
        2
    ):  # the hour in which a link is entered, then again with better times
        passed = np.concatenate([[0.0], np.cumsum(seconds[route[1:], hour])])
        left = dep + trav * passed / passed[-1]
        hour = (left[:-1] // 3600).astype(np.int64) % HOURS
    return left


def hourly_volumes(
    links: pd.DataFrame,
    legs: pd.DataFrame,
    routes: dict[str, list[list[str]]],
    seconds: np.ndarray | None = None,
) -> Links:
    """Cars leaving each link per hour of the day, as MATSim counts them: the last link is never left.

    `seconds`: see `leave_times`; default is free flow.
    """
    index = {k: i for i, k in enumerate(links.link)}
    if seconds is None:
        seconds = (links.length / links.freespeed).to_numpy()
    cells, missing = [], 0
    for person, d in legs.groupby("person", sort=False):
        mine = routes.get(person, [])
        missing += max(0, len(d) - len(mine))
        for dep, trav, route in zip(d.dep_s, d.trav_s, mine):
            if len(route) < 2:
                continue
            i = np.fromiter((index[k] for k in route), dtype=np.int64, count=len(route))
            left = leave_times(dep, trav, i, seconds)[:-1]
            cells.append(i[:-1] * HOURS + (left // 3600).astype(np.int64) % HOURS)
    n = len(links) * HOURS
    flat = np.concatenate(cells) if cells else np.empty(0, dtype=np.int64)
    hourly = np.bincount(flat, minlength=n).reshape(len(links), HOURS)
    return Links(links, hourly, missing)


def departures(legs: pd.DataFrame, scale: float) -> pd.DataFrame:
    """hour x group: car departures of the full population."""
    hour = (legs.dep_s // 3600).astype(int) % HOURS
    t = pd.crosstab(hour, legs.group).reindex(range(HOURS), fill_value=0) * scale
    return t.rename_axis("hour").reset_index()


def on_road(legs: pd.DataFrame, scale: float) -> pd.DataFrame:
    """Mean number of cars driving in each 15-minute slot of the day, full population."""
    slots = HOURS * 3600 // SLOT_S
    busy = np.zeros(slots)
    for dep, trav in zip(legs.dep_s, legs.trav_s):
        a, end = dep, dep + trav
        while a < end:
            k = int(a // SLOT_S)
            b = min(end, (k + 1) * SLOT_S)
            busy[k % slots] += b - a
            a = b
    return pd.DataFrame(
        {
            "time": [f"{k // 4:02d}:{15 * (k % 4):02d}" for k in range(slots)],
            "cars": busy / SLOT_S * scale,
        }
    )


def hexagons(x: pd.Series, y: pd.Series, scale: float, size: float) -> pd.DataFrame:
    """Points counted in pointy-top hexagons with circumradius `size` (m): centre, count, density per km2."""
    w, h = math.sqrt(3) * size, 1.5 * size
    x, y = x.to_numpy(float), y.to_numpy(float)
    best, centre = np.full(len(x), np.inf), np.zeros((len(x), 2))
    base = np.round(y / h)
    for row in (base - 1, base, base + 1):
        shift = np.where(row % 2 == 0, 0.0, w / 2)
        cx, cy = np.round((x - shift) / w) * w + shift, row * h
        d = (cx - x) ** 2 + (cy - y) ** 2
        closer = d < best
        best[closer] = d[closer]
        centre[closer] = np.column_stack([cx, cy])[closer]
    area_km2 = 1.5 * math.sqrt(3) * size**2 / 1e6
    df = pd.DataFrame(centre.round(1), columns=["x", "y"])
    df = df.groupby(["x", "y"]).size().mul(scale).rename("trips").reset_index()
    return df.assign(per_km2=df.trips / area_km2)
