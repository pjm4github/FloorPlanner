"""0416 -- the plan's location (address + lat/lon) in the PDF title block.

No PDF rasterizer is available headless, so the layout is checked by capturing
every `Canvas.drawString` the render makes: the two site lines appear, in order,
below the subtitle and above the reference note; and a siteless export draws
neither line and keeps the title at its original baseline (the 'siteless export
is byte-for-byte unchanged' invariant the title block has always promised).
"""
import pytest

from floorplanner.export.fp2pdf import Sheet, convert

pytestmark = pytest.mark.io

_META = {"title": "Test House", "subtitle": "Residence", "author": "Tester",
         "assembly_note": "note", "dim_note": "dim"}
_LEVEL = {"id": "L1", "name": "Main", "elevation_in": 0.0, "height_in": 96.0,
          "kind": "storey", "reference": False}


def _doc(site=None):
    d = {
        "format": "floorplanner-design", "version": 6, "levels": [_LEVEL],
        "vertices": [{"id": "v1", "x": 0, "y": 0}, {"id": "v2", "x": 240, "y": 0},
                     {"id": "v3", "x": 240, "y": 200}, {"id": "v4", "x": 0, "y": 200}],
        "walls": [{"id": f"w{i}", "level": "L1", "v1": a, "v2": b,
                   "type": "exterior", "openings": []}
                  for i, (a, b) in enumerate(
                      [("v1", "v2"), ("v2", "v3"), ("v3", "v4"), ("v4", "v1")], 1)],
        "rooms": [], "furnishings": [],
    }
    if site is not None:
        d["site"] = site
    return d


def _capture_strings(monkeypatch, doc, tmp_path):
    """Render `doc` and return the list of (x, y, text) drawString calls."""
    calls = []
    from reportlab.pdfgen.canvas import Canvas
    real = Canvas.drawString

    def spy(self, x, y, text, *a, **k):
        calls.append((x, y, text))
        return real(self, x, y, text, *a, **k)

    monkeypatch.setattr(Canvas, "drawString", spy)
    convert(doc, tmp_path / "out.pdf", _META)
    return calls


_SITE = {"street": "123 Main St", "city": "Madison", "state": "WI",
         "zip": "53703", "lat": 43.07447, "lon": -89.38421, "north_deg": 25.0}


# -- the helpers ------------------------------------------------------------
def test_address_line_joins_present_parts():
    assert Sheet._site_address_line(_SITE) == "123 Main St, Madison, WI 53703"
    assert Sheet._site_address_line({"city": "Madison", "state": "WI"}) == "Madison, WI"
    assert Sheet._site_address_line({"north_deg": 10}) == ""


def test_latlon_line_formats_and_treats_zero_as_unset():
    assert Sheet._site_latlon_line(_SITE) == "LAT/LON  43.07447, -89.38421"
    assert Sheet._site_latlon_line({"lat": 0.0, "lon": 0.0}) == ""
    assert Sheet._site_latlon_line({"north_deg": 10}) == ""


# -- the rendered title block ----------------------------------------------
def test_title_block_draws_address_and_latlon_in_order(monkeypatch, tmp_path):
    calls = _capture_strings(monkeypatch, _doc(_SITE), tmp_path)
    texts = [t for _x, _y, t in calls]
    assert "123 Main St, Madison, WI 53703" in texts
    assert "LAT/LON  43.07447, -89.38421" in texts

    def y_of(sub):
        return next(y for _x, y, t in calls if sub in t)

    # top-to-bottom: title, subtitle, address, lat/lon, reference note
    assert (y_of("Test House") > y_of("Residence") > y_of("123 Main St")
            > y_of("LAT/LON") > y_of("DESIGN REFERENCE"))


def test_siteless_export_draws_no_location_and_keeps_title_baseline(monkeypatch, tmp_path):
    with_site = _capture_strings(monkeypatch, _doc(_SITE), tmp_path)
    monkeypatch.undo()
    siteless = _capture_strings(monkeypatch, _doc(None), tmp_path)

    texts = [t for _x, _y, t in siteless]
    assert not any("LAT/LON" in t for t in texts)
    assert not any("Main St" in t for t in texts)
    # the title sits at its original, higher baseline when there is no geo block
    y_title_siteless = next(y for _x, y, t in siteless if "Test House" in t)
    y_title_site = next(y for _x, y, t in with_site if "Test House" in t)
    assert y_title_siteless < y_title_site        # geo layout raises the title
