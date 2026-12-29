"""Report data for one run against KBR 2024, as plain DataFrames, and the verdicts drawn from them.

Mode shares come from `scorer`, so they are the ones the calibration loop and `wroclaw-calib score` see.
Volumes are scaled to the full population by 1 / sample; shares, distances and times are not scaled.
Nothing here writes files.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import background, counts, manifest, schema, scorer, traffic, validity, verdict

PCT = 100.0
HOURS = traffic.HOURS


@dataclass
class Report:
    run_dir: Path
    run_id: str
    sample: float
    modes: list[str]
    resident: str  # subpopulation value of residents
    details: list[tuple[str, str]]  # run details, label and value
    verdicts: list[verdict.Verdict]
    shares: pd.DataFrame  # mode, kbr_pct, model_pct, diff_pp, tolerance_pp
    iterations: pd.DataFrame  # iteration, <mode>
    cliff_pp: float | None
    hours: (
        pd.DataFrame
    )  # mode (or "all"), hour, model_pct, kbr_pct, model_trips, kbr_trips
    hour_summary: pd.DataFrame  # mode, misplaced_pct, peak_model, peak_kbr
    distance: pd.DataFrame  # distance_table plus straight-line speeds
    bands: pd.DataFrame  # mode, band_km, model_share, kbr_share
    mode_facts: pd.DataFrame  # mode, on_network, access, wait_min, speed_kmh
    departures: pd.DataFrame  # hour, one column per subpopulation, full population
    background_mix: (
        pd.DataFrame | None
    )  # hour x type of background trip, full population
    on_road: pd.DataFrame  # time, cars
    trip_ends: dict[str, pd.DataFrame]  # start | end -> hexagons
    links: pd.DataFrame  # link, x0, y0, x1, y1, day, h07, h15, peak_hour, vc_pct
    link_mismatch: float  # see traffic.Links.daily_mismatch
    unmatched_legs: int
    count_directions: pd.DataFrame | None
    count_hours: pd.DataFrame | None
    count_areas: pd.DataFrame | None
    volume_ranges: pd.DataFrame | None  # see `volume_ranges`
    hours_from_matsim: bool  # hourly volumes at the counts: MATSim's own, else rebuilt


def sample_size(run_dir: Path, given: float | None = None) -> float:
    """Sample of the population: `given`, else from the plans file name (plans_10pct -> 0.1).

    Not from flowCapacityFactor: at 1% that is also tuned, so it need not equal the sample.
    """
    if given is not None:
        if not 0 < given <= 1:
            raise ValueError(f"--sample must be above 0 and at most 1, got {given:g}")
        return given
    plans = manifest._config_param(
        scorer._find(run_dir, "output_config.xml"), "plans", "inputPlansFile"
    )
    m = re.search(r"(\d+(?:\.\d+)?)pct", Path(plans or "").name)
    if not m or not 0 < float(m.group(1)) <= 100:
        raise ValueError(
            f"sample size not in the plans file name ({plans}); give it with --sample, e.g. --sample 0.1"
        )
    return float(m.group(1)) / PCT


# ---------------------------------------------------------------- shares


def share_table(shares: pd.Series, target: pd.Series, tol: dict) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "mode": target.index,
            "kbr_pct": PCT * target.to_numpy(),
            "model_pct": PCT * shares[target.index].to_numpy(),
            "diff_pp": PCT * (shares[target.index] - target).to_numpy(),
            "tolerance_pp": [verdict.tolerance_pp(t, tol) for t in target],
        }
    )


def iteration_table(run_dir: Path, s, modes: list[str]) -> pd.DataFrame:
    """Residents' shares (%) at every iteration that wrote a trips file."""
    it = scorer.iteration_mode_shares(run_dir, s, residents_only=True)
    if it.empty:
        return pd.DataFrame(columns=["iteration", *modes])
    t = it.pivot(index="iteration", columns="mode_group", values="share") * PCT
    return t.reindex(columns=modes).rename_axis(columns=None).reset_index()


def cliff(
    it: pd.DataFrame, switch_off: int | None, last: int, modes: list[str]
) -> float | None:
    """Largest change of a mode's share (pp) from the iteration where innovation is switched off to the
    last one. None if innovation is never switched off or either iteration has no trips file."""
    d = it.set_index("iteration")[modes]
    if (
        switch_off is None
        or switch_off >= last
        or not {switch_off, last} <= set(d.index)
    ):
        return None
    return float((d.loc[last] - d.loc[switch_off]).abs().max())


# ---------------------------------------------------------------- hours


def hour_table(
    trips: pd.DataFrame, modes: list[str], kbr: pd.DataFrame | None, scale: float
) -> pd.DataFrame:
    """Departures per hour, per mode and for all modes; hours after midnight count as 0, 1, ...

    KBR cells hidden for too few trips are empty.
    """
    hour = (traffic.seconds(trips.dep_time) // 3600).astype(int) % HOURS
    model = pd.crosstab(hour, trips.main_mode)
    model = model.reindex(index=range(HOURS), columns=modes, fill_value=0)
    model["all"] = model.sum(axis=1)
    if kbr is not None:
        k = kbr.set_index("hour").reindex(range(HOURS))
        kbr_n = k.reindex(columns=modes).mul(k.weighted_trips / PCT, axis=0)
        kbr_n["all"] = k.weighted_trips
    else:
        kbr_n = pd.DataFrame(np.nan, index=model.index, columns=model.columns)
    return pd.concat(
        [
            pd.DataFrame(
                {
                    "mode": m,
                    "hour": range(HOURS),
                    "model_pct": PCT * model[m] / max(model[m].sum(), 1),
                    "kbr_pct": PCT * kbr_n[m] / kbr_n[m].sum(),
                    "model_trips": model[m] * scale,
                    "kbr_trips": kbr_n[m],
                }
            )
            for m in ["all", *modes]
        ],
        ignore_index=True,
    )


def hour_summary(hours: pd.DataFrame) -> pd.DataFrame:
    """Share of departures in the wrong hour (half the sum of |model - KBR|) and the peak hours.

    A hidden KBR cell counts as 0, which raises the share a little.
    """
    rows = []
    for m, d in hours.groupby("mode", sort=False):
        known = d.kbr_pct.notna().any()
        d = d.set_index("hour")
        gap = (d.model_pct - d.kbr_pct.fillna(0)).abs().sum() / 2
        rows.append(
            {
                "mode": m,
                "misplaced_pct": gap if known else None,
                "peak_model": int(d.model_pct.idxmax()),
                "peak_kbr": int(d.kbr_pct.idxmax()) if known else None,
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- distances and times


def mode_facts(cfg: Path, trips: pd.DataFrame, modes: list[str]) -> pd.DataFrame:
    """What each mode's travel time is made of: driven on the network or teleported, access legs, waiting."""
    root = ET.parse(cfg).getroot()
    main = manifest._config_param(cfg, "qsim", "mainMode") or ""
    network = {m.strip() for m in main.split(",")}
    speed = {}
    for p in root.iterfind(".//parameterset[@type='teleportedModeParameters']"):
        v = {q.get("name"): q.get("value") for q in p.findall("param")}
        if v.get("teleportedModeSpeed") not in (None, "null"):
            speed[v["mode"]] = 3.6 * float(v["teleportedModeSpeed"])
    rows = []
    for m in modes:
        d = trips[trips.main_mode == m]
        rows.append(
            {
                "mode": m,
                "on_network": m in network,
                "access": bool((d.modes != m).any()),
                "wait_min": validity.minutes(d.wait_time).mean() if len(d) else None,
                "speed_kmh": None if m in network else speed.get(m),
            }
        )
    return pd.DataFrame(rows)


def constants(cfg: Path, group: str) -> dict[str, float]:
    """Mode constants for `group`, or for the default subpopulation if the config has none for it."""
    found = {}
    for p in (
        ET.parse(cfg).getroot().iterfind(".//parameterset[@type='scoringParameters']")
    ):
        sub = {q.get("name"): q.get("value") for q in p.findall("param")}.get(
            "subpopulation"
        )
        found[sub] = {
            v["mode"]: float(v["constant"])
            for q in p.findall("parameterset[@type='modeParams']")
            for v in [{x.get("name"): x.get("value") for x in q.findall("param")}]
        }
    return found.get(group) or found.get("null") or found.get(None) or {}


# ---------------------------------------------------------------- build


def volume_ranges(
    hours: pd.DataFrame, s, low: pd.DataFrame | None = None
) -> pd.DataFrame:
    """area, hour, counted, low, high, status: model / count at both ends of what the background cars may be.

    `hours`: the `hours` table of counts.compare plus `background`, the background cars among the simulated.
    `low`: the same for another run that has no background inside the city at the peaks. The residents of this run are
    slowed down by its background and drive less, so without `low` the lower end is too low.
    At the peaks nobody knows how many of the missing cars drive inside the city, so `low` leaves the background out there.
    In the anchor hours it is fitted, and at the cordon it is measured: both ends are the sum. The anchor hours are
    fixed in the YAML, not taken from the run: the background slows the residents down and would so widen its own anchor.
    """
    rules, (first, last) = s["report"], s["volumes"]["hours"]
    names = pd.Index(sorted(hours.area.unique()), name="area")
    every = pd.MultiIndex.from_product([names, range(first, last + 1)], names=["area", "hour"])  # fmt: skip

    def sums(h):
        g = h.dropna(subset=["simulated"]).groupby(["area", "hour"])
        return g[["counted", "simulated", "background"]].sum().reindex(every).reset_index()  # fmt: skip

    t = sums(hours)
    quiet = t if low is None else sums(low)
    counted = t.counted.where(t.counted > 0)
    fixed = t.hour.isin(rules["anchor_hours"]) | t.area.isin(
        s["targets"]["counts"]["gateway_areas"]
    )
    # rebuilt background against MATSim's own totals can be a little off
    alone = (quiet.simulated - quiet.background).clip(lower=0)
    t["high"] = t.simulated / counted
    t["low"] = t.high.where(fixed, alone / counted)
    t["status"] = [
        verdict.hour_status(lo, hi, rules["ratio_band"])
        for lo, hi in zip(t.low, t.high)
    ]
    return t[["area", "hour", "counted", "low", "high", "status"]]


def link_table(lk: traffic.Links, scale: float) -> pd.DataFrame:
    """Volumes per link for the map; vc_pct is the busiest hour against the capacity in the network."""
    h = lk.hourly * scale
    capacity = lk.table.capacity.to_numpy(float)
    return pd.DataFrame(
        {
            **{c: lk.table[c] for c in ("link", "x0", "y0", "x1", "y1")},
            "day": h.sum(axis=1).round(),
            "h07": h[:, 7].round(),
            "h15": h[:, 15].round(),
            "peak_hour": h.argmax(axis=1),
            "vc_pct": np.round(PCT * h.max(axis=1) / capacity, 1),
        }
    )


def _details(run_dir: Path, cfg: Path, info: dict, sample: float, s) -> list:
    def param(module, name):
        return manifest._config_param(cfg, module, name) or "?"

    asc = constants(cfg, s["population"]["value"])
    off = info["innovation_switch_off_iteration"]
    return [
        ("Run", info["run_id"]),
        ("Katalog", str(run_dir.resolve())),
        (
            "Próba",
            f"{PCT * sample:g}% (liczby aut i podróży mnożone przez {1 / sample:g})",
        ),
        ("Seed", param("global", "randomSeed")),
        (
            "Iteracje",
            f"{info['iteration']}, innowacje wyłączone po {off if off is not None else '-'}",
        ),
        ("flowCapacityFactor", param("qsim", "flowCapacityFactor")),
        ("storageCapacityFactor", param("qsim", "storageCapacityFactor")),
        (
            "Stałe (ASC)",
            ", ".join(f"{m} {asc[m]:.3f}" for m in s["modes"] if m in asc) or "?",
        ),
        ("Zmienność preferencji (sigma)", param("tasteVariation", "sigma")),
    ]


def low_run_hours(run_dir: Path, s, counted: pd.DataFrame) -> pd.DataFrame:
    """The `low` table of `volume_ranges` from a finished run."""
    links, cars = background.read_run(run_dir, s)
    own = background.counted_by_matsim(run_dir, links)
    total = sum(cars.values()) if own is None else own
    scale = 1 / sample_size(run_dir)
    extra = cars.get(background.NAME, np.zeros((len(links), HOURS)))
    _, h = counts.compare(counted, links, total, scale, counts.reviewed(s))
    _, b = counts.compare(counted, links, extra, scale, counts.reviewed(s))
    return h.assign(background=b.simulated)


def build(
    run_dir: Path,
    s,
    target_path: Path,
    sample: float | None = None,
    progress=print,
    low_run: Path | None = None,
) -> Report:
    """`low_run`: run that gives the lower end of the volumes at the peaks, see `volume_ranges`."""
    run_dir, rules = Path(run_dir), s["report"]
    modes, tol, band = (
        list(s["modes"]),
        s["calibration"]["tolerance"],
        rules["ratio_band"],
    )
    cfg = scorer._find(run_dir, "output_config.xml")
    info = scorer.run_info(run_dir)
    sample = sample_size(run_dir, sample)
    scale = 1 / sample
    aux = Path(target_path).parent.parent / "aux"

    progress("podróże")
    tgt = schema.read_mode_share_target(target_path)
    target = (
        tgt[tgt.population == s["population"]["name"]].set_index("mode_group").share
    )
    trips, persons = scorer.read_trips(run_dir, s, residents_only=True)
    met = scorer.shares_from_trips(
        trips, persons, s, info["run_id"], info["iteration"], s["population"]["name"]
    )
    shares = share_table(met.set_index("mode_group").share, target[modes], tol)
    iterations = iteration_table(run_dir, s, modes)

    by_hour = aux / "mode_group_shares_by_hour.csv"
    hours = hour_table(
        trips, modes, pd.read_csv(by_hour) if by_hour.exists() else None, scale
    )
    summary = hour_summary(hours)
    car_gap = summary.set_index("mode").misplaced_pct.get("car")

    distance = validity.distance_table(
        trips, info["run_id"], modes, pd.read_csv(aux / "distance_duration_by_mode.csv")
    )
    distance["speed_kmh"] = 60 * distance.dist_km_mean / distance.dur_min_mean
    distance["kbr_speed_kmh"] = (
        60 * distance.kbr_dist_km_mean / distance.kbr_dur_min_mean
    )
    bands = validity.band_table(
        trips, modes, pd.read_csv(aux / "distance_bands_by_mode.csv")
    )

    progress("trasy aut")
    everyone = pd.read_csv(
        scorer._find(run_dir, "output_persons.csv.gz"), sep=";", low_memory=False
    )
    legs = traffic.read_car_legs(run_dir, everyone, s["population"]["column"])
    routes = traffic.selected_car_routes(scorer._find(run_dir, "output_plans.xml.gz"))
    lk = traffic.hourly_volumes(traffic.read_links(run_dir), legs, routes)

    progress("punkty pomiarowe")
    count_file = Path(target_path).parent / "counts.csv"
    directions = count_hours = areas = ranges = None
    own = background.counted_by_matsim(run_dir, lk.table)
    if count_file.exists():
        counted = pd.read_csv(count_file)
        directions, count_hours = counts.compare(
            counted,
            lk.table,
            lk.hourly if own is None else own,
            scale,
            counts.reviewed(s),
        )
        areas = counts.by_area(directions)
        extra = legs[legs.group == background.NAME]
        extra = traffic.hourly_volumes(lk.table, extra, routes).hourly
        _, of_background = counts.compare(counted, lk.table, extra, scale, counts.reviewed(s))  # fmt: skip
        ranges = volume_ranges(
            count_hours.assign(background=of_background.simulated),
            s,
            low_run_hours(Path(low_run), s, counted) if low_run else None,
        )

    ratio = distance[distance["mode"] != "all"].set_index("mode")
    needed = list(rules["caution_modes"])
    v_hours = verdict.hours(
        None if car_gap is None or pd.isna(car_gap) else car_gap / PCT,
        rules["misplaced_hours"],
    )
    v_shares = verdict.shares(shares, rules["share_caution_factor"], tol)
    v_counts = verdict.volumes(ranges, rules["handoff_hours"])
    departures = traffic.departures(legs, scale)
    if background.NAME in departures and areas is not None:
        held_out = ", ".join(s["targets"]["counts"]["validation_areas"])
        v_counts = replace(
            v_counts,
            result=f"{v_counts.result}; auta tła dopasowano do pomiarów, niezależny jest tylko {held_out}",
        )
    verdicts = [
        v_shares,
        v_hours,
        v_counts,
        verdict.ratios(
            "Średnia odległość",
            ratio.dist_ratio,
            band,
            needed,
            "Odległości i czasy",
            "każdy środek",
        ),
        verdict.ratios(
            "Średni czas podróży",
            ratio.dur_ratio,
            band,
            needed,
            "Odległości i czasy",
            "każdy środek",
        ),
        verdict.sumo(v_shares, v_hours, ratio.dist_ratio.get("car"), v_counts, band),
    ]
    size = rules["hexagon_m"]
    return Report(
        run_dir=run_dir,
        run_id=info["run_id"],
        sample=sample,
        modes=modes,
        resident=s["population"]["value"],
        details=_details(run_dir, cfg, info, sample, s)
        + (
            [(f"Run dla {verdict.LOW}", str(Path(low_run).resolve()))]
            if low_run
            else []
        ),
        verdicts=verdicts,
        shares=shares,
        iterations=iterations,
        cliff_pp=cliff(
            iterations,
            info["innovation_switch_off_iteration"],
            info["iteration"],
            modes,
        ),
        hours=hours,
        hour_summary=summary,
        distance=distance,
        bands=bands,
        mode_facts=mode_facts(cfg, trips, modes),
        departures=departures,
        background_mix=background.mix_by_hour(legs, everyone, scale),
        on_road=traffic.on_road(legs, scale),
        trip_ends={
            "start": traffic.hexagons(legs.start_x, legs.start_y, scale, size),
            "end": traffic.hexagons(legs.end_x, legs.end_y, scale, size),
        },
        links=link_table(lk, scale),
        link_mismatch=lk.daily_mismatch,
        unmatched_legs=lk.unmatched_legs,
        count_directions=directions,
        count_hours=count_hours,
        count_areas=areas,
        volume_ranges=ranges,
        hours_from_matsim=own is not None,
    )
