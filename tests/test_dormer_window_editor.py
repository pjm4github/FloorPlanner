"""Phase C (0291): the dormer owns its face windows as ONE record, viewed
many ways. The End-On dialog (`RoofEndOnDialog`) is the editor -- it seeds
from `roof.openings`, add/edit/remove work a working copy, and `apply()`
writes it back. The plan draws those windows as a READ-ONLY shadow via
`RoofItem.dormer_face_window_spans()`, which `paint()` reads; the floor's own
wall windows are untouched. `_DormerWindowDialog` validates the size code so
a bad one never reaches the record.
"""
import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QDialog

from floorplanner.dialogs import RoofEndOnDialog, _DormerWindowDialog
from floorplanner.roofs import RoofItem

pytestmark = pytest.mark.gui

WIN = {"kind": "window", "code": "4860",
       "anchor": {"from": "v1", "offset_in": 0.0}, "sill_in": 36.0}


def _host(scene):
    h = RoofItem(QPointF(-40, 100), QPointF(440, 100), eaves_h_in=96.0,
                 ridge_h_in=300.0, overhang_in=0.0, span_in=[170.0, 170.0],
                 gable=[True, True], marker_end=1)
    h.floor = "default"
    scene.addItem(h)
    return h


def _dormer(scene, openings=None):
    d = RoofItem(QPointF(200, 240), QPointF(200, 160), eaves_h_in=180.0,
                 ridge_h_in=240.0, overhang_in=0.0, span_in=[40.0, 40.0],
                 wall_span_in=[40.0, 40.0], gable=[True, True], marker_end=0,
                 host=_host(scene), openings=openings)
    d.floor = "default"
    scene.addItem(d)
    return d


# -- the editor -----------------------------------------------------------

def test_the_dialog_seeds_the_window_list_from_the_record(scene):
    d = _dormer(scene, openings=[dict(WIN)])
    dlg = RoofEndOnDialog(d)
    assert dlg._dormer
    assert len(dlg._win_panel._openings) == 1
    assert dlg._win_panel._openings[0]["code"] == "4860"
    assert dlg._win_panel.lst_windows.count() == 1


def test_the_window_dialog_offers_the_cheeks_and_stores_the_wall(scene):
    # Patrick 2026-12-20: a dormer window can go on the face OR either cheek.
    # The dialog offers the walls the dormer has, and stores the chosen wall.
    d = _dormer(scene)                       # proud -> face + two cheeks
    dlg = RoofEndOnDialog(d)
    assert dlg._win_panel._wall_choices() == ["face", "cheek_left", "cheek_right"]
    wdlg = _DormerWindowDialog(None, dlg, sill_floor_in=0.0, ceiling_in=240.0,
                               walls=dlg._win_panel._wall_choices())
    vals = [wdlg.cb_wall.itemData(i) for i in range(wdlg.cb_wall.count())]
    assert vals == ["face", "cheek_left", "cheek_right"]
    wdlg.cb_wall.setCurrentIndex(vals.index("cheek_left"))
    wdlg.ed_code.setText("2030")
    assert wdlg.opening()["wall"] == "cheek_left"


def test_a_window_on_a_cheek_lists_with_its_wall_named(scene):
    d = _dormer(scene, openings=[{**WIN, "id": "w1", "wall": "cheek_left"}])
    dlg = RoofEndOnDialog(d)
    assert dlg._win_panel.lst_windows.item(0).text().startswith("Left cheek:")


def test_a_face_only_dormer_defaults_the_wall_to_face(scene):
    # a dormer with no cheeks keeps the plain one-wall dialog; the record still
    # carries wall == face.
    wdlg = _DormerWindowDialog(None, None, sill_floor_in=0.0, ceiling_in=240.0,
                               walls=["face"])
    assert wdlg.opening()["wall"] == "face"


def test_the_window_list_expands_a_row_per_window(scene):
    # 0459: the list sizes to its rows -- it grows when a window is added and
    # shrinks when one is removed, up to a cap after which it scrolls.
    d = _dormer(scene, openings=[dict(WIN)])
    dlg = RoofEndOnDialog(d)
    panel = dlg._win_panel
    h1 = panel.lst_windows.height()
    panel._openings.append({**WIN, "id": "w2"})
    panel.refresh()
    h2 = panel.lst_windows.height()
    assert h2 > h1, "the list grew a row for the second window"
    panel._openings[:] = panel._openings[:1]
    panel.refresh()
    assert panel.lst_windows.height() == pytest.approx(h1), "and shrank back"


def test_apply_writes_the_working_copy_back_to_the_roof(scene):
    d = _dormer(scene, openings=[])
    dlg = RoofEndOnDialog(d)
    dlg._win_panel._openings.append(dict(WIN))
    assert dlg.apply() is True
    assert len(d.openings) == 1
    assert d.openings[0]["code"] == "4860"
    assert d.openings[0]["anchor"] == {"from": "v1", "offset_in": 0.0}
    # the write is a copy -- mutating the dialog's list no longer touches the roof
    dlg._win_panel._openings.clear()
    assert len(d.openings) == 1


def test_add_edit_remove_drive_the_working_copy(scene, monkeypatch):
    d = _dormer(scene, openings=[])
    dlg = RoofEndOnDialog(d)
    panel = dlg._win_panel

    def _accept_with(opening):
        monkeypatch.setattr(_DormerWindowDialog, "exec",
                            lambda self: QDialog.DialogCode.Accepted)
        monkeypatch.setattr(_DormerWindowDialog, "opening",
                            lambda self: dict(opening))

    _accept_with(WIN)
    panel._add_window()
    assert [o["code"] for o in panel._openings] == ["4860"]
    assert panel.lst_windows.count() == 1

    _accept_with({**WIN, "code": "3040"})
    panel.lst_windows.setCurrentRow(0)
    panel._edit_window()
    assert panel._openings[0]["code"] == "3040"

    panel.lst_windows.setCurrentRow(0)
    panel._remove_window()
    assert panel._openings == []


def test_the_window_dialog_refuses_a_bad_size_code(scene):
    bad = _DormerWindowDialog({**WIN, "code": "nope"})
    bad.accept()
    assert bad.result() != int(QDialog.DialogCode.Accepted)
    assert bad.lab_err.text()                     # the error is shown, not silent
    good = _DormerWindowDialog(dict(WIN))
    assert good.opening()["code"] == "4860"
    assert good.opening()["kind"] == "window"


def test_the_window_dialog_mints_a_schema_valid_id_and_keeps_it_on_edit(scene):
    import re
    fresh = _DormerWindowDialog({"code": "4860", "anchor": {"from": "v1", "offset_in": 0.0}})
    oid = fresh.opening()["id"]                 # a new window: a fresh id is minted
    assert re.match(r"^[A-Za-z][A-Za-z0-9_-]*$", oid)
    kept = _DormerWindowDialog({**WIN, "id": "o7"})
    assert kept.opening()["id"] == "o7"         # an existing window keeps its id


def test_a_plain_roof_s_window_editor_adds_no_openings_when_untouched(scene):
    # 0482: a plain roof now HAS a window editor (its own gable-end windows), but
    # opening the dialog and applying without adding anything leaves it empty.
    rf = RoofItem(QPointF(0, 0), QPointF(200, 0), eaves_h_in=96.0,
                  ridge_h_in=150.0, overhang_in=0.0, span_in=[100.0, 100.0])
    rf.floor = "default"
    scene.addItem(rf)
    dlg = RoofEndOnDialog(rf)
    assert not dlg._dormer
    assert dlg.win_panel is not None
    dlg.apply()
    assert rf.openings == []


def test_a_dormer_collapses_the_elevation_tab_onto_the_thumbnail(scene):
    # 0461: a dormer's face window draws on the Parameters thumbnail, so the
    # redundant Elevation tab is gone and the thumbnail carries the window + the
    # dormer-floor reference its sill is measured from. 0482: a dormer has no
    # second tab (no plain-roof Windows tab either).
    d = _dormer(scene, openings=[dict(WIN)])
    dlg = RoofEndOnDialog(d)
    assert dlg.tabs.count() == 1, "a dormer has a single tab"
    assert dlg.win_panel is None
    assert len(dlg.canvas.windows) == 1, "the face window is on the thumbnail"
    assert dlg.canvas.dormer_floor is not None
    # the thumbnail tracks the working copy, not just the saved state: the
    # panel's refill calls back `_sync_face_windows` (0475)
    dlg._win_panel._openings.append({**WIN, "id": "w2"})
    dlg._win_panel.refresh()
    assert len(dlg.canvas.windows) == 2


def test_a_plain_roof_gets_a_windows_tab(scene):
    # 0482: a plain gable roof's dialog is Properties + Windows (the dormer
    # dialog's twin); the old read-only Elevation tab is gone.
    rf = RoofItem(QPointF(0, 0), QPointF(200, 0), eaves_h_in=96.0,
                  ridge_h_in=150.0, overhang_in=0.0, span_in=[100.0, 100.0])
    rf.floor = "default"
    scene.addItem(rf)
    dlg = RoofEndOnDialog(rf)
    assert dlg.tabs.count() == 2
    assert [dlg.tabs.tabText(i) for i in range(2)] == ["Properties", "Windows"]
    assert dlg.win_panel is not None


def test_the_windows_panel_works_standalone(scene):
    # 0475: the window editor is a reusable widget (so the parametric dormer
    # dialog can embed the same one). On its own it owns a working copy,
    # returns it via openings(), and calls on_change on every refill.
    from floorplanner.dialogs import DormerWindowsPanel
    d = _dormer(scene, openings=[dict(WIN)])
    calls = []
    panel = DormerWindowsPanel(d, d.openings, ridge_in=lambda: 240.0,
                               on_change=lambda: calls.append(1))
    assert panel.lst_windows.count() == 1
    assert panel.openings()[0]["code"] == "4860"
    assert calls, "on_change fired on the initial refill"
    # openings() hands back a copy -- editing the panel does not touch the roof
    panel._openings.append({**WIN, "id": "w2"})
    panel.refresh()
    assert len(panel.openings()) == 2
    assert len(d.openings) == 1, "the source roof list is untouched"


# -- the plan shadow ------------------------------------------------------

def test_the_shadow_has_one_span_per_window_positioned_on_the_face(scene):
    d = _dormer(scene, openings=[dict(WIN)])
    spans = d.dormer_face_window_spans()
    assert len(spans) == 1
    a, b = spans[0]
    import math
    # a 4860 window is 48" wide, so its plan span is 48" long
    assert abs(math.hypot(b.x() - a.x(), b.y() - a.y()) - 48.0) < 0.5


def test_a_window_off_the_face_or_with_a_bad_code_is_skipped(scene):
    d = _dormer(scene, openings=[
        {**WIN, "code": "bad"},                                   # unparseable
        {**WIN, "anchor": {"from": "v1", "offset_in": 500.0}},    # wholly off the 80" face
        dict(WIN),                                                # the one good one
    ])
    assert len(d.dormer_face_window_spans()) == 1


def test_no_host_means_no_shadow(scene):
    d = _dormer(scene, openings=[dict(WIN)])
    d.host = None
    assert d.dormer_face_window_spans() == []
