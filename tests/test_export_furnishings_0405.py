"""0405: PDF/DXF export fixes --
  * furnishings print as their real catalog SVG SYMBOL (not a reference box);
  * PARTITION walls are not printed;
  * no furnishing name/size ANNOTATION;
  * the Chief Architect DXF export no longer crashes on a `dormer` wall type.
"""
import xml.etree.ElementTree as ET

import pytest

from floorplanner.export import fp2dxf, fp2pdf

pytestmark = pytest.mark.io

META = {"title": "t", "subtitle": "", "author": "t",
        "assembly_note": "", "dim_note": ""}


# -- a recording reportlab-canvas stand-in -------------------------------
class _Path:
    def __init__(self, rec):
        self.rec = rec

    def moveTo(self, *a):
        self.rec.append(("moveTo", *a))

    def lineTo(self, *a):
        self.rec.append(("lineTo", *a))

    def close(self):
        self.rec.append(("close",))


class RecCanvas:
    def __init__(self):
        self.ops, self.path_ops, self.strings = [], [], []

    def beginPath(self):
        self.ops.append("beginPath")
        return _Path(self.path_ops)

    def drawPath(self, p, **k):
        self.ops.append("drawPath")

    def drawString(self, x, y, s):
        self.ops.append("drawString")
        self.strings.append(s)

    def stringWidth(self, *a):
        return 0.0

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def rec(*a, **k):
            self.ops.append(name)
        return rec


def _doc(walls, furnishings=()):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0}],
            "vertices": [{"id": "a", "x": 0.0, "y": 0.0},
                         {"id": "b", "x": 240.0, "y": 0.0},
                         {"id": "c", "x": 240.0, "y": 120.0},
                         {"id": "d", "x": 0.0, "y": 120.0}],
            "walls": walls, "rooms": [], "furnishings": list(furnishings)}


_BOX = [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"},
        {"id": "w2", "level": "L1", "v1": "b", "v2": "c", "type": "exterior"},
        {"id": "w3", "level": "L1", "v1": "c", "v2": "d", "type": "exterior"},
        {"id": "w4", "level": "L1", "v1": "d", "v2": "a", "type": "exterior"}]


def _sheet(doc, inc_furn=True):
    c = RecCanvas()
    s = fp2pdf.Sheet(c, doc, doc["levels"][0], fp2pdf._default_thickness(),
                     False, META, include_furnishings=inc_furn)
    return s, c


_EXT = {"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"}
_PART = {"id": "w2", "level": "L1", "v1": "a", "v2": "c", "type": "partition"}
_SOFA = {"id": "f1", "level": "L1", "kind": "sofa",
         "pos": [120.0, 60.0], "rotation": 0.0}


# -- the SVG renderer helpers --------------------------------------------
def test_svg_shape_helpers():
    rect = ET.Element("rect", {"x": "1", "y": "2", "width": "10", "height": "4"})
    loops, closed = fp2pdf._svg_loops("rect", rect)
    assert closed and loops == [[(1.0, 2.0), (11.0, 2.0), (11.0, 6.0), (1.0, 6.0)]]
    assert fp2pdf._svg_path_loops("M10 10 L20 10 L20 20 Z") == \
        [[(10.0, 10.0), (20.0, 10.0), (20.0, 20.0)]]
    assert fp2pdf._svg_path_loops("M0 0 S 1 1 2 2") == []     # S/T/A -> box fallback
    assert fp2pdf._furnishing_svg("sofa").is_file()
    assert fp2pdf._furnishing_svg("not-a-kind") is None


# -- A: furnishings print as their real symbol ---------------------------
def test_a_furnishing_draws_its_catalog_symbol(tmp_path):
    s, c = _sheet(_doc([_EXT], [_SOFA]))
    s.draw_furnishings()
    assert c.ops.count("drawPath") >= 4          # the sofa's SVG shapes, not one box


def test_furnishings_off_draws_nothing():
    s, c = _sheet(_doc([_EXT], [_SOFA]), inc_furn=False)
    s.draw_furnishings()
    assert c.ops.count("drawPath") == 0 and c.strings == []


# -- C: no furnishing name / size annotation -----------------------------
def test_a_furnishing_has_no_name_or_size_annotation():
    s, c = _sheet(_doc([_EXT], [_SOFA]))
    s.draw_furnishings()
    assert c.strings == [], c.strings            # the symbol speaks for itself


# -- B: a partition is not printed ---------------------------------------
def test_a_partition_wall_is_not_printed():
    # a closed box fixes the frame; the inside partition (a diagonal between two
    # corners) extends no bounds, so the ONLY difference would be its drawing
    part = {"id": "wp", "level": "L1", "v1": "a", "v2": "c", "type": "partition"}
    s1, c1 = _sheet(_doc(_BOX))
    s1.draw_walls()
    s2, c2 = _sheet(_doc(_BOX + [part]))
    s2.draw_walls()
    assert c2.path_ops == c1.path_ops            # the partition adds nothing


# -- D: the DXF export survives a dormer wall ----------------------------
def test_dxf_export_handles_a_dormer_wall(tmp_path):
    doc = {"format": "floorplanner-design", "version": 6, "units": "inches",
           "settings": {},
           "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                       "height_in": 96.0}],
           "vertices": [{"id": "a", "x": 0.0, "y": 0.0},
                        {"id": "b", "x": 120.0, "y": 0.0}],
           "walls": [{"id": "w1", "level": "L1", "v1": "a", "v2": "b",
                      "type": "dormer"}],
           "rooms": [], "furnishings": []}
    fp2dxf.convert(doc, tmp_path)                 # must not raise KeyError 'dormer'
    text = next(tmp_path.glob("*.dxf")).read_text(encoding="utf-8", errors="replace")
    assert "FP-WALLS" in text                     # the dormer wall landed on FP-WALLS
