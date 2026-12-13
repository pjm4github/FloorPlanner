"""0436: the wet room -- a self-contained composite bathroom furnishing (the
shared glass-enclosure engine plus a freestanding tub).

Pure geometry (Qt-free): builds the `wet_room` fixture's parts from a
normalized state and checks the structure the 3D builder will mesh -- one FIXED
wall plus three tuneable walls, each tile / glass / fiberglass panel; the door
opening cut in a tuneable wall; the shower head on the fixed wall and the valve
on a non-glass wall; the freestanding tub; and the plan symbol with its blue
fixed-wall marker.
"""
import pytest

import floorplanner.parametric.cabinet_geometry as cg

pytestmark = pytest.mark.geometry

SIDES = ("front", "back", "left", "right")


def _build(**over):
    st = cg.normalize_state({"model": "wet_room", **over}, cg.PRESETS["wet_room"])
    return st, cg.cabinet_parts(st)


def _names(parts):
    return {p.name for p in parts}


def _by_role(parts, role):
    return {p.name for p in parts if p.role == role}


# -- registration + a solid body ----------------------------------------

def test_wet_room_is_a_fixture_preset():
    p = cg.PRESETS["wet_room"]
    assert p["type"] == "fixture" and p["model"] == "wet_room"


def test_wet_room_builds_real_prisms():
    _st, parts = _build()
    assert parts
    for p in parts:
        assert p.z1 > p.z0, f"{p.name} is flat"
        assert len(p.quad) >= 3, f"{p.name} is not a polygon"


def test_default_footprint_is_preserved():
    # the generator validates the preset footprint/height against the catalog
    st, _ = _build()
    assert (st["width_in"], st["depth_in"], st["height_in"]) == (96.0, 66.0, 90.0)


def test_there_is_a_tiled_floor_and_a_drain():
    _st, parts = _build()
    assert "floor" in _by_role(parts, "surround")
    assert "floor-drain" in _by_role(parts, "hardware")


# -- the four walls, each picked by TYPE (tile / glass / panel) ----------

@pytest.mark.parametrize("side", SIDES)
def test_each_wall_type_picks_its_material(side):
    # keep the door off this side so the wall is drawn whole
    dside = "front" if side != "front" else "left"
    kw = dict(fixed_side="back", door_side=dside)
    _s, p_tile = _build(**kw, **{"type_" + side: "tile"})
    _s, p_glass = _build(**kw, **{"type_" + side: "glass"})
    _s, p_panel = _build(**kw, **{"type_" + side: "panel"})
    assert f"wall-{side}" in _by_role(p_tile, "surround")
    assert f"wall-{side}" in _by_role(p_glass, "glass")
    assert f"wall-{side}" in _by_role(p_panel, "panel")


def test_there_is_no_open_wall_state():
    # the revised model dropped "open": every wall is always drawn
    _st, parts = _build(fixed_side="back", door_side="front")
    n = _names(parts)
    assert {"wall-back", "wall-left", "wall-right"} <= n


def test_a_fiberglass_panel_has_a_material():
    st, _ = _build(type_left="panel")
    assert cg.resolve_materials(st).get("panel")


@pytest.mark.parametrize("wtype", ["tile", "glass", "panel"])
def test_every_wall_type_builds_clean(wtype):
    _s, parts = _build(fixed_side="back", door_side="front", type_front=wtype,
                       type_back=wtype, type_left=wtype, type_right=wtype)
    assert parts


# -- one fixed wall + three tuneable; the door opens in a tuneable wall --

def test_the_door_cuts_an_opening_into_a_tuneable_wall():
    _st, parts = _build(fixed_side="back", door_side="left", type_left="tile")
    n = _names(parts)
    assert {"wall-left-a", "wall-left-b"} <= n
    assert "wall-left" not in n          # the whole wall is not drawn


def test_the_door_never_opens_in_the_fixed_wall():
    # asking for the door on the fixed wall moves it to a tuneable wall
    st, parts = _build(fixed_side="front", door_side="front")
    assert st["door_side"] != "front"
    assert "wall-front" in _names(parts)  # the fixed wall stays whole


# -- the door drawn by the item -----------------------------------------

def test_doorway_is_an_opening_with_a_sill_and_no_leaf():
    _st, parts = _build(fixed_side="back", door_side="front", door_type="doorway")
    n = _names(parts)
    assert "sill-front" in n
    assert "door" not in n               # a doorway has no leaf


@pytest.mark.parametrize("dt", ["left_hand", "right_hand"])
def test_a_hinged_glass_door_has_a_glass_leaf_and_a_pull(dt):
    _st, parts = _build(fixed_side="back", door_side="front", type_front="glass",
                        door_type=dt)
    assert "door" in _by_role(parts, "glass")
    assert "door-pull" in _by_role(parts, "hardware")


def test_a_door_in_a_tiled_wall_is_a_solid_panel_leaf():
    _st, parts = _build(fixed_side="back", door_side="left", type_left="tile",
                        door_type="left_hand")
    assert "door" in _by_role(parts, "panel")


def test_a_slider_in_a_glass_wall_is_a_glass_panel():
    _st, parts = _build(fixed_side="back", door_side="front", type_front="glass",
                        door_type="slider")
    assert "door" in _by_role(parts, "glass")


# -- the shower head (fixed wall) + the valve (a non-glass wall) ----------

def test_wall_head():
    _st, parts = _build(head_wall=True, head_rain=False, head_rinse=False)
    n = _names(parts)
    assert "wall-head" in n and "rain-head" not in n


def test_rain_head():
    _st, parts = _build(head_wall=False, head_rain=True, head_rinse=False)
    n = _names(parts)
    assert "rain-head" in n and "wall-head" not in n


def test_each_head_is_independent():
    # only the rinse is on: no wall or rain head
    _st, parts = _build(head_wall=False, head_rain=False, head_rinse=True)
    n = _names(parts)
    assert "rinse-head" in n
    assert "wall-head" not in n and "rain-head" not in n


def test_all_three_pieces_and_a_valve():
    _st, parts = _build(head_wall=True, head_rain=True, head_rinse=True)
    n = _names(parts)
    assert {"wall-head", "rain-head", "rinse-head",
            "valve", "valve-handle"} <= n


def test_each_shower_piece_is_its_own_checkable_group():
    from floorplanner.parametric.cabinets import CabinetKind
    specs = {s.key: s for s in CabinetKind("wet_room").specs()}
    for key in ("head_wall", "head_rain", "head_rinse"):
        assert specs[key].kind == "bool" and specs[key].group_toggle


def test_a_piece_carries_its_own_offset_and_height():
    # the wall head rides the fixed wall at its own offset / height
    st, parts = _build(fixed_side="left", head_wall=True, wall_offset_in=20.0,
                       wall_height_in=76.0)
    arm = next(p for p in parts if p.name == "wall-arm")
    xs = [vx for vx, _vf in arm.quad]
    # 0442: mounts on the room-side face of the 3"-thick left wall (not the
    # footprint edge), then projects inward into the room
    assert min(xs) == pytest.approx(-st["width_in"] / 2.0 + 3.0, abs=0.6)
    assert arm.z1 <= 76.5 + 1e-6            # near the chosen height


def test_the_control_valve_never_rides_a_glass_wall():
    st, _ = _build(control_side="front", type_front="glass")
    assert st["type_" + st["control_side"]] != "glass"


# -- 0441: the trim reads as real fixtures ------------------------------

def test_the_rain_head_hangs_from_the_ceiling_on_a_drop_pipe():
    # the rain head is fed by a pipe that reaches (near) the ceiling, not an
    # arm out of the wall -- Patrick, 2026-12-13
    st, parts = _build(head_rain=True, rain_height_in=80.0)
    pipe = next(p for p in parts if p.name == "rain-pipe")
    assert pipe.z1 >= st["height_in"] - 1.0           # top is at the ceiling
    assert pipe.z0 < st["height_in"] - 2.0            # drops to the head


def test_the_hand_rinse_has_a_draped_hose():
    _st, parts = _build(head_rinse=True)
    assert any(p.name == "rinse-hose" for p in parts)
    assert any(p.name == "rinse-bracket" for p in parts)


def test_the_wall_head_sits_on_an_elbow():
    # the arm touches the wall; the neck bends DOWN below it to the head
    _st, parts = _build(head_wall=True, wall_height_in=62.0)
    arm = next(p for p in parts if p.name == "wall-arm")
    neck = next(p for p in parts if p.name == "wall-neck")
    assert neck.z0 < arm.z0                            # the neck drops below


# -- the half wall on the door wall -------------------------------------

def test_the_half_wall_is_absent_unless_switched_on():
    _st, off = _build(half_wall=False)
    assert "half-wall" not in _names(off)
    _st2, on = _build(half_wall=True, door_side="front", fixed_side="back")
    assert "half-wall" in _names(on)


def test_the_half_wall_is_a_tiled_partial_height_wall_on_the_door_wall():
    st, parts = _build(half_wall=True, door_side="front", fixed_side="back",
                       half_wall_height_in=40.0, half_wall_width_in=48.0,
                       half_wall_offset_in=0.0, type_front="glass")
    hw = next(p for p in parts if p.name == "half-wall")
    assert hw.role == "surround"                 # tiled
    assert hw.z0 == 0.0 and hw.z1 <= 40.5        # partial height, from the floor
    # it sits on the FRONT (door) wall: its plan faces hug f = 0
    assert min(vf for _vx, vf in hw.quad) <= 1e-6
    # ... at a standard plumbing thickness (~5.5 in), not a thin glass line
    assert max(vf for _vx, vf in hw.quad) >= 5.0


def test_the_half_wall_draws_a_filled_panel_in_the_plan():
    on = cg.wet_room_plan(cg.normalize_state(
        {"model": "wet_room", "half_wall": True, "door_side": "front",
         "fixed_side": "back"}, cg.PRESETS["wet_room"]))
    assert any(p[0] == "poly" and p[1] == "panel" for p in on)
    off = cg.wet_room_plan(cg.normalize_state(
        {"model": "wet_room", "half_wall": False}, cg.PRESETS["wet_room"]))
    assert not any(p[0] == "poly" and p[1] == "panel" for p in off)


# -- no built-in tub: the wet room is shower-only (2026-12-13) -----------

def test_the_wet_room_has_no_built_in_tub():
    # the tub was removed entirely -- the on/off toggle kept leaking a tub into
    # the 3D build, so a tub is placed as a separate furnishing now (Patrick)
    st, parts = _build()
    assert not any("tub" in p.name for p in parts)       # no tub solids built
    plan = cg.wet_room_plan(st)
    assert not any(p[0] == "poly" and p[1] == "solid" for p in plan)  # no tub oval


# -- 0441: the finish selector, the round control, and the drain --------

def test_the_fixture_finish_selects_the_trim_material():
    for fin, mat in (("chrome", "fx_chrome"), ("gold", "fx_gold"),
                     ("brushed_nickel", "fx_nickel"),
                     ("black_matte", "fx_black_matte")):
        st, _ = _build(fixture_finish=fin)
        assert cg.resolve_materials(st)["chrome"] == mat


def test_the_control_is_a_round_two_part_valve():
    _st, parts = _build()
    n = _names(parts)
    assert {"valve-plate", "valve", "valve-handle",
            "valve-knob", "valve-lever"} <= n


def test_the_drain_is_a_round_point_or_a_wall_strip():
    _st, pt_parts = _build(drain_type="point")
    point = next(p for p in pt_parts if p.name == "floor-drain")
    pxs = [x for x, _f in point.quad]
    assert max(pxs) - min(pxs) < 4.0                      # a small round point
    st, strip = _build(drain_type="strip", drain_length_in=48.0,
                       fixed_side="back", width_in=90.0)
    line = next(p for p in strip if p.name == "floor-drain")
    lxs = [x for x, _f in line.quad]
    assert max(lxs) - min(lxs) == pytest.approx(48.0, abs=0.5)   # runs the wall


def test_the_strip_drain_draws_a_panel_in_the_plan():
    strip = cg.wet_room_plan(_build(drain_type="strip")[0])
    assert any(p[0] == "poly" and p[1] == "drain" for p in strip)
    point = cg.wet_room_plan(_build(drain_type="point")[0])
    assert not any(p[0] == "poly" and p[1] == "drain" for p in point)
    assert any(p[0] == "dot" for p in point)             # a round point instead


def test_the_strip_drain_offset_shifts_it_along_the_wall():
    def midx(parts):
        dr = next(p for p in parts if p.name == "floor-drain")
        xs = [x for x, _f in dr.quad]
        return (min(xs) + max(xs)) / 2.0
    _c, centred = _build(drain_type="strip", drain_length_in=36.0,
                         fixed_side="back", width_in=96.0)
    _s, shifted = _build(drain_type="strip", drain_length_in=36.0,
                         drain_offset_in=18.0, fixed_side="back", width_in=96.0)
    assert abs(midx(shifted) - midx(centred)) == pytest.approx(18.0, abs=0.5)


def test_the_strip_drain_offset_cannot_push_it_off_the_wall():
    st = cg.normalize_state(
        {"model": "wet_room", "drain_type": "strip", "drain_length_in": 36.0,
         "drain_offset_in": 999.0, "fixed_side": "back", "width_in": 96.0},
        cg.PRESETS["wet_room"])
    assert st["drain_offset_in"] == (96.0 - 36.0) / 2.0   # clamped to the edge


def test_the_control_default_does_not_sit_on_the_hand_rinse():
    # 0442: both used to default to offset 30 / height 48, which buried the
    # valve directly behind the hand-rinse handset in the 3D view (Patrick)
    st, _ = _build()
    assert (st["control_offset_in"], st["control_height_in"]) != \
           (st["rinse_offset_in"], st["rinse_height_in"])


def test_the_fixtures_stand_proud_of_the_thick_fixed_wall():
    # 0442: trim used to mount on the footprint edge and bury itself in the 3"
    # tile wall; it now mounts on the room-side face so it stands proud (Patrick)
    st, parts = _build(head_wall=True, head_rain=True, head_rinse=True,
                       fixed_side="back")
    room_face = st["depth_in"] - 3.0          # 3"-thick tile wall at f = depth
    for nm in ("valve", "valve-knob", "rinse-grip", "rinse-head"):
        part = next(p for p in parts if p.name == nm)
        fs = [f for _x, f in part.quad]
        assert max(fs) <= room_face + 0.01, f"{nm} is buried in the wall"
        assert min(fs) < room_face           # ...and it projects into the room


def test_the_plan_draws_the_drain_behind_the_fixtures():
    # 0442: the strip drain paints first (behind), the fixtures over it, and the
    # tallest fixture (the rain head) paints last / on top (Patrick)
    st, _ = _build(drain_type="strip", head_wall=True, head_rain=True,
                   head_rinse=True)
    prims = cg.wet_room_plan(st)
    drain_i = next(i for i, p in enumerate(prims)
                   if p[0] == "poly" and p[1] == "drain")
    dot_i = next(i for i, p in enumerate(prims) if p[0] == "dot")
    assert drain_i < dot_i                    # drain painted first = behind
    dots = [p for p in prims if p[0] == "dot"]
    assert dots[-1][3] == 3.2                 # the rain head (tallest) on top


def test_the_floorplan_footprint_is_the_real_room_size():
    # on the canvas the wet room draws at its actual width x depth (1 unit = 1 in)
    st, _ = _build(width_in=120.0, depth_in=84.0)
    assert cg.footprint(st) == (120.0, 84.0)


def test_size_is_clamped_to_a_room():
    st, _ = _build(width_in=10.0, depth_in=400.0)
    assert st["width_in"] == 48.0           # floored
    assert st["depth_in"] == 180.0          # capped


# -- the dialog + the plan symbol (drawn from the parameters) ------------

def test_double_click_opens_the_full_dialog():
    from floorplanner.parametric.cabinets import CabinetKind
    specs = CabinetKind("wet_room").specs()
    labels = [s.label for s in specs]
    groups = {s.group for s in specs if s.group}
    for want in ("Fixed wall", "Front wall", "Door"):
        assert want in labels
    assert {"Wall head", "Rain head", "Hand rinse", "Controls"} <= groups
    assert "Tub" not in groups                   # no built-in tub any more


def test_the_plan_symbol_marks_the_fixed_wall_with_a_blue_dot():
    from floorplanner.parametric.cabinets import CabinetKind
    st = cg.normalize_state({"model": "wet_room"}, cg.PRESETS["wet_room"])
    sym = CabinetKind("wet_room").plan_symbol(st)
    assert sym is not None and "prims" in sym
    assert "bluedot" in {p[0] for p in sym["prims"]}


def test_the_footprint_is_a_fill_and_the_walls_are_the_outline():
    # 0436: the footprint is a borderless fill; solid walls are thick "wall"
    # lines, glass walls dashed "gline" -- so the walls form the visible outline
    prims = cg.wet_room_plan(cg.normalize_state(
        {"model": "wet_room", "type_front": "glass"}, cg.PRESETS["wet_room"]))
    ops = {p[0] for p in prims}
    assert "fillrect" in ops and "outline" not in ops
    assert "wall" in ops and "gline" in ops


def test_a_doorway_is_a_plain_gap():
    # a doorway leaves the opening as a gap -- no threshold, no swing arc
    prims = cg.wet_room_plan(cg.normalize_state(
        {"model": "wet_room", "fixed_side": "back", "door_side": "front",
         "door_type": "doorway", "type_front": "tile"}, cg.PRESETS["wet_room"]))
    assert "dline" not in {p[0] for p in prims}      # nothing across the opening


def test_a_hinged_door_still_draws_a_swing_arc():
    prims = cg.wet_room_plan(cg.normalize_state(
        {"model": "wet_room", "fixed_side": "back", "door_side": "front",
         "door_type": "left_hand", "type_front": "tile"}, cg.PRESETS["wet_room"]))
    assert "dline" in {p[0] for p in prims}          # the swing arc


def test_the_blue_dot_follows_the_fixed_wall():
    def bluedot(side):
        prims = cg.wet_room_plan(cg.normalize_state(
            {"model": "wet_room", "fixed_side": side}, cg.PRESETS["wet_room"]))
        return next((p[1], p[2]) for p in prims if p[0] == "bluedot")
    bx, _bf = bluedot("left")
    assert bx < 0.0                      # the left wall sits at x = -w/2
    _fx, ff = bluedot("front")
    assert ff < 66.0 * 0.5               # the front wall sits near f = 0
