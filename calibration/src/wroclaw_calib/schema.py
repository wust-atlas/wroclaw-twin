"""The one stable thing: the schema shared by targets and metrics.

Loss is always the comparison of a target table with a metric table of the same kind.
"""

from __future__ import annotations

import pandas as pd

MODE_SHARE_TARGET = [
    "population",
    "mode_group",
    "share",
    "n_trips_unweighted",
    "source",
    "definition",
]
MODE_SHARE_METRIC = [
    "run_id",
    "iteration",
    "population",
    "mode_group",
    "share",
    "n_trips",
]

# Counts (stub, v0): not produced from model output yet.
COUNT_TARGET = ["point_id", "direction", "hour", "target_d", "split"]
COUNT_METRIC = ["point_id", "link_id", "hour", "simulated", "scale"]


class SchemaError(ValueError):
    pass


def check_columns(df: pd.DataFrame, required: list[str], name: str) -> pd.DataFrame:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(f"{name}: missing columns {missing}")
    return df


def check_shares(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Shares must sum to 1 per population."""
    for pop, s in df.groupby("population")["share"].sum().items():
        if abs(s - 1) > 1e-6:
            raise SchemaError(
                f"{name}: shares for population {pop!r} sum to {s}, not 1"
            )
    return df


def mode_share_target(df: pd.DataFrame) -> pd.DataFrame:
    check_columns(df, MODE_SHARE_TARGET, "mode_share target")
    return check_shares(df, "mode_share target")


def mode_share_metric(df: pd.DataFrame) -> pd.DataFrame:
    check_columns(df, MODE_SHARE_METRIC, "mode_share metric")
    return check_shares(df, "mode_share metric")


def read_mode_share_target(path) -> pd.DataFrame:
    return mode_share_target(pd.read_csv(path))
