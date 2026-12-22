"""Run directory + targets -> metrics + loss.

Metrics come from MATSim outputs only (output_trips / output_persons / output_config),
read with matsim.calibration.analysis so they match what the calibration loop sees.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from . import schema, transforms

OUTPUTS = ("output_trips.csv.gz", "output_persons.csv.gz")


def _find(run_dir: Path, name: str) -> Path:
    hits = sorted(run_dir.glob(f"*.{name}")) or sorted(run_dir.glob(name))
    if not hits:
        raise FileNotFoundError(f"{name} not found in {run_dir}")
    if len(hits) > 1:
        raise ValueError(f"several {name} in {run_dir}: {[h.name for h in hits]}")
    return hits[0]


@contextmanager
def library_view(run_dir: Path, trips_file: Path | None = None):
    """The library globs `*.output_trips.csv.gz`, i.e. it needs a runId prefix.

    Runs started without --runId write `output_trips.csv.gz`; for those, yield a temporary
    directory of prefixed symlinks so the library parses the files unchanged. With
    `trips_file` (e.g. ITERS/it.N/<run>.N.trips.csv.gz) the view pairs that trips file with
    the run's output_persons, so an intermediate iteration is read the same way.
    """
    run_dir = Path(run_dir)
    if trips_file is None and all(list(run_dir.glob(f"*.{n}")) for n in OUTPUTS):
        yield run_dir
        return
    with tempfile.TemporaryDirectory(prefix="calib-view-") as tmp:
        trips = (
            Path(trips_file) if trips_file is not None else _find(run_dir, OUTPUTS[0])
        )
        os.symlink(trips.resolve(), Path(tmp) / f"run.{OUTPUTS[0]}")
        os.symlink(
            _find(run_dir, OUTPUTS[1]).resolve(), Path(tmp) / f"run.{OUTPUTS[1]}"
        )
        yield Path(tmp)


def _params(root: ET.Element, module: str) -> dict[str, str]:
    m = root.find(f"module[@name='{module}']")
    return (
        {} if m is None else {p.get("name"): p.get("value") for p in m.findall("param")}
    )


def run_info(run_dir: Path) -> dict:
    """Run id, iteration the outputs belong to, and when innovation was switched off.

    MATSim (StrategyManager) switches innovative strategies off after iteration
    (int)((last - first) * fractionOfIterationsToDisableInnovation + first).
    """
    run_dir = Path(run_dir)
    cfg = _find(run_dir, "output_config.xml")
    run_id = (
        cfg.name[: -len(".output_config.xml")]
        if cfg.name != "output_config.xml"
        else run_dir.name
    )
    root = ET.parse(cfg).getroot()
    ctl = _params(root, "controller") or _params(root, "controler")
    first, last = int(ctl.get("firstIteration", 0)), int(ctl["lastIteration"])
    frac = float(
        _params(root, "replanning").get(
            "fractionOfIterationsToDisableInnovation", "Infinity"
        )
    )
    switch_off = int((last - first) * frac + first) if math.isfinite(frac) else None
    without = max(0, last - switch_off) if switch_off is not None else 0
    return {
        "run_id": run_id,
        "iteration": last,
        "first_iteration": first,
        "fraction_of_iterations_to_disable_innovation": frac,
        "innovation_switch_off_iteration": switch_off,
        "iterations_without_innovation": without,
        "innovation_disabled_in_final_iterations": without > 0,
    }


def read_trips(
    run_dir: Path,
    s,
    residents_only: bool = True,
    trips_file: Path | None = None,
    modes_only: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(trips, persons) as matsim.calibration.analysis reads them, with the settings' filters.

    `modes_only=False` keeps trips of every main_mode (e.g. for a visitor summary).
    """
    from matsim.calibration.analysis import read_trips_and_persons

    tp, tt = transforms.from_settings(s, residents_only)
    with library_view(Path(run_dir), trips_file) as view:
        return read_trips_and_persons(
            str(view), transform_persons=tp, transform_trips=tt if modes_only else None
        )


def shares_from_trips(
    trips: pd.DataFrame,
    persons: pd.DataFrame,
    s,
    run_id: str,
    iteration: int,
    population: str,
) -> pd.DataFrame:
    """Mode-share metric table from already filtered trips (matsim.calibration.analysis.calc_mode_share)."""
    from matsim.calibration.analysis import calc_mode_share

    share = calc_mode_share((trips, persons))
    n = trips.groupby("main_mode").size()
    modes = list(s["modes"])
    return schema.mode_share_metric(
        pd.DataFrame(
            {
                "run_id": run_id,
                "iteration": iteration,
                "population": population,
                "mode_group": modes,
                "share": [float(share.get(m, 0.0)) for m in modes],
                "n_trips": [int(n.get(m, 0)) for m in modes],
            }
        )
    )


def mode_share_metrics(run_dir: Path, s, residents_only: bool = True) -> pd.DataFrame:
    """Mode shares of the final iteration in the shared metric schema."""
    info = run_info(run_dir)
    trips, persons = read_trips(run_dir, s, residents_only)
    return shares_from_trips(
        trips,
        persons,
        s,
        info["run_id"],
        info["iteration"],
        s["population"]["name"] if residents_only else "all",
    )


def read_counts(run_dir: Path) -> dict[str, int]:
    """Trips per mode as `score` wrote them to <run_dir>/calib."""
    m = pd.read_csv(Path(run_dir) / "calib" / "metrics_mode_share.csv")
    return {k: int(n) for k, n in zip(m.mode_group, m.n_trips)}


def iteration_trip_files(run_dir: Path) -> dict[int, Path]:
    """{iteration: ITERS/it.N/*.N.trips.csv.gz} for the iterations that wrote a trips file."""
    out = {}
    for d in Path(run_dir).glob("ITERS/it.*"):
        it = int(d.name.split(".", 1)[1])
        hits = sorted(d.glob(f"*{it}.trips.csv.gz"))
        if hits:
            out[it] = hits[0]
    return dict(sorted(out.items()))


def iteration_mode_shares(
    run_dir: Path, s, residents_only: bool = True
) -> pd.DataFrame:
    """Mode shares at every iteration that wrote trips (ITERS/it.N), read like the final iteration.

    Persons (and so the resident filter) come from output_persons; the subpopulation does not change.
    """
    info = run_info(run_dir)
    pop = s["population"]["name"] if residents_only else "all"
    frames = [
        shares_from_trips(
            *read_trips(run_dir, s, residents_only, f), s, info["run_id"], it, pop
        )
        for it, f in iteration_trip_files(run_dir).items()
    ]
    return (
        pd.concat(frames, ignore_index=True)
        if frames
        else pd.DataFrame(columns=schema.MODE_SHARE_METRIC)
    )


def loss(target: pd.DataFrame, metric: pd.DataFrame) -> dict:
    """Per-mode difference (simulated - target) in percentage points, sum and max of absolutes."""
    t = target.set_index("mode_group")["share"]
    m = metric.set_index("mode_group")["share"]
    if set(t.index) != set(m.index):
        raise ValueError(
            f"target and metric modes differ: {sorted(set(t.index) ^ set(m.index))}"
        )
    diff = {k: round(100 * float(m[k] - t[k]), 4) for k in t.index}
    return {
        "iteration": int(metric["iteration"].iloc[0]),
        "diff_pp": diff,
        "sum_abs_pp": round(sum(abs(v) for v in diff.values()), 4),
        "max_abs_pp": round(max(abs(v) for v in diff.values()), 4),
    }


def score(run_dir: Path, s, target_path: Path, residents_only: bool = True) -> dict:
    """Write <run_dir>/calib/metrics_mode_share.csv and loss.json; return the loss."""
    run_dir = Path(run_dir)
    tgt = schema.read_mode_share_target(target_path)
    met = mode_share_metrics(run_dir, s, residents_only)
    pop = met["population"].iloc[0]
    if residents_only:
        tgt = tgt[tgt.population == pop]
    out = run_dir / "calib"
    out.mkdir(exist_ok=True)
    met.to_csv(out / "metrics_mode_share.csv", index=False)
    info = run_info(run_dir)
    result = {
        "run_id": info["run_id"],
        "population": pop,
        "target": str(target_path),
        **loss(tgt, met),
        "innovation": {
            k: info[k]
            for k in (
                "innovation_switch_off_iteration",
                "iterations_without_innovation",
                "innovation_disabled_in_final_iterations",
                "fraction_of_iterations_to_disable_innovation",
            )
        },
    }
    with open(out / "loss.json", "w") as f:
        json.dump(result, f, indent=2)
    return result
