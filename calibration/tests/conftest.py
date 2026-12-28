import gzip
import stat
from pathlib import Path

import pandas as pd
import pytest
import yaml

from wroclaw_calib import runreport, settings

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


# ---------------------------------------------------------------- a made-up town for the run report

TOWN_CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<config>
  <module name="global"><param name="randomSeed" value="7" /></module>
  <module name="controller">
    <param name="firstIteration" value="0" /><param name="lastIteration" value="3" />
  </module>
  <module name="replanning"><param name="fractionOfIterationsToDisableInnovation" value="0.5" /></module>
  <module name="plans"><param name="inputPlansFile" value="{plans}" /></module>
  <module name="qsim">
    <param name="mainMode" value="car" /><param name="flowCapacityFactor" value="0.016" />
  </module>
  <module name="routing">
    <parameterset type="teleportedModeParameters">
      <param name="mode" value="pt" /><param name="teleportedModeSpeed" value="5.0" />
    </parameterset>
  </module>
  <module name="scoring">
    <parameterset type="scoringParameters">
      <param name="subpopulation" value="null" />
      <parameterset type="modeParams"><param name="mode" value="car" /><param name="constant" value="0.5" /></parameterset>
    </parameterset>
  </module>
</config>
"""
# person, dep, travel time, metres, mode
TOWN_TRIPS = [
    ("r1", "07:50:00", "00:20:00", 4000, "car"),
    ("r1", "16:00:00", "00:20:00", 4000, "car"),
    ("r1", "24:10:00", "00:10:00", 80, "walk"),
    ("r2", "08:00:00", "00:10:00", 160, "walk"),
    ("r2", "09:00:00", "00:10:00", 1600, "bike"),
    ("r2", "10:00:00", "00:10:00", 4800, "ride"),
    ("r2", "11:00:00", "00:10:00", 3200, "pt"),
    ("v1", "07:00:00", "00:20:00", 4000, "car"),
]
# a -> b -> c heading north, 1 km each; `back` heads south beside b
TOWN_LINKS = """link;from_node;to_node;length;freespeed;capacity;lanes;modes;vol_car;geometry
a;1;2;1000;10;100;1;car;3;LINESTRING( 360000 360000, 360000 361000 )
b;2;3;1000;10;100;1;car;3;LINESTRING( 360000 361000, 360000 362000 )
c;3;4;1000;10;100;1;car;0;LINESTRING( 360000 362000, 360000 363000 )
back;3;2;1000;10;100;1;car;0;LINESTRING( 359990 362000, 359990 361000 )
"""


def gz(path, text):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(text)


def plans_xml():
    route = (
        '<leg mode="car">\n<route type="links" start_link="a">a b c</route>\n</leg>\n'
    )
    other = (
        '<leg mode="car">\n<route type="links" start_link="c">c c c</route>\n</leg>\n'
    )
    n = {"r1": 2, "r2": 0, "v1": 1}
    return (
        "<population>\n"
        + "".join(
            f'<person id="{p}">\n<plan score="1" selected="no">\n{other * 3}</plan>\n'
            f'<plan score="1" selected="yes">\n{route * k}</plan>\n</person>\n'
            for p, k in n.items()
        )
        + "</population>\n"
    )


@pytest.fixture
def run(tmp_path):
    d = tmp_path / "R-s7"
    d.mkdir()
    trips = pd.DataFrame(
        TOWN_TRIPS,
        columns=["person", "dep_time", "trav_time", "euclidean_distance", "main_mode"],
    )
    trips["trip_id"] = [f"t{i}" for i in range(len(trips))]
    trips["trip_number"] = trips.groupby("person").cumcount() + 1
    trips["traveled_distance"] = trips.euclidean_distance * 1.3
    trips["longest_distance_mode"] = trips["modes"] = trips.main_mode
    trips["wait_time"] = "00:00:00"
    legs = trips.assign(
        mode=trips.main_mode, start_x=360000, start_y=360000, end_x=360000, end_y=363000
    )
    gz(d / "output_trips.csv.gz", trips.to_csv(sep=";", index=False))
    gz(d / "output_legs.csv.gz", legs.to_csv(sep=";", index=False))
    gz(d / "output_persons.csv.gz", PERSONS)
    gz(d / "output_links.csv.gz", TOWN_LINKS)
    gz(d / "output_plans.xml.gz", plans_xml())
    (d / "output_config.xml").write_text(
        TOWN_CONFIG.format(plans="data/plans_50pct.xml.gz")
    )
    for it, mode in ((1, "walk"), (3, "car")):
        (d / "ITERS" / f"it.{it}").mkdir(parents=True)
        t = trips.assign(main_mode=[mode, *trips.main_mode[1:]])
        gz(
            d / "ITERS" / f"it.{it}" / f"{it}.trips.csv.gz",
            t.to_csv(sep=";", index=False),
        )
    return d


def count_targets():
    """Two count points, N of S, counted at 7 and 8 only; no link is near P2."""
    rows = [
        (p, area, 17.0, 51.1, x, 361500.0, "S", dst, h, n)
        for p, area, x, dst, n in (
            ("P1", "Ring 3", 360003.0, "N", 4.0),
            ("P2", "Ring 1", 370000.0, "N", 9.0),
        )
        for h in (7, 8)
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "point_id",
            "area",
            "lon",
            "lat",
            "x2180",
            "y2180",
            "src",
            "dst",
            "hour",
            "target_d",
        ],
    )


REPORT_SETTINGS = {
    "population": {"name": "residents", "column": "subpopulation", "value": "person"},
    "modes": MODES,
    "calibration": {"tolerance": {"max_pp": 1.0, "max_rel": 0.1}},
    "report": {
        "share_caution_factor": 2,
        "misplaced_hours": {"ok": 0.05, "caution": 0.10},
        "ratio_band": [0.8, 1.25],
        "caution_modes": ["car", "pt"],
        "hexagon_m": 500,
        "anchor_hours": [9, 10, 11, 12, 13, 19, 20],
        "handoff_hours": [10, 13],
    },
    "volumes": {"hours": [6, 20]},
    "targets": {
        "counts": {
            "gateway_areas": ["Kordon Wrocławia"],
            "validation_areas": ["Ring 3"],
        }
    },
}


@pytest.fixture
def targets(tmp_path):
    t, aux = tmp_path / "tv1" / "targets", tmp_path / "tv1" / "aux"
    t.mkdir(parents=True)
    aux.mkdir()
    pd.DataFrame(
        {
            "population": "residents",
            "mode_group": MODES,
            "share": [0.4, 0.2, 0.2, 0.1, 0.1],
            "n_trips_unweighted": 10,
            "source": "s",
            "definition": "d",
        }
    ).to_csv(t / "mode_share.csv", index=False)
    pd.DataFrame(
        {
            "grp": [*MODES, "all"],
            "dist_km_wmean": 4.0,
            "dist_km_wmedian": 4.0,
            "dur_min_wmean": 20.0,
            "dur_min_wmedian": 20.0,
        }
    ).to_csv(aux / "distance_duration_by_mode.csv", index=False)
    pd.DataFrame({"grp": MODES, "band": "3-5", "share_of_mode": 1.0}).to_csv(
        aux / "distance_bands_by_mode.csv", index=False
    )
    pd.DataFrame(
        {
            "hour": [7, 8, 16],
            "bike": [None, 50.0, None],
            "car": [100.0, 50.0, 100.0],
            "other": None,
            "pt": None,
            "ride": None,
            "walk": None,
            "n_trips": 100,
            "weighted_trips": [100.0, 100.0, 100.0],
        }
    ).to_csv(aux / "mode_group_shares_by_hour.csv", index=False)
    count_targets().to_csv(t / "counts.csv", index=False)
    return t / "mode_share.csv"


@pytest.fixture
def report(run, targets):
    """Builds the report of the made-up run; keyword arguments go to runreport.build."""

    def build(**kw):
        return runreport.build(
            run, REPORT_SETTINGS, targets, progress=lambda m: None, **kw
        )

    return build
