"""0426: a RIGHT-CLICK in the 3D view toggles the clicked room's lights.

Covers `Plan3DWindow._toggle_room_lights` -- the room lookup, the per-room
on/off flip, and the in-place reload (camera preserved) -- with the Qt Quick 3D
body stubbed, so it runs headless. The coordinate inverse and the nearest-camera
budget are pinned in tests/test_viewer_lights.py.
"""
import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QWidget

import FloorPlanner as fp
from floorplanner.items import FurnishingItem
from floorplanner.parametric import cabinet_geometry as cg

pytestmark = pytest.mark.gui


def _emits(it):
    st = cg.normalize_state(it.params or {}, cg.preset_for(it.kind))
    return cg.light_source(st, 96.0) is not None


def _room_with_light(win, kind="light_flush"):
    """A 180x100 room on win's scene with one `kind` fixture at its centre."""
    scene = win.scene

    def _w(a, b):
        w = fp.WallItem(QPointF(*a), QPointF(*b), "interior")
        scene.addItem(w)
        return w

    _w((0, 0), (180, 0))
    _w((180, 0), (180, 100))
    _w((180, 100), (0, 100))
    _w((0, 100), (0, 0))
    fp.rebuild_all_walls(scene)
    centre = QPointF(90, 50)
    res = fp.detect_room(scene, centre)
    room = fp.RoomItem(fp.unique_room_name(scene, "KIT"), centre,
                       res[0], res[1], corners=res[2])
    scene.addItem(room)
    fp.bind_room_walls(scene, room)
    light = FurnishingItem(kind, QPointF(90, 50))
    scene.addItem(light)
    return room, light


class _Body(QWidget):
    """A stand-in for the Qt Quick 3D widget that counts the two in-place update
    paths: `relight` (lights only, 0430) and the older full `reload`."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.reloads = 0
        self.relights = 0

    def reload(self, model):
        self.reloads += 1

    def relight(self, lights):
        self.relights += 1


def _fake_model(doc, **kw):
    import types
    return types.SimpleNamespace(lights=[])


def _stub_viewer(monkeypatch):
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    monkeypatch.setattr(fp3d, "build_model", _fake_model)
    monkeypatch.setattr(fp3dq, "Plan3DQuickWidget",
                        lambda model, parent=None, **kw: _Body(parent))


def _align_floor(w, *items):
    for it in items:
        it.floor = w.floor_combo.currentText()


def test_right_click_toggles_the_rooms_light_off_then_on(win, monkeypatch):
    room, light = _room_with_light(win)
    assert _emits(light), "the flush light starts lit"
    _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        _align_floor(w, room, light)
        before = w._body.relights
        w._toggle_room_lights(90.0, 50.0)            # click the room centre
        assert not _emits(light), "the room switched off"
        assert w._body.relights == before + 1, "lights-only update, no re-mesh"
        assert w._body.reloads == 0, "no full mesh reload for a light toggle"
        w._toggle_room_lights(90.0, 50.0)            # click again
        assert _emits(light), "and back on"
        assert w._body.relights == before + 2
    finally:
        w.close()


def test_a_click_outside_every_room_changes_nothing(win, monkeypatch):
    room, light = _room_with_light(win)
    _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        _align_floor(w, room, light)
        before = w._body.relights
        w._toggle_room_lights(5000.0, 5000.0)        # far outside the room
        assert _emits(light), "the fixture is untouched"
        assert w._body.relights == before and w._body.reloads == 0, \
            "nothing updated"
    finally:
        w.close()


def test_flip_room_lights_at_searches_the_whole_building(win):
    """The shared helper the modal 3D view and the camera view use: floors=None
    finds the room on any floor; a point in no room returns False (no-op)."""
    _room, light = _room_with_light(win)
    assert _emits(light)
    assert win._flip_room_lights_at(90.0, 50.0) is True       # any floor
    assert not _emits(light)
    assert win._flip_room_lights_at(5000.0, 5000.0) is False  # no room there


def test_whole_plan_toggle_flips_then_relights_in_place(win, monkeypatch):
    """The closure the whole-building views wire: it flips the room and updates
    the lights IN PLACE (relight, no mesh reload); a miss does neither."""
    import floorplanner.viewer.fp3d as fp3d
    monkeypatch.setattr(fp3d, "build_model", _fake_model)
    _room, light = _room_with_light(win)
    body = _Body()
    toggle = win._whole_plan_toggle(lambda: body)
    toggle(90.0, 50.0)
    assert not _emits(light) and body.relights == 1 and body.reloads == 0
    toggle(5000.0, 5000.0)                                    # misses the house
    assert body.relights == 1, "a miss does not relight"


def test_a_non_light_furnishing_in_the_room_is_left_alone(win, monkeypatch):
    room, light = _room_with_light(win)
    sofa = FurnishingItem("sofa", QPointF(60, 40))
    win.scene.addItem(sofa)
    _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        _align_floor(w, room, light, sofa)
        w._toggle_room_lights(90.0, 50.0)
        assert not _emits(light), "the light flipped"
        assert sofa.params in (None, {}), "the sofa was not given an 'on' key"
    finally:
        w.close()
