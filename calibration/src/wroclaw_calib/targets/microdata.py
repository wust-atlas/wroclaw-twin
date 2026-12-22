"""Mode-share targets from the KBR 2024 household microdata.

The household microdata holds respondent addresses. Safety rules:
- only whitelisted, non-personal columns are read (by header code, row 5);
- address columns are never loaded (check_safe);
- nothing row-level is printed or written; only aggregates;
- aggregate cells with fewer than `min_n` unweighted trips are suppressed.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

SHEET = "BAZA - DANE OGÓŁEM"
HEADER_ROW = 4  # row 4: long labels, row 5: codes
# Non-personal whitelist. nr_podrozy, obszar, DOMrejon are helpers (DOMrejon = zone only).
COLS = [
    "podrozID",
    "gospID",
    "osobaID",
    "nr_podrozy",
    "obszar",
    "DOMrejon",
    "STARTrejon",
    "STOPrejon",
    "MOT",
    "STagr1",
    "STARTgodzina",
    "TYPpodr",
    "P1",
    "odleglosc",
    "CZASpodrozy",
    "waga_pop",
    "L_ST",
    "ST1",
]
RESIDENT_AREA = "Wrocław"


def check_safe(code: str) -> None:
    """Refuse any column that may hold an address or another personal detail."""
    if code == "DOMrejon":
        return
    if code.startswith("DOM") or code in ("pkt_start", "r41"):
        raise SystemExit(f"personal-data column requested: {code}")
    if code.startswith(("START", "STOP")) and code.endswith(("ul", "nr", "msc")):
        raise SystemExit(f"personal-data column requested: {code}")


def read_microdata(xlsx: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    """Read the whitelisted columns of the trip sheet. Returns (frame, long labels)."""
    import openpyxl

    for c in COLS:
        check_safe(c)
    wb = openpyxl.load_workbook(xlsx, read_only=True)
    try:
        it = wb[SHEET].iter_rows(min_row=HEADER_ROW, values_only=True)
        labels_row, codes_row = next(it), next(it)
        idx = {c: codes_row.index(c) for c in COLS}
        rows = [
            tuple(r[idx[c]] for c in COLS) for r in it if r[idx["podrozID"]] is not None
        ]
    finally:
        wb.close()
    return pd.DataFrame(rows, columns=COLS), {c: labels_row[idx[c]] for c in COLS}


def resident_trips(df: pd.DataFrame) -> pd.DataFrame:
    """Trips (nr_podrozy > 0) of Wrocław residents, with weight column `w`."""
    nr = pd.to_numeric(df["nr_podrozy"], errors="coerce")
    t = df[(df["obszar"] == RESIDENT_AREA) & (nr > 0)].copy()
    t["w"] = t["waga_pop"].astype(float)
    return t


def assign_group(
    t: pd.DataFrame, mapping: dict[str, str], passenger_st1: str
) -> pd.Series:
    """MATSim mode group from STagr1; passenger car trips (ST1) become `ride`; unknown -> other."""
    g = t["STagr1"].map(mapping).fillna("other")
    passenger = (
        (g == "car")
        & (t["STagr1"] == "samochodem osobowym")
        & (t["ST1"] == passenger_st1)
    )
    return g.mask(passenger, "ride")


def validate(
    t: pd.DataFrame,
    ref_pct: dict[str, float],
    tol_pp: float,
    weighted_trips: float,
    trips_tol: float,
) -> pd.DataFrame:
    """Weighted STagr1 shares must reproduce the published figures; stop otherwise."""
    v = 100 * t.groupby("STagr1")["w"].sum() / t["w"].sum()
    rows = [
        (k, r, round(float(v.get(k, 0.0)), 2), round(float(v.get(k, 0.0)) - r, 2))
        for k, r in ref_pct.items()
    ]
    tab = pd.DataFrame(
        rows, columns=["stagr1", "published_pct", "microdata_pct", "diff_pp"]
    )
    ok = (tab["diff_pp"].abs() <= tol_pp).all() and abs(
        t["w"].sum() - weighted_trips
    ) < trips_tol
    if not ok:
        raise SystemExit(
            "validation failed: microdata weights do not reproduce the published figures"
        )
    return tab


def group_shares(t: pd.DataFrame, min_n: int) -> pd.DataFrame:
    """Weighted shares (percent) of every mode group, small cells suppressed."""
    g = t.groupby("grp").agg(n=("w", "size"), w=("w", "sum"))
    g["share_pct"] = (100 * g.w / g.w.sum()).round(2)
    g.loc[g.n < min_n, ["w", "share_pct"]] = None
    return g.round(0).assign(share_pct=g.share_pct)


def shares_by(t: pd.DataFrame, by: str, min_n: int) -> pd.DataFrame:
    """Weighted shares (percent) of mode groups per value of `by`, small cells suppressed."""
    w = t.pivot_table(index=by, columns="grp", values="w", aggfunc="sum", fill_value=0)
    n = t.pivot_table(index=by, columns="grp", values="w", aggfunc="size", fill_value=0)
    sh = (100 * w.div(w.sum(axis=1), axis=0)).round(1).where(n >= min_n)
    sh["n_trips"] = n.sum(axis=1)
    sh["weighted_trips"] = w.sum(axis=1).round(0)
    return sh


def mode_share_target(
    t: pd.DataFrame,
    modes: list[str],
    min_n: int,
    source: str,
    population: str = "residents",
) -> pd.DataFrame:
    """Target table in the shared schema. Groups outside `modes` are dropped, the rest renormalised."""
    g = t.groupby("grp").agg(n=("w", "size"), w=("w", "sum"))
    small = [m for m in modes if m not in g.index or g.loc[m, "n"] < min_n]
    if small:
        raise ValueError(f"target modes below {min_n} unweighted trips: {small}")
    dropped = g.drop(index=modes)
    dropped_pct = 100 * dropped.w.sum() / g.w.sum()
    kept = g.loc[modes]
    definition = (
        f"Weighted (waga_pop) share of trips (nr_podrozy>0) by residents (obszar={RESIDENT_AREA}), "
        f"KBR 2024 household survey; mode group from STagr1, car split into driver/passenger by ST1; "
        f"groups {sorted(dropped.index)} ({dropped_pct:.2f} % of weighted trips) dropped "
        f"and {modes} renormalised to sum 1."
    )
    return pd.DataFrame(
        {
            "population": population,
            "mode_group": modes,
            "share": (kept.w / kept.w.sum()).to_numpy(),
            "n_trips_unweighted": kept.n.to_numpy(),
            "source": source,
            "definition": definition,
        }
    )


def _wmean(x, w):
    return (x * w).sum() / w.sum()


def _wmedian(x, w):
    o = x.argsort()
    x, w = x.iloc[o], w.iloc[o]
    c = w.cumsum()
    return x[c >= w.sum() / 2].iloc[0]


def distance_duration(t: pd.DataFrame, min_n: int) -> pd.DataFrame:
    """Mean and median distance (km) and duration (min) per mode group, weighted and unweighted."""
    t = t.copy()
    t["odl"] = pd.to_numeric(t["odleglosc"], errors="coerce")
    t["dur"] = (
        t["CZASpodrozy"]
        .map(lambda x: x.hour * 60 + x.minute if x is not None else None)
        .astype(float)
    )
    rows = []
    for g, d in list(t.groupby("grp")) + [("all", t)]:
        dd, du = d.dropna(subset=["odl"]), d.dropna(subset=["dur"])
        rows.append(
            dict(
                grp=g,
                n=len(d),
                dist_km_wmean=_wmean(dd.odl, dd.w),
                dist_km_wmedian=_wmedian(dd.odl, dd.w),
                dur_min_wmean=_wmean(du.dur, du.w),
                dur_min_wmedian=_wmedian(du.dur, du.w),
                dist_unweighted_mean=dd.odl.mean(),
                dur_unweighted_mean=du.dur.mean(),
                n_dist=len(dd),
                n_dur=len(du),
            )
        )
    dm = pd.DataFrame(rows).round(2)
    dm.loc[dm.n < min_n, [c for c in dm.columns if c not in ("grp", "n")]] = None
    return dm


def distance_bands(t: pd.DataFrame, min_n: int) -> pd.DataFrame:
    """Weighted trips per mode group and distance band (validity.BANDS_KM), small cells suppressed."""
    from ..validity import band

    km = pd.to_numeric(t["odleglosc"], errors="coerce")
    d = t.assign(band=band(km)).dropna(subset=["band"])
    g = d.groupby(["grp", "band"], observed=False).agg(n=("w", "size"), w=("w", "sum"))
    g["share_of_mode"] = g.w / g.groupby(level="grp").w.transform("sum")
    g.loc[g.n < min_n, ["w", "share_of_mode"]] = None
    return g.reset_index()


def build(xlsx: Path, out: Path, s) -> dict:
    """Write targets/mode_share.csv and the aggregate tables to `out`. Returns a summary."""
    df, labels = read_microdata(xlsx)
    t = resident_trips(df)
    v = s["targets"]["validation"]
    val = validate(
        t,
        v["published_pct"],
        v["tolerance_pp"],
        v["weighted_trips"],
        v["weighted_trips_tolerance"],
    )
    t["grp"] = assign_group(t, s["mode_mapping"], s["car_passenger_st1"])
    min_n = s["targets"]["min_cell_trips"]
    aux = out / "aux"
    (out / "targets").mkdir(parents=True, exist_ok=True)
    aux.mkdir(parents=True, exist_ok=True)

    tgt = mode_share_target(
        t,
        s["modes"],
        min_n,
        source=f"KBR 2024 {xlsx.name}",
        population=s["population"]["name"],
    )
    tgt.to_csv(out / "targets" / "mode_share.csv", index=False)

    val.to_csv(aux / "validation.csv", index=False)
    group_shares(t, min_n).to_csv(aux / "mode_group_shares.csv")
    t["hour"] = t["STARTgodzina"].map(lambda x: x.hour)
    shares_by(t, "hour", min_n).to_csv(aux / "mode_group_shares_by_hour.csv")
    shares_by(t, "MOT", min_n).to_csv(aux / "mode_group_shares_by_purpose_MOT.csv")
    distance_duration(t, min_n).to_csv(
        aux / "distance_duration_by_mode.csv", index=False
    )
    distance_bands(t, min_n).round({"w": 0, "share_of_mode": 4}).to_csv(
        aux / "distance_bands_by_mode.csv", index=False
    )
    pd.Series(labels, name="label").rename_axis("code").to_csv(
        aux / "column_labels.csv"
    )
    return {
        "weighted_trips": round(float(t.w.sum()), 1),
        "unweighted_trips": int(len(t)),
        "mode_share": tgt.set_index("mode_group")["share"].round(6).to_dict(),
    }
