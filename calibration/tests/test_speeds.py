import gzip

import numpy as np
import pandas as pd
import pytest

from wroclaw_calib import speeds

NODES = {"a": (0, 0), "b": (1000, 0), "c": (2000, 0), "d": (9000, 0), "e": (10000, 0)}
LINKS = [("a", "b", 10), ("b", "c", 10), ("c", "d", 25), ("d", "e", 10)]


@pytest.fixture
def network(tmp_path):
    p = tmp_path / "net.xml.gz"
    with gzip.open(p, "wt") as f:
        for k, (x, y) in NODES.items():
            f.write(f'<node id="{k}" x="{x}" y="{y}" />\n')
        for a, b, v in LINKS:
            length = NODES[b][0] - NODES[a][0]
            f.write(
                f'<link id="{a}{b}" from="{a}" to="{b}" length="{length}" freespeed="{v}" capacity="900" />\n'
            )
    return p


def drives(section, x0, x1, speed, n=20):
    return pd.DataFrame(
        {
            "polygon": section,
            "dir": "linestring",
            "x0": x0,
            "y0": 0.0,
            "x1": x1,
            "y1": 0.0,
            "dist": abs(x1 - x0),
            "time_s": abs(x1 - x0) / speed,
        },
        index=range(n),
    )


def test_ratio_compares_the_drive_with_the_same_path(network):
    d = pd.concat([drives(1, 0, 2000, 4.0), drives(2, 9000, 10000, 12.0)])
    r = speeds.section_ratios(d, *speeds.read_network(network), min_drives=15)
    assert r.set_index("section").ratio.to_dict() == pytest.approx({1: 0.4, 2: 1.2})


def test_sections_with_few_drives_or_far_from_the_network_are_left_out(network):
    d = pd.concat([drives(1, 0, 2000, 4.0, n=5), drives(2, 5000, 6000, 5.0)])
    assert speeds.section_ratios(d, *speeds.read_network(network), 15).empty


def test_factor_is_the_median_of_the_band_and_never_above_one():
    s = pd.DataFrame(
        {
            "x": [0, 0, 0, 9000],
            "y": 0.0,
            "network_ms": 10.0,
            "ratio": [0.3, 0.5, 0.9, 1.4],
        }
    )
    assert list(speeds.factors(s, (0, 0), [2500], 20).factor) == [0.5, 1.0]
    with pytest.raises(ValueError):
        speeds.factors(s[s.x == 0], (0, 0), [2500], 20)


def test_only_slow_links_in_the_band_change(network, tmp_path):
    out = tmp_path / "new.xml.gz"
    assert speeds.write_network(network, out, (0, 0), [2500], [0.5, 1.0], 20) == 2
    _, old = speeds.read_network(network)
    _, new = speeds.read_network(out)
    assert np.allclose(new.freespeed / old.freespeed, [0.5, 0.5, 1, 1])
    assert (new.drop(columns="freespeed") == old.drop(columns="freespeed")).all().all()


def test_network_command_starts_from_the_fixed_network(monkeypatch, tmp_path):
    from wroclaw_calib import cli, settings

    s = settings.load()
    s["network_speeds"]["source"] = str(tmp_path / "fixed.xml.gz")
    monkeypatch.setattr(cli.settings, "load", lambda p: s)
    used = []
    monkeypatch.setattr(
        speeds, "build", lambda s, src, out: used.append(src) or pd.DataFrame()
    )
    with pytest.raises(SystemExit, match="network-fix"):
        cli.main(["network", "--out", str(tmp_path / "out.xml.gz")])
    assert not used

    (tmp_path / "fixed.xml.gz").touch()
    cli.main(["network", "--out", str(tmp_path / "out.xml.gz")])
    assert used == [tmp_path / "fixed.xml.gz"]
