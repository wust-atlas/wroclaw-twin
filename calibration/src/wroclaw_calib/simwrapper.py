"""Write a runreport.Report as SimWrapper dashboards: tabs in Polish about one run.

Layout of the output folder (by default the run directory):
  dashboard-calib-1.yaml ... one per tab
  analysis/calib-report/     the files the dashboards read

KBR is grey and the model blue in every tab; only the iterations chart colours the modes.
Open the folder with `simwrapper here` (bundled site) and browse to it.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import yaml

from . import manifest, verdict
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
MODEL, KBR = "#257de0", "#8a8a8a"
ICON = {
    verdict.OK: "✅",
    verdict.CAUTION: "⚠️",
    verdict.UNKNOWN: "❔",
    verdict.BAD: "⛔",
}
SMALL_SAMPLE = 0.05  # below it the report warns about single hours and links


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
        _distance_tab,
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
