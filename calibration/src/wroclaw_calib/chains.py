"""Calibration of the constants with `asc_rule.StepRule`: chains of trials, validation, resume.

A chain has one starting point and one random seed, which it keeps for all trials. Every trial is a
fresh run from the input plans. When a trial is within tolerance on every mode, the same constants are
run with the validation seeds: the chain passes if all of them are within tolerance too, otherwise it
goes on from the pooled trip counts. It gives up after `max_trials` trials.

A `Chain` only decides; it does not run anything. The same results always lead to the same decisions,
so a session is resumed by replaying `results.jsonl`.
"""

from __future__ import annotations

import csv
import fcntl
import io
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Callable

import yaml

from . import asc_rule, manifest
from .asc_rule import FIXED, MODES, StepRule
from .calibrate import target_dict
from .simulation import Job, Result, Simulator, params_with_constants, run_all

MAX_FAILURES = 2  # of the same run, then the chain stops
DONE = ("passed", "gave-up", "failed")


@dataclass
class Chain:
    start: str
    constants: dict[str, float]
    seed: int
    target: dict[str, float]
    validation_seeds: list[int]
    max_trials: int
    tolerance: dict = field(default_factory=dict)  # max_pp, max_rel
    rule: StepRule = field(default_factory=StepRule)

    def __post_init__(self):
        given = {FIXED: 0.0, **self.constants}
        if set(given) != set(MODES) or given[FIXED] != 0:
            raise ValueError(
                f"start {self.start}: need a constant for each of {MODES}, {FIXED} 0"
            )
        self.constants = {m: float(given[m]) for m in MODES}
        self.trial, self.state = 0, "running"
        self.failures: dict[str, int] = {}  # per run id
        self._late: list[Job] = []  # still running when the chain failed
        self.trial_result: Result | None = None
        self.validation: dict[int, Result] = {}

    @property
    def name(self) -> str:
        return f"{self.start}-s{self.seed}"

    def jobs(self) -> list[Job]:
        """Runs whose results the chain needs now."""
        rid = f"{self.name}-t{self.trial:02d}"
        c = dict(self.constants)
        if self.state == "running":
            return [Job(rid, c, self.seed, self.name, self.trial, "trial")]
        if self.state == "validating":
            return [
                Job(f"{rid}-v{s}", c, s, self.name, self.trial, "validation")
                for s in self.validation_seeds
                if s not in self.validation
            ]
        return []

    def within(self, r: Result) -> bool:
        return asc_rule.within_tolerance(r.shares, self.target, **self.tolerance)

    def add(self, r: Result) -> None:
        if r.job in self._late:
            self._late.remove(r.job)
            return
        if r.job not in self.jobs():
            raise ValueError(
                f"{self.name}: unexpected result {r.job.run_id} (state {self.state}, trial {self.trial})"
            )
        if not r.ok:
            rid = r.job.run_id
            self.failures[rid] = self.failures.get(rid, 0) + 1
            if self.failures[rid] >= MAX_FAILURES:
                self._late = [j for j in self.jobs() if j.run_id != rid]
                self.state = "failed"
            return
        if self.state == "running":
            self.trial_result, self.validation = r, {}
            if self.within(r):
                self.state = "validating" if self.validation_seeds else "passed"
            else:
                self._step(r.counts)
            return
        self.validation[r.job.seed] = r
        if len(self.validation) < len(self.validation_seeds):
            return
        if all(self.within(v) for v in self.validation.values()):
            self.state = "passed"
            return
        runs = [self.trial_result, *self.validation.values()]
        self.state = "running"
        self._step({m: sum(x.counts[m] for x in runs) for m in MODES})

    def _step(self, counts: dict) -> None:
        if self.trial + 1 >= self.max_trials:
            self.state = "gave-up"
            return
        self.constants = self.rule.step(self.constants, counts, self.target).constants
        self.trial += 1


# ---------------------------------------------------------------- session on disk


def _write(path: Path, text: str) -> None:
    """Replace a file at once, so that a crash leaves the old one or the new one, not a part."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class Session:
    """session.json (what was asked for), results.jsonl (every finished run), trajectory.csv, chains.json."""

    def __init__(self, workdir: Path):
        self.dir = Path(workdir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.results = self.dir / "results.jsonl"

    @contextmanager
    def lock(self):
        """One driver per workdir."""
        with open(self.dir / ".lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError(f"another calibration is running in {self.dir}")
            yield

    def open(self, spec: dict) -> None:
        """Create the session, or check that it was started with the same inputs."""
        self._drop_torn_line()
        path = self.dir / "session.json"
        spec = json.loads(json.dumps(spec))
        if not path.exists():
            _write(
                path,
                json.dumps(
                    {"created": manifest.now(), "spec": spec},
                    indent=2,
                    ensure_ascii=False,
                ),
            )
            return
        old = json.loads(path.read_text())["spec"]
        diff = sorted(k for k in old.keys() | spec.keys() if old.get(k) != spec.get(k))
        if diff:
            raise RuntimeError(
                f"{self.dir} was started with different {', '.join(diff)}; use a new workdir"
            )

    def _drop_torn_line(self) -> None:
        """A crash or a full disk can leave the last line of results.jsonl unfinished. That run is repeated."""
        if self.results.exists():
            data = self.results.read_bytes()
            whole = data.rfind(b"\n") + 1
            if whole < len(data):
                os.truncate(self.results, whole)

    def load(self) -> list[Result]:
        if not self.results.exists():
            return []
        lines = self.results.read_text().splitlines()
        return [Result.from_dict(json.loads(x)) for x in lines if x.strip()]

    def append(self, r: Result) -> None:
        with open(self.results, "a") as f:
            f.write(json.dumps(r.to_dict()) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def write_summary(self, chains: list[Chain], target: dict) -> None:
        rows = [trajectory_row(r, target) for r in self.load()]
        if rows:
            f = io.StringIO()
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
            _write(self.dir / "trajectory.csv", f.getvalue())
        _write(
            self.dir / "chains.json",
            json.dumps(
                {
                    c.name: {
                        "state": c.state,
                        "trials": c.trial + 1,
                        "constants": c.constants,
                    }
                    for c in chains
                },
                indent=2,
            ),
        )


def trajectory_row(r: Result, target: dict) -> dict:
    sh = r.shares if r.ok else {}
    return {
        "run_id": r.job.run_id,
        "chain": r.job.chain,
        "trial": r.job.trial,
        "kind": r.job.kind,
        "seed": r.job.seed,
        "status": r.status,
        **{f"c_{m}": round(r.job.constants[m], 6) for m in MODES},
        **{f"{m}_pct": round(100 * sh[m], 3) if sh else "" for m in MODES},
        "max_abs_pp": round(max(100 * abs(sh[m] - target[m]) for m in MODES), 3)
        if sh
        else "",
        "wall_s": r.wall_s,
        "note": r.note,
    }


# ---------------------------------------------------------------- driver


def drive(
    chains: list[Chain],
    start: Callable,
    session: Session,
    target: dict,
    parallel: int,
    poll_s: float = 2.0,
    log: Callable[[str], None] = partial(print, flush=True),
    on_pass: Callable[[Chain], None] = lambda _: None,
) -> None:
    """Replay the finished runs, then run the chains until each has passed, given up or failed.

    `on_pass` is called for each passed chain at once, not when the last chain has ended.
    """
    by_name = {c.name: c for c in chains}
    for r in session.load():
        by_name[r.job.chain].add(r)
    for c in chains:
        if c.state == "passed":
            on_pass(c)

    def next_jobs():
        # a chain's next trial before validations: it is on the longer path
        jobs = [j for c in chains for j in c.jobs()]
        return sorted(jobs, key=lambda j: j.kind != "trial")

    def on_result(r: Result):
        session.append(r)
        c = by_name[r.job.chain]
        c.add(r)
        session.write_summary(chains, target)
        if c.state == "passed":
            on_pass(c)
        shares = (
            " ".join(f"{m} {100 * v:.2f}" for m, v in r.shares.items())
            if r.ok
            else r.note
        )
        log(
            f"{manifest.now()} {r.job.run_id} {r.status} {r.wall_s:.0f} s: {shares} -> {c.state}"
        )

    run_all(next_jobs, on_result, start, parallel, poll_s)
    session.write_summary(chains, target)


def session_spec(s, sim: Simulator, target: dict) -> dict:
    """Everything that decides the results of a session. A resumed session must match it."""
    c = s["calibration"]
    return {
        "targets": target,
        "population": dict(s["population"]),
        "starts": c["starts"],
        "seeds": c["seeds"],
        "validation_seeds": c["validation_seeds"],
        "max_trials": c["max_trials"],
        "tolerance": c["tolerance"],
        "step_cap": c.get("step_cap") or {},
        "iterations": sim.iterations,
        "args": sim.args,
        "config": manifest.file_entry(sim.config, s.repo_root),
        "inputs": manifest.config_inputs(sim.config, s.repo_root),
        "base_params": manifest.file_entry(s.path(c["base_params"]), s.repo_root),
        "jar": manifest.jar_entry(sim.jar, s.repo_root),
        "step_rule_sha256": manifest.sha256(Path(asc_rule.__file__)),
    }


def check_settings(c: dict) -> None:
    """Settings that would calibrate wrongly or crash after hours of runs."""
    both = sorted(set(c["seeds"]) & set(c["validation_seeds"]))
    if both:
        raise ValueError(
            f"seeds {both} are in both seeds and validation_seeds: they would validate nothing"
        )
    for i, cap in (c.get("step_cap") or {}).items():
        if i in asc_rule.CAP_MIN and not cap >= asc_rule.CAP_MIN[i]:
            raise ValueError(
                f"step_cap {i}: {cap} is below the smallest cap of the rule, {asc_rule.CAP_MIN[i]}"
            )


def write_constants(path: Path, base_params: dict, constants: dict, note: str) -> None:
    """Params YAML that can be passed to the jar with --yaml."""
    body = yaml.safe_dump(
        params_with_constants(base_params, constants), sort_keys=False
    )
    _write(path, f"# {note}\n{body}")


def run(s, max_trials: int | None = None) -> list[Chain]:
    """Run or continue the calibration session in calibration.workdir."""
    c = s["calibration"]
    if max_trials:
        c["max_trials"] = max_trials
    if set(s["modes"]) != set(MODES) or s["fixed_mode"] != FIXED:
        raise ValueError(
            f"the step rule is written for modes {MODES} with {FIXED} fixed"
        )
    check_settings(c)
    sim = Simulator(s, s.path(c["workdir"]), c["iterations"])
    target = target_dict(sim.target, s["population"]["name"], list(MODES))
    chains = [
        Chain(
            name,
            constants,
            seed,
            target,
            list(c["validation_seeds"]),
            int(c["max_trials"]),
            dict(c["tolerance"]),
            StepRule(c.get("step_cap")),
        )
        for name, constants in c["starts"].items()
        for seed in c["seeds"]
    ]
    session = Session(sim.workdir)
    with session.lock():
        session.open(session_spec(s, sim, target))

        def save_constants(ch: Chain) -> None:
            write_constants(
                session.dir / f"constants_{ch.name}.yaml",
                sim.base_params,
                ch.constants,
                f"calibrated constants, chain {ch.name}, trial {ch.trial}; derived from KBR, do not publish",
            )

        drive(
            chains,
            sim.start,
            session,
            target,
            int(c["parallel"]),
            on_pass=save_constants,
        )
    return chains
