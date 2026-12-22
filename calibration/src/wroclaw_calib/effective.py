"""Effective scoring values from output_config.xml (what MATSim actually used)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path


def _params(el) -> dict[str, str]:
    return {p.get("name"): p.get("value") for p in el.findall("param")}


def scoring_values(output_config: Path) -> dict[str, str]:
    """Flat {key: value} of the scoring module: global params, scoringParameters and modeParams.

    activityParams are left out (they are not touched by calibration).
    """
    sc = ET.parse(output_config).getroot().find("module[@name='scoring']")
    if sc is None:
        raise ValueError(f"no scoring module in {output_config}")
    out = {f"scoring.{k}": v for k, v in _params(sc).items()}
    for sp in sc.findall("parameterset[@type='scoringParameters']"):
        p = _params(sp)
        key = f"scoringParameters[{p.get('subpopulation', 'null')}]"
        out.update({f"{key}.{k}": v for k, v in p.items() if k != "subpopulation"})
        for mp in sp.findall("parameterset[@type='modeParams']"):
            m = _params(mp)
            out.update(
                {
                    f"{key}.modeParams[{m['mode']}].{k}": v
                    for k, v in m.items()
                    if k != "mode"
                }
            )
    return out


def _same(a: str | None, b: str | None) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def compare(a: Path, b: Path) -> dict[str, tuple[str | None, str | None]]:
    """Keys whose effective values differ between two output configs."""
    va, vb = scoring_values(a), scoring_values(b)
    return {
        k: (va.get(k), vb.get(k))
        for k in sorted(va.keys() | vb.keys())
        if not _same(va.get(k), vb.get(k))
    }
