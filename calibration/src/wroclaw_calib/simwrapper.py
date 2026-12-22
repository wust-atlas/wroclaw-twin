"""Write a runreport.Report as SimWrapper dashboards (dashboard-calib-*.yaml + CSVs).

Layout of the output folder:
  dashboard-calib-1.yaml ... one tab each (overview, iterations, seeds and arms, calibration,
                              distance and duration, visitors, network)
  analysis/calib-report/      the CSVs the dashboards read

Open the folder with `simwrapper here` (bundled site, works offline) and browse to it, or with
`simwrapper open` / simwrapper.app.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import yaml

from . import manifest
from .runreport import Report

DATA = "analysis/calib-report"
# Categorical slots 1-5 of the dataviz reference palette (validated for adjacent pairs), fixed per mode.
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
GREY = "#666666"


def mode_colors(modes: list[str]) -> dict[str, str]:
    return {m: COLORS[i % len(COLORS)] for i, m in enumerate(modes)}


def _csv(out: Path, name: str, df: pd.DataFrame) -> str:
    rel = f"{DATA}/{name}"
    (out / rel).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / rel, index=False)
    return rel


def _dump(
    out: Path, n: int, header: dict, layout: dict, subtabs: list | None = None
) -> Path:
    doc = {"header": header}
    if subtabs:
        doc["subtabs"] = subtabs
    doc["layout"] = layout
    f = out / f"dashboard-calib-{n}.yaml"
    f.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000))
    return f


def _axes(x: str, y: str, **extra) -> dict:
    return {"xaxis": {"title": x}, "yaxis": {"title": y}, **extra}


def _bars(
    title: str,
    rel: str,
    x: str,
    cols: list[str],
    colors: list[str],
    names: list[str] | None = None,
    xname: str = "",
    yname: str = "",
    description: str = "",
    stacked: bool = False,
    hline: float | None = None,
    **extra,
) -> dict:
    """Plotly bar chart, one trace per column (the native bar/heatmap widgets mis-render string x values)."""
    names = names or cols
    traces = [
        {
            "x": f"$d.{x}",
            "y": f"$d.{c}",
            "type": "bar",
            "name": n,
            "marker": {"color": colors[i % len(colors)]},
        }
        for i, (c, n) in enumerate(zip(cols, names))
    ]
    lay = _axes(xname, yname, barmode="stack" if stacked else "group")
    if hline is not None:
        lay["shapes"] = [
            {
                "type": "line",
                "xref": "paper",
                "x0": 0,
                "x1": 1,
                "y0": hline,
                "y1": hline,
                "line": {"color": GREY, "width": 1, "dash": "dash"},
            }
        ]
    d = {
        "type": "plotly",
        "title": title,
        "datasets": {"d": rel},
        "traces": traces,
        "layout": lay,
        **extra,
    }
    if description:
        d["description"] = description
    return d


def _table(
    title: str, dataset: str, description: str = "", height: float | None = None
) -> dict:
    d = {"type": "csv", "title": title, "dataset": dataset, "showAllRows": True}
    if description:
        d["description"] = description
    if height:
        d["height"] = height
    return d


# ---------------------------------------------------------------- tabs


def _overview(rep: Report, out: Path, cmd: str) -> tuple[dict, dict]:
    modes, s = rep.modes, rep.summary
    best = s.sort_values("sum_abs_pp").iloc[0]
    git = manifest.git_info(Path(__file__).resolve().parents[3])["commit"]
    lines = [
        "### What this is",
        (
            f"Residents' mode shares of {len(s)} run(s) against KBR 2024 targets_v1 "
            f"(residents = `subpopulation == person`; modes {', '.join(modes)}). "
            "Errors are simulated minus target in percentage points (pp), from the final iteration's "
            "output_trips read by the calibration scorer."
        ),
        "",
        "**Targets (%):** "
        + ", ".join(f"{m} {100 * rep.target[m]:.2f}" for m in modes),
        "",
        (
            f"**Lowest sum of absolute errors:** `{best.run}`: {best.sum_abs_pp:.2f} pp "
            f"(max {best.max_abs_pp:.2f} pp)."
        ),
        "",
        (
            "**Innovation cliff** = the largest single-mode change (pp) between the iteration where innovation is "
            "switched off and the final iteration (`cliff_res_pp`: residents, empty unless the run wrote a trips "
            "file at the switch-off iteration; `cliff_all_pp`: all agents, from modestats). See the Iterations tab."
        ),
        "",
        f"Generated {manifest.now()} by `{cmd}` (git {git or '?'}).",
    ]
    if rep.skipped:
        lines += ["", "**Skipped:**", *[f"- `{p}`: {why}" for p, why in rep.skipped]]
    err = s[["run", *[f"{m}_diff_pp" for m in modes]]].rename(
        columns={f"{m}_diff_pp": m for m in modes}
    )
    err_rel = _csv(out, "errors_pp.csv", err)
    sum_rel = _csv(out, "summary.csv", s.drop(columns=["dir"]))
    col = mode_colors(modes)
    layout = {
        "intro": [{"type": "text", "title": "Run report", "content": "\n".join(lines)}],
        "errors": [
            _bars(
                "Error per mode (pp)",
                err_rel,
                "run",
                modes,
                [col[m] for m in modes],
                xname="Run",
                yname="simulated − target [pp]",
                description="residents, final iteration; 0 = on target",
                hline=0,
                width=2,
                height=6,
            )
        ],
        "sums": [
            _bars(
                "Sum and max of absolute errors (pp)",
                sum_rel,
                "run",
                ["sum_abs_pp", "max_abs_pp"],
                [COLORS[0], COLORS[6]],
                ["sum |error|", "max |error|"],
                xname="Run",
                yname="pp",
                width=2,
                height=5,
            )
        ],
        "table": [
            _table(
                "Runs",
                sum_rel,
                "shares in %, errors in pp; iteration = final iteration; "
                "innovation_off_after = last iteration with innovative strategies",
            )
        ],
    }
    return {
        "title": "Overview",
        "description": "Residents' mode shares vs KBR targets_v1",
    }, layout


def _iteration_chart(
    run: str, it: pd.DataFrame, modes: list[str], off: int | None, out: Path
) -> dict:
    col = mode_colors(modes)
    safe = run.replace("/", "_")
    all_rel = _csv(
        out,
        f"iterations/{safe}_all.csv",
        it[
            ["iteration", *[f"{m}_all" for m in modes], *[f"{m}_target" for m in modes]]
        ],
    )
    res = it.dropna(subset=[f"{m}_res" for m in modes])[
        ["iteration", *[f"{m}_res" for m in modes]]
    ]
    # Empty row after each jump between written iterations, so the residents line breaks instead of
    # drawing a straight segment across iterations without a trips file.
    jumps = res.iteration[res.iteration.diff() > 1] - 1
    res = pd.concat([res, pd.DataFrame({"iteration": jumps})]).sort_values("iteration")
    res_rel = _csv(out, f"iterations/{safe}_res.csv", res)
    traces = []
    for m in modes:
        traces += [
            {
                "x": "$res.iteration",
                "y": f"$res.{m}_res",
                "type": "scatter",
                "mode": "lines+markers",
                "name": m,
                "legendgroup": m,
                "line": {"color": col[m], "width": 2},
                "marker": {"size": 5},
            },
            {
                "x": "$all.iteration",
                "y": f"$all.{m}_all",
                "type": "scatter",
                "mode": "lines",
                "name": f"{m} all agents",
                "legendgroup": m,
                "showlegend": False,
                "line": {"color": col[m], "width": 1, "dash": "dot"},
            },
            {
                "x": "$all.iteration",
                "y": f"$all.{m}_target",
                "type": "scatter",
                "mode": "lines",
                "name": f"{m} KBR target",
                "legendgroup": m,
                "showlegend": False,
                "line": {"color": col[m], "width": 1, "dash": "dash"},
            },
        ]
    lay = _axes("Iteration", "Share [%]")
    if off is not None:
        lay["shapes"] = [
            {
                "type": "line",
                "x0": off,
                "x1": off,
                "y0": 0,
                "y1": 1,
                "yref": "paper",
                "line": {"color": GREY, "width": 1, "dash": "dash"},
            }
        ]
        lay["annotations"] = [
            {
                "x": off,
                "y": 0.98,
                "yref": "paper",
                "text": "innovation off ",
                "showarrow": False,
                "xanchor": "right",
                "yanchor": "top",
            }
        ]
    desc = (
        "solid: residents (iterations with a trips file); dotted: all agents (modestats, every iteration); "
        "dashed: KBR target. Legend click toggles a mode"
    )
    if res.empty:
        desc = "no ITERS trips files: only all agents (dotted, modestats) and KBR target (dashed)"
    return {
        "type": "plotly",
        "title": run,
        "description": desc,
        "width": 2,
        "height": 6,
        "datasets": {"all": all_rel, "res": res_rel},
        "traces": traces,
        "layout": lay,
    }


def _iterations(rep: Report, out: Path) -> tuple[dict, dict, list]:
    s = rep.summary
    layout, subtabs = {}, []
    for arm, d in s.groupby("arm", sort=False):
        rows = []
        for _, r in d.iterrows():
            key = f"it-{len(layout)}"
            off = r.innovation_off_after if pd.notna(r.innovation_off_after) else None
            layout[key] = [
                _iteration_chart(r.run, rep.iterations[r.run], rep.modes, off, out)
            ]
            rows.append(key)
        subtabs.append({"title": str(arm), "rows": rows})
    if len(subtabs) == 1:
        subtabs = None
    return (
        {
            "title": "Iterations",
            "description": "Mode shares per iteration; the dashed vertical line is where "
            "innovation is switched off",
        },
        layout,
        subtabs,
    )


def _seeds(rep: Report, out: Path) -> tuple[dict, dict] | None:
    s = rep.summary[rep.summary.kind == "run"]
    if s.empty or (s.group.nunique() == len(s) and s.arm.nunique() <= 1):
        return None
    modes, col = rep.modes, mode_colors(rep.modes)
    long = s.melt(
        id_vars=["run", "arm", "group", "seed"],
        value_vars=[f"{m}_diff_pp" for m in modes],
        var_name="mode",
        value_name="diff_pp",
    )
    long["mode"] = long["mode"].str.removesuffix("_diff_pp")
    traces, datasets = [], {}
    for m in modes:
        datasets[m] = _csv(out, f"seeds/{m}.csv", long[long["mode"] == m])
        traces.append(
            {
                "x": f"${m}.group",
                "y": f"${m}.diff_pp",
                "type": "scatter",
                "mode": "markers",
                "name": m,
                "text": f"${m}.run",
                "marker": {"color": col[m], "size": 9, "opacity": 0.85},
            }
        )
    grp_rel = _csv(out, "seed_groups.csv", rep.groups)
    layout = {
        "strip": [
            {
                "type": "plotly",
                "title": "Error per mode, every run",
                "description": "one marker per run (seed); x = run group (run id without the -s<seed> tag); 0 = on target",
                "width": 2,
                "height": 7,
                "datasets": datasets,
                "traces": traces,
                "layout": _axes(
                    "Run group",
                    "simulated − target [pp]",
                    shapes=[
                        {
                            "type": "line",
                            "xref": "paper",
                            "x0": 0,
                            "x1": 1,
                            "y0": 0,
                            "y1": 0,
                            "line": {"color": GREY, "width": 1},
                        }
                    ],
                ),
            }
        ],
        "groups": [
            _bars(
                "Mean sum and max of absolute errors per group (pp)",
                grp_rel,
                "group",
                ["sum_abs_pp_mean", "max_abs_pp_mean"],
                [COLORS[0], COLORS[6]],
                ["mean sum |error|", "mean max |error|"],
                xname="Group",
                yname="pp",
                width=2,
            )
        ],
        "table": [
            _table(
                "Seed groups",
                grp_rel,
                "mean and SD over seeds of simulated − target (pp)",
            )
        ],
    }
    return {
        "title": "Seeds and arms",
        "description": "Spread over seeds and differences between experiment arms",
    }, layout


def _calibration(rep: Report, out: Path) -> tuple[dict, dict, list] | None:
    if not rep.trials:
        return None
    modes, col = rep.modes, mode_colors(rep.modes)
    layout, subtabs = {}, []
    for name, t in rep.trials.items():
        safe = name.replace("/", "_")
        rel = _csv(out, f"calibration/{safe}.csv", t)
        k = f"cal-{len(subtabs)}"
        share_traces = []
        for m in modes:
            share_traces += [
                {
                    "x": "$t.trial",
                    "y": f"$t.{m}_pct",
                    "type": "scatter",
                    "mode": "lines+markers",
                    "name": m,
                    "legendgroup": m,
                    "line": {"color": col[m], "width": 2},
                },
                {
                    "x": "$t.trial",
                    "y": f"$t.{m}_target",
                    "type": "scatter",
                    "mode": "lines",
                    "name": f"{m} target",
                    "legendgroup": m,
                    "line": {"color": col[m], "width": 1, "dash": "dash"},
                },
            ]
        asc_traces = [
            {
                "x": "$t.trial",
                "y": f"$t.asc_{m}",
                "type": "scatter",
                "mode": "lines+markers",
                "name": m,
                "line": {"color": col[m], "width": 2},
            }
            for m in modes
        ]
        err_traces = [
            {
                "x": "$t.trial",
                "y": f"$t.{c}",
                "type": "scatter",
                "mode": "lines+markers",
                "name": n,
                "line": {"color": COLORS[i], "width": 2},
            }
            for i, (c, n) in (
                (0, ("sum_abs_pp", "sum |error|")),
                (6, ("max_abs_pp", "max |error|")),
            )
        ]
        layout[f"{k}-err"] = [
            {
                "type": "plotly",
                "title": f"{name}: error per trial",
                "description": "residents, pp",
                "datasets": {"t": rel},
                "traces": err_traces,
                "layout": _axes("Trial", "pp"),
            },
            {
                "type": "plotly",
                "title": f"{name}: constants (ASC) per trial",
                "datasets": {"t": rel},
                "traces": asc_traces,
                "layout": _axes("Trial", "ASC"),
            },
        ]
        layout[f"{k}-shares"] = [
            {
                "type": "plotly",
                "title": f"{name}: residents' shares per trial",
                "description": "solid: simulated; dashed: KBR target",
                "width": 2,
                "datasets": {"t": rel},
                "traces": share_traces,
                "layout": _axes("Trial", "Share [%]"),
            }
        ]
        layout[f"{k}-table"] = [
            _table(f"{name}: trials", rel, "from the Optuna study (calib.db)")
        ]
        subtabs.append(
            {"title": name, "rows": [f"{k}-err", f"{k}-shares", f"{k}-table"]}
        )
    return (
        {
            "title": "Calibration",
            "description": "ASC calibration trajectory (matsim.calibration study)",
        },
        layout,
        subtabs if len(subtabs) > 1 else None,
    )


def _distance(rep: Report, out: Path) -> tuple[dict, dict]:
    d = rep.distance
    rel = _csv(out, "distance_duration.csv", d)
    modes, col = [*rep.modes, "all"], {**mode_colors(rep.modes), "all": GREY}
    ratio = {}
    for metric in ("dist_ratio", "dur_ratio"):
        w = d.pivot(index="run", columns="mode", values=metric).reindex(columns=modes)
        ratio[metric] = _csv(
            out, f"{metric}.csv", w.reindex(rep.summary.run).reset_index().round(3)
        )
    best = rep.summary.sort_values("sum_abs_pp").run.iloc[0]
    one = _csv(out, "distance_best_run.csv", d[d.run == best])
    layout = {
        "ratios": [
            _bars(
                "Mean distance: simulated / KBR",
                ratio["dist_ratio"],
                "run",
                modes,
                [col[m] for m in modes],
                xname="Run",
                yname="ratio",
                hline=1,
                width=2,
                height=5,
                description="residents; straight line (euclidean_distance) vs KBR odleglosc (weighted mean); 1 = equal",
            ),
            _bars(
                "Mean travel time: simulated / KBR",
                ratio["dur_ratio"],
                "run",
                modes,
                [col[m] for m in modes],
                xname="Run",
                yname="ratio",
                hline=1,
                width=2,
                height=5,
                description="residents; trav_time (incl. access, egress, waiting) vs KBR CZASpodrozy (weighted mean)",
            ),
        ],
        "best": [
            _bars(
                f"Mean distance by mode, {best} vs KBR",
                one,
                "mode",
                ["dist_km_mean", "kbr_dist_km_mean"],
                [COLORS[0], GREY],
                ["simulated", "KBR 2024"],
                xname="Mode",
                yname="km",
                description="run with the lowest sum of absolute mode-share errors",
            ),
            _bars(
                f"Mean travel time by mode, {best} vs KBR",
                one,
                "mode",
                ["dur_min_mean", "kbr_dur_min_mean"],
                [COLORS[0], GREY],
                ["simulated", "KBR 2024"],
                xname="Mode",
                yname="min",
                description="run with the lowest sum of absolute mode-share errors",
            ),
        ],
        "table": [
            _table(
                "Distance and duration, all runs",
                rel,
                "km and minutes; KBR values are survey-weighted (waga_pop), simulation values unweighted",
            )
        ],
    }
    return {
        "title": "Distance and duration",
        "description": "Residents' trip distance and travel time vs KBR 2024",
    }, layout


def _visitors(rep: Report, out: Path) -> tuple[dict, dict] | None:
    v = rep.visitors
    if v.empty:
        return None
    v = v.fillna({c: 0.0 for c in v.columns if c.startswith("share_")})
    rel = _csv(out, "visitors.csv", v)
    share_cols = [c for c in v.columns if c.startswith("share_")]
    cols = mode_colors(rep.modes)
    return (
        {
            "title": "Visitors",
            "description": "Subpopulations other than residents (not in the KBR targets)",
        },
        {
            "bars": [
                _bars(
                    "Visitor mode shares (%)",
                    rel,
                    "run",
                    share_cols,
                    [cols.get(c[6:], GREY) for c in share_cols],
                    [c[6:] for c in share_cols],
                    xname="Run",
                    yname="%",
                    stacked=True,
                    description="all main modes; one bar per run (and subpopulation)",
                ),
                _bars(
                    "Visitor trips per person",
                    rel,
                    "run",
                    ["trips_per_person"],
                    [COLORS[0]],
                    ["trips / person"],
                    xname="Run",
                    yname="trips / person",
                ),
            ],
            "table": [
                _table(
                    "Visitors per run and subpopulation",
                    rel,
                    "all main modes; avg_executed_score = last row of scorestats_<subpopulation>.csv",
                )
            ],
        },
    )


def _network(rep: Report, out: Path, run: str) -> tuple[dict, dict] | None:
    """Daily car volumes on the network of one run (output_network + output_links, copied next to the dashboard)."""
    r = next((x for x in rep.runs if x.run_id == run), None)
    if r is None:
        return None
    net = sorted(r.dir.glob("*output_network.xml.gz"))
    links = sorted(r.dir.glob("*output_links.csv.gz"))
    if not (net and links):
        return None
    dst = out / DATA / "network"
    dst.mkdir(parents=True, exist_ok=True)
    for f in (net[0], links[0]):
        shutil.copyfile(f, dst / f.name)
    return (
        {
            "title": "Network",
            "description": f"Daily car volume, {run} (sample, not scaled)",
        },
        {
            "map": [
                {
                    "type": "links",
                    "title": f"Car volume per link, {run}",
                    "height": 10,
                    "width": 2,
                    "network": f"{DATA}/network/{net[0].name}",
                    "projection": "EPSG:2180",
                    "center": [17.03, 51.11],
                    "zoom": 10.5,
                    "datasets": {"links": f"{DATA}/network/{links[0].name}"},
                    "display": {
                        "width": {
                            "dataset": "links",
                            "columnName": "vol_car",
                            "scaleFactor": 40,
                        },
                        "color": {
                            "dataset": "links",
                            "columnName": "vol_car",
                            "colorRamp": {"ramp": "Viridis", "steps": 7},
                        },
                    },
                }
            ]
        },
    )


# ---------------------------------------------------------------- entry


def write(
    rep: Report,
    out: Path,
    cmd: str = "wroclaw-calib report",
    network_run: str | None = "best",
) -> list[Path]:
    """Write the dashboards; returns the dashboard files. Old dashboard-calib-*.yaml are replaced."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("dashboard-calib-*.yaml"):
        f.unlink()
    shutil.rmtree(out / DATA, ignore_errors=True)
    if rep.summary.empty:
        raise ValueError("no complete runs to report")
    tabs = [
        _overview(rep, out, cmd),
        _iterations(rep, out),
        _seeds(rep, out),
        _calibration(rep, out),
        _distance(rep, out),
        _visitors(rep, out),
    ]
    if network_run:
        run = (
            rep.summary.sort_values("sum_abs_pp").run.iloc[0]
            if network_run == "best"
            else network_run
        )
        tabs.append(_network(rep, out, run))
    files = []
    for tab in filter(None, tabs):
        header, layout, *rest = tab
        files.append(
            _dump(out, len(files) + 1, header, layout, rest[0] if rest else None)
        )
    if not (out / "simwrapper-config.yaml").exists():
        (out / "simwrapper-config.yaml").write_text("fullWidth: true\n")
    return files
