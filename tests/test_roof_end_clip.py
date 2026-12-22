"""0483 (Patrick 2026-12-21): a plain roof's per-END clip. A manual toggle cuts
one gable end where the ridge FIRST runs into another roof, so an X-crossing of
roofs reads as a T (today a roof runs its full length and pokes past whatever it
crosses). The cut shortens the plan footprint AND the 3D twin (`RoofGeom`), is
derived on an edit and stored for self-containment, and round-trips through the
document. The Windows tab carries the toggle and previews the junction (a dashed
line for a partial cut, 'merged to RFxx' for a fully buried end). Detection is
another ROOF only; dormers clip to their host instead and are not offered it.
"""
import json

import pytest
from PyQt6.QtCore import QPointF

from floorplanner.config import DEFAULT_FLOOR
from floorplanner.design.bridge import apply_design_to_scene, design_from_scene
from floorplanner.design.validate import schema_errors
from floorplanner.roofclip import RoofGeom, footprint_polygon
from floorplanner.roofs import RoofItem

pytestmark = pytest.mark.walls


def _roof(scene, p1, p2, span=(60.0, 60.0)):
    rf = RoofItem(QPointF(*p1), QPointF(*p2), eaves_h_in=96.0, ridge_h_in=140.0,
                  overhang_in=0.0, span_in=list(span), gable=[True, True],
                  marker_end=1)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


def _cross(scene):
    """Roof A runs E-W at y=200 (x 0..600); roof B runs N-S at x=400 (its
    footprint spans x in [340, 460]). A's east end (p2, the marker/front end)
    pokes past B -- the X that should become a T."""
    a = _roof(scene, (0, 200), (600, 200))
    b = _roof(scene, (400, 0), (400, 400))
    return a, b


def _xmax(rf):
    return max(p.x() for p in footprint_polygon(rf))


# -- the cut: plan footprint ----------------------------------------------

def test_clip_shortens_the_footprint_to_the_other_roof(scene):
    a, b = _cross(scene)
    assert _xmax(a) == pytest.approx(600.0)              # unclipped: full run
    a.set_end_clip(1, True)                              # end 1 = east = front
    assert _xmax(a) == pytest.approx(340.0, abs=1.0)     # cut at B's west edge
    meet = a.clip_meet(1)
    assert meet is not None
    _cut, into, merged = meet
    assert into == b.uid and not merged                  # a partial cut (a T)


def test_un_toggling_the_clip_restores_the_full_roof(scene):
    a, _ = _cross(scene)
    a.set_end_clip(1, True)
    a.set_end_clip(1, False)
    assert _xmax(a) == pytest.approx(600.0)
    assert a.clip_meet(1) is None


def test_a_clip_with_no_other_roof_is_inert(scene):
    a = _roof(scene, (0, 200), (600, 200))
    a.set_end_clip(1, True)
    assert a.clip_meet(1) is None
    assert _xmax(a) == pytest.approx(600.0)


# -- a fully buried end ----------------------------------------------------

def test_a_fully_buried_end_reports_merged(scene):
    """A short roof sitting wholly inside a wide one: its end does not cut a T,
    it merges -- the whole end is inside, labelled 'merged to RFxx'."""
    a = _roof(scene, (350, 200), (450, 200))
    b = _roof(scene, (400, 0), (400, 400), span=(200.0, 200.0))  # x in [200,600]
    a.set_end_clip(1, True)
    meet = a.clip_meet(1)
    assert meet is not None and meet[2] is True          # merged
    prof = a.roof_clip_profile(1)
    assert prof["merged"] and prof["into"] == b.uid
    assert prof["profile"] == []                         # no dashed line, just a label


# -- the 3D twin clips identically ----------------------------------------

def test_the_3d_twin_clips_the_same_as_the_plan(scene):
    a, _b = _cross(scene)
    a.set_end_clip(1, True)
    rec = next(r for r in design_from_scene(scene).to_dict()["roofs"]
               if r.get("end_clip"))
    g = RoofGeom.from_record(rec, span_fallback=60.0)
    assert max(p.x() for p in footprint_polygon(g)) == pytest.approx(340.0, abs=1.0)


# -- persistence: the clip survives save -> load without re-deriving -------

@pytest.mark.io
def test_the_clip_survives_save_and_load(scene):
    a, _b = _cross(scene)
    a.set_end_clip(1, True)
    doc = json.loads(json.dumps(design_from_scene(scene).to_dict()))
    assert schema_errors(doc) == []
    rec = next(r for r in doc["roofs"] if r.get("end_clip"))
    assert rec["end_clip"] == [False, True]
    assert rec["end_clip_at"][1] is not None             # the derived cut is stored
    apply_design_to_scene(scene, doc, report={})
    a2 = next(it for it in scene.items() if isinstance(it, RoofItem)
              and abs(it.p1.y() - it.p2.y()) < 1e-6)      # the horizontal roof
    assert a2.end_clip == [False, True]
    assert _xmax(a2) == pytest.approx(340.0, abs=1.0)     # restored from the record


# -- the purple gable-end knob is hidden on a clipped end (0485) -----------

@pytest.mark.gui
def test_the_gable_end_knob_is_purple_and_hidden_when_clipped(scene):
    from PyQt6.QtGui import QColor
    a, _b = _cross(scene)
    a.setSelected(True)

    def grip(kind):
        return next(g for g in a.grips if g.kind == kind)

    purple = QColor(147, 51, 234)
    assert grip("end_0")._COLORS["end_0"] == purple     # the gable-end knob
    assert grip("end_1")._COLORS["end_1"] == purple
    assert grip("end_0").isVisible() and grip("end_1").isVisible()
    a.set_end_clip(1, True)                              # clip the front (end 1)
    assert grip("end_0").isVisible()                    # the unclipped end keeps it
    assert not grip("end_1").isVisible()                # the clipped end's knob hides
    a.set_end_clip(1, False)
    assert grip("end_1").isVisible()                    # back when un-clipped


# -- the Windows tab carries the toggle and previews the junction ----------

@pytest.mark.gui
def test_the_windows_tab_offers_a_clip_toggle_that_previews(scene):
    from floorplanner.dialogs import RoofEndOnDialog
    a, b = _cross(scene)
    dlg = RoofEndOnDialog(a, parent=None)
    try:
        panel = dlg.win_panel
        assert panel is not None
        assert set(panel.chk_clip) == {"gable_front", "gable_back"}
        front_end = a.roof_gable_end_for_wall("gable_front")
        panel._on_clip_toggled(front_end, True)          # preview, before OK
        data = panel._panel_data("gable_front")
        assert data["clip_into"] == b.uid and not data["clip_merged"]
        assert data["clip_profile"]                      # the dashed intersection
        panel._end_clip[front_end] = True
        assert dlg.apply()                               # OK writes + re-derives
        assert a.end_clip[front_end] is True
        assert _xmax(a) == pytest.approx(340.0, abs=1.0)
    finally:
        dlg.deleteLater()
