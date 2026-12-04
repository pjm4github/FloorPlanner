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
        # the build carries a 9-field sky tuple and a star list
        assert isinstance(built[-1].get("sky"), tuple) and len(built[-1]["sky"]) == 9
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
