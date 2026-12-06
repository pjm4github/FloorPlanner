"""0418 (phase 3b) -- the night in the 3D window.

Qt Quick 3D is stubbed (a fake body recording set_sun/set_sky/set_stars and the
sun=/sky=/stars= it was built with), so the window builds headless. Checks that
a night moment drives the sky, the stars and the moon disc through the live
pushes, and that the readout names the night and the moon.
"""
import datetime as dt

import pytest

pytestmark = pytest.mark.gui

_SITE = {"lat": 43.07447, "lon": -89.38421, "north_deg": 10.0}


def _stub(monkeypatch):
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    from PyQt6.QtWidgets import QWidget

    built = []

    class FakeBody(QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.sun_calls = []
            self.sky_calls = []
            self.star_calls = []

        def set_sun(self, pitch, yaw, brightness):
            self.sun_calls.append((pitch, yaw, brightness))

        def set_sky(self, *args):
            self.sky_calls.append(args)

        def set_stars(self, stars):
            self.star_calls.append(stars)

    def fake_widget(model, parent=None, **kw):
        built.append(kw)
        return FakeBody(parent)

    monkeypatch.setattr(fp3d, "build_model", lambda doc, **kw: object())
    monkeypatch.setattr(fp3dq, "Plan3DQuickWidget", fake_widget)
    return built


def _set_night(win, w):
    """Drive the controls to a known full-moon winter night (2026-01-04 00:00,
    UTC-6) -- the moon is up and the sun is well down."""
    scn = win.active_scenario()
    scn.date = dt.date(2026, 1, 4)
    scn.utc_offset_hours = -6.0
    w.sync_sun_controls()
    w.sun_time.setValue(0)                             # 00:00 local


def test_night_drives_sky_stars_and_moon(win, monkeypatch):
    win._site = dict(_SITE)
    built = _stub(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        # the build carries the sky tuple (sky/key colour, fill, star, moon x5,
        # and the 3c dome-orientation quaternion) and a star list
        assert isinstance(built[-1].get("sky"), tuple) and len(built[-1]["sky"]) == 15
        assert isinstance(built[-1].get("stars"), list)

        _set_night(win, w)
        assert w._body.sky_calls                      # the sky was pushed live
        assert w._body.star_calls                     # the stars were pushed live
        assert w._body.sun_calls                      # the key light (moon) too
        assert "Night" in w.sun_readout.text()
        # at a full-moon midnight the moon disc is visible (field 4 of the tuple)
        assert w._body.sky_calls[-1][4] is True
    finally:
        w.close()


def test_day_hides_the_moon_and_stars(win, monkeypatch):
    win._site = dict(_SITE)
    _stub(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        scn = win.active_scenario()
        scn.date = dt.date(2026, 6, 21)
        scn.utc_offset_hours = -6.0
        w.sync_sun_controls()
        w.sun_time.setValue(12 * 60)                  # local noon
        assert "Sun:" in w.sun_readout.text()
        assert w._body.sky_calls[-1][4] is False       # moon hidden
        # star brightness (field 3) is ~0 by day
        assert w._body.sky_calls[-1][3] < 0.01
    finally:
        w.close()


def _one_room_doc():
    pts = [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)]
    return {
        "format": "floorplanner-design", "version": 6, "units": "in",
        "levels": [{"id": "L1", "name": "default", "elevation_in": 0.0,
                    "height_in": 96.0, "kind": "storey"}],
        "vertices": [{"id": f"a{i}", "level": "L1", "x": x, "y": y}
                     for i, (x, y) in enumerate(pts)],
        "walls": [{"id": f"w{i}", "level": "L1", "type": "interior",
                   "v1": f"a{i}", "v2": f"a{(i + 1) % 4}"} for i in range(4)],
        "rooms": [{"id": "r", "level": "L1", "name": "R",
                   "outline": [{"v": f"a{i}"} for i in range(4)],
                   "placement": {"state": "placed"}}],
        "furnishings": [], "roofs": [],
    }


def test_live_set_sky_accepts_the_full_sky_tuple():
    """0419 regression: the widget's LIVE `set_sky` must accept the full tuple
    `mainwindow._sky_tuple` sends -- the 3b sky fields PLUS the 3c dome
    quaternion. A missing parameter raises TypeError inside the live-update
    slot, which PyQt turns into a HARD ABORT (exit 0xC0000409) that looks exactly
    like a GPU/render crash but is a plain arity bug. The 0418 window test stubs
    the widget, so only the REAL widget catches this -- build it and push."""
    pytest.importorskip("PyQt6.QtQuick3D")
    from floorplanner.viewer.fp3dq import (
        SKY_DEFAULT, Plan3DQuickWidget, build_model)
    model = build_model(_one_room_doc())
    try:
        w = Plan3DQuickWidget(model)
    except (ImportError, RuntimeError) as exc:          # no Quick3D / no display
        pytest.skip(f"Quick3D widget unavailable: {exc}")
    try:
        assert len(SKY_DEFAULT) == 15
        w.set_sky(*SKY_DEFAULT)                          # the full default push
        w.set_sky("#101018", "#8090ff", 0.2, 1.0, True, # a realistic full push
                  30.0, 120.0, 0.5, 45.0, (1.0, 0.0, 0.0, 0.0),
                  40.0, 200.0, True, "#ffcc66")
        w.set_sky("#101018", "#8090ff", 0.2, 1.0, True, # a short (10-field) push still works
                  30.0, 120.0, 0.5, 45.0, (1.0, 0.0, 0.0, 0.0))
        w.set_stars([(0.0, 1.0, 0.0, 1.0, 1.0)])        # a one-dot live star push
        w.set_sun(-20.0, 300.0, 0.3)
    finally:
        w.close()
