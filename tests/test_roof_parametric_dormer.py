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


def test_an_ordinary_roof_writes_no_dormer_params():
    scene = QGraphicsScene()
    _host(scene)
    doc = design_from_scene(scene).to_dict()
    assert all("dormer_params" not in r for r in doc["roofs"])
    assert all(not it.is_parametric_dormer()
               for it in scene.items() if isinstance(it, RoofItem))
