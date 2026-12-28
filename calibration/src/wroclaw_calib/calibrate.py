"""Calibration driver for `method: matsim_tools`: matsim.calibration with Wroclaw inputs.

The default method is the step rule, see `chains`.

Same shape as matsim-berlin v7.1.1 src/main/python/calibrate.py: create_calibration with
an ASCCalibrator, chained runs and a linear learning-rate schedule. Everything Berlin-specific
(modes, initial ASCs, targets, person filter, jar, config, CLI) comes from calibration.yaml
and targets_v1 instead.

ASC update (matsim.calibration.base.CalibratorBase.calc_asc_update, ASCCalibrator.update_step):
    step_i = ln z_i - ln m_i - (ln z_0 - ln m_0),  0 for the fixed mode, 0 if m_i == 0
    asc_i' = asc_i + lr(n) * step_i
with z = target share, m = simulated share of the previous completed trial, 0 = fixed mode.

matsim-tools 0.0.22 accepts a TerminationCondition but does not act on it
(CalibratorBase.check_termination is a TODO). The driver stops the study itself
once every mode is within `tolerance_abs` of its target.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

from . import manifest, schema, scorer, transforms
from .settings import Settings


def target_dict(path: Path, population: str, modes: list[str]) -> dict[str, float]:
    t = schema.read_mode_share_target(path)
    t = t[t.population == population].set_index("mode_group")["share"]
    missing = [m for m in modes if m not in t.index]
    if missing:
        raise ValueError(f"no target share for modes {missing} in {path}")
    return {m: float(t[m]) for m in modes}


def run_args(iterations: int, extra: str = "") -> str:
    return f"--config:controller.lastIteration={int(iterations)} {extra}".strip()


def network_args(s: Settings) -> str:
    from .simulation import network_path

    path = network_path(s)
    return f"--config:network.inputNetworkFile={path} " if path else ""


def converged(trial, modes: list[str], tol: float) -> bool:
    """All modes within `tol` (absolute share) of target, from the trial's `<mode>_mae` attributes."""
    errs = [trial.user_attrs.get(f"{m}_mae") for m in modes]
    return all(e is not None for e in errs) and max(errs) < tol


@contextmanager
def _cwd(path: Path):
    old = Path.cwd()
    path.mkdir(parents=True, exist_ok=True)
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def _paths(s: Settings) -> dict[str, Path]:
    c = s["calibration"]
    tdir = s.path(s["targets"]["dir"]) / "targets"
    return {
        "workdir": s.path(c["matsim_tools"]["workdir"]),
        "jar": s.path(c["jar"]),
        "config": s.path(c["matsim_tools"]["config"]),
        "base_params": s.path(c["base_params"]),
        "target": tdir / "mode_share.csv",
        "targets_manifest": tdir / "manifest.json",
    }


def run(s: Settings, n_trials: int | None = None) -> "object":
    """Run (or continue) the study in calibration.workdir. Returns the optuna study."""
    from matsim.calibration import (
        ASCCalibrator,
        TerminationCondition,
        create_calibration,
        utils,
    )

    c = s["calibration"]
    m = c["matsim_tools"]
    p = _paths(s)
    modes = list(s["modes"])
    target = target_dict(p["target"], s["population"]["name"], modes)
    tp, tt = transforms.from_settings(s, residents_only=True)
    chain = {"default": utils.default_chain_scheduler, "true": True, "false": False}[
        str(m["chain_runs"]).lower()
    ]
    java = manifest.detect_java_version()

    with _cwd(p["workdir"]):
        study, objective = create_calibration(
            m["study_name"],
            ASCCalibrator(
                modes,
                dict(m["initial"]),
                target,
                fixed_mode=s["fixed_mode"],
                lr=utils.linear_scheduler(**m["lr"]),
            ),
            str(p["jar"]),
            str(p["config"]),
            args=run_args(m["iterations"], network_args(s) + (m.get("args") or "")),
            jvm_args=m.get("jvm_args", ""),
            transform_persons=tp,
            transform_trips=tt,
            chain_runs=chain,
            termination=TerminationCondition(abs_error=m["tolerance_abs"]),
            base_params=str(p["base_params"]),
            debug=False,
        )

        def after_trial(study, trial):
            run_dir = Path("runs") / f"{trial.number:03d}"
            if not list(run_dir.glob("*output_config.xml")):
                return
            record = manifest.trial_manifest(
                run_dir,
                Path("params") / f"run{trial.number}.yaml",
                p["config"],
                p["jar"],
                p["targets_manifest"],
                s.repo_root,
                java_version=java,
            )
            record["trial"] = {
                "number": trial.number,
                "state": str(trial.state),
                "asc": {k.split("-", 1)[1]: v for k, v in trial.params.items()},
                "shares": {mm: trial.user_attrs.get(f"{mm}_share") for mm in modes},
                "lr": {
                    k: v for k, v in trial.user_attrs.items() if k.endswith("_rate")
                },
            }
            (run_dir / "manifest.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False)
            )
            scorer.score(run_dir, s, p["target"], residents_only=True)
            if converged(trial, modes, m["tolerance_abs"]):
                print(
                    f"trial {trial.number}: all modes within {m['tolerance_abs']} of target, stopping"
                )
                study.stop()

        study.optimize(objective, n_trials or m["trials"], callbacks=[after_trial])
    return study
