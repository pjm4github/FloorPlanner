"""0434: the freestanding soaker tub (new) and the reworked walk-in tub.

Pure geometry (Qt-free): builds a bathtub fixture's parts for each tub style
from a normalized state and checks the structure the 3D builder will mesh.
"""
import pytest

import floorplanner.parametric.cabinet_geometry as cg

pytestmark = pytest.mark.geometry

PRE = cg.PRESETS["bathtub"]


def _build(style, **over):
    st = cg.normalize_state({"model": "bathtub", "tub_style": style, **over}, PRE)
    return st, cg.cabinet_parts(st)


def _names(parts):
    return {p.name for p in parts}


def test_soaker_is_a_tub_style():
    assert ("soaker", "Freestanding soaker") in cg.TUB_STYLES
    st, _ = _build("soaker")
    assert st["tub_style"] == "soaker"


@pytest.mark.parametrize("style", [k for k, _l in cg.TUB_STYLES])
def test_every_tub_style_builds_real_prisms(style):
    _st, parts = _build(style)
    assert parts, f"{style} produced no parts"
    for p in parts:
        assert p.z1 > p.z0, f"{style}/{p.name} is flat"
        assert len(p.quad) >= 3, f"{style}/{p.name} is not a polygon"


def test_soaker_is_a_freestanding_oval_with_filler_and_temp_control():
    st, parts = _build("soaker")
    n = _names(parts)
    assert any(x.startswith("shell-") for x in n)       # the oval vessel wall
    assert {"plinth", "floor", "drain"} <= n            # sits on a plinth
    assert {"filler-riser", "filler-spout"} <= n        # a floor-standing filler
    assert "temp-control" in n                          # his "temperature control"
    assert "hand-shower" in n
    # the slipper back rises well above the rim
    top = max(p.z1 for p in parts if p.name.startswith("shell-"))
    assert top > st["height_in"] + 8.0


def test_soaker_depth_is_floored():
    st, _ = _build("soaker", height_in=10.0)
    assert st["height_in"] >= cg.SOAKER_H


def test_walk_in_matches_the_drawing():
    st, parts = _build("walk_in")
    n = _names(parts)
    assert st["height_in"] >= 40.0                      # his 40 in shell
    assert {"seat", "seat-back"} <= n                   # the molded seat + back
    assert {"wall-door-a", "wall-door-b", "door-sill", "door"} <= n
    assert "temp-control" in n
    assert {"grab-bar-wall", "grab-bar-head"} <= n
    # the step-in sill sits above the tub floor
    sill = next(p for p in parts if p.name == "door-sill")
    floor = next(p for p in parts if p.name == "floor")
    assert sill.z1 > floor.z1


def test_walk_in_width_is_floored():
    st, _ = _build("walk_in", width_in=24.0)
    assert st["width_in"] >= 30.0


def test_walk_in_door_is_on_the_open_side():
    # wall along the left -> the door (open side) is on the right (+x), and vice versa
    _l, pl = _build("walk_in", hand="left")
    _r, pr = _build("walk_in", hand="right")
    dl = next(p for p in pl if p.name == "door")
    dr = next(p for p in pr if p.name == "door")
    cx_l = sum(x for x, _f in dl.quad) / len(dl.quad)
    cx_r = sum(x for x, _f in dr.quad) / len(dr.quad)
    assert cx_l > 0.0 and cx_r < 0.0
