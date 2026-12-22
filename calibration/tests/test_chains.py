"""Chains, session and driver, without MATSim. All shares are made up; they are not survey targets."""

import json
import math

import pytest

from wroclaw_calib.asc_rule import MODES
from wroclaw_calib.chains import Chain, Session, check_settings, drive
from wroclaw_calib.simulation import Job, Result, run_all

TARGET = {"walk": 0.30, "car": 0.35, "pt": 0.20, "bike": 0.06, "ride": 0.09}
OFF = {"walk": 0.40, "car": 0.25, "pt": 0.20, "bike": 0.06, "ride": 0.09}
START = {"car": 0.5, "pt": -1.0, "bike": -1.0, "ride": -1.2}
N = 20_000


def counts(shares):
    return {m: round(N * shares[m]) for m in MODES}


def chain(**kw):
    args = dict(
        start="a",
        constants=START,
        seed=1,
        target=TARGET,
        validation_seeds=[8, 9],
        max_trials=5,
        tolerance={"max_pp": 1.0, "max_rel": 0.1},
    )
    return Chain(**{**args, **kw})


def finish(c, *shares):
    """Answer all jobs the chain asks for, in order."""
    for job, sh in zip(c.jobs(), shares, strict=True):
        c.add(Result(job, "ok", counts(sh)))


def test_trial_out_of_tolerance_leads_to_the_next_trial_with_new_constants_and_the_same_seed():
    c = chain()
    first = c.jobs()[0]
    finish(c, OFF)
    (second,) = c.jobs()
    assert (first.run_id, second.run_id) == ("a-s1-t00", "a-s1-t01")
    assert second.seed == first.seed == 1
    assert second.constants["car"] > first.constants["car"]


def test_chain_passes_only_when_all_validation_runs_are_within_tolerance():
    c = chain()
    finish(c, TARGET)
    assert [j.seed for j in c.jobs()] == [8, 9] and c.state == "validating"
    assert all(j.constants == c.constants for j in c.jobs())
    finish(c, TARGET, TARGET)
    assert c.state == "passed" and c.jobs() == []


def test_failed_validation_steps_from_the_pooled_counts():
    c, same = chain(), chain()
    finish(c, TARGET)
    finish(c, OFF, TARGET)
    assert c.state == "running" and c.trial == 1
    pooled = {m: 2 * counts(TARGET)[m] + counts(OFF)[m] for m in MODES}
    expected = same.rule.step(same.constants, pooled, TARGET).constants
    assert c.constants == pytest.approx(expected)


def test_chain_gives_up_after_max_trials():
    c = chain(max_trials=2)
    finish(c, OFF)
    finish(c, OFF)
    assert c.state == "gave-up" and c.trial == 1


def test_a_failed_run_is_repeated_once():
    c = chain()
    job = c.jobs()[0]
    c.add(Result(job, "failed", note="boom"))
    assert c.jobs() == [job]
    c.add(Result(job, "failed", note="boom"))
    assert c.state == "failed" and c.jobs() == []


def test_failures_are_counted_per_run():
    """One failure in each of two validation runs is not the same run failing twice."""
    c = chain()
    finish(c, TARGET)
    for job in c.jobs():
        c.add(Result(job, "failed", note="boom"))
    assert c.state == "validating" and len(c.jobs()) == 2


def test_a_validation_run_that_ends_after_the_chain_failed_is_accepted(tmp_path):
    """Also when the session is replayed: the result is already in results.jsonl then."""

    class Slow(Fake):
        polls = 0

        def poll(self):
            self.polls += 1
            if self.job.seed == 8:
                return Result(self.job, "failed", note="boom")
            if self.job.kind == "validation" and self.polls < 5:
                return None
            return Result(self.job, "ok", counts(TARGET))

    for _ in range(2):
        c = chain()
        drive([c], Slow, Session(tmp_path), TARGET, 3, poll_s=0, log=lambda _: None)
        assert c.state == "failed"
    assert [r.job.seed for r in Session(tmp_path).load()] == [1, 8, 8, 9]


def test_an_unfinished_last_line_is_dropped(tmp_path):
    s = Session(tmp_path)
    s.append(Result(Job("a", {}, 1), "ok", {"walk": 1}))
    with open(s.results, "a") as f:
        f.write('{"job": {"run')
    s.open({})
    s.append(Result(Job("b", {}, 1), "ok", {"walk": 1}))
    assert [r.job.run_id for r in s.load()] == ["a", "b"]


def test_settings_that_cannot_work_are_refused():
    ok = {"seeds": [1], "validation_seeds": [2], "step_cap": {"u": 1.0}}
    check_settings(ok)
    with pytest.raises(ValueError, match="validate nothing"):
        check_settings({**ok, "validation_seeds": [1, 2]})
    with pytest.raises(ValueError, match="step_cap u"):
        check_settings({**ok, "step_cap": {"u": 0}})


def test_unexpected_result_is_refused():
    c = chain()
    other = Job("a-s1-t00", dict(c.constants, car=9.0), 1, "a-s1")
    with pytest.raises(ValueError, match="unexpected"):
        c.add(Result(other, "ok", counts(TARGET)))


# ---------------------------------------------------------------- driver with a logit as simulator

BASE = {"walk": 0.0, "car": -0.8, "pt": 0.6, "bike": -0.4, "ride": -1.0}


class Fake:
    """A finished simulation: multinomial logit, no noise."""

    started: list[str] = []

    def __init__(self, job):
        self.job = job
        Fake.started.append(job.run_id)

    def poll(self):
        e = {m: math.exp(BASE[m] + self.job.constants[m]) for m in MODES}
        return Result(
            self.job, "ok", counts({m: v / sum(e.values()) for m, v in e.items()})
        )

    def kill(self):
        pass


def session_run(tmp_path, start=Fake):
    Fake.started = []
    cs = [chain(seed=s, max_trials=40) for s in (1, 2)]
    drive(cs, start, Session(tmp_path), TARGET, 3, poll_s=0, log=lambda _: None)
    return cs


def test_a_passed_chain_is_reported_before_the_others_end(tmp_path):
    """Once while running, and again when the finished session is replayed."""
    seen = []

    def run():
        cs = [chain(seed=s, max_trials=40) for s in (1, 2)]
        cs[1].constants = dict(cs[1].constants, car=-9.0)  # takes longer
        drive(
            cs,
            Fake,
            Session(tmp_path),
            TARGET,
            3,
            poll_s=0,
            log=lambda _: None,
            on_pass=lambda c: seen.append((c.name, [x.state for x in cs])),
        )

    run()
    assert [name for name, _ in seen] == ["a-s1", "a-s2"]
    assert seen[0][1][1] in ("running", "validating")
    run()
    assert [name for name, _ in seen[2:]] == ["a-s1", "a-s2"]


def test_drive_calibrates_every_chain_and_writes_the_session(tmp_path):
    cs = session_run(tmp_path)
    assert [c.state for c in cs] == ["passed", "passed"]
    saved = json.loads((tmp_path / "chains.json").read_text())
    assert saved["a-s1"]["constants"] == cs[0].constants
    lines = (tmp_path / "trajectory.csv").read_text().splitlines()
    assert len(lines) == 1 + len(Fake.started) == 1 + sum(c.trial + 3 for c in cs)


def test_interrupted_session_resumes_with_the_same_trials(tmp_path):
    full = session_run(tmp_path / "full")
    all_runs = sorted(Fake.started)

    class Interrupted(Fake):
        def poll(self):
            if len(Fake.started) > 7:
                raise KeyboardInterrupt
            return super().poll()

    with pytest.raises(KeyboardInterrupt):
        session_run(tmp_path / "cut", Interrupted)
    done = {r.job.run_id for r in Session(tmp_path / "cut").load()}
    assert 0 < len(done) < len(all_runs)
    resumed = session_run(tmp_path / "cut")
    assert not done & set(Fake.started)
    assert sorted(done | set(Fake.started)) == all_runs
    assert [c.constants for c in resumed] == [c.constants for c in full]


def test_running_simulations_are_killed_when_the_loop_ends(tmp_path):
    killed = []

    class Stuck(Fake):
        def poll(self):
            if self.job.run_id == "b":
                raise RuntimeError("disk full")

        def kill(self):
            killed.append(self.job.run_id)

    jobs = [Job("a", {}, 1), Job("b", {}, 1)]
    with pytest.raises(RuntimeError, match="disk full"):
        run_all(lambda: jobs, lambda r: None, Stuck, 2, poll_s=0)
    assert set(killed) == {"a", "b"}


def test_session_refuses_other_inputs_and_a_second_driver(tmp_path):
    s = Session(tmp_path)
    with s.lock():
        s.open({"iterations": 100, "seeds": [1]})
        s.open({"iterations": 100, "seeds": [1]})
        with pytest.raises(RuntimeError, match="different iterations"):
            s.open({"iterations": 50, "seeds": [1]})
        with pytest.raises(RuntimeError, match="another calibration"):
            with Session(tmp_path).lock():
                pass
