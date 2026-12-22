"""Provenance manifests: which inputs, code and environment produced a target set or a trial."""

from __future__ import annotations

import datetime as dt
import hashlib
import subprocess
from pathlib import Path

from . import __version__


def sha256(path: Path) -> str | None:
    path = Path(path)
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_info(repo: Path) -> dict:
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()

    try:
        return {
            "commit": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain")),
        }
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {"commit": None, "dirty": None}


def file_entry(path: Path, base: Path | None = None) -> dict:
    """Name, path (relative to `base` when inside it) and SHA-256 of a file."""
    path = Path(path).resolve()
    shown = path
    if base is not None and path.is_relative_to(Path(base).resolve()):
        shown = path.relative_to(Path(base).resolve())
    return {"file": path.name, "path": str(shown), "sha256": sha256(path)}


def jar_entry(jar: Path, base: Path | None = None) -> dict:
    """The jar plus a digest of the libraries next to it: the jar alone holds only the scenario class."""
    libs = sorted((Path(jar).parent / "lib").glob("*.jar"))
    h = hashlib.sha256()
    for p in libs:
        h.update(f"{p.name}:{p.stat().st_size}\n".encode())
    return {
        **file_entry(jar, base),
        "libs": {"count": len(libs), "names_sizes_sha256": h.hexdigest()},
    }


def package_sha256() -> str:
    """Digest of this package's source files: says which code ran even when the checkout was dirty."""
    root = Path(__file__).parent
    h = hashlib.sha256()
    for p in sorted(root.rglob("*.py")):
        h.update(f"{p.relative_to(root)}:{sha256(p)}\n".encode())
    return h.hexdigest()


def config_inputs(config: Path, base: Path | None = None) -> dict:
    """Input files named in a config XML, with their hashes."""
    found = {
        "plans": _config_param(config, "plans", "inputPlansFile"),
        "network": _config_param(config, "network", "inputNetworkFile"),
        "households": _config_param(config, "households", "inputFile"),
    }
    folder = Path(config).resolve().parent
    return {k: file_entry(_resolve(v, folder), base) for k, v in found.items() if v}


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def targets_manifest(
    sources: dict[str, Path], mode_mapping: dict, version: str, repo: Path
) -> dict:
    return {
        "targets_version": version,
        "created": now(),
        "package_version": __version__,
        "git": git_info(repo),
        "sources": {k: file_entry(p, repo) for k, p in sources.items()},
        "mode_mapping": dict(mode_mapping),
    }


def _config_param(cfg: Path, module: str, name: str) -> str | None:
    import xml.etree.ElementTree as ET

    root = ET.parse(cfg).getroot()
    for m in root.findall("module"):
        if m.get("name") == module:
            for p in m.findall("param"):
                if p.get("name") == name:
                    return p.get("value")
    return None


def _resolve(value: str | None, base: Path) -> Path | None:
    """MATSim resolves relative input paths against the directory of the config file."""
    if value is None:
        return None
    p = Path(value)
    return (p if p.is_absolute() else base / p).resolve()


def detect_java_version() -> str | None:
    try:
        r = subprocess.run(
            ["java", "-version"], capture_output=True, text=True, check=True
        )
        return (r.stderr or r.stdout).splitlines()[0]
    except (subprocess.CalledProcessError, FileNotFoundError, IndexError):
        return None


def trial_manifest(
    run_dir: Path,
    params_path: Path,
    template_config: Path,
    jar: Path,
    targets_manifest_path: Path,
    repo: Path,
    java_version: str | None = None,
) -> dict:
    """Inputs one calibration trial actually used, read from its output_config.xml.

    Plans and network are the effective values (a chained run points at the previous
    run's output plans); relative paths are resolved against the template config's folder.
    """
    import json

    import yaml

    run_dir, template_config = Path(run_dir), Path(template_config)
    cfgs = sorted(run_dir.glob("*output_config.xml"))
    if len(cfgs) != 1:
        raise FileNotFoundError(
            f"expected one output_config.xml in {run_dir}, found {len(cfgs)}"
        )
    out_cfg = cfgs[0]
    base = template_config.resolve().parent
    plans = _resolve(_config_param(out_cfg, "plans", "inputPlansFile"), base)
    template_plans = _resolve(
        _config_param(template_config, "plans", "inputPlansFile"), base
    )
    network = _resolve(_config_param(out_cfg, "network", "inputNetworkFile"), base)
    with open(targets_manifest_path, encoding="utf-8") as f:
        tm = json.load(f)
    with open(params_path, encoding="utf-8") as f:
        params_content = yaml.safe_load(f)
    run_id = (
        out_cfg.name[: -len(".output_config.xml")]
        if out_cfg.name != "output_config.xml"
        else run_dir.name
    )
    return {
        "run_id": run_id,
        "created": now(),
        "package_version": __version__,
        "package_sha256": package_sha256(),
        "git": git_info(repo),
        "params": file_entry(params_path, repo),
        "params_content": params_content,
        "config_template": file_entry(template_config, repo),
        "output_config": file_entry(out_cfg, repo),
        "plans": {**file_entry(plans, repo), "chained": plans != template_plans}
        if plans
        else None,
        "network": file_entry(network, repo) if network else None,
        "seed": _config_param(out_cfg, "global", "randomSeed"),
        "jar": jar_entry(jar, repo),
        "java_version": java_version
        if java_version is not None
        else detect_java_version(),
        "targets": {
            "targets_version": tm.get("targets_version"),
            "manifest": file_entry(targets_manifest_path, repo),
        },
    }
