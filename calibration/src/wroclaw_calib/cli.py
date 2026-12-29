"""Command line: wroclaw-calib targets | score | baseline | report | calibrate | evaluate |
validate | study."""

from __future__ import annotations

import argparse
import json

from . import settings


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wroclaw-calib")
    ap.add_argument(
        "--config",
        help="calibration YAML (default: calibration/configs/calibration.yaml)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("targets", help="build targets_v1 from the KBR 2024 files")
    t.add_argument("--only", choices=["mode_share", "counts"])
    sc = sub.add_parser(
        "score", help="mode-share metrics and loss for one run directory"
    )
    sc.add_argument("run_dir")
    sc.add_argument(
        "--all-agents",
        action="store_true",
        help="no person filter (residents and visitors)",
    )
    b = sub.add_parser(
        "baseline", help="residents-only table for several runs against the targets"
    )
    b.add_argument("--out", required=True)
    b.add_argument("runs", nargs="+", help="label=run_dir")
    r = sub.add_parser("report", help="SimWrapper report of one run against KBR 2024")
    r.add_argument("run_dir")
    r.add_argument(
        "--out", help="folder for the dashboards (default: the run directory)"
    )
    r.add_argument(
        "--sample",
        type=float,
        help="sample of the population, e.g. 0.1 (default: from the plans file name, plans_10pct)",
    )
    r.add_argument(
        "--low-run",
        help="run without background cars inside the city at the peaks; gives the lower end of the volumes"
        " (default: this run without its background cars, which is somewhat too low)",
    )
    c = sub.add_parser(
        "calibrate",
        help="run or continue the ASC calibration (calibration.method: step_rule or matsim_tools)",
    )
    c.add_argument(
        "--trials",
        type=int,
        help="step_rule: trial limit per chain, the same when a session is resumed; matsim_tools: number of trials (default: from the YAML)",
    )
    e = sub.add_parser(
        "evaluate",
        help="run fixed constants with fresh seeds; mean error per mode with a 95 %% interval",
    )
    e.add_argument("--workdir", required=True)
    e.add_argument("--seeds", type=int, nargs="+", required=True)
    e.add_argument("--iterations", type=int)
    e.add_argument("--parallel", type=int)
    e.add_argument(
        "--args",
        default="",
        help="extra arguments for the jar, one string; write it with =: --args='--config:a.b=1'",
    )
    e.add_argument(
        "params", nargs="+", help="label=params.yaml (with a constant per mode)"
    )
    v = sub.add_parser(
        "validate",
        help="distance, duration and distance bands per mode against KBR, for runs with the same constants",
    )
    v.add_argument("--out", help="folder for the tables (default: only print)")
    v.add_argument("runs", nargs="+", help="run directories; their trips are pooled")
    sub.add_parser("study", help="print the trials of calibration.workdir as a table")
    n = sub.add_parser(
        "network", help="copy of the network with free speeds from measured KBR drives"
    )
    n.add_argument(
        "--source",
        help="network to start from (default: network_speeds.source, made by network-fix)",
    )
    n.add_argument(
        "--out",
        help="new network file (default: calibration.network, the one that calibration uses)",
    )
    nf = sub.add_parser(
        "network-fix",
        help="copy of the network with corrected lanes and limits, and the same as OSM tags for SUMO",
    )
    nf.add_argument(
        "--osm", required=True, help="OSM extract with the roads (.osm or .pbf)"
    )
    nf.add_argument("--source", default="data/matsim/network.xml.gz")
    nf.add_argument(
        "--out",
        help="new network file; leave it out to write only --osm-out, then no network is needed",
    )
    nf.add_argument(
        "--osm-out",
        help="copy of --osm with the patched lanes and limits, input for netconvert",
    )
    nf.add_argument(
        "--capacity-rule",
        action="store_true",
        help="also set the capacity per lane by junction (experimental, failed a criterion)",
    )
    vo = sub.add_parser(
        "volumes", help="cars per area and hour against the counts, mean over runs"
    )
    vo.add_argument("--out", help="folder for the tables (default: only print)")
    vo.add_argument("runs", nargs="+", help="runs that differ only by seed")
    bg = sub.add_parser(
        "background",
        help="EXPERIMENTAL: fit a separate background car demand to what a run misses at the counts",
    )
    bg.add_argument("run_dir")
    bg.add_argument("--out", required=True, help="new folder for the plans and the fit")
    rg = sub.add_parser(
        "ring2",
        help="PROVISIONAL boundary of Ring 2, drawn around its count points; for sumo-export",
    )
    rg.add_argument("--out", help="GeoJSON file (default: sumo_export.boundary)")
    sx = sub.add_parser(
        "sumo-export",
        help="car trips of one run inside Ring 2 in the handoff hours, for the SUMO side (docs/sumo-demand-contract.md)",
    )
    sx.add_argument("run_dir")
    sx.add_argument("--out", required=True, help="new folder for the export")
    sx.add_argument(
        "--boundary",
        help="GeoJSON polygon in lon/lat (default: sumo_export.boundary)",
    )
    sx.add_argument(
        "--sample",
        type=float,
        help="sample of the population, e.g. 0.1 (default: from the plans file name, plans_10pct)",
    )
    a = ap.parse_args(argv)
    s = settings.load(a.config)
    if a.cmd == "targets":
        from .targets.build import build_all

        which = (a.only,) if a.only else ("mode_share", "counts")
        print(json.dumps(build_all(s, which), indent=2, ensure_ascii=False))
    elif a.cmd == "score":
        from .scorer import score

        print(
            json.dumps(
                score(a.run_dir, s, target_path(s), residents_only=not a.all_agents),
                indent=2,
            )
        )
    elif a.cmd == "baseline":
        from .report import baseline

        runs = dict(r.split("=", 1) for r in a.runs)
        baseline(
            runs,
            s,
            target_path(s),
            s.path(a.out) if not a.out.startswith((".", "/")) else a.out,
        )
        print(f"written {a.out}")
    elif a.cmd == "report":
        import sys

        from . import runreport, simwrapper

        rep = runreport.build(
            a.run_dir,
            s,
            target_path(s),
            a.sample,
            progress=lambda m: print(m, file=sys.stderr),
            low_run=a.low_run,
        )
        for v in rep.verdicts:
            print(f"{v.status}: {v.aspect} ({v.result})")
        out = a.out or a.run_dir
        files = simwrapper.write(rep, out)
        print(f"wrote {len(files)} dashboards to {out}")
        print(
            f"view: cd {out} && simwrapper here   (then open the printed localhost URL)\n"
            "simwrapper shows the folder to the whole local network and the report holds"
            " unpublished KBR data: stop it (Ctrl-C) when done"
        )
    elif a.cmd == "calibrate":
        if s["calibration"]["method"] == "matsim_tools":
            from .calibrate import run

            run(s, a.trials)
            return
        from .chains import run as run_chains

        chains = run_chains(s, a.trials)
        for ch in chains:
            print(f"{ch.name}: {ch.state} after {ch.trial + 1} trials")
        if not any(ch.state == "passed" for ch in chains):
            raise SystemExit(1)
    elif a.cmd == "evaluate":
        from .evaluate import run as run_evaluation

        sets = dict(x.split("=", 1) for x in a.params)
        table, failed = run_evaluation(
            s, sets, a.seeds, s.path(a.workdir), a.iterations, a.args, a.parallel
        )
        print(table.to_string(index=False))
        if failed:
            raise SystemExit(f"failed runs, not in the table: {', '.join(failed)}")
    elif a.cmd == "validate":
        from .validity import validate

        for name, table in validate(a.runs, s, a.out).items():
            print(f"\n{name}\n{table.to_string(index=False)}")
    elif a.cmd == "network":
        from .speeds import build

        out = a.out or s["calibration"].get("network")
        if not out:
            raise SystemExit("calibration.network is empty: give --out")
        source = s.path(a.source or s["network_speeds"]["source"])
        if not source.is_file():
            raise SystemExit(
                f"{source} does not exist. Make it with: wroclaw-calib network-fix"
            )
        print(build(s, source, s.path(out)).round(3).to_string(index=False))
    elif a.cmd == "network-fix":
        from .netfix import build as build_fix

        info = build_fix(
            s,
            s.path(a.osm),
            s.path(a.source),
            s.path(a.out) if a.out else None,
            s.path(a.osm_out) if a.osm_out else None,
            capacities=a.capacity_rule,
        )
        print(json.dumps(info, indent=2))
    elif a.cmd == "volumes":
        from pathlib import Path

        from .volumes import compare

        for name, table in compare(a.runs, s).items():
            print(f"\n{name}\n{table.round(3).to_string(index=False)}")
            if a.out:
                Path(a.out).mkdir(parents=True, exist_ok=True)
                table.to_csv(Path(a.out) / f"{name}.csv", index=False)
    elif a.cmd == "background":
        import sys

        from .background import build as build_background

        info = build_background(
            s,
            a.run_dir,
            a.out,
            progress=lambda m: print(m, file=sys.stderr),
        )
        print(json.dumps(info, indent=2))
    elif a.cmd == "ring2":
        from .sumo_export import build_ring

        print(json.dumps(build_ring(s, a.out), indent=2))
    elif a.cmd == "sumo-export":
        import sys

        from .sumo_export import build as build_export

        info = build_export(
            s,
            a.run_dir,
            a.out,
            a.boundary,
            a.sample,
            progress=lambda m: print(m, file=sys.stderr),
        )
        print(json.dumps(info, indent=2))
    elif a.cmd == "study":
        trajectory = s.path(s["calibration"]["workdir"]) / "trajectory.csv"
        if s["calibration"]["method"] == "step_rule":
            print(trajectory.read_text(), end="")
            return
        import optuna
        from matsim.calibration import study_as_df

        c = s["calibration"]["matsim_tools"]
        db = s.path(c["workdir"]) / f"{c['study_name']}.db"
        study = optuna.load_study(study_name=c["study_name"], storage=f"sqlite:///{db}")
        import pandas as pd
        from matsim.calibration.utils import completed_trials

        # study_as_df holds shares, steps and rates (user attrs) but not the constants (trial params)
        df = study_as_df(study)
        asc = pd.DataFrame([t.params for t in completed_trials(study)])
        shares = df[[k for k in df.columns if k.endswith("_share")]]
        print(pd.concat([df[["trial"]], asc, shares], axis=1).to_string(index=False))


def target_path(s):
    return s.path(s["targets"]["dir"]) / "targets" / "mode_share.csv"


if __name__ == "__main__":
    main()
