"""Car volumes per area and hour against the KBR counts, over runs that differ only by seed: `wroclaw-calib volumes`."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import background, counts
from .runreport import sample_size


def hour_table(runs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """area, hour, counted, mean simulated, ratio, and the spread of the ratio between runs.

    `runs`: per run the `hours` table of counts.compare. Directions without a link are left out.
    """
    per = []
    for name, h in runs.items():
        g = h.dropna(subset=["simulated"]).groupby(["area", "hour"])
        t = g[["counted", "simulated"]].sum().reset_index()
        per.append(t.assign(run=name, ratio=t.simulated / t.counted))
    d = pd.concat(per).groupby(["area", "hour"])
    out = d.agg(
        counted=("counted", "first"),
        simulated=("simulated", "mean"),
        lowest=("ratio", "min"),
        highest=("ratio", "max"),
    )
    out["ratio"] = out.simulated / out.counted
    out["spread"] = out.highest - out.lowest
    return out.reset_index()


def in_band(table: pd.DataFrame, band, hours) -> pd.DataFrame:
    """Per area: number of hours with the ratio in the band, the ratio over all these hours, the largest spread."""
    d = table[table.hour.isin(hours)]
    inside = d.ratio.between(*band)
    g = d.assign(inside=inside).groupby("area")
    out = g.agg(
        hours=("hour", "size"),
        hours_in_band=("inside", "sum"),
        counted=("counted", "sum"),
        simulated=("simulated", "sum"),
        largest_spread=("spread", "max"),
    )
    out["ratio"] = out.simulated / out.counted
    return out.reset_index()


def geh_share(hours: pd.DataFrame, which, limit: float = 5.0) -> pd.Series:
    """Share of directions and hours with GEH below the limit, per area."""
    h = hours[hours.hour.isin(which)].dropna(subset=["simulated"])
    ok = pd.Series(background.geh(h.simulated, h.counted) < limit, index=h.index)
    return ok.groupby(h.area).mean()


def compare(run_dirs: list, s) -> dict[str, pd.DataFrame]:
    c = s["volumes"]
    which = range(c["hours"][0], c["hours"][1] + 1)
    targets = pd.read_csv(s.path(s["targets"]["dir"]) / "targets" / "counts.csv")
    tables, geh, groups = {}, [], []
    for run in run_dirs:
        run = Path(run)
        links, by_group = background.read_run(run, s)
        scale = 1 / sample_size(run)
        total = background.counted_by_matsim(run, links)
        if total is None:
            total = sum(by_group.values())
        directions, tables[str(run)] = counts.compare(targets, links, total, scale, counts.reviewed(s))  # fmt: skip
        geh.append(geh_share(tables[str(run)], which))
        d = directions.dropna(subset=["link"])
        at = pd.Series(np.arange(len(links)), index=links.link)[d.link].to_numpy()
        for g, v in by_group.items():
            t = pd.DataFrame(v[at] * scale, columns=range(24)).groupby(d.area.to_numpy()).sum()  # fmt: skip
            groups.append(t.stack().rename_axis(["area", "hour"]).rename(g))
    hourly = hour_table(tables)
    areas = in_band(hourly, s["report"]["ratio_band"], which)
    areas["geh_below_5"] = areas.area.map(pd.concat(geh, axis=1).mean(axis=1))
    parts = pd.concat(groups, axis=1).T.groupby(level=0).mean().T
    return {
        "areas": areas,
        "hours": hourly.merge(parts.reset_index(), on=["area", "hour"]),
    }
