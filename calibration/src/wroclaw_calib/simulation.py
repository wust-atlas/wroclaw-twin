"""One MATSim run at given constants: start it, wait for it, count the residents' trips.

`Simulator.start(job)` returns a `Running`; `Running.poll()` gives None while it runs and then a `Result`.
`run_all` keeps up to `parallel` jobs going. A job source decides what to run next from the results, so
the calibration chains and a plain list of runs share the same loop.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import yaml

from . import manifest, scorer


@dataclass(frozen=True)
class Job:
    run_id: str
    constants: dict[str, float]
    seed: int
    chain: str = ""
    trial: int = 0
    kind: str = "trial"  # trial | validation | evaluation


@dataclass
class Result:
    job: Job
    status: str  # ok | failed
    counts: dict[str, int] = field(default_factory=dict)  # residents' trips per mode
    wall_s: float = 0.0
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def shares(self) -> dict[str, float]:
        total = sum(self.counts.values())
        return {m: n / total for m, n in self.counts.items()}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Result":
        return cls(**{**d, "job": Job(**d["job"])})


def params_with_constants(base_params: dict, constants: dict[str, float]) -> dict:
    """base_params with `constant` set for every mode. Unknown or missing modes are an error."""
    params = json.loads(json.dumps(base_params))
    entries = {
        m["mode"]: m
        for sp in params["scoring"]["scoringParameters"]
        for m in sp.get("modeParams", [])
    }
    if set(entries) != set(constants):
        raise ValueError(
            f"modes of base_params {sorted(entries)} != constants {sorted(constants)}"
        )
    for mode, m in entries.items():
        m["constant"] = float(constants[mode])
    return params


class Simulator:
    """Runs jobs in `workdir`: params/<run>.yaml, logs/<run>.log, runs/<run>/."""

    def __init__(self, s, workdir: Path, iterations: int, extra_args: str = ""):
        c = s["calibration"]
        self.s, self.workdir, self.iterations = s, Path(workdir), int(iterations)
        self.jar, self.config = s.path(c["jar"]), s.path(c["config"])
        self.base_params = yaml.safe_load(
            s.path(c["base_params"]).read_text(encoding="utf-8")
        )
        self.args = [*str(c.get("args") or "").split(), *extra_args.split()]
        self.jvm_args = str(c.get("jvm_args") or "").split()
        self.timeout_s = float(c.get("timeout_s", 3600))
        self.min_free_gb = float(c.get("min_free_disk_gb", 10))
        self.keep_iterations = bool(c.get("keep_iterations", False))
        tdir = s.path(s["targets"]["dir"]) / "targets"
        self.target, self.targets_manifest = (
            tdir / "mode_share.csv",
            tdir / "manifest.json",
        )
        # taken once: the checkout may change while a long session runs
        self.code = {
            "git": manifest.git_info(s.repo_root),
            "package_sha256": manifest.package_sha256(),
        }
        self.java = manifest.detect_java_version()

    def command(self, job: Job, params: Path, out: Path) -> list[str]:
        """The job's own settings come last: they win over `calibration.args`."""
        return [
            "java",
            *self.jvm_args,
            "-jar",
            str(self.jar),
            "run",
            "--config",
            str(self.config),
            "--yaml",
            str(params),
            "--output",
            str(out),
            "--runId",
            job.run_id,
            *self.args,
            f"--config:controller.lastIteration={self.iterations}",
            f"--config:global.randomSeed={job.seed}",
        ]

    def start(self, job: Job) -> "Running":
        for d in ("params", "logs", "runs"):
            (self.workdir / d).mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(self.workdir).free / 1024**3
        if free < self.min_free_gb:
            raise RuntimeError(
                f"{free:.1f} GB free, less than min_free_disk_gb {self.min_free_gb}"
            )
        params = self.workdir / "params" / f"{job.run_id}.yaml"
        params.write_text(
            yaml.safe_dump(
                params_with_constants(self.base_params, job.constants), sort_keys=False
            )
        )
        out = self.workdir / "runs" / job.run_id
        return Running(self, job, params, out)

    def collect(self, job: Job, params: Path, out: Path, wall_s: float) -> Result:
        """Score a finished run, write its manifest, drop the per-iteration files except trips."""
        loss = scorer.score(out, self.s, self.target)
        counts = scorer.read_counts(out)
        m = manifest.trial_manifest(
            out,
            params,
            self.config,
            self.jar,
            self.targets_manifest,
            self.s.repo_root,
            java_version=self.java,
        )
        m.update(self.code)
        m["job"] = asdict(job)
        m["command"] = self.command(job, params, out)
        m["wall_s"] = wall_s
        m["max_abs_pp"] = loss["max_abs_pp"]
        (out / "manifest.json").write_text(json.dumps(m, indent=2, ensure_ascii=False))
        if not self.keep_iterations:
            for f in (out / "ITERS").glob("it.*/*"):
                if f.is_file() and not f.name.endswith(".trips.csv.gz"):
                    f.unlink()
        return Result(job, "ok", counts, wall_s)


class Running:
    def __init__(self, sim: Simulator, job: Job, params: Path, out: Path):
        self.sim, self.job, self.params, self.out = sim, job, params, out
        self.log = sim.workdir / "logs" / f"{job.run_id}.log"
        self.t0 = time.monotonic()
        with open(self.log, "w") as f:
            self.proc = subprocess.Popen(
                sim.command(job, params, out),
                stdout=f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    def poll(self) -> Result | None:
        code, wall = self.proc.poll(), round(time.monotonic() - self.t0, 1)
        if code is None:
            if wall <= self.sim.timeout_s:
                return None
            self.kill()
            return Result(self.job, "failed", wall_s=wall, note=f"timeout {wall:.0f} s")
        if code != 0:
            return Result(
                self.job,
                "failed",
                wall_s=wall,
                note=f"exit code {code}, see {self.log}",
            )
        try:
            return self.sim.collect(self.job, self.params, self.out, wall)
        except (OSError, ValueError, KeyError) as e:
            return Result(
                self.job, "failed", wall_s=wall, note=f"{type(e).__name__}: {e}"
            )

    def kill(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if self.proc.poll() is not None:
                return
            try:
                os.killpg(self.proc.pid, sig)
                self.proc.wait(20)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass


@contextmanager
def _stop_signals_raise():
    """SIGTERM and SIGINT end the block with an exception, so that `finally` clauses run.

    By default SIGTERM ends Python without them, and a job started with `&` in a script ignores SIGINT.
    """

    def stop(signum, frame):
        raise SystemExit(128 + signum)

    if threading.current_thread() is not threading.main_thread():
        yield  # only the main thread may set handlers
        return
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        yield
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)


def run_all(
    next_jobs: Callable[[], Iterable[Job]],
    on_result: Callable[[Result], None],
    start: Callable[[Job], "Running"],
    parallel: int,
    poll_s: float = 2.0,
) -> None:
    """Run jobs until `next_jobs()` has nothing new and nothing is running.

    `next_jobs()` returns every job that has no result yet, most urgent first; jobs already running
    are skipped. Whatever ends the loop, no simulation is left behind.
    """
    running: dict[str, Running] = {}
    with _stop_signals_raise():
        try:
            while True:
                for rid, r in list(running.items()):
                    res = r.poll()
                    if res is not None:
                        del running[rid]
                        on_result(res)
                for job in next_jobs():
                    if len(running) >= parallel:
                        break
                    if job.run_id not in running:
                        running[job.run_id] = start(job)
                if not running:
                    return
                time.sleep(poll_s)
        finally:
            for r in running.values():
                r.kill()
