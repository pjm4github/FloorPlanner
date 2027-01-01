"""0492: a FENCE and a RAILING build as posts + rails + pickets/balusters in
3D, not a solid slab, and a gate opening is a gap the rails break across.

`fp3d.py` is loaded by path, like the other viewer tests."""
import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.viewer

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_fence_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _doc(wtype, gate=False):
    V = [{"id": "a", "x": 0.0, "y": 100.0}, {"id": "b", "x": 240.0, "y": 100.0}]
    ops = []
    if gate:
        ops = [{"id": "g1", "kind": "gate", "code": "4868", "door_type": "LH",
                "anchor": {"from": "v1", "offset_in": 96.0}}]
    wall = {"id": "w1", "level": "L1", "v1": "a", "v2": "b",
            "type": wtype, "openings": ops}
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": V, "walls": [wall], "rooms": [], "furnishings": [],
            "groups": [], "roofs": []}


def _mesh(model, name):
    return next((m for m in model.meshes if m.name == name), None)


@pytest.mark.parametrize("wtype", ["fence", "railing"])
def test_a_fence_or_railing_builds_posts_rails_and_pickets(fp3d, wtype):
    """It is many boxes (posts + two rails + a run of pickets/balusters), not
    one solid box of 8 vertices."""
    model = fp3d.build_model(_doc(wtype), furnishings=False, floors=False)
    mesh = _mesh(model, f"walls:{wtype}")
    assert mesh is not None, "the landscape wall built no mesh"
    # a single box is 8 verts; a fence/railing is a whole assembly
    assert len(mesh.verts) > 8 * 8, "a fence/railing must be more than a slab"
    # it rises to exactly its type height (a balcony railing caps at 36", sec 8.3)
    cap = fp3d.WALL_H[wtype]
    assert max(v[2] for v in mesh.verts) == pytest.approx(cap, abs=1e-6)
    assert min(v[2] for v in mesh.verts) >= -1e-6


def test_a_gate_opening_is_a_gap_in_the_fence(fp3d):
    """With a gate, fewer pickets stand -- the opening span carries none -- and
    the overall width is unchanged (the posts still reach the ends)."""
    solid = fp3d.build_model(_doc("fence"), furnishings=False, floors=False)
    gated = fp3d.build_model(_doc("fence", gate=True), furnishings=False,
                             floors=False)
    ms, mg = _mesh(solid, "walls:fence"), _mesh(gated, "walls:fence")
    assert len(mg.verts) < len(ms.verts), "the gate must remove pickets"
    # the run still spans end to end (a post stands at each end)
    assert max(v[0] for v in mg.verts) == pytest.approx(
        max(v[0] for v in ms.verts), abs=1.0)


def test_free_segments_splits_around_gaps(fp3d):
    assert fp3d._free_segments(100.0, []) == [(0.0, 100.0)]
    assert fp3d._free_segments(100.0, [(40.0, 60.0)]) == [(0.0, 40.0), (60.0, 100.0)]
    # a gap at the very start leaves only the tail
    assert fp3d._free_segments(100.0, [(0.0, 30.0)]) == [(30.0, 100.0)]
    # overlapping / unsorted gaps merge
    assert fp3d._free_segments(100.0, [(60.0, 80.0), (50.0, 70.0)]) == [
        (0.0, 50.0), (80.0, 100.0)]
