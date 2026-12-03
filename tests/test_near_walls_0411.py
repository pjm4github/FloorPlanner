"""0411 -- the camera-facing near-wall cut in build_model.

`build_model(..., cut_near_walls=True, view_azimuth_deg=az)` lowers the
EXTERIOR walls whose outward normal faces the camera to `near_cut_in`, so the
view looks over them. World frame is (x, -plan_y); az is a compass direction in
that frame and cam_dir = (cos az, sin az). A 240x240 box room has one exterior
wall per side, so a given azimuth cuts exactly the one it points at.
"""
import math

import numpy as np

from floorplanner.viewer.fp3d import build_model

CUT = 42.0
FULL = 96.0


def _box_doc(extra_walls=()):
    V = [("v0", 0, 0), ("v1", 240, 0), ("v2", 240, 240), ("v3", 0, 240)]
    verts = [{"id": i, "level": "L1", "x": x, "y": y} for i, x, y in V]
    walls = [{"id": f"w{i}", "level": "L1", "type": "exterior",
              "v1": a, "v2": b}
             for i, (a, b) in enumerate(
                 [("v0", "v1"), ("v1", "v2"), ("v2", "v3"), ("v3", "v0")])]
    walls += list(extra_walls)
    room = {"id": "r", "level": "L1", "name": "Box",
            "outline": [{"v": f"v{i}"} for i in range(4)],
            "placement": {"state": "placed"}}
    return {"format": "floorplanner-design", "version": 6, "units": "in",
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0,
                        "height_in": 96, "kind": "storey"}],
            "vertices": verts, "walls": walls, "rooms": [room],
            "furnishings": [], "roofs": []}


def _ext(m):
    for me in m.meshes:
        if me.name == "walls:exterior":
            return np.asarray(me.verts, float)
    return np.empty((0, 3))


def _cut_centroid(m):
    """Mean (x, y) of the exterior vertices at the cut height -- where the
    cut wall is."""
    v = _ext(m)
    near = v[np.isclose(v[:, 2], CUT, atol=1.0)]
    assert len(near), "no wall was cut"
    return near[:, 0].mean(), near[:, 1].mean()


def test_no_cut_leaves_every_wall_full():
    v = _ext(build_model(_box_doc()))
    assert math.isclose(v[:, 2].max(), FULL, abs_tol=0.5)
    assert not np.any(np.isclose(v[:, 2], CUT, atol=1.0))


def test_azimuth_cuts_the_wall_nearest_the_camera():
    # world frame: pt=(x,-y). Box corners -> world x 0..240, y 0..-240.
    # az is the orbit yaw; the camera SITS at (sin az, -cos az) in the world
    # frame (fp3dq's tested yaw convention), so the near wall -- the one cut --
    # is the one whose OUTWARD normal points that way.
    cases = {
        0:   ("y", -240.0),  # camera at (0,-1)  -> world y = -240 wall
        90:  ("x", 240.0),   # camera at (1, 0)  -> world x = 240 wall
        180: ("y", 0.0),     # camera at (0, 1)  -> world y = 0 wall
        -90: ("x", 0.0),     # camera at (-1,0)  -> world x = 0 wall
    }
    for az, (axis, want) in cases.items():
        m = build_model(_box_doc(), cut_near_walls=True, view_azimuth_deg=az)
        cx, cy = _cut_centroid(m)
        got = cx if axis == "x" else cy
        assert math.isclose(got, want, abs_tol=20.0), (
            f"az={az}: cut wall at {axis}={got:.0f}, expected {want:.0f}")
        # and the OPPOSITE wall is still full height
        v = _ext(m)
        assert math.isclose(v[:, 2].max(), FULL, abs_tol=0.5)


def test_custom_cut_height():
    m = build_model(_box_doc(), cut_near_walls=True, view_azimuth_deg=0,
                    near_cut_in=24.0)
    v = _ext(m)
    assert np.any(np.isclose(v[:, 2], 24.0, atol=1.0))
    assert not np.any(np.isclose(v[:, 2], 42.0, atol=1.0))


def _stub_window(monkeypatch):
    """Capture build_model calls and stand a QWidget (with a recording
    `reload`) in for the Qt Quick 3D body, so Plan3DWindow runs headless."""
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    from PyQt6.QtWidgets import QWidget

    calls = []

    def fake_build(doc, **kw):
        calls.append(kw)
        return object()

    class StubBody(QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.reloads = []

        def reload(self, model):
            self.reloads.append(model)

    monkeypatch.setattr(fp3d, "build_model", fake_build)
    monkeypatch.setattr(fp3dq, "Plan3DQuickWidget",
                        lambda model, parent=None, **kw: StubBody(parent))
    return calls


def test_cut_toggle_rebuilds_with_the_cut(win, monkeypatch):
    """Checking 'Cut near walls' rebuilds asking build_model to cut; unchecking
    asks it not to."""
    calls = _stub_window(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        w.cut_near.setChecked(True)
        assert calls[-1]["cut_near_walls"] is True
        w.cut_near.setChecked(False)
        assert calls[-1]["cut_near_walls"] is False
    finally:
        w.close()


def test_orbit_yaw_recuts_in_place_at_the_new_azimuth(win, monkeypatch):
    """With the cut on, a real orbit (a yaw push from QML) re-cuts for the new
    direction via an IN-PLACE reload (not a widget swap)."""
    calls = _stub_window(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        w.cut_near.setChecked(True)
        n = len(calls)
        w._on_orbit_yaw(90.0)              # the view turned 90 deg
        w._recut_now()                     # fire the throttle now
        assert len(calls) > n
        assert calls[-1]["cut_near_walls"] is True
        assert abs(calls[-1]["view_azimuth_deg"] - 90.0) < 1e-6
        assert w._body.reloads, "the re-cut must go through an in-place reload"
    finally:
        w.close()


def test_tiny_orbit_does_not_recut(win, monkeypatch):
    """A yaw nudge smaller than the threshold does not re-mesh -- the cut
    doesn't thrash on every pixel of drag."""
    calls = _stub_window(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        w.cut_near.setChecked(True)
        w._cut_az = 90.0
        w._yaw = 93.0                      # 3 deg, under the 6 deg threshold
        n = len(calls)
        w._recut_now()
        assert len(calls) == n
    finally:
        w.close()


def test_no_recut_when_cut_off(win, monkeypatch):
    """Yaw changes with the cut OFF never re-mesh."""
    calls = _stub_window(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        n = len(calls)
        w._on_orbit_yaw(120.0)
        w._recut_now()
        assert len(calls) == n
        assert not w._body.reloads
    finally:
        w.close()


def test_interior_walls_are_never_cut():
    # a mid interior wall across the box; it must keep full height at any azimuth
    inter = {"id": "wi", "level": "L1", "type": "interior",
             "v1": "v4", "v2": "v5"}
    doc = _box_doc(extra_walls=[inter])
    doc["vertices"] += [{"id": "v4", "level": "L1", "x": 120, "y": 0},
                        {"id": "v5", "level": "L1", "x": 120, "y": 240}]
    m = build_model(doc, cut_near_walls=True, view_azimuth_deg=0)
    for me in m.meshes:
        if me.name == "walls:interior":
            v = np.asarray(me.verts, float)
            assert math.isclose(v[:, 2].max(), FULL, abs_tol=0.5)
            assert not np.any(np.isclose(v[:, 2], CUT, atol=1.0))
            break
    else:
        raise AssertionError("no interior wall mesh built")
