"""Simulator with a stand-in for java."""

import contextlib
import json
import os
import signal
import subprocess
import sys
import time

import pytest
from conftest import BASE, CONSTANTS

from wroclaw_calib.simulation import Job, Simulator, inputs, params_with_constants


def wait(running):
    while (r := running.poll()) is None:
        pass
    return r


def test_constants_are_set_for_every_mode_and_unknown_modes_are_refused():
    p = params_with_constants(BASE, CONSTANTS)
    got = {
        m["mode"]: m["constant"]
        for m in p["scoring"]["scoringParameters"][0]["modeParams"]
    }
    assert got == CONSTANTS
    assert "constant" not in BASE["scoring"]["scoringParameters"][0]["modeParams"][0]
    with pytest.raises(ValueError, match="modes"):
        params_with_constants(BASE, dict(CONSTANTS, drt=1.0))


def test_a_run_gives_residents_counts_and_a_manifest(project, tmp_path):
    sim = Simulator(project, tmp_path / "w", 3)
    r = wait(sim.start(Job("r1", CONSTANTS, 7)))
    # residents only; the trip without main_mode counts by its longest mode or not at all
    assert r.ok and r.counts["car"] == 1 and r.counts["pt"] == 1
    out = tmp_path / "w" / "runs" / "r1"
    m = json.loads((out / "manifest.json").read_text())
    assert m["job"]["constants"] == CONSTANTS and "libs" in m["jar"]
    assert m["command"][-1] == "--config:global.randomSeed=7"
    assert [f.name for f in (out / "ITERS").glob("*/*")] == ["x.0.trips.csv.gz"]


def test_calibration_uses_the_measured_speeds_unless_told_otherwise(project, tmp_path):
    from wroclaw_calib import calibrate

    key, job = "--config:network.inputNetworkFile=", Job("r1", CONSTANTS, 7)

    def networks(extra=""):
        sim = Simulator(project, tmp_path / "w", 3, extra)
        return [a for a in sim.command(job, "p", "o") if a.startswith(key)], sim

    assert networks()[0] == [] and calibrate.network_args(project) == ""
    project["calibration"]["network"] = "net/n.xml.gz"
    with pytest.raises(FileNotFoundError, match="wroclaw-calib network"):
        networks()
    (tmp_path / "net").mkdir()
    (tmp_path / "net" / "n.xml.gz").write_text("network")
    args, sim = networks()
    assert args == [f"{key}{tmp_path / 'net' / 'n.xml.gz'}"]
    assert inputs(sim)["network"]["sha256"]
    assert args[0] in calibrate.network_args(project)
    # an argument given for one evaluation comes later, so it wins
    assert networks(f"{key}other")[0][-1] == f"{key}other"


def test_the_default_settings_name_a_network_and_no_parking_charge():
    from wroclaw_calib import settings

    c = settings.load()["calibration"]
    assert c["network"] and "centreParking" not in c["args"]


def test_failed_and_hanging_runs_are_reported(project, tmp_path):
    sim = Simulator(project, tmp_path / "w", 3)
    r = wait(sim.start(Job("r13", CONSTANTS, 13)))
    assert r.status == "failed" and "exit code 3" in r.note
    sim.timeout_s = 0.2
    hanging = sim.start(Job("r14", CONSTANTS, 14))
    assert wait(hanging).note.startswith("timeout")
    assert hanging.proc.poll() is not None


def test_a_run_without_residents_trips_is_a_failure(project, tmp_path):
    project["population"]["value"] = "nobody"
    r = wait(Simulator(project, tmp_path / "w", 3).start(Job("r1", CONSTANTS, 7)))
    assert r.status == "failed" and r.note


def test_no_run_starts_on_a_full_disk(project, tmp_path):
    sim = Simulator(project, tmp_path, 3)
    sim.min_free_gb = 1e9
    with pytest.raises(RuntimeError, match="GB free"):
        sim.start(Job("r1", CONSTANTS, 7))


@pytest.mark.parametrize(
    "sigs", [["SIGTERM"], ["SIGINT"], ["SIGHUP"], ["SIGINT", "SIGINT", "SIGTERM"]]
)
def test_a_stopped_session_leaves_no_simulation_behind(tmp_path, sigs):
    """Also when the user presses Ctrl-C again during the clean-up. In a process of its own that starts with SIGINT ignored, like a job started with `&` in a script."""
    script = tmp_path / "s.py"
    script.write_text(
        """
import signal, subprocess, time
signal.signal(signal.SIGINT, signal.SIG_IGN)
from wroclaw_calib.simulation import Job, run_all

class Sleeper:
    def __init__(self, job):
        self.proc = subprocess.Popen(["sleep", "60"], start_new_session=True)
        print(self.proc.pid, flush=True)
    def poll(self):
        return None
    def kill(self):
        time.sleep(0.5)
        self.proc.kill()
        self.proc.wait()

run_all(lambda: [Job("a", {}, 1, "c", 0, "trial")], print, Sleeper, 1, poll_s=0.05)
"""
    )
    p = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE)
    child = int(p.stdout.readline())
    for sig in sigs:
        p.send_signal(getattr(signal, sig))
        time.sleep(0.15)
    try:
        assert p.wait(timeout=10) != 0
        with pytest.raises(ProcessLookupError):
            os.kill(child, 0)
    finally:
        p.kill()
        with contextlib.suppress(ProcessLookupError):
            os.kill(child, signal.SIGKILL)
