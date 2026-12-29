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
  <way id="12"><nd ref="3"/><nd ref="5"/><nd ref="4"/><tag k="highway" v="primary"/><tag k="oneway" v="yes"/><tag k="lanes" v="3"/><tag k="bus:lanes" v="yes|yes|designated"/></way>
  <way id="13"><nd ref="6"/><nd ref="3"/><tag k="highway" v="{side}"/></way>
</osm>
"""


def make(tmp_path, side="residential"):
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
            f.write(f'<link id="{i}" from="{a}" to="{b}" length="{m}" freespeed="13.89" capacity="{cap}" permlanes="{lanes}" />\n')  # fmt: skip
    return osm, net


def fixed(tmp_path, side="residential", patch=None):
    osm, net = make(tmp_path, side)
    links, _ = netfix.read_links(net)
    patch = {("11", "forward"): 2} if patch is None else patch
    return netfix.fixed_links(links, netfix.read_osm(osm), patch, 1800, 900)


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


def test_osm_copy_gets_the_tag_and_nothing_else(tmp_path):
    osm, _ = make(tmp_path)
    ways = netfix.read_osm(osm).ways
    out = tmp_path / "y.osm"
    assert netfix.write_osm(osm, out, {("11", "forward"): 2}, ways) == 1
    added = set(out.read_text().splitlines()) - set(osm.read_text().splitlines())
    assert added == {'    <tag k="lanes" v="2"/>'}
    assert netfix.read_osm(out).ways["11"][0]["lanes"] == "2"


@pytest.mark.parametrize("way, message", [("99", "not in"), ("10", "has a lanes tag")])
def test_stale_patch_stops(tmp_path, way, message):
    ways = netfix.read_osm(make(tmp_path)[0]).ways
    with pytest.raises(ValueError, match=message):
        netfix.check_patch({(way, "forward"): 2}, ways)


def test_two_way_street_needs_both_directions():
    assert netfix.patch_tags({}, {"forward": 2, "backward": 1}) == {"lanes": "3", "lanes:forward": "2", "lanes:backward": "1"}  # fmt: skip
    with pytest.raises(ValueError):
        netfix.patch_tags({}, {"forward": 2})


def test_patch_in_the_repository_is_valid():
    from wroclaw_calib import settings

    s = settings.load()
    assert netfix.read_patch(s.path(s["network_fix"]["lanes"]))
