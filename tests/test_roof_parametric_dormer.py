"""0445 (dormer unification), slice 1 -- the PARAMETRIC RoofItem dormer.

The migration converges the two dormer systems on `RoofItem` (the decision of
2026-12-14). The keystone: a RoofItem dormer may store the furnishing dormer's
`dormer_geometry` STATE and re-derive its whole geometry from it + the live host
each rebuild -- the persistent twin of `DormerItem.as_camera_roof`. This gives a
roof dormer the furnishing's full parametric control surface, while its windows
still come from the roof system's own `openings` + the dormer window editor.

These tests pin: (1) a parametric dormer is a dormer and derives from its state;
(2) it renders IDENTICALLY to the furnishing's transient `as_camera_roof` for the
same anchor/params/host (so the migration preserves appearance); (3) its geometry
is stable across repeated rebuilds; (4) the state (and anchor/rotation) round-trip
through the document, for both a gable and a shed dormer.
"""
import math

import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QGraphicsScene

from floorplanner.config import DEFAULT_FLOOR
from floorplanner.design.bridge import apply_design_to_scene, design_from_scene
from floorplanner.design.canonical import canonicalize
from floorplanner.items import DormerItem
from floorplanner.parametric import dormer_geometry as dg
from floorplanner.roofs import RoofItem

pytestmark = pytest.mark.walls

ANCHOR = QPointF(200, 150)


def _host(scene):
    rf = RoofItem(QPointF(0, 100), QPointF(400, 100), eaves_h_in=96.0,
                  ridge_h_in=150.0, overhang_in=12.0, span_in=100.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


def _params(form="gable"):
    p = dict(dg.STATE_DEFAULTS)
    p.update(form=form, span_left_in=40.0, span_right_in=40.0, depth_in=60.0,
             pitch_12=9.0, eaves_h_in=110.0, anchored=True)
    return p


def _geo(d):
    """Everything the camera/3D read: the ridge, the heights, and the per-side
    spans and overhangs."""
    return (round(d.p1.x(), 3), round(d.p1.y(), 3),
            round(d.p2.x(), 3), round(d.p2.y(), 3),
            round(d.eaves_h_in, 3), round(d.ridge_h_in, 3),
            tuple(round(x, 3) for x in d.span_in),
            tuple(round(x, 3) for x in d.overhang_in),
            tuple(round(x, 3) for x in (d.end_overhang_in or [0.0, 0.0])))


def test_a_parametric_dormer_is_a_dormer_driven_by_its_state():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    assert d.is_dormer() and d.is_parametric_dormer()
    assert d.dormer_params["depth_in"] == 60.0
    # the state drove the heights (eaves straight from the state; ridge = eaves
    # + pitch/12 * span = 110 + 9/12 * 40 = 140)
    assert d.eaves_h_in == pytest.approx(110.0)
    assert d.ridge_h_in == pytest.approx(140.0)
    assert list(d.span_in) == [40.0, 40.0]


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_it_renders_identically_to_the_furnishing_as_camera_roof(form):
    scene = QGraphicsScene()
    host = _host(scene)
    p = _params(form)
    furnishing = DormerItem(ANCHOR, 0.0, params=dict(p))
    furnishing.floor = DEFAULT_FLOOR
    scene.addItem(furnishing)
    cam = furnishing.as_camera_roof()           # the transient roof it draws today
    para = RoofItem.parametric_dormer(ANCHOR, 0.0, dict(p), host, DEFAULT_FLOOR)
    scene.addItem(para)
    assert _geo(cam) == _geo(para)


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_its_geometry_is_stable_across_repeated_rebuilds(form):
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(form), host, DEFAULT_FLOOR)
    scene.addItem(d)
    before = _geo(d)
    for _ in range(3):
        d.rebuild()
    assert _geo(d) == before


def _grip(d, kind):
    return next(g for g in d.grips if g.kind == kind)


def test_shed_control_knobs_sit_in_their_dormer_roles():
    # the shed's p1..p2 is the HIGH edge across the WIDTH, not the depth, so the
    # gable grip layout lands every knob rotated 90deg (Patrick 2026-12-20).
    # With the shed branch: the FACE knob sits on the low front edge, the two
    # cheek knobs at the width ends, the face-eave knob beyond the face.
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), host, DEFAULT_FLOOR)
    scene.addItem(d)
    # seam (high edge) at p1.y==p2.y; the plane falls +n (down the y here) to the
    # face a DEPTH away -- the face centre, not a seam corner
    seam_y = d.p1.y()
    face_y = seam_y + d.span_in[0]
    g = _grip(d, "setback")
    g.sync_position()
    setback = g.pos()
    assert setback.y() == pytest.approx(face_y, abs=1.0)
    assert setback.x() == pytest.approx((d.p1.x() + d.p2.x()) / 2.0, abs=1.0)
    wl = _grip(d, "wall_l").pos()
    wr = _grip(d, "wall_r").pos()
    assert {round(wl.x()), round(wr.x())} == {round(d.p1.x()), round(d.p2.x())}
    # the face eave projects PAST the face (further from the seam)
    assert _grip(d, "face_eave").pos().y() > face_y


def test_shed_knobs_drive_the_right_parameter():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), host, DEFAULT_FLOOR)
    scene.addItem(d)
    seam_y = d.p1.y()
    cx = (d.p1.x() + d.p2.x()) / 2.0

    def params():
        p = d.dormer_params
        return (p["span_left_in"] + p["span_right_in"], p["depth_in"],
                p["face_overhang_in"], p["eave_overhang_left_in"],
                p["eave_overhang_right_in"])

    w0, dep0, foh0, eol0, eor0 = params()
    # the FACE knob sets the DEPTH (drag it further from the seam)
    _grip(d, "setback").apply_drag(QPointF(cx, seam_y + dep0 + 40))
    assert d.dormer_params["depth_in"] == pytest.approx(dep0 + 40, abs=2.0)
    assert d.dormer_params["span_left_in"] + d.dormer_params["span_right_in"] \
        == pytest.approx(w0, abs=0.5)                      # width untouched
    # the cheek knob sets the WIDTH
    _grip(d, "wall_r").apply_drag(QPointF(d.p2.x() + 30, d.p2.y()))
    assert d.dormer_params["span_left_in"] + d.dormer_params["span_right_in"] > w0
    # the two side-eave knobs move INDEPENDENTLY (not mirrored)
    _grip(d, "soffit_l").apply_drag(QPointF(d.p1.x() - 25, seam_y + 20))
    left = d.dormer_params["eave_overhang_left_in"]
    assert left == pytest.approx(25, abs=3.0)
    assert d.dormer_params["eave_overhang_right_in"] == pytest.approx(eor0, abs=0.5)


def _win(wall, code="2430", frm="center", off=0.0, sill_over=36.0, floor=0.0):
    return {"id": f"w_{wall}", "kind": "window", "wall": wall, "code": code,
            "anchor": {"from": frm, "offset_in": off}, "sill_in": floor + sill_over}


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_a_cheek_elevation_locates_its_own_window(form):
    # side_elevation is the cheek twin of gable_elevation: a window on a cheek
    # shows in that cheek's elevation, at a y along the depth and a datum sill.
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(form), host, DEFAULT_FLOOR)
    scene.addItem(d)
    floor = d.dormer_sill_floor_in()
    d.openings = [_win("cheek_left", floor=floor, off=0.0)]
    # the window shows on whichever VIEWER panel the plan puts cheek_left on --
    # a gable and a shed label their cheeks from opposite ends, so the panel is
    # resolved from the geometry, not the label (so the dialog matches the plan)
    panel = "left" if d._dormer_cheek_for_view_side("left") == "cheek_left" else "right"
    other = "right" if panel == "left" else "left"
    el = d.side_elevation(panel)
    assert el is not None and el["kind"] == "cheek" and el["wall"] == "cheek_left"
    assert len(el["windows"]) == 1
    w = el["windows"][0]
    assert 0.0 <= w["y_in"] <= el["depth_in"]        # along the cheek, face->back
    assert w["sill_in"] == pytest.approx(floor + 36.0)
    assert d.side_elevation(other)["windows"] == []  # not on the other cheek
    # a FACE window does NOT appear on either cheek elevation
    d.openings = [_win("face", floor=floor)]
    assert d.side_elevation(panel)["windows"] == []


def test_a_gable_and_a_shed_map_cheeks_to_opposite_panels():
    # the bug (Patrick 2026-12-20): a gable dormer's cheek window showed on the
    # wrong dialog panel. The forms label their cheeks from opposite ends, so
    # the panel must come from the plan geometry. At the same anchor/rotation a
    # gable puts cheek_left on the RIGHT panel, a shed on the LEFT -- each so its
    # dialog matches its own plan footprint.
    scene = QGraphicsScene()
    g = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("gable"), _host(scene),
                                   DEFAULT_FLOOR)
    scene.addItem(g)
    scene2 = QGraphicsScene()
    s = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), _host(scene2),
                                   DEFAULT_FLOOR)
    scene2.addItem(s)
    assert g._dormer_cheek_for_view_side("left") == "cheek_right"
    assert s._dormer_cheek_for_view_side("left") == "cheek_left"


def test_the_cheek_display_name_is_dormer_relative_not_the_raw_key():
    # Patrick 2026-12-21: left/right are the DORMER's, not the viewer's -- the
    # dormer's left cheek falls on the viewer's right. A gable and a shed number
    # cheek_left/cheek_right from opposite ends, so the human label must come from
    # the plan, not the key. The gable's keys already line up; the shed's are
    # flipped, so its cheek_left (which draws on the viewer's left) is the
    # dormer's RIGHT cheek and must read "Right cheek".
    scene = QGraphicsScene()
    g = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("gable"), _host(scene),
                                   DEFAULT_FLOOR)
    scene.addItem(g)
    scene2 = QGraphicsScene()
    s = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), _host(scene2),
                                   DEFAULT_FLOOR)
    scene2.addItem(s)
    assert g.dormer_wall_display_name("face") == "Face"
    assert g.dormer_wall_display_name("cheek_left") == "Left cheek"
    assert g.dormer_wall_display_name("cheek_right") == "Right cheek"
    # the shed's keys are flipped relative to the dormer's own left/right
    assert s.dormer_wall_display_name("cheek_left") == "Right cheek"
    assert s.dormer_wall_display_name("cheek_right") == "Left cheek"


def test_dormer_elevation_derived_routes_each_window_to_its_wall():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), host, DEFAULT_FLOOR)
    scene.addItem(d)
    floor = d.dormer_sill_floor_in()
    d.openings = [_win("face", floor=floor), _win("cheek_left", floor=floor),
                  _win("cheek_right", floor=floor)]
    der = d.dormer_elevation_derived()
    assert len(der["face_openings"]) == 1
    assert len(der["sides"]["left"]["openings"]) == 1
    assert len(der["sides"]["right"]["openings"]) == 1
    # both cheeks show even on a symmetric dormer (the view otherwise folds the
    # right cheek onto the left)
    assert der["state"]["symmetric"] is False


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_geometry_survives_a_readback_into_state(form):
    # make_parametric_from_geometry reads the live geometry back into the
    # parametric state -- what a knob drag, or a plain outline click (0463's
    # move path), triggers through edit_geometry_then_resync. For a dormer that
    # did not move it must be an IDENTITY. A SHED used to rotate 90deg and swap
    # width/depth on every click because from_roof_record had no shed branch and
    # read the across-ridge width as the along-ridge depth (Patrick 2026-12-20,
    # testshed-after-edgeclick).
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(form), host, DEFAULT_FLOOR)
    scene.addItem(d)
    before = _geo(d)
    for _ in range(3):
        d.make_parametric_from_geometry()
    assert _geo(d) == before


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_the_state_and_anchor_round_trip_through_the_document(form):
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(form), host, DEFAULT_FLOOR)
    scene.addItem(d)
    before = _geo(d)

    doc = canonicalize(design_from_scene(scene).to_dict())
    recs = [r for r in doc["roofs"] if r.get("dormer_params")]
    assert len(recs) == 1, "the parametric state is written, once"
    assert recs[0]["dormer_params"]["depth_in"] == 60.0
    assert "dormer_anchor" in recs[0] and "dormer_rotation" in recs[0]
    assert recs[0].get("host"), "a parametric dormer is hosted (schema requires it)"

    fresh = QGraphicsScene()
    rep = {}
    apply_design_to_scene(fresh, doc, report=rep)
    dormers = [it for it in fresh.items()
               if isinstance(it, RoofItem) and it.is_parametric_dormer()]
    assert len(dormers) == 1 and rep["roofs"] == 2
    loaded = dormers[0]
    assert loaded.dormer_params["depth_in"] == 60.0
    assert loaded.dormer_params["form"] == form
    assert _geo(loaded) == before, "the reloaded dormer is geometrically identical"


# --------------------------------------------------------------------------
# slice 2 -- the furnishing's parametric dialog, now on a RoofItem dormer
# --------------------------------------------------------------------------
def test_the_param_context_carries_the_host_plane():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    ctx = d._dormer_param_context()
    # the dialog's coupling + above-host / off-axis checks all read these
    for key in ("host_z_face_in", "host_slope", "host_ridge_in",
                "host_eave_in", "host_anchor_in"):
        assert key in ctx
    assert ctx["host_slope"] == pytest.approx((150.0 - 96.0) / 100.0)  # 0.54
    assert ctx["host_ridge_in"] == pytest.approx(150.0)


def test_the_param_context_is_empty_with_no_host():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    d.host = None
    assert d._dormer_param_context() == {}


def test_apply_dormer_params_redraws_and_keeps_it_parametric():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    assert d.ridge_h_in == pytest.approx(140.0)         # pitch 9: 110 + 9/12*40
    st = dict(d.dormer_params)
    st["pitch_12"] = 12.0
    d.apply_dormer_params(st)
    assert d.ridge_h_in == pytest.approx(150.0)         # pitch 12: 110 + 40
    assert d.dormer_params["pitch_12"] == 12.0
    assert d.is_parametric_dormer()


def test_the_dialog_builds_on_a_roof_dormer():
    """The furnishing's own dialog opens against a RoofItem dormer's state +
    context -- the editor is shared, not reimplemented."""
    from floorplanner.parametric import registry as reg
    from floorplanner.parametric.dialog import ParametricDialog
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    dlg = ParametricDialog(reg.get("dormer"),
                           dg.normalize_state(d.dormer_params),
                           d._dormer_param_context(), None)
    assert dlg is not None and hasattr(dlg, "result_state")


def test_the_generic_doors_route_a_parametric_dormer_to_the_parametric_dialog(monkeypatch):
    scene = QGraphicsScene()
    host = _host(scene)
    para = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(para)
    calls = []
    monkeypatch.setattr(para, "open_parametric_dialog", lambda *a, **k: calls.append("param"))
    monkeypatch.setattr(para, "open_end_on_dialog", lambda *a, **k: calls.append("endon"))
    para.open_dormer_editor()
    assert calls == ["param"], "a parametric dormer's generic door is the parametric dialog"
    # 0475: a specific window now opens the SAME (merged) dialog -- on its
    # Windows tab -- not a separate End-On editor
    calls.clear()
    para.open_dormer_editor(select_opening="op1")
    assert calls == ["param"]


def test_the_parametric_dormer_dialog_merges_properties_and_windows(monkeypatch):
    # 0475: a parametric dormer's dialog is a two-tab DormerParametricDialog --
    # Properties + Windows -- and OK writes BOTH the parameters and the
    # dormer's own windows back to the roof.
    from floorplanner.parametric.dialog import DormerParametricDialog
    from PyQt6.QtWidgets import QDialog
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    d.openings = []
    captured = {}

    def _fake_exec(self):
        # stand in for the user: add a window on the Windows tab, then OK
        self._win_panel._openings.append(
            {"id": "wA", "kind": "window", "wall": "face", "code": "2430",
             "anchor": {"from": "center", "offset_in": 0.0},
             "sill_in": d.dormer_sill_floor_in() + 36.0})
        captured["tabs"] = [self._tabs.tabText(i) for i in range(self._tabs.count())]
        self._result = dict(self.values)        # accept the parameter draft
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(DormerParametricDialog, "exec", _fake_exec)
    assert d.open_parametric_dialog() is True
    assert captured["tabs"] == ["Properties", "Windows"]
    assert [o["code"] for o in d.openings] == ["2430"], "the window was written back"


def test_a_sketched_dormer_still_opens_the_end_on_dialog(scene, monkeypatch):
    # a plain (non-parametric) dormer keeps the End-On editor
    from tests.test_roof_dormer import _host as _dh, _dormer, _room
    _room(scene)
    host = _dh(scene)
    sketched = _dormer(scene, host)
    assert sketched.is_dormer() and not sketched.is_parametric_dormer()
    calls = []
    monkeypatch.setattr(sketched, "open_parametric_dialog", lambda *a, **k: calls.append("param"))
    monkeypatch.setattr(sketched, "open_end_on_dialog", lambda *a, **k: calls.append("endon"))
    sketched.open_dormer_editor()
    assert calls == ["endon"]


# --------------------------------------------------------------------------
# slice 4 -- a legacy furnishing DormerItem converts to a parametric roof
# dormer on load (the one dormer system)
# --------------------------------------------------------------------------
def _doc_with_furnishing_dormer(dormer_pos=(200.0, 150.0)):
    """A minimal v6 document: one level, one host roof, one FURNISHING dormer
    (kind 'dormer') over the host -- the legacy shape slice 4 migrates."""
    return {
        "version": 6,
        "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0}],
        "walls": [], "rooms": [],
        "roofs": [{"id": "rf1", "level": "L1", "ridge": [[0, 100], [400, 100]],
                   "eaves_h_in": 96.0, "ridge_h_in": 150.0,
                   "overhang_in": [12.0, 12.0], "span_in": [100.0, 100.0],
                   "gable": [True, True], "marker_end": 1}],
        "furnishings": [{"id": "f1", "level": "L1", "kind": "dormer",
                         "pos": list(dormer_pos), "rotation": 0.0,
                         "state": {"form": "gable", "anchored": True,
                                   "span_left_in": 40.0, "span_right_in": 40.0,
                                   "depth_in": 60.0, "pitch_12": 9.0,
                                   "eaves_h_in": 110.0}}],
    }


def test_a_furnishing_dormer_becomes_a_parametric_roof_dormer_on_load(scene):
    from floorplanner.items import DormerItem
    rep = {}
    apply_design_to_scene(scene, _doc_with_furnishing_dormer(), report=rep)
    assert rep.get("dormers_migrated") == 1
    dormers = [it for it in scene.items()
               if isinstance(it, RoofItem) and it.is_parametric_dormer()]
    assert len(dormers) == 1
    assert not any(isinstance(it, DormerItem) for it in scene.items()), \
        "the furnishing DormerItem is gone -- it IS the roof dormer now"
    d = dormers[0]
    assert d.dormer_params["depth_in"] == 60.0, "the control surface is preserved"
    assert d.host is not None and not d.host.is_dormer()
    assert d.dormer_stands(), "the ridge dies into its host -- the furnishing's coupled geometry"
    # the conversion captures the furnishing's ACTUAL (host-coupled) geometry, so
    # it renders identically to the furnishing's own transient roof
    probe = DormerItem(ANCHOR, 0.0, params={"form": "gable", "anchored": True,
                                            "span_left_in": 40.0, "span_right_in": 40.0,
                                            "depth_in": 60.0, "pitch_12": 9.0,
                                            "eaves_h_in": 110.0})
    probe.floor = d.floor
    scene.addItem(probe)
    probe._recompute()                 # couple eaves to the host, the way load does
    cam = probe.as_camera_roof()
    assert d.eaves_h_in == pytest.approx(cam.eaves_h_in, abs=0.5)
    assert d.ridge_h_in == pytest.approx(cam.ridge_h_in, abs=0.5)


def test_the_converted_dormer_saves_as_a_roof_not_a_furnishing(scene):
    apply_design_to_scene(scene, _doc_with_furnishing_dormer(), report={})
    out = design_from_scene(scene).to_dict()
    assert [r for r in out["roofs"] if r.get("dormer_params")], \
        "written as a parametric roof dormer record"
    assert not [f for f in out.get("furnishings", []) if f.get("kind") == "dormer"], \
        "no furnishing dormer record remains"


def test_a_furnishing_dormer_over_no_roof_is_kept_as_the_furnishing(scene):
    from floorplanner.items import DormerItem
    # anchor far from the host footprint -> no host resolves -> keep the furnishing
    rep = {}
    apply_design_to_scene(scene, _doc_with_furnishing_dormer(dormer_pos=(2000.0, 2000.0)),
                          report=rep)
    assert not rep.get("dormers_migrated")
    assert any(isinstance(it, DormerItem) for it in scene.items()), \
        "a dormer over no resolvable roof is not lost -- it stays a furnishing"
    assert not any(isinstance(it, RoofItem) and it.is_parametric_dormer()
                   for it in scene.items())


def test_an_ordinary_roof_writes_no_dormer_params():
    scene = QGraphicsScene()
    _host(scene)
    doc = design_from_scene(scene).to_dict()
    assert all("dormer_params" not in r for r in doc["roofs"])
    assert all(not it.is_parametric_dormer()
               for it in scene.items() if isinstance(it, RoofItem))


# --------------------------------------------------------------------------
# slice 5 -- the furnishing creation path is retired (keep deserialize-compat)
# --------------------------------------------------------------------------
def test_the_dormer_is_retired_from_the_palette():
    from floorplanner.catalog import PALETTE_RETIRED, furnishing_groups
    assert "dormer" in PALETTE_RETIRED
    for group in furnishing_groups():
        assert "dormer" not in [s["id"] for s in group["specs"]], \
            f"the dormer is still placeable in palette group {group['name']!r}"


def test_the_dormer_spec_and_factory_survive_for_load_compat():
    from floorplanner.catalog import furnishing_spec
    from floorplanner.items import make_furnishing
    # the catalog spec stays -- a kept furnishing dormer (slice 4 no-host case)
    # needs its name / footprint / 3D model, and pricing still sees it
    spec = furnishing_spec("dormer")
    assert spec is not None and spec["category"] == "Framing"
    # and the factory still deserializes a furnishing DormerItem
    d = make_furnishing("dormer", QPointF(10, 10), 0.0,
                        {"form": "gable", "anchored": True})
    assert isinstance(d, DormerItem)


# --------------------------------------------------------------------------
# slice 6 -- the migrated dormer carries windows (the empty-triangle fix)
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# the control knobs EDIT a parametric dormer (0450) -- a drag writes the state,
# not just a geometry the next rebuild re-derives away
# --------------------------------------------------------------------------
def test_a_knob_drag_edits_the_parametric_state_and_survives_rebuild():
    scene = QGraphicsScene()
    host = _host(scene)
    p = _params()
    p.update(eave_overhang_left_in=6.0, eave_overhang_right_in=6.0)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, p, host, DEFAULT_FLOOR)
    scene.addItem(d)
    assert d.overhang_in[0] == pytest.approx(6.0)
    # the left side-eave knob (control E): pull the overhang IN to the wall
    _grip(d, "soffit_l").apply_drag(QPointF(ANCHOR.x(), ANCHOR.y() + 2))
    moved = d.overhang_in[0]
    assert moved < 6.0, "the drag moved the eave overhang"
    assert d.dormer_params["eave_overhang_left_in"] == pytest.approx(moved), \
        "and wrote it into the parametric STATE (not just the live geometry)"
    d.rebuild()
    assert d.overhang_in[0] == pytest.approx(moved), "the edit survives a rebuild"


def test_the_knob_edit_does_not_drift_across_rebuilds():
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    _grip(d, "setback").apply_drag(QPointF(ANCHOR.x(), 130))   # slide the face
    g0 = _geo(d)
    for _ in range(5):
        d.rebuild()
    assert _geo(d) == g0, "repeated rebuilds reproduce the dragged geometry exactly"


def test_a_sketched_dormer_knob_still_drags_and_is_not_parametrised(scene):
    # a non-parametric (sketched) dormer has no dormer_params -- the resync
    # wrapper is a pass-through, so its knobs drag the geometry as before and the
    # dormer is NOT silently turned parametric.
    host = _host(scene)
    d = RoofItem(QPointF(200, 150), QPointF(200, 90), eaves_h_in=110.0,
                 ridge_h_in=140.0, span_in=[40.0, 40.0], wall_span_in=[40.0, 40.0],
                 overhang_in=[12.0, 12.0], gable=[True, True], marker_end=0, host=host)
    d.floor = DEFAULT_FLOOR
    scene.addItem(d)
    assert not d.is_parametric_dormer()
    assert d.overhang_in[0] == pytest.approx(12.0)
    # pull the left eave IN toward the ridge -> the overhang drops
    _grip(d, "soffit_l").apply_drag(QPointF(200, 150))
    assert d.overhang_in[0] < 12.0, "the sketched knob still drags its geometry"
    assert d.dormer_params is None, "the wrapper did not parametrise a sketched dormer"


# --------------------------------------------------------------------------
# a dormer SUNK below the host roof draws no cheek walls (0452) -- the plan
# line must match the 3D, which already omits the covered sides
# --------------------------------------------------------------------------
def _tall_host(scene):
    # a host whose eaves (130) stand well above a low dormer's eaves, so the
    # host roof surface is above the dormer eave everywhere over the dormer.
    rf = RoofItem(QPointF(0, 100), QPointF(400, 100), eaves_h_in=130.0,
                  ridge_h_in=200.0, overhang_in=12.0, span_in=100.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


def _dormer_with_eaves(scene, host, eaves):
    p = _params()
    p.update(eaves_h_in=eaves, depth_in=50.0)
    d = RoofItem.parametric_dormer(QPointF(200, 150), 0.0, p, host, DEFAULT_FLOOR)
    scene.addItem(d)
    return d


def test_a_dormer_sunk_below_the_host_roof_draws_no_cheek_walls():
    # the empty-triangle south dormer on Patrick's wiscaway plan: its eaves line
    # (here 100in) sits BELOW the host roof surface over it (130in+), so the host
    # roof covers the sides and no cheek walls stand. The plan must show ONLY the
    # face wall. It used to draw full-depth cheeks -- `meet_along` returns None
    # (the host never falls to the eave), and the fallback drew them full length,
    # out of step with the 3D (`_dormer_cheeks`), which already omits them.
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 100.0)
    lines = d._dormer_wall_lines()
    assert len(lines) == 1, "only the face wall -- the sunk sides carry no cheek"


def test_a_dormer_proud_of_the_host_roof_keeps_its_cheek_walls():
    # the control case: a dormer whose eaves (180) stand ABOVE the host at the
    # face still gets a cheek on each side (the host rises to meet them).
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)
    lines = d._dormer_wall_lines()
    assert len(lines) == 3, "the face wall plus a cheek on each side"


def test_a_shed_dormer_draws_a_face_and_a_cheek_at_each_end():
    # REGRESSION (Patrick, 2026-12-20, Wiscaway_Rev6 shed dormer): a shed's
    # standing walls used to come out rotated 90 deg -- one side as the "face",
    # the front eave as the lone "cheek", and NO wall at the far end -- an L the
    # parametric re-derive then snapped onto the front eave on every edit. A
    # shed must draw the FACE across its full width at the low eave, plus a side
    # cheek at EACH width end running back to the high (host) edge.
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("shed"), host,
                                   DEFAULT_FLOOR)
    scene.addItem(d)
    lines = d._dormer_wall_lines()
    assert len(lines) == 3, "the face wall plus a cheek at each end"
    ux, uy, nx, ny = d._axis()
    depth = d.span_in[0]

    def _dir(a, b):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln

    # line 0 is the FACE: it runs ALONG the ridge (the width) and sits the full
    # depth out from the high edge (p1, p2 pushed +normal by span_in[0]).
    fa, fb = lines[0]
    fdx, fdy = _dir(fa, fb)
    assert abs(abs(fdx * ux + fdy * uy) - 1.0) < 1e-6, "the face spans the width"
    assert math.hypot(fb.x() - fa.x(), fb.y() - fa.y()) == pytest.approx(
        d.length()), "the face is the full width"
    for a, _b in (lines[1], lines[2]):
        off = (a.x() - d.p1.x()) * nx + (a.y() - d.p1.y()) * ny
        assert abs(off) < 1e-6, "a cheek starts on the high (host) edge"
    # the two cheeks run back over the depth, one at EACH width end (p1 and p2)
    ends = sorted(round((a.x() - d.p1.x()) * ux + (a.y() - d.p1.y()) * uy)
                  for a, _b in (lines[1], lines[2]))
    assert ends == [0, round(d.length())], "a cheek at each end, not just one"
    for a, b in (lines[1], lines[2]):
        cdx, cdy = _dir(a, b)
        assert abs(abs(cdx * nx + cdy * ny) - 1.0) < 1e-6, "a cheek runs back"
        assert math.hypot(b.x() - a.x(), b.y() - a.y()) == pytest.approx(depth)


def test_a_shed_dormer_draws_its_eaves_like_its_walls_not_rotated():
    # REGRESSION (Patrick, 2026-12-26, Wiscaway_Rev6 shed dormer): the EAVE
    # outline (`_dormer_eave_lines`, the green side eaves + orange face eave)
    # had no shed branch while the WALLS did (0469). It read `p1` as the face
    # and the sides as the ridge direction -- the shed's layout rotated 90 deg
    # -- so the dashed brown/green/orange outline came out as stubs at one
    # corner with three sides missing. A shed's eaves must frame the dormer:
    # two SIDE eaves running back over the depth (one at each width end), and a
    # FACE eave across the width at the front.
    scene = QGraphicsScene()
    host = _host(scene)
    p = _params("shed")
    p.update(eave_overhang_left_in=8.0, eave_overhang_right_in=8.0,
             face_overhang_in=10.0)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, p, host, DEFAULT_FLOOR)
    scene.addItem(d)
    green, orange = d._dormer_eave_lines()
    assert len(green) == 2, "a side eave at each width end"
    assert len(orange) == 1, "one face eave across the front"
    ux, uy, nx, ny = d._axis()

    def _dir(a, b):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln

    # each side eave runs back over the DEPTH (along +/-normal), NOT along the
    # ridge (the old gable-convention bug drew them along the width)
    for a, b in green:
        dx, dy = _dir(a, b)
        assert abs(abs(dx * nx + dy * ny) - 1.0) < 1e-6, "a side eave runs back"
    # the two side eaves sit at opposite width ends (one each side of centre)
    offs = sorted((((a.x() + b.x()) / 2 - d.p1.x()) * ux
                   + ((a.y() + b.y()) / 2 - d.p1.y()) * uy) for a, b in green)
    mid = (d.p1.x() * ux + d.p1.y() * uy + d.p2.x() * ux + d.p2.y() * uy) / 2 \
        - (d.p1.x() * ux + d.p1.y() * uy)
    assert offs[0] < mid < offs[1], "a side eave on each side of the centreline"
    # the face eave spans the width (along the ridge)
    fa, fb = orange[0]
    fdx, fdy = _dir(fa, fb)
    assert abs(abs(fdx * ux + fdy * uy) - 1.0) < 1e-6, "the face eave spans the width"


# --------------------------------------------------------------------------
# a dormer window can sit on a CHEEK wall, not only the face (Patrick 2026-12-20)
# --------------------------------------------------------------------------
def _on_line(p, a, b):
    return abs((b.x() - a.x()) * (p.y() - a.y())
               - (b.y() - a.y()) * (p.x() - a.x())) < 1e-3


@pytest.mark.parametrize("form", ["gable", "shed"])
def test_a_dormer_window_can_sit_on_a_cheek_wall(form):
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(form), host, DEFAULT_FLOOR)
    scene.addItem(d)
    lines = d._dormer_wall_lines()
    assert len(lines) == 3
    fl = float(d.dormer_sill_floor_in())
    d.openings = [
        {"id": "f", "kind": "window", "wall": "face", "code": "3030",
         "anchor": {"from": "center", "offset_in": 0.0}, "sill_in": fl + 36},
        {"id": "l", "kind": "window", "wall": "cheek_left", "code": "2030",
         "anchor": {"from": "v1", "offset_in": 6.0}, "sill_in": fl + 36},
        {"id": "r", "kind": "window", "wall": "cheek_right", "code": "2030",
         "anchor": {"from": "v1", "offset_in": 6.0}, "sill_in": fl + 36},
    ]
    # each cheek window maps onto ITS cheek line, not the face
    for oid, idx in (("l", 1), ("r", 2)):
        o = next(x for x in d.openings if x["id"] == oid)
        seg = d.wall_window_span(o)
        assert seg is not None, f"{oid} resolves on its cheek"
        ca, cb = lines[idx]
        assert _on_line(seg[0], ca, cb) and _on_line(seg[1], ca, cb)
        # a cheek window is NOT a face window -- the face-only readers skip it
        assert d.face_window_span(o) is None
    assert len(d.dormer_face_window_spans()) == 1, "only the face window on the face"
    d.sync_windows()
    assert sorted(w.opening_id for w in d.windows) == ["f", "l", "r"]


def test_a_window_with_no_wall_field_means_the_face():
    # back-compat: every existing dormer window record omits `wall`; it must
    # still read as a FACE window.
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params("gable"), host, DEFAULT_FLOOR)
    scene.addItem(d)
    o = {"id": "f", "kind": "window", "code": "3030",
         "anchor": {"from": "center", "offset_in": 0.0}, "sill_in": 200.0}
    assert d.face_window_span(o) is not None, "no wall field == face"
    assert d.wall_window_span(o) == d.wall_window_span(dict(o, wall="face"))


# --------------------------------------------------------------------------
# a SELECTED dormer colours its walls auto (teal) vs manual (violet) (0454) --
# `_dormer_wall_is_manual` is the classifier the paint reads
# --------------------------------------------------------------------------
def test_a_dormer_wall_is_manual_only_under_a_drawn_house_wall():
    from floorplanner.walls import WallItem
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)        # proud -> face + two cheeks
    lines = d._dormer_wall_lines()
    assert len(lines) == 3
    # no house walls: every side is auto (the dormer mints them itself)
    assert all(not d._dormer_wall_is_manual(a, b) for a, b in lines)
    # draw an exterior house wall exactly under the FACE
    face = lines[0]
    hw = WallItem(QPointF(face[0]), QPointF(face[1]), "exterior")
    hw.floor = DEFAULT_FLOOR
    scene.addItem(hw)
    assert d._dormer_wall_is_manual(*face), "the face now reads manual"
    assert not d._dormer_wall_is_manual(*lines[1]), "a cheek stays auto"


def test_an_auto_synced_dormer_type_wall_does_not_count_as_manual():
    # sync_dormer_walls mints WallItems of type 'dormer' -- those are the
    # dormer's OWN auto walls, so a side they back must still read auto.
    from floorplanner.walls import WallItem
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)
    cheek = d._dormer_wall_lines()[1]
    dw = WallItem(QPointF(cheek[0]), QPointF(cheek[1]), "dormer")
    dw.floor = DEFAULT_FLOOR
    scene.addItem(dw)
    assert not d._dormer_wall_is_manual(*cheek), "an auto dormer wall is not manual"


def test_a_house_wall_on_another_floor_does_not_make_a_dormer_wall_manual():
    # the classifier is floor-aware: a wall a storey away, under the dormer's
    # plan footprint, must not count (the mockup bug that read every wall manual).
    from floorplanner.walls import WallItem
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)
    face = d._dormer_wall_lines()[0]
    other = WallItem(QPointF(face[0]), QPointF(face[1]), "exterior")
    other.floor = "L9"                                # a different floor
    scene.addItem(other)
    assert not d._dormer_wall_is_manual(*face), "a wall on another floor is ignored"


# --------------------------------------------------------------------------
# a SELECTED dormer grows a hover tooltip over each coloured wall (0456) --
# teal says "auto / why generated", violet says "your wall"
# --------------------------------------------------------------------------
def test_a_selected_dormer_grows_a_hover_tip_per_wall_with_the_right_text():
    from floorplanner.walls import WallItem
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)        # proud -> face + two cheeks
    lines = d._dormer_wall_lines()
    assert len(lines) == 3
    # a drawn house wall under the FACE makes that side manual (violet)
    hw = WallItem(QPointF(lines[0][0]), QPointF(lines[0][1]), "exterior")
    hw.floor = DEFAULT_FLOOR
    scene.addItem(hw)
    d.setSelected(True)                               # itemChange -> sync the tips
    assert len(d._wall_tips) == 3, "one hover band per wall line"
    assert all(t.isVisible() for t in d._wall_tips), "tips show while selected"
    tip_text = [t.toolTip() for t in d._wall_tips]
    assert tip_text[0] == d._DORMER_WALL_TIP["manual"], "the face tip reads manual"
    assert tip_text[1] == d._DORMER_WALL_TIP["auto_cheek"], "a cheek tip reads auto"
    assert tip_text[2] == d._DORMER_WALL_TIP["auto_cheek"]


def test_an_auto_face_tip_differs_from_an_auto_cheek_tip():
    # the face alone can take a dormer window (via the elevation tool) even with
    # no wall under it, so its auto tip must NOT say "can't carry a door or
    # window" the way a cheek's does. The face is line 0.
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)         # proud, no drawn wall -> all auto
    d.setSelected(True)
    assert d._wall_tips[0].toolTip() == d._DORMER_WALL_TIP["auto_face"]
    assert d._wall_tips[1].toolTip() == d._DORMER_WALL_TIP["auto_cheek"]
    assert "can't carry" not in d._DORMER_WALL_TIP["auto_face"], \
        "the face still takes a dormer window"
    assert "can't carry" in d._DORMER_WALL_TIP["auto_cheek"]


def test_the_wall_tips_hide_when_the_dormer_is_deselected():
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)
    d.setSelected(True)
    assert all(t.isVisible() for t in d._wall_tips)
    d.setSelected(False)
    assert d._wall_tips and not any(t.isVisible() for t in d._wall_tips), \
        "the tips hide with the colours on deselect"


def test_a_cheek_wall_tip_carries_its_own_hover_text():
    # the tips are their own child items so each wall can carry its OWN tooltip
    # (a cheek "can't carry an opening", a face can) -- one RoofItem.toolTip
    # could not differ wall to wall. 0463: a selected dormer's whole footprint
    # is now also in its hit shape (the move-grab), so the band sits IN FRONT of
    # the roof (WALL_Z+1.3, below the grips) and still wins the cheek hover.
    scene = QGraphicsScene()
    host = _tall_host(scene)
    d = _dormer_with_eaves(scene, host, 180.0)
    d.setSelected(True)
    cheek = d._dormer_wall_lines()[1]
    mid = QPointF((cheek[0].x() + cheek[1].x()) / 2.0,
                  (cheek[0].y() + cheek[1].y()) / 2.0)
    band = next(t for t in d._wall_tips if t.shape().contains(t.mapFromScene(mid)))
    assert band.toolTip() == d._DORMER_WALL_TIP["auto_cheek"], \
        "the cheek's band carries the auto-cheek text"
    assert band.zValue() > d.zValue(), "the band is in front of the roof, so the hover lands"


def test_the_end_on_dialog_names_a_dormers_datum():
    # 0457: on a DORMER the end-on drawing's baseline is the dormer datum (the
    # host level's base), not a plain "datum" -- the label the dialog hands the
    # canvas drives the word drawn on the solid base line.
    from floorplanner.dialogs import RoofEndOnDialog
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    dlg = RoofEndOnDialog(d)
    assert dlg.canvas.base_label == "dormer datum"


def test_a_parametric_dormers_window_survives_rebuild_and_is_located():
    # the migration's payoff: a parametric roof dormer can hold a FACE window
    # (the furnishing dormer never could -> empty triangles), the window survives
    # the state-driven rebuild, and gable_elevation locates it for the elevation.
    scene = QGraphicsScene()
    host = _host(scene)
    d = RoofItem.parametric_dormer(ANCHOR, 0.0, _params(), host, DEFAULT_FLOOR)
    scene.addItem(d)
    d.openings = [{"kind": "window", "code": "3030",
                   "anchor": {"from": "v1", "offset_in": 0.0}}]
    d.rebuild()                       # _apply_dormer_params re-derives the geometry
    assert d.openings, "the face window survives the parametric rebuild"
    ge = d.gable_elevation()
    assert ge and ge["windows"], "gable_elevation locates the window"
    assert ge["windows"][0]["w_in"] == 30.0
