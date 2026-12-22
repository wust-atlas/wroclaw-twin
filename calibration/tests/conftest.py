import gzip
import stat
from pathlib import Path

import pandas as pd
import pytest
import yaml

from wroclaw_calib import settings

PERSONS = """person;executed_score;first_act_x;first_act_y;first_act_type;subpopulation
r1;1.0;0;0;home;person
r2;1.0;0;0;home;person
v1;1.0;0;0;home;external
"""
# r1: walk, car, pt ; r2: walk, bike, ride, NaN main_mode (longest = walk) ; v1: car, car
TRIPS = """person;trip_number;trip_id;traveled_distance;euclidean_distance;main_mode;longest_distance_mode;trav_time
r1;1;r1_1;100;80;walk;walk;00:10:00
r1;2;r1_2;5000;4000;car;car;00:10:00
r1;3;r1_3;4000;3200;pt;pt;00:10:00
r2;1;r2_1;200;160;walk;walk;00:10:00
r2;2;r2_2;2000;1600;bike;bike;00:10:00
r2;3;r2_3;6000;4800;ride;ride;00:10:00
r2;4;r2_4;150;120;;walk;00:10:00
r2;5;r2_5;9000;7200;freight;freight;00:10:00
v1;1;v1_1;20000;16000;car;car;00:10:00
v1;2;v1_2;20000;16000;car;car;00:10:00
"""
CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE config SYSTEM "http://www.matsim.org/files/dtd/config_v2.dtd">
<config>
  <module name="controller">
    <param name="firstIteration" value="0" />
    <param name="lastIteration" value="{last}" />
  </module>
  <module name="replanning">
    <param name="fractionOfIterationsToDisableInnovation" value="{frac}" />
  </module>
</config>
"""


def write_run(d: Path, prefix: str = "", last: int = 3, frac: str = "0.9") -> Path:
    d.mkdir(parents=True, exist_ok=True)
    with gzip.open(d / f"{prefix}output_persons.csv.gz", "wt") as f:
        f.write(PERSONS)
    with gzip.open(d / f"{prefix}output_trips.csv.gz", "wt") as f:
        f.write(TRIPS)
    (d / f"{prefix}output_config.xml").write_text(CONFIG.format(last=last, frac=frac))
    return d


@pytest.fixture
def run_dir(tmp_path):
    return write_run(tmp_path / "run")


@pytest.fixture
def run_dir_prefixed(tmp_path):
    return write_run(tmp_path / "run7", prefix="007.")


# ---------------------------------------------------------------- simulator

MODES = ["walk", "car", "pt", "bike", "ride"]
CONSTANTS = {"walk": 0.0, "car": 1.0, "pt": -1.0, "bike": -0.5, "ride": -0.6}
BASE = {
    "scoring": {"scoringParameters": [{"modeParams": [{"mode": m} for m in MODES]}]}
}
INPUT_CONFIG = """<config><module name="plans"><param name="inputPlansFile" value="p.xml"/></module></config>"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A repo with every input the simulator reads. `java` copies a ready run to --output."""
    ready = write_run(tmp_path / "ready", prefix="x.")
    (ready / "ITERS" / "it.0").mkdir(parents=True)
    (ready / "ITERS" / "it.0" / "x.0.trips.csv.gz").write_bytes(b"")
    (ready / "ITERS" / "it.0" / "x.0.legs.csv.gz").write_bytes(b"")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    java = bin_ / "java"
    java.write_text(
        f"""#!/bin/sh
[ "$1" = "-version" ] && echo 'openjdk version "21"' >&2 && exit 0
while [ $# -gt 0 ]; do
  [ "$1" = "--output" ] && out="$2"
  [ "$1" = "--config:global.randomSeed=13" ] && echo "bad luck" && exit 3
  [ "$1" = "--config:global.randomSeed=14" ] && exec sleep 60
  shift
done
cp -r '{ready}' "$out"
"""
    )
    java.chmod(java.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    targets = tmp_path / "targets_v1" / "targets"
    targets.mkdir(parents=True)
    pd.DataFrame(
        {
            "population": "residents",
            "mode_group": MODES,
            "share": [0.3, 0.3, 0.2, 0.1, 0.1],
            "n_trips_unweighted": 10,
            "source": "s",
            "definition": "d",
        }
    ).to_csv(targets / "mode_share.csv", index=False)
    (targets / "manifest.json").write_text("{}")
    (tmp_path / "config.xml").write_text(INPUT_CONFIG)
    (tmp_path / "p.xml").write_text("plans")
    (tmp_path / "x.jar").write_text("jar")
    (tmp_path / "base.yaml").write_text(yaml.safe_dump(BASE))
    data = {
        "repo_root": ".",
        "targets": {"dir": "targets_v1"},
        "population": {
            "name": "residents",
            "column": "subpopulation",
            "value": "person",
        },
        "modes": MODES,
        "fixed_mode": "walk",
        "calibration": {
            "jar": "x.jar",
            "config": "config.xml",
            "base_params": "base.yaml",
            "iterations": 3,
            "min_free_disk_gb": 0,
            "parallel": 2,
            "tolerance": {"max_pp": 1.0, "max_rel": 0.1},
        },
    }
    return settings.Settings(data, tmp_path / "calibration.yaml")
