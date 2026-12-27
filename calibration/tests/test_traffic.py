import numpy as np
import pandas as pd
import pytest

from wroclaw_calib import traffic


def volumes(run):
    persons = pd.read_csv(run / "output_persons.csv.gz", sep=";")
    legs = traffic.read_car_legs(run, persons, "subpopulation")
    routes = traffic.selected_car_routes(run / "output_plans.xml.gz")
    return legs, traffic.hourly_volumes(traffic.read_links(run), legs, routes)


def test_hourly_volumes_follow_the_selected_plan_and_match_matsim_daily_totals(run):
    _, lk = volumes(run)
    h = pd.DataFrame(lk.hourly, index=lk.table.link)
    # r1 leaves a at 7:50 and b half of the 20 minutes later, at 8:00; the last link is never left
    assert h.loc["a", 7] == 2 and h.loc["b", 7] == 1 and h.loc["b", 8] == 1
    assert h.loc["c"].sum() == 0
    assert lk.daily_mismatch == 0 and lk.unmatched_legs == 0


def test_a_leg_without_a_route_is_reported(run):
    persons = pd.read_csv(run / "output_persons.csv.gz", sep=";")
    legs = traffic.read_car_legs(run, persons, "subpopulation")
    lk = traffic.hourly_volumes(
        traffic.read_links(run), legs, {"r1": [["a", "b", "c"]]}
    )
    assert lk.unmatched_legs == 2 and lk.daily_mismatch == pytest.approx(4 / 6)


def test_cars_on_the_road_are_averaged_over_the_slot(run):
    legs, _ = volumes(run)
    t = traffic.on_road(legs, scale=2).set_index("time").cars
    assert t["07:45"] == pytest.approx(2 * 10 / 15)  # one car for 10 of 15 minutes
    assert t["08:00"] == pytest.approx(2 * 10 / 15)
    assert t.sum() * 15 == pytest.approx(2 * 60)  # three trips of 20 minutes


def test_hexagons_keep_every_trip_and_take_the_nearest_centre():
    rng = np.random.default_rng(1)
    x, y = pd.Series(rng.uniform(0, 5000, 300)), pd.Series(rng.uniform(0, 5000, 300))
    h = traffic.hexagons(x, y, scale=10, size=500)
    assert h.trips.sum() == 3000
    d = np.hypot(
        x.to_numpy()[:, None] - h.x.to_numpy(), y.to_numpy()[:, None] - h.y.to_numpy()
    )
    assert d.min(axis=1).max() <= 500.1
