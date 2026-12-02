"""0407: stairs in the PDF export.

The catalog SVG symbol has a FIXED arrow, so a stair printed with its arrow
backwards. The export now draws a stair from its REAL geometry (the same
`stair_geometry` plan the editor and 3D viewer use): the flights, the tread
lines, and the travel arrow pointing the correct way with UP / DN. A stair also
projects onto the level immediately above as a DOWN arrow over a dashed
stairwell cutout, so one stair reads on both floors. The per-item Print-in-PDF
flag (0406) still governs both views.
"""
import pytest

from floorplanner.export import fp2pdf

pytestmark = pytest.mark.io

META = {"title": "t", "subtitle": "", "author": "t",
        "assembly_note": "", "dim_note": ""}


class LineCanvas:
    """Records line() coordinates (page points), drawn strings, and path ops."""
    def __init__(self):
        self.lines, self.strings, self.ops = [], [], []

    def line(self, x1, y1, x2, y2):
        self.lines.append((x1, y1, x2, y2))

    def drawString(self, x, y, s):
        self.strings.append(s)

    def stringWidth(self, *a):
        return 0.0

    def beginPath(self):
        self.ops.append("beginPath")
        return _NullPath()

    def drawPath(self, *a, **k):
        self.ops.append("drawPath")

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def rec(*a, **k):
            pass
        return rec


class _NullPath:
    def moveTo(self, *a): pass
    def lineTo(self, *a): pass
    def close(self): pass


def _walls(level):
    return [{"id": f"{level}w{i}", "level": level, "v1": a, "v2": b,
             "type": "exterior"}
            for i, (a, b) in enumerate(
                [("a", "b"), ("b", "c"), ("c", "d"), ("d", "a")], 1)]


_VX = [{"id": i, "level": "L1", "x": x, "y": y}
       for i, (x, y) in zip("abcd", [(0, 0), (300, 0), (300, 240), (0, 240)],
                            strict=True)]


def _doc(*, direction="up", state=None, print_pdf=None, two_levels=True):
    if state is None:
        state = {"type": "straight", "direction": direction,
                 "rise_mode": "detached", "total_rise_in": 108.0,
                 "tread_depth_in": 11.0, "stair_width_in": 36.0}
    f = {"id": "f1", "level": "L1", "kind": "stairs",
         "pos": [150.0, 120.0], "rotation": 0.0, "state": state}
    if print_pdf is not None:
        f["print_pdf"] = print_pdf
    levels = [{"id": "L1", "name": "1", "elevation_in": 0.0, "height_in": 108.0}]
    walls = _walls("L1")
    if two_levels:
        levels.append({"id": "L2", "name": "2", "elevation_in": 108.0,
                       "height_in": 108.0})
        walls += _walls("L2")
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {}, "levels": levels, "vertices": _VX,
            "walls": walls, "rooms": [], "furnishings": [f]}


def _sheet(doc, level_index=0):
    c = LineCanvas()
    s = fp2pdf.Sheet(c, doc, doc["levels"][level_index],
                     fp2pdf._default_thickness(), False, META,
                     include_furnishings=True)
    s.draw_furnishings()
    return c


# -- the arrow bug: real geometry, correct direction --------------------
def test_a_stair_draws_from_real_geometry_not_the_svg_symbol():
    c = _sheet(_doc())
    assert c.ops.count("drawPath") == 0          # not the static SVG symbol
    assert "UP" in c.strings                      # the travel label
    assert len(c.lines) >= 8                       # flights + treads + arrow


def test_up_and_down_reverse_the_arrow():
    up = _sheet(_doc(direction="up"))
    down = _sheet(_doc(direction="down"))
    assert up.strings == ["UP"] and down.strings == ["DN"]
    # the arrowhead (the last line's start point) sits at opposite ends
    assert up.lines[-1][1] != down.lines[-1][1]


# -- the projection onto the level above --------------------------------
def test_a_stair_projects_onto_the_level_above_as_dn():
    c = _sheet(_doc(), level_index=1)             # the L2 sheet
    assert c.ops.count("drawPath") == 0
    assert c.strings == ["DN"]                     # a DOWN arrow up here
    assert len(c.lines) >= 8                        # cutout + treads + arrow


def test_the_bottom_level_has_no_projection():
    c = _sheet(_doc(), level_index=0)             # the L1 sheet
    assert c.strings == ["UP"]                     # only its own stair, no DN


def test_a_single_level_plan_has_no_projection():
    c = _sheet(_doc(two_levels=False), level_index=0)
    assert c.strings == ["UP"]


# -- the Print-in-PDF toggle governs both views -------------------------
def test_an_off_stair_prints_on_neither_level():
    assert _sheet(_doc(print_pdf=False), level_index=0).strings == []
    assert _sheet(_doc(print_pdf=False), level_index=1).strings == []


# -- a legacy (pre-parameter) stair still draws -------------------------
def test_a_legacy_stair_draws_from_geometry():
    legacy = {"flight": "full", "turn": "left", "direction": "up"}
    c = _sheet(_doc(state=legacy))
    assert c.ops.count("drawPath") == 0 and "UP" in c.strings


def test_a_legacy_down_half_flight_is_dn():
    legacy = {"flight": "half", "turn": "right", "direction": "down"}
    c = _sheet(_doc(state=legacy))
    assert "DN" in c.strings


# -- the break line and the top-section clip ----------------------------
def test_break_y_sits_inside_the_first_flight():
    sg = fp2pdf._stair_geometry()
    geom, _rise, _ok = sg.geometry_from_state(
        {"type": "straight", "rise_mode": "detached", "total_rise_in": 108.0,
         "tread_depth_in": 11.0, "stair_width_in": 36.0}, 0.0, [])
    yb = fp2pdf._stair_break_y(geom)
    assert 0.0 < yb < geom.flights[0].run


def test_clip_rect_keeps_the_part_above_the_break():
    assert fp2pdf._clip_rect_y((0, 0, 36, 100), 40) == (0, 40, 36, 60)
    assert fp2pdf._clip_rect_y((0, 0, 36, 30), 40) is None       # nothing above


def test_clip_line_keeps_the_top_with_the_crossing():
    assert fp2pdf._clip_line_y([(0, 0), (0, 100)], 40) == [(0.0, 40), (0, 100)]
    assert fp2pdf._clip_line_y([(0, 50), (0, 100)], 40) == [(0, 50), (0, 100)]


def test_the_projection_is_the_top_section_not_the_full_run():
    # a straight stair's upper view draws fewer lines than its own full run
    own = _sheet(_doc(), level_index=0)
    proj = _sheet(_doc(), level_index=1)
    assert 0 < len(proj.lines) < len(own.lines)


# -- an undrawable stair falls back to the catalog symbol ---------------
def test_an_undrawable_stair_falls_back_to_the_symbol():
    bad = {"type": "straight", "direction": "up", "rise_mode": "detached",
           "total_rise_in": 108.0, "tread_depth_in": 0.0}   # zero tread -> no stair
    c = _sheet(_doc(state=bad))
    # the stair code drew nothing (no UP/DN); the generic symbol/box took over
    assert "UP" not in c.strings and "DN" not in c.strings
    assert c.ops.count("drawPath") >= 1 or len(c.lines) >= 4
