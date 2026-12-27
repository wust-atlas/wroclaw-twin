import json

import pandas as pd
import pytest
import yaml
from pyproj import Transformer

from wroclaw_calib import simwrapper, traffic


def panels(f):
    return [p for row in yaml.safe_load(f.read_text())["layout"].values() for p in row]


def files_of(panel):
    if "dataset" in panel:
        yield panel["dataset"]
    if "shapes" in panel:
        yield panel["shapes"]["file"]
    for d in (panel.get("datasets") or {}).values():
        yield d["file"] if isinstance(d, dict) else d


def test_dashboards_name_only_files_and_columns_that_exist(report, tmp_path):
    out = tmp_path / "out"
    files = simwrapper.write(report(), out)
    titles = [yaml.safe_load(f.read_text())["header"]["title"] for f in files]
    assert titles == [
        "Werdykt",
        "Udziały",
        "Godziny",
        "Punkty pomiarowe",
        "Odległości i czasy",
        "Popyt dla SUMO",
        "Mapa",
    ]
    for f in files:
        doc = yaml.safe_load(f.read_text())
        for tab in doc.get("subtabs", []):
            assert set(tab["rows"]) <= set(doc["layout"])
        for p in panels(f):
            for name in files_of(p):
                assert (out / name).is_file(), (f.name, name)
            for t in p.get("traces", []):
                for axis in ("x", "y"):
                    key, col = t[axis][1:].split(".", 1)
                    assert col in pd.read_csv(out / p["datasets"][key]).columns, (
                        f.name,
                        t,
                    )
            for d in p.get("display", {}).values():
                assert (
                    d["columnName"]
                    in pd.read_csv(out / p["datasets"]["v"]["file"]).columns
                )
                if (
                    "colorRamp" in d
                ):  # SimWrapper wants a string, and one colour more than limits
                    limits = d["colorRamp"]["breakpoints"].split(",")
                    assert (
                        len(d["fixedColors"])
                        == d["colorRamp"]["steps"]
                        == len(limits) + 1
                    )


def test_tables_have_no_empty_cells(report, tmp_path):
    out = tmp_path / "out"
    for f in simwrapper.write(report(), out):
        for p in panels(f):
            if p["type"] == "csv":
                assert pd.read_csv(out / p["dataset"]).notna().all().all(), p["title"]


def test_a_new_report_replaces_the_old_one_and_nothing_else(run, report):
    rep = report()
    before = {p.name for p in run.iterdir()}
    n = len(simwrapper.write(rep, run))
    (run / "dashboard-calib-9.yaml").write_text("old")
    assert len(simwrapper.write(rep, run)) == n
    assert not (run / "dashboard-calib-9.yaml").exists()
    assert before <= {p.name for p in run.iterdir()}


def test_a_small_sample_is_flagged(report, tmp_path):
    def text(sample):
        files = simwrapper.write(report(sample=sample), tmp_path)
        return files[0].read_text(encoding="utf-8")

    assert "Mała próba" in text(0.01) and "Mała próba" not in text(0.1)


def test_point_map_uses_the_metric_coordinates(report, tmp_path):
    """lon and lat in counts.csv are rounded to about 1 km."""
    simwrapper.write(report(), tmp_path)
    f = json.loads(
        (tmp_path / simwrapper.DATA / "counts" / "points.geojson").read_text()
    )
    lon, lat = f["features"][0]["geometry"]["coordinates"]
    back = Transformer.from_crs(4326, 2180, always_xy=True).transform(lon, lat)
    assert back == pytest.approx((360003.0, 361500.0), abs=0.2)


def test_every_map_has_a_view_of_its_own(report, tmp_path):
    """SimWrapper 4.9 leaves a map blank when plots share its view."""
    maps = 0
    for f in simwrapper.write(report(), tmp_path):
        doc = yaml.safe_load(f.read_text())
        views = [t["rows"] for t in doc.get("subtabs", [])] or [list(doc["layout"])]
        assert sorted(sum(views, [])) == sorted(doc["layout"])
        for rows in views:
            types = [p["type"] for r in rows for p in doc["layout"][r]]
            maps += types.count("map")
            assert "map" not in types or not {"plotly", "csv"} & set(types), f.name
    assert maps == 7


def test_hexagon_size_is_read_back_from_count_and_density():
    h = traffic.hexagons(pd.Series([0.0, 5000.0]), pd.Series([0.0, 0.0]), 10, 500)
    assert simwrapper._hex_size(h) == pytest.approx(500)


def test_without_counts_there_is_no_count_tab(targets, report, tmp_path):
    (targets.parent / "counts.csv").unlink()
    assert len(simwrapper.write(report(), tmp_path)) == 6
