import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import gz

from wroclaw_calib import cli, settings, traffic
from wroclaw_calib import sumo_export as sx

# One street, nodes n0..n6 every km from west to east. The ring holds n2, n3 and n4.
X0, Y0 = 360000, 362000
STREET = [f"10#{k}" for k in range(6)]
BACK = [f"-10#{k}" for k in range(6)]
H = 3600


def ring(x0=1500, x1=4500):
    from shapely import box

    return box(X0 + x0, Y0 - 500, X0 + x1, Y0 + 500)


# person, subpopulation, departure, seconds per link driven, route
CARS = [
    ("home_1", "person", 10 * H, 100, STREET[2:4]),  # inside
    ("home_1", "person", 11 * H, 100, STREET[0:4]),  # in
    ("v1", "external", 12 * H, 100, STREET[2:6]),  # out
    ("bg_0", "background", 13 * H, 100, STREET),  # through
    # out at the east end and back in: two parts
    ("r2", "person", 11 * H + 1800, 100, STREET[3:6] + BACK[5:2:-1]),
    ("r3", "person", 5 * H, 100, STREET),  # long before the window
    ("r4", "person", 10 * H - 250, 100, STREET),  # in the ring when the window opens
    (
        "r5",
        "person",
        12 * H,
        100,
        STREET[0:2],
    ),  # reaches the ring only by its last link
    ("r6", "person", 12 * H, 100, STREET[0:1]),  # stays on one link outside
    ("r7", "person", 12 * H, 100, STREET[2:3]),  # stays on one link inside
]


def hms(t):
    return f"{t // H:02d}:{t // 60 % 60:02d}:{t % 60:02d}"


@pytest.fixture
def town(tmp_path):
    d = tmp_path / "run"
    d.mkdir()
    links = ["link;from_node;to_node;length;freespeed;capacity;lanes;modes;vol_car;geometry"]  # fmt: skip
    for names, step in ((STREET, 1), (BACK, -1)):
        for k, name in enumerate(names):
            a, b = (k, k + 1) if step == 1 else (k + 1, k)
            volume = sum(r[:-1].count(name) for *_, r in CARS)
            links.append(
                f"{name};n{a};n{b};1000;10;1800;2;car;{volume};"
                f"LINESTRING( {X0 + 1000 * a} {Y0}, {X0 + 1000 * b} {Y0} )"
            )
    gz(d / "output_links.csv.gz", "\n".join(links) + "\n")
    legs = pd.DataFrame(
        [
            (p, hms(dep), hms(sec * (len(r) - 1)), "car", X0, Y0, X0, Y0)
            for p, _, dep, sec, r in CARS
        ],
        columns="person dep_time trav_time mode start_x start_y end_x end_y".split(),
    )
    gz(d / "output_legs.csv.gz", legs.to_csv(sep=";", index=False))
    who = {p: g for p, g, *_ in CARS}
    gz(d / "output_persons.csv.gz", "person;subpopulation\n" + "".join(f"{p};{g}\n" for p, g in who.items()))  # fmt: skip
    plans = "".join(
        f'<person id="{p}">\n<plan selected="yes">\n'
        + "".join(
            f'<route type="links" start_link="x">{" ".join(r)}</route>\n'
            for q, *_, r in CARS
            if q == p
        )
        + "</plan>\n</person>\n"
        for p in who
    )
    gz(d / "output_plans.xml.gz", plans)
    (d / "output_config.xml").write_text(
        '<config><module name="plans"><param name="inputPlansFile" value="plans_10pct.xml.gz"/></module>'
        '<module name="global"><param name="coordinateSystem" value="EPSG:2180"/></module></config>'
    )
    return d


@pytest.fixture
def s(tmp_path):
    sx.write_boundary(tmp_path / "ring.geojson", ring(), {"status": "provisional"})
    data = {
        "population": {"column": "subpopulation"},
        "report": {"handoff_hours": [10, 13]},
        "sumo_export": {
            "boundary": "ring.geojson",
            "spread_s": 600,
            "seed": 1,
            "trip_types": {
                "person": "resident",
                "external": "visitor",
                "background": "background",
            },
        },
    }
    return settings.Settings(data, tmp_path / "calibration.yaml")


@pytest.fixture
def export(town, s, tmp_path):
    info = sx.build(s, town, tmp_path / "out", progress=lambda m: None)
    return info, sx.read(tmp_path / "out")


@pytest.mark.parametrize(
    "link, want",
    [
        ("1000046709", ("1000046709", "forward", "", "")),
        ("-1000512183#2", ("1000512183", "backward", "2", "")),
        ("1284401539#1-AddedOnRampEdge", ("1284401539", "forward", "1", "on")),
        ("1522614213-AddedOffRampEdge", ("1522614213", "forward", "", "off")),
        ("gneE12", ("", "", "", "")),
    ],
)
def test_a_link_id_gives_the_osm_way_direction_and_segment(link, want):
    assert sx.parse_link_id(link) == want


def test_a_link_belongs_to_the_ring_if_one_of_its_ends_does(town):
    links = traffic.read_links(town)
    role = dict(zip(links.link, sx.roles(links, ring())))
    assert [role[k] for k in STREET] == ["", "entry", "inside", "inside", "exit", ""]
    assert [role[k] for k in BACK] == ["", "exit", "inside", "inside", "entry", ""]


def test_trips_are_cut_into_their_parts_inside_the_ring(export):
    _, e = export
    t = e.trips.set_index(["trip_id", "part"])
    assert t.index.tolist() == [(0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (4, 2), (6, 1), (7, 1)]  # fmt: skip
    assert t.relation.tolist() == ["inside", "in", "out", "through", "out", "in", "through", "in"]  # fmt: skip
    assert t.trip_type.loc[[1, 2, 3]].tolist() == ["resident", "visitor", "background"]
    assert t.route[(3, 1)].split() == STREET[1:5]
    assert t.route[(4, 1)].split() == STREET[3:5]
    assert t.route[(4, 2)].split() == [BACK[4], BACK[3]]
    assert (t.weight == 10).all()


def test_a_part_starts_when_the_car_drives_onto_its_first_link(export):
    _, e = export
    t = e.trips.set_index(["trip_id", "part"])
    # a car starts at the end of the first link of its trip: the first link takes no time
    assert t.entry_s[(3, 1)] == 13 * H and t.exit_s[(3, 1)] == 13 * H + 400
    assert t.leave_s[(3, 1)] == " ".join(str(13 * H + k) for k in (100, 200, 300, 400))
    assert t.entry_s[(2, 1)] == 12 * H and t.exit_s[(2, 1)] == 12 * H + 200
    assert t.entry_s[(4, 2)] == t.exit_s[(4, 1)] + 200
    assert t.entry_link[(4, 2)] == BACK[4] and t.exit_link[(4, 1)] == STREET[4]


def test_every_copy_keeps_the_route_and_moves_all_parts_of_its_trip_alike(export):
    _, e = export
    v = e.vehicles.merge(e.trips, on=["trip_id", "part"])
    assert v.vehicle_id.is_unique and e.vehicles.depart_s.is_monotonic_increasing
    moved = (v.depart_s - v.entry_s).round(1)
    assert moved.between(-300, 300).all()
    middle = v[v.trip_id == 1]
    assert len(middle) == 10
    # one copy in each tenth of the ten minutes
    slot = np.floor((middle.depart_s - middle.entry_s + 300) / 60)
    assert sorted(slot) == list(range(10))
    two = v.assign(moved=moved)[v.trip_id == 4].pivot(index="copy", columns="part", values="moved")  # fmt: skip
    assert len(two) == 10 and (two[1] == two[2]).all()


def test_only_copies_in_the_ring_during_the_window_are_vehicles(export):
    _, e = export
    v = e.vehicles.merge(e.trips, on=["trip_id", "part"])
    end = v.depart_s + v.exit_s - v.entry_s
    assert (end > 10 * H).all() and (v.depart_s < 14 * H).all()
    assert 0 < (v.trip_id == 6).sum() < 10


def test_the_draw_does_not_depend_on_the_boundary(town, s, tmp_path, export):
    sx.write_boundary(tmp_path / "small.geojson", ring(2500, 3500), {})
    sx.build(s, town, tmp_path / "small", boundary=tmp_path / "small.geojson", progress=lambda m: None)  # fmt: skip
    small, big = sx.read(tmp_path / "small"), export[1]

    def shifts(e):
        v = e.vehicles[e.vehicles.trip_id == 3].merge(e.trips, on=["trip_id", "part"])
        return (v.depart_s - v.entry_s).set_axis(v["copy"]).sort_index().round(1)

    pd.testing.assert_series_equal(shifts(small), shifts(big))


def test_volumes_of_the_export_are_those_of_the_run(export):
    info, e = export
    c = e.check.set_index(["link_id", "hour"])
    assert (c.export == c.run).all()
    assert c.run.sum() == 10 * (
        1 + 2 + 3 + 4 + 3 + 2
    )  # trip 7 leaves no link of the ring
    assert info["check"]["link_hours_that_differ"] == 0


def test_a_lost_or_doubled_part_is_caught(export, town, s, tmp_path):
    _, e = export
    for wrong in (e.trips.iloc[1:], pd.concat([e.trips, e.trips.iloc[:1]])):
        with pytest.raises(ValueError, match="link and hour"):
            sx.verify(sx.volumes_of(wrong), e.check)


def test_what_is_left_out_is_counted(export):
    info, _ = export
    assert info["left_out"]["trips_without_a_route"] == 0
    assert info["left_out"]["trips_that_never_leave_their_link"] == 1
    assert info["counts"]["trips"] == 7 and info["counts"]["parts"] == 8


def test_the_files_name_no_person_and_say_what_they_come_from(export, tmp_path):
    info, _ = export
    for f in (tmp_path / "out").iterdir():
        text = pd.io.common.get_handle(f, "r", compression="infer").handle.read()
        assert "home_1" not in text, f.name
    m = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert m == info
    assert m["format"] == {"name": "wroclaw-matsim-demand", "version": sx.VERSION}
    assert m["window_s"] == [10 * H, 14 * H] and m["weight"] == 10
    assert m["boundary"]["status"] == "provisional" and len(m["boundary"]["sha256"]) == 64  # fmt: skip


def test_links_carry_what_a_mapping_needs(export):
    _, e = export
    k = e.links.set_index("link_id").loc["-10#2"]
    assert (k.osm_way_id, k.direction, k.segment) == ("10", "backward", "2")
    assert (k.from_x, k.to_x, k.length_m, k.lanes) == (X0 + 3000, X0 + 2000, 1000, 2)
    assert 16.9 < k.from_lon < 17.1 and 51.0 < k.from_lat < 51.2
    assert set(e.links.link_id) == {*STREET[1:5], *BACK[1:5]}


def test_a_sample_that_is_no_whole_number_of_copies_is_refused(town, s, tmp_path):
    with pytest.raises(ValueError, match="whole number"):
        sx.build(s, town, tmp_path / "o", sample=0.3, progress=lambda m: None)


def test_a_missing_boundary_says_what_to_run(town, s, tmp_path):
    (tmp_path / "ring.geojson").unlink()
    with pytest.raises(FileNotFoundError, match="wroclaw-calib ring2"):
        sx.build(s, town, tmp_path / "o", progress=lambda m: None)


def test_an_old_file_is_not_left_next_to_a_new_export(town, s, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "trips.csv.gz").write_text("old")
    with pytest.raises(FileExistsError):
        sx.build(s, town, tmp_path / "out", progress=lambda m: None)


def test_the_provisional_ring_lies_a_margin_outside_the_count_points():
    from shapely import points

    counts = pd.DataFrame(
        {
            "area": ["Ring 2"] * 4 + ["Ring 3"],
            "x2180": [0.0, 1000, 1000, 0, 5000],
            "y2180": [0.0, 0, 1000, 1000, 0],
        }
    )
    p = sx.provisional_ring(counts, "Ring 2", 200)
    inner = points(counts.x2180[:4], counts.y2180[:4])
    assert p.contains(inner).all()
    assert min(p.exterior.distance(q) for q in inner) == pytest.approx(200, abs=1)
    assert not p.contains(points(5000, 0))


def test_a_boundary_survives_the_way_to_the_file_and_back(tmp_path):
    sx.write_boundary(tmp_path / "b.geojson", ring(), {"status": "provisional"})
    p, props = sx.read_boundary(tmp_path / "b.geojson")
    assert p.symmetric_difference(ring()).area < 50 and props["status"] == "provisional"


def test_hourly_link_times_replace_free_flow_times(town):
    links = traffic.read_links(town)
    secs = np.full((len(links), 24), 100.0)
    secs[2, 10] = 300.0  # the third link is slow from 10 to 11
    i = np.array([0, 1, 2, 3])
    t = traffic.leave_times(10 * H, 500.0, i, secs)
    assert (t - 10 * H).round().tolist() == [0, 100, 400, 500]
    t = traffic.leave_times(12 * H, 300.0, i, secs)
    assert (t - 12 * H).round().tolist() == [0, 100, 200, 300]


def test_command(town, s, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(settings, "load", lambda path: s)
    cli.main(["sumo-export", str(town), "--out", str(tmp_path / "cli")])
    assert json.loads(capsys.readouterr().out)["counts"]["parts"] == 8
    assert sx.read(tmp_path / "cli").vehicles.shape[0] > 0


# ---------------------------------------------------------------- the example in the contract

CONTRACT = Path(__file__).parents[2] / "docs" / "sumo-demand-contract.md"


@pytest.fixture
def example(tmp_path):
    """The tables of the contract, written as an export folder and read back."""
    d = tmp_path / "example"
    d.mkdir()
    blocks = re.findall(r"```csv\n(.*?)```", CONTRACT.read_text(), re.S)
    for name, text in zip(sx.FILES, blocks, strict=False):
        (gz if name.endswith(".gz") else Path.write_text)(d / name, text)
    return sx.read(d, check=False)


def test_the_example_in_the_contract_has_the_format_of_the_code(example, export):
    _, e = export
    for name in ("links", "trips", "vehicles"):
        assert list(getattr(example, name)) == list(getattr(e, name)), name
    assert f"format {sx.VERSION}" in CONTRACT.read_text().splitlines()[0]
    cars = sx.volumes_of(example.trips)
    assert cars.sum() == 2 * (4 + 2)
    assert sx.volumes_of(example.trips, example.vehicles).sum() == cars.sum()


@pytest.mark.skipif(not shutil.which("netconvert"), reason="needs SUMO")
def test_the_example_in_the_contract_runs_in_sumo(example, tmp_path):
    k, v = example.links, example.vehicles.merge(example.trips, on=["trip_id", "part"])
    nodes = {**{r.from_node: (r.from_x, r.from_y) for r in k.itertuples()},
             **{r.to_node: (r.to_x, r.to_y) for r in k.itertuples()}}  # fmt: skip
    (tmp_path / "n.nod.xml").write_text(
        "<nodes>" + "".join(f'<node id="{i}" x="{x}" y="{y}"/>' for i, (x, y) in nodes.items()) + "</nodes>"
    )  # fmt: skip
    (tmp_path / "n.edg.xml").write_text(
        "<edges>" + "".join(
            f'<edge id="{r.link_id}" from="{r.from_node}" to="{r.to_node}" numLanes="{r.lanes}" speed="{r.freespeed_ms}"/>'
            for r in k.itertuples()
        ) + "</edges>"
    )  # fmt: skip
    (tmp_path / "v.rou.xml").write_text(
        "<routes>" + "".join(
            f'<vehicle id="{r.vehicle_id}" depart="{r.depart_s}"><route edges="{r.route}"/></vehicle>'
            for r in v.itertuples()
        ) + "</routes>"
    )  # fmt: skip

    def call(*a):
        return subprocess.run(a, cwd=tmp_path, check=True, capture_output=True, text=True)  # fmt: skip

    call("netconvert", "-n", "n.nod.xml", "-e", "n.edg.xml", "-o", "n.net.xml")
    begin = str(int(v.depart_s.min()))
    call("sumo", "-n", "n.net.xml", "-r", "v.rou.xml", "-b", begin, "--statistic-output", "s.xml",
         "--tripinfo-output", "t.xml", "--no-step-log")  # fmt: skip
    stats = ET.parse(tmp_path / "s.xml").getroot()
    cars = stats.find("vehicles").attrib
    assert (cars["loaded"], cars["inserted"], cars["running"], cars["waiting"]) == ("4", "4", "0", "0")  # fmt: skip
    assert stats.find("teleports").get("total") == "0"
    done = {t.get("id") for t in ET.parse(tmp_path / "t.xml").getroot()}
    assert done == set(v.vehicle_id)
