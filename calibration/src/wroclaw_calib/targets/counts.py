"""Road-count targets from KBR 2024 zal_3.3 (hourly, category d).

Points are not mapped to MATSim links here (no final network yet).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

POINTS_SHEET = "Wykaz - przekroje pomiarowe"
DATA_SHEET = "DANE - na jezdni"
MAX_MISSING_COORDS = 5
COLUMNS = [
    "point_id",
    "area",
    "lon",
    "lat",
    "x2180",
    "y2180",
    "direction",
    "src",
    "dst",
    "hour",
    "target_d",
    "target_e",
    "n_dates",
    "min_d",
    "max_d",
    "min_e",
    "max_e",
    "split",
    "gateway",
    "VISUM_LinkNo",
]


def read_points(wb) -> pd.DataFrame:
    pts = [
        dict(point=r[1], area=r[2], lon=r[9], lat=r[10])
        for r in wb[POINTS_SHEET].iter_rows(min_row=5, values_only=True)
        if r[0] is not None
    ]
    pts = pd.DataFrame(pts)
    for c in ("lon", "lat"):
        pts[c] = pd.to_numeric(pts[c], errors="coerce")
    return pts


def missing_coords(pts: pd.DataFrame) -> int:
    return int((pts.lon.isna() | pts.lat.isna()).sum())


def project(pts: pd.DataFrame) -> pd.DataFrame:
    from pyproj import Transformer

    tr = Transformer.from_crs(4326, 2180, always_xy=True)
    pts = pts.copy()
    pts["x2180"], pts["y2180"] = tr.transform(pts.lon.values, pts.lat.values)
    return pts


def read_counts(wb) -> tuple[pd.DataFrame, dict]:
    """15-minute vehicle counts for categories d and e, summed per point/direction/date/interval."""
    acc, visum = {}, {}
    for r in wb[DATA_SHEET].iter_rows(min_row=5, values_only=True):
        if r[0] is None or r[8] not in ("d", "e"):
            continue
        date = r[4].date() if isinstance(r[4], dt.datetime) else r[4]
        v = r[12] if isinstance(r[12], (int, float)) else 0
        k = (r[1], r[10], r[11], date, r[5], r[8], r[13])
        acc[k] = acc.get(k, 0) + v
        visum[r[1]] = r[14]
    df = pd.DataFrame(
        [(*k, v) for k, v in acc.items()],
        columns=["point", "src", "dst", "date", "interval", "cat", "centre", "veh"],
    )
    return df, visum


def hourly_targets(
    df: pd.DataFrame, pts: pd.DataFrame, cfg: dict, visum: dict
) -> pd.DataFrame:
    """Per point, direction and hour: mean over valid weekdays of d and e, with n_dates, min, max, split."""
    df = df.merge(pts[["point", "area"]], on="point", how="left")
    if df.area.isna().any():
        raise ValueError("count rows for points missing from the point list")
    weekday = df.date.map(lambda d: d.weekday())
    vd = df[df.area.isin(cfg["keep_areas"]) & weekday.isin(cfg["weekdays"])].copy()
    vd["hour"] = vd.interval // 4
    h = (
        vd.pivot_table(
            index=["point", "src", "dst", "date", "hour"],
            columns="cat",
            values="veh",
            aggfunc="sum",
            fill_value=0,
        )
        .reindex(columns=["d", "e"], fill_value=0)
        .reset_index()
    )
    res = (
        h.groupby(["point", "src", "dst", "hour"])
        .agg(
            target_d=("d", "mean"),
            target_e=("e", "mean"),
            n_dates=("date", "nunique"),
            min_d=("d", "min"),
            max_d=("d", "max"),
            min_e=("e", "min"),
            max_e=("e", "max"),
        )
        .reset_index()
    )
    res = res.merge(pts[["point", "area", "x2180", "y2180", "lon", "lat"]], on="point")
    res["split"] = res.area.map(
        lambda a: "validation" if a in cfg["validation_areas"] else "calibration"
    )
    res["gateway"] = res.area.isin(cfg["gateway_areas"])
    res["VISUM_LinkNo"] = res.point.map(visum)
    res["direction"] = res.src.astype(str) + "->" + res.dst.astype(str)
    res = res.rename(columns={"point": "point_id"})
    return res[COLUMNS].round(2)


def build(xlsx: Path, out: Path, s) -> dict:
    import openpyxl

    cfg = s["targets"]["counts"]
    wb = openpyxl.load_workbook(xlsx, read_only=True)
    try:
        pts = read_points(wb)
        n_missing = missing_coords(pts)
        if n_missing > MAX_MISSING_COORDS:
            raise SystemExit(f"{n_missing} count points lack coordinates")
        pts = project(pts)
        df, visum = read_counts(wb)
    finally:
        wb.close()
    res = hourly_targets(df, pts, cfg, visum)
    (out / "targets").mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "targets" / "counts.csv", index=False)
    split = pts[pts.area.isin(cfg["keep_areas"])][["point", "area"]].rename(
        columns={"point": "point_id"}
    )
    split["split"] = split.area.map(
        lambda a: "validation" if a in cfg["validation_areas"] else "calibration"
    )
    split["gateway"] = split.area.isin(cfg["gateway_areas"])
    (out / "aux").mkdir(parents=True, exist_ok=True)
    split.to_csv(out / "aux" / "count_split.csv", index=False)
    return {
        "points": int(len(pts)),
        "missing_coords": n_missing,
        "rows": int(len(res)),
        "excluded_areas": {
            a: int((pts.area == a).sum()) for a in cfg["excluded_areas"]
        },
    }
