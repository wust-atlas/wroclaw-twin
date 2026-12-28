"""Can the run be trusted, and for what: one verdict per aspect, by fixed rules (`report` in the YAML).

The rules are printed next to the verdicts, so the texts here are in the language of the report.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

OK, CAUTION, UNKNOWN, BAD = "OK", "Ostrożnie", "Nie sprawdzono", "Nie używać"
ORDER = [OK, CAUTION, UNKNOWN, BAD]

# One area in one hour, as an area total. The rules are those of section S in docs/experiments/2026-12-28-car-volumes.md.
USABLE, DEPENDS = "nadaje się", "zależy od tła"
NOT_USABLE, NOT_COUNTED = "nie nadaje się", "brak pomiaru"
# The two ends of the range at the peaks: without background cars inside the city, and with all of them.
LOW, HIGH = "szczyt-niski", "szczyt-wysoki"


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


def hour_status(low: float, high: float, band) -> str:
    """`low`, `high`: model / count of one area in one hour at the two ends of the range."""
    if pd.isna(low) or pd.isna(high):
        return NOT_COUNTED
    if band[0] <= low <= band[1] and band[0] <= high <= band[1]:
        return USABLE
    if min(low, high) > band[1] or max(low, high) < band[0]:
        return NOT_USABLE
    return DEPENDS


def spans(hours) -> str:
    """6, 7, 9 -> "6-7, 9"."""
    out: list[list[int]] = []
    for h in sorted(int(h) for h in hours):
        if out and h == out[-1][1] + 1:
            out[-1][1] = h
        else:
            out.append([h, h])
    return ", ".join(f"{a}-{b}" if b > a else f"{a}" for a, b in out)


def volumes(table: pd.DataFrame | None, handoff: list[int]) -> Verdict:
    """`table`: area, hour, status (see `hour_status`). The worst hour of the worst area decides, never a sum over the day."""
    first, last = handoff
    if table is None or table.empty:
        status, result = UNKNOWN, "brak punktów pomiarowych"
    else:
        found = set(table.status)
        status = (
            BAD
            if NOT_USABLE in found
            else UNKNOWN
            if NOT_COUNTED in found
            else CAUTION
            if DEPENDS in found
            else OK
        )
        parts = []
        for area, d in table.groupby("area", sort=False):
            said = [
                f"{s} {spans(d.hour[d.status == s])}"
                for s in (NOT_USABLE, DEPENDS, NOT_COUNTED)
                if (d.status == s).any()
            ]
            if said:
                parts.append(f"{area}: {', '.join(said)}")
        window = table[table.hour.between(first, last)]
        holds = len(window) > 0 and (window.status == USABLE).all()
        parts.append(
            f"okno {first}-{last}: {USABLE if holds else NOT_USABLE} w każdym obszarze"
        )
        result = "; ".join(parts)
    return Verdict(
        "Natężenia w obszarach, godzina po godzinie",
        status,
        result,
        "OK: każda godzina w każdym obszarze nadaje się jako suma obszaru; Ostrożnie: któraś zależy od założonego tła; "
        "Nie używać: któraś się nie nadaje. Suma doby nie ma znaczenia",
        "Popyt dla SUMO",
    )


def sumo(
    mode_shares: Verdict,
    car_hours: Verdict,
    car_distance: float | None,
    counts: Verdict,
    band,
) -> Verdict:
    """The demand is not ready while the shares miss their tolerance, however little."""
    if car_distance is None or pd.isna(car_distance):
        distance = UNKNOWN
    else:
        distance = OK if band[0] <= car_distance <= band[1] else BAD
    parts = {
        "udziały": OK if mode_shares.status == OK else BAD,
        "godziny": car_hours.status,
        "długość przejazdów autem": distance,
        "natężenia": counts.status,
    }
    return Verdict(
        "Gotowość popytu na auta dla SUMO",
        worst(list(parts.values())),
        "; ".join(f"{k}: {v}" for k, v in parts.items()),
        "najgorszy z czterech: udziały (muszą być w tolerancji), godziny odjazdów autem, średnia odległość autem, "
        "natężenia godzina po godzinie. Dotyczy sum obszarów, nie pojedynczych ulic",
        "Popyt dla SUMO",
    )
