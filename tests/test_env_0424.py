"""0424 (environment phase) -- the rendered outdoor environment and its switches.

The ground, cumulus clouds and moon glitter are large textured planes/billboards
added to every 3D view, each with an on/off switch wired through the `env` bridge
(`set_env`). Qt Quick 3D here has a sharp teardown trap: a big textured plane that
is NON-DRAWING at build -- hidden by `visible:false`, `opacity<1`, `Blend` at build,
an empty/all-discarded texture -- corrupts teardown and aborts the NEXT widget or
window with 0xC0000409 (a silent native crash that looks like a GPU fault). So:

  * every env layer is built ALWAYS-DRAWING (ground/glitter opaque or alpha-tested
    `Mask`; clouds keep drawing and fade by colour, never opacity);
  * each switch is a Repeater3D COUNT (create-or-not), toggled only by the user,
    never bound to the fast-varying daytime fill (count thrashing also crashes).

These tests build a REAL Quick3D widget (the stubbed 0418 window can't catch a
teardown crash) and exercise the switches and a night moment, then let a second
window build -- the exact cross-test sequence the original crash needed.
"""
import pytest

pytestmark = pytest.mark.gui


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


def _widget():
    pytest.importorskip("PyQt6.QtQuick3D")
    from floorplanner.viewer.fp3dq import Plan3DQuickWidget, build_model
    model = build_model(_one_room_doc())
    try:
        return Plan3DQuickWidget(model)
    except (ImportError, RuntimeError) as exc:              # no Quick3D / no display
        pytest.skip(f"Quick3D widget unavailable: {exc}")


def test_env_default_is_all_on():
    from floorplanner.viewer.fp3dq import ENV_DEFAULT
    assert len(ENV_DEFAULT) == 6
    assert all(ENV_DEFAULT)                                 # every feature on at start


def test_env_build_carries_the_six_switches():
    """The widget is built with a 6-bool env tuple (ground, stars, clouds, sun,
    moon, glitter), recorded next to sun=/sky=/stars=."""
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    from PyQt6.QtWidgets import QWidget

    built = []

    class FakeBody(QWidget):
        def set_env(self, *a):
            pass

    def fake_widget(model, parent=None, **kw):
        built.append(kw)
        return FakeBody(parent)

    import pytest as _pytest
    monkeypatch = _pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(fp3d, "build_model", lambda doc, **kw: object())
        monkeypatch.setattr(fp3dq, "Plan3DQuickWidget", fake_widget)
        import floorplanner as fp
        win = fp.MainWindow()
        try:
            w = win.show_dollhouse_view()
            env = built[-1].get("env")
            assert isinstance(env, tuple) and len(env) == 6
            assert all(isinstance(b, bool) for b in env)
            w.close()
        finally:
            win.close()
    finally:
        monkeypatch.undo()


def test_runtime_env_toggles_do_not_crash_teardown():
    """The core regression: flipping each feature off then on pushes live env
    changes that flip a Repeater3D count (1<->0 / 16<->0). Closing afterwards and
    building another window must NOT abort -- the whole reason the switches are
    counts, not visibility bindings."""
    w = _widget()
    try:
        w.set_env(False, False, False, False, False, False)   # all off
        w.set_env(True, True, True, True, True, True)          # all on
        for i in range(6):                                     # each off in turn
            flags = [True] * 6
            flags[i] = False
            w.set_env(*flags)
        w.set_env(True, True, True, True, True, True)
    finally:
        w.close()


def test_night_moment_does_not_crash_teardown():
    """A night push (moon up, low fill) is where the glitter sparkles and the
    clouds darken -- exercise that live state on a real widget, then tear down."""
    from floorplanner.viewer.fp3dq import SKY_DEFAULT
    w = _widget()
    try:
        w.set_sky(*SKY_DEFAULT)
        # a realistic full-moon midnight: dark sky, stars up, moon disc visible
        w.set_sky("#0b0b18", "#8090ff", 0.12, 1.0, True,
                  28.0, 150.0, 0.5, 40.0, (1.0, 0.0, 0.0, 0.0),
                  42.0, 210.0, True, "#f4f1e6", True)
        w.set_stars([(0.0, 1.0, 0.0, 1.0, 1.0)])
        w.set_sun(-18.0, 210.0, 0.12)
        w.set_env(True, True, True, True, True, True)
    finally:
        w.close()
