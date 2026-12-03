"""0413 -- the North arrow as an ON-PLAN scene item: a surveyor's arrow the
window rebuilds from doc["site"] after every scene rebuild, draggable to move,
with a rotate grip that writes north_deg, and the position riding doc["site"].
"""
from PyQt6.QtCore import QPointF


def _arrow(win):
    return win._north_item


def test_window_builds_the_arrow_at_startup(win):
    from floorplanner.site_marker import NorthArrowItem
    a = _arrow(win)
    assert isinstance(a, NorthArrowItem)
    assert a.scene() is win.scene


def test_sync_sets_position_and_heading(win):
    win._site = {"north_deg": 90.0, "pos": [120.0, 240.0]}
    win.refresh_site_marker()
    a = _arrow(win)
    assert abs(a.rotation() - 90.0) < 1e-6
    assert a.pos() == QPointF(120.0, 240.0)


def test_default_position_when_site_has_none(win):
    from floorplanner.site_marker import default_pos
    win._site = {}
    win.refresh_site_marker()
    assert _arrow(win).pos() == default_pos()


def test_rotating_writes_north_deg(win):
    win._site = {}
    win.refresh_site_marker()
    a = _arrow(win)
    a._rotating = True                     # as the grip-drag sets it
    a.setRotation(123.0)
    a._write_site(north_deg=a.rotation())
    assert abs(win._site["north_deg"] - 123.0) < 1e-6


def test_moving_writes_pos(win):
    win._site = {}
    win.refresh_site_marker()
    _arrow(win).setPos(QPointF(333.0, 444.0))   # ItemScenePositionHasChanged
    assert win._site.get("pos") == [333.0, 444.0]


def test_sync_does_not_write_back(win):
    # placing/orienting from the datum must not dirty the plan or alter _site
    win._site = {"north_deg": 10.0, "pos": [5.0, 6.0]}
    win.refresh_site_marker()
    assert win._site == {"north_deg": 10.0, "pos": [5.0, 6.0]}


def test_show_toggle_removes_and_restores(win):
    win._set_site_visible(False)
    assert win._north_item is None
    win._set_site_visible(True)
    assert win._north_item is not None


def test_pos_round_trips_and_validates(win):
    from floorplanner.design.validate import check
    win._site = {"lat": 1.0, "lon": 2.0, "north_deg": 30.0, "pos": [50.0, 60.0]}
    doc = win.design_document()
    assert doc["site"]["pos"] == [50.0, 60.0]
    assert not check(doc, deep=True)


def test_arrow_rebuilt_after_a_load(win):
    win._site = {"north_deg": 45.0, "pos": [10.0, 20.0]}
    doc = win.design_document()
    win._site = {}
    win.load_data(doc)                     # -> apply_design_to_scene -> refresh
    a = _arrow(win)
    assert a is not None
    assert abs(a.rotation() - 45.0) < 1e-6
    assert a.pos() == QPointF(10.0, 20.0)


def test_title_block_surveyor_arrow_draws():
    import io

    import pytest
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas

    from floorplanner.export.fp2pdf import Sheet
    s = object.__new__(Sheet)
    s.c = canvas.Canvas(io.BytesIO())
    for deg in (0.0, 35.0, 180.0, 300.0):
        s._title_north_arrow(100.0, 100.0, 12.0, deg)   # must not raise
