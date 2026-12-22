import pandas as pd

from wroclaw_calib import transforms

POP = {"name": "residents", "column": "subpopulation", "value": "person"}


def test_transform_persons_keeps_residents():
    persons = pd.DataFrame(
        {"person": ["a", "b", "c"], "subpopulation": ["person", "external", "person"]}
    )
    f = transforms.person_filter(POP)
    assert list(f(persons).person) == ["a", "c"]


def test_transform_persons_missing_column_is_an_error():
    import pytest

    with pytest.raises(KeyError, match="subpopulation"):
        transforms.person_filter(POP)(pd.DataFrame({"person": ["a"]}))


def test_transform_trips_keeps_configured_modes():
    trips = pd.DataFrame({"main_mode": ["walk", "car", "freight", "pt"]})
    f = transforms.mode_filter(["walk", "car", "pt"])
    assert list(f(trips).main_mode) == ["walk", "car", "pt"]


def test_from_settings_none_population_keeps_everyone():
    tp, tt = transforms.from_settings(
        {"population": POP, "modes": ["walk"]}, residents_only=False
    )
    assert tp is None
    assert list(tt(pd.DataFrame({"main_mode": ["walk", "car"]})).main_mode) == ["walk"]
