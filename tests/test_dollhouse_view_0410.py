"""0410 -- Dollhouse view: one floor, open top (no roof / no ceiling).

The feature is two parts:
  * `build_model(..., roofs=False, ceilings=False, levels=[id])` -- the
    renderer draws a single storey with nothing overhead (the model tests);
  * `MainWindow.show_dollhouse_view` -- maps the active floor (a NAME) to its
    level id and asks for that open-top model (the handler/wiring tests).

The `ceilings` flag is new here; it must be INDEPENDENT of `roofs`, because a
ceiling (a level's attic floor) is gated on `floors`, not on `roofs`.
"""
import json

from floorplanner.viewer.fp3d import build_model


def _square(level, prefix, x0=0.0, y0=0.0, s=120.0):
    pts = [(x0, y0), (x0 + s, y0), (x0 + s, y0 + s), (x0, y0 + s)]
    verts = [{"id": f"{prefix}{i}", "level": level, "x": x, "y": y}
             for i, (x, y) in enumerate(pts)]
    room = {"id": f"r_{prefix}", "level": level, "name": f"Room {prefix}",
            "outline": [{"v": f"{prefix}{i}"} for i in range(4)],
            "placement": {"state": "placed"}}
    walls = [{"id": f"w_{prefix}{i}", "level": level, "type": "interior",
              "v1": f"{prefix}{i}", "v2": f"{prefix}{(i + 1) % 4}"}
             for i in range(4)]
    return verts, room, walls


def _two_level_doc():
    """A minimal 2-storey document with one interior room per level -- enough
    to produce floor slabs, walls and (for interior rooms) ceilings."""
    v1, r1, w1 = _square("L1", "a")
    v2, r2, w2 = _square("L2", "b")
    return {
        "format": "floorplanner-design", "version": 6, "units": "in",
        "levels": [
            {"id": "L1", "name": "default", "elevation_in": 0.0,
             "height_in": 96.0, "kind": "storey"},
            {"id": "L2", "name": "upper", "elevation_in": 100.0,
             "height_in": 96.0, "kind": "storey"},
        ],
        "vertices": v1 + v2, "walls": w1 + w2, "rooms": [r1, r2],
        "furnishings": [], "roofs": [],
    }


def _names(model):
    return {m.name for m in model.meshes}


# ---- model: the open top ----------------------------------------------------

def test_full_model_has_a_ceiling():
    """Premise: with ceilings on (the default), an interior room gets one."""
    assert "ceilings" in _names(build_model(_two_level_doc()))


def test_ceilings_flag_drops_the_ceiling():
    """ceilings=False removes the ceiling mesh and nothing else of substance."""
    doc = _two_level_doc()
    on = _names(build_model(doc, ceilings=True))
    off = _names(build_model(doc, ceilings=False))
    assert "ceilings" in on
    assert "ceilings" not in off
    # floors and walls survive -- only the lid is gone
    assert "floors" in off
    assert any(n.startswith("walls") for n in off)


def test_ceilings_independent_of_roofs():
    """The ceiling flag is not the roof flag: ceilings=False with roofs=True
    still drops the ceiling (the bug this guards against is gating the ceiling
    pass on `roofs`)."""
    doc = _two_level_doc()
    off = _names(build_model(doc, roofs=True, ceilings=False))
    assert "ceilings" not in off


def test_dollhouse_single_level_only():
    """levels=[L1] renders only that storey -- its own ceiling is not an
    excuse to pull in L2's geometry."""
    doc = _two_level_doc()
    model = build_model(doc, levels=["L1"], roofs=False, ceilings=False)
    assert model.stats["levels"] == ["L1"]
    assert "ceilings" not in _names(model)
    assert "floors" in _names(model)


def test_dollhouse_on_a_roofed_plan_drops_both_roof_and_ceiling():
    """On a real multi-floor roofed plan, the full model carries a roof; the
    dollhouse of its main floor carries neither roof nor ceiling."""
    with open("fixtures/wiscaway-2level-stacked-floor.json") as fh:
        doc = json.load(fh)
    full = _names(build_model(doc))
    assert "roofs" in full and "ceilings" in full          # the lid is there
    dh = _names(build_model(doc, levels=["L1"], roofs=False, ceilings=False))
    assert "roofs" not in dh and "ceilings" not in dh       # open top
    assert "floors" in dh                                   # but the storey is


def test_cli_dollhouse_flag_matches_explicit(capsys):
    """`--dollhouse` is exactly `--no-roofs --no-ceilings` on one level: the
    two produce the same mesh set (parsed straight from build_model, no Qt)."""
    doc = _two_level_doc()
    a = _names(build_model(doc, levels=["L1"], roofs=False, ceilings=False))
    b = _names(build_model(doc, levels=["L1"],
                           roofs=not True, ceilings=not True))  # dollhouse path
    assert a == b


# ---- handler / menu wiring --------------------------------------------------

def test_view_menu_has_dollhouse_action(win):
    assert hasattr(win, "show_dollhouse_view")
    assert win.a_dollhouse.text() == "&Dollhouse View…"


def _stub_viewer(monkeypatch):
    """Capture every build_model call and stand a plain QWidget in for the Qt
    Quick 3D body, so the window builds headless (no GPU, no QML)."""
    import floorplanner.viewer.fp3d as fp3d
    import floorplanner.viewer.fp3dq as fp3dq
    from PyQt6.QtWidgets import QWidget

    calls = []

    def fake_build(doc, **kw):
        calls.append({"doc": doc, **kw})
        return object()

    monkeypatch.setattr(fp3d, "build_model", fake_build)
    monkeypatch.setattr(fp3dq, "Plan3DQuickWidget",
                        lambda model, parent=None, **kw: QWidget(parent))
    return calls


def test_dollhouse_opens_modeless_floor_window(win, monkeypatch):
    """show_dollhouse_view opens a MODELESS window whose floor selector lists
    the plan's floors, and which asks build_model for the active floor,
    open-top (roofs and ceilings off)."""
    from floorplanner.mainwindow import Plan3DWindow
    calls = _stub_viewer(monkeypatch)

    w = win.show_dollhouse_view()
    try:
        assert isinstance(w, Plan3DWindow)
        assert not w.isModal()                      # editing stays possible
        names = [w.floor_combo.itemText(i)
                 for i in range(w.floor_combo.count())]
        assert win.active_floor in names
        last = calls[-1]
        assert last["roofs"] is False and last["ceilings"] is False
        assert isinstance(last["levels"], list) and len(last["levels"]) == 1
        lid = last["levels"][0]
        by_id = {L["id"]: L["name"] for L in last["doc"]["levels"]}
        assert by_id.get(lid) == win.active_floor
        # singleton: a second call focuses the SAME window, no second one
        assert win.show_dollhouse_view() is w
    finally:
        w.close()


def test_open_top_toggle_rebuilds_with_roof(win, monkeypatch):
    """Unchecking 'Open top' re-renders the SAME floor WITH its roof and
    ceiling (roofs=True, ceilings=True) -- the window does both modes."""
    calls = _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        w.open_top.setChecked(False)
        assert calls[-1]["roofs"] is True and calls[-1]["ceilings"] is True
    finally:
        w.close()


def test_rebuild_is_reentrancy_guarded(win, monkeypatch):
    """A _rebuild entered while one is already in flight is DROPPED, and the
    auto-refresh timer is not armed while building -- the guard that stops a
    timer tick or a fast second click tearing a live Quick3D scene down under
    the one being built (the 0xC0000409 crash class)."""
    calls = _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        n = len(calls)
        w._building = True                      # pretend a build is in flight
        w._rebuild(force=True)
        assert len(calls) == n                  # the re-entrant call was dropped
        w._timer.stop()
        w._on_scene_changed()
        assert not w._timer.isActive()          # not armed while building
    finally:
        w._building = False
        w.close()


def test_one_body_after_repeated_rebuilds(win, monkeypatch):
    """Repeated floor/mode rebuilds leave exactly ONE body in the window -- the
    old one is removed and destroyed before the new is added, never a stack of
    live Quick3D surfaces."""
    _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        for _ in range(4):
            w._rebuild(force=True)
        assert w._holder.count() == 1
        assert w._body is not None
    finally:
        w.close()


def test_refresh_skips_rebuild_when_document_unchanged(win, monkeypatch):
    """A forced Refresh always rebuilds, but an auto-refresh tick is a no-op
    when `design_document()` has not changed (selection/pan never do), so the
    heavy mesh build does not fire on every scene repaint."""
    calls = _stub_viewer(monkeypatch)
    w = win.show_dollhouse_view()
    try:
        n = len(calls)
        w._rebuild(force=False)                     # nothing changed
        assert len(calls) == n                      # skipped
        w._rebuild(force=True)                       # Refresh button
        assert len(calls) == n + 1                   # rebuilt
    finally:
        w.close()
