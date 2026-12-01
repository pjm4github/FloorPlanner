"""0394 Phase C: the removal audit log.

When a referenceable item (a furnishing, wall, opening, room, roof) leaves the
plan, its STABLE session label is appended to a per-document trail, so a
reference that stops resolving can still be traced to what became of it. The log
rides `snapshot()`, so undo rewinds it: the trail names only what is NET gone,
never an item a later undo brought back. It is written to the file and read back,
and `tools/whichitem.py` reports it so a quoted label that is no longer live
still resolves to "removed".
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QPointF

pytestmark = pytest.mark.io

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def _load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def _place(fp, win, kind="sofa", pos=(120.0, 120.0)):
    it = fp.make_furnishing(kind, QPointF(*pos))
    win.scene.addItem(it)
    _ = it.uid                      # mint the stable label
    win._commit_if_changed()        # settle a clean baseline
    return it


def test_deleting_a_furnishing_logs_its_stable_label(fp, win):
    it = _place(fp, win)
    label = it.uid
    it.setSelected(True)
    win.delete_selected()
    assert len(win._removals) == 1
    e = win._removals[0]
    assert e["label"] == label and e["kind"] == "sofa"
    assert e["cause"] == "delete"
    assert e["level"] and len(e["pos"]) == 2


def test_the_log_rides_the_snapshot_and_undo_rewinds_it(fp, win):
    it = _place(fp, win)
    label = it.uid
    it.setSelected(True)
    win.delete_selected()
    win._commit_if_changed()
    assert win.snapshot().get("removals"), "the log did not reach the snapshot"

    win.undo()
    assert win._removals == [], "undo did not rewind the removal log"
    assert any(isinstance(i, fp.FurnishingItem) for i in win.scene.items()), \
        "undo did not bring the item back"

    win.redo()
    assert [e["label"] for e in win._removals] == [label], \
        "redo did not restore the removal entry"


def test_the_log_rides_save_and_open(fp, win):
    it = _place(fp, win)
    label = it.uid
    it.setSelected(True)
    win.delete_selected()
    win._commit_if_changed()
    doc = win.design_document()
    assert doc.get("removals"), "the log was not written to the document"

    win.open_document(doc, interactive=False)
    assert [e["label"] for e in win._removals] == [label], \
        "the removal log did not survive save/open"


def test_a_plan_with_no_removals_carries_no_block(fp, win):
    win.open_document(_load("symmetricP1.json"), interactive=False)
    assert win._removals == []
    assert "removals" not in win.snapshot(), "an empty log wrote a block"
    # a plan nothing was removed from stays free of the block across save/open --
    # so the feature never introduces drift on an untouched corpus plan
    assert "removals" not in win.design_document()
    win.open_document(win.design_document(), interactive=False)
    assert win._removals == [] and "removals" not in win.snapshot()


def test_deleting_a_wall_logs_the_wall_and_each_opening(fp, win):
    win.open_document(_load("symmetricP1.json"), interactive=False)
    wall = next(w for w in win.scene.items()
                if isinstance(w, fp.WallItem) and w.openings)
    wall_label = wall.uid
    op_labels = {op.uid for op in wall.openings}
    wall.setSelected(True)
    win.delete_selected()
    logged = {e["label"] for e in win._removals}
    assert wall_label in logged, "the deleted wall was not logged"
    assert op_labels <= logged, "an opening on the deleted wall was not logged"


def test_whichitem_resolves_a_removed_label(fp, win, tmp_path):
    it = _place(fp, win)
    label = it.uid
    it.setSelected(True)
    win.delete_selected()
    win._commit_if_changed()
    plan = tmp_path / "with_removal.json"
    plan.write_text(json.dumps(win.design_document()), encoding="utf-8")

    out = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "whichitem.py"), str(plan),
         label, "--json"],
        capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    assert data[label]["removals"], f"{label} was not found in the removal log"
    assert data[label]["removals"][0]["cause"] == "delete"
    assert not data[label]["items"], f"{label} should not be a LIVE item"


def test_the_log_removals_switch_suppresses_logging(fp, win):
    # 0396: File > Settings 'Log removals' off -> no new entries. Existing ones
    # are kept (off suppresses new logging only).
    from floorplanner.config import SETTINGS
    was = SETTINGS.get("log_removals", True)
    try:
        SETTINGS["log_removals"] = False
        it = _place(fp, win)
        it.setSelected(True)
        win.delete_selected()
        assert win._removals == [], "logging was off but an entry was recorded"
    finally:
        SETTINGS["log_removals"] = was


def test_deleting_a_roof_logs_it_without_composing_clips(fp, win, monkeypatch):
    # 0395-ruling order 3: can deleting a roof loop or block in the removal-log
    # code? No -- _log_removal reads only a roof's CACHED bounds (sceneBoundingRect
    # -> boundingRect -> self._bounds) and a minted label; it never composes the
    # roof clips (roofclip.compute_roof_clips, the D91 non-convergent path). This
    # pins that: a roof delete logs its label and triggers ZERO clip composes.
    import floorplanner.roofclip as roofclip
    roof = fp.RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0)
    win.scene.addItem(roof)
    _ = roof.uid
    win._commit_if_changed()
    calls = {"n": 0}
    real = roofclip.compute_roof_clips
    monkeypatch.setattr(roofclip, "compute_roof_clips",
                        lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1),
                                         real(*a, **k))[1])
    roof.setSelected(True)
    win.delete_selected()
    assert any(e["kind"] == "roof" for e in win._removals), "the roof was not logged"
    assert calls["n"] == 0, "deleting a roof composed clips in the removal-log path"


def test_show_removal_log_reader_is_safe_empty_and_full(fp, win, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **k: shown.append(a[-1])))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append(self.text()))
    win.show_removal_log()                       # empty: the information path
    it = _place(fp, win)
    it.setSelected(True)
    win.delete_selected()
    win.show_removal_log()                       # non-empty: the list path
    assert len(shown) == 2 and it.kind in shown[1]
