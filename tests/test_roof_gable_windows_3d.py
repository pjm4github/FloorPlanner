"""0484 (Patrick 2026-12-22): a plain roof's own gable-end window is CUT into
the gable WALL that climbs to the rake, the same way a dormer's face window is.
The gable triangle in 3D is the house wall climbing to the ridge (the roof does
not close the end with roof material), so the roof-owned opening is projected
into that wall as a climb-band void -- reusing the dormer `face_cuts_out`
pipeline. A ray through the gable wall misses where the window is and hits where
the gable is solid.

0487 (Patrick 2026-12-22): the 2026-10-06 ruling is lifted -- a plain roof now
builds its OWN gable-end wall where NO exterior wall climbs there (an interior
or open end, as in his Wiscaway centre roof), uniform with the dormer face. The
roof closes the end and cuts its own window into that face. Where an exterior
wall IS aligned under the end, the roof still yields to it (the 0484 path above).
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.walls

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_gable_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# a plain rectangle x in [0,400], y in [0,200]; ridge E-W at y=100, so the two
# GABLE ends are the N-S walls at x=0 and x=400. Front (marker end 1) = east.
_V = [{"id": "A", "x": 0.0, "y": 0.0}, {"id": "B", "x": 400.0, "y": 0.0},
      {"id": "C", "x": 400.0, "y": 200.0}, {"id": "D", "x": 0.0, "y": 200.0}]


def _wall(i, a, b):
    return {"id": f"w{i}", "level": "L1", "v1": a, "v2": b, "type": "exterior",
            "thickness_in": 6.0, "height_in": 96.0, "openings": []}


_WALLS = [_wall(0, "A", "B"), _wall(1, "B", "C"), _wall(2, "C", "D"), _wall(3, "D", "A")]
_ROOM = {"id": "r1", "level": "L1", "poly": ["A", "B", "C", "D"], "category": "interior"}
_ROOF = {"id": "rf1", "level": "L1", "ridge": [[0.0, 100.0], [400.0, 100.0]],
         "eaves_h_in": 96.0, "ridge_h_in": 200.0, "overhang_in": [0.0, 0.0],
         "span_in": [100.0, 100.0], "eaves_bind": "manual", "gable": [True, True],
         "marker_end": 1}
# 60 wide x 40 tall, centred on the ridge, sill 120 -> 120..160 (above the 96
# plate, inside the gable triangle); in plan it spans y 70..130 at x=400.
_GW = {"id": "gw1", "kind": "window", "wall": "gable_front", "code": "6040",
       "anchor": {"from": "center", "offset_in": 0.0}, "sill_in": 120.0}


def _doc(openings):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": _V, "walls": _WALLS, "rooms": [_ROOM],
            "furnishings": [], "groups": [], "roofs": [dict(_ROOF, openings=list(openings))]}


def _hits(mesh, a, b):
    verts, faces = mesh.verts, mesh.faces
    a = np.array(a, float)
    b = np.array(b, float)
    d = b - a
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    e1, e2 = v1 - v0, v2 - v0
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = a - v0
    u = np.einsum("ij,ij->i", tv, pv) * inv
    q = np.cross(tv, e1)
    w = np.einsum("j,ij->i", d, q) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9) & (t >= 0) & (t <= 1)
    return int(hit.sum())


def _ray(z):
    """Through the EAST gable wall (doc x=400) at y=100 (world y=-100), height z."""
    return (390.0, -100.0, z), (410.0, -100.0, z)


def _east_wall(model):
    return next(m for m in model.meshes if m.name == "walls:exterior")


def test_a_gable_window_is_cut_into_the_climbing_gable_wall(fp3d):
    with_w = _east_wall(fp3d.build_model(_doc([_GW]), furnishings=False, floors=False))
    without = _east_wall(fp3d.build_model(_doc([]), furnishings=False, floors=False))
    # a ray at window height passes clean THROUGH the hole, but hits the solid
    # gable there when the window is absent
    assert _hits(without, *_ray(140.0)) > 0, "the gable should be solid with no window"
    assert _hits(with_w, *_ray(140.0)) == 0, "the window was not cut into the gable wall"


def test_the_gable_is_solid_above_the_head_and_below_the_plate(fp3d):
    with_w = _east_wall(fp3d.build_model(_doc([_GW]), furnishings=False, floors=False))
    assert _hits(with_w, *_ray(180.0)) > 0, "above the head should be solid gable"
    assert _hits(with_w, *_ray(80.0)) > 0, "below the plate should be solid wall"


# 0487: the same plan with the EAST gable wall (w1, B-C) removed -- an OPEN
# gable end, no exterior wall climbing there. The roof must build its own gable
# face and cut its own window into it.
_WALLS_OPEN_EAST = [_wall(0, "A", "B"), _wall(2, "C", "D"), _wall(3, "D", "A")]


def _doc_open(openings):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": _V, "walls": _WALLS_OPEN_EAST, "rooms": [_ROOM],
            "furnishings": [], "groups": [],
            "roofs": [dict(_ROOF, openings=list(openings))]}


def test_a_roof_over_an_open_gable_end_builds_its_own_gable_wall(fp3d):
    # no exterior wall at x=400, yet the end is closed by the roof's own gable
    solid = _east_wall(fp3d.build_model(_doc_open([]), furnishings=False, floors=False))
    assert _hits(solid, *_ray(140.0)) > 0, "the roof did not close the open gable end"
    assert _hits(solid, *_ray(180.0)) > 0, "the roof gable should be solid above the window band"


def test_a_roof_cuts_its_own_window_into_the_gable_wall_it_builds(fp3d):
    with_w = _east_wall(fp3d.build_model(_doc_open([_GW]), furnishings=False, floors=False))
    without = _east_wall(fp3d.build_model(_doc_open([]), furnishings=False, floors=False))
    # the window is a clean hole in the roof-built gable; solid without it
    assert _hits(without, *_ray(140.0)) > 0, "the roof-built gable should be solid here"
    assert _hits(with_w, *_ray(140.0)) == 0, "the window was not cut into the roof-built gable"
    assert _hits(with_w, *_ray(180.0)) > 0, "above the head should stay solid gable"


# 0490 (Patrick 2026-12-22, his Wiscaway CENTRE roof): a gable end PARTLY over a
# wall. The east gable (x=400) is walled only on its SOUTH half (B->E, y 0..100);
# its NORTH half (y 100..200) is open, so the roof builds its OWN gable there. The
# roof's own gable face must be FLUSH with the climbing wall it meets -- centred on
# the gable line, not extruded a full wall inward, which left a ~t/2 vertical SEAM.
_VE = _V + [{"id": "E", "x": 400.0, "y": 100.0}]
_WALLS_HALF_EAST = [_wall(0, "A", "B"), _wall(1, "B", "E"), _wall(2, "C", "D"), _wall(3, "D", "A")]


def _doc_half(openings):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": _VE, "walls": _WALLS_HALF_EAST, "rooms": [_ROOM],
            "furnishings": [], "groups": [],
            "roofs": [dict(_ROOF, openings=list(openings))]}


def _outer_x(mesh, y, z, x0=410.0):
    """The outermost (largest-x) face of the east gable on a ray fired inward
    (-x) from x0 at world (x0, -y, z); None if the ray hits nothing."""
    verts, faces = mesh.verts, mesh.faces
    a = np.array([x0, -y, z], float)
    d = np.array([-1.0, 0.0, 0.0], float)
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    e1, e2 = v1 - v0, v2 - v0
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = a - v0
    u = np.einsum("ij,ij->i", tv, pv) * inv
    q = np.cross(tv, e1)
    w = np.einsum("j,ij->i", d, q) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9) & (t >= 0) & (t <= 40)
    ts = t[hit]
    return None if ts.size == 0 else x0 - float(ts.min())


def test_the_roof_gable_is_flush_with_the_climbing_wall_no_seam(fp3d):
    ext = _east_wall(fp3d.build_model(_doc_half([]), furnishings=False, floors=False))
    walled = _outer_x(ext, 50.0, 140.0)    # south half: the climbing house wall
    opened = _outer_x(ext, 150.0, 140.0)   # north half: the roof's own gable face
    assert walled is not None, "the climbing gable wall is missing on the walled half"
    assert opened is not None, "the roof did not close the open half of the gable"
    # flush: no ~t/2 (3in) step between the walled and roof-built parts of one end
    assert abs(walled - opened) < 1.0, (
        f"seam: walled outer x={walled} vs roof-built x={opened} "
        f"(step {abs(walled - opened):.2f}in)")
