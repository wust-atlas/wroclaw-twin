"""Load configs/calibration.yaml and resolve its paths."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT = Path(__file__).resolve().parents[2] / "configs" / "calibration.yaml"


class Settings(dict):
    """The calibration YAML as a dict, plus path resolution against repo_root."""

    def __init__(self, data: dict[str, Any], source: Path):
        super().__init__(data)
        self.source = source
        self.repo_root = (source.parent / data.get("repo_root", ".")).resolve()

    def path(self, p: str | Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else self.repo_root / p


def load(path: str | Path | None = None) -> Settings:
    path = Path(path) if path else DEFAULT
    with open(path, encoding="utf-8") as f:
        return Settings(yaml.safe_load(f), path.resolve())
