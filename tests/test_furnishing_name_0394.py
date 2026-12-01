"""0394 Phase B: a furnishing carries a user-given NAME, renameable in the
canvas (the context menu's "Name…"), searchable in Find and shown in the red
callout -- the stable session label (Phase A) answers "which item is this across
saves", this answers "what does the user call it".

The catalog `name` (the kind: "Sofa", "Table lamp") stays the base used by the
tooltip and the Delete action; the user name is a separate `user_name` that wins
when set and falls back to the catalog name when empty, so an unnamed furnishing
reads exactly as it did before. The name rides the file's optional `name` field
(mirroring walls/rooms) and never reaches `snapshot()`'s identity... it is plan
state, so a rename marks the document dirty and saves like any other edit.
"""
import pytest
from PyQt6.QtCore import QPointF

pytestmark = pytest.mark.io


def _place(fp, win, kind="sofa", pos=(60.0, 60.0)):
    it = fp.make_furnishing(kind, QPointF(*pos))
    win.scene.addItem(it)
    return it


def _furn_recs(doc):
    return doc.get("furnishings") or []


def test_an_unnamed_furnishing_writes_no_name_and_reads_as_its_kind(fp, win):
    it = _place(fp, win)
    assert it.user_name == ""                       # default: no user name
    rec = _furn_recs(win.design_document())[0]
    assert "name" not in rec, "an unnamed furnishing wrote a name field"
    # Find still shows it, falling back to the catalog kind name
    from floorplanner.find import find_targets
    row = next(r for r in find_targets(win.scene) if r[5] is it)
    assert row[2] == it.name, "an unnamed furnishing lost its catalog name in Find"


def test_a_user_name_round_trips_through_the_saved_document(fp, win):
    it = _place(fp, win)
    it.user_name = "Reading nook"
    rec = _furn_recs(win.design_document())[0]
    assert rec.get("name") == "Reading nook", "the user name was not written"

    win.open_document(win.design_document(), interactive=False)
    live = next(i for i in win.scene.items() if isinstance(i, fp.FurnishingItem))
    assert live.user_name == "Reading nook", "the user name did not survive a round trip"


def test_find_surfaces_the_furnishing_by_its_user_name(fp, win):
    it = _place(fp, win)
    it.user_name = "Reading nook"
    from floorplanner.find import FindDialog
    dlg = FindDialog(win)
    dlg.box.setText("reading")                       # a fragment of the user name
    from PyQt6.QtCore import Qt
    surfaced = [dlg.list.item(i).data(Qt.ItemDataRole.UserRole)[0]
                for i in range(dlg.list.count())]
    assert it.uid in surfaced, "a Find by the user name did not land on the item"


def test_the_callout_shows_the_user_name_when_set(fp, win):
    it = _place(fp, win)
    from floorplanner.annotations import callout_text
    base = callout_text(it)
    assert it.name in base, "the unnamed callout dropped the catalog name"
    it.user_name = "Reading nook"
    named = callout_text(it)
    assert "Reading nook" in named, "the callout did not show the user name"


def test_rename_action_sets_and_clears_the_name_via_the_dialog(fp, win, monkeypatch):
    # the context menu's "Name…" calls _rename, which drives QInputDialog; mock
    # the dialog so the wiring is exercised without a live modal.
    from PyQt6.QtWidgets import QInputDialog
    it = _place(fp, win)

    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("Reading nook", True)))
    it._rename()
    assert it.user_name == "Reading nook", "the dialog result did not reach the item"

    # OK on an empty box clears the name; Cancel leaves it untouched
    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("  ", True)))
    it._rename()
    assert it.user_name == "", "an empty name did not clear the user name"

    it.user_name = "Keep me"
    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("ignored", False)))
    it._rename()
    assert it.user_name == "Keep me", "Cancel overwrote the name"


def test_renaming_marks_the_document_dirty(fp, win):
    it = _place(fp, win)
    win.open_document(win.design_document(), interactive=False)  # settle a clean baseline
    it = next(i for i in win.scene.items() if isinstance(i, fp.FurnishingItem))
    before = win.snapshot()
    it.user_name = "Reading nook"
    after = win.snapshot()
    assert before != after, "a rename left the plan snapshot unchanged (would not save)"
    rec = next(f for f in after["furnishings"])
    assert rec.get("name") == "Reading nook", "the name is absent from the snapshot"
