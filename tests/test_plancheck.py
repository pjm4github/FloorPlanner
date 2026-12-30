"""Edit ▸ Check plan for problems -- the red-box overlay of design problems on
the active floor (2026-11, Patrick: "a means of showing this information on the
plan ... a red box ... a 'check plan' ... a 'clear' ... a 'show/hide'").

Detection reuses the validator (`check` + `near_vertex_gaps`), so these pin
the WIRING, not the finding logic (that is pinned in test_design_bridge /
test_validate): the scan finds the gaps a known plan carries; the boxes live
only on the scene and never enter a saved document or dirty the plan; they
follow the active floor; and the three menu actions enable, disable and toggle
as specified.
"""
import json
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGraphicsRectItem

from floorplanner.plancheck import PlanCheckOverlay, problem_spots

pytestmark = [pytest.mark.io, pytest.mark.walls]

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _load(win, name):
    win.load_data(json.loads((EXAMPLES / name).read_text(encoding="utf-8")))
    return win


def _markers(scene):
    return [it for it in scene.items() if getattr(it, "_fp_plan_marker", False)]


# -- detection ---------------------------------------------------------------
def test_problem_spots_find_the_gaps_a_known_plan_carries(fp, win):
    """planc1 carries four 1.5" divider gaps (test_design_bridge pins the
    count). The scan lists them as gap spots on the floor being edited, each
    with a four-number plan rectangle."""
    _load(win, "planc1.json")
    spots, other, unplaceable, doc = problem_spots(win)
    gaps = [s for s in spots if s.kind == "gap"]
    assert len(gaps) >= 4, "the plan's own divider gaps must be found"
    assert all(s.floor == win.active_floor for s in gaps)
    assert all(len(s.rect) == 4 for s in gaps)
    # other/unplaceable are now LISTS of ProblemSpot (shown dimmed), not counts
    assert isinstance(other, list) and isinstance(unplaceable, list)
    assert doc.get("rooms"), "the scan returns the doc it ran against"


def test_a_fresh_plan_has_nothing_to_box(fp, win):
    """An empty, valid plan yields no spots and leaves the overlay empty."""
    spots, other, unplaceable, doc = problem_spots(win)
    assert spots == []
    assert other == [] and unplaceable == []


# -- the overlay and the three actions ---------------------------------------
def test_check_plan_boxes_then_toggles_then_clears(fp, win):
    _load(win, "planc1.json")
    spots = win.check_plan()
    scene = win.scene
    assert spots, "the loaded plan has problems to box"

    boxes = _markers(scene)
    assert len(boxes) == len(spots)
    assert all(isinstance(b, QGraphicsRectItem) for b in boxes)
    # the actions now reflect a live scan
    assert win.a_plan_show.isChecked() and win.a_plan_show.isEnabled()
    assert win.a_plan_clear.isEnabled()
    # each box is click-through (does not steal clicks from the wall beneath)
    # and stamped with the floor it was computed on
    for b in boxes:
        assert b.acceptedMouseButtons() == Qt.MouseButton.NoButton
        assert b.floor == win.active_floor
        assert b.zValue() >= PlanCheckOverlay.ZVALUE

    # Show/hide toggles visibility without recomputing
    win.a_plan_show.setChecked(False)
    assert all(not b.isVisible() for b in boxes)
    assert _markers(scene) == boxes, "hiding must not remove the boxes"
    win.a_plan_show.setChecked(True)
    assert all(b.isVisible() for b in boxes)

    # Clear removes them and disables the three items
    win.clear_plan_problems()
    assert _markers(scene) == []
    assert not win.a_plan_show.isEnabled() and not win.a_plan_show.isChecked()
    assert not win.a_plan_clear.isEnabled()
    assert not win.a_plan_list.isEnabled()


def test_a_rescan_replaces_the_previous_boxes(fp, win):
    """Running Check plan twice does not accumulate boxes."""
    _load(win, "planc1.json")
    first = win.check_plan()
    again = win.check_plan()
    assert len(_markers(win.scene)) == len(again) == len(first)


def test_check_plan_and_list_opens_the_navigable_list(fp, win):
    """The Edit ▸ Check plan menu action (`check_plan_and_list`) scans, boxes,
    AND opens the non-modal navigator, so the problems are a CLICKABLE LIST --
    one row per boxed problem -- not only boxes and a status line. The bare
    `check_plan` scan stays box-only (for macros and tests), popping no window."""
    _load(win, "planc1.json")
    win._problems_dialog = None
    # the bare scan boxes and enables List, but pops no window on its own
    spots = win.check_plan()
    assert spots, "the loaded plan has problems"
    assert getattr(win, "_problems_dialog", None) is None, "the scan alone pops nothing"
    assert win.a_plan_list.isEnabled(), "but List is now available"

    # the menu action pairs the scan with the navigator
    again = win.check_plan_and_list()
    assert len(again) == len(spots)
    dlg = win._problems_dialog
    assert dlg is not None and dlg.isVisible() and not dlg.isModal()
    assert len(dlg.messages) == len(spots), "one row per boxed problem"


def _focus_markers(scene):
    return [it for it in scene.items() if getattr(it, "_fp_focus_marker", False)]


def test_list_plan_problems_opens_the_navigable_list(fp, win):
    """Edit ▸ List plan problems… opens the non-modal navigator for the boxed
    problems -- one row each. Selecting a row adds the HEAVY BLUE focus box on
    that problem's precise point (distinct from the red at-a-glance boxes, whose
    count is unchanged). It needs a prior scan: with none, it opens nothing."""
    _load(win, "planc1.json")
    win._plancheck_spots = []
    assert win.list_plan_problems() is None, "nothing to list without a scan"

    spots = win.check_plan()
    dlg = win.list_plan_problems()
    assert dlg is not None and dlg.isVisible() and not dlg.isModal()
    assert dlg is win._problems_dialog
    assert len(dlg.messages) == len(spots), "one row per boxed problem"

    red_before = len(_markers(win.scene))
    dlg.list.setCurrentRow(0)                    # navigate to the first
    assert len(_markers(win.scene)) == red_before, "the red boxes are untouched"
    assert len(_focus_markers(win.scene)) == 1, "the selected problem is focused"
    dlg.close()
    assert _focus_markers(win.scene) == [], "closing clears the focus box"


def test_clear_closes_the_open_list(fp, win):
    """Clear plan problems closes the navigator too -- it has nothing left to
    point at -- and drops the kept spots so List disables."""
    _load(win, "planc1.json")
    win.check_plan()
    dlg = win.list_plan_problems()
    assert dlg is not None
    win.clear_plan_problems()
    assert getattr(win, "_problems_dialog", None) is None
    assert not win.a_plan_list.isEnabled()
    assert win.list_plan_problems() is None


def test_check_plan_scan_matches_the_unified_validator_set(fp, win):
    """UNIFY (2026-12): the three surfaces share ONE basis. Check plan's scan
    used to run check() without boundary=True and so dropped the I15 outline
    findings that file-open and Save both report -- three surfaces, three
    different lists. Its invariant messages now equal exactly
    check(doc, deep=True, boundary=True)."""
    from floorplanner.design.validate import check
    from floorplanner.walls import normalize_walls
    win.load_path(str(EXAMPLES / "roundedMultifloor.json"))
    normalize_walls(win.scene)                   # the measured I15 producer
    spots, other, unplaceable, doc = problem_spots(win)
    scan = {s.label for s in spots + other + unplaceable if s.kind == "invariant"}
    assert scan == set(check(doc, deep=True, boundary=True))
    assert any(m.startswith("I15") for m in scan), "I15 is now surfaced"


def test_list_shows_off_floor_and_unplaceable_rows_dimmed(fp, win):
    """Nothing the scan finds disappears from the list: active-floor problems are
    the primary (boxed) rows, while off-floor and unplaceable ones are listed
    too, GREYED, each with the reason it is not boxed here."""
    from floorplanner.plancheck import ProblemSpot
    _load(win, "planc1.json")
    win.check_plan()                             # makes the overlay + doc
    win._plancheck_spots = [
        ProblemSpot(win.active_floor, (0, 0, 24, 24), "I11 rooms 'A','B' overlap",
                    "invariant")]
    win._plancheck_other = [
        ProblemSpot("Upper", (0, 0, 24, 24), "I11 rooms 'C','D' overlap",
                    "invariant")]
    win._plancheck_unplaceable = [
        ProblemSpot(None, (), "I99 something that cannot be placed", "invariant")]
    dlg = win.list_plan_problems()
    assert len(dlg.messages) == 3, "every problem is listed, none dropped"
    assert dlg._dim[0] is None, "the active-floor problem is a primary row"
    assert dlg._dim[1] and "on floor 'Upper'" in dlg._dim[1], "off-floor dimmed"
    assert dlg._dim[2] and "cannot be located" in dlg._dim[2], "unplaceable dimmed"
    dlg.close()


def test_reopening_a_plan_resets_the_overlay_so_a_rescan_is_safe(fp, win):
    """REGRESSION (0xC0000374 heap corruption, his crash on Check plan after
    reopening a file WITHOUT saving). Check plan's overlay is made once and
    reused; its red boxes are QGraphicsRectItems the scene OWNS. A reopen calls
    scene.clear(), freeing those items -- but the overlay kept Python wrappers
    to them, and a QGraphicsRectItem is not a QObject, so sip cannot invalidate
    a freed one and the next show_spots -> clear called removeItem on freed
    memory. The fix tears the overlay down (while its items are live) before
    every scene clear, so after a reopen the overlay holds no stale items and a
    rescan is safe. This is the project (`floorplanner-json`) load path."""
    _load(win, "planc1.json")
    first = win.check_plan_and_list()
    assert first and win._plan_overlay.items, "the first scan boxed problems"
    assert win.a_plan_list.isEnabled() and win._problems_dialog is not None

    _load(win, "planc1.json")                    # reopen, no save -- the trigger
    assert win._plan_overlay.items == [], "the overlay forgot the freed boxes"
    assert _markers(win.scene) == [], "no boxes survive the reopen"
    assert not win.a_plan_list.isEnabled(), "List disabled until the next scan"
    assert not win.a_plan_clear.isEnabled()
    assert getattr(win, "_problems_dialog", None) is None, "the navigator closed"

    again = win.check_plan()                     # must not corrupt the heap
    assert again and len(_markers(win.scene)) == len(again)


def test_reopening_a_design_file_resets_the_overlay(fp, win):
    """The same teardown on the DESIGN (`floorplanner-design`) load path, which
    is a different sink (`apply_design_to_scene`) and the one his Wiscaway file
    takes. The frozen design fixture boxes nothing on its own active floor, so
    the overlay is driven to the crash precondition directly -- it holding a
    scene-owned rect when the reopen's scene.clear() frees it."""
    from floorplanner.plancheck import ProblemSpot
    doc = json.loads(
        (Path(__file__).resolve().parent.parent / "fixtures"
         / "wiscaway-2level-stacked-floor.json").read_text(encoding="utf-8"))
    win.load_data(doc)
    win.check_plan()                             # makes _plan_overlay
    win._plan_overlay.show_spots(
        [ProblemSpot(win.active_floor, (0, 0, 24, 24), "x", "invariant")])
    assert win._plan_overlay.items, "the overlay now holds a scene-owned rect"

    win.load_data(doc)                           # reopen -> apply_design_to_scene
    assert win._plan_overlay.items == [], "the design reopen forgot the freed box"
    assert _markers(win.scene) == []


def test_check_plan_reports_a_scan_crash_instead_of_aborting(
        fp, win, monkeypatch, tmp_path):
    """DEFECT 26 CLASS: `check_plan` is a Qt slot, and its scan walks the live
    scene, which during an edit can hold transient geometry the scan was never
    handed on save. An exception there used to escape the slot and `abort()`
    the app, losing the user's work. The guard turns it into a reported,
    survivable failure: no raise, no boxes, the plan untouched, and the fault
    persisted to disk for diagnosis."""
    import json as _json

    import floorplanner.plancheck as plancheck

    _load(win, "planc1.json")
    before = win.snapshot()

    def boom(_win):
        raise RuntimeError("transient half-built wall")

    # check_plan imports problem_spots from the module at call time, so
    # patching it on the module is what the slot will see.
    monkeypatch.setattr(plancheck, "problem_spots", boom)
    monkeypatch.setenv("FP_VERIFY_DUMP", str(tmp_path))

    result = win.check_plan()                    # must NOT raise

    assert result == [], "a failed scan boxes nothing"
    assert _markers(win.scene) == [], "a failed scan leaves no boxes"
    assert win.snapshot() == before, "a failed scan does not touch the plan"
    # the Clear action is not left enabled as if a live scan had boxed anything
    assert not win.a_plan_clear.isEnabled()

    # the fault is persisted: traceback + the plan that produced it
    dumps = list(tmp_path.glob("plancheck-*.json"))
    assert len(dumps) == 1, "the crash is written to disk for diagnosis"
    payload = _json.loads(dumps[0].read_text(encoding="utf-8"))
    assert payload["where"] == "check_plan"
    assert "transient half-built wall" in payload["traceback"]
    assert payload["document"] is not None


# -- the boxes are presentation, never document ------------------------------
def test_boxes_never_enter_the_document_or_dirty_the_plan(fp, win):
    """The markers are plain rect items: the canonical snapshot is byte-equal
    with them on the scene, so they cannot save, dirty or print."""
    _load(win, "planc1.json")
    before = win.snapshot()
    win.check_plan()
    assert _markers(win.scene), "the boxes really are on the scene"
    assert win.snapshot() == before, "the red boxes changed the document"


# -- the boxes belong to their floor -----------------------------------------
def test_boxes_follow_the_active_floor(fp, win):
    """A box carries its floor, so the floor-visibility machinery hides it the
    moment you leave that floor and shows it again on return -- no coupling to
    the floor-switch path."""
    _load(win, "planc1.json")
    home = win.active_floor
    win.check_plan()
    boxes = _markers(win.scene)
    assert boxes and all(b.isVisible() for b in boxes)

    win.new_floor_named("Upper")            # creates and switches to Upper
    assert win.active_floor == "Upper"
    assert all(not b.isVisible() for b in boxes), \
        "the ground-floor boxes hide while another floor is edited"

    win.switch_floor(home)
    assert all(b.isVisible() for b in boxes)
