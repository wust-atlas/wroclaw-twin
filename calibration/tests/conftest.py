import gzip
from pathlib import Path

import pytest

PERSONS = """person;executed_score;first_act_x;first_act_y;first_act_type;subpopulation
r1;1.0;0;0;home;person
r2;1.0;0;0;home;person
v1;1.0;0;0;home;external
"""
# r1: walk, car, pt ; r2: walk, bike, ride, NaN main_mode (longest = walk) ; v1: car, car
TRIPS = """person;trip_number;trip_id;traveled_distance;main_mode;longest_distance_mode;trav_time
r1;1;r1_1;100;walk;walk;00:10:00
r1;2;r1_2;5000;car;car;00:10:00
r1;3;r1_3;4000;pt;pt;00:10:00
r2;1;r2_1;200;walk;walk;00:10:00
r2;2;r2_2;2000;bike;bike;00:10:00
r2;3;r2_3;6000;ride;ride;00:10:00
r2;4;r2_4;150;;walk;00:10:00
r2;5;r2_5;9000;freight;freight;00:10:00
v1;1;v1_1;20000;car;car;00:10:00
v1;2;v1_2;20000;car;car;00:10:00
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
