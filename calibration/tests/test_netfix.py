import gzip

import pytest

from wroclaw_calib import netfix

# a - b - c - d on a one-way main road; e crosses at c, a signal stands just before d
NODES = {"1": 0, "2": 400, "3": 800, "4": 1200, "5": 1180, "6": 0}
OSM = """<osm>
{nodes}
  <way id="10"><nd ref="1"/><nd ref="2"/><tag k="highway" v="primary"/><tag k="oneway" v="yes"/><tag k="lanes" v="2"/></way>
  <way id="11">
    <nd ref="2"/><nd ref="3"/>
    <tag k="highway" v="primary"/><tag k="oneway" v="yes"/>
  </way>
  <way id="12">
    <nd ref="3"/><nd ref="5"/><nd ref="4"/>
    <tag k="highway" v="primary"/><tag k="oneway" v="yes"/>
    <tag k="lanes" v="3"/>
    <tag k="lanes:bus" v="1"/>
    <tag k="bus:lanes" v="yes|yes|designated"/>
  </way>
  <way id="13">
    <nd ref="6"/><nd ref="3"/>
    <tag k="highway" v="{side}"/>
  </way>
</osm>
"""


def make(tmp_path, side="residential", speed=13.89):
    from pyproj import Transformer

    tr = Transformer.from_crs(2180, 4326, always_xy=True)
    rows, xy = [], {}
    for n, x in NODES.items():
        p = (360000 + x, 362000) if n != "6" else (360800, 361600)
        xy[n] = p
        lon, lat = tr.transform(*p)
        tag = '<tag k="highway" v="traffic_signals"/>' if n == "5" else ""
        rows.append(f'  <node id="{n}" lon="{lon}" lat="{lat}">{tag}</node>')
    osm = tmp_path / "x.osm"
    osm.write_text(OSM.format(nodes="\n".join(rows), side=side))
    net = tmp_path / "net.xml.gz"
    links = [("10", "1", "2", 400, 1800, 2), ("11", "2", "3", 400, 900, 1), ("12", "3", "4", 400, 5400, 3), ("13", "6", "3", 400, 900, 1), ("-13", "3", "6", 400, 900, 1)]  # fmt: skip
    with gzip.open(net, "wt") as f:
        for n in "12346":
            f.write(f'<node id="{n}" x="{xy[n][0]}" y="{xy[n][1]}" />\n')
        for i, a, b, m, cap, lanes in links:
            v = speed if "13" in i else 13.89
            cap = 1800 if "13" in i and v != 13.89 else cap
            f.write(f'<link id="{i}" from="{a}" to="{b}" length="{m}" freespeed="{v}" capacity="{cap}" permlanes="{lanes}" />\n')  # fmt: skip
    return osm, net


def fixed(tmp_path, side="residential", patch=None, speed=13.89, capacities=True):
    osm, net = make(tmp_path, side, speed)
    links, _ = netfix.read_links(net)
    patch = {("11", "forward"): netfix.Entry(2)} if patch is None else patch
    return netfix.fixed_links(links, netfix.read_osm(osm), patch, 1800, 900, capacities)


def test_patch_fills_the_missing_lanes_and_a_bus_lane_is_no_car_lane(tmp_path):
    f = fixed(tmp_path)
    assert f.new_lanes.to_dict() == {"10": 2, "11": 2, "12": 2, "13": 1, "-13": 1}
    assert f.lane_reason["11"] == "patch" and f.lane_reason["12"] == "bus lane"


def test_capacity_follows_the_end_of_the_link_and_not_the_speed(tmp_path):
    f = fixed(tmp_path)
    assert f.interrupted["12"] == "signal"
    assert f.new_capacity.to_dict() == {"10": 3600, "11": 3600, "12": 1800, "13": 900, "-13": 900}  # fmt: skip
    assert f.interrupted["13"] == "higher class"


def test_crossing_of_the_same_class_interrupts_both(tmp_path):
    f = fixed(tmp_path, side="primary")
    assert f.interrupted["11"] == f.interrupted["13"] == "same class"


def test_signal_behind_a_junction_does_not_count(tmp_path):
    osm = netfix.read_osm(make(tmp_path)[0])
    osm.tags["5"] = {"highway": "traffic_signals", "traffic_signals:direction": "backward"}  # fmt: skip
    links, _ = netfix.read_links(tmp_path / "net.xml.gz")
    f = netfix.fixed_links(links, osm, {}, 1800, 900)
    assert f.interrupted["12"] == ""


def test_network_keeps_everything_else(tmp_path):
    f, out = fixed(tmp_path), tmp_path / "out.xml.gz"
    assert netfix.write_network(tmp_path / "net.xml.gz", out, f) == 3
    old = gzip.open(tmp_path / "net.xml.gz", "rt").read().splitlines()
    new = gzip.open(out, "rt").read().splitlines()
    assert [a for a, b in zip(old, new) if a == b] == [x for x in old if "<node" in x or '13"' in x.split("from")[0]]  # fmt: skip
    assert 'freespeed="13.89" capacity="3600" permlanes="2"' in new[6]


def test_bare_count_of_bus_lanes_closes_no_lane():
    # nobody can tell whether `lanes` counts the bus lane or not
    assert netfix.bus_lanes({"lanes:bus": "1", "oneway": "yes"}, "forward", 2) == 0
    assert netfix.bus_lanes({"bus:lanes": "yes|designated", "oneway": "yes"}, "forward", 2) == 1  # fmt: skip
    assert netfix.bus_lanes({"bus:lanes": "yes|designated", "oneway": "yes"}, "forward", 3) == 0  # fmt: skip


def test_patch_says_which_lanes_are_closed_to_cars(tmp_path):
    entry = netfix.Entry(3, "yes|yes|no", osm_lanes=2)
    f = fixed(tmp_path, patch={("10", "forward"): entry})
    assert f.new_lanes["10"] == 2 and f.lane_reason["10"] == ""
    f = fixed(tmp_path, patch={("12", "forward"): netfix.Entry(3, "yes|yes|yes", 3)})
    assert f.new_lanes["12"] == 3


def test_untagged_tertiary_street_gets_the_urban_limit_and_its_capacity(tmp_path):
    f = fixed(tmp_path, side="tertiary", speed=22.22, capacities=False)
    assert f.new_speed["13"] == 13.89 and f.new_capacity["13"] == 900
    assert f.new_speed["10"] == 13.89 and f.new_capacity["10"] == 1800  # primary, as it was  # fmt: skip


def test_speed_stays_where_it_is_not_the_default_of_the_converter(tmp_path):
    f = fixed(tmp_path, side="tertiary", speed=11.11, capacities=False)
    assert f.new_speed["13"] == 11.11 and f.new_capacity["13"] == 1800


@pytest.mark.parametrize(
    "tags, limit",
    [
        ({}, 50),
        ({"maxspeed:type": "PL:urban"}, 50),
        ({"source:maxspeed": "PL:rural"}, 90),
        ({"maxspeed:type": "PL:zone30"}, 30),
        ({"maxspeed": "40"}, None),
        ({"maxspeed:forward": "40"}, None),
        ({"highway": "secondary"}, None),
    ],
)
def test_limit_of_a_street_without_a_number(tags, limit):
    assert netfix.missing_limit({"highway": "tertiary", **tags}) == limit


def osm_copy(tmp_path, patch, side="residential"):
    osm, _ = make(tmp_path, side)
    ways = netfix.read_osm(osm).ways
    out = tmp_path / "y.osm"
    n = netfix.write_osm(osm, out, netfix.osm_changes(patch, ways))
    old, new = osm.read_text().splitlines(), out.read_text().splitlines()
    added, removed = set(new) - set(old), set(old) - set(new)
    return n, {x.strip() for x in added}, {x.strip() for x in removed}, netfix.read_osm(out).ways  # fmt: skip


def test_osm_copy_gets_the_tag_and_nothing_else(tmp_path):
    n, added, removed, ways = osm_copy(tmp_path, {("11", "forward"): netfix.Entry(2)})
    assert n == 1 and added == {'<tag k="lanes" v="2"/>'} and not removed
    assert ways["11"][0]["lanes"] == "2"


def test_osm_copy_gets_the_limit_that_the_tags_lack(tmp_path):
    n, added, removed, ways = osm_copy(tmp_path, {}, side="tertiary")
    assert n == 1 and added == {'<tag k="maxspeed" v="50"/>'} and not removed
    assert ways["13"][0]["maxspeed"] == "50"


def test_osm_copy_replaces_wrong_lane_tags(tmp_path):
    n, _, _, ways = osm_copy(
        tmp_path, {("12", "forward"): netfix.Entry(4, "yes|yes|no|yes", 3)}
    )
    tags = ways["12"][0]
    assert n == 1 and tags["lanes"] == "4"
    assert tags["vehicle:lanes"] == "yes|yes|no|yes"
    assert tags["bus:lanes"] == "yes|yes|designated|yes"
    assert "lanes:bus" not in tags  # netconvert closes the rightmost lane for it


@pytest.mark.parametrize(
    "way, entry, message",
    [
        ("99", netfix.Entry(2), "not in"),
        ("10", netfix.Entry(3), "has a lanes tag"),
        ("10", netfix.Entry(3, osm_lanes=1), "OSM has 2"),
        ("11", netfix.Entry(3, osm_lanes=1), "OSM has none"),
    ],
)
def test_stale_patch_stops(tmp_path, way, entry, message):
    ways = netfix.read_osm(make(tmp_path)[0]).ways
    with pytest.raises(ValueError, match=message):
        netfix.check_patch({(way, "forward"): entry}, ways)


def test_two_way_street():
    E = netfix.Entry
    both = {"forward": E(2), "backward": E(1)}
    assert netfix.patch_tags({}, both) == {"lanes": "3", "lanes:forward": "2", "lanes:backward": "1"}  # fmt: skip
    with pytest.raises(ValueError):
        netfix.patch_tags({}, {"forward": E(2)})
    # one direction is enough where OSM has the lanes of the other
    t = {"lanes": "4", "lanes:forward": "2", "lanes:backward": "2"}
    assert netfix.patch_tags(t, {"backward": E(2, "yes|no", 2)}) == {
        "lanes": "4",
        "lanes:backward": "2",
        "vehicle:lanes:backward": "yes|no",
        "bus:lanes:backward": "yes|designated",
    }


def test_lanes_of_a_direction():
    lanes = netfix.direction_lanes
    assert lanes({"lanes": "3", "oneway": "yes"}, "forward") == 3
    assert lanes({"lanes": "2"}, "backward") == 1
    assert lanes({"lanes": "3", "lanes:forward": "2"}, "backward") == 1
    assert lanes({"lanes": "3"}, "forward") is None and lanes({}, "forward") is None


@pytest.mark.parametrize("extra", ["lanes: 7", "lanes: 2\n  vehicle_lanes: yes|no|yes"])
def test_bad_entry_in_the_file(tmp_path, extra):
    p = tmp_path / "p.yaml"
    p.write_text(f"- way: 1\n  direction: forward\n  {extra}\n  evidence: x\n")
    with pytest.raises(ValueError, match="bad entry"):
        netfix.read_patch(p)


def test_patch_in_the_repository_is_valid():
    from wroclaw_calib import settings

    s = settings.load()
    assert netfix.read_patch(s.path(s["network_fix"]["lanes"]))


def test_osm_file_can_be_patched_without_a_matsim_network(tmp_path):
    from wroclaw_calib import settings

    osm, _ = make(tmp_path, side="tertiary")
    patch = tmp_path / "p.yaml"
    patch.write_text("- {way: 11, direction: forward, lanes: 2, evidence: x}\n")
    s = settings.load()
    s["network_fix"]["lanes"] = str(patch)
    out = tmp_path / "y.osm"
    assert netfix.build(s, osm, None, None, out) == {"osm_ways_changed": 2}
    assert netfix.read_osm(out).ways["11"][0]["lanes"] == "2"
    with pytest.raises(ValueError, match="nothing to write"):
        netfix.build(s, osm, None, None)
