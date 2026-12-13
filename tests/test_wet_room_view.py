"""0436: the wet-room dialog preview -- a true-scale FACE-ON elevation of the
fixed (plumbing) wall with each checked shower piece drawn at its own offset and
height, plus a plan inset carrying the blue fixed-wall dot.

Qt-side: the preview paints without a display for every wall and head mix, the
dialog gets the wet-room preview (not the generic cabinet one) with a checkable
group box per shower piece, and the controls read on the fixed wall or at a
side edge per which wall they ride.
"""
import itertools

import pytest

from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QGroupBox

import floorplanner.parametric.cabinet_geometry as cg
from floorplanner.parametric.cabinets import KINDS
from floorplanner.parametric.cabinet_view import (
    CabinetPreview, WetRoomElevationView, WetRoomPreview, control_placement)
from floorplanner.parametric.dialog import ParametricDialog

pytestmark = pytest.mark.viewer

SIDES = ("front", "back", "left", "right")
HEAD_MIX = list(itertools.product((True, False), repeat=3))


def _state(**over):
    return cg.normalize_state({"model": "wet_room", **over},
                              cg.PRESETS["wet_room"])


def test_the_wet_room_opens_its_own_preview_not_the_cabinet_one():
    assert isinstance(KINDS["wet_room"].make_preview(None), WetRoomPreview)
    assert isinstance(KINDS["vanity_24"].make_preview(None), CabinetPreview)


def test_the_controls_placement_follows_their_wall():
    # looking at the back wall: controls on it are face-on, on a side wall they
    # sit at that edge, on the opposite (front) wall they fall back to face-on
    assert control_placement("back", "back") == "face"
    assert control_placement("back", "left") == "left_edge"
    assert control_placement("back", "right") == "right_edge"
    assert control_placement("back", "front") == "opposite"
    # looking at the left wall, the front/back walls are the two edges
    assert control_placement("left", "front") == "left_edge"
    assert control_placement("left", "back") == "right_edge"


@pytest.mark.parametrize("fixed", SIDES)
@pytest.mark.parametrize("heads", HEAD_MIX)
def test_the_preview_paints_for_every_wall_and_head_mix(fixed, heads):
    hw, hr, hs = heads
    prev = KINDS["wet_room"].make_preview(None)
    prev.resize(460, 600)
    prev.set_data(_state(fixed_side=fixed, head_wall=hw, head_rain=hr,
                         head_rinse=hs), None, None)
    pm = QPixmap(460, 600)
    p = QPainter(pm)
    try:
        prev.render(p)                    # exercises paintEvent, no display
    finally:
        p.end()


@pytest.mark.parametrize("cside", SIDES)
def test_the_elevation_paints_for_every_controls_wall(cside):
    view = WetRoomElevationView()
    view.resize(460, 360)
    # keep the controls wall non-glass so it survives normalize
    view.set_data(_state(control_side=cside, **{"type_" + cside: "tile"}),
                  None, None)
    pm = QPixmap(460, 360)
    p = QPainter(pm)
    try:
        view.render(p)
    finally:
        p.end()


def test_the_elevation_survives_an_empty_state():
    view = WetRoomElevationView()
    view.resize(400, 400)
    view.set_data(None, None, None)       # before the first refresh
    pm = QPixmap(400, 400)
    p = QPainter(pm)
    try:
        view.render(p)
    finally:
        p.end()


def test_the_plan_inset_carries_the_blue_fixed_wall_dot():
    # the inset paints cg.wet_room_plan, whose bluedot marks the fixed wall
    prims = cg.wet_room_plan(_state(fixed_side="right"))
    assert any(pr[0] == "bluedot" for pr in prims)


def test_a_glass_wall_is_a_distinct_plan_op():
    # glass walls draw as "gline" so they read apart from solid walls
    prims = cg.wet_room_plan(_state(type_front="glass", fixed_side="back",
                                    door_side="back"))
    assert any(pr[0] == "gline" for pr in prims)


def test_each_shower_piece_gets_its_own_checkable_group_box():
    dlg = ParametricDialog(KINDS["wet_room"],
                           _state(head_wall=True, head_rain=False))
    checkable = {g.title() for g in dlg.findChildren(QGroupBox) if g.isCheckable()}
    assert {"Wall head", "Rain head", "Hand rinse"} <= checkable
    # the toggle widget IS the group box; its offset field follows the tick
    assert isinstance(dlg._widgets["head_wall"], QGroupBox)
    assert dlg._widgets["wall_offset_in"].isEnabled()        # wall head is on
    assert not dlg._widgets["rain_offset_in"].isEnabled()    # rain head is off


def test_the_controls_box_is_plain_and_there_is_no_tub_box():
    # the controls are always present (plain box); there is no built-in tub, so
    # no Tub group exists at all (Patrick, 2026-12-13)
    dlg = ParametricDialog(KINDS["wet_room"], _state())
    plain = {g.title() for g in dlg.findChildren(QGroupBox) if not g.isCheckable()}
    titles = {g.title() for g in dlg.findChildren(QGroupBox)}
    assert "Controls" in plain
    assert "Tub" not in titles
    assert "tub_on" not in dlg._widgets


def test_the_dialog_has_a_finish_selector_and_a_drain_group():
    # 0441: a fixture-finish picker + a drain picker whose strip-length field
    # greys out unless the strip drain is chosen (Patrick, 2026-12-13)
    dlg = ParametricDialog(KINDS["wet_room"], _state())
    assert "fixture_finish" in dlg._widgets
    assert "drain_type" in dlg._widgets and "drain_length_in" in dlg._widgets
    assert not dlg._widgets["drain_length_in"].isEnabled()      # point drain
    strip = ParametricDialog(KINDS["wet_room"], _state(drain_type="strip"))
    assert strip._widgets["drain_length_in"].isEnabled()


def test_the_wet_room_dialog_opens_at_its_compact_size():
    # 30% larger than the original (600, 560) half-size cut (Patrick, 2026-12-13)
    assert KINDS["wet_room"].dialog_size() == (780, 728)
    assert KINDS["vanity_24"].dialog_size() is None       # others keep default


def test_the_wet_room_form_is_loaded_from_a_ui_file():
    import os

    from PyQt6 import uic
    path = KINDS["wet_room"].form_ui_path()
    assert path and os.path.exists(path)
    uic.loadUi(path)                      # the .ui parses (Qt Designer can open it)
    assert KINDS["vanity_24"].form_ui_path() is None      # others lay out in code


def test_every_position_field_is_whole_inches():
    # the inch spinboxes show no decimal places ...
    specs = {s.key: s for s in KINDS["wet_room"].specs()}
    for key in ("width_in", "depth_in", "height_in", "door_offset_in",
                "wall_offset_in", "control_height_in", "rain_offset_in"):
        assert specs[key].decimals == 0, key
    # ... and a fractional stored value is rounded to a whole inch
    st = _state(wall_offset_in=18.6, control_height_in=47.5)
    assert st["wall_offset_in"] == 19.0
    assert st["control_height_in"] in (47.0, 48.0)  # round-half-to-even is fine


def test_the_dialog_adopts_every_parameter_from_the_ui():
    dlg = ParametricDialog(KINDS["wet_room"], _state())
    assert all(s.key in dlg._widgets for s in KINDS["wet_room"].specs())
    # nothing fell through to the coded fallback box
    assert not [g for g in dlg.findChildren(QGroupBox)
                if g.title() == "More parameters"]
    # editing an adopted field still flows into the draft
    dlg.set_value("width_in", 120.0)
    assert dlg.values["width_in"] == 120.0


def test_the_rotation_handle_sits_on_the_fixed_wall():
    from PyQt6.QtCore import QPointF

    from floorplanner import items as I
    it = I.make_furnishing("wet_room", QPointF(0, 0))
    it.params = _state(fixed_side="back")
    it._apply_footprint()
    _a, n = it._handle_edge()
    assert (n.x(), n.y()) == (0.0, -1.0)        # back is on top, so handle up
    it.params = _state(fixed_side="left")
    _a2, n2 = it._handle_edge()
    assert (n2.x(), n2.y()) == (-1.0, 0.0)      # follows the fixed wall


def test_the_canvas_symbol_is_not_a_mirror_of_the_dialog_inset():
    # 0439: the canvas item draws the plan BACK-on-top like the dialog inset
    # (flip_f), so the floorplan symbol is not a vertical mirror of the preview
    from floorplanner.parametric.cabinets import CabinetKind

    sym = CabinetKind("wet_room").plan_symbol(_state(fixed_side="back"))
    assert sym.get("flip_f") is True
