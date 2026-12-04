"""0417 (phase 3a) -- the sun study in the 3D window and the scenario commands.

Qt Quick 3D is stubbed (a fake body that records set_sun and the sun= it was
built with), so the window builds headless. Checks: the controls enable only
with a site, moving the time slider drives the scenario and the light, and the
MainWindow scenario commands round-trip.
"""
import datetime as dt

import pytest

pytestmark = pytest.mark.gui

_SITE = {"lat": 43.07447, "lon": -89.38421, "north_deg": 10.0}


def _stub(monkeypatch):
    """Record build_model calls and Plan3DQuickWidget kwargs; the body records
    set_sun pushes."""
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    from PyQt6.QtWidgets import QWidget

    built = []

    class FakeBody(QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.sun_calls = []

        def set_sun(self, pitch, yaw, brightness):
            self.sun_calls.append((pitch, yaw, brightness))

    def fake_widget(model, parent=None, **kw):
        built.append(kw)
        return FakeBody(parent)

    monkeypatch.setattr(fp3d, "build_model", lambda doc, **kw: object())
    monkeypatch.setattr(fp3dq, "Plan3DQuickWidget", fake_widget)
    return built


def test_sun_controls_drive_the_light_with_a_site(win, monkeypatch):
    win._site = dict(_SITE)
    built = _stub(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        assert w.sun_time.isEnabled()                 # a site -> controls live
        assert isinstance(built[-1].get("sun"), tuple) and len(built[-1]["sun"]) == 3
        assert "Sun:" in w.sun_readout.text() or "Night" in w.sun_readout.text()

        w.sun_time.setValue(15 * 60)                  # 3pm
        assert win.active_scenario().time_min == 15 * 60
        assert win._scenario_dirty
        assert w.sun_time_lbl.text() == "15:00"
        assert w._body.sun_calls                      # the light was pushed live
    finally:
        w.close()


def test_sun_controls_disabled_without_a_site(win, monkeypatch):
    win._site = {}
    built = _stub(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        assert not w.sun_time.isEnabled()
        assert "Set the site" in w.sun_readout.text()
        assert built[-1].get("sun") is None           # no site -> default rig
    finally:
        w.close()


def test_north_only_site_has_no_sun(win, monkeypatch):
    win._site = {"north_deg": 25.0}                   # dragged arrow, no lat/lon
    _stub(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        assert not w.sun_time.isEnabled()
        assert win.site_coords() is None
    finally:
        w.close()


# -- the MainWindow scenario commands ---------------------------------------
def test_scenario_round_trips_through_save_and_open(win, tmp_path):
    win._site = dict(_SITE)
    scn = win.active_scenario()
    scn.date = dt.date(2026, 6, 21)
    scn.time_min = 15 * 60
    scn.utc_offset_hours = -5.0
    p = tmp_path / "study.scenario.json"
    assert win.scenario_save_as(str(p))
    assert not win._scenario_dirty

    win._scenario = None
    win._scenario_path = None
    assert win.scenario_open(str(p), interactive=False)
    assert win._scenario.date == dt.date(2026, 6, 21)
    assert win._scenario.time_min == 15 * 60
    assert win._scenario.utc_offset_hours == -5.0
    assert not win._scenario_dirty


def test_scenario_new_resets_to_defaults(win):
    win._site = dict(_SITE)
    win.active_scenario().time_min = 6 * 60
    win._scenario_dirty = True
    win.scenario_new()
    assert win.active_scenario().time_min == 12 * 60      # noon
    assert win.active_scenario().utc_offset_hours == -6.0  # from lon -89
    assert not win._scenario_dirty


def test_open_a_scenario_for_another_plan_still_opens(win, tmp_path, monkeypatch):
    from floorplanner import scenario as sc
    win._site = dict(_SITE)
    p = tmp_path / "other.scenario.json"
    s = sc.Scenario(date=dt.date(2026, 3, 20), time_min=8 * 60)
    s.plan_sha256 = "deadbeef"                         # a hash no plan will match
    sc.save(s, p)
    win._import_errors = []
    assert win.scenario_open(str(p), interactive=False)   # opens despite mismatch
    assert any("different plan" in m for m in win._import_errors)
