"""0412 -- the plan's geographic SITE: a document-level datum (doc["site"],
lat/lon + a North heading) edited through the North-arrow overlay, round-tripped
on the window like the removal log, validated by the schema, drawn on screen and
in the PDF title block.

The location/heading is NOT a furnishing: one block per plan, API-ready. These
tests cover the editor logic (`site_location`), the round trip, the schema, the
on-screen compass geometry, and the title-block arrow.
"""
import io

import pytest

from floorplanner.parametric.site_location import SITE_LOCATION as K


# -- the editor logic (Qt-free) ---------------------------------------------
def test_normalize_clamps_and_wraps():
    st = K.normalize({"lat": 200, "lon": -400, "north_deg": 450})
    assert st == {"lat": 90.0, "lon": -180.0, "north_deg": 90.0}


def test_evaluate_advisory_only_when_unset():
    _, f0 = K.evaluate({"lat": 0, "lon": 0, "north_deg": 0}, {})
    assert any(x.rule_id == "site.unset" for x in f0)
    _, f1 = K.evaluate({"lat": 43.07, "lon": -89.4, "north_deg": 0}, {})
    assert not f1


def test_to_state_keeps_only_the_three_keys():
    st = K.to_state({"lat": 1.0, "lon": 2.0, "north_deg": 3.0,
                     "acknowledged": ["q"], "junk": 9})
    assert st == {"lat": 1.0, "lon": 2.0, "north_deg": 3.0}


def test_cardinal_reads_the_heading():
    for deg, want in ((0, "N"), (90, "E"), (180, "S"), (270, "W"), (46, "NE")):
        d, _ = K.evaluate({"lat": 1, "lon": 1, "north_deg": deg}, {})
        assert d["cardinal"] == want, (deg, d["cardinal"])


def test_plan_symbol_needle_points_up_at_north_zero():
    # the needle is the last 'line' prim: (op, cx, cf, tipx, tipf); up = tipf<cf
    sym = K.plan_symbol({"north_deg": 0})
    needle = [p for p in sym["prims"] if p[0] == "line"][-1]
    _, cx, cf, tipx, tipf = needle
    assert abs(tipx - cx) < 1e-6 and tipf < cf


def test_plan_symbol_needle_points_right_at_ninety():
    sym = K.plan_symbol({"north_deg": 90})
    needle = [p for p in sym["prims"] if p[0] == "line"][-1]
    _, cx, cf, tipx, tipf = needle
    assert tipx > cx and abs(tipf - cf) < 1e-6


# -- the document round trip (full window) ----------------------------------
def test_site_rides_the_document(win):
    win._site = {"lat": 43.07, "lon": -89.4, "north_deg": 35.0}
    want = {"lat": 43.07, "lon": -89.4, "north_deg": 35.0}
    assert win.design_document().get("site") == want
    assert win.snapshot().get("site") == want


def test_no_site_block_without_a_site(win):
    win._site = {}
    assert "site" not in win.design_document()
    assert "site" not in win.snapshot()


def test_load_data_restores_the_site(win):
    win._site = {"lat": 10.0, "lon": 20.0, "north_deg": 15.0}
    doc = win.design_document()
    win._site = {}
    win.load_data(doc)
    assert win._site == {"lat": 10.0, "lon": 20.0, "north_deg": 15.0}


def test_site_document_validates_against_the_schema(win):
    from floorplanner.design.validate import check
    win._site = {"lat": 43.07, "lon": -89.4, "north_deg": 35.0}
    errs = check(win.design_document(), deep=True)
    assert not errs, errs


# -- the on-screen compass (Qt, offscreen) ----------------------------------
def test_north_arrow_rect_sits_inside_the_viewport():
    from PyQt6.QtCore import QRectF
    from floorplanner.site_marker import north_arrow_rect
    vp = QRectF(0, 0, 900, 650)
    assert vp.contains(north_arrow_rect(vp))


def test_draw_north_arrow_runs(qapp):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QImage, QPainter
    from floorplanner.site_marker import draw_north_arrow
    img = QImage(220, 220, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    try:
        draw_north_arrow(p, QRectF(0, 0, 220, 220), 35.0)
    finally:
        p.end()


# -- the PDF title-block arrow ----------------------------------------------
def test_title_block_north_arrow_draws():
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas

    from floorplanner.export.fp2pdf import Sheet
    s = object.__new__(Sheet)             # only `self.c` is needed by the method
    s.c = canvas.Canvas(io.BytesIO())
    s._title_north_arrow(100.0, 100.0, 12.0, 35.0)   # must not raise
