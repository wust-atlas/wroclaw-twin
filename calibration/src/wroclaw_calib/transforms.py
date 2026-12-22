"""transform_persons / transform_trips hooks for matsim.calibration.

Same pattern as filter_persons / filter_modes in matsim-berlin calibrate.py, but the
resident marker and the modes come from the YAML instead of a Berlin id prefix.
"""

from __future__ import annotations

from typing import Callable

import pandas as pd

Transform = Callable[[pd.DataFrame], pd.DataFrame]


def person_filter(population: dict) -> Transform:
    """Keep persons whose `column` equals `value` (e.g. subpopulation == person)."""
    col, val = population["column"], population["value"]

    def transform_persons(persons: pd.DataFrame) -> pd.DataFrame:
        if col not in persons.columns:
            raise KeyError(f"resident marker column {col!r} not in output_persons")
        return persons[persons[col] == val]

    return transform_persons


def mode_filter(modes: list[str]) -> Transform:
    """Keep trips whose main_mode is one of the calibrated modes."""
    modes = list(modes)

    def transform_trips(trips: pd.DataFrame) -> pd.DataFrame:
        return trips[trips.main_mode.isin(modes)]

    return transform_trips


def from_settings(s, residents_only: bool = True) -> tuple[Transform | None, Transform]:
    persons = person_filter(s["population"]) if residents_only else None
    return persons, mode_filter(s["modes"])
