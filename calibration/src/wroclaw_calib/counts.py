"""Road counts of KBR 2024 against one run: count points matched to links, cars per hour compared.

A count direction is matched to the link that lies close to the point and heads the same way. Doubtful
matches are flagged and kept. Matches that somebody has checked can be given in a file, see `read_matches`. Only passenger cars (category d) are
compared, over the hours in which the point was counted.
"""

from __future__ import annotations

import math

from pathlib import Path

import numpy as np
import pandas as pd

BEARING = {
    "N": 0,
    "NE": 45,
    "E": 90,
    "SE": 135,
    "S": 180,
    "SW": 225,
    "W": 270,
    "NW": 315,
}
MAX_DIST_M = 40.0
MAX_ANGLE_DEG = 60.0
# A match is doubtful beyond these, or when a link this much further away carries a very different volume.
DOUBT_DIST_M = 20.0
DOUBT_ANGLE_DEG = 35.0
RIVAL_M = 10.0
RIVAL_RATIO = 2.0
KEY = ["point_id", "src", "dst"]


def _distance(links: pd.DataFrame, x: float, y: float) -> np.ndarray:
    """Distance (m) from a point to every link, as straight segments."""
    x0, y0 = links.x0.to_numpy(), links.y0.to_numpy()
    dx, dy = links.x1.to_numpy() - x0, links.y1.to_numpy() - y0
    len2 = np.maximum(dx * dx + dy * dy, 1e-9)
    t = np.clip(((x - x0) * dx + (y - y0) * dy) / len2, 0, 1)
    return np.hypot(x0 + t * dx - x, y0 + t * dy - y)


def read_matches(path: Path | None) -> dict[tuple, str]:
    """Reviewed matches, (point, src, dst) -> link id; empty without a file. CSV: point_id, src, dst, link, evidence."""
    if path is None or not Path(path).exists():
        return {}
    d = pd.read_csv(path, dtype=str)
    if d.isna().to_numpy().any():
        raise ValueError(f"{path}: every match needs a link and evidence")
    if d.duplicated(KEY).any():
        raise ValueError(f"{path}: a direction stands twice")
    return dict(zip(d[KEY].itertuples(index=False, name=None), d.link))


def reviewed(s) -> dict[tuple, str]:
    p = s["targets"]["counts"].get("matches")
    return read_matches(s.path(p) if p else None)


def match_points(
    points: pd.DataFrame, links: pd.DataFrame, matches: dict | None = None
) -> pd.DataFrame:
    """One row per point and direction: row number of the link (-1: none), distance, angle, doubt."""
    heading = np.degrees(
        np.arctan2(links.x1 - links.x0, links.y1 - links.y0)
    ).to_numpy()
    volume = links.vol_car.to_numpy(float)
    rows = []
    for p in points.itertuples():
        none = dict(
            link_row=-1, dist_m=math.nan, angle_deg=math.nan, doubt="brak odcinka"
        )
        if p.dst not in BEARING or math.isnan(p.x2180):
            rows.append(none)
            continue
        dist = _distance(links, p.x2180, p.y2180)
        angle = np.abs((heading - BEARING[p.dst] + 180) % 360 - 180)
        link = (matches or {}).get((p.point_id, p.src, p.dst))
        if link is not None:
            i = np.flatnonzero(links.link == link)
            if not len(i):
                raise ValueError(f"reviewed count match: link {link} is not in the network")  # fmt: skip
            rows.append(dict(link_row=i[0], dist_m=dist[i[0]], angle_deg=angle[i[0]], doubt=""))  # fmt: skip
            continue
        near = np.flatnonzero((dist <= MAX_DIST_M) & (angle <= MAX_ANGLE_DEG))
        if not len(near):
            rows.append(none)
            continue
        # 3 degrees weigh as much as 1 m, so a side street at the point does not beat the counted road
        near = near[np.argsort(dist[near] + angle[near] / 3)]
        i, doubt = near[0], []
        if dist[i] > DOUBT_DIST_M:
            doubt.append("daleko")
        if angle[i] > DOUBT_ANGLE_DEG:
            doubt.append("inny kierunek")
        rivals = near[1:][dist[near[1:]] <= dist[i] + RIVAL_M]
        lo, hi = (
            np.minimum(volume[rivals], volume[i]),
            np.maximum(volume[rivals], volume[i]),
        )
        if (hi > RIVAL_RATIO * np.maximum(lo, 1)).any():
            doubt.append("inny odcinek obok")
        rows.append(
            dict(link_row=i, dist_m=dist[i], angle_deg=angle[i], doubt=", ".join(doubt))
        )
    return pd.concat([points.reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def compare(
    targets: pd.DataFrame,
    links: pd.DataFrame,
    hourly: np.ndarray,
    scale: float,
    matches: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(directions, hours): cars counted and simulated per direction, and per direction and hour.

    `simulated` is empty for a direction without a link.
    """
    points = targets.drop_duplicates(KEY)[
        [*KEY, "area", "x2180", "y2180", "lon", "lat"]
    ]
    m = match_points(points, links, matches)
    row = m.link_row.to_numpy()
    m["link"] = [links.link.iloc[i] if i >= 0 else None for i in row]
    h = targets.merge(m[[*KEY, "link_row"]], on=KEY).rename(
        columns={"target_d": "counted"}
    )
    found = h.link_row >= 0
    h["simulated"] = np.nan
    h.loc[found, "simulated"] = (
        hourly[h.link_row[found], h.hour[found].astype(int)] * scale
    )
    h = h[[*KEY, "area", "hour", "counted", "simulated"]]
    day = h.groupby(KEY).agg(
        hours=("hour", "nunique"),
        counted=("counted", "sum"),
        simulated=("simulated", lambda v: v.sum(min_count=1)),
    )
    m = m.drop(columns="link_row").merge(day.reset_index(), on=KEY)
    m["ratio"] = m.simulated / m.counted.where(m.counted > 0)
    return m, h


def by_area(directions: pd.DataFrame) -> pd.DataFrame:
    """Total volumes per area over the matched directions, and the correlation between directions."""
    rows = []
    for area, d in directions.groupby("area"):
        ok = d.dropna(subset=["simulated"])
        counted = ok.counted.sum()
        rows.append(
            {
                "area": area,
                "points": d.point_id.nunique(),
                "directions": len(d),
                "matched": len(ok),
                "doubtful": int((ok.doubt != "").sum()),
                "counted": counted,
                "simulated": ok.simulated.sum(),
                "ratio": ok.simulated.sum() / counted if counted else math.nan,
                "corr": ok.counted.corr(ok.simulated) if len(ok) > 2 else math.nan,
            }
        )
    return pd.DataFrame(rows)
