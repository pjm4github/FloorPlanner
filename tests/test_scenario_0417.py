"""0417 (phase 3a) -- the scenario file: round-trip, the OGC skeleton, and the
plan-match. Pure I/O to a tmp path; no plan or Qt needed.
"""
import datetime as dt
import json

import pytest

from floorplanner import scenario as sc

pytestmark = pytest.mark.io

_SNAP_A = {"format": "floorplanner-design", "version": 6, "walls": [1, 2, 3]}
_SNAP_B = {"format": "floorplanner-design", "version": 6, "walls": [1, 2]}


def test_to_doc_is_an_ogc_moving_feature_skeleton():
    doc = sc.Scenario(date=dt.date(2026, 6, 21), time_min=15 * 60,
                      utc_offset_hours=-6.0).to_doc()
    assert doc["type"] == "MovingFeatureCollection"
    assert doc["features"] == []                 # the avatar's features land here (0415)
    fp = doc["floorplanner"]
    assert fp["format"] == "floorplanner-scenario" and fp["version"] == 1
    assert fp["sun"] == {"date": "2026-06-21", "time": "15:00",
                         "utc_offset_hours": -6.0}


def test_round_trips_and_resaves_byte_identical(tmp_path):
    s = sc.Scenario(date=dt.date(2026, 3, 20), time_min=9 * 60 + 30,
                    utc_offset_hours=1.0)
    p1 = tmp_path / "study.scenario.json"
    sc.save(s, p1, snapshot=_SNAP_A)
    loaded = sc.load(p1)
    assert loaded.date == s.date and loaded.time_min == s.time_min
    assert loaded.utc_offset_hours == 1.0
    assert loaded.plan_sha256 == sc.plan_hash(_SNAP_A)
    # R8: save, open, save -> the same bytes
    p2 = tmp_path / "again.scenario.json"
    sc.save(loaded, p2)
    assert p1.read_bytes() == p2.read_bytes()


def test_time_is_parsed_and_formatted_on_the_hour_boundary(tmp_path):
    s = sc.Scenario(time_min=0)
    assert s.to_doc()["floorplanner"]["sun"]["time"] == "00:00"
    s2 = sc.Scenario(time_min=23 * 60 + 59)
    assert s2.to_doc()["floorplanner"]["sun"]["time"] == "23:59"


def test_local_datetime_reflects_date_and_minutes():
    s = sc.Scenario(date=dt.date(2026, 12, 21), time_min=13 * 60 + 45)
    assert s.local_datetime() == dt.datetime(2026, 12, 21, 13, 45)


def test_plan_match(tmp_path):
    p = tmp_path / "s.json"
    sc.save(sc.Scenario(), p, snapshot=_SNAP_A)
    loaded = sc.load(p)
    assert loaded.matches_plan(_SNAP_A)
    assert not loaded.matches_plan(_SNAP_B)
    # a scenario never matched to a plan matches anything (fresh, not mismatched)
    assert sc.Scenario().matches_plan(_SNAP_B)


def test_load_rejects_a_non_scenario_file(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"type": "FeatureCollection"}), encoding="utf-8")
    with pytest.raises(ValueError, match="not a floorplanner-scenario"):
        sc.load(p)
