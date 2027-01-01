"""0493: the SAUNA is a parametric furnishing -- a wooden box lined with
horizontal teak boards, a 24" backless L-bench, a stone stove with glowing
rocks, and a door cut-out drawn in plan -- with LEFT/RIGHT swaps for the layout
and the door.

The pure-geometry tests import the calculator directly; the one 3D test loads
`fp3d.py` by path, like the other viewer tests."""
import importlib.util
import sys
from pathlib import Path

import pytest

from floorplanner import parametric
from floorplanner.parametric import sauna_geometry as sg

ROOT = Path(__file__).resolve().parents[1]


# -- registration / parameters ---------------------------------------------

def test_the_sauna_is_a_registered_parametric_kind():
    assert parametric.is_parametric("sauna")
    kind = parametric.get("sauna")
    assert kind.kind == "sauna"
    names = {s.key for s in kind.specs()}
    # the two swaps are exposed as the enum choices his spec asks for
    assert {"layout_hand", "door_side"} <= names
    assert {"width_in", "depth_in", "height_in", "door_width_in"} <= names


def test_the_footprint_is_the_box_and_normalize_clamps():
    assert sg.footprint({}) == (72.0, 72.0)
    assert sg.normalize_state({})["bench_height_in"] == 24.0   # backless bench
    assert sg.normalize_state({})["door_width_in"] == 48.0     # his 48" door
    st = sg.normalize_state({"width_in": 10.0, "height_in": 999.0,
                             "layout_hand": "bogus"})
    assert st["width_in"] == sg.MIN_W_IN           # clamped up
    assert st["height_in"] == sg.MAX_H_IN          # clamped down
    assert st["layout_hand"] == "right"            # bad enum -> default


# -- the plan symbol shows the door opening --------------------------------

def _front_edge_lines(prims):
    """The outline segments lying on the FRONT edge (f == 0)."""
    out = []
    for p in prims:
        if p[0] == "line":
            _, x0, f0, x1, f1 = p
            if abs(f0) < 1e-6 and abs(f1) < 1e-6:
                out.append((min(x0, x1), max(x0, x1)))
    return out


def test_the_plan_symbol_breaks_the_front_wall_for_the_door():
    st = sg.normalize_state({})
    prims = sg.plan_prims(st)
    fronts = _front_edge_lines(prims)
    assert len(fronts) == 2, "the front wall must be two segments around a gap"
    # the gap between the two front segments is the door, ~48" wide
    gap_lo = min(max(a, b) for a, b in fronts)
    gap_hi = max(min(a, b) for a, b in fronts)
    assert gap_hi - gap_lo == pytest.approx(st["door_width_in"], abs=1e-6)
    # the door is a plain OPENING -- no swing arc, no leaf (the sauna is
    # enclosed by the room walls)
    assert not any(p[0] == "dline" for p in prims), "the opening draws no swing"


def test_the_door_defaults_opposite_the_bench():
    g = sg.layout(sg.normalize_state({}))      # bench right, door left
    assert g["bench_sign"] > 0 and g["door_sign"] < 0
    assert g["door_cx"] < 0


# -- the two LEFT/RIGHT swaps mirror ----------------------------------------

def _cx(box):
    return (box[0] + box[1]) / 2


def test_the_layout_swap_mirrors_the_bench_and_stove():
    r = sg.layout(sg.normalize_state({"layout_hand": "right"}))
    le = sg.layout(sg.normalize_state({"layout_hand": "left"}))
    # the side bench and the stove sit on opposite sides of centre
    assert _cx(r["side_bench"]) > 0 > _cx(le["side_bench"])
    assert _cx(r["stove"]) == pytest.approx(-_cx(le["stove"]), abs=1e-6)
    # the back bench spans the full inner width either way
    assert r["back_bench"][0] == pytest.approx(le["back_bench"][0], abs=1e-6)


def test_the_door_swap_mirrors_the_opening():
    le = sg.layout(sg.normalize_state({"door_side": "left"}))
    r = sg.layout(sg.normalize_state({"door_side": "right"}))
    assert le["door_cx"] == pytest.approx(-r["door_cx"], abs=1e-6)
    assert le["door_cx"] < 0 < r["door_cx"]


# -- the 3D parts -----------------------------------------------------------

def test_parts_cover_the_box_bench_stove_and_glowing_rocks():
    g = sg.parts_3d(sg.normalize_state({}))
    assert len(g["walls"]) == 5          # back, 2 sides, front split by the door
    assert g["boards"] and all(t in ("light", "dark") for _b, t in g["boards"])
    assert g["bench"] and g["stove"] and g["stones"] and g["rocks"]
    assert g["glow"] is not None and len(g["glow"]) == 3
    # the boards line the inner faces up toward the wall height
    top = max(b[5] for b, _t in g["boards"])
    assert top == pytest.approx(84.0, abs=sg.BOARD_H)


# -- 3D build (fp3d loaded by path) -----------------------------------------

@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_sauna_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _doc(state=None):
    fu = {"id": "s1", "kind": "sauna", "pos": [100.0, 100.0], "level": "L1",
          "rotation": 0.0}
    if state is not None:
        fu["state"] = state
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": [], "walls": [], "rooms": [], "furnishings": [fu],
            "groups": [], "roofs": []}


@pytest.mark.viewer
def test_the_sauna_builds_teak_walls_a_stove_and_a_glow_light(fp3d):
    model = fp3d.build_model(_doc(), floors=False, roofs=False)
    names = {m.name for m in model.meshes}
    # the wood box + the tinted teak courses + the ember rocks each draw
    assert "furnishings:wood" in names
    assert any(n.startswith("furnishings:wood#") for n in names), "teak boards"
    assert "furnishings:lamp#ff6a2a" in names, "the glowing rocks"
    # the glowing rocks emit a warm point light
    warm = [L for L in model.lights
            if L["colour"][0] > 0.9 and L["colour"][2] < 0.3]
    assert warm, "the stove rocks must cast a warm glow"
    assert warm[0]["id"] == "s1"
