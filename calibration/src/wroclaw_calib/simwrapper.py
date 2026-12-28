"""Write a runreport.Report as SimWrapper dashboards: seven tabs in Polish about one run.

Layout of the output folder (by default the run directory):
  dashboard-calib-1.yaml ... one per tab
  analysis/calib-report/     the files the dashboards read

KBR is grey and the model blue in every tab; only the iterations chart colours the modes.
Open the folder with `simwrapper here` (bundled site) and browse to it.
"""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from . import background, manifest, verdict
from .runreport import Report

DATA = "analysis/calib-report"
# Categorical slots of the dataviz reference palette (validated for adjacent pairs), fixed per mode.
COLORS = [
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
]
MODEL, VISITORS, KBR = "#257de0", "#9cc7f5", "#8a8a8a"
EXTRA = "#e8a33d"  # background cars
BACKGROUND_TYPES = {  # column of Report.background_mix -> label, colour
    "inside": ("wewnątrz miasta", "#e8a33d"),
    "in": ("wjazd do miasta", "#2a7f9e"),
    "out": ("wyjazd z miasta", "#8a5a9e"),
    "through": ("przejazd przez miasto", "#6b6b6b"),
}
GREY = "#666666"
ICON = {
    verdict.OK: "✅",
    verdict.CAUTION: "⚠️",
    verdict.UNKNOWN: "❔",
    verdict.BAD: "⛔",
}
CENTER = [17.03, 51.11]
SMALL_SAMPLE = 0.05  # below it the report warns about single hours and links
# Colours of the maps: limits, and one colour more than limits.
RATIO = ([0.5, 0.8, 1.25, 2.0], ["#2166ac", "#92c5de", "#4d4d4d", "#f4a582", "#b2182b"])
_BLUES = ["#c6dbef", "#9ecae1", "#6baed6", "#3182bd", "#08519c", "#08306b"]
DENSITY = ([300, 1000, 2000, 4000, 8000], _BLUES)
DAY = ([1000, 3000, 6000, 10000, 15000], _BLUES)
HOUR = ([100, 300, 600, 1000, 1500], _BLUES)
LOAD = ([25, 50, 75, 100], ["#ffffb2", "#fecc5c", "#fd8d3c", "#f03b20", "#7a0177"])


class Writer:
    """Files below `out`; every method returns the path the dashboards use."""

    def __init__(self, out: Path):
        self.out = out

    def _path(self, name: str) -> tuple[str, Path]:
        rel = f"{DATA}/{name}"
        (self.out / rel).parent.mkdir(parents=True, exist_ok=True)
        return rel, self.out / rel

    def csv(self, name: str, df: pd.DataFrame) -> str:
        rel, path = self._path(name)
        df.to_csv(path, index=False)
        return rel

    def table(self, name: str, df: pd.DataFrame) -> str:
        """For a table panel, which fails on empty cells."""
        return self.csv(name, df.astype(object).where(df.notna() & (df != ""), "-"))

    def geojson(self, name: str, features: list[tuple[str, dict, dict]]) -> str:
        """`features`: id, geometry (EPSG:4326), properties."""
        rel, path = self._path(name)
        doc = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {"id": i, **p}, "geometry": g}
                for i, g, p in features
            ],
        }
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return rel


# ---------------------------------------------------------------- panels


def _text(title: str, lines: list[str], **extra) -> dict:
    return {"type": "text", "title": title, "content": "\n".join(lines), **extra}


def _table(title: str, dataset: str, description: str = "", **extra) -> dict:
    return {
        "type": "csv",
        "title": title,
        "description": description,
        "dataset": dataset,
        "showAllRows": True,
        **extra,
    }


def _trace(kind: str, x: str, y: str, name: str, color: str, **extra) -> dict:
    t = {"x": f"$d.{x}", "y": f"$d.{y}", "name": name}
    if kind == "bar":
        return {**t, "type": "bar", "marker": {"color": color}, **extra}
    line = {"color": color, "width": 2}
    return {**t, "type": "scatter", "mode": "lines", "line": line, **extra}


def _plot(
    title: str,
    rel: str,
    traces: list[dict],
    x: str,
    y: str,
    description: str = "",
    layout: dict | None = None,
    **extra,
) -> dict:
    return {
        "type": "plotly",
        "title": title,
        "description": description,
        "datasets": {"d": rel},
        "traces": traces,
        "layout": {
            "xaxis": {"title": x},
            "yaxis": {"title": y, "rangemode": "tozero"},
            **(layout or {}),
        },
        **extra,
    }


def _map(
    title: str,
    description: str,
    shapes: str,
    values: str,
    color: tuple[str, str, tuple],
    size: tuple[str, str, float] | None = None,
    height: float = 11,
    **extra,
) -> dict:
    """Map of a GeoJSON file joined by `id` with a CSV.

    Give it a subtab of its own: next to plots SimWrapper 4.9 leaves the map blank.

    `color`: what is coloured (fill, lineColor), the column, (limits, colours).
    `size`: what is sized (lineWidth; radius has no effect in SimWrapper 4.9), the column, the divisor.
    """
    what, column, (limits, colors) = color
    ramp = {
        "ramp": "Viridis",  # required, but fixedColors are used
        "steps": len(colors),
        "breakpoints": ", ".join(map(str, limits)),
    }
    source = {"dataset": "v", "join": "id"}
    display = {
        what: {**source, "columnName": column, "colorRamp": ramp, "fixedColors": colors}
    }
    if size:
        display[size[0]] = {**source, "columnName": size[1], "scaleFactor": size[2]}
    return {
        "type": "map",
        "title": title,
        "description": description,
        "height": height,
        "center": CENTER,
        "zoom": 10.5,
        "shapes": {"file": shapes, "join": "id"},
        "datasets": {"v": {"file": values, "join": "id"}},
        "display": display,
        **extra,
    }


def _wgs(x, y) -> tuple[np.ndarray, np.ndarray]:
    """EPSG:2180 metres to longitude and latitude."""
    from pyproj import Transformer

    lon, lat = Transformer.from_crs(2180, 4326, always_xy=True).transform(
        np.asarray(x, float), np.asarray(y, float)
    )
    return lon.round(6), lat.round(6)


def _pair(x: str, kbr: str, model: str, kind: str = "bar") -> list[dict]:
    """KBR and model side by side, always in this order and these colours."""
    return [
        _trace(kind, x, kbr, "KBR 2024", KBR),
        _trace(kind, x, model, "model", MODEL),
    ]


def _n(v, digits: int = 2) -> str:
    return "-" if v is None or pd.isna(v) else verdict.num(v, digits)


def _hour(h) -> str:
    return "-" if h is None or pd.isna(h) else f"{int(h)}:00"


# ---------------------------------------------------------------- tabs: (header, layout[, subtabs])


def _verdict_tab(rep: Report, w: Writer) -> tuple:
    rows = [
        "| | Aspekt | Wynik | Reguła | Zakładka |",
        "|---|---|---|---|---|",
        *(
            f"| {ICON[v.status]} **{v.status}** | {v.aspect} | {v.result} | {v.rule} | {v.tab} |"
            for v in rep.verdicts
        ),
    ]
    about = [
        f"Jeden run MATSim (`{rep.run_id}`, próba {100 * rep.sample:g}% populacji Wrocławia i przyjezdnych) "
        "porównany z Kompleksowymi Badaniami Ruchu 2024 (KBR). W całym raporcie KBR jest szare, a model niebieski.",
        "",
        "- **Jeden seed.** Inny seed da trochę inne liczby. Raport nie pokazuje, jak bardzo.",
        "- **Do użytku w zespole.** Raport zawiera niepublikowane zestawienia z mikrodanych KBR. "
        "Nie przekazuj go poza projekt.",
        "- Stałe środków transportu dopasowano tylko do udziałów. Pozostałe porównania nie były celem kalibracji.",
    ]
    if rep.sample < SMALL_SAMPLE:
        about.append(
            f"- **Mała próba.** Jedno auto w symulacji to {1 / rep.sample:g} aut, więc liczby dla pojedynczych "
            "godzin, punktów i odcinków są przypadkowe. Patrz na sumy."
        )
    details = w.table(
        "run_details.csv", pd.DataFrame(rep.details, columns=["Parametr", "Wartość"])
    )
    git = manifest.git_info(Path(__file__).resolve().parents[3])["commit"] or "?"
    return (
        {"title": "Werdykt", "description": "Czy temu runowi można ufać i do czego"},
        {
            "about": [_text("Co to jest", about)],
            "verdicts": [_text("Werdykty", rows)],
            "details": [
                _table(
                    "Szczegóły runu",
                    details,
                    f"raport z {manifest.now()}, kod {git[:10]}",
                    height=6,
                )
            ],
        },
    )


def _shares_tab(rep: Report, w: Writer) -> tuple:
    rel = w.csv("shares.csv", rep.shares.round(3))
    table = rep.shares.round(2).assign(
        ok=[
            "tak" if a <= t else "nie"
            for a, t in zip(rep.shares.diff_pp.abs(), rep.shares.tolerance_pp)
        ]
    )
    table.columns = [
        "Środek",
        "KBR [%]",
        "Model [%]",
        "Różnica [pp]",
        "Tolerancja [pp]",
        "W tolerancji",
    ]
    layout = {
        "bars": [
            _plot(
                "Udziały środków transportu mieszkańców",
                rel,
                _pair("mode", "kbr_pct", "model_pct"),
                "",
                "% podróży",
                "podróże mieszkańców w ostatniej iteracji; ride = pasażer auta i taxi",
                height=6,
            ),
            _table(
                "Różnice",
                w.table("shares_table.csv", table),
                "różnica = model - KBR",
                height=6,
            ),
        ]
    }
    if not rep.iterations.empty:
        colors = dict(zip(rep.modes, COLORS))
        last = rep.iterations.iteration.max()
        kbr = dict(zip(rep.shares["mode"], rep.shares.kbr_pct))
        layout["iterations"] = [
            _plot(
                "Udziały w kolejnych iteracjach",
                w.csv("iterations.csv", rep.iterations.round(3)),
                [
                    _trace("line", "iteration", m, m, colors[m], mode="lines+markers")
                    for m in rep.modes
                ],
                "iteracja",
                "% podróży",
                "szare kreski: cel z KBR. Zmiana po wyłączeniu innowacji (największa dla jednego środka): "
                f"{_n(rep.cliff_pp)} pp. Mała wartość znaczy, że run się ustabilizował",
                layout={
                    "shapes": [
                        {
                            "type": "line",
                            "x0": 0,
                            "x1": int(last),
                            "y0": kbr[m],
                            "y1": kbr[m],
                            "line": {"color": KBR, "width": 1, "dash": "dash"},
                        }
                        for m in rep.modes
                    ]
                },
                height=7,
            )
        ]
    return {
        "title": "Udziały",
        "description": "Udziały środków transportu, model i KBR",
    }, layout


def _hours_tab(rep: Report, w: Writer) -> tuple:
    def plot(m: str, title: str, unit: str = "pct", **extra) -> dict:
        d = rep.hours[rep.hours["mode"] == m].drop(columns="mode").round(3)
        y = "% podróży w dobie" if unit == "pct" else "podróże na godzinę"
        return _plot(
            title,
            w.csv(f"hours/{m}.csv", d),
            _pair("hour", f"kbr_{unit}", f"model_{unit}", "line"),
            "godzina odjazdu",
            y,
            **extra,
        )

    t = rep.hour_summary
    table = pd.DataFrame(
        {
            "Środek": t["mode"].replace("all", "wszystkie"),
            "W złej godzinie [%]": t.misplaced_pct.map(lambda v: _n(v, 1)),
            "Szczyt w modelu": t.peak_model.map(_hour),
            "Szczyt w KBR": t.peak_kbr.map(_hour),
        }
    )
    car = rep.hours[rep.hours["mode"] == "car"].set_index("hour")
    peak = t.set_index("mode").peak_kbr["car"]
    note = [
        "Tylko podróże mieszkańców. Godzina to godzina rozpoczęcia podróży. "
        "KBR ukrywa komórki z mniej niż 10 podróżami, dlatego w nocy szara linia ma przerwy.",
        "",
        "**W złej godzinie** to część odjazdów, którą trzeba by przesunąć do innej godziny, żeby rozkład był taki jak w KBR.",
    ]
    if pd.notna(peak):
        a, b = car.model_pct[peak], car.kbr_pct[peak]
        effect = (
            "SUMO dostanie z tego runu łagodniejszy szczyt, niż wynika z KBR."
            if a < b
            else "Szczyt w modelu nie jest niższy niż w KBR."
        )
        note += [
            "",
            f"**Auta w szczycie KBR ({_hour(peak)}):** model {_n(a, 1)}% odjazdów w dobie, KBR {_n(b, 1)}%. {effect}",
        ]
    others = [m for m in rep.modes if m != "car"]
    return (
        {
            "title": "Godziny",
            "description": "Kiedy mieszkańcy zaczynają podróże, model i KBR",
        },
        {
            "top": [
                _text("Jak czytać", note),
                _table("Podsumowanie", w.table("hours/summary.csv", table), height=5),
            ],
            "car": [
                plot("car", "Auto: rozkład w dobie", height=6),
                plot(
                    "car",
                    "Auto: liczba podróży",
                    "trips",
                    description="przeliczone na całą populację; KBR z wagami ankiety",
                    height=6,
                ),
            ],
            "all": [plot("all", "Wszystkie środki razem", height=5)],
            **{
                f"others{i}": [plot(m, m, height=4.5) for m in others[i : i + 2]]
                for i in range(0, len(others), 2)
            },
        },
    )


def _missing_hours(rep: Report) -> list[str]:
    """When of the day the model is furthest from the counts, both ways; one bullet or none."""
    if rep.count_hours is None:
        return []
    h = rep.count_hours.dropna(subset=["simulated"])
    h = h[h.hour.between(6, 19)].groupby("hour")[["counted", "simulated"]].sum()
    share = (h.simulated / h.counted.where(h.counted > 0)).dropna()
    if share.empty:
        return []
    lo, hi = share.idxmin(), share.idxmax()
    return [
        f"- **O której brakuje aut:** między 6:00 a 20:00 najmniej w stosunku do pomiaru jest o {_hour(lo)} "
        f"(model / pomiar {_n(share[lo])}), najwięcej o {_hour(hi)} ({_n(share[hi])})."
    ]


def _counts_tab(rep: Report, w: Writer) -> tuple | None:
    if rep.count_directions is None:
        return None
    d, h, a = rep.count_directions, rep.count_hours, rep.count_areas
    ok = d.dropna(subset=["simulated"])

    # one circle per point: both directions together
    p = ok.groupby("point_id").agg(
        area=("area", "first"),
        x=("x2180", "first"),
        y=("y2180", "first"),
        counted=("counted", "sum"),
        simulated=("simulated", "sum"),
    )
    p = p[p.counted > 0]
    # not lon and lat of counts.csv: those are rounded to about 1 km
    p["lon"], p["lat"] = _wgs(p.x, p.y)
    p["ratio"] = (p.simulated / p.counted).round(2)
    shapes = w.geojson(
        "counts/points.geojson",
        [
            (
                r.Index,
                {"type": "Point", "coordinates": [r.lon, r.lat]},
                {
                    "obszar": r.area,
                    "auta_KBR": round(r.counted),
                    "auta_model": round(r.simulated),
                    "model_do_KBR": r.ratio,
                },
            )
            for r in p.itertuples()
        ],
    )
    values = w.csv(
        "counts/points.csv",
        p.reset_index().rename(columns={"point_id": "id", "ratio": "model_do_KBR"})[
            ["id", "model_do_KBR"]
        ],
    )

    datasets, traces = {}, []
    top = float(max(ok.counted.max(), ok.simulated.max())) if len(ok) else 1.0
    for i, (area, x) in enumerate(ok.groupby("area")):
        key = f"a{i}"
        datasets[key] = w.csv(
            f"counts/scatter_{i}.csv",
            x.assign(label=x.point_id + " " + x.src + "-" + x.dst)[
                ["counted", "simulated", "label"]
            ].round(0),
        )
        traces.append(
            {
                "x": f"${key}.counted",
                "y": f"${key}.simulated",
                "text": f"${key}.label",
                "type": "scatter",
                "mode": "markers",
                "name": area,
                "marker": {"color": COLORS[i % len(COLORS)], "size": 7, "opacity": 0.8},
            }
        )
    line = {"color": GREY, "width": 1, "dash": "dash"}
    scatter = {
        "type": "plotly",
        "title": "Każdy punkt i kierunek",
        "description": "auta w godzinach pomiaru; na przerywanej linii model = pomiar",
        "height": 9,
        "datasets": datasets,
        "traces": traces,
        "layout": {
            "xaxis": {"title": "pomiar KBR"},
            "yaxis": {"title": "model"},
            "shapes": [
                {"type": "line", "x0": 0, "y0": 0, "x1": top, "y1": top, "line": line}
            ],
        },
    }

    hourly = (
        h.dropna(subset=["simulated"])
        .groupby(["area", "hour"])[["counted", "simulated"]]
        .sum()
    )
    profiles = []
    for i, area in enumerate(a.area):
        rel = (
            w.csv(f"counts/hours_{i}.csv", hourly.loc[area].reset_index().round(0))
            if (area in hourly.index.get_level_values(0))
            else None
        )
        if rel:
            profiles.append(
                _plot(
                    area,
                    rel,
                    _pair("hour", "counted", "simulated", "line"),
                    "godzina",
                    "auta na godzinę",
                    height=4.5,
                )
            )

    areas = pd.DataFrame(
        {
            "Obszar": a.area,
            "Punkty": a.points,
            "Kierunki": a.directions,
            "Dopasowane": a.matched,
            "Wątpliwe": a.doubtful,
            "Auta KBR": a.counted.round().astype(int),
            "Auta model": a.simulated.round().astype(int),
            "Model / KBR": a.ratio.round(2),
            "Korelacja": a["corr"].round(2),
        }
    )
    table = pd.DataFrame(
        {
            "Punkt": d.point_id,
            "Obszar": d.area,
            "Z": d.src,
            "Do": d.dst,
            "Godziny pomiaru": d.hours,
            "Auta KBR": d.counted.round(),
            "Auta model": d.simulated.round(),
            "Model / KBR": d.ratio.round(2),
            "Odcinek": d.link,
            "Odległość [m]": d.dist_m.round(1),
            "Uwagi": d.doubt,
        }
    ).sort_values(["Obszar", "Punkt", "Z"])
    note = [
        f"Porównanie z pomiarami ruchu KBR: tylko **auta osobowe**, tylko godziny, w których liczono. "
        f"Dopasowano {len(ok)} z {len(d)} kierunków.",
        "",
        "- **Ring 3** to zbiór walidacyjny. "
        + (
            "Do pozostałych punktów dopasowano auta tła, więc tylko Ring 3 jest niezależnym sprawdzeniem."
            if background.NAME in rep.departures
            else "Do pomiarów na razie niczego nie kalibrowano, więc niezależne są wszystkie punkty."
        ),
        "- Punkty przypisano do odcinków sieci automatycznie, po odległości i kierunku. **Nikt nie sprawdził tego ręcznie.** "
        "Wątpliwe dopasowania są oznaczone w tabeli i wliczone do sum.",
        "- Natężenia godzinowe policzył MATSim (linkstats)."
        if rep.hours_from_matsim
        else "- Rozkład na godziny jest odtworzony z tras i czasów przejazdu, więc przy pełnych godzinach auto może trafić do sąsiedniej. "
        f"Sumy dobowe na odcinkach różnią się od wyników MATSim o {_n(100 * rep.link_mismatch)}%.",
        "- **Suma doby może ukryć zły szczyt.** Ocena godzina po godzinie jest w zakładce „Popyt dla SUMO”.",
        "- Pomiar pochodzi zwykle z jednego dnia.",
    ]
    note += _missing_hours(rep)
    hours = {f"hours{i}": profiles[i : i + 2] for i in range(0, len(profiles), 2)}
    return (
        {
            "title": "Punkty pomiarowe",
            "description": "Natężenie ruchu aut, model i pomiary KBR",
        },
        {
            "top": [
                _text("Jak czytać", note),
                _table(
                    "Obszary",
                    w.table("counts/areas.csv", areas),
                    "sumy z dopasowanych kierunków",
                    height=5.5,
                    width=1.3,
                ),
            ],
            "map": [
                _map(
                    "Model / pomiar w punktach",
                    "niebieski: w modelu za mało aut; szary: 0,8-1,25; czerwony: za dużo; "
                    "oba kierunki razem, po kliknięciu liczby aut",
                    shapes,
                    values,
                    ("fill", "model_do_KBR", RATIO),
                )
            ],
            "scatter": [scatter],
            **hours,
            "table": [
                _table(
                    "Wszystkie punkty i kierunki",
                    w.table("counts/directions.csv", table),
                    height=12,
                )
            ],
        },
        [
            {"title": "Obszary i godziny", "rows": ["top", "scatter", *hours]},
            {"title": "Mapa punktów", "rows": ["map"]},
            {"title": "Wszystkie punkty", "rows": ["table"]},
        ],
    )


def _distance_tab(rep: Report, w: Writer) -> tuple:
    d = rep.distance[rep.distance["mode"] != "all"]
    rel = w.csv("distance.csv", d.drop(columns="run").round(2))
    table = pd.DataFrame(
        {
            "Środek": rep.distance["mode"].replace("all", "wszystkie"),
            "KBR [km]": rep.distance.kbr_dist_km_mean.round(2),
            "Model [km]": rep.distance.dist_km_mean.round(2),
            "Odległość: model / KBR": rep.distance.dist_ratio.round(2),
            "KBR [min]": rep.distance.kbr_dur_min_mean.round(1),
            "Model [min]": rep.distance.dur_min_mean.round(1),
            "Czas: model / KBR": rep.distance.dur_ratio.round(2),
        }
    )
    f = rep.mode_facts
    facts = pd.DataFrame(
        {
            "Środek": f["mode"],
            "Przejazd": [
                "po sieci drogowej"
                if n
                else "teleportacja" + ("" if pd.isna(v) else f", {_n(v, 1)} km/h")
                for n, v in zip(f.on_network, f.speed_kmh)
            ],
            "Dojście i odejście": ["są" if v else "brak" for v in f.access],
            "Średnie czekanie [min]": f.wait_min.map(lambda v: _n(v, 1)),
        }
    )
    note = [
        "**Nie używaj czasów podróży z runu, jeśli werdykt dla czasu to „Nie używać”.** Liczby poniżej są surowe, bez żadnych poprawek.",
        "",
        "Czas w KBR to czas od drzwi do drzwi, podany przez ankietowanych i zwykle zaokrąglony do 5 minut. "
        "Obejmuje dojście, czekanie i szukanie miejsca. Tabela obok pokazuje, co zawiera czas w modelu.",
        "",
        "Ten run nie pozwala ustalić, jaka część różnicy wynika z każdego z tych braków.",
        "",
        "Odległość to w obu źródłach linia prosta. W KBR łączy ona środki rejonów, więc krótkie podróże są przybliżone, "
        "a podróż wewnątrz rejonu ma 0 km. **Prędkość** to średnia odległość w linii prostej podzielona przez średni czas.",
    ]
    bands = []
    for m in rep.modes:
        b = rep.bands[rep.bands["mode"] == m]
        b = pd.DataFrame(
            {
                "band": b.band_km.astype(str) + " km",
                "kbr": (100 * b.kbr_share).round(2),
                "model": (100 * b.model_share).round(2),
            }
        )
        bands.append(
            _plot(
                m,
                w.csv(f"bands/{m}.csv", b),
                _pair("band", "kbr", "model"),
                "",
                f"% podróży {m}",
                height=4.5,
            )
        )

    def bars(title, kbr, model, unit):
        return _plot(title, rel, _pair("mode", kbr, model), "", unit, height=5)

    return (
        {
            "title": "Odległości i czasy",
            "description": "Długość i czas podróży mieszkańców, model i KBR",
        },
        {
            "top": [
                _text("Jak czytać", note),
                _table(
                    "Co zawiera czas podróży w modelu",
                    w.table("mode_facts.csv", facts),
                    height=5.5,
                ),
            ],
            "means": [
                bars("Średnia odległość", "kbr_dist_km_mean", "dist_km_mean", "km"),
                bars("Średni czas", "kbr_dur_min_mean", "dur_min_mean", "min"),
                bars(
                    "Prędkość od drzwi do drzwi", "kbr_speed_kmh", "speed_kmh", "km/h"
                ),
            ],
            "table": [
                _table("Średnie", w.table("distance_table.csv", table), height=5.5)
            ],
            **{f"bands{i}": bands[i : i + 2] for i in range(0, len(bands), 2)},
        },
    )


def _hex_map(rep: Report, w: Writer, end: str, title: str) -> dict:
    d = rep.trip_ends[end]
    size = _hex_size(d)
    corners = math.pi / 3 * np.arange(7)
    features, rows = [], []
    for i, r in enumerate(d.itertuples()):
        lon, lat = _wgs(r.x + size * np.sin(corners), r.y + size * np.cos(corners))
        ring = np.column_stack([lon, lat]).tolist()
        features.append(
            (
                str(i),
                {"type": "Polygon", "coordinates": [ring]},
                {"przejazdy": round(r.trips)},
            )
        )
        rows.append({"id": str(i), "przejazdy_na_km2": round(r.per_km2)})
    return _map(
        title,
        "przejazdy autem na km² w dobie, wszystkie auta, cała populacja",
        w.geojson(f"sumo/{end}.geojson", features),
        w.csv(f"sumo/{end}.csv", pd.DataFrame(rows)),
        ("fill", "przejazdy_na_km2", DENSITY),
    )


def _hex_size(hexagons: pd.DataFrame) -> float:
    """Circumradius (m) of the hexagons, from their count and density."""
    if hexagons.empty:
        return 0.0
    r = hexagons.iloc[0]
    return math.sqrt(r.trips / r.per_km2 * 1e6 / (1.5 * math.sqrt(3)))


def _background_rows(rep: Report, w: Writer) -> dict:
    """What the background cars are made of, hour by hour: trips, shares and a table."""
    t = rep.background_mix
    if t is None:
        return {}
    total = t.sum(axis=1)
    t = t[total > 0]
    share = 100 * t.div(t.sum(axis=1), axis=0)
    trips = w.csv("background/trips.csv", t.round(0).reset_index())
    shares = w.csv("background/shares.csv", share.round(1).reset_index())
    # an hour with few trips says nothing about the mix
    busy = share[t.sum(axis=1) >= 0.02 * t.to_numpy().sum()]
    step = background.share_change(busy) if len(busy) > 1 else 0.0

    def bars(title, data, unit):
        traces = [_trace("bar", "hour", k, *v) for k, v in BACKGROUND_TYPES.items()]
        return _plot(title, data, traces, "godzina odjazdu", unit, layout={"barmode": "stack"}, height=7)  # fmt: skip

    note = [
        "**Skład tła mówi, czy dopasowanie jest wiarygodne.** Prawdziwy ruch nie zmienia charakteru z godziny na godzinę. "
        "Jeśli tło w jednej godzinie to prawie sam przejazd przez miasto, a w następnej prawie sam ruch wewnętrzny, "
        "to wypełnia luki w pomiarach, a nie opisuje ruch.",
        "",
        f"- **Największa zmiana udziału jednego rodzaju między sąsiednimi godzinami: {_n(100 * step, 1)} pp** "
        "(godziny, w których rusza co najmniej 2% aut tła).",
        "- Podział na rodzaje to założenie dopasowania, a nie wynik badania.",
    ]
    table = pd.DataFrame({"Godzina": t.index, "Razem": t.sum(axis=1).round().astype(int)})  # fmt: skip
    for k, (label, _) in BACKGROUND_TYPES.items():
        table[f"{label} [%]"] = share[k].round(1)
    return {
        "mix": [
            bars("Auta tła według rodzaju", trips, "odjazdy na godzinę"),
            bars("Skład aut tła", shares, "% aut tła"),
        ],
        "mix_table": [
            _text("Jak czytać", note),
            _table(
                "Auta tła w każdej godzinie",
                w.table("background/table.csv", table),
                height=9,
            ),  # fmt: skip
        ],
    }


def _volume_rows(rep: Report, w: Writer) -> dict:
    """What can be used of the volumes: a grid of areas and hours, and the two ends of the range as numbers."""
    t = rep.volume_ranges
    if t is None:
        return {}
    mark = {
        verdict.USABLE: ICON[verdict.OK],
        verdict.DEPENDS: ICON[verdict.CAUTION],
        verdict.NOT_USABLE: ICON[verdict.BAD],
        verdict.NOT_COUNTED: ICON[verdict.UNKNOWN],
    }
    hours = sorted(t.hour.unique())
    grid = [
        "| Obszar | " + " | ".join(str(h) for h in hours) + " |",
        "|---" * (len(hours) + 1) + "|",
        *(
            f"| {area} | "
            + " | ".join(mark[v] for v in d.sort_values("hour").status)
            + " |"
            for area, d in t.groupby("area")
        ),
        "",
        " ".join(f"{icon} {name}." for name, icon in mark.items()),
        "",
        "Ocena dotyczy **sumy obszaru w danej godzinie**, a nie pojedynczych ulic. Suma doby niczego tu nie poprawia.",
    ]
    if background.NAME in rep.departures:
        grid += [
            "",
            f"- **{verdict.LOW}**: w szczycie wewnątrz miasta nie ma żadnych aut tła, tylko mieszkańcy i przyjezdni.",
            f"- **{verdict.HIGH}**: auta tła jadą w szczycie tak, jak w tym runie.",
            "- Ile aut tła naprawdę jedzie w szczycie, nie wiadomo. Dlatego godzina nadaje się tylko wtedy, gdy oba scenariusze "
            "mieszczą się w zakresie. Na kordonie i poza szczytem tło jest dopasowane do pomiarów, więc oba są równe.",
            f"- **{verdict.LOW}** pochodzi z osobnego runu (zob. szczegóły w zakładce Werdykt)."
            if any(verdict.LOW in label for label, _ in rep.details)
            else "- Oba scenariusze pochodzą z tego samego runu. Bez aut tła mieszkańcy jeździliby szybciej i częściej autem, "
            f"więc {verdict.LOW} jest zaniżony i „{verdict.DEPENDS}” może znaczyć „{verdict.NOT_USABLE}”. "
            "Dokładniej: `report --low-run <run bez aut tła wewnątrz miasta w szczycie>`.",
        ]
    table = pd.DataFrame(
        {
            "Obszar": t.area,
            "Godzina": t.hour,
            f"Model / pomiar, {verdict.LOW}": t.low.map(_n),
            f"Model / pomiar, {verdict.HIGH}": t.high.map(_n),
            "Ocena": t.status,
        }
    )
    return {
        "volumes": [_text("Natężenia: co nadaje się dla SUMO", grid)],
        "volumes_table": [
            _table("Obszary i godziny", w.table("sumo/volumes.csv", table), height=12)
        ],
    }


def _sumo_tab(rep: Report, w: Writer) -> tuple:
    dep = rep.departures.set_index("hour")
    car = rep.hours[rep.hours["mode"] == "car"].set_index("hour")
    out = pd.DataFrame(
        {
            "hour": dep.index,
            "residents": dep.get(rep.resident, pd.Series(0, index=dep.index)),
            "visitors": dep.drop(
                columns=[rep.resident, background.NAME], errors="ignore"
            ).sum(axis=1),
            "background": dep.get(background.NAME, pd.Series(0, index=dep.index)),
            "kbr": car.kbr_trips,
        }
    ).round(0)
    extra = float(out.background.sum() / max(out.residents.sum(), 1))
    top = rep.on_road.loc[rep.on_road.cars.idxmax()]
    status = {v.aspect: v for v in rep.verdicts}["Gotowość popytu na auta dla SUMO"]
    on_net = ", ".join(rep.mode_facts[rep.mode_facts.on_network]["mode"]) or "żaden"
    off_net = ", ".join(rep.mode_facts[~rep.mode_facts.on_network]["mode"]) or "żaden"
    gaps = [
        f"{ICON[status.status]} **{status.status}** ({status.result})",
        "",
        f"- **Na drogach są tylko: {on_net}.** Nie ma ciężarówek ani dostawczych. Poza siecią drogową: {off_net}.",
    ]
    gaps += _missing_hours(rep)
    if extra:
        gaps.append(
            f"- **Auta tła: {_n(extra)} przejazdu na jeden przejazd mieszkańca.** To statystyczne dopasowanie do pomiarów, "
            "a nie popyt z badania: nie wiadomo, kto i po co jedzie. Zgodność z punktami, do których je dopasowano, "
            "nie jest niezależnym sprawdzeniem."
        )
    t = rep.distance.set_index("mode").dur_ratio.get("car")
    if t is not None and pd.notna(t):
        gaps.append(
            f"- **Czas jazdy autem, model / KBR: {_n(t)}.** "
            + (
                "Przy zbyt krótkich przejazdach liczba aut w ruchu też może być zaniżona."
                if t < 1
                else ""
            )
        )
    gaps += [
        "- **Jeden seed.** Nie wiadomo, jak bardzo wynik zależy od losowości.",
        "- **Brak granicy RING 2** w postaci pliku, więc nie policzono wjazdów do obszaru SUMO.",
    ]
    background_trace = (
        [
            _trace(
                "bar", "hour", "background", "auta tła (dopasowane do pomiarów)", EXTRA
            )
        ]
        if extra
        else []
    )
    layout = {
        "gaps": [_text("Braki przed przekazaniem do SUMO", gaps)],
        "hours": [
            _plot(
                "Odjazdy autem w ciągu doby",
                w.csv("sumo/departures.csv", out),
                [
                    _trace("bar", "hour", "residents", "mieszkańcy (model)", MODEL),
                    _trace("bar", "hour", "visitors", "przyjezdni (model)", VISITORS),
                    *background_trace,
                    _trace("line", "hour", "kbr", "mieszkańcy (KBR)", KBR),
                ],
                "godzina",
                "odjazdy na godzinę",
                "cała populacja; KBR opisuje tylko mieszkańców, dla przyjezdnych nie ma porównania",
                layout={"barmode": "stack"},
                height=7,
            ),
            _plot(
                "Auta w ruchu jednocześnie",
                w.csv("sumo/on_road.csv", rep.on_road.round(0)),
                [_trace("line", "time", "cars", "auta w ruchu (model)", MODEL)],
                "",
                "auta",
                f"średnio w kwadransie, cała populacja; najwięcej: {top.cars:.0f} o {top.time}",
                height=7,
            ),
        ],
        **_volume_rows(rep, w),
        **_background_rows(rep, w),
        "start": [_hex_map(rep, w, "start", "Skąd ruszają auta")],
        "end": [_hex_map(rep, w, "end", "Dokąd jadą auta")],
    }
    subtabs = [
        {"title": "Godziny i braki", "rows": ["gaps", "hours"]},
        *(
            [{"title": "Natężenia", "rows": ["volumes", "volumes_table"]}]
            if "volumes" in layout
            else []
        ),
        *(
            [{"title": "Auta tła", "rows": ["mix", "mix_table"]}]
            if "mix" in layout
            else []
        ),
        {"title": "Początki przejazdów", "rows": ["start"]},
        {"title": "Końce przejazdów", "rows": ["end"]},
    ]
    return (
        {
            "title": "Popyt dla SUMO",
            "description": "Ile aut, o jakiej porze, skąd i dokąd",
        },
        layout,
        subtabs,
    )


def _map_tab(rep: Report, w: Writer) -> tuple:
    d = rep.links[rep.links.day > 0]
    ax, ay = (v.tolist() for v in _wgs(d.x0, d.y0))
    bx, by = (v.tolist() for v in _wgs(d.x1, d.y1))
    names = {
        "day": "auta_doba",
        "h07": "auta_7",
        "h15": "auta_15",
        "vc_pct": "procent_przepustowosci",
    }
    shapes = w.geojson(
        "links.geojson",
        [
            (
                link,
                {"type": "LineString", "coordinates": [[a, b], [c, e]]},
                {"godzina_szczytu": hour},
            )
            for link, a, b, c, e, hour in zip(
                d.link, ax, ay, bx, by, d.peak_hour.tolist()
            )
        ],
    )
    values = w.csv(
        "links.csv", d.rename(columns={"link": "id", **names})[["id", *names.values()]]
    )

    def panel(
        column: str, title: str, description: str, width: float, colors: tuple
    ) -> dict:
        return _map(
            title,
            description,
            shapes,
            values,
            ("lineColor", names[column], colors),
            ("lineWidth", names[column], width),
            height=12,
        )

    scaled = f"auta przeliczone na całą populację (x{1 / rep.sample:g}), wszystkie auta"
    hour = scaled + "; godziny odtworzone z tras"
    low = ""
    if rep.count_areas is not None:
        a = rep.count_areas
        low = f" Tu model daje łącznie {_n(100 * a.simulated.sum() / a.counted.sum(), 0)}% natężenia z pomiarów KBR."
    caveats = [
        "Mapa pokazuje najbardziej obciążoną godzinę każdego odcinka jako procent przepustowości. "
        "**Nie używaj jej do wskazywania wąskich gardeł.**",
        "",
        "- **Przepustowości są domyślne**, z klasy drogi w OpenStreetMap. Nie uwzględniają sygnalizacji ani skrzyżowań, "
        "a one zwykle ograniczają ruch w mieście.",
        "- **Natężenia trzeba czytać razem z pomiarami.**"
        + low
        + " Zgodność zależy też od pory dnia "
        "(zakładka Punkty pomiarowe), więc niepewne jest zarówno obciążenie, jak i jego brak.",
        "- **Brakuje pojazdów**: w modelu nie ma ciężarówek, dostawczych ani autobusów na jezdni.",
        f"- **Mała próba**: jedno auto w symulacji to {1 / rep.sample:g} aut, więc na małych ulicach wynik skacze.",
        "- **Wartości powyżej 100% są skutkiem odtwarzania godzin.** Symulacja nie przepuszcza więcej niż 100%. "
        "Takie odcinki mają w symulacji kolejkę, a część aut przejeżdża nimi później, niż pokazuje mapa.",
    ]
    layout = {
        "day": [panel("day", "Auta w dobie", scaled, 600, DAY)],
        "h07": [panel("h07", "Auta 7:00-7:59", hour, 250, HOUR)],
        "h15": [panel("h15", "Auta 15:00-15:59", hour, 250, HOUR)],
        "note": [_text("Zanim spojrzysz na mapę", caveats)],
        "vc": [
            panel(
                "vc_pct",
                "Natężenie / przepustowość [%]",
                "najbardziej obciążona godzina odcinka",
                15,
                LOAD,
            )
        ],
    }
    subtabs = [
        {"title": "Doba", "rows": ["day"]},
        {"title": "7:00", "rows": ["h07"]},
        {"title": "15:00", "rows": ["h15"]},
        {"title": "Natężenie / przepustowość", "rows": ["note", "vc"]},
    ]
    return {"title": "Mapa", "description": "Którędy jadą auta"}, layout, subtabs


# ---------------------------------------------------------------- entry


def write(rep: Report, out: Path) -> list[Path]:
    """Write the dashboards; returns the dashboard files. Files of an earlier report are replaced."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("dashboard-calib-*.yaml"):
        f.unlink()
    shutil.rmtree(out / DATA, ignore_errors=True)
    w = Writer(out)
    tabs = [
        _verdict_tab,
        _shares_tab,
        _hours_tab,
        _counts_tab,
        _distance_tab,
        _sumo_tab,
        _map_tab,
    ]
    files = []
    for header, layout, *subtabs in filter(None, (tab(rep, w) for tab in tabs)):
        doc = {
            "header": header,
            **({"subtabs": subtabs[0]} if subtabs else {}),
            "layout": layout,
        }
        f = out / f"dashboard-calib-{len(files) + 1}.yaml"
        f.write_text(
            yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000),
            encoding="utf-8",
        )
        files.append(f)
    if not (out / "simwrapper-config.yaml").exists():
        (out / "simwrapper-config.yaml").write_text("fullWidth: true\n")
    return files
