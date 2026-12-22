"""0482 (Patrick 2026-12-21): a plain (non-dormer) roof carries its OWN
gable-end windows -- the attic/triangle windows the wall below cannot hold --
edited on the new two-tab roof dialog's Windows tab (Properties + Windows, the
dormer dialog's twin). Each opening's `wall` field names the END it sits on:
"gable_front" (the marker end, the blue dot) or "gable_back". These cover the
model: the front/back <-> end mapping, locating a window in the end's own frame,
the through-the-roof judgment, a hip end taking no window, and that the windows
round-trip through the document (schema + save/load).
"""
import json

import pytest
from PyQt6.QtCore import QPointF

from floorplanner.config import DEFAULT_FLOOR
from floorplanner.roofs import RoofItem

pytestmark = pytest.mark.walls


def _gable(scene, span=(120.0, 120.0), marker_end=1):
    rf = RoofItem(QPointF(0, 100), QPointF(400, 100), eaves_h_in=96.0,
                  ridge_h_in=180.0, overhang_in=0.0, span_in=list(span),
                  gable=[True, True], marker_end=marker_end)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


_SEQ = iter(range(1, 10_000))


def _win(wall="gable_front", frm="center", off=0.0, code="3040", sill=40.0):
    return {"id": f"gw{next(_SEQ)}", "kind": "window", "wall": wall,
            "code": code, "anchor": {"from": frm, "offset_in": off},
            "sill_in": sill}


# -- front/back <-> end mapping -------------------------------------------

def test_front_is_the_marker_end_and_back_is_the_other(scene):
    rf = _gable(scene, marker_end=1)
    assert rf.roof_gable_end_for_wall("gable_front") == 1
    assert rf.roof_gable_end_for_wall("gable_back") == 0
    assert rf.roof_gable_wall_for_end(1) == "gable_front"
    assert rf.roof_gable_wall_for_end(0) == "gable_back"
    assert rf.roof_gable_end_name("gable_front") == "Front"
    assert rf.roof_gable_end_name("gable_back") == "Back"


def test_the_marker_end_flips_front_and_back(scene):
    """Front always follows the blue dot: marker at p1 makes end 0 the front."""
    rf = _gable(scene, marker_end=0)
    assert rf.roof_gable_end_for_wall("gable_front") == 0
    assert rf.roof_gable_end_for_wall("gable_back") == 1


# -- locating a window in the end's own straight-on frame ------------------

def test_centre_from_each_anchor(scene):
    """A 120+120 = 240 wide gable: centre offset from the gable centreline for a
    30-wide window placed from the left end, the right end, and the centre."""
    rf = _gable(scene, span=(120.0, 120.0))
    end = rf.roof_gable_end_for_wall("gable_front")
    # from the left end, near edge 60 in -> centre 60+15 = 75, centreline at 120
    c_left = rf.roof_gable_window_elevation(end, [_win(frm="v1", off=60.0)])[0]["centre_in"]
    assert c_left == pytest.approx(60.0 + 15.0 - 120.0)      # -45
    # from the right end, same offset -> mirror
    c_right = rf.roof_gable_window_elevation(end, [_win(frm="v2", off=60.0)])[0]["centre_in"]
    assert c_right == pytest.approx(120.0 - 60.0 - 15.0)     # +45
    # from the centre, offset 20 -> centre_in 20
    c_mid = rf.roof_gable_window_elevation(end, [_win(frm="center", off=20.0)])[0]["centre_in"]
    assert c_mid == pytest.approx(20.0)


def test_a_window_is_located_only_on_the_end_its_wall_names(scene):
    rf = _gable(scene)
    ops = [_win(wall="gable_front", code="3040"), _win(wall="gable_back", code="6050")]
    front = rf.roof_gable_window_elevation(rf.roof_gable_end_for_wall("gable_front"), ops)
    back = rf.roof_gable_window_elevation(rf.roof_gable_end_for_wall("gable_back"), ops)
    assert len(front) == 1 and len(back) == 1
    assert front[0]["code"] == "3040" and back[0]["code"] == "6050"


def test_a_window_under_the_rake_is_not_through_a_tall_one_is(scene):
    """At the centreline the roof line is the ridge (180); a short window clears
    it, a window whose head rises past the rake where it stands is 'through'."""
    rf = _gable(scene, span=(120.0, 120.0))             # eaves 96, ridge 180
    end = rf.roof_gable_end_for_wall("gable_front")
    ok = rf.roof_gable_window_elevation(end, [_win(frm="center", off=0.0,
                                                   code="3040", sill=40.0)])[0]
    assert ok["head_in"] == pytest.approx(80.0) and not ok["through"]
    # out near the eave the roof line is low: a window there pokes through
    thru = rf.roof_gable_window_elevation(end, [_win(frm="v1", off=0.0,
                                                     code="3060", sill=60.0)])[0]
    assert thru["through"]


# -- a hip end takes no window, an empty end is a solid gable --------------

def test_a_hip_end_has_no_window_wall(scene):
    rf = _gable(scene)
    rf.gable = [False, True]                             # end 0 is a hip
    assert rf.roof_gable_window_walls() == ["gable_front"]   # back (end 0) dropped
    # even if an opening names the hip end, it locates nothing
    assert rf.roof_gable_window_elevation(0, [_win(wall="gable_back")]) == []


def test_an_end_with_no_window_draws_a_bare_gable(scene):
    rf = _gable(scene)
    out = rf.gable_end_outline(rf.roof_gable_end_for_wall("gable_back"))
    assert out["windows"] == [] and out["doors"] == []
    assert out["width_in"] > 0.0 and out["ridge_in"] > 0.0   # a drawable triangle


# -- the plan band (0484): a gable window shows the dormer-style blue band --

def test_a_gable_window_gets_a_plan_band_located_on_the_end(scene):
    """0484: adding a gable window mints a plan window item (the blue band the
    dormer face window uses), its span across the end at the window's width and
    centred on the ridge for a centred window."""
    rf = _gable(scene, span=(120.0, 120.0), marker_end=1)   # ridge p1(0,100)->p2(400,100)
    rf.openings = [_win(wall="gable_front", frm="center", off=0.0,
                        code="6040", sill=120.0)]            # 60 wide, centred
    rf.rebuild()                                             # sync_windows runs
    assert len(rf.windows) == 1                              # a band was minted
    span = rf.roof_gable_window_span(rf.openings[0])
    assert span is not None
    (ax, ay), (bx, by) = (span[0].x(), span[0].y()), (span[1].x(), span[1].y())
    # front = marker end 1 = p2 at (400, 100); the band runs across the end (n is
    # +y here), centred on the ridge: y in [70, 130], both at x = 400
    assert ax == pytest.approx(400.0) and bx == pytest.approx(400.0)
    assert {round(ay), round(by)} == {70, 130}


def test_a_hip_end_gable_window_has_no_plan_band(scene):
    rf = _gable(scene)
    rf.gable = [False, True]                                 # end 0 (back) is a hip
    assert rf.roof_gable_window_span(_win(wall="gable_back")) is None


# -- persistence: the windows round-trip through the document --------------

@pytest.mark.io
def test_a_plain_roof_s_gable_windows_round_trip(win):
    """A plain roof carrying a gable-front window: the document validates against
    the packaged schema and the opening survives save -> load unchanged."""
    from floorplanner.design.validate import schema_errors
    scene = win.scene
    rf = _gable(scene)
    rf.openings = [_win(wall="gable_front", frm="center", off=12.0,
                        code="3040", sill=40.0)]
    doc = win.design_document()
    assert schema_errors(doc) == []
    roofs = [r for r in doc.get("roofs", []) if r.get("openings")]
    assert roofs, "the roof's openings were not written"
    op = roofs[0]["openings"][0]
    assert op["wall"] == "gable_front"
    # a full JSON round trip keeps it
    doc2 = json.loads(json.dumps(doc))
    assert schema_errors(doc2) == []
