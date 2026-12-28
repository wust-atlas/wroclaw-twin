import numpy as np
import pandas as pd
import pytest

from wroclaw_calib import background as bg
from wroclaw_calib import volumes

# a -> b -> c -> d in a row, 1 km each, and back; the count link is b -> c
XY = {"a": 0.0, "b": 1000.0, "c": 2000.0, "d": 3000.0}
ORDER = [("a", "b"), ("b", "c"), ("c", "d"), ("d", "c"), ("c", "b"), ("b", "a")]


@pytest.fixture
def net():
    return bg.Net(
        pd.DataFrame(
            {
                "link": [a + b for a, b in ORDER],
                "from_node": [a for a, _ in ORDER],
                "to_node": [b for _, b in ORDER],
                "x0": [XY[a] for a, _ in ORDER],
                "y0": 0.0,
                "x1": [XY[b] for _, b in ORDER],
                "y1": 0.0,
                "length": 1000.0,
                "freespeed": 10.0,
                "capacity": 900.0,
            }
        )
    )


def node(net, name):
    return int(np.flatnonzero(net.x == XY[name])[0])


def places(net, gate=False):
    cells = pd.DataFrame(
        {
            "x": [XY["a"], XY["d"]],
            "y": 0.0,
            "weight": [1, 1],
            "node": [node(net, "a"), node(net, "d")],
        }
    )
    gi = pd.DataFrame(columns=["link_row", "node", "weight"])
    if gate:
        gi = pd.DataFrame({"link_row": [0], "node": [node(net, "b")], "weight": [10.0]})
    go = pd.DataFrame(columns=["link_row", "node", "end_row", "weight"])
    return bg.Places(cells, gi, go, [np.array([[0.0, 0.0]]), np.array([[3000.0, 0.0]])])


def test_link_use_splits_trips_over_the_hours_in_which_they_pass(net):
    p = places(net)
    pairs = bg.seed_pattern(p, 1000)
    times = np.full((6, 24), 900.0)  # 15 minutes per link
    use = bg.link_use(p, pairs, net, times, {1: 0}, range(7, 9)).toarray()
    j = pairs.index[pairs.o == 0][0]
    # a -> d leaves the count link after 30 minutes: half of the trips in the next hour
    assert use[:, 2 * j] == pytest.approx([0.5, 0.5])
    # departures after 8:00: the part after 9:00 is outside the fit
    assert use[:, 2 * j + 1] == pytest.approx([0, 0.5])
    # d -> a drives the other direction
    assert use[:, 2 * (1 - j)] == pytest.approx([0, 0])


def test_a_trip_from_a_gate_passes_its_count_link_at_once(net):
    p = places(net, gate=True)
    pairs = bg.seed_pattern(p, 1000)
    use = bg.link_use(p, pairs, net, np.full((6, 24), 100.0), {0: 0}, range(7, 8))
    assert (use.toarray()[0, pairs.index[pairs.type == "in"]] == 1).all()


KINDS = np.arange(3)  # one pair of each type but through
FLAT = np.ones((3, 4))


def test_sizes_come_from_the_anchor_hours_and_stay_in_the_envelope():
    # one count per type and hour; residents exceed the count in hour 0, which is no anchor
    a = np.eye(12)
    gap = np.tile([-500.0, 100, 100, 100], 3)
    anchor = np.tile([False, True, True, True], 3)
    size = bg.fit_sizes(a, gap, np.full(12, 0.01), anchor, 0.8 * FLAT, 1.2 * FLAT)
    assert (size[:, 1:] >= 79).all() and (size[:, 1:] <= 126).all()
    # the excess does not remove the background, it only takes it to the lower edge
    level = size[:, 0] / 0.8
    assert (level > 80).all()
    assert (size <= level[:, None] * 1.2 + 1e-3).all()


def test_as_many_background_trips_go_in_as_out():
    gap = np.r_[np.full(4, 50.0), np.full(4, 100.0), np.full(4, 200.0)]
    size = bg.fit_sizes(np.eye(12), gap, np.full(12, 0.01), np.ones(12, bool), 0.5 * FLAT, 1.5 * FLAT)  # fmt: skip
    assert size[1].sum() == pytest.approx(size[2].sum(), rel=0.01)


def test_smoothing_evens_out_jumps_between_the_edges():
    gap = np.tile([50.0, 150, 50, 150], 3)

    def jump(smooth):
        s = bg.fit_sizes(np.eye(12), gap, np.full(12, 0.01), np.ones(12, bool), 0.5 * FLAT, 1.5 * FLAT, smooth)  # fmt: skip
        return np.abs(np.diff(s, axis=1)).max()

    assert jump(100) < 0.5 * jump(0)


def test_shares_sum_to_one_and_follow_the_gaps():
    from scipy.sparse import csr_matrix

    kind, start = np.array([0, 0, 1]), np.array([0.5, 0.5, 1.0])
    m = csr_matrix(np.diag([100.0, 100, 100]))
    args = (np.array([80.0, 20, 40]), np.full(3, 0.1), np.zeros(3, bool), kind, start)
    free = bg.fit_shares(m, *args, np.array([100.0, 100]), 1e-6)
    assert free == pytest.approx([0.8, 0.2, 1.0], abs=0.01)
    held = bg.fit_shares(m, *args, np.array([100.0, 100]), 1e4)
    assert held == pytest.approx(start, abs=0.01)


def test_saturated_counts_only_pull_upwards():
    from scipy.sparse import csr_matrix

    m, start = csr_matrix(np.diag([100.0, 100])), np.array([0.5, 0.5])
    low = np.array([True, False])
    x = bg.fit_shares(m, np.array([10.0, 50]), np.full(2, 0.1), low, np.zeros(2, int), start, np.array([100.0]), 1e-6)  # fmt: skip
    assert x == pytest.approx(start, abs=0.01)


def test_the_mix_does_not_flip_when_residents_fill_the_peak():
    """Two hours, one count inside and one at each gate. At the peak nothing is missing inside."""
    from scipy.sparse import csr_matrix

    pairs = pd.DataFrame({"type": bg.TYPES, "o": 0, "d": 0, "seed": 1.0})
    # observations: inside, gate in, gate out, for the two hours; pairs x hours in columns
    use = np.zeros((6, 8))
    for h in range(2):
        for i, passing in enumerate(["inside in out through", "in through", "out through"]):  # fmt: skip
            for k in passing.split():
                use[2 * i + h, 2 * bg.TYPES.index(k) + h] = 1
    count = np.array([1000.0, 1000, 500, 500, 500, 500])
    missing = np.array([-100.0, 800, 200, 300, 200, 300])
    anchor = np.tile([False, True], 3)
    group = np.array(["i7", "i11", "c7", "c11", "c7", "c11"])
    flat = np.ones((4, 2))
    x, size = bg.fit(
        csr_matrix(use), missing, count, np.zeros(6, bool), group, anchor, pairs,
        0.8 * flat, 1.2 * flat, np.array([50.0, 50.0]), 1.0, 10,
    )  # fmt: skip
    assert size[3].tolist() == [50, 50]
    mix = size / size.sum(axis=0)
    assert np.abs(mix[:, 0] - mix[:, 1]).max() < 0.1
    assert x.reshape(4, 2) == pytest.approx(size)
    # and the excess of the residents stays visible
    assert (use @ x)[0] > 300


def test_envelope_lies_between_vans_and_cars():
    d = pd.DataFrame(
        {
            "hour": [7, 11] * 2,
            "target_d": [300.0, 200, 60, 50],
            "target_e": [10.0, 20, 5, 10],
        }
    )
    gateway = pd.Series([True, True, False, False])
    low, high = bg.envelope(d, gateway, range(11, 12), range(7, 12))
    k = bg.TYPES.index
    assert (low[k("in"), 0], high[k("in"), 0]) == (0.5, 1.5)
    assert (low[k("inside"), 0], high[k("inside"), 0]) == (0.5, 1.2)
    assert low[:, 4].tolist() == high[:, 4].tolist() == [1, 1, 1, 1]


def test_anchor_hours_need_every_area_below_the_share():
    h = bg.anchor_hours([10, 60, 10, 10], [100.0] * 4, ["A", "B", "A", "B"], [7, 7, 11, 11], 0.5)  # fmt: skip
    assert h.tolist() == [11]


def test_share_change_between_hours():
    t = pd.DataFrame({"in": [50, 80], "out": [50, 20]}, index=[7, 8])
    assert bg.share_change(t) == pytest.approx(0.3)


def test_the_fit_never_sees_validation_areas_even_if_asked():
    t = pd.DataFrame(
        {
            "area": ["Ring 2", "Ring 3", "Ring 2"],
            "split": ["calibration", "validation", "calibration"],
            "hour": [7, 7, 23],
        }
    )
    d = bg.usable(t, ["Ring 2", "Ring 3"], range(5, 21))
    assert list(d.area) == ["Ring 2"]


def test_left_out_points_come_from_every_area_and_repeat():
    d = pd.DataFrame(
        {
            "point_id": [f"p{i}" for i in range(20)] * 2,
            "area": (["A"] * 10 + ["B"] * 10) * 2,
        }
    )
    out = bg.split_points(d, 0.2, 1)
    assert (d[out].drop_duplicates("point_id").groupby("area").size() == 2).all()
    assert (out == bg.split_points(d, 0.2, 1)).all()


def test_draw_meets_the_total_of_every_hour():
    trips = np.random.default_rng(1).random((500, 3))
    pair, hour = bg.draw(trips.ravel(), 3, 0.1, np.random.default_rng(2))
    assert np.abs(np.bincount(hour) - 0.1 * trips.sum(axis=0)).max() <= 1
    # an unlikely pair is not drawn more often than it should be
    assert np.bincount(pair).max() <= 3


def test_written_plans_have_one_car_trip_each(net, tmp_path):
    p = places(net, gate=True)
    pairs = bg.seed_pattern(p, 1000)
    out = tmp_path / "b.xml.gz"
    j = np.array([pairs.index[pairs.type == t][0] for t in ("inside", "in")])
    n = bg.write_plans(out, p, pairs, j, np.array([0, 1]), range(7, 9), net, np.random.default_rng(1), "EPSG:2180")  # fmt: skip
    import gzip

    text = gzip.open(out, "rt").read()
    assert n == 2 and text.count('<leg mode="car">') == 2
    assert text.count(">background<") == 2
    assert 'link="ab"' in text and 'end_time="07:' in text and 'end_time="08:' in text


def test_volume_table_and_band():
    def run(v):
        return pd.DataFrame(
            {"area": "A", "hour": [7, 8], "counted": [100.0, 100.0], "simulated": v}
        )

    t = volumes.hour_table({"s1": run([90.0, 20.0]), "s2": run([110.0, 40.0])})
    assert list(t.ratio) == pytest.approx([1.0, 0.3])
    assert list(t.spread) == pytest.approx([0.2, 0.2])
    a = volumes.in_band(t, [0.8, 1.25], range(6, 21)).iloc[0]
    assert (a.hours, a.hours_in_band) == (2, 1)


def test_geh_share_per_area():
    h = pd.DataFrame(
        {
            "area": ["A", "A", "B"],
            "hour": 7,
            "counted": [1000.0, 1000.0, 500.0],
            "simulated": [1010.0, 100.0, np.nan],
        }
    )
    assert volumes.geh_share(h, [7]).to_dict() == {"A": 0.5}


def test_area_totals_are_extra_observations_without_saturated_points():
    from scipy.sparse import csr_matrix

    low = np.array([False, False, True])
    use, missing, w, lower = bg.with_totals(
        csr_matrix(np.eye(3)), np.array([10.0, 20, 40]), np.array([100.0, 200, 400]), low, ["A7"] * 3, 10
    )  # fmt: skip
    assert use.toarray()[3].tolist() == [1, 1, 0]
    assert missing[3] == 30 and w[3] == pytest.approx(10 / 300)
    assert lower.tolist() == [False, False, True, False]


def test_linkstats_of_the_last_iteration_give_volumes_and_times(net, tmp_path):
    for it, volume in ((9, 1), (10, 7)):
        t = pd.DataFrame({"LINK": ["bc", "ab"]})
        for h in range(24):
            t[f"HRS{h}-{h + 1}avg"] = volume
            t[f"TRAVELTIME{h}-{h + 1}avg"] = [500.0, 1.0]
        d = tmp_path / f"ITERS/it.{it}"
        d.mkdir(parents=True)
        t.to_csv(d / f"r.{it}.linkstats.txt.gz", sep="\t", index=False)
    v = bg.counted_by_matsim(tmp_path, net.links)
    assert v[:, 7].tolist() == [7, 7, 0, 0, 0, 0]
    # never quicker than free flow (100 s)
    assert bg.travel_times(tmp_path, net.links)[:3, 7].tolist() == [100, 500, 100]
    assert bg.counted_by_matsim(tmp_path / "ITERS", net.links) is None


def test_drivers_weigh_distance_against_time():
    # a -> b directly (slow, 1 km) or through c (quick, 3 km)
    rows = [("ab", "a", "b", 1000), ("ac", "a", "c", 1500), ("cb", "c", "b", 1500), ("ba", "b", "a", 1000)]  # fmt: skip
    xy = {"a": (0, 0), "b": (1000, 0), "c": (500, 1400)}
    net = bg.Net(
        pd.DataFrame(
            [(k, f, t, *xy[f], *xy[t], m, 10.0) for k, f, t, m in rows],
            columns=["link", "from_node", "to_node", "x0", "y0", "x1", "y1", "length", "freespeed"],
        )
    )  # fmt: skip
    a, b = (int(np.flatnonzero((net.x == xy[k][0]) & (net.y == 0))[0]) for k in "ab")
    cells = pd.DataFrame({"x": [0.0, 1000.0], "y": 0.0, "weight": 1, "node": [a, b]})
    empty = pd.DataFrame(columns=["link_row", "node", "end_row", "weight"])
    p = bg.Places(cells, empty, empty, [])
    pairs = bg.seed_pattern(p, 1000)
    j = pairs.index[pairs.o == 0][0]
    times = np.repeat([[300.0], [100.0], [100.0], [300.0]], 24, axis=1)
    quick = bg.link_use(p, pairs, net, times, {0: 0, 2: 1}, range(7, 8)).toarray()
    assert quick[:, j] == pytest.approx([0, 1 - 200 / 3600])
    short = bg.link_use(p, pairs, net, times, {0: 0, 2: 1}, range(7, 8), 0.1).toarray()
    # the passing time still counts seconds, not cost
    assert short[:, j] == pytest.approx([1 - 300 / 3600, 0])


def test_cost_of_a_metre_from_the_config(tmp_path):
    cfg = tmp_path / "c.xml"
    cfg.write_text("""<config><module name="scoring"><parameterset type="scoringParameters">
    <param name="subpopulation" value="null"/><param name="performing" value="6.0"/>
    <param name="marginalUtilityOfMoney" value="1.0"/><parameterset type="modeParams"><param name="mode" value="car"/>
    <param name="marginalUtilityOfTraveling_util_hr" value="0.0"/><param name="monetaryDistanceRate" value="-1.5E-4"/>
    <param name="marginalUtilityOfDistance_util_m" value="0.0"/></parameterset></parameterset></module></config>""")
    assert bg.seconds_per_metre(cfg) == pytest.approx(0.09)


def test_background_cars_of_a_run_are_put_back_on_their_pairs(net, tmp_path):
    import gzip

    p = places(net, gate=True)
    pairs = bg.seed_pattern(p, 1000)
    with gzip.open(tmp_path / "output_persons.csv.gz", "wt") as f:
        f.write("person;subpopulation;backgroundType\nbg_0;background;in\n")
        f.write("bg_1;background;inside\nr;person;\n")
    with gzip.open(tmp_path / "output_trips.csv.gz", "wt") as f:
        f.write("person;dep_time;start_link;end_link;start_x;start_y;end_x;end_y\n")
        f.write("bg_0;07:30:00;ab;cd;1000;0;3000;0\nbg_1;08:10:00;dc;ba;3000;0;0;0\n")
        f.write("r;08:10:00;dc;ba;3000;0;0;0\n")
    x = bg.trips_in_run(tmp_path, p, pairs, net, range(7, 9)).reshape(-1, 2)
    assert x.sum() == 2
    i = pairs.index[(pairs.type == "in") & (pairs.d == 1)][0]
    j = pairs.index[(pairs.type == "inside") & (pairs.o == 1)][0]
    assert x[i, 0] == 1 and x[j, 1] == 1


def test_mix_by_hour_counts_the_trips_of_each_type():
    legs = pd.DataFrame(
        {
            "person": ["bg_0", "bg_1", "r"],
            "dep_s": [7.5 * 3600, 8 * 3600, 7 * 3600],
            "group": ["background", "background", "person"],
        }
    )
    persons = pd.DataFrame({"person": ["bg_0", "bg_1", "r"]})
    assert bg.mix_by_hour(legs, persons, 10) is None
    persons["backgroundType"] = ["in", "through", None]
    t = bg.mix_by_hour(legs, persons, 10)
    assert t.loc[7].to_dict() == {"inside": 0, "in": 10, "out": 0, "through": 0}
    assert t.loc[8, "through"] == 10 and t.to_numpy().sum() == 20
