"""R2b -- the End-On marker, its dialog, and the three-way ridge/eaves/
pitch recompute (0139-ruling.md sec2, sharpened by 0140-ruling.md).

Patrick's own check (0140-ruling.md sec3): "drop the marker on the main
ridge and the 45deg wing ridge; drag it end to end; set ridge+pitch and
watch eaves derive; set eaves and watch pitch derive." The recompute tests
below are that worked example, literally (both his examples: the
End-On-marker ruling's R+P->H case, and the dialog ruling's own R,H->P
then P->R sequence).
"""
import math

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QContextMenuEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication, QDialog, QMenu

from floorplanner.roofs import RoofItem

pytestmark = pytest.mark.gui


def _send_mouse(win, etype, sx, sy, button, buttons,
                mods=Qt.KeyboardModifier.NoModifier):
    vp = win.view.viewport()
    pos = win.view.mapFromScene(QPointF(sx, sy))
    ev = QMouseEvent(etype, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
                     button, buttons, mods)
    QApplication.sendEvent(vp, ev)


def _right_click(win, sx, sy):
    vp = win.view.viewport()
    p = win.view.mapFromScene(QPointF(sx, sy))
    QApplication.sendEvent(vp, QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, QPoint(p), vp.mapToGlobal(QPoint(p))))
    QApplication.processEvents()


# --------------------------------------------------------------------------
# the marker: drag between ends
# --------------------------------------------------------------------------
def test_marker_defaults_to_the_ridges_second_end(fp, win):
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    assert roof.marker_end == 1
    assert (roof.marker.pos().x(), roof.marker.pos().y()) == (200.0, 0.0)


def test_dragging_the_marker_snaps_to_the_nearer_end(fp, win):
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    assert roof.marker_end == 1                   # starts at p2 (200, 0)

    left = Qt.MouseButton.LeftButton
    _send_mouse(win, QEvent.Type.MouseButtonPress, 200, 0, left, left)
    _send_mouse(win, QEvent.Type.MouseMove, 20, 0, Qt.MouseButton.NoButton, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 20, 0, left,
               Qt.MouseButton.NoButton)

    assert roof.marker_end == 0
    assert (roof.marker.pos().x(), roof.marker.pos().y()) == (0.0, 0.0)


def test_dragging_the_marker_while_the_ridge_tool_is_still_active_works(fp, win):
    """The ridge tool stays active after a sketch (sticky, like Door/
    Window) -- a press on the EXISTING marker must be the marker's own
    drag, not "start a new ridge here." Caught by hand: an early cut of
    this tranche let TOOL_ROOF_RIDGE's press handler steal every press
    unconditionally, so dragging the marker right after sketching a ridge
    silently sketched a SECOND ridge instead."""
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    win.set_tool(fp.TOOL_ROOF_RIDGE)     # still active, as it is after a sketch

    left = Qt.MouseButton.LeftButton
    _send_mouse(win, QEvent.Type.MouseButtonPress, 200, 0, left, left)
    _send_mouse(win, QEvent.Type.MouseMove, 10, 0, Qt.MouseButton.NoButton, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 10, 0, left,
               Qt.MouseButton.NoButton)

    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert len(roofs) == 1                # no second ridge sketched
    assert roof.marker_end == 0
    assert (roof.marker.pos().x(), roof.marker.pos().y()) == (0.0, 0.0)


def test_dragging_the_marker_on_a_45_degree_ridge_still_snaps(fp, win):
    """Off-orthogonal ridges are free by construction (0140-ruling.md
    sec1) -- the marker only ever compares distances to p1/p2, never an
    axis, so a 45deg wing ridge works identically."""
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(120, 120), span_in=50.0)
    win.scene.addItem(roof)

    left = Qt.MouseButton.LeftButton
    _send_mouse(win, QEvent.Type.MouseButtonPress, 120, 120, left, left)
    _send_mouse(win, QEvent.Type.MouseMove, 10, 10, Qt.MouseButton.NoButton, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 10, 10, left,
               Qt.MouseButton.NoButton)

    assert roof.marker_end == 0
    assert (roof.marker.pos().x(), roof.marker.pos().y()) == (0.0, 0.0)


def test_the_markers_hit_region_stays_grabbable_when_zoomed_out(fp, win):
    """Patrick's own report: a click near the marker that misses its tiny
    visual glyph used to fall through to the ridge-sketch tool's own press
    handler -- and if that landed on a wall, it could misread as an eaves
    pick for an accidentally-started zero-length ridge, corrupting
    `span_in` toward zero (reading back as a near-90deg pitch). Fixed by
    sizing the hit region in VIEW PIXELS, same convention
    `FurnishingItem`'s rotator handle already uses -- pinned here by
    zooming out until the drawn glyph (RADIUS, in scene inches) would be
    sub-pixel, and confirming the hit region has not shrunk with it."""
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    win.view.resetTransform()
    win.view.scale(0.05, 0.05)      # zoomed WAY out: RADIUS (6") -> 0.3px
    marker = roof.marker

    far_but_close_px = QPointF(marker.HIT_PX * 0.8, 0.0)   # inside the hit
    # inside the hit region in ITEM coordinates once converted to view px
    scale = marker._view_scale()
    item_pt = QPointF(far_but_close_px.x() / scale, far_but_close_px.y() / scale)
    assert marker.shape().contains(item_pt)

    too_far_px = QPointF(marker.HIT_PX * 2.0, 0.0)
    item_pt_far = QPointF(too_far_px.x() / scale, too_far_px.y() / scale)
    assert not marker.shape().contains(item_pt_far)


def test_a_press_near_but_off_the_marker_does_not_start_a_second_ridge(fp, win):
    """The generous hit region (above) is what the ridge-sketch tool's own
    pre-check (view.py) relies on to avoid mis-starting a new ridge when a
    click is aimed at the marker but lands a few pixels short."""
    win.prepare_headless()
    win.scene.addItem(fp.WallItem(QPointF(0, 100), QPointF(200, 100),
                                  "exterior"))
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    win.set_tool(fp.TOOL_ROOF_RIDGE)

    left = Qt.MouseButton.LeftButton
    # a few scene-inches off the marker's exact centre (200, 0) -- well
    # within its view-pixel hit region at the default (1:1) test zoom
    _send_mouse(win, QEvent.Type.MouseButtonPress, 205, 3, left, left)
    _send_mouse(win, QEvent.Type.MouseMove, 150, 100, Qt.MouseButton.NoButton, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 150, 100, left,
               Qt.MouseButton.NoButton)

    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert len(roofs) == 1                       # no second roof appeared
    assert roofs[0].span_in == pytest.approx([100.0, 100.0])   # original span intact


def test_double_click_opens_the_dialog_instead_of_arming_a_drag(fp, win, monkeypatch):
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), ridge_h_in=132.0,
                    eaves_h_in=96.0, span_in=100.0)
    win.scene.addItem(roof)

    def _accept_and_edit(dlg_self):
        dlg_self.sp_ridge.setValue(180.0)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", _accept_and_edit)

    left = Qt.MouseButton.LeftButton
    _send_mouse(win, QEvent.Type.MouseButtonPress, 200, 0, left, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 200, 0, left,
               Qt.MouseButton.NoButton)
    _send_mouse(win, QEvent.Type.MouseButtonDblClick, 200, 0, left, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, 200, 0, left,
               Qt.MouseButton.NoButton)

    assert roof.ridge_h_in == pytest.approx(180.0)
    assert roof.marker._dragging is False


# --------------------------------------------------------------------------
# "one dialog, two doors": marker right-click, and the ridge's own menu
# --------------------------------------------------------------------------
def test_marker_right_click_opens_the_end_on_dialog(fp, win, monkeypatch):
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), ridge_h_in=132.0,
                    eaves_h_in=96.0, span_in=100.0)
    win.scene.addItem(roof)

    # 2026-11: the marker's right-click now opens a MENU (edit / delete /
    # outline); "Roof parameters..." is the door to the End-On dialog.
    def _pick_parameters(self, *a, **k):
        return next(a for a in self.actions() if "parameters" in a.text().lower())
    monkeypatch.setattr(QMenu, "exec", _pick_parameters)

    def _accept_and_edit(dlg_self):
        dlg_self.sp_ridge.setValue(160.0)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", _accept_and_edit)

    _right_click(win, 200, 0)   # the marker sits at the ridge's p2

    assert roof.ridge_h_in == pytest.approx(160.0)


def test_selecting_the_ridge_reaches_the_same_dialog(fp, win, monkeypatch):
    """0140-ruling.md sec1: "selecting any ridge still reaches the same
    dialog ... one dialog, two doors." Right-click the RIDGE LINE itself
    (away from the marker), pick "Roof heights..." from its own menu."""
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), ridge_h_in=132.0,
                    eaves_h_in=96.0, span_in=100.0)
    win.scene.addItem(roof)

    def _pick_heights(self, *a, **k):
        return next(a for a in self.actions() if "parameters" in a.text().lower())
    monkeypatch.setattr(QMenu, "exec", _pick_heights)

    def _accept_and_edit(dlg_self):
        dlg_self.sp_eaves.setValue(84.0)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", _accept_and_edit)

    _right_click(win, 100, 0)   # midpoint of the ridge, off the marker

    assert roof.eaves_h_in == pytest.approx(84.0)


def test_ridge_menu_delete_removes_the_roof_and_its_marker(fp, win, monkeypatch):
    win.prepare_headless()
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)

    def _pick_delete(self, *a, **k):
        return next(a for a in self.actions() if "delete" in a.text().lower())
    monkeypatch.setattr(QMenu, "exec", _pick_delete)

    _right_click(win, 100, 0)

    assert roof.scene() is None
    assert roof.marker.scene() is None


def test_delete_key_removes_a_selected_roof(fp, win):
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    roof.setSelected(True)
    win.delete_selected()
    assert roof.scene() is None


def test_delete_key_removes_the_roof_when_only_its_marker_is_selected(fp, win):
    """Clicking near a ridge end is at least as likely to select the
    MARKER as the ridge line itself (they sit on top of one another) --
    Delete must not silently do nothing just because the selected item is
    the marker rather than the roof it belongs to."""
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    roof.marker.setSelected(True)
    assert not roof.isSelected()          # precondition: only the marker is
    win.delete_selected()
    assert roof.scene() is None
    assert roof.marker.scene() is None


# --------------------------------------------------------------------------
# the three-way recompute -- Patrick's own worked examples, both rulings
# --------------------------------------------------------------------------
def _dialog_for(roof, parent=None):
    from floorplanner.dialogs import RoofEndOnDialog
    return RoofEndOnDialog(roof, parent)


def test_the_pitch_field_switches_between_degrees_and_rise_run(fp, win):
    """Patrick (2026-11-19): a dropdown to show the pitch as degrees OR rise/run,
    the choice remembered across dialogs. The spinbox holds whichever unit is
    picked; the recompute stays in degrees."""
    from floorplanner import config
    config.set_pitch_units("")                       # unset -> the roof's native degrees
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), ridge_h_in=132.0,
                    eaves_h_in=96.0, span_in=100.0)
    dlg = _dialog_for(roof)
    assert dlg._pitch_unit == "deg"
    deg = dlg.sp_pitch.value()
    assert deg == pytest.approx(math.degrees(math.atan2(36.0, 100.0)), abs=0.05)
    # flip to rise/run: the shown value converts, the stored geometry does not
    dlg.cb_pitch_unit.setCurrentIndex(dlg.cb_pitch_unit.findData("in12"))
    assert dlg.sp_pitch.suffix().strip() == "in 12"
    assert dlg.sp_pitch.value() == pytest.approx(
        12.0 * math.tan(math.radians(deg)), abs=0.02)
    assert config.pitch_units() == "in12"            # remembered
    # editing in rise/run drives the same three-way recompute (12 in 12 = 45 deg)
    dlg.sp_ridge.setValue(150.0)
    dlg.sp_pitch.setValue(12.0)
    assert dlg.sp_eaves.value() == pytest.approx(
        150.0 - 100.0 * math.tan(math.radians(45.0)), abs=0.1)
    # the choice carries to the next dialog opened
    dlg2 = _dialog_for(roof)
    assert dlg2._pitch_unit == "in12"


def test_typing_a_unit_in_the_roof_pitch_switches_and_recomputes(fp, win):
    # Patrick (2026-11-19): a typed "d"/"deg" means degrees, else rise/run; the
    # three-way recompute runs on the typed pitch.
    from PyQt6.QtWidgets import QApplication
    from floorplanner import config
    config.set_pitch_units("")
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    dlg = _dialog_for(roof)
    dlg.sp_ridge.setValue(150.0)
    dlg.sp_pitch.lineEdit().setText("12 in 12")
    dlg.sp_pitch.interpretText()
    QApplication.processEvents()                       # deferred unitTyped
    assert dlg._pitch_unit == "in12"                   # 12 in 12 = 45 deg
    assert dlg.sp_eaves.value() == pytest.approx(50.0, abs=0.3)
    dlg.sp_pitch.lineEdit().setText("30d")
    dlg.sp_pitch.interpretText()
    QApplication.processEvents()
    assert dlg._pitch_unit == "deg"
    assert dlg.sp_pitch.value() == pytest.approx(30.0, abs=0.02)
    assert dlg.sp_eaves.value() == pytest.approx(
        150.0 - 100.0 * math.tan(math.radians(30.0)), abs=0.3)


def test_at_first_open_pitch_is_the_derived_field(fp, win):
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), ridge_h_in=132.0,
                    eaves_h_in=96.0, span_in=100.0)
    dlg = _dialog_for(roof)
    assert dlg._recent[0] == "pitch"
    expected = math.degrees(math.atan2(132.0 - 96.0, 100.0))
    assert dlg.sp_pitch.value() == pytest.approx(expected, abs=0.05)


def test_ridge_then_pitch_edited_derives_eaves(fp, win):
    """0140-ruling.md (End-On marker) sec3's own check: "set ridge+pitch
    and watch eaves derive." """
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    dlg = _dialog_for(roof)
    dlg.sp_ridge.setValue(150.0)
    dlg.sp_pitch.setValue(30.0)
    assert dlg._recent[0] == "eaves_h"
    expected = 150.0 - 100.0 * math.tan(math.radians(30.0))
    assert dlg.sp_eaves.value() == pytest.approx(expected, abs=0.05)


def test_ridge_then_height_then_pitch_edited_derives_ridge(fp, win):
    """0140-ruling.md (dialog sharpening) sec2's own worked example,
    literally: "Set R, set H => P (P never edited, oldest); set P => R
    (now oldest)." """
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    dlg = _dialog_for(roof)
    dlg.sp_ridge.setValue(140.0)
    dlg.sp_eaves.setValue(90.0)
    assert dlg._recent[0] == "pitch"
    expected_pitch = math.degrees(math.atan2(140.0 - 90.0, 100.0))
    assert dlg.sp_pitch.value() == pytest.approx(expected_pitch, abs=0.05)

    dlg.sp_pitch.setValue(20.0)
    assert dlg._recent[0] == "ridge_h"
    expected_ridge = 90.0 + 100.0 * math.tan(math.radians(20.0))
    assert dlg.sp_ridge.value() == pytest.approx(expected_ridge, abs=0.05)


def test_the_derived_fields_label_is_marked(fp, win):
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    dlg = _dialog_for(roof)
    assert "derived" in dlg.lab_pitch.text()
    assert "derived" not in dlg.lab_ridge.text()
    assert "derived" not in dlg.lab_eaves.text()

    dlg.sp_pitch.setValue(25.0)
    assert "derived" not in dlg.lab_pitch.text()
    assert "derived" in dlg.lab_ridge.text() or "derived" in dlg.lab_eaves.text()


def test_apply_writes_only_the_two_heights_pitch_never_stored(fp, win):
    roof = RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    dlg = _dialog_for(roof)
    dlg.sp_ridge.setValue(150.0)
    dlg.sp_pitch.setValue(30.0)
    dlg.apply()
    assert roof.ridge_h_in == pytest.approx(150.0)
    assert roof.eaves_h_in == pytest.approx(
        150.0 - 100.0 * math.tan(math.radians(30.0)), abs=0.05)
    assert not hasattr(roof, "pitch_deg")


# --------------------------------------------------------------------------
# a named room must not swallow a right-click meant for a ridge over it
# (items.py's HIT_PRIORITY) -- Patrick's own report
# --------------------------------------------------------------------------
def _room_and_ridge(fp, win, ridge_y=40.0):
    macro = ("WALL 0 0 240 0 ext WALL 240 0 240 180 ext "
             "WALL 240 180 0 180 ext WALL 0 180 0 0 ext "
             "ROOM Den 120 90")
    res = win.run_macro(macro)
    assert res["ok"], res["errors"]
    room = next(it for it in win.scene.items() if isinstance(it, fp.RoomItem))
    # a room this session has actually interacted with gets raised well above
    # a roof's fixed z (RoomItem.raise_to_front's own "* 10" running counter)
    # -- the scenario Patrick's own report was in ("a room is defined and
    # named"), not the untouched-room case, which never exercised the bug
    room.raise_to_front()
    roof = RoofItem(QPointF(20, ridge_y), QPointF(220, ridge_y), span_in=30.0)
    win.scene.addItem(roof)
    return room, roof


def test_a_raised_room_no_longer_outranks_a_roof_over_it(fp, win):
    room, roof = _room_and_ridge(fp, win)
    assert room.zValue() > roof.zValue()      # precondition: room IS on top by z
    scene_pt = QPointF(120, 40)                # on the ridge, off the room's label
    outranked_by = room._outranked_at(scene_pt, room.mapFromScene(scene_pt))
    assert outranked_by is roof


def test_right_click_on_a_ridge_inside_a_named_room_reaches_the_roof(
        fp, win, monkeypatch):
    win.prepare_headless()
    room, roof = _room_and_ridge(fp, win)

    entered = []
    orig_room_menu = fp.RoomItem.contextMenuEvent

    def spy_room(self, e):
        entered.append("RoomItem")
        return orig_room_menu(self, e)
    monkeypatch.setattr(fp.RoomItem, "contextMenuEvent", spy_room)

    def spy_roof(self, e):
        entered.append("RoofItem")
        e.accept()
    monkeypatch.setattr(RoofItem, "contextMenuEvent", spy_roof)
    monkeypatch.setattr(QMenu, "exec", lambda self, *a, **k: None)

    _right_click(win, 120, 40)             # on the ridge, off the room's label

    assert entered == ["RoomItem", "RoofItem"], (
        "the room declined (Qt's raw z-order tried it first, correctly), "
        "and the roof answered -- if only 'RoomItem' appears, the room's "
        "own fill swallowed a click meant for the ridge over it")


# --------------------------------------------------------------------------
# 0457: the end-on drawing NAMES its datum + wall top, and each editable
# dimension gets a measurement callout that lights while its field is focused
# --------------------------------------------------------------------------
def test_the_end_on_drawing_names_its_datum(fp, win):
    from floorplanner.dialogs import RoofEndOnDialog
    roof = RoofItem(QPointF(0, 100), QPointF(200, 100), 96.0, 132.0)
    win.scene.addItem(roof)
    dlg = RoofEndOnDialog(roof)
    assert dlg.canvas.base_label == "datum", "a plain roof's baseline is 'datum'"
    assert len(dlg._dim_focus) == 6, "R, H, span L/R, overhang L/R each get a callout"


def test_a_dimension_field_lights_its_callout_on_focus(fp, win):
    from floorplanner.dialogs import RoofEndOnDialog
    from PyQt6.QtGui import QFocusEvent
    roof = RoofItem(QPointF(0, 100), QPointF(200, 100), 96.0, 132.0)
    win.scene.addItem(roof)
    dlg = RoofEndOnDialog(roof)
    assert dlg.canvas.highlight is None
    QApplication.sendEvent(dlg.sp_eaves.lineEdit(), QFocusEvent(QEvent.Type.FocusIn))
    assert dlg.canvas.highlight == "eaves_h", "focusing Eaves lights the H callout"
    QApplication.sendEvent(dlg.sp_eaves.lineEdit(), QFocusEvent(QEvent.Type.FocusOut))
    assert dlg.canvas.highlight is None, "it darkens again on focus-out"


@pytest.mark.parametrize("span_r", [144.0, 0.0])        # a gable and a shed
def test_the_end_on_canvas_paints_with_callouts(span_r):
    from floorplanner.dialogs import _EndOnCanvas
    c = _EndOnCanvas()
    c.resize(460, 300)
    c.set_values(120.0, span_r, 24.0, 24.0 if span_r else 0.0,
                 200.0, 120.0, wall_top_in=96.0)
    for hl in (None, "ridge_h", "eaves_h", "span_l", "span_r", "oh_l", "oh_r"):
        c.highlight = hl
        c.grab()                           # paints; a broken paint path raises here
