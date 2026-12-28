"""Background cars: a separate car demand for what is missing at the road counts. So far only what a finished run tells."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import scorer, traffic

NAME = "background"
TYPES = ("inside", "in", "out", "through")


# ---------------------------------------------------------------- inputs


def _linkstats(run_dir: Path) -> Path | None:
    files = Path(run_dir).glob("ITERS/it.*/*linkstats.txt.gz")
    return max(files, key=lambda p: int(p.parent.name[3:]), default=None)


def counted_by_matsim(run_dir: Path, links: pd.DataFrame) -> np.ndarray | None:
    """links x 24: cars of the sample as MATSim counted them, if the run wrote linkstats.

    The volumes rebuilt from routes put a car that queues into the wrong hour now and then.
    """
    path = _linkstats(run_dir)
    if path is None:
        return None
    cols = ["LINK"] + [f"HRS{h}-{h + 1}avg" for h in range(24)]
    d = pd.read_csv(path, sep="\t", usecols=cols, dtype={"LINK": str})
    return d.set_index("LINK").reindex(links.link)[cols[1:]].fillna(0).to_numpy(float)


# ---------------------------------------------------------------- fit


def geh(model, count):
    m, c = np.asarray(model, float), np.asarray(count, float)
    return np.sqrt(2 * (m - c) ** 2 / np.maximum(m + c, 1))


def share_change(table: pd.DataFrame) -> float:
    """Largest change of a type's share of the trips from one hour to the next. `table`: hour x type."""
    return table.div(table.sum(axis=1), axis=0).diff().abs().max().max()


def mix_by_hour(
    legs: pd.DataFrame, persons: pd.DataFrame, scale: float
) -> pd.DataFrame | None:
    """hour x type: departures of the background cars of a run, full population. None if it has none."""
    if "backgroundType" not in persons:
        return None
    mine = legs[legs.group == NAME]
    if mine.empty:
        return None
    kind = persons.assign(person=persons.person.astype(str)).set_index("person").backgroundType  # fmt: skip
    hour = (mine.dep_s // 3600).astype(int) % 24
    t = pd.crosstab(hour, mine.person.map(kind)) * scale
    return t.reindex(index=range(24), columns=list(TYPES), fill_value=0).rename_axis("hour")  # fmt: skip


# ---------------------------------------------------------------- command


def read_run(run_dir: Path, s) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """(links, cars of the sample per link and hour for each subpopulation) of one run."""
    persons = pd.read_csv(
        scorer._find(run_dir, "output_persons.csv.gz"), sep=";", low_memory=False
    )
    legs = traffic.read_car_legs(run_dir, persons, s["population"]["column"])
    routes = traffic.selected_car_routes(scorer._find(run_dir, "output_plans.xml.gz"))
    links = traffic.read_links(run_dir)
    return links, {
        g: traffic.hourly_volumes(links, d, routes).hourly
        for g, d in legs.groupby("group")
    }
