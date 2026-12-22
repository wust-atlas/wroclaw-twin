"""Markdown tables of runs against the targets."""

from __future__ import annotations

from pathlib import Path

from . import scorer


def baseline(runs: dict[str, Path], s, target_path: Path, out: Path) -> None:
    """Residents-only mode shares of several runs against the mode-share target (starting error)."""
    from .schema import read_mode_share_target

    modes = list(s["modes"])
    tgt = read_mode_share_target(target_path).set_index("mode_group").share
    head = (
        "| run | "
        + " | ".join(modes)
        + " | sum abs pp | max abs pp | trips | iteration |"
    )
    rows = [
        head,
        "|" + "---|" * (len(modes) + 5),
        "| target | " + " | ".join(f"{100 * tgt[m]:.2f}" for m in modes) + " | | | | |",
    ]
    notes = []
    for label, d in runs.items():
        res = scorer.score(Path(d), s, target_path, residents_only=True)
        met = scorer.mode_share_metrics(Path(d), s, residents_only=True).set_index(
            "mode_group"
        )
        cells = [f"{100 * met.share[m]:.2f} ({res['diff_pp'][m]:+.2f})" for m in modes]
        rows.append(
            f"| {label} | "
            + " | ".join(cells)
            + f" | {res['sum_abs_pp']:.2f} | {res['max_abs_pp']:.2f} | {int(met.n_trips.sum())} | {res['iteration']} |"
        )
        inn = res["innovation"]
        notes.append(
            f"- {label} (`{d}`): iteration {res['iteration']}; innovation switched off after iteration "
            f"{inn['innovation_switch_off_iteration']} ({inn['iterations_without_innovation']} final "
            f"iteration(s) without innovation)."
        )
    text = "\n".join(
        [
            f"# Baseline: residents-only mode shares against {target_path.name}",
            "",
            f"Population: {s['population']['name']} ({s['population']['column']} == {s['population']['value']}); "
            f"trips with main_mode in {modes}. Cells: simulated share in percent (difference to target in pp).",
            "",
            *rows,
            "",
            *notes,
            "",
            "Shares are from the final iteration's output_trips (matsim.calibration.analysis). "
            "Runs with uncalibrated parameters show the starting error, not a result.",
            "",
        ]
    )
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(text)
