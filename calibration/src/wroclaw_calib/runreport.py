"""Run report data: everything the SimWrapper dashboards show, as plain DataFrames.

All mode shares come from `scorer` (matsim.calibration.analysis with the settings' resident and
mode filters), so the numbers are the ones the calibration loop and `wroclaw-calib score` see.
Nothing here writes into run directories; `simwrapper.write` turns a `Report` into files.

Inputs it understands:
  - a run directory (holds *output_config.xml and *output_trips.csv.gz),
  - a session directory with runs/<run>/,
  - a calibration workdir (calib.db, runs/NNN) or a session with one below it (e.g. cal/).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import manifest, schema, scorer

PCT = 100.0


@dataclass
class Run:
    dir: Path
    run_id: str
    group: str  # runs that differ only by seed share a group
    arm: str  # experiment arm (first token of the run id) or study name for trials
    kind: str = "run"  # run | trial


@dataclass
class Study:
    name: str
    db: Path
    workdir: Path


@dataclass
class Report:
    sources: list[Path]
    modes: list[str]
    target: pd.Series  # mode -> share (0..1)
    runs: list[Run]
    skipped: list[tuple[Path, str]]
    summary: pd.DataFrame  # one row per run
    iterations: dict[
        str, pd.DataFrame
    ]  # run_id -> iteration, <mode>_all, <mode>_res (pct)
    groups: pd.DataFrame  # seed groups: mean/sd of diff pp
    distance: pd.DataFrame  # run, mode, sim vs KBR distance and duration
    visitors: pd.DataFrame  # run, subpopulation summary
    trials: dict[str, pd.DataFrame] = field(
        default_factory=dict
    )  # study -> trial table


# ---------------------------------------------------------------- discovery


def _is_run(d: Path) -> bool:
    return bool(list(d.glob("*output_config.xml")))


def _complete(d: Path) -> str | None:
    """None if the run has the final outputs the report needs, else why not."""
    for n in scorer.OUTPUTS:
        if not (list(d.glob(f"*.{n}")) or (d / n).exists()):
            return f"no {n} (run unfinished or failed)"
    return None


def group_of(run_id: str) -> str:
    """Run id without a trailing seed tag: C003-s20261122 -> C003, A1-bm0.10-s2 -> A1-bm0.10."""
    return re.sub(r"-s\d+$", "", run_id)


def arm_of(run_id: str) -> str:
    return run_id.split("-", 1)[0]


def discover(
    paths: list[Path],
) -> tuple[list[Run], list[Study], list[tuple[Path, str]]]:
    runs, studies, skipped = [], [], []

    def add_run(d: Path, kind: str = "run", arm: str | None = None):
        why = _complete(d)
        if why:
            skipped.append((d, why))
            return
        rid = scorer.run_info(d)["run_id"]
        if kind == "trial":
            runs.append(
                Run(d, f"trial-{rid}", "calibration trials", arm or "calibration", kind)
            )
        else:
            runs.append(Run(d, rid, group_of(rid), arm_of(rid), kind))

    def add_workdir(w: Path):
        for db in sorted(w.glob("*.db")):
            studies.append(Study(db.stem, db, w))
            for d in sorted((w / "runs").glob("*")):
                if d.is_dir() and _is_run(d):
                    add_run(d, "trial", db.stem)

    for p in map(Path, paths):
        if _is_run(p):
            add_run(p)
        elif list(p.glob("*.db")):
            add_workdir(p)
        else:
            for d in sorted((p / "runs").glob("*")):
                if d.is_dir() and _is_run(d):
                    add_run(d)
                elif d.is_dir():
                    skipped.append(
                        (d, "no output_config.xml (run not started or not finished)")
                    )
            for w in sorted(
                c for c in p.iterdir() if c.is_dir() and list(c.glob("*.db"))
            ):
                add_workdir(w)
    return runs, studies, skipped


# ---------------------------------------------------------------- per run


def _modestats(run_dir: Path, modes: list[str]) -> pd.DataFrame:
    """All-agents shares per iteration from MATSim's modestats.csv (every iteration, all subpopulations)."""
    hits = sorted(run_dir.glob("*modestats.csv"))
    hits = [
        h
        for h in hits
        if not h.name.endswith(("ph_modestats.csv", "pkm_modestats.csv"))
    ]
    if not hits:
        return pd.DataFrame(columns=["iteration", *modes])
    df = pd.read_csv(hits[0], sep=";")
    for m in modes:
        df[m] = PCT * df.get(m, 0.0)
    return df[["iteration", *modes]]


def iteration_table(
    run_dir: Path, s, modes: list[str], target: pd.Series
) -> pd.DataFrame:
    """iteration, <mode>_res (residents, iterations with a trips file), <mode>_all (modestats), <mode>_target."""
    allag = _modestats(run_dir, modes).rename(columns={m: f"{m}_all" for m in modes})
    res = scorer.iteration_mode_shares(run_dir, s, residents_only=True)
    if len(res):
        res = (
            res.assign(share=PCT * res.share)
            .pivot(index="iteration", columns="mode_group", values="share")
            .reindex(columns=modes)
            .rename(columns={m: f"{m}_res" for m in modes})
            .reset_index()
        )
        df = allag.merge(res, on="iteration", how="outer")
    else:
        df = allag.assign(**{f"{m}_res": math.nan for m in modes})
    for m in modes:
        df[f"{m}_target"] = PCT * target[m]
    return df.sort_values("iteration").reset_index(drop=True)


def cliff(
    it: pd.DataFrame, switch_off: int | None, last: int, modes: list[str], col: str
) -> float | None:
    """Largest change of any mode's share (pp) from the switch-off iteration to the final iteration:
    the snap when innovation is switched off. None if either iteration has no shares (e.g. no trips file)."""
    if switch_off is None or switch_off >= last:
        return None
    cols = [f"{m}_{col}" for m in modes]
    d = it.dropna(subset=cols)
    before, after = d[d.iteration == switch_off], d[d.iteration == last]
    if before.empty or after.empty:
        return None
    b, a = before.iloc[-1], after.iloc[0]
    return round(max(abs(a[c] - b[c]) for c in cols), 2)


def _minutes(t: pd.Series) -> pd.Series:
    return pd.to_timedelta(t).dt.total_seconds() / 60


def distance_table(
    trips: pd.DataFrame, run_id: str, modes: list[str], kbr: pd.DataFrame
) -> pd.DataFrame:
    """Residents' trips: straight-line distance (km) and travel time (min) per main mode vs KBR.

    KBR `odleglosc` is the straight line between zone centroids, so the model side is
    `euclidean_distance`, not the longer `traveled_distance`.
    """
    t = trips.assign(
        dist_km=trips.euclidean_distance / 1000, dur_min=_minutes(trips.trav_time)
    )
    rows = []
    k = kbr.set_index("grp")
    for m in [*modes, "all"]:
        d = t if m == "all" else t[t.main_mode == m]
        kb = k.loc[m] if m in k.index else None
        rows.append(
            {
                "run": run_id,
                "mode": m,
                "n_trips": len(d),
                "dist_km_mean": d.dist_km.mean(),
                "kbr_dist_km_mean": None if kb is None else kb.dist_km_wmean,
                "dist_km_median": d.dist_km.median(),
                "kbr_dist_km_median": None if kb is None else kb.dist_km_wmedian,
                "dur_min_mean": d.dur_min.mean(),
                "kbr_dur_min_mean": None if kb is None else kb.dur_min_wmean,
                "dur_min_median": d.dur_min.median(),
                "kbr_dur_min_median": None if kb is None else kb.dur_min_wmedian,
            }
        )
    df = pd.DataFrame(rows)
    df["dist_ratio"] = df.dist_km_mean / df.kbr_dist_km_mean
    df["dur_ratio"] = df.dur_min_mean / df.kbr_dur_min_mean
    return df.round(3)


def visitor_table(run_dir: Path, s, run_id: str) -> pd.DataFrame:
    """Per subpopulation other than residents: persons, trips, modes, distance, final executed score."""
    trips, persons = scorer.read_trips(
        run_dir, s, residents_only=False, modes_only=False
    )
    col, res = s["population"]["column"], s["population"]["value"]
    rows = []
    for sub, p in persons.groupby(col):
        if sub == res:
            continue
        t = trips[trips.person.isin(p.person)]
        share = t.main_mode.value_counts(normalize=True)
        sc = sorted(run_dir.glob(f"*scorestats_{sub}.csv"))
        score = pd.read_csv(sc[0], sep=";").iloc[-1]["avg_executed"] if sc else None
        rows.append(
            {
                "run": run_id,
                "subpopulation": sub,
                "persons": len(p),
                "trips": len(t),
                "trips_per_person": len(t) / len(p) if len(p) else None,
                "dist_km_mean": t.traveled_distance.mean() / 1000 if len(t) else None,
                "avg_executed_score": score,
                **{f"share_{m}": PCT * v for m, v in share.items()},
            }
        )
    return pd.DataFrame(rows).round(3)


def run_rows(
    r: Run, s, tgt_df: pd.DataFrame, kbr: pd.DataFrame
) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    modes = list(s["modes"])
    target = tgt_df.set_index("mode_group").share
    info = scorer.run_info(r.dir)
    trips, persons = scorer.read_trips(r.dir, s, residents_only=True)
    met = scorer.shares_from_trips(
        trips, persons, s, info["run_id"], info["iteration"], s["population"]["name"]
    )
    lo = scorer.loss(tgt_df, met)
    sh = met.set_index("mode_group").share
    it = iteration_table(r.dir, s, modes, target)
    seed = manifest._config_param(
        next(r.dir.glob("*output_config.xml")), "global", "randomSeed"
    )
    row = {
        "run": r.run_id,
        "kind": r.kind,
        "arm": r.arm,
        "group": r.group,
        "seed": seed,
        "iteration": info["iteration"],
        "innovation_off_after": info["innovation_switch_off_iteration"],
        "res_trips": int(met.n_trips.sum()),
        **{f"{m}_pct": round(PCT * sh[m], 2) for m in modes},
        **{f"{m}_diff_pp": round(lo["diff_pp"][m], 2) for m in modes},
        "sum_abs_pp": round(lo["sum_abs_pp"], 2),
        "max_abs_pp": round(lo["max_abs_pp"], 2),
        "cliff_res_pp": cliff(
            it, info["innovation_switch_off_iteration"], info["iteration"], modes, "res"
        ),
        "cliff_all_pp": cliff(
            it, info["innovation_switch_off_iteration"], info["iteration"], modes, "all"
        ),
        "dir": str(r.dir),
    }
    return (
        row,
        it,
        distance_table(trips, r.run_id, modes, kbr),
        visitor_table(r.dir, s, r.run_id),
    )


def group_table(summary: pd.DataFrame, modes: list[str]) -> pd.DataFrame:
    """Seed groups: number of seeds, mean and SD of each mode's error, mean sum/max abs error."""
    rows = []
    for (arm, g), d in summary[summary.kind == "run"].groupby(
        ["arm", "group"], sort=False
    ):
        row = {"arm": arm, "group": g, "seeds": len(d)}
        for m in modes:
            row[f"{m}_diff_pp_mean"] = d[f"{m}_diff_pp"].mean()
            row[f"{m}_diff_pp_sd"] = d[f"{m}_diff_pp"].std() if len(d) > 1 else None
        row["sum_abs_pp_mean"] = d.sum_abs_pp.mean()
        row["max_abs_pp_mean"] = d.max_abs_pp.mean()
        rows.append(row)
    return pd.DataFrame(rows).round(2)


# ---------------------------------------------------------------- calibration studies


def trial_table(st: Study, modes: list[str], target: pd.Series) -> pd.DataFrame:
    """One row per trial: error (pp), constants and residents' shares, as the Optuna study recorded them."""
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.load_study(study_name=st.name, storage=f"sqlite:///{st.db}")
    rows = []
    for t in study.trials:
        sh = {m: t.user_attrs.get(f"{m}_share") for m in modes}
        diff = {m: None if sh[m] is None else PCT * (sh[m] - target[m]) for m in modes}
        done = all(v is not None for v in diff.values())
        rows.append(
            {
                "trial": t.number,
                "state": t.state.name,
                "sum_abs_pp": sum(abs(v) for v in diff.values()) if done else None,
                "max_abs_pp": max(abs(v) for v in diff.values()) if done else None,
                **{f"asc_{m}": t.params.get(f"asc-{m}") for m in modes},
                **{f"{m}_pct": None if sh[m] is None else PCT * sh[m] for m in modes},
                **{f"{m}_diff_pp": diff[m] for m in modes},
                **{f"{m}_target": PCT * target[m] for m in modes},
            }
        )
    return pd.DataFrame(rows).round(4)


# ---------------------------------------------------------------- build


def build(paths: list[Path], s, target_path: Path, progress=print) -> Report:
    modes = list(s["modes"])
    tgt = schema.read_mode_share_target(target_path)
    tgt = tgt[tgt.population == s["population"]["name"]]
    target = tgt.set_index("mode_group").share
    kbr = pd.read_csv(
        Path(target_path).parent.parent / "aux" / "distance_duration_by_mode.csv"
    )
    runs, studies, skipped = discover([Path(p) for p in paths])
    rows, iters, dist, vis = [], {}, [], []
    for i, r in enumerate(runs, 1):
        progress(f"[{i}/{len(runs)}] {r.run_id}")
        try:
            row, it, d, v = run_rows(r, s, tgt, kbr)
        except (ValueError, KeyError, FileNotFoundError) as e:
            skipped.append((r.dir, f"{type(e).__name__}: {e}"))
            continue
        rows.append(row)
        iters[r.run_id] = it
        dist.append(d)
        vis.append(v)
    kept = {row["run"] for row in rows}
    summary = pd.DataFrame(rows)
    return Report(
        sources=[Path(p) for p in paths],
        modes=modes,
        target=target,
        runs=[r for r in runs if r.run_id in kept],
        skipped=skipped,
        summary=summary,
        iterations=iters,
        groups=group_table(summary, modes) if len(summary) else pd.DataFrame(),
        distance=pd.concat(dist, ignore_index=True) if dist else pd.DataFrame(),
        visitors=pd.concat(vis, ignore_index=True) if vis else pd.DataFrame(),
        trials={
            st.name
            if len(studies) == 1
            else f"{st.workdir.name}/{st.name}": trial_table(st, modes, target)
            for st in studies
        },
    )
