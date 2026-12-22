"""R4c -- direct manipulation of a roof (0154-ruling.md sec3): a selected
roof grows grips the user drags. The DRAG math below (eave span, gable end,
ridge, each its own receipt) is the universal contract and holds for every
roof; 0486 changed only which grips a plain GABLE roof SHOWS -- see
`test_a_plain_gable_shows_the_dormer_coloured_set`.

The binding receipts, each its own test: an eave-edge drag edits THAT
side's `span_in` and nothing else, the overhang riding along (0160-ruling.md
sec2: the grips drag exactly the two values the dialog edits -- no second
span convention); a gable-end drag moves that ridge endpoint along the
axis; the ridge drag slides it laterally between FIXED eave edges,
rebalancing the spans (0140-ruling.md sec4's deferral, due here); every
drag LANDS ON the grid rather than moving by it (0070-ruling.md sec3's
class -- tested with an off-grid start, the one case that tells the two
apart); and the settled gesture is one undo step.

0486: a plain GABLE roof shows the dormer-coloured set (ridge, two purple
gable-end knobs, two green side-eave-overhang knobs, two orange
gable-end-overhang knobs), NOT the blue eave/span knobs. A plain SHED keeps
the universal five.
"""
import math

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QMouseEvent
from PyQt6.QtWidgets import QApplication

from floorplanner.config import DEFAULT_FLOOR, SETTINGS
from floorplanner.roofs import (
    GRIP_END_OFFSET_IN, MIN_RIDGE_LEN_IN, RoofGripItem, RoofItem,
)

pytestmark = pytest.mark.walls

SPAN, OH = 100.0, 12.0


def _roof(scene, **kw):
    """Ridge (50,100)-(250,100); +y is the LEFT side (index 0)."""
    kw.setdefault("span_in", SPAN)
    kw.setdefault("overhang_in", OH)
    rf = RoofItem(QPointF(50, 100), QPointF(250, 100), **kw)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


def _grip(rf, kind):
    return next(g for g in rf.grips if g.kind == kind)


def _step():
    return float(SETTINGS["wall_snap_in"])


def _on_grid(v):
    return abs(v / _step() - round(v / _step())) < 1e-9


def _eaves(rf):
    return [(round(p.x(), 9), round(p.y(), 9)) for p in rf._eave_ends()]


# --------------------------------------------------------------------------
# the grips themselves
# --------------------------------------------------------------------------
def test_grips_hidden_until_the_roof_is_selected(scene):
    rf = _roof(scene)
    assert not any(g.isVisible() for g in rf.grips)
    rf.setSelected(True)
    # 0486: a plain GABLE roof shows the dormer-coloured set, not the blue
    # eave/span knobs
    shown = {g.kind for g in rf.grips if g.isVisible()}
    assert shown == set(RoofGripItem.PLAIN_GABLE_KINDS)
    assert "eave_l" not in shown and "eave_r" not in shown
    rf.setSelected(False)
    assert not any(g.isVisible() for g in rf.grips)


def test_a_plain_gable_shows_the_dormer_coloured_set(scene):
    """0486/0489 (Patrick 2026-12-22): the plain gable roof carries the dormer's
    controls -- purple gable-end (face) knobs, YELLOW eave-side wall knobs
    (control C, 0489), green side-eave-overhang knobs, orange gable-end-overhang
    knobs, the ridge -- and NOT the blue frame knobs."""
    rf = _roof(scene)
    rf.setSelected(True)
    shown = {g.kind for g in rf.grips if g.isVisible()}
    assert shown == {"ridge", "end_0", "end_1", "wall_l", "wall_r",
                     "soffit_l", "soffit_r", "end_oh_0", "end_oh_1"}
    purple, yellow, green, orange = (
        QColor(147, 51, 234), QColor(201, 149, 0),
        QColor(0, 150, 0), QColor(230, 120, 20))
    assert RoofGripItem._COLORS["end_0"] == purple
    assert RoofGripItem._COLORS["end_1"] == purple
    assert RoofGripItem._COLORS["wall_l"] == yellow      # 0489: eave-wall knobs
    assert RoofGripItem._COLORS["wall_r"] == yellow
    assert RoofGripItem._COLORS["soffit_l"] == green
    assert RoofGripItem._COLORS["soffit_r"] == green
    assert RoofGripItem._COLORS["end_oh_0"] == orange
    assert RoofGripItem._COLORS["end_oh_1"] == orange


def test_a_plain_shed_keeps_the_universal_five(scene):
    rf = _roof(scene, form="shed")
    rf.setSelected(True)
    shown = {g.kind for g in rf.grips if g.isVisible()}
    assert shown == set(RoofGripItem.KINDS)


def test_a_hip_end_hides_its_gable_wall_and_eave_knobs(scene):
    """0486: the purple wall + orange eave knobs are per-GABLE-end -- a HIP
    end has no gable wall, so both are hidden there (the gable end keeps
    them). The green side-eave + ridge stay."""
    rf = _roof(scene, gable=[True, False])          # end 1 is a hip
    rf.setSelected(True)
    shown = {g.kind for g in rf.grips if g.isVisible()}
    # the eave-side wall knobs (0489) are per-SIDE, not per-end, so they stay
    assert shown == {"ridge", "end_0", "end_oh_0",
                     "wall_l", "wall_r", "soffit_l", "soffit_r"}
    assert "end_1" not in shown and "end_oh_1" not in shown


def test_dragging_the_purple_wall_knob_moves_the_wall_overhang_riding_along(scene):
    """0486: the purple gable-wall knob moves the ridge endpoint (the gable
    WALL) along the ridge; the gable-end overhang and the span ride along, so
    the orange eave keeps its distance and the wall never passes its eave."""
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=12.0,
                  end_overhang_in=[36.0, 36.0])
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    rf.drag_gable_end(0, QPointF(-48.0, 0.0))        # pull end 0 out to x=-48
    assert rf.p1.x() == pytest.approx(-48.0)
    assert rf.p2.x() == pytest.approx(240.0)         # far end holds
    assert rf.end_overhang_in == pytest.approx([36.0, 36.0])   # overhang rode along
    assert rf.span_in == pytest.approx([96.0, 96.0])


def test_the_purple_wall_knob_keeps_a_minimum_ridge(scene):
    rf = _aligned(scene)
    rf.drag_gable_end(1, QPointF(-50.0, 0.0))        # end 1 pulled past end 0
    assert rf.length() == pytest.approx(MIN_RIDGE_LEN_IN)
    assert rf.p2.x() > rf.p1.x()                     # direction preserved


def test_the_gable_face_draws_teal_when_unbacked_only_on_a_selected_plain_gable(scene):
    """0488: a selected plain gable roof draws its gable-end FACE wall coloured
    like a dormer's -- here with NO house wall under it, so TEAL (auto,
    DORMER_WALL_AUTO 15,157,157); a deselected one draws nothing. Counted in a
    column ON the end-1 face line (x=300) but AWAY from the knob's y-band, so the
    face -- not the knob -- is what is measured. (0486 drew it always purple.)"""
    from PyQt6.QtGui import QImage, QPainter
    rf = RoofItem(QPointF(60, 120), QPointF(300, 120), span_in=90.0,
                  overhang_in=12.0, end_overhang_in=[30.0, 30.0])
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    scene.setSceneRect(-40, 0, 420, 260)
    knob_band = range(128, 150)          # the end_1 knob sits near y=138

    def teal_pixels():
        img = QImage(420, 260, QImage.Format.Format_ARGB32)
        img.fill(0xFFFFFFFF)
        p = QPainter(img)
        scene.render(p)
        p.end()
        n = 0
        for x in range(338, 343):        # scene x=300 -> image x ~340 (offset 40)
            for y in range(0, 260):
                if y in knob_band:
                    continue
                r, g, b, _ = QColor(img.pixel(x, y)).getRgb()
                if abs(r - 15) < 45 and abs(g - 157) < 45 and abs(b - 157) < 45:
                    n += 1
        return n

    rf.setSelected(False)
    assert teal_pixels() == 0
    rf.setSelected(True)
    assert teal_pixels() > 10             # the end-1 gable face, teal (unbacked)


def test_a_gable_face_over_a_house_wall_reads_backed_at_its_width(scene):
    """0488: a gable-end face with a house wall drawn across it reads BACKED
    (violet in `paint`) -- `_wall_line_backing` returns that wall, so the face
    draws at the wall's width. A face with no wall reads unbacked (teal)."""
    from floorplanner.roofs import DORMER_WALL_AUTO, DORMER_WALL_MANUAL
    from floorplanner.walls import WallItem
    rf = RoofItem(QPointF(50, 100), QPointF(250, 100), span_in=100.0, overhang_in=12.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    # the end-0 face line runs along the normal at x=50, y 0..200; a wall there backs it
    w = WallItem(QPointF(50, 0), QPointF(50, 200), "exterior")
    w.floor = DEFAULT_FLOOR
    scene.addItem(w)
    _, _, nx, ny = rf._axis()
    e0 = rf._clipped_end(0)
    a0 = QPointF(e0.x() + nx * 100, e0.y() + ny * 100)
    b0 = QPointF(e0.x() - nx * 100, e0.y() - ny * 100)
    assert rf._wall_line_backing(a0, b0) is w          # end 0 backed -> violet
    e1 = rf._clipped_end(1)                              # end 1 has no wall -> teal
    a1 = QPointF(e1.x() + nx * 100, e1.y() + ny * 100)
    b1 = QPointF(e1.x() - nx * 100, e1.y() - ny * 100)
    assert rf._wall_line_backing(a1, b1) is None
    assert DORMER_WALL_MANUAL != DORMER_WALL_AUTO       # the two colours differ


def test_dragging_the_eave_wall_knob_snaps_onto_a_parallel_house_wall(scene):
    """0489: the yellow eave-side wall knob (wall_l/wall_r -> drag_wall) SNAPS the
    wall onto a same-floor house wall that runs PARALLEL to the ridge under the
    roof -- dragging near the wall at y=90 lands wall_span exactly on it; a drag
    far from any wall keeps its plain grid snap."""
    from floorplanner.walls import WallItem
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=12.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    wall = WallItem(QPointF(0, 90), QPointF(240, 90), "exterior")   # parallel, +n side
    wall.floor = DEFAULT_FLOOR
    scene.addItem(wall)
    rf.drag_wall(0, QPointF(120.0, 93.0))            # near the wall at y=90
    assert rf.wall_span_in[0] == pytest.approx(90.0, abs=1e-6)      # snapped onto it
    rf.drag_wall(0, QPointF(120.0, 48.0))            # far from any wall
    assert rf.wall_span_in[0] == pytest.approx(48.0, abs=1e-6)      # grid snap stands


def test_an_eave_wall_over_a_house_wall_reads_backed(scene):
    """0489: a plain gable's eave-side wall line reads BACKED (violet in paint)
    when a parallel house wall sits under it, unbacked (teal) when it floats.
    `_plain_gable_wall_lines` yields the four walls; `_wall_line_aligned` (what
    paint calls) colours each."""
    from floorplanner.walls import WallItem
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=0.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    w = WallItem(QPointF(0, 96), QPointF(240, 96), "exterior")      # under the +n eave
    w.floor = DEFAULT_FLOOR
    scene.addItem(w)
    lines = rf._plain_gable_wall_lines()
    backed = [rf._wall_line_aligned(a, b) for a, b in lines]
    assert any(bk is w for bk in backed)             # the +n eave wall is backed
    assert any(bk is None for bk in backed)          # the -n eave wall floats (teal)


def test_a_fragmented_or_short_house_wall_still_backs_the_roof_wall(scene):
    """0489 (Patrick 2026-12-22): a real house side is many wall segments broken
    by doorways, so no single one spans the roof's eave/gable wall end-to-end.
    The strict `_wall_line_backing` (both ends in ONE wall) misses that -- the
    lenient `_wall_line_aligned` catches it: a wall that runs PART-WAY under the
    line, or a touch past its end, still turns it violet. This is the bug Patrick
    hit: a gable face that snapped to the wall below but stayed teal."""
    from floorplanner.walls import WallItem
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=0.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    # a SHORT wall covering only the middle third of the +n eave line (y=96)
    w = WallItem(QPointF(80, 96), QPointF(160, 96), "exterior")
    w.floor = DEFAULT_FLOOR
    scene.addItem(w)
    eave_plus = rf._plain_gable_wall_lines()[0]      # (0,96)-(240,96)
    assert rf._wall_line_backing(*eave_plus) is None   # strict: neither end inside
    assert rf._wall_line_aligned(*eave_plus) is w      # lenient: overlaps -> violet


def test_dragging_the_gable_knob_snaps_onto_a_perpendicular_house_wall(scene):
    """0488: the purple gable-wall knob SNAPS onto a same-floor house wall that
    runs across the ridge under the gable's span -- dragging the end NEAR x=120
    lands it exactly on the wall at x=120; a drag far from any wall keeps its
    plain grid snap."""
    from floorplanner.walls import WallItem
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=12.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    wall = WallItem(QPointF(120, -96), QPointF(120, 96), "exterior")  # across the ridge
    wall.floor = DEFAULT_FLOOR
    scene.addItem(wall)
    rf.drag_gable_end(0, QPointF(123.0, 0.0))            # near the wall at x=120
    assert rf.p1.x() == pytest.approx(120.0, abs=1e-6)   # snapped onto it
    rf.drag_gable_end(0, QPointF(48.0, 0.0))             # far from any wall
    assert rf.p1.x() == pytest.approx(48.0, abs=1e-6)    # plain grid snap stands


def _aligned(scene):
    """A grid-aligned plain gable roof -- ridge (0,0)-(240,0), span 96,
    overhang 12, all multiples of the 6in snap -- so a drag's snapped
    destination is a round number."""
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=12.0)
    rf.floor = DEFAULT_FLOOR
    scene.addItem(rf)
    return rf


def test_gable_end_overhang_drag_edits_only_that_ends_overhang(scene):
    """0486: the orange gable-end-overhang knob sets `end_overhang_in[end]`
    (how far the roof overhangs that gable wall) along the ridge axis, and
    leaves the span and the other end alone. End 0 (`p1`, the low-x end)
    overhangs in -x; the cursor 30in past it reads 30in of overhang."""
    rf = _aligned(scene)
    before_span = list(rf.span_in)
    rf.drag_end_overhang(0, QPointF(rf.p1.x() - 30.0, 0.0))
    assert rf.end_overhang_in[0] == pytest.approx(30.0)
    assert rf.end_overhang_in[1] == pytest.approx(0.0)
    assert rf.span_in == pytest.approx(before_span)
    rf.drag_end_overhang(1, QPointF(rf.p2.x() + 18.0, 0.0))
    assert rf.end_overhang_in[1] == pytest.approx(18.0)


def test_gable_end_overhang_cannot_go_negative(scene):
    rf = _aligned(scene)
    rf.drag_end_overhang(0, QPointF(rf.p1.x() + 48.0, 0.0))   # inboard
    assert rf.end_overhang_in[0] == pytest.approx(0.0)


def test_the_green_eave_overhang_knob_sits_on_the_eave(scene):
    """0486: the green side-eave-overhang knob reuses the dormer soffit grip;
    on a plain roof it sits on that side's eave edge (wall span + overhang)."""
    rf = _aligned(scene)
    g = _grip(rf, "soffit_l")
    rf.setSelected(True)
    assert g.pos().y() == pytest.approx(rf.wall_span_in[0] + rf.overhang_in[0])


def test_eave_and_ridge_grips_sit_at_the_midpoints_of_the_lines_they_drag(scene):
    # the eave and ridge grips still position at their line midpoints; the end
    # grips moved to the gable WALL (see the plain-gable test below), and on a
    # shed a sloped end puts them off-axis, so they are checked separately.
    rf = _roof(scene)
    pos = {g.kind: (g.pos().x(), g.pos().y()) for g in rf.grips}
    assert pos["eave_l"] == (pytest.approx(150.0), pytest.approx(100.0 + SPAN + OH))
    assert pos["eave_r"] == (pytest.approx(150.0), pytest.approx(100.0 - SPAN - OH))
    assert pos["ridge"] == (pytest.approx(150.0), pytest.approx(100.0))


def test_plain_gable_wall_knob_sits_on_the_wall_inboard_of_the_eave(scene):
    """0486: the PURPLE gable-wall knob sits ON the gable wall (the ridge end,
    span wide -- +y normal here), offset +18 off the axis to clear the marker;
    the ORANGE eave knob sits on the eave (the overhang past the wall), on the
    -y side. With no end overhang they share the wall's x but sit on opposite
    sides; the purple is never OUTSIDE (further out along the ridge than) the
    orange."""
    rf = _roof(scene, end_overhang_in=[24.0, 24.0])
    pos = {g.kind: g.pos() for g in rf.grips}
    # purple end_0 on the wall at p1=(50,100), +n (=+y)
    assert (pos["end_0"].x(), pos["end_0"].y()) == (
        pytest.approx(50.0), pytest.approx(100.0 + GRIP_END_OFFSET_IN))
    # orange end_oh_0 on the eave, 24 out along -x, on the -y side
    assert (pos["end_oh_0"].x(), pos["end_oh_0"].y()) == (
        pytest.approx(50.0 - 24.0), pytest.approx(100.0 - GRIP_END_OFFSET_IN))
    # the wall's x (50) is inboard of the eave's x (26) at end 0 (which overhangs -x)
    assert pos["end_0"].x() >= pos["end_oh_0"].x()


def test_grips_follow_a_rebuild(scene):
    rf = _roof(scene)
    rf.span_in = [140.0, 100.0]
    rf.rebuild()
    assert _grip(rf, "eave_l").pos().y() == pytest.approx(100.0 + 140.0 + OH)


def test_a_grip_has_no_hit_shape_while_roofs_are_not_editable(scene):
    rf = _roof(scene)
    rf.setSelected(True)
    g = _grip(rf, "ridge")
    assert not g.shape().isEmpty()
    SETTINGS["edit_roofs"] = False
    try:
        assert g.shape().isEmpty()
    finally:
        SETTINGS["edit_roofs"] = True


# --------------------------------------------------------------------------
# eave-edge drag: that side's span, overhang riding along
# --------------------------------------------------------------------------
def test_eave_drag_edits_that_sides_span_only(scene):
    rf = _roof(scene)
    rf.drag_eave(0, QPointF(150.0, 245.3))
    e1a, _, e2a, _ = rf._eave_ends()
    assert _on_grid(e1a.y()) and e1a.y() == pytest.approx(246.0)   # landed
    assert rf.span_in == pytest.approx([246.0 - 100.0 - OH, SPAN])
    assert rf.overhang_in == [OH, OH]                                # rode along
    assert e2a.y() == pytest.approx(100.0 - SPAN - OH)               # other side untouched
    assert (rf.p1.x(), rf.p1.y(), rf.p2.x(), rf.p2.y()) == (50, 100, 250, 100)


def test_eave_drag_on_the_right_side(scene):
    rf = _roof(scene)
    rf.drag_eave(1, QPointF(150.0, -40.2))
    _, _, e2a, _ = rf._eave_ends()
    assert e2a.y() == pytest.approx(-42.0)
    assert rf.span_in == pytest.approx([SPAN, 142.0 - OH])


def test_eave_drag_lands_on_the_grid_it_does_not_move_by_it(scene):
    """0070-ruling.md sec3's class: start OFF grid (span 100.37, outer eave
    at 212.37) and drag +17.73. A displacement snap (+18) would land at
    230.37 -- the offset carried forever; a destination snap lands on 228
    or 234, a grid line, and the offset is gone."""
    rf = _roof(scene, span_in=100.37)
    before = rf._eave_ends()[0].y()
    assert not _on_grid(before), "precondition: the roof starts off grid"
    rf.drag_eave(0, QPointF(150.0, before + 17.73))
    after = rf._eave_ends()[0].y()
    assert _on_grid(after)
    assert after != pytest.approx(before + 18.0)


def test_eave_drag_cannot_cross_the_ridge(scene):
    rf = _roof(scene)
    rf.drag_eave(0, QPointF(150.0, 100.0))       # onto the ridge itself
    assert rf.span_in[0] == 1.0
    rf.drag_eave(0, QPointF(150.0, -300.0))      # far past it
    assert rf.span_in[0] == 1.0


# --------------------------------------------------------------------------
# gable-end drag: that endpoint, along the axis
# --------------------------------------------------------------------------
def test_end_drag_moves_that_endpoint_along_the_ridge(scene):
    rf = _roof(scene)
    # cursor off-axis (only along counts); the grip sits 18in outside the
    # end line, so the LINE reads 18in inward: 313.4 - 18 -> snapped 294
    rf.drag_end(1, QPointF(313.4, 140.0))
    assert (rf.p2.x(), rf.p2.y()) == (pytest.approx(294.0), pytest.approx(100.0))
    assert (rf.p1.x(), rf.p1.y()) == (50.0, 100.0)
    assert rf.span_in == pytest.approx([SPAN, SPAN])
    rf.drag_end(0, QPointF(20.6, 100.0))          # 20.6 + 18 -> snapped 36
    assert (rf.p1.x(), rf.p1.y()) == (pytest.approx(36.0), pytest.approx(100.0))


def test_end_drag_keeps_a_minimum_ridge(scene):
    rf = _roof(scene)
    rf.drag_end(1, QPointF(40.0, 100.0))         # past p1
    assert rf.length() == pytest.approx(MIN_RIDGE_LEN_IN)
    assert rf.p2.x() > rf.p1.x()                 # direction preserved


def test_end_drag_on_a_hip_end_moves_the_outer_eave_to_the_cursor(scene):
    """The grip sits on the hip end's outer eave line, ext = run + overhang
    past the ridge end; that LINE lands on the cursor, and the ridge end
    follows ext behind it."""
    rf = _roof(scene, gable=[True, False])
    run, oh = rf.hip_extension(1)
    assert (run, oh) == (SPAN, OH)
    rf.drag_end(1, QPointF(400.0, 100.0))        # 400 - 18 = 382, off the 6in grid
    _, e1b, _, _ = rf._eave_ends()
    assert e1b.x() == pytest.approx(384.0)        # the outer eave LANDED
    assert rf.p2.x() == pytest.approx(384.0 - (run + oh))


# --------------------------------------------------------------------------
# ridge drag: sideways between fixed eaves
# --------------------------------------------------------------------------
def test_ridge_drag_slides_between_fixed_eave_edges(scene):
    rf = _roof(scene)
    before = _eaves(rf)
    rf.drag_ridge(QPointF(150.0, 130.4))
    assert (rf.p1.y(), rf.p2.y()) == (pytest.approx(132.0), pytest.approx(132.0))
    assert (rf.p1.x(), rf.p2.x()) == (50.0, 250.0)
    assert rf.span_in == pytest.approx([SPAN - 32.0, SPAN + 32.0])
    assert _eaves(rf) == before, "the eave edges did not move"


def test_ridge_drag_is_clamped_so_no_span_vanishes(scene):
    rf = _roof(scene)
    before = _eaves(rf)
    rf.drag_ridge(QPointF(150.0, 900.0))
    assert rf.span_in[0] == pytest.approx(1.0)
    assert rf.span_in[1] == pytest.approx(2 * SPAN - 1.0)
    assert _eaves(rf) == before


def test_ridge_drag_rebalances_pitch_the_way_the_dialog_reads_it(scene):
    """The spans the grips write are the ones the dialog shows -- one
    convention (0160-ruling.md sec2)."""
    from floorplanner.dialogs import RoofEndOnDialog
    rf = _roof(scene)
    rf.drag_ridge(QPointF(150.0, 130.4))
    dlg = RoofEndOnDialog(rf)
    assert (dlg.sp_span_l.value(), dlg.sp_span_r.value()) == (
        pytest.approx(SPAN - 32.0), pytest.approx(SPAN + 32.0))


# --------------------------------------------------------------------------
# the 45deg wing
# --------------------------------------------------------------------------
def test_45_degree_eave_drag_lands_on_the_roofs_own_grid(scene):
    """A diagonal line cannot sit on a square grid; the rule is the same
    one in the roof's frame -- the eave line's coordinate along the
    ridge's normal, from the origin, is a multiple of the step -- and the
    line stays parallel to the ridge."""
    rf = RoofItem(QPointF(0, 0), QPointF(200, 200), span_in=50.0, overhang_in=0.0)
    scene.addItem(rf)
    s = math.sqrt(0.5)
    nx, ny = -s, s
    rf.drag_eave(0, QPointF(100.0 - 80.0 * s + 3.1, 100.0 + 80.0 * s + 2.2))
    e1a, e1b, _, _ = rf._eave_ends()
    coord = e1a.x() * nx + e1a.y() * ny
    assert _on_grid(coord)
    assert abs((e1b.x() - e1a.x()) - (e1b.y() - e1a.y())) < 1e-6   # parallel
    assert (rf.p1.x(), rf.p1.y(), rf.p2.x(), rf.p2.y()) == (0, 0, 200, 200)


def test_45_degree_end_drag_stays_on_the_ridge_line(scene):
    rf = RoofItem(QPointF(0, 0), QPointF(200, 200), span_in=50.0, overhang_in=0.0)
    scene.addItem(rf)
    rf.drag_end(1, QPointF(260.0, 230.0))        # off the line: along only
    assert rf.p2.x() == pytest.approx(rf.p2.y())
    s = math.sqrt(0.5)
    assert _on_grid(rf.p2.x() * s + rf.p2.y() * s)


# --------------------------------------------------------------------------
# undo: the settled gesture is one step
# --------------------------------------------------------------------------
@pytest.mark.io
def test_a_grip_drag_is_one_undo_step(fp, win):
    rf = _roof(win.scene)
    win._commit_if_changed()
    rf.drag_eave(0, QPointF(150.0, 245.3))
    rf.drag_eave(0, QPointF(150.0, 264.0))       # mid-gesture moves...
    win._commit_if_changed()                      # ...settle as one step
    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert roofs[0].span_in[0] == pytest.approx(264.0 - 100.0 - OH)
    win.undo()
    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert len(roofs) == 1
    assert roofs[0].span_in == pytest.approx([SPAN, SPAN])
    win.redo()
    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert roofs[0].span_in[0] == pytest.approx(264.0 - 100.0 - OH)


# --------------------------------------------------------------------------
# through the mouse
# --------------------------------------------------------------------------
def _send_mouse(win, etype, sx, sy, button, buttons):
    vp = win.view.viewport()
    pos = win.view.mapFromScene(QPointF(sx, sy))
    ev = QMouseEvent(etype, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
                     button, buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(vp, ev)


def _drag(win, a, b):
    left = Qt.MouseButton.LeftButton
    _send_mouse(win, QEvent.Type.MouseButtonPress, *a, left, left)
    _send_mouse(win, QEvent.Type.MouseMove, *b, Qt.MouseButton.NoButton, left)
    _send_mouse(win, QEvent.Type.MouseButtonRelease, *b, left,
               Qt.MouseButton.NoButton)


@pytest.mark.gui
def test_dragging_the_ridge_grip_with_the_mouse(fp, win):
    win.prepare_headless()
    rf = _roof(win.scene)
    rf.setSelected(True)
    _drag(win, (150, 100), (150, 130.4))
    assert (rf.p1.y(), rf.p2.y()) == (pytest.approx(132.0), pytest.approx(132.0))
    assert rf.span_in == pytest.approx([SPAN - 32.0, SPAN + 32.0])


@pytest.mark.gui
def test_dragging_the_green_eave_overhang_grip_with_the_mouse(fp, win):
    """0486: a plain gable roof's side eave is the GREEN overhang knob
    (`soffit_l`), not the blue span knob. Dragging it out edits that side's
    overhang, the span holding."""
    win.prepare_headless()
    rf = RoofItem(QPointF(0, 0), QPointF(240, 0), span_in=96.0, overhang_in=12.0)
    rf.floor = DEFAULT_FLOOR
    win.scene.addItem(rf)
    rf.setSelected(True)
    g = _grip(rf, "soffit_l")
    _drag(win, (g.pos().x(), g.pos().y()), (g.pos().x(), 96.0 + 48.0))
    assert rf.overhang_in[0] == pytest.approx(48.0)
    assert rf.span_in == pytest.approx([96.0, 96.0])


@pytest.mark.gui
def test_a_grip_press_does_not_start_a_second_ridge_under_the_ridge_tool(fp, win):
    """Same guard the marker already has (view.py): the ridge tool stays
    sticky after a sketch, and a press on a grip is the grip's own drag."""
    win.prepare_headless()
    rf = _roof(win.scene)
    rf.setSelected(True)
    win.set_tool(fp.TOOL_ROOF_RIDGE)
    _drag(win, (150, 100), (150, 130.4))
    roofs = [it for it in win.scene.items() if isinstance(it, RoofItem)]
    assert len(roofs) == 1
    assert rf.p1.y() == pytest.approx(132.0)


def test_an_end_grip_does_not_cover_the_marker(scene):
    """A gable end's line runs through the ridge endpoint the marker sits
    at; the grip is offset outside the line and drawn BELOW the marker, so
    the End-On dialog's first door keeps its click."""
    rf = _roof(scene)
    rf.setSelected(True)
    g = _grip(rf, "end_1")
    assert g.pos() != rf.marker.pos()
    assert g.zValue() < rf.marker.zValue()
    assert not g.shape().contains(g.mapFromScene(rf.marker.pos()))
