"""Background cars: a separate car demand for what is missing at the road counts. So far only what a finished run tells."""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import scorer, traffic

NAME = "background"
TYPES = ("inside", "in", "out", "through")
_ACT = re.compile(r'<activity type="([a-z]+)[^"]*"[^>]* x="([^"]+)" y="([^"]+)"')


# ---------------------------------------------------------------- inputs


@dataclass
class Net:
    """The links of a run as a graph, one edge per pair of nodes (the quickest link)."""

    links: pd.DataFrame
    f: np.ndarray = field(init=False)
    t: np.ndarray = field(init=False)
    n: int = field(init=False)
    x: np.ndarray = field(init=False)
    y: np.ndarray = field(init=False)

    def __post_init__(self):
        lk = self.links
        codes, names = pd.factorize(
            pd.concat([lk.from_node.astype(str), lk.to_node.astype(str)])
        )
        self.f, self.t, self.n = codes[: len(lk)], codes[len(lk) :], len(names)
        self.x, self.y = np.zeros(self.n), np.zeros(self.n)
        self.x[self.f], self.y[self.f] = lk.x0, lk.y0
        self.x[self.t], self.y[self.t] = lk.x1, lk.y1

    def main_component(self) -> np.ndarray:
        """Nodes that can all reach each other."""
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import connected_components

        g = csr_matrix((np.ones(len(self.f)), (self.f, self.t)), shape=(self.n, self.n))
        _, label = connected_components(g, directed=True, connection="strong")
        return np.flatnonzero(label == np.bincount(label).argmax())


def _linkstats(run_dir: Path) -> Path | None:
    files = Path(run_dir).glob("ITERS/it.*/*linkstats.txt.gz")
    return max(files, key=lambda p: int(p.parent.name[3:]), default=None)


def counted_by_matsim(run_dir: Path, links: pd.DataFrame) -> np.ndarray | None:
    """links x 24: cars of the sample as MATSim counted them, if the run wrote linkstats.

    The volumes rebuilt from routes put a car that queues into the wrong hour now and then.
    """
    path = _linkstats(run_dir)
    if path is None:
        return None
    cols = ["LINK"] + [f"HRS{h}-{h + 1}avg" for h in range(24)]
    d = pd.read_csv(path, sep="\t", usecols=cols, dtype={"LINK": str})
    return d.set_index("LINK").reindex(links.link)[cols[1:]].fillna(0).to_numpy(float)


def travel_times(run_dir: Path, links: pd.DataFrame) -> np.ndarray:
    """links x 24: mean travel time (s) per hour from linkstats of the last iteration."""
    path = _linkstats(run_dir)
    if path is None:
        raise FileNotFoundError(
            f"{run_dir}: no linkstats; run with linkStats.writeLinkStatsInterval and keep_iterations: true"
        )
    cols = ["LINK"] + [f"TRAVELTIME{h}-{h + 1}avg" for h in range(24)]
    d = pd.read_csv(path, sep="\t", usecols=cols, dtype={"LINK": str})
    d = d.set_index("LINK").reindex(links.link)
    free = (links.length / links.freespeed).to_numpy()
    tt = d[cols[1:]].to_numpy(float)
    return np.where(np.isfinite(tt), np.maximum(tt, free[:, None]), free[:, None])


def seconds_per_metre(cfg: Path) -> float:
    """What a metre costs a driver, in seconds of travel time, from the scoring parameters of the run."""
    import xml.etree.ElementTree as ET

    def params(e):
        return {q.get("name"): q.get("value") for q in e.findall("param")}

    for group in ET.parse(cfg).getroot().iterfind(".//parameterset[@type='scoringParameters']"):  # fmt: skip
        g = params(group)
        if g.get("subpopulation") not in (None, "null"):
            continue
        for m in group.findall("parameterset[@type='modeParams']"):
            car = params(m)
            if car["mode"] == "car":
                metre = float(car["marginalUtilityOfDistance_util_m"]) + float(
                    g["marginalUtilityOfMoney"]
                ) * float(car["monetaryDistanceRate"])
                second = float(car["marginalUtilityOfTraveling_util_hr"]) - float(
                    g["performing"]
                )
                return max(0.0, metre / (second / 3600))
    raise ValueError(f"{cfg}: no default scoring parameters for car")


def activity_places(plans: Path) -> pd.DataFrame:
    """x, y of every activity of the input plans, without the places outside the city."""
    out = []
    with gzip.open(plans, "rt", encoding="utf-8") as f:
        for line in f:
            if "<activity " in line:
                m = _ACT.search(line)
                if m and m.group(1) != "outside":
                    out.append((float(m.group(2)), float(m.group(3))))
    return pd.DataFrame(out, columns=["x", "y"])


# ---------------------------------------------------------------- places


@dataclass
class Places:
    """Trip ends: grid cells first, then the cordon links that lead into the city, then those that lead out."""

    cells: pd.DataFrame  # x, y, weight, node
    gate_in: pd.DataFrame  # link_row, node (end of the link), weight
    gate_out: pd.DataFrame  # link_row, node (start of the link), end_row, weight
    members: list[np.ndarray]  # activity places of each cell, rows of x, y


def grid(places: pd.DataFrame, net: Net, size: float, min_share: float) -> tuple:
    from scipy.spatial import cKDTree

    hexes = traffic.hexagons(places.x, places.y, 1.0, size)
    tree = cKDTree(hexes[["x", "y"]])
    cell = tree.query(places[["x", "y"]])[1]
    keep = np.flatnonzero(hexes.trips >= min_share * len(places))
    ok = net.main_component()
    nodes = cKDTree(np.c_[net.x[ok], net.y[ok]])
    rows, members = [], []
    for c in keep:
        p = places[["x", "y"]].to_numpy()[cell == c]
        centre = np.median(p, axis=0)
        rows.append((*centre, len(p), ok[nodes.query(centre)[1]]))
        members.append(p)
    return pd.DataFrame(rows, columns=["x", "y", "weight", "node"]), members


def gates(directions: pd.DataFrame, net: Net, centre) -> tuple:
    """Cordon count links, by whether they lead towards the centre. A trip out needs a link behind the count link."""
    d = directions.dropna(subset=["link_row"])
    r = d.link_row.astype(int).to_numpy()
    dist = np.hypot(net.x - centre[0], net.y - centre[1])
    inward = dist[net.t[r]] < dist[net.f[r]]
    main = set(net.main_component())
    into = [
        (i, net.t[i], w)
        for i, w in zip(r[inward], d.counted[inward])
        if net.t[i] in main
    ]
    out = []
    for i, w in zip(r[~inward], d.counted[~inward]):
        after = np.flatnonzero((net.f == net.t[i]) & (net.t != net.f[i]))
        if len(after) and net.f[i] in main:
            out.append((i, net.f[i], after[0], w))
    return (
        pd.DataFrame(into, columns=["link_row", "node", "weight"]),
        pd.DataFrame(out, columns=["link_row", "node", "end_row", "weight"]),
    )


# ---------------------------------------------------------------- pairs and link use


def seed_pattern(p: Places, decay_m: float) -> pd.DataFrame:
    """Pairs (o, d) with a type and a starting weight that sums to 1 within each type.

    Inside: weight x weight x exp(-distance / decay). To and from a gate: gate count x cell weight. Through: count x count.
    o and d number the origins (cells, gate_in) and the destinations (cells, gate_out).
    """
    c, nc = p.cells, len(p.cells)
    w = c.weight.to_numpy(float) / c.weight.sum()
    gi, go = p.gate_in.weight.to_numpy(float), p.gate_out.weight.to_numpy(float)
    dist = np.hypot(np.subtract.outer(c.x.to_numpy(), c.x.to_numpy()),
                    np.subtract.outer(c.y.to_numpy(), c.y.to_numpy()))  # fmt: skip
    inside = np.outer(w, w) * np.exp(-dist / decay_m)
    np.fill_diagonal(inside, 0)
    blocks = [
        ("inside", inside, 0, 0),
        ("in", np.outer(gi, w), nc, 0),
        ("out", np.outer(w, go), 0, nc),
        ("through", np.outer(gi, go), nc, nc),
    ]
    rows = []
    for name, m, o0, d0 in blocks:
        o, d = np.nonzero(m)
        if len(o):
            rows.append(
                pd.DataFrame(
                    {"type": name, "o": o + o0, "d": d + d0, "seed": m[o, d] / m.sum()}
                )
            )
    return pd.concat(rows, ignore_index=True)


def link_use(
    p: Places,
    pairs: pd.DataFrame,
    net: Net,
    times: np.ndarray,
    rows: dict[int, int],
    hours: range,
    per_metre: float = 0.0,
):
    """Sparse matrix (count link x hour) x (pair x hour of departure): share of the trips that pass the link then.

    `rows`: link row -> number of the count link. `per_metre`: cost of a metre in seconds, for the choice of the path.
    Departures are spread evenly over their hour.
    """
    from scipy.sparse import coo_matrix, csr_matrix
    from scipy.sparse.csgraph import dijkstra

    nc, nh = len(p.cells), len(hours)
    o_node = np.r_[p.cells.node, p.gate_in.node].astype(int)
    d_node = np.r_[p.cells.node, p.gate_out.node].astype(int)
    first = {nc + k: r for k, r in enumerate(p.gate_in.link_row)}
    last = {nc + k: r for k, r in enumerate(p.gate_out.link_row)}
    by_origin = {o: d.index.to_numpy() for o, d in pairs.groupby("o")}
    dest = pairs.d.to_numpy()
    row, col, val = [], [], []
    for hi, h in enumerate(hours):
        seconds = times[:, h]
        cost = seconds + per_metre * net.links.length.to_numpy(float)
        best = np.lexsort((cost, net.t, net.f))
        f, t = net.f[best], net.t[best]
        best = best[np.r_[True, (f[1:] != f[:-1]) | (t[1:] != t[:-1])]]
        f, t = net.f[best], net.t[best]
        g = csr_matrix((np.maximum(cost[best], 1e-3), (f, t)), shape=(net.n, net.n))
        # the link between two nodes: seconds, number of the count link
        edge = {
            (a, b): (sec, rows.get(i))
            for i, a, b, sec in zip(best, f, t, seconds[best])
        }
        starts = np.unique(o_node)
        dist, before = dijkstra(g, indices=starts, return_predecessors=True)
        for o, idx in by_origin.items():
            s = np.searchsorted(starts, o_node[o])
            reach, prev = dist[s], before[s]
            passed = _passed(prev, reach, edge, o_node[o], set(d_node[dest[idx]]))
            lead = seconds[first[o]] if o in first else 0.0
            for j in idx:
                way_s, on_way = passed[d_node[dest[j]]]
                hit = [(a, lead + sec) for a, sec in on_way]
                if o in first and first[o] in rows:
                    hit.append((rows[first[o]], 0.0))
                if dest[j] in last and last[dest[j]] in rows:
                    end = lead + way_s + seconds[last[dest[j]]]
                    hit.append((rows[last[dest[j]]], end))
                for a, sec in hit:
                    later, part = divmod(sec / 3600, 1)
                    k = hi + int(later)
                    for kk, share in ((k, 1 - part), (k + 1, part)):
                        if kk < nh and share > 0:
                            row.append(a * nh + kk)
                            col.append(j * nh + hi)
                            val.append(share)
    shape = (len(rows) * nh, len(pairs) * nh)
    return coo_matrix((val, (row, col)), shape=shape).tocsr()


def _passed(prev, reach, edge: dict, origin: int, wanted: set) -> dict:
    """node -> (seconds from the start, [(count link, seconds to its end)]) along the tree of cheapest paths."""
    done = {origin: (0.0, [])}
    for v in wanted:
        if not np.isfinite(reach[v]):
            done[v] = (0.0, [])
            continue
        way = []
        u = v
        while u not in done:
            way.append(u)
            u = prev[u]
        for u in reversed(way):
            at, before = done[prev[u]]
            sec, a = edge[(prev[u], u)]
            at += sec
            done[u] = (at, before if a is None else [*before, (a, at)])
    return done


# ---------------------------------------------------------------- fit


def geh(model, count):
    m, c = np.asarray(model, float), np.asarray(count, float)
    return np.sqrt(2 * (m - c) ** 2 / np.maximum(m + c, 1))


def share_change(table: pd.DataFrame) -> float:
    """Largest change of a type's share of the trips from one hour to the next. `table`: hour x type."""
    return table.div(table.sum(axis=1), axis=0).diff().abs().max().max()


def mix_by_hour(
    legs: pd.DataFrame, persons: pd.DataFrame, scale: float
) -> pd.DataFrame | None:
    """hour x type: departures of the background cars of a run, full population. None if it has none."""
    if "backgroundType" not in persons:
        return None
    mine = legs[legs.group == NAME]
    if mine.empty:
        return None
    kind = persons.assign(person=persons.person.astype(str)).set_index("person").backgroundType  # fmt: skip
    hour = (mine.dep_s // 3600).astype(int) % 24
    t = pd.crosstab(hour, mine.person.map(kind)) * scale
    return t.reindex(index=range(24), columns=list(TYPES), fill_value=0).rename_axis("hour")  # fmt: skip


# ---------------------------------------------------------------- command


def read_run(run_dir: Path, s) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """(links, cars of the sample per link and hour for each subpopulation) of one run."""
    persons = pd.read_csv(
        scorer._find(run_dir, "output_persons.csv.gz"), sep=";", low_memory=False
    )
    legs = traffic.read_car_legs(run_dir, persons, s["population"]["column"])
    routes = traffic.selected_car_routes(scorer._find(run_dir, "output_plans.xml.gz"))
    links = traffic.read_links(run_dir)
    return links, {
        g: traffic.hourly_volumes(links, d, routes).hourly
        for g, d in legs.groupby("group")
    }
