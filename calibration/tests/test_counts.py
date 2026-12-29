import numpy as np
import pandas as pd
import pytest

from conftest import count_targets
from wroclaw_calib import counts, traffic


def points(**kw):
    p = {
        "point_id": "P",
        "src": "S",
        "dst": "N",
        "area": "A",
        "x2180": 360003.0,
        "y2180": 361500.0,
    }
    return pd.DataFrame([{**p, **kw}])


def test_a_point_takes_the_link_that_heads_its_way(run):
    links = traffic.read_links(run)
    north = counts.match_points(points(), links).iloc[0]
    south = counts.match_points(points(src="N", dst="S"), links).iloc[0]
    assert links.link[north.link_row] == "b" and links.link[south.link_row] == "back"
    assert north.dist_m == pytest.approx(3) and north.doubt == ""


def test_doubtful_and_missing_matches_are_marked(run):
    links = traffic.read_links(run)
    far = counts.match_points(points(x2180=360030.0), links).iloc[0]
    assert "daleko" in far.doubt and far.link_row >= 0
    gone = counts.match_points(points(x2180=365000.0), links).iloc[0]
    assert gone.link_row == -1 and gone.doubt == "brak odcinka"
    twin = links.iloc[[1]].assign(link="twin", x0=360008, x1=360008, vol_car=500)
    rival = counts.match_points(
        points(), pd.concat([links, twin], ignore_index=True)
    ).iloc[0]
    assert "inny odcinek obok" in rival.doubt


def test_counts_use_only_the_counted_hours(run):
    links = traffic.read_links(run)
    hourly = np.zeros((len(links), traffic.HOURS))
    hourly[links.index[links.link == "b"][0], [7, 8, 16]] = [1, 1, 5]
    directions, hours = counts.compare(count_targets(), links, hourly, scale=2)
    d = directions.set_index("point_id")
    # 2 cars x 2; not the ones at 16
    assert d.loc["P1", "counted"] == 8 and d.loc["P1", "simulated"] == 4
    assert pd.isna(d.loc["P2", "simulated"])
    assert sorted(hours.hour.unique()) == [7, 8]
    a = counts.by_area(directions).set_index("area")
    assert a.loc["Ring 3", "ratio"] == 0.5 and a.loc["Ring 1", "matched"] == 0


def test_a_reviewed_match_replaces_the_nearest_link(run):
    links = traffic.read_links(run)
    twin = links.iloc[[1]].assign(link="twin", x0=360008, x1=360008, vol_car=500)
    links = pd.concat([links, twin], ignore_index=True)
    m = counts.match_points(points(), links, {("P", "S", "N"): "twin"}).iloc[0]
    assert links.link[m.link_row] == "twin" and m.doubt == ""
    assert m.dist_m == pytest.approx(5)
    with pytest.raises(ValueError, match="nowhere"):
        counts.match_points(points(), links, {("P", "S", "N"): "nowhere"})


def test_reviewed_matches_are_read_from_a_file(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("point_id,src,dst,link,evidence\nP,S,N,b,name of the street\n")
    assert counts.read_matches(p) == {("P", "S", "N"): "b"}
    assert counts.read_matches(tmp_path / "none.csv") == {}
    p.write_text("point_id,src,dst,link,evidence\nP,S,N,b,\n")
    with pytest.raises(ValueError, match="evidence"):
        counts.read_matches(p)
