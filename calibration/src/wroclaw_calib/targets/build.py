"""Build the KBR 2024 target set (targets_v1) and its manifest."""

from __future__ import annotations

import json

from .. import manifest
from ..settings import Settings
from . import counts, microdata


def build_all(s: Settings, which: tuple[str, ...] = ("mode_share", "counts")) -> dict:
    t = s["targets"]
    out = s.path(t["dir"])
    src = {k: s.path(v) for k, v in t["sources"].items()}
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    if "mode_share" in which:
        summary["mode_share"] = microdata.build(src["microdata"], out, s)
    if "counts" in which:
        summary["counts"] = counts.build(src["counts"], out, s)
    m = manifest.targets_manifest(src, s["mode_mapping"], t["version"], s.repo_root)
    m["car_passenger_st1"] = s["car_passenger_st1"]
    m["population"] = s["population"]
    m["min_cell_trips"] = t["min_cell_trips"]
    # with --only, keep what the manifest says about the other target set
    path = out / "targets" / "manifest.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    m["summary"] = {**old.get("summary", {}), **summary}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2, ensure_ascii=False)
    return summary
