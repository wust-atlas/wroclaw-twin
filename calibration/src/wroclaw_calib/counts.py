"""Counts metrics: stub for v0 (needs the final network to map count points to links).

Schemas (see schema.py):
- targets/counts.csv (built by targets.counts): point_id, direction, hour, target_d, split
  plus area, coordinates (EPSG:4326 and EPSG:2180), src/dst codes, target_e, n_dates,
  min/max, gateway flag and VISUM_LinkNo (informational). target_d is vehicles of
  category d per hour, mean over valid Tue-Thu dates.
- metrics/counts.csv: point_id, link_id, hour, simulated, scale
  simulated = vehicles on link_id in that hour from the final iteration's events or
  linkstats; scale = 1 / sample size (e.g. 100 for the 1% sample).

Planned loss: per point, direction and hour, simulated * scale against target_d on the
`calibration` split; the `validation` split (Ring 3) is never used for fitting.
"""

from __future__ import annotations

from pathlib import Path


def map_points_to_links(count_targets: Path, network: Path) -> Path:
    """Assign each (point_id, direction) to a MATSim link id. Not implemented in v0."""
    raise NotImplementedError(
        "count point to link mapping needs the final network (out of scope for v0)"
    )


def count_metrics(run_dir: Path, point_links: Path, scale: float) -> Path:
    """Write <run_dir>/calib/metrics_counts.csv in the COUNT_METRIC schema. Not implemented in v0."""
    raise NotImplementedError("counts metrics are out of scope for v0")
