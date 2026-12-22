"""Fixed constants, several fresh seeds: how far is the mean share from the target, and how sure is that.

A chain stops at the first trial that looks good, so its own runs flatter it. Runs with seeds that the
calibration never used do not.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import yaml

from . import asc_rule, manifest
from .asc_rule import MODES
from .calibrate import target_dict
from .chains import Session
from .simulation import Job, Result, Simulator, run_all

# two-sided 95 % quantiles of Student's t for 1..15 degrees of freedom
T95 = (
    12.71,
    4.30,
    3.18,
    2.78,
    2.57,
    2.45,
    2.36,
    2.31,
    2.26,
    2.23,
    2.20,
    2.18,
    2.16,
    2.14,
    2.13,
)


def read_constants(params: Path) -> dict[str, float]:
    p = yaml.safe_load(Path(params).read_text(encoding="utf-8"))
    c = {
        m["mode"]: float(m["constant"])
        for sp in p["scoring"]["scoringParameters"]
        for m in sp.get("modeParams", [])
    }
    return {m: c[m] for m in MODES}


def summarise(results: list[Result], target: dict, tolerance: dict) -> pd.DataFrame:
    """One row per label and mode: mean error over the seeds, its 95 % interval, share of runs in tolerance."""
    rows = []
    labels = list(dict.fromkeys(r.job.chain for r in results))
    for label in labels:
        rs = [r for r in results if r.job.chain == label and r.ok]
        if not rs:
            continue
        sh = pd.DataFrame([r.shares for r in rs])
        n = len(sh)
        mean = sh.mean()
        runs_ok = [asc_rule.within_tolerance(r.shares, target, **tolerance) for r in rs]
        for m in MODES:
            sd = float(sh[m].std()) if n > 1 else math.nan
            half = (
                T95[min(n - 1, len(T95)) - 1] * sd / math.sqrt(n) if n > 1 else math.nan
            )
            tol = min(tolerance["max_pp"] / 100, tolerance["max_rel"] * target[m])
            rows.append(
                {
                    "label": label,
                    "mode": m,
                    "seeds": n,
                    "target_pct": 100 * target[m],
                    "mean_pct": 100 * mean[m],
                    "error_pp": 100 * (mean[m] - target[m]),
                    "sd_pp": 100 * sd,
                    "ci95_half_pp": 100 * half,
                    "tolerance_pp": 100 * tol,
                    "mean_within": bool(abs(mean[m] - target[m]) <= tol),
                    "runs_within_all_modes": f"{sum(runs_ok)}/{n}",
                }
            )
    return pd.DataFrame(rows).round(3)


def run(
    s,
    sets: dict[str, Path],
    seeds: list[int],
    workdir: Path,
    iterations: int | None = None,
    extra_args: str = "",
    parallel: int | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """Run every constants file with every seed (runs already in `workdir` are kept) and write evaluation.csv.

    Returns the table and the ids of the requested runs that failed; the table leaves those out.
    """
    c = s["calibration"]
    sim = Simulator(s, workdir, iterations or c["iterations"], extra_args)
    target = target_dict(sim.target, s["population"]["name"], list(MODES))
    session = Session(sim.workdir)
    jobs = [
        Job(f"{label}-s{seed}", read_constants(p), seed, label, 0, "evaluation")
        for label, p in sets.items()
        for seed in seeds
    ]
    with session.lock():
        session.open(
            {
                "config": manifest.file_entry(sim.config, s.repo_root),
                "inputs": manifest.config_inputs(sim.config, s.repo_root),
                "base_params": manifest.file_entry(
                    s.path(c["base_params"]), s.repo_root
                ),
                "population": dict(s["population"]),
                "jar": manifest.jar_entry(sim.jar, s.repo_root),
                "args": sim.args,
                "iterations": sim.iterations,
                "targets": target,
            }
        )
        done = {r.job.run_id: r for r in session.load() if r.ok}
        for j in jobs:
            if j.run_id in done and done[j.run_id].job != j:
                raise RuntimeError(
                    f"{j.run_id} was run with other constants; use a new label"
                )
        attempted = set(done)

        def next_jobs():
            return [j for j in jobs if j.run_id not in attempted]

        def on_result(r: Result):
            attempted.add(r.job.run_id)
            session.append(r)
            print(
                f"{manifest.now()} {r.job.run_id} {r.status} {r.wall_s:.0f} s {r.note}"
            )

        run_all(next_jobs, on_result, sim.start, int(parallel or c["parallel"]))
        session.write_summary([], target)
        table = summarise(session.load(), target, dict(c["tolerance"]))
        table.to_csv(session.dir / "evaluation.csv", index=False)
    failed = [
        j.run_id
        for j in jobs
        if j.run_id not in {r.job.run_id for r in session.load() if r.ok}
    ]
    return table, failed
