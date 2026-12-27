"""Checks of a calibrated model that the constants were not fitted to: distances and durations per mode.

KBR distance is the straight line between the centroids of the origin and destination zones, so trips
inside one zone have distance 0 and short distances are coarse. The model side is the straight line
between the trip ends. KBR durations are what respondents reported, usually rounded to 5 minutes, and
include access and egress.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import scorer

BANDS_KM = (0, 0.5, 1, 2, 3, 5, 8, 100)


def band(km: pd.Series) -> pd.Series:
    labels = [f"{a:g}-{b:g}" for a, b in zip(BANDS_KM, BANDS_KM[1:])]
    return pd.cut(km, BANDS_KM, labels=labels, include_lowest=True)


def minutes(t: pd.Series) -> pd.Series:
    return pd.to_timedelta(t).dt.total_seconds() / 60


def distance_table(
    trips: pd.DataFrame, run_id: str, modes: list[str], kbr: pd.DataFrame
) -> pd.DataFrame:
    """Residents' trips: straight-line distance (km) and travel time (min) per main mode vs KBR.

    KBR `odleglosc` is the straight line between zone centroids, so the model side is
    `euclidean_distance`, not the longer `traveled_distance`.
    """
    t = trips.assign(
        dist_km=trips.euclidean_distance / 1000, dur_min=minutes(trips.trav_time)
    )
    rows = []
    k = kbr.set_index("grp")
    for m in [*modes, "all"]:
        d = t if m == "all" else t[t.main_mode == m]
        kb = k.loc[m] if m in k.index else None
        rows.append(
            {
                "run": run_id,
                "mode": m,
                "n_trips": len(d),
                "dist_km_mean": d.dist_km.mean(),
                "kbr_dist_km_mean": None if kb is None else kb.dist_km_wmean,
                "dist_km_median": d.dist_km.median(),
                "kbr_dist_km_median": None if kb is None else kb.dist_km_wmedian,
                "dur_min_mean": d.dur_min.mean(),
                "kbr_dur_min_mean": None if kb is None else kb.dur_min_wmean,
                "dur_min_median": d.dur_min.median(),
                "kbr_dur_min_median": None if kb is None else kb.dur_min_wmedian,
            }
        )
    df = pd.DataFrame(rows)
    df["dist_ratio"] = df.dist_km_mean / df.kbr_dist_km_mean
    df["dur_ratio"] = df.dur_min_mean / df.kbr_dur_min_mean
    return df.round(3)


def band_table(
    trips: pd.DataFrame, modes: list[str], kbr: pd.DataFrame
) -> pd.DataFrame:
    """Share of each mode's trips per distance band, model and KBR."""
    b = band(trips.euclidean_distance / 1000)
    model = pd.crosstab(trips.main_mode, b, normalize="index", dropna=False)
    k = kbr.set_index(["grp", "band"]).share_of_mode
    rows = [
        {
            "mode": m,
            "band_km": c,
            "model_share": float(model.loc[m, c]) if m in model.index else 0.0,
            "kbr_share": float(k.get((m, c), float("nan"))),
        }
        for m in modes
        for c in b.cat.categories
    ]
    return pd.DataFrame(rows)


def misplaced(bands: pd.DataFrame) -> pd.DataFrame:
    """Share of each mode's trips that sit in the wrong distance band: half the sum of |model - KBR|.

    A suppressed KBR cell (fewer than min_cell_trips trips) counts as 0, which raises the value a little.
    """
    d = (
        (bands.model_share - bands.kbr_share.fillna(0))
        .abs()
        .groupby(bands["mode"], sort=False)
    )
    return (d.sum() / 2).rename("misplaced_share").reset_index()


def validate(
    run_dirs: list, s, out: str | Path | None = None
) -> dict[str, pd.DataFrame]:
    """Tables for the pooled residents' trips of runs that differ only by seed."""
    modes = list(s["modes"])
    aux = s.path(s["targets"]["dir"]) / "aux"
    trips = pd.concat(
        [scorer.read_trips(Path(d), s)[0] for d in run_dirs], ignore_index=True
    )
    distance = distance_table(
        trips, "pooled", modes, pd.read_csv(aux / "distance_duration_by_mode.csv")
    )
    bands = band_table(trips, modes, pd.read_csv(aux / "distance_bands_by_mode.csv"))
    tables = {
        "distance_duration": distance,
        "distance_bands": bands.round(3),
        "misplaced": misplaced(bands).round(3),
    }
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        for name, t in tables.items():
            t.to_csv(Path(out) / f"{name}.csv", index=False)
    return tables
