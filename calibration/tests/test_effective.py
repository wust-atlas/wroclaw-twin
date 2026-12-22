from wroclaw_calib import effective

XML = """<?xml version="1.0" ?>
<config><module name="scoring">
  <param name="learningRate" value="1.0" />
  <parameterset type="scoringParameters">
    <param name="marginalUtilityOfMoney" value="{money}" />
    <param name="performing" value="6.0" />
    <param name="subpopulation" value="null" />
    <parameterset type="activityParams"><param name="activityType" value="home" /></parameterset>
    <parameterset type="modeParams">
      <param name="constant" value="{const}" /><param name="marginalUtilityOfTraveling_util_hr" value="0.0" />
      <param name="mode" value="car" /><param name="monetaryDistanceRate" value="-1.49E-4" />
    </parameterset>
  </parameterset>
</module></config>"""


def write(tmp_path, name, **kw):
    p = tmp_path / name
    p.write_text(XML.format(**{"money": "1.0", "const": "-0.73", **kw}))
    return p


def test_scoring_values_flattens_sets(tmp_path):
    v = effective.scoring_values(write(tmp_path, "a.xml"))
    assert v["scoring.learningRate"] == "1.0"
    assert v["scoringParameters[null].marginalUtilityOfMoney"] == "1.0"
    assert (
        v["scoringParameters[null].modeParams[car].monetaryDistanceRate"] == "-1.49E-4"
    )
    assert not any("activityParams" in k for k in v)


def test_compare_reports_only_differences(tmp_path):
    a, b = write(tmp_path, "a.xml"), write(tmp_path, "b.xml", money="0.397322")
    assert effective.compare(a, a) == {}
    d = effective.compare(a, b)
    assert d == {"scoringParameters[null].marginalUtilityOfMoney": ("1.0", "0.397322")}


def test_compare_numeric_equality_ignores_formatting(tmp_path):
    assert (
        effective.compare(
            write(tmp_path, "a.xml", const="-0.73"),
            write(tmp_path, "b.xml", const="-0.730"),
        )
        == {}
    )
