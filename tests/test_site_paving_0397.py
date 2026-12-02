"""0397 §3 site paving (driveway / sidewalk). The foundations that do not need
the draw tool:

  R5 -- within-`site` overlap is EXEMPT from I11 (his 0401 ruling: a driveway
        and a sidewalk may share an apron), while two BUILDING rooms still clash.
  R3 -- a `site` room builds a 4 in floor slab in 3D (vs the 1 in slab every
        other room gets), its top at the level elevation.

The draw tool (R1), the surface colours (R2) and the exports (R6) ride later
increments; these pin the model/3D behaviour his ruling settled.
"""
import importlib.util
import sys
from pathlib import Path

import json

import numpy as np
import pytest
from PyQt6.QtCore import QPointF

from floorplanner import rooms as R
from floorplanner.design.bridge import design_from_scene
from floorplanner.design.validate import check

pytestmark = pytest.mark.rooms

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_site_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# -- R5: I11 within-site exemption ----------------------------------------

def _two_overlapping_rooms(category):
    """Two placed, open-edge squares that overlap: A (0,0)-(200,200) and
    B (50,50)-(250,250). Both `category`."""
    V = [{"id": "a1", "level": "L1", "x": 0.0, "y": 0.0},
         {"id": "a2", "level": "L1", "x": 200.0, "y": 0.0},
         {"id": "a3", "level": "L1", "x": 200.0, "y": 200.0},
         {"id": "a4", "level": "L1", "x": 0.0, "y": 200.0},
         {"id": "b1", "level": "L1", "x": 50.0, "y": 50.0},
         {"id": "b2", "level": "L1", "x": 250.0, "y": 50.0},
         {"id": "b3", "level": "L1", "x": 250.0, "y": 250.0},
         {"id": "b4", "level": "L1", "x": 50.0, "y": 250.0}]

    def room(rid, name, vs):
        return {"id": rid, "level": "L1", "name": name, "category": category,
                "placement": {"state": "placed", "rotation": 0.0,
                              "extracted_from": None},
                "outline": [{"v": v, "wall": None} for v in vs]}

    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": V, "walls": [],
            "rooms": [room("r1", "DRIVEWAY", ["a1", "a2", "a3", "a4"]),
                      room("r2", "SIDEWALK", ["b1", "b2", "b3", "b4"])],
            "furnishings": [], "groups": []}


def test_within_site_overlap_is_exempt_from_i11():
    site = [e for e in check(_two_overlapping_rooms("site"), deep=True)
            if e.startswith("I11")]
    assert site == [], site                      # a drive + a walk may share an apron
    # control: the SAME overlap between two building rooms IS still flagged
    bldg = [e for e in check(_two_overlapping_rooms("interior"), deep=True)
            if e.startswith("I11")]
    assert bldg, "an interior-interior overlap must still trip I11"


# -- R3: a site room is a 4 in slab ---------------------------------------

def _one_room_doc(category, surface=None):
    V = [{"id": "a", "x": 0.0, "y": 0.0}, {"id": "b", "x": 120.0, "y": 0.0},
         {"id": "c", "x": 120.0, "y": 120.0}, {"id": "d", "x": 0.0, "y": 120.0}]
    room = {"id": "r1", "level": "L1", "category": category,
            "outline": [{"v": "a"}, {"v": "b"}, {"v": "c"}, {"v": "d"}]}
    if surface is not None:
        room["properties"] = {"surface": surface}
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": V, "walls": [], "rooms": [room],
            "furnishings": [], "groups": []}


def _floor_z(fp3d, category):
    model = fp3d.build_model(_one_room_doc(category), furnishings=False)
    floors = next((m for m in model.meshes if m.name == "floors"), None)
    assert floors is not None, "no floor slab built for a %s room" % category
    return np.asarray(floors.verts)[:, 2]


def test_a_site_room_is_a_four_inch_slab(fp3d):
    z = _floor_z(fp3d, "site")
    assert float(z.max()) == pytest.approx(0.0)      # top at the level elevation
    assert float(z.min()) == pytest.approx(-4.0)     # 0397 R3: a 4 in slab


def test_a_non_site_room_keeps_the_one_inch_slab(fp3d):
    z = _floor_z(fp3d, "interior")
    assert float(z.min()) == pytest.approx(-1.0)     # unchanged for every other room


# -- R2: the paving surface colours the slab ------------------------------

def _floor_colour(fp3d, category, surface=None):
    model = fp3d.build_model(_one_room_doc(category, surface), furnishings=False)
    floors = next((m for m in model.meshes if m.name == "floors"), None)
    assert floors is not None
    return tuple(floors.color)


@pytest.mark.parametrize("surface", ["asphalt", "concrete", "gravel", "pavers"])
def test_a_site_room_takes_its_surface_colour_in_3d(fp3d, surface):
    assert _floor_colour(fp3d, "site", surface) == fp3d.SURFACE_C[surface]


def test_a_site_room_without_a_surface_falls_back_to_the_site_colour(fp3d):
    assert _floor_colour(fp3d, "site") == fp3d.FLOOR_C["site"]


def test_the_2d_and_3d_surface_palettes_match(fp3d):
    # fp3d is Qt-free so it carries its own copy as floats; the 2D plan fill
    # (config.SURFACE_C, QColor) must name the same colours -- pinned here.
    from floorplanner.config import SURFACE_C as C2D
    assert set(C2D) == set(fp3d.SURFACE_C)
    for surf, qc in C2D.items():
        r, g, b, _a = fp3d.SURFACE_C[surf]
        assert (round(r * 255), round(g * 255), round(b * 255)) == \
               (qc.red(), qc.green(), qc.blue()), surf


# -- R1: the paving geometry + the site room it makes ---------------------

def _pts(outline):
    return [(round(p.x(), 3), round(p.y(), 3)) for p in outline]


def test_paving_outline_is_a_centred_rectangle_for_one_segment():
    out = R.paving_outline([(0, 0), (100, 0)], 40)
    assert len(out) == 4
    xs = [p.x() for p in out]
    ys = [p.y() for p in out]
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(100)
    assert min(ys) == pytest.approx(-20) and max(ys) == pytest.approx(20)


def test_paving_outline_mitres_an_interior_corner():
    out = _pts(R.paving_outline([(0, 0), (100, 0), (100, 100)], 40))
    assert (80.0, 20.0) in out, out        # inner mitre
    assert (120.0, -20.0) in out, out      # outer mitre


def test_paving_outline_rejects_a_zero_width_or_a_single_point():
    with pytest.raises(ValueError):
        R.paving_outline([(0, 0), (100, 0)], 0)
    with pytest.raises(ValueError):
        R.paving_outline([(0, 0)], 48)


def test_make_paving_room_is_a_placed_open_edged_site_room(fp, scene):
    room = fp.make_paving_room(scene, "DRIVEWAY",
                               [QPointF(0, 0), QPointF(240, 0)], 144.0, "asphalt")
    assert room.category == "site"
    assert room.placement_state == "placed"
    assert room.properties["surface"] == "asphalt"
    assert len(room.open_edges()) == len(room.outline)   # every edge open
    assert room.area_sqft == pytest.approx(240.0 * 144.0 / 144.0)


def test_a_paving_room_round_trips_and_is_valid(win):
    import FloorPlanner as fp
    fp.make_paving_room(win.scene, "DRIVEWAY",
                        [QPointF(0, 0), QPointF(240, 0), QPointF(240, 240)],
                        144.0, "asphalt")
    doc = design_from_scene(win).to_dict()
    assert not any(e.startswith("I11") for e in check(doc, deep=True))
    rd = next(r for r in doc["rooms"] if r.get("category") == "site")
    assert rd["properties"]["surface"] == "asphalt"
    assert all(e["wall"] is None for e in rd["outline"])


# -- R1: the Paving tool end to end (its logic, not raw Qt events) ---------

def test_the_paving_tool_builds_a_strip_site_room(win):
    import FloorPlanner as fp
    v = win.view
    v.arm_paving({"name": "DRIVEWAY", "width_in": 144.0,
                  "surface": "asphalt", "apron": False})
    for p in [(0, 0), (240, 0), (240, 240)]:
        v.paving_add_point(QPointF(*p))
    room = v.paving_finish()
    assert room is not None
    assert room.category == "site" and room.placement_state == "placed"
    assert room.properties["surface"] == "asphalt"
    assert win.tool == fp.TOOL_SELECT                  # reverts after finishing


def test_the_paving_tool_builds_a_free_apron_polygon(win):
    v = win.view
    v.arm_paving({"name": "DRIVEWAY", "width_in": 144.0,
                  "surface": "pavers", "apron": True})
    for p in [(0, 0), (200, 0), (200, 200), (0, 200)]:
        v.paving_add_point(QPointF(*p))
    room = v.paving_finish()
    assert room is not None and room.category == "site"
    assert room.properties["surface"] == "pavers"
    assert len(room.outline) == 4                      # the clicked ring, not a strip


def test_the_paving_tool_makes_nothing_from_a_single_click(win):
    v = win.view
    v.arm_paving({"name": "SIDEWALK", "width_in": 48.0,
                  "surface": "concrete", "apron": False})
    v.paving_add_point(QPointF(0, 0))
    assert v.paving_finish() is None


def _drive(fp, scene):
    return fp.make_paving_polygon(
        scene, "DRIVEWAY",
        [QPointF(0, 0), QPointF(240, 0), QPointF(240, 120), QPointF(0, 120)],
        "asphalt")


def test_paving_vertex_hit_tests(fp, scene):
    room = _drive(fp, scene)
    assert room._corner_at(QPointF(0, 0), 5) == 0
    assert room._corner_at(QPointF(240, 120), 5) == 2
    assert room._corner_at(QPointF(120, 60), 5) is None      # interior, no corner
    ei = room._edge_at(QPointF(120, 0.0), 5)                 # on the bottom edge
    assert ei is not None and ei[0] == 0


def test_paving_vertex_move_add_remove(fp, scene):
    room = _drive(fp, scene)
    assert len(room.outline) == 4
    room._add_corner(0, QPointF(120, -40))                   # insert after corner 0
    assert len(room.outline) == 5
    assert (round(room.outline[1].p.x()), round(room.outline[1].p.y())) == (120, -40)
    room._move_corner(1, QPointF(120, -80))
    assert round(room.outline[1].p.y()) == -80
    assert room._remove_corner(1) is True
    assert len(room.outline) == 4
    for _ in range(3):                                       # never below a triangle
        room._remove_corner(0)
    assert len(room.outline) == 3
    assert room._remove_corner(0) is False


def test_a_selected_paving_room_offers_grab_handles_in_its_shape(fp, scene):
    room = _drive(fp, scene)
    unselected = room.shape().boundingRect()
    room.setSelected(True)
    selected = room.shape().boundingRect()
    assert selected.width() > unselected.width()            # handles widen the shape


def test_an_edited_paving_room_still_round_trips(win):
    import FloorPlanner as fp
    room = fp.make_paving_polygon(
        win.scene, "DRIVEWAY",
        [QPointF(0, 0), QPointF(240, 0), QPointF(240, 120), QPointF(0, 120)],
        "asphalt")
    room._add_corner(1, QPointF(300, 60))
    room._move_corner(2, QPointF(260, 150))
    doc = design_from_scene(win).to_dict()
    assert not any(e.startswith("I11") for e in check(doc, deep=True))
    rd = next(r for r in doc["rooms"] if r.get("category") == "site")
    assert len(rd["outline"]) == 5
    assert all(e["wall"] is None for e in rd["outline"])


def test_a_site_room_paints_without_crashing(fp, scene):
    # the 2D fill reads config.SURFACE_C via rooms.py's star import; a missing
    # export NameErrors only when a site room actually PAINTS (not in the model
    # tests) -- this exercises that path for each surface and the no-surface case
    from PyQt6.QtGui import QImage, QPainter
    from PyQt6.QtWidgets import QStyleOptionGraphicsItem
    for surface in ("asphalt", "concrete", "gravel", "pavers", None):
        room = fp.make_paving_polygon(
            scene, "DRIVEWAY",
            [QPointF(0, 0), QPointF(240, 0), QPointF(240, 120), QPointF(0, 120)],
            surface)
        img = QImage(48, 48, QImage.Format.Format_ARGB32)
        p = QPainter(img)
        room.paint(p, QStyleOptionGraphicsItem(), None)   # must not raise
        p.end()


# -- R4 totals / R6 exports / R7 fixture ----------------------------------

FIXTURE = ROOT / "fixtures" / "site-paving.json"


def test_the_committed_fixture_has_a_driveway_and_a_sidewalk():
    doc = json.loads(FIXTURE.read_text())
    site = [r for r in doc["rooms"] if r.get("category") == "site"]
    surfaces = {(r.get("properties") or {}).get("surface") for r in site}
    assert {"asphalt", "concrete"} <= surfaces           # a driveway + a sidewalk
    assert not any(e.startswith("I11") for e in check(doc, deep=True))


def test_paving_area_is_excluded_from_the_finished_sqft_total(win):
    import FloorPlanner as fp
    win.open_document(json.loads(FIXTURE.read_text()), interactive=False)
    rooms = [it for it in win.scene.items() if isinstance(it, fp.RoomItem)]
    paving = sum(it.area_sqft for it in rooms if it.category == "site")
    finished = sum(it.area_sqft for it in rooms
                   if it.category != "site"
                   and it.properties.get("include_sqft", True))
    assert paving > 0 and finished == pytest.approx(500.0)   # HOUSE is 300x240
    if hasattr(win, "totals_label"):                         # the app's own label
        win._update_totals()
        assert "500" in win.totals_label.text()
        assert str(round(finished + paving)) not in win.totals_label.text()


def test_the_exporters_do_not_choke_on_a_site_room(tmp_path):
    doc = json.loads(FIXTURE.read_text())
    from floorplanner.export import fp2dxf
    fp2dxf.convert(doc, tmp_path)                            # DXF: must not raise
    assert list(tmp_path.glob("*.dxf"))
    pytest.importorskip("reportlab")
    from floorplanner.export.fp2pdf import convert as pdf_convert
    out = tmp_path / "site.pdf"
    pdf_convert(doc, out, {"title": "Site", "subtitle": "", "author": "t",
                           "assembly_note": "", "dim_note": ""})
    assert out.exists()
