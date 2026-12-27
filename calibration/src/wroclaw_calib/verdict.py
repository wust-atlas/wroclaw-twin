"""Can the run be trusted, and for what: one verdict per aspect, by fixed rules (`report` in the YAML).

The rules are printed next to the verdicts, so the texts here are in the language of the report.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

OK, CAUTION, UNKNOWN, BAD = "OK", "Ostrożnie", "Nie sprawdzono", "Nie używać"
ORDER = [OK, CAUTION, UNKNOWN, BAD]


@dataclass
class Verdict:
    aspect: str
    status: str
    result: str
    rule: str
    tab: str


def worst(statuses: list[str]) -> str:
    return max(statuses, key=ORDER.index)


def num(v: float, digits: int = 2) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def tolerance_pp(target: float, tol: dict) -> float:
    return min(tol["max_pp"], 100 * tol["max_rel"] * target)


def shares(table: pd.DataFrame, factor: float, tol: dict) -> Verdict:
    """`table`: mode, diff_pp, tolerance_pp."""
    over = table.diff_pp.abs() / table.tolerance_pp
    status = OK if (over <= 1).all() else CAUTION if (over <= factor).all() else BAD
    w = table.loc[table.diff_pp.abs().idxmax()]
    return Verdict(
        "Udziały środków transportu",
        status,
        f"największa różnica {num(w.diff_pp)} pp ({w['mode']})",
        f"OK: każdy środek w granicach min({tol['max_pp']:g} pp, {100 * tol['max_rel']:g}% celu); "
        f"Ostrożnie: w granicach {factor:g} razy większych",
        "Udziały",
    )


def hours(misplaced: float | None, limits: dict) -> Verdict:
    ok, caution = limits["ok"], limits["caution"]
    if misplaced is None:
        status, result = UNKNOWN, "brak tabeli KBR z godzinami"
    else:
        status = OK if misplaced <= ok else CAUTION if misplaced <= caution else BAD
        result = f"{num(100 * misplaced, 1)}% odjazdów w złej godzinie"
    return Verdict(
        "Godziny odjazdów autem",
        status,
        result,
        f"odjazdy w złej godzinie: OK do {100 * ok:g}%, Ostrożnie do {100 * caution:g}%",
        "Godziny",
    )


def ratios(
    aspect: str, r: pd.Series, band: list[float], needed: list[str], tab: str, what: str
) -> Verdict:
    """`r`: model / KBR per mode or area. Caution needs only the `needed` ones inside the band."""
    lo, hi = band
    r = r.dropna()
    inside = (r >= lo) & (r <= hi)
    if r.empty:
        status, result = UNKNOWN, "brak danych KBR"
    else:
        have = set(needed) <= set(r.index)
        status = (
            OK if inside.all() else CAUTION if have and inside[needed].all() else BAD
        )
        out = [f"{k} {num(v)}" for k, v in r[~inside].items()]
        result = "poza zakresem: " + ", ".join(out) if out else "wszystkie w zakresie"
    return Verdict(
        aspect,
        status,
        result,
        f"model / KBR: OK, gdy {what} w {num(lo)}-{num(hi)}; "
        f"Ostrożnie, gdy przynajmniej {', '.join(needed)}",
        tab,
    )


def sumo(
    car_hours: Verdict, car_distance: float | None, counts: Verdict, band
) -> Verdict:
    if car_distance is None or pd.isna(car_distance):
        distance = UNKNOWN
    else:
        distance = OK if band[0] <= car_distance <= band[1] else BAD
    parts = {
        "godziny": car_hours.status,
        "długość przejazdów autem": distance,
        "natężenia": counts.status,
    }
    return Verdict(
        "Gotowość popytu na auta dla SUMO",
        worst(list(parts.values())),
        "; ".join(f"{k}: {v}" for k, v in parts.items()),
        "najgorszy z trzech: godziny odjazdów autem, średnia odległość autem, punkty pomiarowe",
        "Popyt dla SUMO",
    )
