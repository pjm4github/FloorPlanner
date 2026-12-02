"""0409: the PDF export fuses walls at their junctions.

The export drew each wall as its own stroked rectangle, so a T / L / cross joint
showed the inner rectangle edges as seams. Now each wall body is filled (its
joined ends extended half a thickness so corners fill solid) and its outline is
stroked MINUS the neighbours' bodies -- the same result the editor gets with Qt
path booleans, done here with pure geometry (no Qt, no polygon library).
"""
import math

import pytest

from floorplanner.export import fp2pdf
from floorplanner.export.fp2pdf import (_dist_pt_seg, _seg_in_convex,
                                        _subtract_unit)

pytestmark = pytest.mark.io

META = {"title": "t", "subtitle": "", "author": "t",
        "assembly_note": "", "dim_note": ""}
_SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10)]


# -- the geometry helpers ------------------------------------------------
def test_seg_in_convex_interval():
    t0, t1 = _seg_in_convex((5, -5), (5, 15), _SQUARE)      # vertical through
    assert abs(t0 - 0.25) < 0.02 and abs(t1 - 0.75) < 0.02


def test_seg_in_convex_outside_is_none():
    assert _seg_in_convex((20, 5), (30, 5), _SQUARE) is None


def test_seg_in_convex_on_the_boundary_is_not_inside():
    # the left edge rests on the square's boundary -> not strictly inside (kept)
    assert _seg_in_convex((0, 0), (0, 10), _SQUARE) is None


def test_seg_in_convex_detects_either_winding():
    cw = [(0, 0), (0, 10), (10, 10), (10, 0)]
    assert _seg_in_convex((5, -5), (5, 15), cw) is not None


def test_subtract_unit():
    assert _subtract_unit([(0.2, 0.5)]) == [(0.0, 0.2), (0.5, 1.0)]
    assert _subtract_unit([(0.2, 0.5), (0.4, 0.9)]) == [(0.0, 0.2), (0.9, 1.0)]
    assert _subtract_unit([(0.0, 1.0)]) == []
    assert _subtract_unit([]) == [(0.0, 1.0)]


def test_dist_pt_seg():
    assert abs(_dist_pt_seg((5, 5), (0, 0), (10, 0)) - 5.0) < 1e-9
    assert abs(_dist_pt_seg((-5, 0), (0, 0), (10, 0)) - 5.0) < 1e-9


# -- the fused drawing ---------------------------------------------------
class RecCanvas:
    def __init__(self):
        self.strokes, self.fills = [], 0

    def line(self, x1, y1, x2, y2):
        self.strokes.append((x1, y1, x2, y2))

    def beginPath(self):
        class _P:
            def moveTo(self, *a): pass
            def lineTo(self, *a): pass
            def close(self): pass
        return _P()

    def drawPath(self, p, stroke=0, fill=0):
        if fill:
            self.fills += 1

    def stringWidth(self, *a):
        return 0.0

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def rec(*a, **k):
            pass
        return rec


def _render(walls, vtx):
    doc = {"format": "floorplanner-design", "version": 6, "units": "inches",
           "settings": {},
           "levels": [{"id": "L1", "name": "1", "elevation_in": 0.0,
                       "height_in": 96.0}],
           "vertices": [{"id": k, "level": "L1", "x": x, "y": y}
                        for k, (x, y) in vtx.items()],
           "walls": walls, "rooms": [], "furnishings": []}
    c = RecCanvas()
    s = fp2pdf.Sheet(c, doc, doc["levels"][0], fp2pdf._default_thickness(),
                     False, META)
    s.draw_walls()
    # rebuild the solid quads (page coords) to test for interior seams
    geoms = []
    for w in doc["walls"]:
        p1, p2 = s.pt(w["v1"]), s.pt(w["v2"])
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy)
        geoms.append({"p1": p1, "p2": p2, "ux": dx / length, "uy": dy / length,
                      "nx": -dy / length, "ny": dx / length,
                      "t2": s.wall_t(w) / 2, "L": length, "spans": []})
    for g in geoms:
        g["ext1"] = g["t2"] if s._end_joined(g["p1"], g, geoms) else 0.0
        g["ext2"] = g["t2"] if s._end_joined(g["p2"], g, geoms) else 0.0
        g["qp"] = [(s.X(x), s.Y(y))
                   for x, y in s._wall_quad(g, -g["ext1"], g["L"] + g["ext2"])]
    seams = 0
    for (x1, y1, x2, y2) in c.strokes:
        m = ((x1 + x2) / 2, (y1 + y2) / 2)
        if any(_seg_in_convex(m, m, g["qp"], eps=0.5) for g in geoms):
            seams += 1
    return c.fills, len(c.strokes), seams


def test_an_l_corner_fuses_without_a_seam():
    fills, strokes, seams = _render(
        [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"},
         {"id": "w2", "level": "L1", "v1": "b", "v2": "c", "type": "exterior"}],
        {"a": (0, 0), "b": (120, 0), "c": (120, 96)})
    assert fills == 2 and strokes > 0 and seams == 0


def test_a_t_junction_fuses_without_a_seam():
    fills, strokes, seams = _render(
        [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"},
         {"id": "w2", "level": "L1", "v1": "m", "v2": "d", "type": "interior"}],
        {"a": (0, 0), "b": (240, 0), "m": (120, 0), "d": (120, 96)})
    assert fills == 2 and seams == 0


def test_a_closed_box_fuses_without_a_seam():
    fills, strokes, seams = _render(
        [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"},
         {"id": "w2", "level": "L1", "v1": "b", "v2": "c", "type": "exterior"},
         {"id": "w3", "level": "L1", "v1": "c", "v2": "d", "type": "exterior"},
         {"id": "w4", "level": "L1", "v1": "d", "v2": "a", "type": "exterior"}],
        {"a": (0, 0), "b": (240, 0), "c": (240, 120), "d": (0, 120)})
    assert fills == 4 and seams == 0


def test_a_lone_wall_draws_its_whole_outline():
    # nothing to fuse with: one filled body, four stroked edges, no seam
    fills, strokes, seams = _render(
        [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"}],
        {"a": (0, 0), "b": (120, 0)})
    assert fills == 1 and strokes == 4 and seams == 0
