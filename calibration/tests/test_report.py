import pandas as pd

from conftest import write_run
from wroclaw_calib import report

S = {
    "population": {"name": "residents", "column": "subpopulation", "value": "person"},
    "modes": ["walk", "car", "pt", "bike", "ride"],
}


def test_baseline_table(tmp_path):
    tp = tmp_path / "t.csv"
    pd.DataFrame(
        {
            "population": "residents",
            "mode_group": S["modes"],
            "share": [0.4, 0.2, 0.2, 0.1, 0.1],
            "n_trips_unweighted": 10,
            "source": "s",
            "definition": "d",
        }
    ).to_csv(tp, index=False)
    runs = {"A": write_run(tmp_path / "a"), "B": write_run(tmp_path / "b")}
    out = tmp_path / "baseline.md"
    report.baseline(runs, S, tp, out)
    md = out.read_text()
    assert "| target |" in md and "| A |" in md and "| B |" in md
    assert "42.86" in md  # walk share 3/7 in percent
    assert "+2.86" in md  # walk difference in pp
    assert "iteration 3" in md
