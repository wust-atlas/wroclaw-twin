"""Network speeds from measured drives (KBR 2024, annex 3.11): `wroclaw-calib network`.

The network has the legal limit as free speed. MATSim's queue model adds delay only where a link runs out of capacity,
so signals, crossings and turning traffic cost nothing, and driving through the centre looks better than it is.
The factor for a street depends only on its distance to the centre. Counts are not used.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

SHEET = "przejazdy"
COLS = ["kind", "polygon", "dir", "t0", "t1", "x0", "y0", "x1", "y1", "dist", "ok"]
SNAP_M = 150.0  # a section end must lie this close to a node
LENGTH_TOL = 0.15  # and the path between the ends must be as long as the drive
CANDIDATES = 6
_ATTR = {
    k: re.compile(rf'\b{k}="([^"]*)"')
    for k in ("id", "from", "to", "length", "freespeed", "x", "y")
}


def read_drives(xlsx: Path) -> pd.DataFrame:
    """Valid car drives on weekdays, with start hour, travel time (s) and end points in EPSG:2180."""
    import openpyxl
    from pyproj import Transformer

    wb = openpyxl.load_workbook(xlsx, read_only=True)
    try:
        rows = wb[SHEET].iter_rows(min_row=5, max_col=len(COLS), values_only=True)
        d = pd.DataFrame([r for r in rows if r[0]], columns=COLS)
    finally:
        wb.close()
    d = d[(d.kind == "car") & (d.ok.astype(str).str.lower() == "true")].copy()
    for c in ("t0", "t1", "x0", "y0", "x1", "y1", "dist"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["time_s"] = d.t1 - d.t0
    d = d[(d.time_s > 0) & (d.dist > 0)]
    start = pd.to_datetime(d.t0, unit="s", utc=True).dt.tz_convert("Europe/Warsaw")
    d["hour"] = start.dt.hour
    tr = Transformer.from_crs(4326, 2180, always_xy=True)
    d["x0"], d["y0"] = tr.transform(d.x0.to_numpy(), d.y0.to_numpy())
    d["x1"], d["y1"] = tr.transform(d.x1.to_numpy(), d.y1.to_numpy())
    return d[start.dt.dayofweek < 5]


def read_network(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(nodes: id, x, y; links: id, from, to, length, freespeed) of a MATSim network file."""
    nodes, links = [], []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if "<node " in line:
                nodes.append([_ATTR[k].search(line).group(1) for k in ("id", "x", "y")])
            elif "<link " in line:
                links.append(
                    [
                        _ATTR[k].search(line).group(1)
                        for k in ("id", "from", "to", "length", "freespeed")
                    ]
                )
    n = pd.DataFrame(nodes, columns=["id", "x", "y"]).astype({"x": float, "y": float})
    lk = pd.DataFrame(links, columns=["id", "from", "to", "length", "freespeed"])
    return n, lk.astype({"length": float, "freespeed": float})


def section_ratios(
    drives: pd.DataFrame, nodes: pd.DataFrame, links: pd.DataFrame, min_drives: int
) -> pd.DataFrame:
    """Per measured section and direction: speed driven / free speed of the same path in the network."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra

    ix = {k: i for i, k in enumerate(nodes.id)}
    e = links.assign(f=links["from"].map(ix), t=links["to"].map(ix))
    e = e.sort_values("length").drop_duplicates(["f", "t"])
    n = len(nodes)
    length = csr_matrix((np.maximum(e.length, 1e-2), (e.f, e.t)), shape=(n, n))
    free = csr_matrix((e.length / e.freespeed, (e.f, e.t)), shape=(n, n))
    x, y = nodes.x.to_numpy(), nodes.y.to_numpy()
    rows = []
    for (polygon, way), d in drives.groupby(["polygon", "dir"]):
        if len(d) < min_drives:
            continue
        ax, ay, bx, by = d[["x0", "y0", "x1", "y1"]].median()
        da, db = np.hypot(x - ax, y - ay), np.hypot(x - bx, y - by)
        if max(da.min(), db.min()) > SNAP_M:
            continue
        a, b = np.argsort(da)[:CANDIDATES], np.argsort(db)[:CANDIDATES]
        dist, before = dijkstra(length, indices=a, return_predecessors=True)
        off = np.abs(dist[:, b] - d.dist.median())
        i, j = np.unravel_index(np.argmin(off), off.shape)
        if not off[i, j] <= LENGTH_TOL * d.dist.median():
            continue
        v, seconds = b[j], 0.0
        while v != a[i]:
            u = before[i, v]
            seconds += free[u, v]
            v = u
        if not seconds:
            continue
        net = dist[i, b[j]] / seconds
        rows.append(
            {
                "section": polygon,
                "dir": way,
                "drives": len(d),
                "x": (ax + bx) / 2,
                "y": (ay + by) / 2,
                "length_m": dist[i, b[j]],
                "network_ms": net,
                "ratio": d.dist.sum() / d.time_s.sum() / net,
            }
        )
    return pd.DataFrame(rows)


def factors(sections: pd.DataFrame, centre, edges_m, max_limit_ms: float):
    """Median ratio per distance band, at most 1. `edges_m`: inner band edges, the last band is open."""
    s = sections[sections.network_ms <= max_limit_ms]
    band = np.digitize(np.hypot(s.x - centre[0], s.y - centre[1]), edges_m)
    out = []
    for k in range(len(edges_m) + 1):
        r = s.ratio[band == k]
        if r.empty:
            raise ValueError(f"no measured section in distance band {k}")
        out.append(
            {
                "from_m": 0 if k == 0 else edges_m[k - 1],
                "sections": len(r),
                "q25": r.quantile(0.25),
                "median": r.median(),
                "q75": r.quantile(0.75),
                "factor": min(1.0, r.median()),
            }
        )
    return pd.DataFrame(out)


def write_network(
    src: Path, out: Path, centre, edges_m, factor: list[float], max_limit_ms: float
) -> int:
    """Copy of the network with scaled free speeds. Returns the number of links changed."""
    xy, changed = {}, 0
    with (
        gzip.open(src, "rt", encoding="utf-8") as f,
        gzip.open(out, "wt", encoding="utf-8") as g,
    ):
        for line in f:
            if "<node " in line:
                i, x, y = (_ATTR[k].search(line).group(1) for k in ("id", "x", "y"))
                xy[i] = (float(x), float(y))
            elif "<link " in line:
                a, b = (xy[_ATTR[k].search(line).group(1)] for k in ("from", "to"))
                m = _ATTR["freespeed"].search(line)
                v = float(m.group(1))
                r = math.hypot(
                    (a[0] + b[0]) / 2 - centre[0], (a[1] + b[1]) / 2 - centre[1]
                )
                k = factor[int(np.digitize(r, edges_m))]
                if v <= max_limit_ms and k != 1:
                    line = f"{line[: m.start(1)]}{v * k:.3f}{line[m.end(1) :]}"
                    changed += 1
            g.write(line)
    return changed


def centre_of(counts: pd.DataFrame, area: str) -> tuple[float, float]:
    """Mean position of the count points of one area."""
    p = counts[counts.area == area].drop_duplicates("point_id")[["x2180", "y2180"]]
    return float(p.x2180.mean()), float(p.y2180.mean())


def build(s, src: Path, out: Path) -> pd.DataFrame:
    """Write `out` (network), and next to it the measured sections and the factors."""
    c = s["network_speeds"]
    counts = pd.read_csv(s.path(s["targets"]["dir"]) / "targets" / "counts.csv")
    centre, limit = centre_of(counts, c["centre_area"]), c["max_limit_kmh"] / 3.6 + 0.05
    drives = read_drives(s.path(c["drives"]))
    drives = drives[drives.hour.between(c["hours"][0], c["hours"][1])]
    sections = section_ratios(drives, *read_network(src), c["min_drives"])
    f = factors(sections, centre, c["band_edges_m"], limit)
    out.parent.mkdir(parents=True, exist_ok=True)
    changed = write_network(src, out, centre, c["band_edges_m"], list(f.factor), limit)
    sections.to_csv(out.parent / "speed_sections.csv", index=False)
    f.to_csv(out.parent / "speed_factors.csv", index=False)
    (out.parent / "network_speeds.json").write_text(
        json.dumps(
            {
                "source": str(src),
                "centre": centre,
                "settings": dict(c),
                "links_changed": changed,
            },
            indent=2,
        )
    )
    return f
