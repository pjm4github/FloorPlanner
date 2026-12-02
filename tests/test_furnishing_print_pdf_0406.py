"""0406: a per-furnishing "Print in PDF" toggle.

Every furnishing carries a `print_pdf` flag, ON by default (the context menu's
"Print in PDF" action). When it is OFF the PDF export skips just that item --
the canvas and 3D view are unaffected -- so framing like a dormer or a pyramid
roof needn't clutter a given plan sheet. The flag rides the v6 design file's
optional `print_pdf` field (omitted when true), and defaults to True on load.
"""
import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QMenu

from floorplanner.design.validate import schema_errors
from floorplanner.export import fp2pdf
from floorplanner.geometry import add_print_pdf_action, handle_print_pdf

pytestmark = pytest.mark.io

META = {"title": "t", "subtitle": "", "author": "t",
        "assembly_note": "", "dim_note": ""}


# -- a recording reportlab-canvas stand-in (fp2pdf is Qt-free) -----------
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


_EXT = {"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"}


def _furn(fid, pos, print_pdf=None):
    f = {"id": fid, "level": "L1", "kind": "sofa",
         "pos": list(pos), "rotation": 0.0}
    if print_pdf is not None:
        f["print_pdf"] = print_pdf
    return f


def _doc(furnishings):
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0}],
            "vertices": [{"id": "a", "level": "L1", "x": 0.0, "y": 0.0},
                         {"id": "b", "level": "L1", "x": 240.0, "y": 0.0},
                         {"id": "c", "level": "L1", "x": 240.0, "y": 120.0},
                         {"id": "d", "level": "L1", "x": 0.0, "y": 120.0}],
            "walls": [_EXT], "rooms": [], "furnishings": list(furnishings)}


def _sheet(doc):
    c = RecCanvas()
    s = fp2pdf.Sheet(c, doc, doc["levels"][0], fp2pdf._default_thickness(),
                     False, META, include_furnishings=True)
    return s, c


# -- the export skip (requirement 2) -------------------------------------
def test_a_furnishing_switched_off_is_not_printed():
    s, c = _sheet(_doc([_furn("f1", (120.0, 60.0), print_pdf=False)]))
    s.draw_furnishings()
    assert c.ops.count("drawPath") == 0          # nothing drawn for it
    assert all(n != "line" for n in c.ops)        # not even the fallback box


def test_a_furnishing_on_by_default_prints():
    # no `print_pdf` key at all -> defaults ON (old docs keep printing)
    s, c = _sheet(_doc([_furn("f1", (120.0, 60.0))]))
    s.draw_furnishings()
    assert c.ops.count("drawPath") >= 4


def test_an_explicit_true_prints():
    s, c = _sheet(_doc([_furn("f1", (120.0, 60.0), print_pdf=True)]))
    s.draw_furnishings()
    assert c.ops.count("drawPath") >= 4


def test_only_the_switched_off_item_is_skipped():
    on = _furn("f1", (80.0, 60.0), print_pdf=True)
    off = _furn("f2", (160.0, 60.0), print_pdf=False)
    s, c = _sheet(_doc([on, off]))
    s.draw_furnishings()
    s2, c2 = _sheet(_doc([on]))                   # the on item alone
    s2.draw_furnishings()
    # the pair draws exactly what the lone on-item draws: the off one adds nothing
    assert c.ops.count("drawPath") == c2.ops.count("drawPath") >= 4


# -- the schema accepts the new optional key -----------------------------
def test_print_pdf_is_schema_valid():
    assert schema_errors(_doc([_furn("f1", (120.0, 60.0), print_pdf=False)])) == []
    assert schema_errors(_doc([_furn("f1", (120.0, 60.0), print_pdf=True)])) == []
    assert schema_errors(_doc([_furn("f1", (120.0, 60.0))])) == []     # absent


# -- the design round-trip (persistence) ---------------------------------
def test_off_round_trips_through_the_design(fp, win, first_furnishing):
    f = fp.FurnishingItem(first_furnishing, QPointF(120, 110))
    f.print_pdf = False
    win.scene.addItem(f)
    fp.rebuild_all_walls(win.scene)
    doc = win.design_document()
    assert doc["furnishings"][0]["print_pdf"] is False
    assert schema_errors(doc) == []
    # load it back: the flag survives
    win.load_data(doc)
    items = [it for it in win.scene.items() if isinstance(it, fp.FurnishingItem)]
    assert items and all(it.print_pdf is False for it in items)


def test_a_printing_furnishing_omits_the_key(fp, win, first_furnishing):
    f = fp.FurnishingItem(first_furnishing, QPointF(120, 110))      # default True
    win.scene.addItem(f)
    fp.rebuild_all_walls(win.scene)
    doc = win.design_document()
    assert "print_pdf" not in doc["furnishings"][0]
    win.load_data(doc)
    item = next(it for it in win.scene.items()
                if isinstance(it, fp.FurnishingItem))
    assert item.print_pdf is True                                   # absent -> True


# -- the context-menu toggle (requirement 1) -----------------------------
def test_default_is_on_for_every_new_furnishing(fp, first_furnishing):
    assert fp.FurnishingItem(first_furnishing, QPointF(0, 0)).print_pdf is True


def test_menu_action_reflects_and_flips_the_flag(fp, first_furnishing):
    it = fp.FurnishingItem(first_furnishing, QPointF(0, 0))
    menu = QMenu()
    a = add_print_pdf_action(menu, it)
    assert a.isCheckable() and a.isChecked()            # starts checked (on)
    assert handle_print_pdf(it, a, a) is True           # choosing it flips off
    assert it.print_pdf is False
    assert handle_print_pdf(it, None, a) is False       # a different choice: no-op
    assert it.print_pdf is False
    # re-reading the menu now shows it unchecked, and choosing it turns it back on
    menu2 = QMenu()
    a2 = add_print_pdf_action(menu2, it)
    assert not a2.isChecked()
    handle_print_pdf(it, a2, a2)
    assert it.print_pdf is True
