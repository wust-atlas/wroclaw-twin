"""Background cars: a separate car demand that fills what is missing at the road counts (`wroclaw-calib background`).

EXPERIMENTAL: neither this fit nor the one before it was accepted (docs/experiments/2026-12-28-car-volumes.md, section S).
No simulation uses it unless it is given `backgroundDemand.plansFile`. The constants must not be recalibrated with it.

This is a statistical fit. It says how many more cars per hour, on which roads, would make the simulation agree with the
counts. It does not say who drives them or why. Many patterns fit the counts equally well. The first version sized every
hour and trip type on its own and so turned into through traffic at the peaks, the only trips that miss the full streets
inside. Now

    trips(pair, hour) = size(type, hour) x share(pair within its type),

- size(type, hour) = level(type) x profile(hour), the profile between those of the counted vans and cars (`envelope`);
- the levels and the shares come only from hours in which residents and visitors are a minority of the counted cars
  (`anchor_hours`), so an excess of theirs at the peaks cannot push the background away: it shows up as an excess.
  How much background there is at the peaks is an assumption, so that excess is the upper end of a range: the scenario
  "peak-high" (`verdict.HIGH`). In "peak-low" there is none inside the city at the peaks. This fit makes only the first;
- over the day as many trips go in as out;
- through traffic is a fixed share of the cars at the cordon in every hour (`through_share`). The counts cannot tell its
  level: very different shares fit them equally well.

    volume(count link, hour) = residents and visitors (from a run) + sum over pairs and hours of trips x use of the link

`use` comes from the cheapest paths (time and distance, as in the scoring) on the hourly link travel times of the same run.
The fits minimise the sum of w (volume - count)^2 with w = 1 / count, where a count at a saturated link only pulls upwards.
The totals per area and hour are observations too, `area_weight` times as heavy. Leaving the starting pattern of the pairs
costs strength x relative entropy. Validation areas are never read (`usable`).
"""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import counts as cnt
from . import manifest, scorer, traffic

NAME = "background"
KEY = cnt.KEY
MIN_WEIGHT_COUNT = 50.0  # counts below this weigh as this
LOG_RANGE = (
    6.0  # shares stay within exp(+-6) of the starting pattern, up to a common factor
)
ROUNDS = 3  # sizes and shares are fitted in turn
STATUS = "experimental, not accepted"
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


def usable(targets: pd.DataFrame, areas: list[str], hours: range) -> pd.DataFrame:
    """Counts that the fit may see: calibration areas only, hours of the fit."""
    d = targets[(targets.split == "calibration") & targets.area.isin(areas)]
    return d[d.hour.isin(hours)]


def saturated(d: pd.DataFrame, capacity: pd.Series, share: float) -> pd.Series:
    """Hours in which cars and vans come close to the capacity: the count is throughput, not demand."""
    return d.target_d + d.target_e >= share * capacity


def split_points(d: pd.DataFrame, share: float, seed: int) -> pd.Series:
    """True for count points left out, the same share of every area."""
    rng, out = np.random.default_rng(seed), set()
    for _, p in d.drop_duplicates("point_id").sort_values("point_id").groupby("area"):
        ids = p.point_id.to_numpy()
        out |= set(rng.choice(ids, max(1, round(share * len(ids))), replace=False))
    return d.point_id.isin(out)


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


def with_totals(use, missing, count, lower_bound, group, weight: float):
    """The observations plus one per group (area and hour): the sum over its points that are not saturated."""
    from scipy.sparse import csr_matrix, vstack

    keep = np.flatnonzero(~lower_bound)
    codes, names = pd.factorize(np.asarray(group)[keep])
    g = csr_matrix((np.ones(len(keep)), (codes, keep)), shape=(len(names), len(count)))
    w = 1 / np.maximum(count, MIN_WEIGHT_COUNT)
    return (
        vstack([use, g @ use]).tocsr(),
        np.r_[missing, g @ missing],
        np.r_[w, weight / np.maximum(g @ count, MIN_WEIGHT_COUNT)],
        np.r_[lower_bound, np.zeros(len(names), bool)],
    )


def envelope(d: pd.DataFrame, gateway, base: range, hours: range):
    """(low, high), each type x hour: the profiles of counted vans and cars, 1 = their mean over the `base` hours.

    Inside: the points inside the city; the other types: the cordon (`gateway`), both directions together, because the
    tide of commuters in one direction is already in the plans. Vans follow working hours, cars also carry the
    commuters; the traffic missing from the plans is assumed to lie between them.
    """
    rows = {k: gateway if k != "inside" else ~gateway for k in TYPES}
    curves = []
    for column in ("target_e", "target_d"):
        per = pd.DataFrame(
            {k: d[on].groupby("hour")[column].sum() for k, on in rows.items()}
        )
        per = per.reindex(hours, fill_value=0.0)[list(TYPES)]
        curves.append((per / per.loc[list(base)].mean()).to_numpy().T)
    return np.minimum(*curves), np.maximum(*curves)


def anchor_hours(others, count, area, hour, share: float) -> np.ndarray:
    """Hours in which the simulated residents and visitors are below `share` of the counted cars in every area."""
    t = pd.DataFrame({"o": others, "c": count, "a": np.asarray(area), "h": np.asarray(hour)}).groupby(["a", "h"]).sum()  # fmt: skip
    worst = (t.o / t.c).groupby("h").max()
    return worst.index[worst < share].to_numpy()


def _by_type(use, kind, share, nh: int):
    """observations x (type, hour): volume per background trip of that type and hour, given the shares of the pairs."""
    from scipy.sparse import csr_matrix

    j = np.arange(len(kind) * nh)
    group = np.repeat(kind, nh) * nh + np.tile(np.arange(nh), len(kind))
    m = csr_matrix((np.repeat(share, nh), (j, group)), shape=(len(j), len(TYPES) * nh))
    return (use @ m).toarray()


def fit_sizes(a, missing, w, anchor, low, high, smooth: float = 0.0) -> np.ndarray:
    """type x hour: trips inside, in and out. First the levels, from the anchor observations; then the hours.

    `a`: result of `_by_type` for these types. The second step sees all hours, so where the counts leave no room the
    profile goes to its lower edge, and no further. `smooth` is the price of moving between the edges from one hour to
    the next. Over the day as many trips go in as out: the report on annex 3.3 counts 49.9% and 50.1%
    of the cordon traffic in the two directions (table 3.7), and drivers who leave come back.
    """
    from scipy.optimize import lsq_linear, nnls

    nk, nh = low.shape
    root = np.sqrt(w)[:, None]
    a, y = a * root, missing * root[:, 0]
    width = high - low
    # size = low x level + width x part, 0 <= part <= level
    raise_level = np.zeros((nk * nh, nk))
    for k in range(nk):
        raise_level[k * nh : (k + 1) * nh, k] = low[k]
    m = np.hstack([a[anchor] @ raise_level, a[anchor] * width.ravel()])
    # non-negative least squares; level - part - slack = 0 as heavily weighted rows
    n = nk * nh
    heavy = 1e3 * np.abs(m).max()
    tie = np.hstack([np.repeat(np.eye(nk), nh, axis=0), -np.eye(n), -np.eye(n)])
    sign = np.zeros(nk * nh)
    sign[TYPES.index("in") * nh :][:nh] = 1
    sign[TYPES.index("out") * nh :][:nh] = -1
    day = np.r_[sign @ raise_level, sign * width.ravel(), np.zeros(n)]
    left = np.vstack([np.hstack([m, np.zeros((len(m), n))]), heavy * tie, heavy * day])
    given = np.r_[y[anchor], np.zeros(len(tie) + 1)]
    level = nnls(left, given, maxiter=10_000)[0][:nk, None]
    bottom, top = (level * low).ravel(), (level * high).ravel()
    middle = np.maximum((low + high) / 2, 1e-9)
    steps = []
    for k in range(nk):
        for h in range(nh - 1):
            row = np.zeros(nk * nh)
            row[k * nh + h], row[k * nh + h + 1] = (
                -1 / middle[k, h],
                1 / middle[k, h + 1],
            )
            steps.append(np.sqrt(smooth / max(level[k, 0], 1.0)) * row)
    steps.append(30 * np.abs(a).max() * sign)
    a, y = np.vstack([a, *steps]), np.r_[y, np.zeros(len(steps))]
    x = lsq_linear(a, y, bounds=(bottom, np.maximum(top, bottom + 1e-6))).x
    return x.reshape(nk, nh)


def fit_shares(m, missing, w, lower_bound, kind, start, trips, strength: float, max_iter: int = 400):  # fmt: skip
    """Share of each pair within its type. `m`: observations x pairs, volume if the pair had all trips of its type.

    `trips`: trips per type in the fitted hours, the weight of the penalty. `lower_bound`: only a shortfall costs.
    """
    from scipy.optimize import minimize

    m_t, n = m.T.tocsr(), len(trips)

    def shares(u):
        x = start * np.exp(u)
        total = np.bincount(kind, x, n)
        return x / np.where(total > 0, total, 1)[kind]

    def cost(u):
        x = shares(u)
        r = m @ x - missing
        r = np.where(lower_bound & (r > 0), 0, r)
        ratio = np.log(np.maximum(x, 1e-300) / np.maximum(start, 1e-300))
        ratio = np.where(start > 0, ratio, 0)
        value = (w * r * r).sum() + strength * (trips[kind] * x * ratio).sum()
        slope = 2 * (m_t @ (w * r)) + strength * trips[kind] * ratio
        return value, x * (slope - np.bincount(kind, x * slope, n)[kind])

    res = minimize(
        cost,
        np.zeros(len(start)),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-LOG_RANGE, LOG_RANGE)] * len(start),
        options={"maxiter": max_iter, "maxfun": 2 * max_iter},
    )
    return shares(res.x)


def fit(use, missing, count, lower_bound, group, anchor, pairs, low, high, through, strength, area_weight, smooth=0.0):  # fmt: skip
    """(trips per pair and hour, size per type and hour). `anchor`: observations that set levels and shares.

    `through`: through trips per hour, given.
    """
    from scipy.sparse import csr_matrix

    nh = low.shape[1]
    kind = pairs.type.map({k: i for i, k in enumerate(TYPES)}).to_numpy()
    start = pairs.seed.to_numpy(float)
    obs, gap, w, lower = with_totals(use, missing, count, lower_bound, group, area_weight)  # fmt: skip
    # a total is an anchor if its observations are: groups are area and hour
    kept = np.flatnonzero(~lower_bound)
    codes, names = pd.factorize(np.asarray(group)[kept])
    of_group = np.zeros(len(names), bool)
    of_group[codes] = anchor[kept]
    on = np.r_[anchor, of_group]
    share = start
    for _ in range(ROUNDS):
        a = _by_type(obs, kind, share, nh)[~lower]
        k = TYPES.index("through") * nh  # the last type
        rest = gap[~lower] - a[:, k:] @ through
        size = fit_sizes(a[:, :k], rest, w[~lower], on[~lower], low[:-1], high[:-1], smooth)  # fmt: skip
        size = np.vstack([size, through])
        j = np.arange(len(kind) * nh)
        spread = csr_matrix((size[kind].ravel(), (j, j // nh)), shape=(len(j), len(kind)))  # fmt: skip
        used = np.flatnonzero(on)
        busy = (_by_type(obs[used], kind, share, nh) > 0).any(axis=0).reshape(size.shape)  # fmt: skip
        share = fit_shares(
            (obs @ spread).tocsr()[used], gap[used], w[used], lower[used],
            kind, start, (size * busy).sum(axis=1), strength,
        )  # fmt: skip
    return (size[kind] * share[:, None]).ravel(), size


def _forked(function, jobs: list, processes: int) -> list:
    """Results of `function` for each job, each in its own process with one thread (the fits are not worth more)."""
    import multiprocessing as mp

    def work(job, pipe):
        pipe.send(function(job))
        pipe.close()

    context, results = mp.get_context("fork"), []
    for start in range(0, len(jobs), processes):
        running = []
        for job in jobs[start : start + processes]:
            here, there = context.Pipe(duplex=False)
            child = context.Process(target=work, args=(job, there))
            child.start()
            there.close()
            running.append((child, here))
        for child, here in running:
            results.append(here.recv())
            child.join()
    return results


def geh(model, count):
    m, c = np.asarray(model, float), np.asarray(count, float)
    return np.sqrt(2 * (m - c) ** 2 / np.maximum(m + c, 1))


def error(volume, count, lower_bound) -> float:
    """Weighted squared error per observation, as in `fit`."""
    r = np.asarray(volume - count, float)
    r = np.where(lower_bound & (r > 0), 0, r)
    return float((r * r / np.maximum(count, MIN_WEIGHT_COUNT)).mean())


def area_gap(volume, count, group) -> float:
    """Mean over areas and hours of |volume / count - 1|."""
    t = pd.DataFrame({"v": volume, "c": count}).groupby(np.asarray(group)).sum()
    return float((t.v / t.c - 1).abs().mean())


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


# ---------------------------------------------------------------- agents


def draw(
    trips: np.ndarray, nh: int, sample: float, rng
) -> tuple[np.ndarray, np.ndarray]:
    """(pair, hour index) of each agent. Systematic sampling: totals per hour are met to within one agent."""
    pair, hour = [], []
    by_hour = trips.reshape(-1, nh)
    for h in range(nh):
        edges = np.cumsum(by_hour[:, h] * sample)
        n = int(np.floor(edges[-1] + rng.random()))
        at = (np.arange(n) + rng.random()) * edges[-1] / max(n, 1)
        k = np.searchsorted(edges, at, side="right").clip(0, len(edges) - 1)
        pair.append(k)
        hour.append(np.full(n, h))
    return np.concatenate(pair), np.concatenate(hour)


def write_plans(
    out: Path, p: Places, pairs, pair, hour, hours: range, net: Net, rng, crs: str
) -> int:
    nc, ids = len(p.cells), net.links.link.to_numpy()

    def cell(k):
        x, y = p.members[k][rng.integers(len(p.members[k]))]
        return f'x="{x:.1f}" y="{y:.1f}"'

    def gate(row, node):
        return f'link="{ids[row]}" x="{net.x[node]:.1f}" y="{net.y[node]:.1f}"'

    o, d = pairs.o.to_numpy()[pair], pairs.d.to_numpy()[pair]
    kind = pairs.type.to_numpy()[pair]
    dep = (np.asarray(hours)[hour] + rng.random(len(pair))) * 3600
    with gzip.open(out, "wt", encoding="utf-8") as f:
        f.write(
            '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE population SYSTEM '
            '"http://www.matsim.org/files/dtd/population_v6.dtd">\n<population>\n<attributes>\n'
            f'<attribute name="coordinateReferenceSystem" class="java.lang.String">{crs}</attribute>\n</attributes>\n'
        )
        for i in range(len(pair)):
            if o[i] < nc:
                a = cell(o[i])
            else:
                r = p.gate_in.link_row.iloc[o[i] - nc]
                a = gate(r, net.t[r])
            if d[i] < nc:
                b = cell(d[i])
            else:
                r = p.gate_out.end_row.iloc[d[i] - nc]
                b = gate(r, net.t[r])
            t = int(dep[i])
            end = f"{t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}"
            f.write(
                f'<person id="bg_{i}">\n<attributes>\n'
                f'<attribute name="subpopulation" class="java.lang.String">{NAME}</attribute>\n'
                f'<attribute name="backgroundType" class="java.lang.String">{kind[i]}</attribute>\n'
                '</attributes>\n<plan selected="yes">\n'
                f'<activity type="{NAME}" {a} end_time="{end}" />\n<leg mode="car">\n</leg>\n'
                f'<activity type="{NAME}" {b} />\n</plan>\n</person>\n'
            )
        f.write("</population>\n")
    return len(pair)


def trips_in_run(run_dir: Path, p: Places, pairs, net: Net, hours: range) -> np.ndarray:
    """Agents per pair and hour among the background cars that a run already had."""
    from scipy.spatial import cKDTree

    persons = pd.read_csv(
        scorer._find(run_dir, "output_persons.csv.gz"), sep=";", low_memory=False
    )
    kind = persons[persons.subpopulation == NAME].set_index("person").backgroundType
    t = pd.read_csv(
        scorer._find(run_dir, "output_trips.csv.gz"),
        sep=";",
        dtype={"start_link": str, "end_link": str},
        low_memory=False,
    )
    t = t[t.person.isin(kind.index)]
    kind = t.person.map(kind)
    tree = cKDTree(np.concatenate(p.members))
    cell = np.repeat(np.arange(len(p.members)), [len(m) for m in p.members])
    ids, nc = net.links.link.to_numpy(), len(p.cells)
    start = {ids[r]: nc + k for k, r in enumerate(p.gate_in.link_row)}
    end = {ids[r]: nc + k for k, r in enumerate(p.gate_out.end_row)}
    o = np.where(
        kind.isin(["in", "through"]),
        t.start_link.map(start),
        cell[tree.query(t[["start_x", "start_y"]])[1]],
    )
    d = np.where(
        kind.isin(["out", "through"]),
        t.end_link.map(end),
        cell[tree.query(t[["end_x", "end_y"]])[1]],
    )
    row = pairs.reset_index().set_index(["o", "d"])["index"]
    j = row.reindex(pd.MultiIndex.from_arrays([o, d])).to_numpy()
    h = (traffic.seconds(t.dep_time) // 3600).to_numpy() - hours[0]
    ok = np.isfinite(j) & (h >= 0) & (h < len(hours))
    at = (j[ok] * len(hours) + h[ok]).astype(int)
    return np.bincount(at, minlength=len(pairs) * len(hours)).astype(float)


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


@dataclass
class Problem:
    """Everything the fit needs from one run and the counts."""

    d: pd.DataFrame  # one row per used count direction and hour
    use: object  # sparse, rows of d x (pair x hour)
    low: np.ndarray  # type x hour, see `envelope`
    high: np.ndarray
    through: np.ndarray  # through trips per hour
    anchor: np.ndarray  # rows of d that set levels and shares
    anchors: list[int]  # their hours
    pairs: dict[
        float, pd.DataFrame
    ]  # by distance decay; only the starting weights differ
    places: Places
    net: Net
    hours: range
    missing: np.ndarray  # count - residents and visitors + correction
    correction: np.ndarray
    left_out: np.ndarray
    group: np.ndarray  # area and hour
    scale: float
    crs: str
    info: dict

    def volume(self, trips) -> np.ndarray:
        """Cars per row of d when these background trips are added to the residents and visitors."""
        return self.d.others.to_numpy() - self.correction + self.use @ trips


def prepare(s, run_dir: Path, progress=print) -> Problem:
    from .runreport import sample_size
    from .speeds import centre_of

    c, run_dir = s["background"], Path(run_dir)
    hours = range(c["hours"][0], c["hours"][1] + 1)
    nh = len(hours)
    scale = 1 / sample_size(run_dir)
    targets = pd.read_csv(s.path(s["targets"]["dir"]) / "targets" / "counts.csv")
    centre = centre_of(targets, c["centre_area"])
    progress("run")
    links, volume = read_run(run_dir, s)
    net = Net(links)
    background = volume.pop(NAME, np.zeros((len(links), 24)))
    exact = counted_by_matsim(run_dir, links)
    others = scale * (exact - background if exact is not None else sum(volume.values()))
    others = np.maximum(others, 0)

    d = usable(targets, c["areas"], hours)
    points = d.drop_duplicates(KEY)[[*KEY, "area", "x2180", "y2180"]]
    m = cnt.match_points(points, links, cnt.reviewed(s))
    m["counted"] = d.groupby(KEY).target_d.sum().reindex(pd.MultiIndex.from_frame(m[KEY])).to_numpy()  # fmt: skip
    m = m[m.link_row >= 0]
    cordon = m[m.area.isin(s["targets"]["counts"]["gateway_areas"])]
    m = m[m.doubt == ""]
    d = d.merge(m[[*KEY, "link_row"]], on=KEY)
    d["lower_bound"] = saturated(
        d, links.capacity.to_numpy()[d.link_row], c["saturated_share"]
    )
    d["others"] = others[d.link_row, d.hour]
    rows = {r: i for i, r in enumerate(sorted(m.link_row.unique()))}
    d["row"] = d.link_row.map(rows) * nh + d.hour - hours[0]

    progress("pairs and link use")
    plans = manifest._config_param(
        scorer._find(run_dir, "output_config.xml"), "plans", "inputPlansFile"
    )
    places = activity_places(Path(plans))
    cells, members = grid(places, net, c["cell_m"], c["min_cell_share"])
    p = Places(cells, *gates(cordon, net, centre), members)
    times = travel_times(run_dir, links)
    pairs = {decay: seed_pattern(p, decay) for decay in c["decay_m"]}
    # the pairs and their paths do not depend on the decay, only the starting weights do
    per_metre = seconds_per_metre(scorer._find(run_dir, "output_config.xml"))
    use = link_use(p, pairs[c["decay_m"][0]], net, times, rows, hours, per_metre)
    use = use[d.row.to_numpy()]
    left_out = split_points(d, c["left_out_share"], c["left_out_seed"]).to_numpy()
    count, base = d.target_d.to_numpy(float), d.others.to_numpy()
    correction = np.zeros(len(d))
    placed = 0.0
    if background.any():
        old = trips_in_run(run_dir, p, pairs[c["decay_m"][0]], net, hours)
        placed = float(old.sum())
        correction = scale * (use @ old - background[d.link_row, d.hour])
    missing = count - base + correction
    group = (d.area + d.hour.astype(str)).to_numpy()
    base_hours = range(c["base_hours"][0], c["base_hours"][1] + 1)
    gateway = d.area.isin(s["targets"]["counts"]["gateway_areas"])
    low, high = envelope(d, gateway, base_hours, hours)
    cordon_cars = d[gateway].groupby("hour").target_d.sum().reindex(hours, fill_value=0)
    through = c["through_share"] * cordon_cars.to_numpy(float) / 2
    anchors = anchor_hours(base, count, d.area, d.hour, c["anchor_share"])  # fmt: skip
    anchor = d.hour.isin(anchors).to_numpy()
    crs = manifest._config_param(
        scorer._find(run_dir, "output_config.xml"), "global", "coordinateSystem"
    )
    info = {
        "run": str(run_dir.resolve()),
        "background_agents_in_run": placed,
        "seconds_per_metre": per_metre,
        "cells": len(cells),
        "gates": [len(p.gate_in), len(p.gate_out)],
        "count_directions": len(m),
        "saturated_hours": int(d.lower_bound.sum()),
        "anchor_hours": [int(h) for h in anchors],
    }
    return Problem(d, use, low, high, through, anchor, [int(h) for h in anchors], pairs, p, net, hours, missing, correction, left_out, group, scale, crs, info)  # fmt: skip


def build(s, run_dir: Path, out: Path, progress=print):
    """Fit the background cars to what is missing in `run_dir` and write plans, fit and summary to `out`.

    If the run already had background cars, they are replaced. The difference between the volumes they had in the
    simulation and those that `link_use` gives for the same trips is added to what is missing, because simulated
    cars do not all take the cheapest path.
    """
    import scipy.optimize  # noqa: F401  loaded first, or the limit misses its thread pool
    from threadpoolctl import threadpool_limits

    threadpool_limits(1)  # more threads only slow down the vector operations of the fit
    c, out = s["background"], Path(out)
    out.mkdir(parents=True, exist_ok=True)
    q = prepare(s, run_dir, progress)
    d, nh, count = q.d, len(q.hours), q.d.target_d.to_numpy(float)
    low, left = d.lower_bound.to_numpy(), q.left_out

    def solve(decay, strength, keep):
        return fit(
            q.use[keep], q.missing[keep], count[keep], low[keep], q.group[keep], q.anchor[keep],
            q.pairs[decay], q.low, q.high, q.through, strength, c["area_weight"], c["smooth"],
        )  # fmt: skip

    progress("strength and decay on the left-out points in the anchor hours")
    test, train = left & q.anchor, ~left & q.anchor
    grid_jobs = [(decay, strength) for decay in c["decay_m"] for strength in c["strength"]]  # fmt: skip
    fits = _forked(lambda job: solve(*job, ~left), grid_jobs, c["processes"])
    results = []
    for (decay, strength), (x, _) in zip(grid_jobs, fits):
        v = q.volume(x)
        results.append(
            {
                "decay_m": decay,
                "strength": strength,
                "error_fitted": error(v[train], count[train], low[train]),
                "error_left_out": error(v[test], count[test], low[test]),
                "error_left_out_no_background": error(
                    d.others.to_numpy()[test], count[test], low[test]
                ),
                "error_left_out_all_hours": error(v[left], count[left], low[left]),
                "area_gap_left_out": area_gap(v[test], count[test], q.group[test]),
                "trips": x.sum(),
            }
        )
        progress(json.dumps({a: round(b, 2) for a, b in results[-1].items()}))
    best = min(results, key=lambda r: r["error_left_out"])
    pairs = q.pairs[best["decay_m"]]
    trips, size = solve(best["decay_m"], best["strength"], np.ones(len(d), bool))
    d["fitted"] = q.volume(trips)

    progress("agents")
    rng = np.random.default_rng(c["sampling_seed"])
    pair, hour = draw(trips, nh, 1 / q.scale, rng)
    n = write_plans(out / "background_plans.xml.gz", q.places, pairs, pair, hour, q.hours, q.net, rng, q.crs)  # fmt: skip
    np.savez_compressed(out / "fit.npz", trips=trips)
    pd.DataFrame(results).to_csv(out / "strength.csv", index=False)
    d.to_csv(out / "fitted_counts.csv", index=False)
    table = pd.DataFrame(size.T, index=pd.Index(q.hours, name="hour"), columns=TYPES)
    table.round(0).to_csv(out / "trips_by_hour.csv")
    info = q.info | {
        "status": STATUS,
        "settings": dict(c),
        "decay_m": best["decay_m"],
        "strength": best["strength"],
        "agents": n,
        "trips": round(float(trips.sum())),
        "largest_share_change": round(float(share_change(table)), 3),
    }
    (out / "background.json").write_text(json.dumps(info, indent=2))
    return info
