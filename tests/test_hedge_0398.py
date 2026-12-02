"""0398 §3.3: the `hedge` wall type renders in 3D as a RUN OF LEAFY CLUMPS (the
stage-1 Mesh part's blob), not a smooth box -- a hedgerow. `fp3d.py` is loaded
by path (it imports neither Qt nor floorplanner)."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.viewer

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_hedge_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _doc(wtype):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": [{"id": "a", "x": 0.0, "y": 0.0},
                         {"id": "b", "x": 240.0, "y": 0.0}],
            "walls": [{"id": "w1", "level": "L1", "v1": "a", "v2": "b",
                       "type": wtype}],
            "rooms": [], "furnishings": [], "groups": []}


def _mesh(model, name):
    return next((m for m in model.meshes if m.name == name), None)


def test_a_hedge_builds_clumps_not_a_box(fp3d):
    hedge = _mesh(fp3d.build_model(_doc("hedge"), furnishings=False), "walls:hedge")
    assert hedge is not None, "no hedge mesh built"
    v = np.asarray(hedge.verts)
    f = np.asarray(hedge.faces)
    assert len(v) > 60, len(v)                   # a box is 8 verts; a hedge many
    assert len(f) % 20 == 0 and len(f) >= 40     # whole 20-facet icosa clumps
    assert tuple(hedge.color) == fp3d.WALL_C["hedge"]       # hedge green
    # a plain wall of the same run is still a box -- clumps are hedge-only
    wall = _mesh(fp3d.build_model(_doc("interior"), furnishings=False),
                 "walls:interior")
    assert len(np.asarray(wall.verts)) < 40, "a non-hedge wall must stay a box"


def test_the_hedge_runs_the_wall_and_caps_near_its_height(fp3d):
    v = np.asarray(_mesh(fp3d.build_model(_doc("hedge"), furnishings=False),
                         "walls:hedge").verts)
    assert v[:, 0].min() < 20 and v[:, 0].max() > 220       # spans the 0..240 run
    assert 40 <= v[:, 2].max() <= 72                        # ~48in + clump bulge


def test_the_hedge_mesh_is_deterministic(fp3d):
    def verts():
        return np.asarray(_mesh(fp3d.build_model(_doc("hedge"), furnishings=False),
                                "walls:hedge").verts)
    a, b = verts(), verts()
    assert len(a) and np.array_equal(a, b)       # same plan -> same mesh
