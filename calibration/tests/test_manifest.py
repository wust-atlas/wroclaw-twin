import hashlib
import json
import subprocess

from wroclaw_calib import manifest


def test_sha256_matches_hashlib(tmp_path):
    p = tmp_path / "a.bin"
    p.write_bytes(b"x" * 300_000)
    assert manifest.sha256(p) == hashlib.sha256(b"x" * 300_000).hexdigest()
    assert manifest.sha256(tmp_path / "missing") is None


def test_git_info_reports_dirty(tmp_path):
    def run(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)

    run("init", "-q")
    run(
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    info = manifest.git_info(tmp_path)
    assert len(info["commit"]) == 40 and info["dirty"] is False
    (tmp_path / "f").write_text("y")
    assert manifest.git_info(tmp_path)["dirty"] is True


def test_targets_manifest_records_sources_and_mapping(tmp_path):
    src = tmp_path / "src.xlsx"
    src.write_bytes(b"data")
    m = manifest.targets_manifest(
        {"microdata": src}, {"pieszo": "walk"}, "targets_v1", tmp_path
    )
    assert m["sources"]["microdata"]["sha256"] == hashlib.sha256(b"data").hexdigest()
    assert m["sources"]["microdata"]["file"] == "src.xlsx"
    assert m["mode_mapping"] == {"pieszo": "walk"}
    assert m["targets_version"] == "targets_v1"
    assert "package_version" in m and "git" in m
    json.dumps(m)
