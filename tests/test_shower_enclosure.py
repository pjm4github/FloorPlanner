"""0435: the parametric shower enclosure (shared by the standalone showers and
the wet room).

Pure geometry (Qt-free): builds a `shower` fixture's parts from a normalized
state and checks the structure the 3D builder will mesh -- walls tiled vs glass
per `walls`, the head, the door, the bench, and the `hand`ed opening.
"""
import pytest

import floorplanner.parametric.cabinet_geometry as cg

pytestmark = pytest.mark.geometry

SHOWERS = ("shower", "walk_in_shower", "glass_shower")


def _build(preset="shower", **over):
    st = cg.normalize_state({"model": "shower", **over}, cg.PRESETS[preset])
    return st, cg.cabinet_parts(st)


def _names(parts):
    return {p.name for p in parts}


def _by_role(parts, role):
    return {p.name for p in parts if p.role == role}


def _xmid(part):
    xs = [vx for vx, _vf in part.quad]
    return (min(xs) + max(xs)) / 2.0


# -- registration --------------------------------------------------------

@pytest.mark.parametrize("preset", SHOWERS)
def test_showers_are_shower_fixtures(preset):
    p = cg.PRESETS[preset]
    assert p["type"] == "fixture" and p["model"] == "shower"


@pytest.mark.parametrize("preset", SHOWERS)
def test_every_shower_builds_real_prisms(preset):
    _st, parts = _build(preset)
    assert parts, f"{preset} produced no parts"
    for p in parts:
        assert p.z1 > p.z0, f"{preset}/{p.name} is flat"
        assert len(p.quad) >= 3, f"{preset}/{p.name} is not a polygon"


# -- the back is always the tiled plumbing wall, with the valve ----------

@pytest.mark.parametrize("walls", [k for k, _l in cg.SHOWER_WALLS])
def test_back_wall_is_always_tiled(walls):
    _st, parts = _build(walls=walls)
    tiled = _by_role(parts, "surround")
    assert "wall-back" in tiled, f"{walls}: back wall not tiled"


@pytest.mark.parametrize("walls", [k for k, _l in cg.SHOWER_WALLS])
def test_valve_is_on_the_back(walls):
    _st, parts = _build(walls=walls)
    hw = _by_role(parts, "hardware")
    assert {"valve", "valve-handle"} <= hw


# -- walls: which sides are tiled vs glass -------------------------------

def test_alcove_has_three_tiled_walls_and_a_glass_front():
    _st, parts = _build("shower", walls="alcove")
    n = _names(parts)
    assert {"wall-left", "wall-right"} <= n          # both sides tiled
    assert not ({"glass-left", "glass-right"} & n)   # neither side glass
    assert any(x.startswith("glass-front") or x == "door" for x in n)


def test_glass_walls_has_glass_on_both_sides():
    _st, parts = _build("glass_shower", walls="glass")
    glass = _by_role(parts, "glass")
    assert {"glass-left", "glass-right"} <= glass
    assert not ({"wall-left", "wall-right"} & _names(parts))


def test_corner_has_one_tiled_and_one_glass_side():
    _st, parts = _build("walk_in_shower", walls="corner")
    n = _names(parts)
    assert ("wall-left" in n) ^ ("wall-right" in n)      # exactly one tiled side
    assert ("glass-left" in n) ^ ("glass-right" in n)    # exactly one glass side


# -- hand places the opening -------------------------------------------

def test_hand_places_the_opening_and_the_glass_side():
    # hand=left -> the opening (and, in a corner, the glass side) is toward -x
    _st, pl = _build("walk_in_shower", walls="corner", hand="left", door="pivot")
    _st, pr = _build("walk_in_shower", walls="corner", hand="right", door="pivot")
    door_l = next(p for p in pl if p.name == "door")
    door_r = next(p for p in pr if p.name == "door")
    assert _xmid(door_l) < 0 < _xmid(door_r)
    glass_l = {p.name for p in pl if p.role == "glass"}
    glass_r = {p.name for p in pr if p.role == "glass"}
    assert "glass-left" in glass_l and "glass-right" in glass_r


# -- the door ----------------------------------------------------------

def test_door_none_has_no_door():
    _st, parts = _build(door="none")
    assert "door" not in _names(parts)


def test_pivot_door_has_hinge_and_pull():
    _st, parts = _build(door="pivot")
    assert {"door", "door-hinge", "door-pull"} <= _names(parts)


def test_slider_door_runs_on_a_rail():
    _st, parts = _build(door="slider")
    n = _names(parts)
    assert {"door", "slide-rail"} <= n


# -- the head ----------------------------------------------------------

def test_wall_head():
    _st, parts = _build(head="wall")
    n = _names(parts)
    assert "wall-head" in n and "rain-head" not in n


def test_rain_head():
    _st, parts = _build(head="rain")
    n = _names(parts)
    assert "rain-head" in n and "wall-head" not in n


def test_both_heads():
    _st, parts = _build(head="both")
    assert {"wall-head", "rain-head"} <= _names(parts)


# -- the bench ---------------------------------------------------------

def test_bench_only_when_asked():
    _st, off = _build("shower", bench=False)
    assert "bench" not in _names(off)
    _st, on = _build("shower", bench=True)
    assert "bench" in _names(on)


def test_bench_is_on_the_tiled_closed_side():
    # hand=left opens toward -x, so the tiled side (and bench) is toward +x
    _st, parts = _build("walk_in_shower", walls="corner", hand="left", bench=True)
    bench = next(p for p in parts if p.name == "bench")
    assert _xmid(bench) > 0


# -- size: the default preset footprint must survive normalize ---------
# (the generator validates the cabinet preset footprint against the catalog)

@pytest.mark.parametrize("preset,wd", [
    ("shower", (36.0, 36.0)), ("walk_in_shower", (60.0, 42.0)),
    ("glass_shower", (60.0, 48.0))])
def test_default_footprint_is_preserved(preset, wd):
    st, _ = _build(preset)
    assert (st["width_in"], st["depth_in"]) == wd
    assert st["height_in"] == 78.0


def test_size_is_clamped_to_a_usable_stall():
    st, _ = _build("shower", width_in=8.0, depth_in=200.0, height_in=40.0)
    assert st["width_in"] == 30.0          # floored
    assert st["depth_in"] == 72.0          # capped
    assert st["height_in"] == 72.0         # floored


# -- the dialog: a double-click opens parameters, the plan icon stays ----
# (the reason the showers became fixtures at all -- they used to open nothing)

@pytest.mark.parametrize("preset", SHOWERS)
def test_double_click_opens_a_parameter_dialog(preset):
    from floorplanner.parametric.cabinets import CabinetKind
    kind = CabinetKind(preset)
    labels = [s.label for s in kind.specs()]
    assert {"Walls", "Shower head", "Door", "Bench"} <= set(labels)


@pytest.mark.parametrize("preset", SHOWERS)
def test_shower_keeps_its_catalog_plan_icon(preset):
    from floorplanner.parametric.cabinets import CabinetKind
    kind = CabinetKind(preset)
    st = cg.normalize_state({"model": "shower"}, cg.PRESETS[preset])
    assert kind.plan_symbol(st) is None     # None -> the SVG plan symbol is kept
