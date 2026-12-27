"""Roof-family graphics items: RoofItem, plus the ridge-sketch tool's own
eaves-reference geometry.

0139-ruling.md's roofline plan, R1's `Roof` document record
(`floorplanner/design/model.py`); this module is R2's first UI writer.
Sits above walls (it finds an eaves wall to size its plan footprint), same
layer as rooms.py -- both load after walls, before items."""
import math
import time
from typing import NamedTuple

from PyQt6 import sip
from PyQt6.QtCore import *  # noqa: F401
from PyQt6.QtGui import *  # noqa: F401
from PyQt6.QtWidgets import QDialog, QGraphicsItem, QGraphicsPathItem, QMenu

from floorplanner.config import *  # noqa: F401
from floorplanner.geometry import *  # noqa: F401
from floorplanner.roofclip import (
    Pt, _contains, compose_building, entry_along, footprint_polygon, meet_along,
    rising_reach, surface_height,
)
from floorplanner.walls import WallItem

# how parallel a wall must run to the ridge to count as its eaves reference
EAVES_SEARCH_ANGLE_TOL_DEG = 20.0
# used only when no qualifying wall exists nearby (an isolated ridge sketch)
DEFAULT_HALF_SPAN_IN = 144.0
# A roof's eaves land on the building ENVELOPE, so only EXTERIOR walls are
# automatic eaves candidates. An interior partition parallel to and near the
# ridge used to collapse a drawn roof onto itself -- Patrick, 2026-11-18: "a
# plain roof snaps to a narrow size on release; the footprint should stay as
# drawn." A wall the user EXPLICITLY picks as the eaves is honored regardless
# of type (that is their choice); only the automatic nearest-wall scan filters.
EAVES_WALL_TYPES = ("exterior",)


def eaves_span_from_wall(p1: QPointF, p2: QPointF, wall: WallItem) -> float:
    """The perpendicular reach from ridge `p1`-`p2` to `wall`'s centerline --
    what an interactive eaves pick directly measures, no search needed."""
    mid = QPointF((wall.p1.x() + wall.p2.x()) / 2.0,
                  (wall.p1.y() + wall.p2.y()) / 2.0)
    return dist_point_segment(mid, p1, p2)


def eaves_span_to_ridge_line(p1: QPointF, p2: QPointF, wall: WallItem) -> float:
    """The PERPENDICULAR distance from `wall`'s centreline midpoint to the
    ridge's infinite LINE -- the span as the roof planes actually use it
    (`RoofItem._eave_ends` offsets the eave line perpendicular to the
    ridge). `eaves_span_from_wall` measures to the ridge SEGMENT instead:
    the same number while the wall's midpoint projects inside the ridge,
    but the hypotenuse to the nearer ridge END once it projects past one
    -- a ridge sketched shorter than its wall, or a 45deg wing's ridge
    running off the wing, both inflate the span and land the eave line
    further from the wall than the overhang says. Patrick's own check of
    R4b ("the overhang must be orthogonal to the walls ... 24 inches from
    that wall") is exactly this: measured here along the wall's normal,
    which for an eaves wall parallel to the ridge IS the ridge's normal.
    The segment form stays for `nearest_eaves_wall` (the pre-R4a
    migration's receipt is that it reproduces old loads exactly)."""
    mid = QPointF((wall.p1.x() + wall.p2.x()) / 2.0,
                  (wall.p1.y() + wall.p2.y()) / 2.0)
    dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
    ln = math.hypot(dx, dy)
    if ln < 1e-9:
        return QLineF(mid, p1).length()
    return abs((mid.x() - p1.x()) * dy - (mid.y() - p1.y()) * dx) / ln


def _roofs_editable() -> bool:
    return bool(SETTINGS.get("edit_roofs", True))


def _endpoints_match(wall, a: QPointF, b: QPointF, tol: float = 0.5) -> bool:
    """True when `wall`'s two ends are `a` and `b` (either order) within `tol`
    inches -- P4's geometry match for adopting a loaded dormer wall."""
    p1, p2 = wall.p1, wall.p2
    def near(u, v):
        return math.hypot(u.x() - v.x(), u.y() - v.y()) <= tol
    return (near(p1, a) and near(p2, b)) or (near(p1, b) and near(p2, a))


def _roof_hittable(roof) -> bool:
    """R6.c (0197-ruling.md sec5; D67's own rule: "an inactive floor may be
    drawn; it may not be hit-tested, selected, banded, or dragged"): a roof
    answers a geometric query only while roofs are editable AND its level
    is the one being edited. A roof of another level drawn over this plan
    (R6.a's covering roof, or any ghosted floor's) is "shown, not
    editable" exactly as `edit_roofs` off is, and for the same reason
    `setEnabled(False)` is not enough: a manual scan (`scene.items(pt)`)
    sees a disabled item. Measured before this (`docs/evidence/
    r6c-roof-tool-levels-probe.before.txt`): a ridge pressed on a lower
    level's ghosted roof line never started."""
    return _roofs_editable() and floor_display_mode(roof.floor) == "active"


def apply_roof_visibility(scene):
    """Show roof / Edit roof (0145-ruling.md sec2), layered on each roof's
    OWN floor display mode -- recomputed fresh here rather than read off
    the item's current visible/enabled state, so re-enabling the document
    switches always recovers correctly regardless of call order against
    `apply_floor_visibility` (config.py), which this always follows
    (`levels.py`'s `_sync_floor_state`).

    Three states. HIDDEN (`show_roofs` off): `setVisible(False)` is enough
    on its own -- Qt excludes an invisible item from `scene.items()`
    entirely, so it is absent from every hit census, automatic or manual.
    SHOWN, NOT EDITABLE (`edit_roofs` off): stays painted, but
    `setEnabled(False)` stops Qt's own automatic event dispatch, AND
    `RoofItem`/`RoofEndMarkerItem`'s own `shape()` empties out in that
    same state (see their docstrings) so manual scans
    (`RoomItem._outranked_at`, the ridge-sketch tool's own marker
    pre-check) never see it either -- "every mouse/key event reaches the
    floor tools exactly as if no roof existed" needs both, since only
    `shape()` governs a geometric query, not `setEnabled` alone. A roof
    that stops being editable is deselected, so no stray selection outline
    survives a switch it can no longer be clicked to clear."""
    if scene is None:
        return
    show = bool(SETTINGS.get("show_roofs", True))
    edit = _roofs_editable()
    active = active_floor()
    for it in scene.items():
        if not isinstance(it, RoofItem):
            continue
        mode = floor_display_mode(it.floor)
        # R6.a (0197-ruling.md sec4, Patrick's own display rule): this
        # level's roofs draw solid; a roof on ANY other level that covers
        # this level's rooms draws ghosted -- even with "show other floors"
        # off, since the roof over a room is a fact about that room's
        # plan. paint() already ghosts every non-active floor's roof; this
        # only decides whether it is shown at all. Never editable from
        # another level (R6.c owns the roof tool across levels).
        covering = (mode == "hidden" and it.floor != active
                    and roof_covers_floor(scene, it, active))
        # P3 (0295 §1): a DORMER is shown (ghosted) on its OTHER legal level too
        # -- the host's and the one above -- regardless of "show other floors" or
        # rooms, since a dormer is a fact about the roof it stands on (the same
        # reasoning R6.a used for a roof over a room). Editable only on its own
        # level still (`_roof_hittable`, unchanged).
        if (not covering and mode == "hidden" and it.floor != active
                and it.is_dormer() and active in legal_dormer_levels(it)):
            covering = True
        it.setVisible((mode != "hidden" or covering) and show)
        it.setEnabled(mode == "active" and show and edit)
        if not edit:
            it.setSelected(False)


def roof_covers_floor(scene, roof, floor) -> bool:
    """R6.a (0197-ruling.md sec4): does `roof`'s footprint (eaves and
    overhang, the region it paints) cover a room on `floor`? The SAME
    overlap rule R4b's `bound_eaves_height` uses to say which rooms a roof
    sits on -- an intersection thicker than `_COVER_MIN_IN` on both axes,
    so a shared wall face's sliver is not coverage -- reused rather than
    a second predicate that could disagree with it (the ruling's own
    reason). Rooms on `floor` only; nothing about heights: whether the
    roof is above or below that level is R6.b's composition, not the
    plan's display rule."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    if scene is None or sip.isdeleted(roof):
        return False
    fp = QPainterPath()
    fp.addPolygon(QPolygonF([QPointF(p.x(), p.y())
                             for p in footprint_polygon(roof)]))
    fp.closeSubpath()
    for it in scene.items():
        if (not isinstance(it, RoomItem) or sip.isdeleted(it)
                or getattr(it, "floor", None) != floor):
            continue
        inter = it.path.intersected(fp)
        br = inter.boundingRect()
        if (not inter.isEmpty() and br.width() >= _COVER_MIN_IN
                and br.height() >= _COVER_MIN_IN):
            return True
    return False


def nearest_eaves_wall(scene, p1: QPointF, p2: QPointF, floor, exclude=None):
    """The wall on `floor` whose centerline runs closest to parallel with
    ridge `p1`-`p2` and sits nearest to it -- the ONE-NUMBER search
    `design/bridge.py`'s pre-R4a migration still reproduces exactly (a
    loaded old roof must come back with the geometry it always had). A
    fresh sketch no longer uses it: `eaves_spans_per_side` (R4b) measures
    each side to its own wall. Before R4a (0154-ruling.md) this was also
    how a LOADED roof found its span every time, since the field did not
    exist in the document at all; as of R4a a loaded roof's `span_in`
    comes from the document once it has one, and this search only runs
    again for a roof saved before R4a existed (`design/bridge.py`'s own
    migration) or a genuinely new sketch. Returns `(wall_or_None,
    span_in)`; `span_in` falls back to `DEFAULT_HALF_SPAN_IN` when nothing
    on the floor qualifies."""
    ang = heading_deg(p1, p2)
    if ang is None:
        return None, DEFAULT_HALF_SPAN_IN
    ang %= 180.0
    best, bestd = None, None
    for w in scene.items():
        if not isinstance(w, WallItem) or w is exclude or w.floor != floor:
            continue
        wang = heading_deg(w.p1, w.p2)
        if wang is None:
            continue
        wang %= 180.0
        d_ang = abs(wang - ang)
        d_ang = min(d_ang, 180.0 - d_ang)
        if d_ang > EAVES_SEARCH_ANGLE_TOL_DEG:
            continue
        d = eaves_span_from_wall(p1, p2, w)
        if bestd is None or d < bestd:
            best, bestd = w, d
    return best, (bestd if bestd is not None else DEFAULT_HALF_SPAN_IN)


def ridge_side(p1: QPointF, p2: QPointF, pt: QPointF) -> int:
    """Which side of ridge `p1`-`p2` the point `pt` lies on, as a
    `span_in`/`overhang_in` index: 0 = LEFT (the ridge direction's own
    +90deg-rotated normal, `RoofItem`'s convention), 1 = RIGHT."""
    dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
    nx, ny = -dy, dx
    perp = (pt.x() - p1.x()) * nx + (pt.y() - p1.y()) * ny
    return 0 if perp >= 0.0 else 1


def eaves_spans_per_side(scene, p1: QPointF, p2: QPointF, floor, picked=None):
    """`[left, right]`: the span to the eaves wall on EACH side of ridge
    `p1`-`p2` -- Patrick's own check of R4b found the one-number pick
    (mirrored to the far side) makes a ridge sketched a few inches
    off-centre come out with a lopsided footprint, the far side's eaves
    line landing inside its wall. So: the `picked` wall (the eaves click)
    sets its own side; the other side takes the nearest parallel wall
    that lies ACROSS the ridge from it (`nearest_eaves_wall`'s own
    parallel/nearest rule, restricted to that side); a side with no such
    wall mirrors the other side, which is exactly the pre-R4b result --
    every roof over a single wall, or over none, is unchanged by this.

    With this, "overhang 24in" reads as 24in past EACH wall's centreline
    in the plan (two 12in grid lines), on both sides -- `span_in` is the
    ridge-to-wall-centreline distance, so the drawn eave sits at
    `span + overhang` from the ridge, i.e. `overhang` past the wall."""
    spans = [None, None]
    picked_side = None
    if picked is not None:
        mid = QPointF((picked.p1.x() + picked.p2.x()) / 2.0,
                      (picked.p1.y() + picked.p2.y()) / 2.0)
        picked_side = ridge_side(p1, p2, mid)
        spans[picked_side] = eaves_span_to_ridge_line(p1, p2, picked)
    ang = heading_deg(p1, p2)
    if ang is not None and scene is not None:
        ang %= 180.0
        for w in scene.items():
            if not isinstance(w, WallItem) or w is picked or w.floor != floor:
                continue
            if w.wall_type not in EAVES_WALL_TYPES:
                continue                  # an interior partition carries no eaves
            wang = heading_deg(w.p1, w.p2)
            if wang is None:
                continue
            wang %= 180.0
            d_ang = abs(wang - ang)
            d_ang = min(d_ang, 180.0 - d_ang)
            if d_ang > EAVES_SEARCH_ANGLE_TOL_DEG:
                continue
            mid = QPointF((w.p1.x() + w.p2.x()) / 2.0,
                          (w.p1.y() + w.p2.y()) / 2.0)
            side = ridge_side(p1, p2, mid)
            if side == picked_side:
                continue                  # the picked wall owns its side
            d = eaves_span_to_ridge_line(p1, p2, w)
            if d < 1e-6:
                continue                  # a wall under the ridge is no eaves
            if spans[side] is None or d < spans[side]:
                spans[side] = d
    if spans[0] is None and spans[1] is None:
        return [DEFAULT_HALF_SPAN_IN, DEFAULT_HALF_SPAN_IN]
    if spans[0] is None:
        spans[0] = spans[1]
    if spans[1] is None:
        spans[1] = spans[0]
    return [float(spans[0]), float(spans[1])]


# ---------------------------------------------------------------------------
# R3b (0145-ruling.md sec3): the roof-clip dotted line
# ---------------------------------------------------------------------------
# "affected walls should show a dotted line where any part of the roof is
# clipping the full height of the room underneath" -- this needs the same
# roof-plane-height-over-a-run math R3 built for fp3d.build_model, done here
# in plan space (no y-flip, no Qt boundary to keep clear of -- this module
# already imports PyQt6) rather than shared with it.

_CLIP_EPS_IN = 1e-6      # geometric tolerance, inches
_CLIP_SLOPE_EPS = 1e-6   # below this, treat a roof as flat (avoid /0)


def _room_ceiling_at(scene, pt: QPointF, floor):
    """The `ceiling_height_in` of whichever room on `floor` contains `pt`,
    or None if none does -- same room-lookup `items.py`'s
    `StairsItem._ceiling_height` already uses, reused rather than
    re-derived (late import: rooms.py is roofs.py's own same-layer peer,
    per this module's docstring, so importing it here rather than at
    module level keeps that peer relationship a fact about load order,
    not just about who happens to import whom first).

    `sip.isdeleted` guards every item `scene.items()` returns: `paint()`
    (this function's only caller, via `roof_clip_spans`) can run while a
    scene is mid-teardown (`clear_plan`'s `scene.clear()`), and a stale
    Python wrapper around an already-destroyed C++ `RoomItem` raises the
    moment anything touches it -- the same guard `walls.py`'s own
    `itemChange` already needs for the same reason."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    for it in scene.items():
        if (isinstance(it, RoomItem) and not sip.isdeleted(it)
                and getattr(it, "floor", None) == floor
                and it.path.contains(pt)):
            return float(it.properties.get(
                "ceiling_height_in", DEFAULT_ROOM_PROPS["ceiling_height_in"]))
    return None


def _wall_ceiling_in(scene, wall) -> float:
    """The ceiling height a clip line is measured against: the lower of
    whatever room(s) the wall borders (tested a little past each face, not
    on the centreline itself -- a room's own outline stops at the wall's
    INTERIOR face, so the centreline point is never actually inside one),
    falling back to `DEFAULT_ROOM_PROPS`'s own default when neither side
    resolves to a room (an exterior wall with nothing built against it,
    or an unenclosed sketch)."""
    mid = QPointF((wall.p1.x() + wall.p2.x()) / 2.0,
                  (wall.p1.y() + wall.p2.y()) / 2.0)
    u = wall.unit()
    n = QPointF(-u.y(), u.x())
    reach = wall.t / 2.0 + 6.0
    found = []
    for sign in (1.0, -1.0):
        pt = QPointF(mid.x() + n.x() * reach * sign,
                    mid.y() + n.y() * reach * sign)
        h = _room_ceiling_at(scene, pt, wall.floor)
        if h is not None:
            found.append(h)
    if not found:
        return float(DEFAULT_ROOM_PROPS["ceiling_height_in"])
    return min(found)


def _clip_spans_against_one_roof(wall, rf, ceiling_in: float):
    """(s0, s1) sub-spans, inches from `wall.p1`, where roof `rf` covers the
    wall AND its own height there is below `ceiling_in`.

    Every governing quantity -- how far along the ridge a point on the wall
    projects, how far off it, and (given those) the roof's own height there
    -- is AFFINE in the wall's own arc-length parameter `s`. So every place
    a condition can flip true/false is a single root of a linear equation,
    not a threshold to be discovered by stepping along the wall: collect
    every root that lands inside the wall, sort them into a partition of
    `[0, L]`, and read the (constant-within-each-piece) verdict once per
    piece, at its midpoint. Exact, not sampled -- the `cuts` list an
    opening's own span already builds along a wall is the same idiom."""
    L = wall.length()
    if L < _CLIP_EPS_IN:
        return []
    r1, r2 = rf.p1, rf.p2
    dx, dy = r2.x() - r1.x(), r2.y() - r1.y()
    ridge_len = math.hypot(dx, dy)
    if ridge_len < _CLIP_EPS_IN:
        return []
    ux, uy = dx / ridge_len, dy / ridge_len
    nx, ny = -uy, ux
    # R4a: per side, not a single shared reach/slope -- side L is perp >= 0
    # (the +normal direction, index 0), side R is perp < 0 (index 1).
    span_l, span_r = rf.span_in
    oh_l, oh_r = rf.overhang_in
    reach_l, reach_r = span_l + oh_l, span_r + oh_r
    ridge_h, eaves_h = rf.ridge_h_in, rf.eaves_h_in
    slope_l = ((ridge_h - eaves_h) / span_l) if span_l > _CLIP_EPS_IN else 0.0
    slope_r = ((ridge_h - eaves_h) / span_r) if span_r > _CLIP_EPS_IN else 0.0
    margin = ridge_h - ceiling_in         # > 0: ridge itself clears the ceiling
    # R4b: a HIP end extends the footprint past the ridge end by its run +
    # overhang, and adds a third plane there -- the roof surface in that
    # region is the LOWER of the side plane and the hip plane (they meet
    # along the hip line), so "clipped" is side-clipped OR hip-clipped.
    # The hip plane's own drop is affine in `along` exactly as a side's is
    # in `perp`, so it adds roots, never sampling.
    run_1, ohe_1 = rf.hip_extension(0)
    run_2, ohe_2 = rf.hip_extension(1)
    ext_1, ext_2 = run_1 + ohe_1, run_2 + ohe_2
    slope_h1 = ((ridge_h - eaves_h) / run_1) if run_1 > _CLIP_EPS_IN else 0.0
    slope_h2 = ((ridge_h - eaves_h) / run_2) if run_2 > _CLIP_EPS_IN else 0.0

    wu = wall.unit()
    ox, oy = wall.p1.x() - r1.x(), wall.p1.y() - r1.y()
    a0, a1 = ox * ux + oy * uy, wu.x() * ux + wu.y() * uy          # along(s)
    b0, b1 = ox * nx + oy * ny, wu.x() * nx + wu.y() * ny          # perp(s)

    roots = [0.0, L]

    def add_root(lhs_const, coeff):
        if abs(coeff) > _CLIP_EPS_IN:
            s = (lhs_const) / coeff
            if -_CLIP_EPS_IN <= s <= L + _CLIP_EPS_IN:
                roots.append(min(max(s, 0.0), L))

    add_root(0.0 - a0, a1)                 # along(s) == 0 -- hip 1 region starts
    add_root(ridge_len - a0, a1)           # along(s) == ridge_len -- hip 2 starts
    add_root(-ext_1 - a0, a1)              # along(s) == -ext_1 (footprint end)
    add_root(ridge_len + ext_2 - a0, a1)   # along(s) == ridge_len + ext_2
    add_root(0.0 - b0, b1)                 # perp(s) == 0 -- the side switches here
    add_root(reach_l - b0, b1)             # perp(s) == +reach_l
    add_root(-reach_r - b0, b1)            # perp(s) == -reach_r
    if slope_l > _CLIP_SLOPE_EPS:
        add_root(margin / slope_l - b0, b1)        # perp(s) == +perp_thresh_l
    if slope_r > _CLIP_SLOPE_EPS:
        add_root(-margin / slope_r - b0, b1)       # perp(s) == -perp_thresh_r
    if slope_h1 > _CLIP_SLOPE_EPS:
        add_root(-margin / slope_h1 - a0, a1)      # along(s) == -along_thresh_1
    if slope_h2 > _CLIP_SLOPE_EPS:
        add_root(ridge_len + margin / slope_h2 - a0, a1)   # == ridge_len + thresh_2

    roots = sorted(set(roots))
    spans = []
    for s_lo, s_hi in zip(roots, roots[1:], strict=False):
        if s_hi - s_lo < _CLIP_EPS_IN:
            continue
        s_mid = (s_lo + s_hi) / 2.0
        along_m, perp_m = a0 + a1 * s_mid, b0 + b1 * s_mid
        if perp_m >= 0:
            reach, slope = reach_l, slope_l
        else:
            reach, slope = reach_r, slope_r
        if not (-ext_1 - _CLIP_EPS_IN <= along_m <= ridge_len + ext_2 + _CLIP_EPS_IN
                and abs(perp_m) <= reach + _CLIP_EPS_IN):
            continue                       # not under this roof at all here
        if slope > _CLIP_SLOPE_EPS:
            clipped = (ridge_h - slope * abs(perp_m)) < ceiling_in - _CLIP_EPS_IN
        else:                              # degenerate/flat roof: uniform verdict
            clipped = margin < -_CLIP_EPS_IN
        if along_m < 0.0 and ext_1 > _CLIP_EPS_IN:            # under hip end 1
            beyond = -along_m
            if slope_h1 > _CLIP_SLOPE_EPS:
                clipped = clipped or (ridge_h - slope_h1 * beyond) < ceiling_in - _CLIP_EPS_IN
            else:
                clipped = clipped or margin < -_CLIP_EPS_IN
        elif along_m > ridge_len and ext_2 > _CLIP_EPS_IN:    # under hip end 2
            beyond = along_m - ridge_len
            if slope_h2 > _CLIP_SLOPE_EPS:
                clipped = clipped or (ridge_h - slope_h2 * beyond) < ceiling_in - _CLIP_EPS_IN
            else:
                clipped = clipped or margin < -_CLIP_EPS_IN
        if clipped:
            spans.append((s_lo, s_hi))
    return spans


def _merge_spans(spans, total):
    """Union overlapping/touching (s0, s1) pairs, clamped to `[0, total]`."""
    clean = sorted((max(0.0, s0), min(total, s1)) for s0, s1 in spans
                  if s1 - s0 > _CLIP_EPS_IN)
    merged = []
    for s0, s1 in clean:
        if merged and s0 <= merged[-1][1] + _CLIP_EPS_IN:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s1))
        else:
            merged.append((s0, s1))
    return merged


def _roof_datum_floor(rf):
    """The level whose base is a roof's height DATUM. A dormer's `floor` is only
    its EDITING home (P3, 0295 / 0297 §2): its eaves/ridge heights are measured
    from its HOST's level, the datum 3D and every absolute-height clip read. So a
    dormer promoted to the storey above still draws its wall dashes and its knee
    line from the host's base -- reading `rf.floor` would shift it a whole storey
    and the crossing vanishes (his report, 2026-11-07: the knee line is gone on
    L2 when the dormer is edited there). A non-dormer roof is its own floor."""
    host = rf.host
    if host is not None and not sip.isdeleted(host):
        return host.floor
    return rf.floor


def roof_clip_spans(scene, wall):
    """The dotted-line sub-span(s) along `wall` (0145-ruling.md sec3):
    where any roof on the same floor covers it below the room's own
    ceiling height. `[]` when nothing clips -- the common case, and the
    caller's own cue to draw nothing extra.

    Every item this touches -- `wall` itself, and every `RoofItem`
    `scene.items()` returns -- is checked with `sip.isdeleted` first:
    `WallItem.paint()` (the only caller) can fire while the scene is being
    torn down (`clear_plan`'s `scene.clear()`, `File > New`), and Qt does
    not guarantee every already-scheduled repaint is skipped before an
    item's C++ side is gone -- touching one raises, which a paint()
    override cannot recover from (it presents as a crash, not a
    traceback: PyQt6 aborts the process on an unhandled exception in a
    Qt virtual override)."""
    if scene is None or sip.isdeleted(wall):
        return []
    # P2 (0297 §2, 0293 §2b): EVERY live roof, in ABSOLUTE height -- a roof on
    # another level caps a wall it passes over (an L1 roof rising through an L2
    # wall, 0293 §1 M2's 0 dashes), not only a roof on the wall's own floor. The
    # affine clip (`_clip_spans_against_one_roof`) is unchanged: the per-roof
    # ceiling is shifted by the two levels' base difference, so its comparison
    # (roof height vs ceiling) is absolute (`Lifted`/`floor_elevation`, 0186 §4 --
    # ONE arithmetic). Same floor -> the shift is 0 -> byte-identical.
    roofs = [it for it in scene.items()
             if isinstance(it, RoofItem) and not sip.isdeleted(it)]
    if not roofs:
        return []                          # cheap exit before the room scan
    wall_base = float(floor_elevation(wall.floor))
    # 0276 (0275 sec5 step 2): computed once per change of what it reads --
    # the wall's line and thickness, every roof (its geometry, its visible
    # region and its level base) and the wall-floor's rooms -- not once per paint
    own = ((wall.p1.x(), wall.p1.y(), wall.p2.x(), wall.p2.y(), float(wall.t)),
           tuple((rf.geometry_key(), rf._clip_region,
                  float(floor_elevation(_roof_datum_floor(rf))))
                 for rf in roofs))
    memo = getattr(wall, "_roof_spans_memo", None)
    if memo is not None and rooms_held(scene) and memo[0][:2] == own:
        return list(memo[1])              # 0279: the rooms as at the press
    key = own + (floor_rooms_key(scene, wall.floor),)
    if memo is not None and memo[0] == key:
        return list(memo[1])
    ceiling_in = _wall_ceiling_in(scene, wall)
    spans = []
    for rf in roofs:
        adj = ceiling_in + wall_base - float(floor_elevation(_roof_datum_floor(rf)))
        spans.extend(_within_territory(
            wall, rf, _clip_spans_against_one_roof(wall, rf, adj)))
    out = _merge_spans(spans, wall.length())
    wall._roof_spans_memo = (key, list(out))
    return out


def _within_territory(wall, rf, spans):
    """R5b (0191-ruling.md sec1, the territory fix): a roof dashes a wall
    only where the wall point lies in that roof's own DRAWN territory --
    R4d/R4g's visible region -- not everywhere its plane passes overhead.
    Measured on the read-back's own scene (0190-report.md sec0): the host's
    plane under a dormer is 90in over a 96in room, and this function used
    to dash the wall there although the dormer above it is 110in+. A roof
    with no partner (`_clip_region` None) is unchanged, byte for byte; the
    region's own exact segment clip (Cyrus-Beck per cell) cuts each span,
    read back to inches along the wall."""
    region = rf._clip_region
    if region is None or not spans:
        return spans
    u = wall.unit()
    o = wall.p1
    out = []
    for s0, s1 in spans:
        a, b = wall.point_at(s0), wall.point_at(s1)
        for p, q in region.clip_segment(Pt(a.x(), a.y()), Pt(b.x(), b.y())):
            t0 = (p.x() - o.x()) * u.x() + (p.y() - o.y()) * u.y()
            t1 = (q.x() - o.x()) * u.x() + (q.y() - o.y()) * u.y()
            lo, hi = min(t0, t1), max(t0, t1)
            if hi - lo > _CLIP_EPS_IN:
                out.append((lo, hi))
    return out


# ---------------------------------------------------------------------------
# R5a (0186-ruling.md sec2): the clip trace, ON THE ROOF
# ---------------------------------------------------------------------------
# "dashed lines on the roof where the full height of the walls are clipped
# by the roof" -- the same fact R3b puts on the wall, read from the roof's
# side: the locus where the roof surface crosses the covered rooms'
# wall-top plane. Toward the ridge of it the roof clears the ceiling;
# toward the eaves rooms lose full height, and every R3b wall dash starts
# or ends exactly where its wall crosses this line. It is also the dormer
# placement map (the ruling's own reason for building it first).
#
# THE GEOMETRY. Within the roof's own footprint the surface is
# `ridge_h - slope * |perp|` on each side, and past a hip end the LOWER of
# that and the hip plane `ridge_h - slope_h * beyond` (the same surface
# `_clip_spans_against_one_roof` reads along a wall). Its level set at a
# ceiling height `h` is therefore straight lines in the roof's own
# (along, perp) frame: one per side at `perp = +-(ridge_h - h) / slope`,
# running the footprint's along-extent but stopping where a hip plane
# takes over, and per hip end a cross segment at `along = -(ridge_h - h)
# / slope_h` between the two side lines -- a closed loop for a hip roof,
# two open lines for a gable one. A side whose line would lie beyond its
# own eaves never clips, and draws nothing; a ridge below `h` clips
# everywhere and has no locus at all (R3b dashes the whole wall then; the
# roof has no line to draw -- `tests/test_roof_clip_trace.py` names that
# as a limit, not a bug).
#
# WHICH CEILING. A roof can cover rooms of different heights, and R3b
# reads each wall against the LOWER of the rooms it borders
# (`_wall_ceiling_in`), falling back to the default when no room is
# there. So the trace does the same at every point: for each distinct
# ceiling `h` among the floor's rooms (plus the default), the level set
# at `h` is cut wherever it crosses a room's outline -- dilated by half
# the floor's thickest wall, so a point ON a wall's centreline still
# counts as the room's (a room outline stops at the wall's interior
# face) -- and a piece is kept only where `h` is the governing ceiling
# at its midpoint: the LOWEST among the rooms holding the point, or the
# default where none does. Exact, not sampled: every place the verdict
# can flip is an intersection of the line with a dilated outline (an
# offset edge line or a vertex's circle), so those are the cuts, and the
# verdict is constant between them. Same idiom as the wall spans.
#
# A ROOF UNDER R4d's CLIP draws the trace only inside its visible region
# (`RoofItem._drawn_trace`), exactly as its eave lines are, and a JOINED
# end carries the trace on into its extension: the surface continues
# there, so the level set does too.

_TRACE_MARGIN_PAD_IN = 0.5   # past the half wall thickness, so a line landing
                             # exactly on a centreline is not a coin toss


def _trace_lines_local(rf, h: float, join_ext=(0.0, 0.0)):
    """The level set of `rf`'s surface at height `h`, as segments in the
    roof's own frame: `((a0, p0), (a1, p1))`, `a` along the ridge from
    `p1`, `p` perpendicular (+ is the LEFT side, `span_in[0]`). Pure
    geometry of one roof -- no scene, no rooms. `join_ext` is R4d's
    per-end extension of a joined end (the surface continues there)."""
    L = rf.length()
    if L < _CLIP_EPS_IN:
        return []
    span_l, span_r = rf.span_in
    oh_l, oh_r = rf.overhang_in
    reach_l, reach_r = span_l + oh_l, span_r + oh_r
    ridge_h, eaves_h = rf.ridge_h_in, rf.eaves_h_in
    drop = ridge_h - h                      # > 0: the ridge clears the ceiling
    if drop < -_CLIP_EPS_IN:
        return []                           # ridge below the ceiling: no locus
    slope_l = ((ridge_h - eaves_h) / span_l) if span_l > _CLIP_EPS_IN else 0.0
    slope_r = ((ridge_h - eaves_h) / span_r) if span_r > _CLIP_EPS_IN else 0.0
    run_1, ohe_1 = rf.hip_extension(0)
    run_2, ohe_2 = rf.hip_extension(1)
    ext_1 = run_1 + ohe_1 + max(0.0, join_ext[0])
    ext_2 = run_2 + ohe_2 + max(0.0, join_ext[1])
    slope_h1 = ((ridge_h - eaves_h) / run_1) if run_1 > _CLIP_EPS_IN else 0.0
    slope_h2 = ((ridge_h - eaves_h) / run_2) if run_2 > _CLIP_EPS_IN else 0.0
    a_lo, a_hi = -ext_1, L + ext_2          # the footprint's along-extent

    # where each hip plane takes over from the side planes, along the axis;
    # None when that end has no hip plane reaching `h` inside the footprint
    hip_a1 = hip_a2 = None
    if slope_h1 > _CLIP_SLOPE_EPS and drop / slope_h1 <= ext_1 + _CLIP_EPS_IN:
        hip_a1 = -drop / slope_h1
    if slope_h2 > _CLIP_SLOPE_EPS and drop / slope_h2 <= ext_2 + _CLIP_EPS_IN:
        hip_a2 = L + drop / slope_h2
    a_start = a_lo if hip_a1 is None else max(a_lo, hip_a1)
    a_end = a_hi if hip_a2 is None else min(a_hi, hip_a2)

    # each side's own line, where it lies inside that side's eaves reach
    def side_thresh(slope, reach):
        if slope <= _CLIP_SLOPE_EPS:        # flat side: at ridge height throughout
            return None
        thresh = drop / slope
        return thresh if thresh <= reach + _CLIP_EPS_IN else None

    thresh_l = side_thresh(slope_l, reach_l)
    thresh_r = side_thresh(slope_r, reach_r)
    lines = []
    if a_end - a_start > _CLIP_EPS_IN:
        if thresh_l is not None:
            lines.append(((a_start, thresh_l), (a_end, thresh_l)))
        if thresh_r is not None:
            lines.append(((a_start, -thresh_r), (a_end, -thresh_r)))
    # a hip end's cross segment: the hip plane at `h`, between the side
    # lines (or the eaves, where a side never reaches `h`)
    p_hi = reach_l if thresh_l is None else thresh_l
    p_lo = -(reach_r if thresh_r is None else thresh_r)
    for hip_a in (hip_a1, hip_a2):
        if hip_a is not None and p_hi - p_lo > _CLIP_EPS_IN:
            lines.append(((hip_a, p_lo), (hip_a, p_hi)))
    return lines


def _trace_to_scene(rf, lines):
    """Roof-frame `((a, p), (a, p))` pairs -> scene `(QPointF, QPointF)`."""
    ux, uy, nx, ny = rf._axis()
    o = rf.p1

    def pt(a, p):
        return QPointF(o.x() + ux * a + nx * p, o.y() + uy * a + ny * p)

    return [(pt(*s), pt(*e)) for s, e in lines]


class _TraceRoom(NamedTuple):
    """One room as the trace reads it: its ceiling, its outline path (for
    the inside test) and that outline's edge polygons (for the margin)."""
    ceiling: float
    path: object
    polys: list

    def holds(self, pt: QPointF, margin: float) -> bool:
        if self.path.contains(pt):
            return True
        for poly in self.polys:
            n = len(poly)
            for i in range(n):
                if dist_point_segment(pt, poly[i], poly[(i + 1) % n]) <= margin:
                    return True
        return False


def floor_rooms_key(scene, floor):
    """0275/0276: everything `roof_clip_trace` and `roof_clip_spans` read of
    `floor` other than the roofs -- as a key, cheap to build and EXACT.

    Each live room contributes ITSELF, the vertex OBJECTS of its outline
    (a moved corner is a NEW `Vertex` -- `Vertex.relocated_to` -- and a
    vertex is never moved in place, so identity is position; the key holds
    them, so no id can be reused while it lives), its no-outline fallback
    path object, and its ceiling height; the walls contribute the thickest
    thickness (the trace's margin). One pass over the scene, no geometry:
    tens of microseconds where the trace it guards costs tens of
    milliseconds."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    rooms = []
    t_max = 0.0
    for it in scene.items():
        if sip.isdeleted(it) or getattr(it, "floor", None) != floor:
            continue
        if isinstance(it, RoomItem):
            outline = it.outline
            rooms.append((it, tuple(e.v for e in outline) if outline else it._path,
                          it.properties.get("ceiling_height_in")))
        elif isinstance(it, WallItem):
            t_max = max(t_max, float(it.t))
    return (tuple(rooms), t_max)


def floor_rooms_value_key(scene, floor):
    """0281: `floor_rooms_key` by VALUE -- each room's outline coordinates
    (or its fallback path's polygons) and ceiling, sorted, and the floor's
    thickest wall. Dearer than the identity key (it reads every corner), so
    it is built only when the identity key has missed: after a reload,
    whose new objects carry the same geometry."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    rooms = []
    t_max = 0.0
    for it in scene.items():
        if sip.isdeleted(it) or getattr(it, "floor", None) != floor:
            continue
        if isinstance(it, RoomItem):
            if it.outline:
                shape = tuple((round(e.v.x, 6), round(e.v.y, 6)) for e in it.outline)
            else:
                shape = tuple(tuple((round(q.x(), 6), round(q.y(), 6)) for q in poly)
                              for poly in it._path.toSubpathPolygons())
            rooms.append((shape, it.properties.get("ceiling_height_in")))
        elif isinstance(it, WallItem):
            t_max = max(t_max, float(it.t))
    return (tuple(sorted(rooms, key=repr)), t_max)


_TRACE_BY_VALUE_MAX = 400


def _floor_rooms(scene, floor):
    """Every live room on `floor` as a `_TraceRoom` -- read once per
    trace, not once per point."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    out = []
    for it in scene.items():
        if (not isinstance(it, RoomItem) or sip.isdeleted(it)
                or getattr(it, "floor", None) != floor):
            continue
        ceiling = float(it.properties.get(
            "ceiling_height_in", DEFAULT_ROOM_PROPS["ceiling_height_in"]))
        polys = [[QPointF(q) for q in poly]
                 for poly in it.path.toSubpathPolygons() if len(poly) >= 2]
        out.append(_TraceRoom(ceiling, it.path, polys))
    return out


def _trace_margin_in(scene, floor) -> float:
    """Half the thickest wall on `floor`, plus a pad: how far outside a
    room's outline a point still counts as the room's (its walls' own
    centrelines, where the R3b dashes live)."""
    t_max = 0.0
    for it in scene.items():
        if isinstance(it, WallItem) and not sip.isdeleted(it) \
                and it.floor == floor:
            t_max = max(t_max, float(it.t))
    return t_max / 2.0 + _TRACE_MARGIN_PAD_IN


def _governing_ceiling(rooms, pt: QPointF, margin: float) -> float:
    """R3b's rule at a point: the LOWEST ceiling among the rooms holding
    `pt` (outline dilated by `margin`), else the default."""
    found = [room.ceiling for room in rooms if room.holds(pt, margin)]
    if not found:
        return float(DEFAULT_ROOM_PROPS["ceiling_height_in"])
    return min(found)


def _cut_params(p: QPointF, q: QPointF, rooms, margin: float):
    """Every parameter `t` in (0, 1) at which `p`-`q` can cross a room's
    dilated outline: its intersections with each edge's line offset by
    0 / +margin / -margin, and with each vertex's circle of radius
    `margin`. A superset of the true crossings -- an extra cut only
    splits a piece whose verdict is the same on both halves."""
    dx, dy = q.x() - p.x(), q.y() - p.y()
    qa = dx * dx + dy * dy
    ts = []

    def add(t):
        if _CLIP_EPS_IN < t < 1.0 - _CLIP_EPS_IN:
            ts.append(t)

    for room in rooms:
        for poly in room.polys:
            n = len(poly)
            for i in range(n):
                a, b = poly[i], poly[(i + 1) % n]
                ex, ey = b.x() - a.x(), b.y() - a.y()
                elen = math.hypot(ex, ey)
                if elen > _CLIP_EPS_IN:
                    onx, ony = -ey / elen, ex / elen
                    den = dx * ey - dy * ex
                    if abs(den) > _CLIP_EPS_IN:
                        for off in (0.0, margin, -margin):
                            ax, ay = a.x() + onx * off, a.y() + ony * off
                            add(((ax - p.x()) * ey - (ay - p.y()) * ex) / den)
                # the vertex circle: |p + t d - a|^2 == margin^2
                fx, fy = p.x() - a.x(), p.y() - a.y()
                qb = 2.0 * (fx * dx + fy * dy)
                qc = fx * fx + fy * fy - margin * margin
                disc = qb * qb - 4.0 * qa * qc
                if qa > _CLIP_EPS_IN and disc >= 0.0:
                    root = math.sqrt(disc)
                    add((-qb - root) / (2.0 * qa))
                    add((-qb + root) / (2.0 * qa))
    return sorted(set(ts))


def roof_clip_trace(scene, roof):
    """The clip trace of `roof` (0186-ruling.md sec2): `[(p, q)]` scene
    segments along the locus where its surface meets the ceiling plane of
    whichever room governs there -- the roof-side reading of the same fact
    `roof_clip_spans` dashes along a wall. `[]` when nothing clips, or
    when every governing ceiling is above the ridge. NOT clipped to R4d's
    visible region (`RoofItem._drawn_trace` does that): this is the
    roof's own locus. `sip.isdeleted` guards for the same paint-during-
    teardown reason `roof_clip_spans` carries."""
    if scene is None or sip.isdeleted(roof):
        return []
    rooms = _floor_rooms(scene, roof.floor)
    margin = _trace_margin_in(scene, roof.floor)
    heights = {float(DEFAULT_ROOM_PROPS["ceiling_height_in"])}
    heights.update(room.ceiling for room in rooms)
    join_ext = roof._clip_ext if roof.is_clipped() else (0.0, 0.0)
    out = []
    for h in sorted(heights):
        for p, q in _trace_to_scene(roof, _trace_lines_local(roof, h, join_ext)):
            dx, dy = q.x() - p.x(), q.y() - p.y()
            seg_len = math.hypot(dx, dy)
            ts = [0.0] + _cut_params(p, q, rooms, margin) + [1.0]
            # consecutive kept pieces merge back into one segment: the cuts
            # are a superset of the real crossings, and a dash pattern
            # restarting at every phantom cut would show them
            runs = []
            for t0, t1 in zip(ts, ts[1:], strict=False):
                if (t1 - t0) * seg_len < _CLIP_EPS_IN:
                    continue
                tm = (t0 + t1) / 2.0
                mid = QPointF(p.x() + dx * tm, p.y() + dy * tm)
                if abs(_governing_ceiling(rooms, mid, margin) - h) > _CLIP_EPS_IN:
                    continue
                if runs and abs(runs[-1][1] - t0) < 1e-12:
                    runs[-1][1] = t1
                else:
                    runs.append([t0, t1])
            out.extend((QPointF(p.x() + dx * t0, p.y() + dy * t0),
                        QPointF(p.x() + dx * t1, p.y() + dy * t1))
                       for t0, t1 in runs)
    return out


def _room_trace(room):
    """`room` as a `_TraceRoom` -- its ceiling and outline, for the knee line."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    if not isinstance(room, RoomItem) or sip.isdeleted(room):
        return None
    ceiling = float(room.properties.get(
        "ceiling_height_in", DEFAULT_ROOM_PROPS["ceiling_height_in"]))
    polys = [[QPointF(q) for q in poly]
             for poly in room.path.toSubpathPolygons() if len(poly) >= 2]
    return _TraceRoom(ceiling, room.path, polys)


def room_ceiling_break_lines(scene, room):
    """P2 (0297 §2, 0293 §2b): the KNEE LINE of `room` -- `[(p, q)]` scene
    segments where any roof's surface, in ABSOLUTE height, crosses this room's
    ceiling plane (`base + ceiling`), drawn INSIDE the room outline. His ask
    (2026-11-05): "walls that have a full height ceiling should get the dashed
    line that indicates where a flat ceiling starts." A DERIVED OVERLAY, never a
    wall and never stored -- the discipline of R3b's wall dash (`roof_clip_spans`)
    and R5a's roof trace (`roof_clip_trace`); it reads absolute height the one way
    3D does (`floor_elevation`), so a roof on a LOWER level draws the line in a
    room above. `[]` when no roof crosses the ceiling over the room. Memoised on
    the roofs (geometry, territory, level base) and the floor's rooms (0276), held
    during a drag (0279) -- paint must not recompose (0281)."""
    if scene is None or sip.isdeleted(room):
        return []
    roofs = [it for it in scene.items()
             if isinstance(it, RoofItem) and not sip.isdeleted(it)]
    if not roofs:
        return []
    roof_sig = tuple((rf.geometry_key(), rf._clip_region,
                      float(floor_elevation(_roof_datum_floor(rf))))
                     for rf in roofs)
    memo = getattr(room, "_knee_memo", None)
    if memo is not None and rooms_held(scene) and memo[0][0] == roof_sig:
        return list(memo[1])
    key = (roof_sig, floor_rooms_key(scene, room.floor))
    if memo is not None and memo[0] == key:
        return list(memo[1])
    tr = _room_trace(room)
    if tr is None:
        room._knee_memo = (key, [])
        return []
    ceiling_abs = float(floor_elevation(room.floor)) + tr.ceiling
    margin = _trace_margin_in(scene, room.floor)
    rooms = [tr]
    out = []
    for rf in roofs:
        h = ceiling_abs - float(floor_elevation(_roof_datum_floor(rf)))   # roof-relative height (dormer: host datum)
        join_ext = rf._clip_ext if rf.is_clipped() else (0.0, 0.0)
        region = rf._clip_region
        for p, q in _trace_to_scene(rf, _trace_lines_local(rf, h, join_ext)):
            dx, dy = q.x() - p.x(), q.y() - p.y()
            seg_len = math.hypot(dx, dy)
            if seg_len < _CLIP_EPS_IN:
                continue
            ts = [0.0] + _cut_params(p, q, rooms, margin) + [1.0]
            for t0, t1 in zip(ts, ts[1:], strict=False):
                if (t1 - t0) * seg_len < _CLIP_EPS_IN:
                    continue
                tm = (t0 + t1) / 2.0
                mid = QPointF(p.x() + dx * tm, p.y() + dy * tm)
                if not tr.holds(mid, margin):
                    continue
                a = QPointF(p.x() + dx * t0, p.y() + dy * t0)
                b = QPointF(p.x() + dx * t1, p.y() + dy * t1)
                # A roof governs a room's ceiling only where it is the DRAWN
                # roof (its clip region). CLIP each knee segment to that region,
                # never the all-or-nothing midpoint test it replaces (#1,
                # 2026-11-09): a dormer sits in the host roof, SMALLER than the
                # attic it pops out of, so the host's own knee -- where the main
                # slope drops to the attic knee wall -- runs BESIDE the dormer.
                # The old test dropped a whole knee segment whenever its
                # midpoint fell in the dormer, so the host knee vanished across
                # the whole attic (his wiscaway L2: 14in -> 109in). Splitting at
                # the region boundary keeps the host knee where the host is
                # drawn and removes it only where the dormer actually stands;
                # the dormer's own knee is unchanged.
                for c, d2 in (region.clip_segment(a, b) if region is not None
                              else [(a, b)]):
                    if math.hypot(d2.x() - c.x(), d2.y() - c.y()) < _CLIP_EPS_IN:
                        continue
                    out.append((QPointF(c.x(), c.y()), QPointF(d2.x(), d2.y())))
    room._knee_memo = (key, list(out))
    return list(out)


# ---------------------------------------------------------------------------
# R5b (0191-ruling.md): dormers -- a roof with a host
# ---------------------------------------------------------------------------
# A dormer is a `RoofItem` whose `host` is another roof on its floor
# (0190-report.md sec1, adopted at 0191 sec1). Everything a roof has, it
# has; two facts are DERIVED on top: its back ridge end, where its ridge
# meets the host's plane (`meet_along`), and its cheeks and face, the
# walls that stand on the host plane under its own eaves. The clip
# machinery is untouched -- 0190 sec0 measured that a dormer whose back
# end sits on the host plane already partitions correctly by the same
# envelope rules (two valleys meeting at the ridge/plane intersection).

DORMER_EAVES_ABOVE_CEILING_IN = 24.0   # default cheek top over the trace's ceiling
DORMER_MIN_SPAN_IN = 6.0               # half-width below which a drag is a slip
_SHED_EDGE_TOL_IN = 0.5                # a shed dormer's high edge may sit this far under the host


def _host_roof_on(scene, p, floor):
    """The non-dormer roof on exactly `floor` whose drawn territory (R4d's
    visible region, or a lone roof's whole footprint) holds plan point `p`."""
    for it in scene.items():
        if (not isinstance(it, RoofItem) or sip.isdeleted(it)
                or it.floor != floor or it.is_dormer()):
            continue
        region = it._clip_region
        if region is not None:
            if region.contains(p):
                return it
        elif _contains(footprint_polygon(it), p):
            return it
    return None


def _floor_below(floor):
    """The floor one level down from `floor` -- the one whose elevation is the
    greatest strictly below it. None when `floor` is the lowest or unknown."""
    elevs = floor_elevations()
    here = elevs.get(floor)
    if here is None:
        return None
    lower = [(el, name) for name, el in elevs.items() if el < here - 1e-6]
    return max(lower)[1] if lower else None


def _level_above(floor):
    """The level one up from `floor` -- the one whose elevation is the least
    strictly above it. None when `floor` is the top or unknown. The mirror of
    `_floor_below`."""
    elevs = floor_elevations()
    here = elevs.get(floor)
    if here is None:
        return None
    higher = [(el, name) for name, el in elevs.items() if el > here + 1e-6]
    return min(higher)[1] if higher else None


def legal_dormer_levels(roof):
    """The levels a dormer may be DRAWN and EDITED on (0296 §1): its host's own
    level and the one directly above the host by elevation -- only those that
    EXIST. `[]` for a non-dormer or a roof with no live host; the dormer's own
    `level` is always among them (`host_roof_at` placed it there)."""
    host = getattr(roof, "host", None)
    if host is None or sip.isdeleted(host):
        return []
    levels = [host.floor]
    above = _level_above(host.floor)
    if above is not None and above not in levels:
        levels.append(above)
    return levels


def host_roof_at(scene, pt: QPointF, floor):
    """The roof a dormer pressed at `pt` on `floor` stands on. Tries `floor`
    first; when no roof is there, LOOKS DOWN a level (Patrick, 2026-11: a
    dormer drawn on the storey its gable occupies finds its host roof on the
    floor below -- its geometry is then anchored to the host's level, while
    its own `level` is where it is drawn and edited). A dormer cannot host
    another (v1: named, not built), so dormers are skipped. None when no roof
    is under `pt` on this floor or the one below."""
    if scene is None:
        return None
    p = Pt(pt.x(), pt.y())
    hit = _host_roof_on(scene, p, floor)
    if hit is not None:
        return hit
    below = _floor_below(floor)
    return _host_roof_on(scene, p, below) if below is not None else None


def dormer_defaults(scene, host, pt: QPointF, drawn_floor=None):
    """`(eaves_h_in, slope)` for a dormer whose face stands at `pt` on `host`
    (0190-report.md sec3). The cheek top is the governing ceiling plus
    `DORMER_EAVES_ABOVE_CEILING_IN`; the slope is the host's own pitch on the
    side `pt` lies, so the dormer's ridge follows the host's pitch by default
    (`ridge_h = eaves_h + span * slope`).

    P3 (0293 §5 P3 iii, closing M3): the ceiling is read from the DRAWN level's
    rooms -- the floor whose gable the dormer forms -- not the host's (a level
    below), and converted into the HOST's datum (the dormer's frame, where
    `fp3d` lifts it): `(base_drawn − base_host) + ceiling`. `drawn_floor`
    defaults to the host's floor, a same-level dormer (no shift)."""
    floor = drawn_floor if drawn_floor is not None else host.floor
    rooms = _floor_rooms(scene, floor) if scene is not None else []
    margin = _trace_margin_in(scene, floor) if scene is not None else 0.0
    ceiling = _governing_ceiling(rooms, pt, margin)
    base_shift = float(floor_elevation(floor)) - float(floor_elevation(host.floor))
    _, _, nx, ny = host._axis()
    perp = (pt.x() - host.p1.x()) * nx + (pt.y() - host.p1.y()) * ny
    span = host.span_in[0] if perp >= 0 else host.span_in[1]
    slope = ((host.ridge_h_in - host.eaves_h_in) / span) if span > _CLIP_EPS_IN else 0.0
    return base_shift + ceiling + DORMER_EAVES_ABOVE_CEILING_IN, slope


def upslope_direction(host, pt: QPointF):
    """Unit `(dx, dy)` from `pt` toward `host`'s ridge, perpendicular to
    its eave -- the default direction of a dormer's ridge. None on the
    ridge line itself (no side to climb from)."""
    _, _, nx, ny = host._axis()
    perp = (pt.x() - host.p1.x()) * nx + (pt.y() - host.p1.y()) * ny
    if abs(perp) < _CLIP_EPS_IN:
        return None
    sign = -1.0 if perp > 0 else 1.0
    return nx * sign, ny * sign


def snap_to_trace(scene, host, pt: QPointF, tol: float):
    """The nearest point on `host`'s clip trace (`roof_clip_trace`) within
    `tol` of `pt`, else None -- the dormer's face goes on the placement
    map (0186-ruling.md sec2). ALONG the trace the point lands on the
    grid (`wall_snap_len` of its coordinate along the trace's own
    direction, from the scene origin -- the same "on the grid, never by
    it" rule every roof drag uses, 0070-ruling.md sec3), clamped to the
    segment."""
    best, best_d = None, tol
    for p, q in host.clip_trace():
        d = dist_point_segment(pt, p, q)
        if d < best_d:
            dx, dy = q.x() - p.x(), q.y() - p.y()
            ln = math.hypot(dx, dy)
            if ln < 1e-9:
                best, best_d = QPointF(p), d
                continue
            tx, ty = dx / ln, dy / ln
            along = wall_snap_len(pt.x() * tx + pt.y() * ty)
            lo, hi = sorted((p.x() * tx + p.y() * ty, q.x() * tx + q.y() * ty))
            along = max(lo, min(hi, along))
            # back to the line: keep the perpendicular offset of the segment
            perp_off = p.x() * -ty + p.y() * tx
            best = QPointF(along * tx + perp_off * -ty, along * ty + perp_off * tx)
            best_d = d
    return best


# ---------------------------------------------------------------------------
# R4b (0154-ruling.md sec2, requirement 5): eaves bound to the room top
# ---------------------------------------------------------------------------
# "assign the roof's bottom -- where the eaves start -- to the top of the
# rooms it covers." Same datum as every roof height (0140-ruling.md sec3:
# the level's own base), so a room's top IS its `ceiling_height_in`.

# a room whose overlap with the footprint is thinner than this, on either
# axis, is a sliver from a shared wall face, not a room the roof covers
_COVER_MIN_IN = 1.0


class RoomTopBinding(NamedTuple):
    """What `bound_eaves_height` measured: the eaves height the binding
    produces, and the rooms it read, highest first, as `(name, ceiling)`.
    `fallback` is True when NO room sits under the footprint and the
    default ceiling stood in -- reported, never silent."""
    eaves_h_in: float
    rooms: list
    fallback: bool

    def differs(self) -> bool:
        return len({round(c, 6) for _, c in self.rooms}) > 1

    def note(self) -> str:
        """One line for the dialog and the status bar to share, so both say
        the same thing about the same measurement."""
        if self.fallback:
            return (f"No room under this roof -- eaves at the default "
                    f"ceiling, {fmt_in(self.eaves_h_in)}.")
        listed = ", ".join(f"{n} {fmt_in(c)}" for n, c in self.rooms)
        if self.differs():
            return (f"Room tops differ ({listed}) -- the highest governs, "
                    f"{fmt_in(self.eaves_h_in)}.")
        return f"Room top {fmt_in(self.eaves_h_in)} ({listed})."

    def status_line(self) -> str:
        return "Eaves bound to room top: " + self.note()


def bound_eaves_height(scene, roof, gable=None, span=None) -> RoomTopBinding:
    """The eaves height `eaves_bind == "room_top"` produces for `roof`: the
    HIGHEST `ceiling_height_in` among the rooms on the roof's own floor
    whose outline overlaps its eaves-start footprint (`eaves_start_polygon`
    -- the span, not the overhang: a room only under the overhang is not a
    room the roof sits on). Rooms of differing heights under one roof:
    the highest governs and the mismatch is reported in the returned
    record, not hidden (0154-ruling.md sec2, Patrick's default). No room
    at all: `DEFAULT_ROOM_PROPS`' own ceiling, flagged as a fallback.
    `scene` may be None (a roof not yet in a scene) -- that is the same
    "no room" case. `gable`/`span` preview an unapplied dialog edit."""
    from floorplanner.rooms import RoomItem  # late (peer layer)
    fp = QPainterPath()
    fp.addPolygon(roof.eaves_start_polygon(gable, span))
    fp.closeSubpath()
    found = []
    if scene is not None:
        for it in scene.items():
            if (not isinstance(it, RoomItem) or sip.isdeleted(it)
                    or getattr(it, "floor", None) != roof.floor):
                continue
            inter = it.path.intersected(fp)
            br = inter.boundingRect()
            if inter.isEmpty() or br.width() < _COVER_MIN_IN \
                    or br.height() < _COVER_MIN_IN:
                continue
            ceiling = float(it.properties.get(
                "ceiling_height_in", DEFAULT_ROOM_PROPS["ceiling_height_in"]))
            found.append((it.name, ceiling))
    if not found:
        return RoomTopBinding(float(DEFAULT_ROOM_PROPS["ceiling_height_in"]),
                              [], True)
    found.sort(key=lambda nc: (-nc[1], nc[0]))
    return RoomTopBinding(found[0][1], found, False)


def sync_bound_roofs(scene, floor=None):
    """Re-derive `eaves_h_in` for every roof whose `eaves_bind` is
    `"room_top"` (on `floor` only, when given) and rebuild it -- the hook
    a room-height edit calls so "change the room height, watch the roof
    follow" (0154-ruling.md sec3, R4b's own check) is one call, not a
    convention. Returns `[(roof, binding)]` for every bound roof it
    touched, changed or not, so the caller can report what happened."""
    out = []
    if scene is None:
        return out
    for it in scene.items():
        if (not isinstance(it, RoofItem) or sip.isdeleted(it)
                or it.eaves_bind != "room_top"
                or (floor is not None and it.floor != floor)):
            continue
        binding = bound_eaves_height(scene, it)
        it.eaves_h_in = binding.eaves_h_in
        it.rebuild()
        out.append((it, binding))
    return out


_CLIP_HOLD = "roof_clip_hold"


def hold_roof_clips(scene, on: bool):
    """R6.b, the cost (0200-report.md sec3): composing the whole building is
    about ten times one level's clip -- 1.66 s on his two-level wiscaway
    against 0.15 s -- so a gesture that rebuilds a roof at every step
    must not re-compose at every step. `hold_roof_clips(scene, True)`
    makes `sync_roof_clips` a no-op; `False` releases the hold AND
    composes once. Held while a plan loads (every roof added used to
    re-clip) and while a grip, a ridge or a dormer is being dragged (the
    dragged roof is selected or new, so it draws unclipped anyway; the
    others catch up at the release)."""
    if scene is None:
        return
    scene.setProperty(_CLIP_HOLD, bool(on))
    if not on:
        sync_roof_clips(scene)


_ROOMS_HOLD = "rooms_hold"


def hold_rooms(scene, on: bool):
    """0279 (0276 sec5, his word "go ahead with the wall and room drag
    hold"): while a canvas gesture is in progress -- a mouse button down
    on the plan -- the roof clip traces and the walls' roof-clip dashes
    take the floor's rooms AS THEY WERE AT THE PRESS. A wall or room drag
    changes the rooms every frame, and every roof over them recomputed its
    trace every frame (7 fps on his upper floor); now a roof recomputes
    only when ITS OWN geometry changes, and everything catches up once, at
    the release (`False` repaints the scene). The same discipline R6.b
    holds the compose by."""
    if scene is None:
        return
    was = bool(scene.property(_ROOMS_HOLD))
    scene.setProperty(_ROOMS_HOLD, bool(on))
    if was and not on:
        scene.update()


def rooms_held(scene) -> bool:
    return scene is not None and bool(scene.property(_ROOMS_HOLD))


def roof_clips_held(scene) -> bool:
    """True while a roof gesture holds the clips (`hold_roof_clips`): a grip,
    a ridge or a dormer being dragged, or a plan loading. 0276 (0275 sec5
    step 3): the settle walk waits for the hold to end, so a gesture is
    snapshotted once, at its end, however long its frames take."""
    return scene is not None and bool(scene.property(_CLIP_HOLD))


_CAMERA_WALK_HOLD = "camera_walk_hold"


def hold_camera_walk(scene, on: bool):
    """0328 (3D-camera Phase 2): while a first-person 3D view is CAPTURED and the
    user walks it, the plan `CameraItem` is moved every input tick (the write-back
    that makes the view an editor of the one plan camera). Each move would
    otherwise settle as its own undo step; this hold coalesces a whole walk into
    ONE snapshot, taken when the walk is RELEASED -- `_settle` waits for the hold
    to drop, exactly as it waits on a roof gesture (`roof_clips_held`). Taken on
    capture; dropped on release, focus-out, close and reload (C4) so it can never
    stall the undo record. Mirrors `hold_rooms`/`rooms_held`."""
    if scene is None:
        return
    scene.setProperty(_CAMERA_WALK_HOLD, bool(on))


def camera_walk_held(scene) -> bool:
    return scene is not None and bool(scene.property(_CAMERA_WALK_HOLD))


def sync_roof_clips(scene, floor=None, exclude=None):
    """R4d (0164-ruling.md): recompute every roof's intersection clip on
    `floor` (every floor when None) from the roofs as they are now, and
    hand each its region/seams/warnings. Called from `RoofItem.rebuild`
    (so a grip drag or a dialog apply re-clips live), on a roof entering
    or leaving a scene, and never from paint. `exclude` is a roof on its
    way out of the scene."""
    if scene is None or scene.property(_CLIP_HOLD):
        return
    # R6.b (0186-ruling.md sec4, ordered at 0197-ruling.md sec5): THE BUILDING
    # HAS ONE ROOFSCAPE. Every live roof composes against every other in
    # ABSOLUTE height -- its level's elevation plus its own heights -- so
    # `floor` no longer scopes anything (kept in the signature: every
    # caller names the floor it edited, and the answer is the same
    # building either way). A bare scene knows no elevations and composes
    # at one datum, exactly as one level always did.
    roofs = [it for it in scene.items()
             if isinstance(it, RoofItem) and not sip.isdeleted(it)
             and it is not exclude]
    if not roofs:
        return
    # 0281 (his Ctrl+Z, 3 s on wiscaway2026-10-13R1): THE COMPOSE BY VALUE.
    # The compose reads each roof's own geometry (`geometry_key`) and its
    # level's elevation, nothing else -- so the same roofs give the same
    # clips. An undo reloads the document as NEW objects with the SAME
    # roofs (a wall, room, opening or furnishing edit touches none) and
    # recomposed the building from scratch: ~950 ms of a ~1.7 s undo. Now
    # the last result is kept against the roofs' values and handed back.
    sig = [(rf.geometry_key(), float(floor_elevation(rf.floor))) for rf in roofs]
    key = tuple(sorted(sig, key=repr))
    memo = getattr(scene, "_compose_memo", None)
    if memo is not None and memo[0] == key and len(set(sig)) == len(sig):
        for rf, s in zip(roofs, sig, strict=True):
            rf.apply_clip(memo[1][s])
        return
    clips = compose_building([(rf, floor_elevation(rf.floor)) for rf in roofs])
    for rf in roofs:
        rf.apply_clip(clips[id(rf)])
    if len(set(sig)) == len(sig):             # two identical roofs: never cached
        scene._compose_memo = (key, {s: clips[id(rf)] for rf, s in zip(roofs, sig, strict=True)})


class RoofItem(QGraphicsItem):
    """A gable roof's ridge, drawn in plan: ridge heavy, eaves and gable
    ends dashed -- 0139-ruling.md R2's own 2D overlay convention.

    Local coords == scene coords (pos stays 0,0), same convention as
    `WallItem`; `p1`/`p2` are the ridge endpoints, plain `QPointF`s rather
    than shared `Vertex`s (0139-ruling.md sec2's model stores the ridge as
    two literal points, not a wall-network corner -- a roof does not need
    welding).

    `span_in`/`overhang_in` are `[left, right]`, PER SIDE as of R4a
    (0154-ruling.md) -- LEFT is the ridge direction's own +90deg-rotated
    normal, RIGHT the opposite side; a ridge-relative side, unrelated to
    the `ridge`-endpoint index `gable`/`marker_end` use. Both are
    PROPERTIES: assigning a bare number normalises to `[v, v]` (the
    ridge-sketch tool's own eaves pick, and every existing caller, still
    hands over one number), assigning a 2-item sequence is stored
    per-side as given -- so a caller cannot silently corrupt the pair back
    into a scalar the way a plain attribute would let it. `span_in` used
    to be a live-scene render affordance with no document field at all
    (`nearest_eaves_wall`'s own docstring); R4a gives it one, and
    `design/bridge.py`'s loader is what materialises a pre-R4a roof's
    single derived number into `[v, v]` on first load -- this class itself
    has no document-vs-live distinction to make.

    Unequal sides with one `ridge_h_in`/`eaves_h_in` pair now give unequal
    pitch on each slope (a saltbox) -- 0139-ruling.md's v1 symmetric-eaves
    assumption retires here, on schedule.

    A HIP end (`gable[i] == False`, settable from R4b's parameters dialog)
    extends the footprint PAST that ridge end by `hip_extension(i)`: the
    ridge stays where it was sketched, and a sloped end face runs from the
    ridge end down to an end eave line `hip run` beyond it (plus the end's
    own overhang). The hip run is the MEAN of the two side spans -- for
    the symmetric roof every sketch produces it equals the side span, so
    all four faces share one pitch (the regular hip); for a saltbox it is
    the one value that keeps the end face a single plane meeting both
    sides at their corners. Nothing new is stored for it: `gable` is the
    whole document fact, the run is derived, same discipline as pitch.

    `eaves_bind == "room_top"` (0154-ruling.md sec2, item 5): `eaves_h_in`
    is derived from the ceiling of the rooms this roof's eaves-start
    footprint covers (`bound_eaves_height`) and re-derived by
    `sync_bound_roofs` whenever a room's height is edited -- and the
    derived number is STILL written to `eaves_h_in` on save, so a
    document never has to re-derive it to be complete. Load never
    re-derives (the saved value is what the binding produced last time
    it ran); only an edit does."""

    def __init__(self, p1, p2, eaves_h_in=96.0, ridge_h_in=132.0,
                overhang_in=0.0, gable=None, span_in=DEFAULT_HALF_SPAN_IN,
                marker_end=1, eaves_bind="manual", host=None, form="gable",
                openings=None, hip_run_in=None, end_overhang_in=None,
                wall_span_in=None, box_half_in=None, dormer_params=None,
                dormer_anchor=None, dormer_rotation=0.0,
                end_clip=None, end_clip_at=None, end_clip_into=None):
        super().__init__()
        self._trace_memo = None            # 0276: (key, segments) -- clip_trace()
        self._drawn_memo = None            # 0276: (key, segments) -- _drawn_trace()
        # 0258-report.md (0248 sec2 item 6): THE HIP RUN, per end, settable.
        # `[end0, end1]`, each a length along the ridge axis or None = the
        # derived run (the mean of the two spans, R4b's rule, which is all a
        # roof had before). A porch's one-plane roof wanted a short hip on a
        # long span and could not say so.
        self.hip_run_in = hip_run_in
        # 0248-report.md sec3 plan B: a DORMER's face openings -- the same
        # records a wall carries, held as plain dicts and round-tripped;
        # the 3D builder cuts them into the generated face. Nothing in the
        # plan draws them yet.
        self.openings = [dict(o) for o in (openings or [])]
        self._uid = None                  # 0265: the session label, RF<n>
        # R5b: a DORMER is a roof with a host (the RoofItem it stands on);
        # its back end (`p2`) is derived against the host at every rebuild
        self.host = host
        # 0248-report.md sec3 plan A: THE FORM. `"gable"` is the roof this
        # class always was; `"shed"` is ONE plane off the ridge, down the
        # LEFT side (`span_in[0]`) only -- the right side has no plane, so
        # its span and overhang are held at 0 by the two setters below,
        # whatever a grip or a dialog hands them. Every reader of the
        # geometry already treats a zero side as a zero-width strip (the
        # slopes guard it; the eave ends collapse onto the ridge), so a
        # shed needs no second code path in the clip, the item or the mesh.
        self.form = form if form in ("gable", "shed") else "gable"
        # READ-ONLY properties below, mutated only through `set_ridge` --
        # gate.py's own end-assignment census forbids `.p1 =`/`.p2 =`
        # project-wide (the retired wall split-on-write shim), and its
        # docstring says so explicitly: it polices the LITERAL text, not
        # which class it appears in. A roof has no vertex to weld, but the
        # spelling stays retired everywhere in floorplanner/, not just walls.
        self._p1 = QPointF(p1)
        self._p2 = QPointF(p2)
        self.floor = active_floor()      # active floor (load overrides)
        self.eaves_h_in = float(eaves_h_in)
        self.ridge_h_in = float(ridge_h_in)
        self.gable = list(gable) if gable is not None else [True, True]
        self.overhang_in = overhang_in           # the setters: a shed clamps
        self.span_in = span_in
        self.end_overhang_in = end_overhang_in   # per-end rake / face overhang
        self.wall_span_in = wall_span_in         # control C: the dormer walls
        self.box_half_in = box_half_in           # control B: the frame half-width
        # 0445 (dormer unification): a PARAMETRIC dormer stores the furnishing
        # dormer's `dormer_geometry` STATE and re-derives its whole geometry from
        # it + the live host each rebuild -- the persistent twin of the furnishing
        # DormerItem.as_camera_roof. `None` on an ordinary roof-tool roof/dormer.
        # The ANCHOR (the furnishing's `pos`: the ridge-on-roof point, the face
        # frame origin shifted `depth` up the ridge) and the ridge ROTATION are
        # the source of truth -- stored explicitly, NOT reverse-engineered from
        # p1/p2 (for a SHED neither ridge end is the frame origin, so that would
        # drift). p1/p2 and the heights/spans become derived outputs.
        if dormer_params:
            self.dormer_params = dict(dormer_params)
            self._dormer_rotation = float(dormer_rotation)
            if dormer_anchor is not None:
                self._dormer_anchor = (
                    QPointF(float(dormer_anchor[0]), float(dormer_anchor[1]))
                    if isinstance(dormer_anchor, (list, tuple))
                    else QPointF(dormer_anchor))
            else:
                # fallback (a record written before the anchor was stored): the
                # ridge high end, exact for a gable
                self._dormer_anchor = QPointF(self._p2)
                adx, ady = self._p2.x() - self._p1.x(), self._p2.y() - self._p1.y()
                if math.hypot(adx, ady) > 1e-9 and not dormer_rotation:
                    self._dormer_rotation = math.degrees(math.atan2(adx, -ady)) % 360.0
        else:
            self.dormer_params = None
            self._dormer_anchor = None
            self._dormer_rotation = 0.0
        # 0483: per-end CLIP -- a manual toggle to cut this (plain) roof's gable
        # END at the FIRST other roof it runs into, so an X-crossing reads as a T
        # (Patrick 2026-12-21). `end_clip` = [end0, end1], off by default. The cut
        # point and the roof it merges with are DERIVED (`_derive_end_clips`) from
        # the scene and stored (`end_clip_at` / `end_clip_into`) for self-
        # containment -- the eaves_bind discipline: re-derived on an edit, never
        # on load. `_clip_merged[e]` is True when the whole end is buried.
        self.end_clip = [bool(x) for x in ((list(end_clip) + [False, False])[:2]
                                           if end_clip else [False, False])]
        self._clip_at = [None, None]
        if end_clip_at:
            for e in (0, 1):
                v = end_clip_at[e] if e < len(end_clip_at) else None
                if v is not None:
                    self._clip_at[e] = QPointF(float(v[0]), float(v[1]))
        self._clip_into = list((list(end_clip_into) + [None, None])[:2]
                               if end_clip_into else [None, None])
        self._clip_merged = [False, False]
        self.marker_end = 1 if marker_end else 0   # R2b: which ridge end
        self.eaves_bind = eaves_bind if eaves_bind in ("manual", "room_top") \
            else "manual"                            # R4a: schema slot only
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(WALL_Z + 1)        # reads above walls, like a callout
        self._bounds = QRectF()
        self._path = QPainterPath()
        # R4d (0164-ruling.md): the intersection clip -- DERIVED, never
        # stored; None = unclipped. Set only by `sync_roof_clips`.
        self._clip_region = None
        self._seams = []
        self._clip_ext = (0.0, 0.0)
        self.clip_warnings = []
        self._syncing_clips = False
        # the marker menu's "Outline": a persistent, on-demand highlight of
        # this roof's footprint, so a blue dot in a crowded plan can be tied
        # to the region it governs. Off by default; toggled per roof, not saved.
        self._show_outline = False
        self.marker = RoofEndMarkerItem(self)
        # R4c (0154-ruling.md sec3): five grips, shown only while selected
        self.grips = [RoofGripItem(self, kind) for kind
                      in RoofGripItem.KINDS + RoofGripItem.DORMER_KINDS
                      + RoofGripItem.GABLE_OVERHANG_KINDS]
        # P5 §2: a dormer's face windows as hit-testable plan items, kept in
        # step with `openings` by `sync_windows()` (called from `rebuild`).
        self.windows = []
        # 0456: a transparent, click-through hover band over each coloured wall
        # of a SELECTED dormer -- the tooltip that says auto (teal) vs manual
        # (violet) and why. Kept in step by `sync_dormer_wall_tips()`.
        self._wall_tips = []
        # P4 (0296): a dormer's own walls (face + two cheeks) minted on the
        # storey ABOVE the host, kept in step by `sync_dormer_walls()`.
        self._bound_walls = []
        self._syncing_walls = False
        # which of the dormer's walls are minted (0296: three checkboxes, all on
        # by default once the storey above exists); a load may narrow it
        self.dormer_wall_parts = {"face", "cheek_left", "cheek_right"}
        self.rebuild()

    @staticmethod
    def _normalized_pair(value):
        """A bare number -> `[v, v]`; a 2-item sequence -> `[a, b]`, stored
        as floats either way. The one normalisation point for `span_in`/
        `overhang_in`'s setters, so "someone assigned a scalar" can never
        silently collapse an already-asymmetric pair one field at a time."""
        if isinstance(value, (list, tuple)):
            a, b = value
            return [float(a), float(b)]
        v = float(value)
        return [v, v]

    @property
    def hip_run_in(self):
        return list(self._hip_run_in)

    @hip_run_in.setter
    def hip_run_in(self, value):
        """`[a, b]` with None for a derived end; a bare number sets both."""
        if value is None:
            self._hip_run_in = [None, None]
        elif isinstance(value, (list, tuple)):
            a, b = value
            self._hip_run_in = [None if a is None else max(0.0, float(a)),
                                None if b is None else max(0.0, float(b))]
        else:
            v = max(0.0, float(value))
            self._hip_run_in = [v, v]

    @property
    def span_in(self):
        return list(self._span_in)

    @span_in.setter
    def span_in(self, value):
        pair = self._normalized_pair(value)
        if getattr(self, "form", "gable") == "shed":
            pair[1] = 0.0                       # a shed has no right plane
        self._span_in = pair

    @property
    def overhang_in(self):
        return list(self._overhang_in)

    @overhang_in.setter
    def overhang_in(self, value):
        pair = self._normalized_pair(value)
        if getattr(self, "form", "gable") == "shed":
            pair[1] = 0.0
        self._overhang_in = pair

    @property
    def end_overhang_in(self):
        return list(self._end_overhang_in)

    @end_overhang_in.setter
    def end_overhang_in(self, value):
        """Per-END overhang `[end0, end1]` along the ridge axis -- the rake
        (gable overhang) at each GABLE end, and a dormer's FACE eave at its
        own end (`end0`). The plane continues flat past a gable end, so the
        ridge holds to the rake (`surface_height`'s gable branch is unchanged)
        and only the painted eaves and the end line reach further out. A hip
        end ignores it (it has its own run/overhang). Non-negative; `None`
        and a bare number normalise like the other pairs. Default `[0, 0]`,
        so a roof written before this field round-trips unchanged."""
        if value is None:
            self._end_overhang_in = [0.0, 0.0]
            return
        pair = self._normalized_pair(value)
        self._end_overhang_in = [max(0.0, pair[0]), max(0.0, pair[1])]

    @property
    def wall_span_in(self):
        """DORMER_CONROLS.md control C: the dormer's two vertical WALL offsets
        `[left, right]` from the ridge -- the black cheek walls. Decoupled
        from `span_in` (the roof's eaves line, which sets the pitch): moving a
        wall slides it between the ridge and the roof line WITHOUT changing the
        pitch (the spec's central rule). `None` (the default and what a record
        without the field means) falls back to `span_in`, so a wall that was
        never moved sits on the eaves line exactly as before."""
        if getattr(self, "_wall_span_in", None) is None:
            return list(self._span_in)
        return list(self._wall_span_in)

    @wall_span_in.setter
    def wall_span_in(self, value):
        if value is None:
            self._wall_span_in = None
            return
        pair = self._normalized_pair(value)
        if getattr(self, "form", "gable") == "shed":
            pair[1] = 0.0                        # a shed has no right plane
        self._wall_span_in = pair

    @property
    def box_half_in(self):
        """DORMER_CONROLS.md control B (left/right): the blue frame's half-width
        per side `[left, right]`. It CLIPS the roof lines -- drawn only out to
        this width -- so stretching the frame in trims the diagonal roof lines.
        `None` (the default, and a record without the field) means no clip: the
        roof lines run to their full valley."""
        return None if getattr(self, "_box_half_in", None) is None else list(self._box_half_in)

    @box_half_in.setter
    def box_half_in(self, value):
        self._box_half_in = None if value is None else self._normalized_pair(value)

    def set_form(self, form: str):
        """Change the form; a shed drops its right span and overhang to 0,
        a gable given back a right side takes the left span's value."""
        form = form if form in ("gable", "shed") else "gable"
        if form == self.form:
            return
        self.form = form
        if form == "shed":
            self.span_in = self._span_in           # the setter clamps
            self.overhang_in = self._overhang_in
        elif self._span_in[1] < 1.0:
            self.span_in = [self._span_in[0], self._span_in[0]]
        self.rebuild()

    @property
    def p1(self) -> QPointF:
        return QPointF(self._p1)

    @property
    def p2(self) -> QPointF:
        return QPointF(self._p2)

    def set_ridge(self, p1: QPointF, p2: QPointF):
        self._p1, self._p2 = QPointF(p1), QPointF(p2)
        self.rebuild()

    def length(self) -> float:
        return math.hypot(self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y())

    # -- R5b: dormers --------------------------------------------------------
    def is_dormer(self) -> bool:
        host = self.host
        return host is not None and not sip.isdeleted(host)

    def _is_plain_gable(self) -> bool:
        """0486: a plain GABLE roof (not a dormer, not a shed) -- the one that
        carries the dormer-coloured control set: purple gable-WALL knobs, green
        side-eave-overhang knobs, orange gable-end-overhang knobs."""
        return not self.is_dormer() and getattr(self, "form", "gable") != "shed"

    def dormers(self):
        """The dormers standing on THIS roof, live in its scene."""
        sc = self.scene()
        if sc is None:
            return []
        return [it for it in sc.items()
                if isinstance(it, RoofItem) and not sip.isdeleted(it)
                and it.host is self]

    @classmethod
    def parametric_dormer(cls, anchor, rotation, params, host, floor):
        """A PERSISTENT parametric dormer (0445, dormer unification): build a
        RoofItem from a `dormer_geometry` STATE, hosted on `host`, with `anchor`
        the ridge HIGH end on the host roof and `rotation` the ridge bearing.
        The persistent twin of `DormerItem.as_camera_roof` -- the same
        `to_roof_record` math, but the item is kept, edited and saved. Windows
        come from the roof system's own `openings` + the dormer window editor."""
        from floorplanner.parametric import dormer_geometry as _dg
        st = _dg.normalize_state(params)
        depth = max(st["depth_in"], 1.0)
        ux, uy = _dg.ridge_direction(rotation)
        face = (anchor.x() - ux * depth, anchor.y() - uy * depth)
        # to_roof_record composes in the HOST's datum: datum_shift = this level's
        # elevation minus the host's (the as_camera_roof convention). Only the
        # SIGN matters across levels; it is 0 for a same-level dormer.
        shift = float(floor_elevation(floor)) - float(floor_elevation(host.floor))
        rec = _dg.to_roof_record(st, face, rotation, depth, datum_shift=shift)
        (x0, y0), (x1, y1) = rec["ridge"]
        item = cls(QPointF(x0, y0), QPointF(x1, y1),
                   eaves_h_in=rec["eaves_h_in"], ridge_h_in=rec["ridge_h_in"],
                   overhang_in=rec["overhang_in"], gable=rec["gable"],
                   span_in=rec["span_in"], marker_end=rec["marker_end"],
                   host=host, form=rec["form"],
                   end_overhang_in=rec["end_overhang_in"],
                   wall_span_in=rec["wall_span_in"],
                   box_half_in=rec.get("box_half_in"),
                   dormer_params=st,
                   dormer_anchor=anchor, dormer_rotation=rotation)
        item.floor = floor
        return item

    def is_parametric_dormer(self) -> bool:
        """A dormer whose geometry is driven by a stored `dormer_geometry`
        state (0445) rather than by its sketched ridge + grips."""
        return bool(getattr(self, "dormer_params", None)) and self.is_dormer()

    def _apply_dormer_params(self):
        """Re-derive a PARAMETRIC dormer's geometry (0445) from its stored
        state + the live host, mirroring `as_camera_roof`. No-op when the host
        is gone (the dormer is left where it was, like `_derive_back_end`)."""
        host = self.host
        if host is None or sip.isdeleted(host) or not self.dormer_params:
            return
        from floorplanner.parametric import dormer_geometry as _dg
        st = _dg.normalize_state(self.dormer_params)
        depth = max(st["depth_in"], 1.0)
        ux, uy = _dg.ridge_direction(self._dormer_rotation)
        anchor = self._dormer_anchor
        face = (anchor.x() - ux * depth, anchor.y() - uy * depth)
        # host datum: this level's elevation minus the host's (as_camera_roof)
        shift = float(floor_elevation(self.floor)) - float(floor_elevation(host.floor))
        rec = _dg.to_roof_record(st, face, self._dormer_rotation, depth,
                                 datum_shift=shift)
        (x0, y0), (x1, y1) = rec["ridge"]
        self._p1 = QPointF(x0, y0)
        self._p2 = QPointF(x1, y1)
        self.form = rec["form"] if rec["form"] in ("gable", "shed") else "gable"
        self.eaves_h_in = float(rec["eaves_h_in"])
        self.ridge_h_in = float(rec["ridge_h_in"])
        self.span_in = rec["span_in"]
        self.overhang_in = rec["overhang_in"]
        self.end_overhang_in = rec["end_overhang_in"]
        self.wall_span_in = rec["wall_span_in"]
        self.gable = list(rec.get("gable", [True, True]))
        self.marker_end = rec.get("marker_end", 0)
        self.box_half_in = rec.get("box_half_in")

    def _derive_back_end(self):
        """`p2` = where the ridge, run from the face `p1` in its own
        direction, meets the host's plane at `ridge_h_in` (0191-ruling.md
        sec1: derived, still written). Left where it is when the ridge
        cannot meet the host -- the dialog refuses that state before it is
        applied, so it is only ever transient (a drag in progress).

        A SHED dormer derives nothing (0256-report.md): its ridge is its
        high edge, lying ON the host plane parallel to the host's ridge,
        and both its ends are faces -- the sketched `p2` is the second face,
        not a point to find."""
        if getattr(self, "form", "gable") == "shed":
            return
        dx, dy = self._p2.x() - self._p1.x(), self._p2.y() - self._p1.y()
        ln = math.hypot(dx, dy)
        if ln < 1e-9:
            return
        ux, uy = dx / ln, dy / ln
        t = meet_along(self.host, self._p1, Pt(ux, uy), self.ridge_h_in)
        if t is not None:
            t = max(t, 1.0)
            self._p2 = QPointF(self._p1.x() + ux * t, self._p1.y() + uy * t)

    def dormer_stands(self) -> bool:
        """Whether this dormer meets its host and can stand (0191-ruling.md
        sec1). A GABLE dormer's ridge must rise along its own axis to meet
        the host's plane at `ridge_h_in`; a SHED dormer's high edge must lie
        on or just under (`_SHED_EDGE_TOL_IN`) the host at both ends. The
        End-On dialog refuses the same states before `apply` (`dormer_meet_in`);
        the Shift-build path (`view._build_dormer_auto`), which has no dialog
        to refuse in, asks this of the finished item instead. False for a roof
        with no live host."""
        from floorplanner.roofclip import Pt, meet_along, surface_height
        host = self.host
        if host is None or sip.isdeleted(host):
            return False
        if self.form == "shed":
            under = min(surface_height(host, Pt(p.x(), p.y())) - self.ridge_h_in
                        for p in (self.p1, self.p2))
            return under >= -_SHED_EDGE_TOL_IN
        ux, uy, _, _ = self._axis()
        return meet_along(host, Pt(self.p1.x(), self.p1.y()),
                          Pt(ux, uy), self.ridge_h_in) is not None

    def remove_with_dormers(self):
        """Delete this roof and every dormer standing on it (0191-ruling.md
        sec1) -- one gesture. Roof deletion has no undo today (none did
        before R5b either); named in 0192-report.md, not hidden."""
        sc = self.scene()
        if sc is None:
            return
        for d in self.dormers():
            d.remove_dormer_walls()           # P4: its L2 walls go with it
            sc.removeItem(d)
        self.remove_dormer_walls()            # a dormer removed directly
        sc.removeItem(self)

    def toggle_outline(self):
        """Show or hide this roof's footprint outline (the marker menu's
        'Outline') -- an on-demand highlight of the region the roof governs,
        independent of selection and not persisted."""
        self._show_outline = not getattr(self, "_show_outline", False)
        self.update()

    @property
    def uid(self) -> str:
        """The roof's session label (`RF1`), minted on first read; a load
        adopts the file's own id (labels.py)."""
        if getattr(self, "_uid", None) is None:
            from floorplanner import labels as _labels
            self._uid = _labels.mint("RF")
        return self._uid

    def hip_extension(self, end: int, gable=None, span=None, run=None):
        """`(run, overhang)` along the ridge axis, beyond ridge end `end`
        (0 = `p1`, 1 = `p2`), that a HIP end adds to the footprint:
        `(0, 0)` for a gable end. The run is the end's own `hip_run_in`
        when set (0258), else the mean of the two side spans; the overhang
        the mean of the two side overhangs (class docstring). `gable`/
        `span`/`run` override the stored values -- the parameters dialog
        previews an edit before it is applied."""
        flags = self.gable if gable is None else gable
        spans = self._span_in if span is None else span
        runs = self._hip_run_in if run is None else run
        if flags[end]:
            return 0.0, 0.0
        own = runs[end] if runs is not None and end < len(runs) else None
        return (((spans[0] + spans[1]) / 2.0) if own is None else float(own),
                (self._overhang_in[0] + self._overhang_in[1]) / 2.0)

    def _axis(self):
        """(ux, uy, nx, ny): the ridge's unit direction p1->p2 and its
        +90deg-rotated normal (the LEFT side, `span_in[0]`)."""
        dx, dy = self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y()
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln, -dy / ln, dx / ln

    def _clipped_end(self, end):
        """The effective ridge endpoint for `end` (0/1): the CLIP cut point when
        that end is clipped at another roof (0483), else the drawn ridge end. A
        clipped end has NO outward extension -- the cut is a hard gable end."""
        if (self.end_clip[end] and not self.is_dormer()
                and self._clip_at[end] is not None):
            return QPointF(self._clip_at[end])
        return self.p1 if end == 0 else self.p2

    def _extended_ridge(self, gable=None):
        """`(a1, a2)`: the ridge endpoints pushed outward along the axis by
        each end's hip extension (run + overhang), i.e. the ALONG-axis
        extent of the outer eave lines. Equal to `(p1, p2)` for two gable
        ends. 0483: a CLIPPED end starts at its cut point and is NOT pushed
        out (the roof ends hard at the other roof)."""
        ux, uy, _, _ = self._axis()
        q1, q2 = self._clipped_end(0), self._clipped_end(1)
        r1, o1 = self.hip_extension(0, gable)
        r2, o2 = self.hip_extension(1, gable)
        # a GABLE end's rake / face overhang pushes its eaves and end line
        # out along the axis (the plane continues flat, so the ridge holds
        # to the rake); a hip end has its own run + overhang and ignores it.
        flags = self.gable if gable is None else gable
        eo = self._end_overhang_in
        e1 = 0.0 if self._clip_at[0] is not None and self.end_clip[0] else \
            r1 + o1 + (eo[0] if flags[0] else 0.0)
        e2 = 0.0 if self._clip_at[1] is not None and self.end_clip[1] else \
            r2 + o2 + (eo[1] if flags[1] else 0.0)
        return (QPointF(q1.x() - ux * e1, q1.y() - uy * e1),
                QPointF(q2.x() + ux * e2, q2.y() + uy * e2))

    # -- 0483: the per-end CLIP (cut this roof at the first other roof) --------
    def set_end_clip(self, end, on):
        """Turn the clip on/off for one end (0/1) and re-derive + rebuild. The
        cut is computed against the live scene when turned on."""
        self.end_clip[end] = bool(on)
        self._derive_end_clips()
        self.rebuild()
        self.update()

    def clip_meet(self, end):
        """`(cut_point, into_label, merged)` for a clipped end, or None when that
        end is not clipped or meets no other roof. `merged` is True when the cut
        consumes the whole end (the roof buries itself in the other) -- then the
        Windows tab labels the end 'merged to <into_label>' instead of drawing a
        gable; otherwise the end reads as a T and the Windows tab marks the
        other roof's cut as a dashed line (Patrick 2026-12-21)."""
        if not self.end_clip[end] or self._clip_at[end] is None:
            return None
        return (QPointF(self._clip_at[end]), self._clip_into[end],
                bool(self._clip_merged[end]))

    def roof_clip_profile(self, end):
        """What the Windows tab draws for a clipped `end`, derived live from the
        scene (so a dialog previews a toggle before it is applied): a dict with
        `cut`, `into` (the roof's session label), `merged`, and -- for a partial
        cut -- `profile`, the OTHER roof's surface height sampled across this
        gable's width as `(centre_in, height_above_floor)`, the Windows-tab's
        elevation frame (`roof_gable_window_elevation`: centre_in = apex - q for
        a perpendicular offset q along +n). The panel draws it DASHED over the
        gable; a `merged` end draws 'merged to <into>' instead (Patrick
        2026-12-21). None when the end meets no other roof."""
        cut = self._first_roof_cut(end)
        if cut is None:
            return None
        pt, other, t = cut
        merged = t <= 1.0
        out = {"cut": QPointF(pt), "into": other.uid, "merged": merged,
               "profile": []}
        if merged:
            return out
        _, _, nx, ny = self._axis()
        sl, sr = (float(v) for v in self._span_in)
        apex = sl - (sl + sr) / 2.0
        n = 24
        for i in range(n + 1):
            q = -sr + (sl + sr) * i / n
            h = surface_height(other, Pt(pt.x() + nx * q, pt.y() + ny * q))
            out["profile"].append((apex - q, float(h)))
        return out

    def _first_roof_cut(self, end):
        """The cut for a gable `end` (0/1): `(cut_point, other_roof, t)` where the
        ridge, travelling from the OPPOSITE end, FIRST enters another roof's
        footprint; `t` is the along-ridge distance from the opposite end to the
        cut. None when this is a dormer or no other same-floor roof is met. Reads
        the DRAWN ridge + the live scene; stores nothing (so the dialog can
        preview a toggle before it is applied)."""
        from floorplanner.roofclip import Pt, _clip_segment, footprint_polygon
        if self.is_dormer():
            return None
        sc = self.scene()
        others = [it for it in (sc.items() if sc is not None else [])
                  if isinstance(it, RoofItem) and it is not self
                  and not sip.isdeleted(it) and not it.is_dormer()
                  and it.floor == self.floor]
        if not others:
            return None
        ux, uy, _, _ = self._axis()
        L = self.length() or 1.0
        opp = self.p2 if end == 0 else self.p1          # travel FROM here
        tip = self.p1 if end == 0 else self.p2          # toward the clipped end
        sgn = -1.0 if end == 0 else 1.0                 # +u points p1->p2
        far = Pt(tip.x() + ux * sgn * L, tip.y() + uy * sgn * L)   # past the tip
        best = None
        for other in others:
            seg = _clip_segment(footprint_polygon(other),
                                Pt(opp.x(), opp.y()), far)
            if seg is None:
                continue
            enter = seg[0]
            t = (enter.x() - opp.x()) * ux * sgn + (enter.y() - opp.y()) * uy * sgn
            if t < -0.5:
                continue                                # behind the opposite end
            if best is None or t < best[2]:
                best = (QPointF(enter.x(), enter.y()), other, t)
        return best

    def _derive_end_clips(self):
        """For each clipped end, store the cut at the first other roof it runs
        into (`_first_roof_cut`): `_clip_at`/`_clip_into`/`_clip_merged`. An end
        whose toggle is off, or that meets no roof, clears to None. Derived from
        the live scene on an EDIT and stored for self-containment (never on
        load). Plain roofs only (a dormer clips to its host by
        `_derive_back_end`)."""
        self._clip_at = [None, None]
        self._clip_into = [None, None]
        self._clip_merged = [False, False]
        if self.is_dormer() or not any(self.end_clip):
            return
        for end in (0, 1):
            if not self.end_clip[end]:
                continue
            cut = self._first_roof_cut(end)
            if cut is None:
                continue
            pt, other, t = cut
            self._clip_at[end] = pt
            self._clip_into[end] = other.uid
            self._clip_merged[end] = t <= 1.0           # whole end buried

    def _eave_ends(self):
        """(eave1_a, eave1_b, eave2_a, eave2_b): the two eave-line endpoints
        on each side, offset perpendicular to the ridge by that SIDE's own
        span + overhang (R4a: per-side, no longer a single shared reach),
        and pushed past a hip end along the axis (R4b: `hip_extension`)."""
        _, _, nx, ny = self._axis()
        a1, a2 = self._extended_ridge()
        # DORMER_CONROLS.md: the eave reaches wall + overhang (control C + E);
        # `wall_span_in` defaults to `span_in`, so a plain roof is unchanged
        # while a dormer with pulled-in walls truncates its roof at the eave.
        wall = self.wall_span_in
        reach_l = wall[0] + self._overhang_in[0]
        reach_r = wall[1] + self._overhang_in[1]
        return (QPointF(a1.x() + nx * reach_l, a1.y() + ny * reach_l),
               QPointF(a2.x() + nx * reach_l, a2.y() + ny * reach_l),
               QPointF(a1.x() - nx * reach_r, a1.y() - ny * reach_r),
               QPointF(a2.x() - nx * reach_r, a2.y() - ny * reach_r))

    def eaves_start_polygon(self, gable=None, span=None) -> QPolygonF:
        """The footprint at the EAVES-START line (`span_in`, no overhang) --
        the plane `eaves_h_in` applies at, and the rectangle whose covered
        rooms the `room_top` binding reads. A hip end extends it by that
        end's hip RUN (not its overhang). `gable`/`span` override the
        stored values, for a preview."""
        ux, uy, nx, ny = self._axis()
        # 0483: a clipped end starts at its cut (no hip run past it)
        c1, c2 = self._clipped_end(0), self._clipped_end(1)
        r1, _ = self.hip_extension(0, gable, span)
        r2, _ = self.hip_extension(1, gable, span)
        if self.end_clip[0] and self._clip_at[0] is not None:
            r1 = 0.0
        if self.end_clip[1] and self._clip_at[1] is not None:
            r2 = 0.0
        a1 = QPointF(c1.x() - ux * r1, c1.y() - uy * r1)
        a2 = QPointF(c2.x() + ux * r2, c2.y() + uy * r2)
        sl, sr = self._span_in if span is None else span
        return QPolygonF([
            QPointF(a1.x() + nx * sl, a1.y() + ny * sl),
            QPointF(a2.x() + nx * sl, a2.y() + ny * sl),
            QPointF(a2.x() - nx * sr, a2.y() - ny * sr),
            QPointF(a1.x() - nx * sr, a1.y() - ny * sr)])

    def rebuild(self):
        self.prepareGeometryChange()
        if self.is_dormer():
            # 0445: a parametric dormer first lays down its face, heights, spans
            # and overhangs from its state; then -- like a sketched dormer -- its
            # GABLE back end is derived where the ridge dies into the host plane
            # (`_derive_back_end`; a no-op for a shed, whose ends are both faces).
            # 0450: a knob drag SUSPENDS the state-driven re-derivation so the
            # dragged geometry stands; `edit_geometry_then_resync` reads it back
            # into the state afterwards. `_derive_back_end` always runs -- the
            # back end is geometry (where the ridge dies into the host), not state.
            if self.dormer_params and not getattr(self, "_suspend_dormer_params", False):
                self._apply_dormer_params()
            self._derive_back_end()
        e1a, e1b, e2a, e2b = self._eave_ends()
        # 0483: the drawn outline (ridge + gable-end lines) ends at the CLIP cut
        # on a clipped end, matching the already-clipped eaves; editing math
        # still uses the DRAWN self.p1/self.p2.
        q1, q2 = self._clipped_end(0), self._clipped_end(1)
        pad = 4.0
        xs = [q1.x(), q2.x(), e1a.x(), e1b.x(), e2a.x(), e2b.x()]
        ys = [q1.y(), q2.y(), e1a.y(), e1b.y(), e2a.y(), e2b.y()]
        self._bounds = QRectF(min(xs) - pad, min(ys) - pad,
                              max(xs) - min(xs) + 2 * pad,
                              max(ys) - min(ys) + 2 * pad)
        # D85: the ridge alone used to be the only clickable part -- for a
        # ridge picked short (or barely picked at all, span/overhang doing
        # the rest of the visual reach), the DASHED eave/gable lines paint()
        # draws are most of what actually appears on screen, and none of it
        # was selectable. The shape now covers everything paint() draws
        # (ridge heavy, both eave lines, each end's own end line -- a gable
        # line or a hip end's end eave -- and a hip end's two hip lines) so
        # the reported bug -- a roof visible but not selectable -- cannot
        # recur regardless of how thin the ridge is.
        path = QPainterPath()
        path.moveTo(q1)
        path.lineTo(q2)
        path.moveTo(e1a)
        path.lineTo(e1b)
        path.moveTo(e2a)
        path.lineTo(e2b)
        path.moveTo(e1a)
        path.lineTo(e2a)
        path.moveTo(e1b)
        path.lineTo(e2b)
        if not self.gable[0]:
            path.moveTo(e1a)
            path.lineTo(q1)
            path.lineTo(e2a)
        if not self.gable[1]:
            path.moveTo(e1b)
            path.lineTo(q2)
            path.lineTo(e2b)
        self._path = path
        marker = getattr(self, "marker", None)   # absent mid-__init__
        if marker is not None:
            marker.sync_position()
        for g in getattr(self, "grips", ()):
            g.sync_position()
        if getattr(self, "grips", None):      # 0485: a clip toggle hides/shows
            self._refresh_grip_visibility()   # the purple gable-end knob live
        if hasattr(self, "windows"):          # P5 §2: keep the face windows in step
            self.sync_windows()
        if hasattr(self, "_wall_tips"):       # 0456: the dormer-wall hover tips
            self.sync_dormer_wall_tips()
        if hasattr(self, "_bound_walls") and self.scene() is not None:
            self.sync_dormer_walls()          # P4: keep the dormer's L2 walls in step
        # R4d: any change to this roof's true rectangle re-clips the floor
        if self.scene() is not None and hasattr(self, "grips"):
            sync_roof_clips(self.scene(), self.floor)
            # R5b: a host's edit re-derives every dormer standing on it
            # (their back ends and cheeks read the host's plane)
            if not self.is_dormer():
                for d in self.dormers():
                    d.rebuild()

    def apply_clip(self, clip):
        """Take a `RoofClip` from `sync_roof_clips`: what to paint and hit
        while NOT selected. Repaints; never touches the true geometry."""
        self._clip_region = clip.region
        # roofclip.py is Qt-free (R4e): its points come back as plain
        # `Pt`s -- QPointF from here on, since these get drawn
        self._seams = [(QPointF(p.x(), p.y()), QPointF(q.x(), q.y()))
                       for p, q in clip.seams]
        self._clip_ext = tuple(getattr(clip, "ext", (0.0, 0.0)))
        self.clip_warnings = list(clip.warnings)
        self.update()

    def is_clipped(self) -> bool:
        """True while the drawn/hit roof is less than its true rectangle:
        a clip exists and the roof is not selected (0164-ruling.md sec2:
        selected = unclipped)."""
        return self._clip_region is not None and not self.isSelected()

    def seams(self):
        """The seam segments (solid edges) this roof draws -- `[]` while
        selected, since the whole rectangle shows then."""
        return [] if self.isSelected() else list(self._seams)

    def _refresh_grip_visibility(self, selected=None):
        """Show/hide this roof's grips for the current selection and state. A
        DORMER shows its own A-G controls (the dormer kinds plus the ridge, G)
        and NOT the universal eave/end grips -- those duplicated the frame and
        walls as extra blue knobs. 0486: a plain GABLE roof shows the
        dormer-coloured set Patrick asked for -- the ridge, the two PURPLE
        gable-end (face) knobs, the two GREEN side-eave-overhang knobs (the
        dormer soffit grips reused) and the two ORANGE gable-end-overhang knobs
        -- and NOT the blue eave/span knobs (the knee-wall analog he does not
        want). A plain SHED keeps the universal five. 0485: a plain roof's
        purple gable-end knob (`end_0`/`end_1`) is hidden on a CLIPPED end --
        that end's position is fixed by the cut, so only an UNCLIPPED end
        carries the control. Called on selection and from `rebuild`, so a clip
        toggle updates the knobs live."""
        if selected is None:
            selected = self.isSelected()
        dormer = self.is_dormer()
        gable = self._is_plain_gable()
        # the plain-gable purple (wall) and orange (eave-overhang) knobs are
        # per-END: shown on a GABLE end that is not clipped (a hip end has no
        # gable wall; a clipped end's position is the cut, 0485).
        per_end = {"end_0": 0, "end_1": 1, "end_oh_0": 0, "end_oh_1": 1}
        for g in getattr(self, "grips", ()):
            if dormer:
                vis = g.kind in RoofGripItem.DORMER_KINDS or g.kind == "ridge"
            elif gable:
                vis = g.kind in RoofGripItem.PLAIN_GABLE_KINDS
                e = per_end.get(g.kind)
                if e is not None and (self.end_clip[e] or not self.gable[e]):
                    vis = False
            else:                                   # a plain shed: the old five
                vis = g.kind in RoofGripItem.KINDS
                if g.kind in ("end_0", "end_1") and self.end_clip[
                        0 if g.kind == "end_0" else 1]:
                    vis = False
            g.setVisible(bool(selected) and vis)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            # the grips exist only for a selected roof. A DORMER shows its own
            # A-G controls (the dormer kinds plus the ridge, which is G) and
            # NOT the universal eave/end grips -- those duplicated the frame
            # and walls as extra blue knobs; a plain roof shows the universal
            # five and none of the dormer controls.
            self._refresh_grip_visibility(bool(value))
            # 0456: the dormer-wall hover tips show only while selected (as the
            # colours do) -- toggle them with the selection
            if hasattr(self, "_wall_tips"):
                self.sync_dormer_wall_tips()
            # R4d: selected = unclipped; deselect re-clips (the region is
            # still current -- nothing moved -- so a repaint is the re-clip)
            self.update()
        elif change == QGraphicsItem.GraphicsItemChange.ItemSceneHasChanged:
            # entering a scene: clip against what is there; leaving one:
            # the others must un-clip against this roof (see removal below)
            if value is not None and hasattr(self, "grips"):
                sync_roof_clips(value, self.floor)
        elif change == QGraphicsItem.GraphicsItemChange.ItemSceneChange:
            old = self.scene()
            if value is None and old is not None and hasattr(self, "grips"):
                sync_roof_clips(old, self.floor, exclude=self)
        return super().itemChange(change, value)

    # -- R4c: direct manipulation (0154-ruling.md sec3, the five grips) -----
    # Every drag lands ON the grid, never moves by it (0070-ruling.md sec3's
    # class): the quantity snapped is the ABSOLUTE coordinate of the line
    # being dragged, measured along the ridge's own axis or normal from the
    # scene origin -- for an axis-aligned ridge that is literally the line's
    # x or y landing on `wall_snap_in`; for a 45deg wing it is the same rule
    # in the roof's own frame (a rotated grid of the same pitch, anchored at
    # the origin), the only sense in which a diagonal line can be "on" a
    # square grid. A displacement snap would carry any existing offset
    # forever -- exactly the wall-drag fault 0070-ruling.md measured -- so nothing
    # here snaps a delta.

    def drag_eave(self, side: int, scene_pt: QPointF):
        """Eave-edge grip: move that side's OUTER eave line to (the snapped)
        `scene_pt`; the overhang rides along, so `span_in[side]` is what
        changes. The line cannot cross the ridge: the span stays >= 1in."""
        _, _, nx, ny = self._axis()
        origin_n = self.p1.x() * nx + self.p1.y() * ny
        cursor_n = scene_pt.x() * nx + scene_pt.y() * ny
        perp = wall_snap_len(cursor_n) - origin_n
        reach = perp if side == 0 else -perp
        if side == 1 and self.form == "shed":
            return                              # no right plane to drag
        spans = list(self._span_in)
        spans[side] = max(1.0, reach - self._overhang_in[side])
        self.span_in = spans
        self.rebuild()

    # -- the dormer controls (the six grips of the Build-Dormer picture) -----
    # `drag_eave` above moves a side's OUTER eave and lets the span change;
    # these move each of the dormer's own lines independently: the WALL (the
    # span line), the SOFFIT (the per-side eave = overhang), the SETBACK (the
    # face along the ridge) and the FACE eave (the per-end overhang, `end0`).
    def _perp_of(self, scene_pt: QPointF) -> float:
        """(Snapped) perpendicular distance of `scene_pt` from the ridge, in
        the +left normal's sense -- the quantity every side grip lands on."""
        _, _, nx, ny = self._axis()
        origin_n = self.p1.x() * nx + self.p1.y() * ny
        return wall_snap_len(scene_pt.x() * nx + scene_pt.y() * ny) - origin_n

    def _drag_shed_width(self, scene_pt: QPointF):
        """SHED cheek/frame drag: the two cheeks are the ENDS of the high edge
        (`p1..p2` along `u`), so a side grip sets the WIDTH. The box model is
        symmetric, so both ends move about the seam centre to the (snapped)
        half-width at the cursor -- the seam and the face centre hold."""
        ux, uy, _, _ = self._axis()
        cx = (self.p1.x() + self.p2.x()) / 2.0
        cy = (self.p1.y() + self.p2.y()) / 2.0
        cu = cx * ux + cy * uy
        half = max(1.0, abs(wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy) - cu))
        self.set_ridge(QPointF(cx - ux * half, cy - uy * half),
                       QPointF(cx + ux * half, cy + uy * half))

    def drag_wall(self, side: int, scene_pt: QPointF):
        """Control C -- the side WALL grip: move this side's vertical wall to
        the cursor. The wall is `wall_span_in`, decoupled from `span_in` (the
        roof's eaves line and its pitch): the roof is untouched, so the PITCH
        does not change (DORMER_CONROLS.md: the only way to change the pitch is
        the dialog). Wall stays >= 1in off the ridge."""
        if self.form == "shed":
            self._drag_shed_width(scene_pt)      # a shed cheek sets the WIDTH
            return
        reach = self._perp_of(scene_pt)
        reach = reach if side == 0 else -reach
        if self._is_plain_gable():
            reach = self._snap_wall_span(reach, side)   # 0489: anchor to the wall
        walls = self.wall_span_in
        walls[side] = max(1.0, reach)
        dv = self._face_valley_perp(side)        # the roof line is the limit
        if dv is not None:
            walls[side] = min(walls[side], dv)
        self.wall_span_in = walls
        self.rebuild()

    def _eave_reach(self, side):
        """Control E's result: the EAVE reach from the ridge on a side -- the
        wall (C) plus its overhang. The dormer roof reaches this far; its side
        eave (green) is drawn here."""
        return self.wall_span_in[side] + self._overhang_in[side]

    def drag_soffit(self, side: int, scene_pt: QPointF):
        """Control E -- the side EAVE grip: the eave OVERHANG beyond this side's
        WALL (C). The eave sits at wall + overhang; dragged in to the wall the
        overhang is 0, dragged out it extends to the roof line (the valley)."""
        if self.form == "shed":
            # a shed's side eaves project PAST the end cheeks, along the width
            # (`u`); the cheek on side 0 is `p1`, side 1 is `p2`, and the
            # overhang is the gap from that end out to the cursor
            ux, uy, _, _ = self._axis()
            cu = ((self.p1.x() + self.p2.x()) / 2.0) * ux \
                + ((self.p1.y() + self.p2.y()) / 2.0) * uy
            end = self.p1 if side == 0 else self.p2
            end_u = end.x() * ux + end.y() * uy
            out = -1.0 if end_u < cu else 1.0
            cursor_u = wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy)
            eos = list(self._end_overhang_in)
            eos[side] = max(0.0, (cursor_u - end_u) * out)
            self.end_overhang_in = eos
            self.rebuild()
            return
        reach = self._perp_of(scene_pt)
        reach = reach if side == 0 else -reach
        wall = self.wall_span_in[side]
        dv = self._face_valley_perp(side)        # the eave stops at the roof line
        hi = dv if dv is not None else max(reach, wall)
        ohs = list(self._overhang_in)
        ohs[side] = max(0.0, min(hi, reach) - wall)
        self.overhang_in = ohs
        self.rebuild()

    def drag_setback(self, scene_pt: QPointF):
        """Control D -- the gable FACE grip: slide the face (`p1`) along the
        ridge to the cursor; the back end re-derives (a dormer). The grip sits
        ON the face wall, so the cursor is read directly. The face stays at
        least `MIN_RIDGE_LEN_IN` off the back."""
        if self.form == "shed":
            # a shed's FACE is the low front edge, out along `+n` from the seam
            # by the DEPTH -- dragging it sets the depth (the seam stays put)
            depth = max(1.0, self._perp_of(scene_pt))
            self.span_in = [depth, 0.0]
            self.wall_span_in = [depth, 0.0]
            self.rebuild()
            return
        ux, uy, _, _ = self._axis()
        target = wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy)
        back_u = self.p2.x() * ux + self.p2.y() * uy
        target = min(target, back_u - MIN_RIDGE_LEN_IN)
        delta = target - (self.p1.x() * ux + self.p1.y() * uy)
        self.set_ridge(QPointF(self.p1.x() + ux * delta, self.p1.y() + uy * delta),
                       self.p2)

    def drag_face_eave(self, scene_pt: QPointF):
        """Face-EAVE grip: set the FACE overhang (`end_overhang_in[0]`) -- how
        far the eave projects down-slope past the face. The grip rides on the
        eave line; dragged up past the face it clamps to 0 (it cannot pass the
        face, the picture's rule)."""
        if self.form == "shed":
            # a shed's face overhang is `overhang_in[0]` (not `end_overhang_in`,
            # which carries the two SIDE overhangs); it projects `+n` past the
            # face, so it is the cursor's reach beyond the depth
            oh = list(self._overhang_in)
            oh[0] = max(0.0, self._perp_of(scene_pt) - self._span_in[0])
            self.overhang_in = oh
            self.rebuild()
            return
        ux, uy, _, _ = self._axis()
        cursor_u = wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy)
        face_u = self.p1.x() * ux + self.p1.y() * uy
        eos = list(self._end_overhang_in)
        eos[0] = max(0.0, face_u - cursor_u)
        self.end_overhang_in = eos
        self.rebuild()

    def drag_end_overhang(self, end: int, scene_pt: QPointF):
        """0486: a plain gable roof's gable-END (rake) eave overhang (orange).
        Set `end_overhang_in[end]` from how far the cursor projects, along the
        ridge axis, PAST that end -- how far the roof overhangs the gable wall.
        End 0 (`p1`) overhangs in the -u sense, end 1 (`p2`) in +u. This is the
        two-ended twin of `drag_face_eave` (the dormer's single face overhang),
        kept separate so the dormer's clamp rules are untouched."""
        ux, uy, _, _ = self._axis()
        cursor_u = wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy)
        end_pt = self.p1 if end == 0 else self.p2
        end_u = end_pt.x() * ux + end_pt.y() * uy
        sign = -1.0 if end == 0 else 1.0
        eos = list(self._end_overhang_in)
        eos[end] = max(0.0, (cursor_u - end_u) * sign)
        self.end_overhang_in = eos
        self.rebuild()

    def drag_gable_end(self, end: int, scene_pt: QPointF):
        """0486: a plain gable roof's PURPLE gable-WALL grip. Move that ridge
        endpoint (the gable WALL itself) along the ridge to the cursor; the
        gable-end overhang (`end_overhang_in`) rides along, so the orange eave
        knob keeps its distance and the wall can never pass its own eave. The
        ridge keeps at least `MIN_RIDGE_LEN_IN`. Unlike `drag_end` (which lands
        the EAVE line and lets the wall follow inboard, and which a shed still
        uses), this moves the WALL directly -- wall and eave are two separate
        plain-gable controls."""
        ux, uy, nx, ny = self._axis()
        target = wall_snap_len(scene_pt.x() * ux + scene_pt.y() * uy)
        target = self._snap_gable_end_u(target, ux, uy, nx, ny)
        p1u = self.p1.x() * ux + self.p1.y() * uy
        p2u = self.p2.x() * ux + self.p2.y() * uy
        if end == 0:
            target = min(target, p2u - MIN_RIDGE_LEN_IN)
            d = target - p1u
            self.set_ridge(QPointF(self.p1.x() + ux * d, self.p1.y() + uy * d),
                           self.p2)
        else:
            target = max(target, p1u + MIN_RIDGE_LEN_IN)
            d = target - p2u
            self.set_ridge(self.p1,
                           QPointF(self.p2.x() + ux * d, self.p2.y() + uy * d))

    def _snap_gable_end_u(self, target, ux, uy, nx, ny):
        """0488: SNAP a dragged gable end's along-ridge position `target` onto a
        same-floor house WALL that runs ACROSS the ridge (along the normal) under
        the gable's span -- so the purple gable wall clicks onto the wall it
        overlaps, then reads violet at that wall's width (`_wall_line_backing`,
        `paint`). The nearest such wall within its half-thickness + 6in wins; no
        wall in range leaves `target` untouched (the usual grid snap stands).
        An auto-synced `dormer` wall and a wall on another floor do not pull."""
        sc = self.scene()
        if sc is None:
            return target
        sl, sr = self._span_in[0], self._span_in[1]
        best, best_d = target, None
        for w in sc.items():
            if (not isinstance(w, WallItem) or w.floor != self.floor
                    or getattr(w, "wall_type", None) == "dormer"):
                continue
            dx, dy = w.p2.x() - w.p1.x(), w.p2.y() - w.p1.y()
            ln = math.hypot(dx, dy)
            if ln < 1e-6 or abs((dx * ux + dy * uy) / ln) > 0.26:
                continue                        # not within ~15deg of the normal
            mx, my = (w.p1.x() + w.p2.x()) / 2.0, (w.p1.y() + w.p2.y()) / 2.0
            wu = mx * ux + my * uy
            wn = mx * nx + my * ny
            if not (-sr - 6.0 <= wn <= sl + 6.0):
                continue                        # not under this gable's span
            tol = float(getattr(w, "thickness_in", EXTERIOR_T)) / 2.0 + 6.0
            d = abs(wu - target)
            if d <= tol and (best_d is None or d < best_d):
                best, best_d = wu, d
        return best

    def _snap_wall_span(self, reach, side):
        """0489: SNAP a plain gable's dragged EAVE-side wall offset `reach` (a
        positive distance from the ridge) onto a same-floor house WALL that runs
        PARALLEL to the ridge under the roof's length -- so the yellow wall knob
        clicks onto the long wall it sits on and the wall reads violet
        (`_wall_line_backing`, `paint`). Nearest within its half-thickness + 6in
        wins; none in range leaves `reach` untouched (the grid snap stands). A
        plain roof never mints walls (Patrick 2026-12-22): teal just means not
        yet on a wall. Auto `dormer` walls and other floors do not pull."""
        sc = self.scene()
        if sc is None:
            return reach
        ux, uy, nx, ny = self._axis()
        sign = 1.0 if side == 0 else -1.0
        target = reach * sign                       # this wall's SIGNED n-offset
        o_n = self.p1.x() * nx + self.p1.y() * ny   # the ridge's own n (origin)
        u0 = self.p1.x() * ux + self.p1.y() * uy
        u1 = self.p2.x() * ux + self.p2.y() * uy
        ulo, uhi = (u0, u1) if u0 <= u1 else (u1, u0)
        best, best_d = reach, None
        for w in sc.items():
            if (not isinstance(w, WallItem) or w.floor != self.floor
                    or getattr(w, "wall_type", None) == "dormer"):
                continue
            dx, dy = w.p2.x() - w.p1.x(), w.p2.y() - w.p1.y()
            ln = math.hypot(dx, dy)
            if ln < 1e-6 or abs((dx * nx + dy * ny) / ln) > 0.26:
                continue                            # not within ~15deg of the ridge
            mx, my = (w.p1.x() + w.p2.x()) / 2.0, (w.p1.y() + w.p2.y()) / 2.0
            wu = mx * ux + my * uy
            if not (ulo - 6.0 <= wu <= uhi + 6.0):
                continue                            # not under the roof's length
            wn = (mx * nx + my * ny) - o_n          # the wall's signed n-offset
            tol = float(getattr(w, "thickness_in", EXTERIOR_T)) / 2.0 + 6.0
            d = abs(wn - target)
            if d <= tol and (best_d is None or d < best_d):
                best, best_d = abs(wn), d
        return best

    def _plain_gable_wall_lines(self):
        """0489: the plan lines of a plain gable roof's bearing WALLS, at the
        WALL line (`wall_span_in`): the two long EAVE-side walls (parallel to the
        ridge, end to end) and the gable-end walls (across the ridge, on each
        UNCLIPPED gable end). `paint` colours each violet where a house wall
        stands under it (`_wall_line_backing`) and teal where it floats; the
        yellow wall knobs snap the eave sides onto those walls, the purple
        gable-end knobs snap the ends."""
        _, _, nx, ny = self._axis()
        wsl, wsr = self.wall_span_in
        e0, e1 = self._clipped_end(0), self._clipped_end(1)
        lL = (QPointF(e0.x() + nx * wsl, e0.y() + ny * wsl),
              QPointF(e1.x() + nx * wsl, e1.y() + ny * wsl))   # +n eave wall
        rL = (QPointF(e0.x() - nx * wsr, e0.y() - ny * wsr),
              QPointF(e1.x() - nx * wsr, e1.y() - ny * wsr))   # -n eave wall
        lines = [lL, rL]
        for e, pair in ((0, (lL[0], rL[0])), (1, (lL[1], rL[1]))):
            if not self.end_clip[e] and self.gable[e]:
                lines.append(pair)                             # the gable-end wall
        return lines

    def drag_end(self, end: int, scene_pt: QPointF):
        """Gable-end grip: move that ridge endpoint ALONG the ridge axis so
        the end line (gable line, or a hip end's outer eave) lands where the
        cursor projects; direction is preserved -- the roof stays the same
        rectangle, longer or shorter. A hip end's extension rides along.
        The ridge keeps at least `MIN_RIDGE_LEN_IN`. The grip itself sits
        `GRIP_END_OFFSET_IN` outside the line (`RoofGripItem`), so the
        cursor is read that much inward -- the LINE lands on the grid."""
        ux, uy, _, _ = self._axis()
        origin_u = self.p1.x() * ux + self.p1.y() * uy
        cursor_u = scene_pt.x() * ux + scene_pt.y() * uy
        cursor_u += GRIP_END_OFFSET_IN if end == 0 else -GRIP_END_OFFSET_IN
        landed = wall_snap_len(cursor_u) - origin_u        # along, from p1
        if end == 1 and self.is_dormer() and self.form != "shed":
            # (a SHED dormer's second end is its second face, not a derived
            # point -- 0256-report.md; it is dragged like any roof end below)
            # R5b, Patrick's look at the first dormer (2026-09-24: "a missing
            # control knob on the ridge of the dormer where it meets the
            # roof"): the back end is derived from the ridge height, so its
            # grip sets the RIDGE HEIGHT -- the dragged point (on the grid
            # along the ridge) is where the ridge is to meet the host, and
            # the ridge height becomes the host's surface there; the
            # rebuild then derives the back end onto that very point --
            # ON THE RISING SIDE ONLY (0195-ruling.md sec2): past the host's
            # crest, or its footprint, a height read there is one the host
            # already reached nearer the face, and the derivation would fold
            # the end back short of the cursor. So the drag is clamped to
            # `rising_reach`: the grip tracks the cursor everywhere it can
            # go and stops dead where it cannot.
            #
            # 0277 (his garage, wiscaway2026-10-13R1): MEASURED FROM WHERE
            # THE RIDGE ENTERS THE HOST, not from the face. A dormer whose
            # face stands past the host's eave line (a garage gable
            # projecting 48in beyond the main roof) had its reach read from
            # a point outside the host's footprint -- 0.0, every move
            # refused, the knob dead and silent -- while its ridge met the
            # host's slope perfectly well a few feet further in.
            u = Pt(ux, uy)
            t0 = entry_along(self.host, Pt(self.p1.x(), self.p1.y()), u)
            if t0 is None:
                self._refuse_drag("this roof's ridge never crosses its host roof")
                return
            if t0 > 0.0:
                t0 += 1e-3                     # just inside, where heights are the host's
            reach = t0 + rising_reach(
                self.host, Pt(self.p1.x() + ux * t0, self.p1.y() + uy * t0), u)
            if reach < max(MIN_RIDGE_LEN_IN, t0 + 1e-3):
                self._refuse_drag("the host roof does not rise along this ridge")
                return                          # nowhere to rise to: refused
            a = min(max(MIN_RIDGE_LEN_IN, t0, landed), reach)
            pt = QPointF(self.p1.x() + ux * a, self.p1.y() + uy * a)
            h = surface_height(self.host, Pt(pt.x(), pt.y()))
            if h > self.eaves_h_in + 1.0:
                self.ridge_h_in = float(h)
                self.rebuild()
            return
        L = self.length()
        run, oh = self.hip_extension(end)
        ext = run + oh
        if end == 0:
            a_end = min(landed + ext, L - MIN_RIDGE_LEN_IN)
            self.set_ridge(QPointF(self.p1.x() + ux * a_end,
                                   self.p1.y() + uy * a_end), self.p2)
        else:
            a_end = max(landed - ext, MIN_RIDGE_LEN_IN)
            self.set_ridge(self.p1, QPointF(self.p1.x() + ux * a_end,
                                            self.p1.y() + uy * a_end))

    def _refuse_drag(self, why: str):
        """0277: a grip that cannot follow the cursor says so, in the status
        bar, instead of doing nothing silently."""
        sc = self.scene()
        views = sc.views() if sc is not None else []
        win = getattr(views[0], "win", None) if views else None
        if win is not None:
            win.status(f"Roof grip: {why}.")

    def drag_ridge(self, scene_pt: QPointF):
        """Ridge grip: slide the ridge LATERALLY between fixed eave edges
        (0140-ruling.md sec4's deferral, due here) -- both eaves-start lines
        stay exactly where they are, the two spans rebalance, and the ridge
        lands on the grid. Clamped so neither span drops under 1in."""
        _, _, nx, ny = self._axis()
        origin_n = self.p1.x() * nx + self.p1.y() * ny
        cursor_n = scene_pt.x() * nx + scene_pt.y() * ny
        d = wall_snap_len(cursor_n) - origin_n
        span_l, span_r = self._span_in
        if self.form == "shed":
            # 0256-report.md (his report: "every mouse move shrinks the
            # vertical limits of the dormer"): a shed has no right plane, so
            # the gable clamp `1.0 - span_r` with span_r = 0 forced d >= 1
            # and every move walked the ridge an inch toward the eave. A
            # shed's ridge is its HIGH EDGE: the drag moves that edge, the
            # eave line stays, the one span follows (never under 1in).
            d = min(span_l - 1.0, d)
            if abs(d) < 1e-9:
                return
            p1 = QPointF(self.p1.x() + nx * d, self.p1.y() + ny * d)
            p2 = QPointF(self.p2.x() + nx * d, self.p2.y() + ny * d)
            if self.is_dormer():
                # a shed DORMER's high edge lies ON the host: the edge keeps
                # to the host's surface where it lands (the End-On dialog's
                # standing rule), refused where the host there is not above
                # the face
                h = min(surface_height(self.host, Pt(p.x(), p.y())) for p in (p1, p2))
                if h <= self.eaves_h_in + 1.0:
                    return
                self.ridge_h_in = float(h)
            self.span_in = [span_l - d, 0.0]
            self.set_ridge(p1, p2)
            return
        if self.is_dormer():
            # DORMER_CONROLS.md controls A/G: move the ridge laterally HOLDING
            # the pitch. span_in (the eaves line, and so the roof-line angle)
            # is unchanged -- the roof translates with the ridge; the walls (C)
            # stay where they are, so `wall_span_in` shifts the opposite way
            # and the walls run up to the new roof-line intersections. Clamped
            # so neither wall drops under 1in off the new ridge.
            walls = self.wall_span_in
            d = max(-(walls[1] - 1.0), min(walls[0] - 1.0, d))
            if abs(d) < 1e-9:
                return
            self.wall_span_in = [walls[0] - d, walls[1] + d]
            self.set_ridge(QPointF(self.p1.x() + nx * d, self.p1.y() + ny * d),
                           QPointF(self.p2.x() + nx * d, self.p2.y() + ny * d))
            return
        d = max(1.0 - span_r, min(span_l - 1.0, d))
        self.span_in = [span_l - d, span_r + d]
        self.set_ridge(QPointF(self.p1.x() + nx * d, self.p1.y() + ny * d),
                       QPointF(self.p2.x() + nx * d, self.p2.y() + ny * d))

    def drag_box_top(self, scene_pt: QPointF):
        """DORMER_CONROLS.md control B (top): move the APEX up or down the host
        slope, HOLDING the pitch -- the whole dormer roof grows or shrinks with
        the ridge, the roof lines keep their angle. Reuses the back-end meet
        logic to set the ridge height from the host, then raises the eaves with
        it so the pitch (and the roof-line angle) is unchanged."""
        if self.form == "shed":
            # a shed's frame top grows the DEPTH (the box runs seam->face along
            # `+n`); `drag_end(1)` would walk the WIDTH instead. Hold the pitch:
            # the low face eaves follow the depth off the fixed seam height.
            depth = max(1.0, self._perp_of(scene_pt))
            if self.ridge_h_in > self.eaves_h_in and self._span_in[0] > _CLIP_EPS_IN:
                pitch = (self.ridge_h_in - self.eaves_h_in) / self._span_in[0]
                self.eaves_h_in = self.ridge_h_in - pitch * depth
            self.span_in = [depth, 0.0]
            self.wall_span_in = [depth, 0.0]
            self.rebuild()
            return
        if self._span_in[0] <= _CLIP_EPS_IN or self.ridge_h_in <= self.eaves_h_in:
            return
        pitch = (self.ridge_h_in - self.eaves_h_in) / self._span_in[0]
        self.drag_end(1, scene_pt)               # sets ridge_h from the host meet
        self.eaves_h_in = self.ridge_h_in - pitch * self._span_in[0]
        self.rebuild()

    def boundingRect(self) -> QRectF:
        # 0279: the ridge callout is painted beside the ridge's middle at a
        # fixed pixel size; on a short roof it reached past `_bounds`
        from floorplanner.annotations import callout_rect, callout_text, callouts_shown, view_lod
        if (callouts_shown() and floor_display_mode(self.floor) == "active"
                and callout_text(self)):
            lod = view_lod(self)
            m = QPointF((self.p1.x() + self.p2.x()) / 2.0, (self.p1.y() + self.p2.y()) / 2.0)
            return self._bounds.united(callout_rect(
                lod, QPointF(m.x() + 4.0 / lod, m.y() - 4.0 / lod), callout_text(self)))
        return self._bounds

    def selection_outline(self) -> QPolygonF:
        """The tight, ridge-oriented rectangle the selection is drawn as:
        the four outer eave corners (`_eave_ends`, so a hip end's
        extension is inside it too). Axis-aligned only when the ridge is."""
        e1a, e1b, e2a, e2b = self._eave_ends()
        return QPolygonF([e1a, e1b, e2b, e2a])

    def _dormer_wall_lines(self):
        """A DORMER's three standing walls in plan (`[(a, b), ...]`): the face
        wall across the span at the face, and the two cheek walls running up
        the slope from the face to where each meets the host (the host surface
        rising to the dormer's own eaves height, `meet_along`). Drawn solid
        black (the outside-wall format). `[]` for a roof with no host.
        Memoised on this roof's and its host's geometry (paint reads it)."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return []
        key = (self.geometry_key(), host.geometry_key(), tuple(self.wall_span_in))
        memo = getattr(self, "_wall_memo", None)
        if memo is not None and memo[0] == key:
            return memo[1]
        from floorplanner.roofclip import Pt, meet_along, surface_height
        ux, uy, nx, ny = self._axis()
        p1, p2 = self.p1, self.p2
        if self.form == "shed":
            # A SHED dormer is ONE plane whose "ridge" (p1->p2) is its HIGH BACK
            # edge running ACROSS the width; the plane falls over the depth
            # (`span_in[0]`, the +normal side) to the low FACE eave. Its three
            # standing walls are the FACE across the full width at that eave, and
            # a SIDE cheek at each width end running back from the face to the
            # high edge (which lies ON the host, so no wall closes the back). The
            # gable encoding below -- a face across the width at `p1`, cheeks up
            # the depth -- is rotated 90 deg for a shed: it left an L (one cheek,
            # no right end) and the parametric re-derive then SNAPPED the lone
            # cheek onto the front eave (Patrick, 2026-12-20, Wiscaway_Rev6 shed
            # dormer). Build the shed's own three walls so the plan matches 3D
            # (`fp3d._dormer_cheeks` side 0 is this face; the ends are its cheeks).
            depth = self.span_in[0]
            fa = QPointF(p1.x() + nx * depth, p1.y() + ny * depth)
            fb = QPointF(p2.x() + nx * depth, p2.y() + ny * depth)
            out = [(fa, fb),                       # the face, across the width
                   (QPointF(p1), fa),              # cheek at the p1 end
                   (QPointF(p2), fb)]              # cheek at the p2 end
            out = [(a, b) for a, b in out
                   if math.hypot(b.x() - a.x(), b.y() - a.y()) > _CLIP_EPS_IN]
            self._wall_memo = (key, out)
            return out
        # control C: the black side walls stand at `wall_span_in`; each runs up
        # the slope from the face and is TRUNCATED where the roof line crosses
        # it (the valley at this wall's perp) -- past there the dormer roof has
        # met the host and there is no wall. The face wall closes the front.
        s0, s1 = self.wall_span_in
        left = QPointF(p1.x() + nx * s0, p1.y() + ny * s0) if s0 > _CLIP_EPS_IN else None
        right = QPointF(p1.x() - nx * s1, p1.y() - ny * s1) if s1 > _CLIP_EPS_IN else None
        out = []
        if left is not None and right is not None:
            out.append((left, right))              # the face wall, wall to wall
        elif left is not None:
            out.append((QPointF(p1), left))        # a shed: ridge to its one side
        for side, start in ((0, left), (1, right)):
            if start is None:
                continue
            sign = 1.0 if side == 0 else -1.0
            dv = self._face_valley_perp(side)
            if dv is not None and dv > _CLIP_EPS_IN and self.wall_span_in[side] < dv:
                # the valley at this wall's perp -- where the roof line crosses
                # the wall and the wall ends
                corner = QPointF(p1.x() + sign * nx * dv, p1.y() + sign * ny * dv)
                f = self.wall_span_in[side] / dv
                out.append((start, QPointF(p2.x() + (corner.x() - p2.x()) * f,
                                           p2.y() + (corner.y() - p2.y()) * f)))
            else:
                t = meet_along(host, Pt(start.x(), start.y()), Pt(ux, uy),
                               self.eaves_h_in)
                if t is None or t <= 0.0:
                    # the host never rises THROUGH the dormer's eaves line along
                    # this wall (0452). Two opposite cases both give None: the
                    # host stays BELOW the eaves (a dormer standing proud -- the
                    # cheek runs the full depth), or it stays ABOVE (the dormer's
                    # eave is SUNK below the host roof, which covers the side, so
                    # there is NO cheek wall -- the empty-triangle south dormer on
                    # Patrick's wiscaway plan: eave 100.46 under a host roof of
                    # 114.67+). Tell them apart by the host at the face corner.
                    # 3D's `_dormer_cheeks` already skips the sunk case (its
                    # `ha >= top_z` guard); this brings the plan line into step.
                    if surface_height(host, Pt(start.x(), start.y())) \
                            > self.eaves_h_in + _CLIP_EPS_IN:
                        continue                 # sunk under the host: no cheek
                    t = self.length()
                out.append((start, QPointF(start.x() + ux * t, start.y() + uy * t)))
        self._wall_memo = (key, out)
        return out

    def _wall_line_backing(self, a, b):
        """0454/0488: the house `WallItem` a plan line `(a, b)` STANDS ON -- both
        ends within its half-thickness (plus a small tolerance) of its centreline,
        on the SAME floor -- or `None`. Mirrors `fp3d._on_a_wall`. A wall a storey
        below, under the plan footprint, does not count (floor-aware). A wall of
        type `dormer` is one a dormer AUTO-synced itself (`sync_dormer_walls`), NOT
        hand-drawn, so it is skipped -- otherwise every dormer with synced walls
        would read as backed. Drives the manual(violet)/auto(teal) colouring of a
        selected dormer's or plain roof's gable walls, and gives the backing wall's
        thickness so a backed gable face draws at its width (0488)."""
        sc = self.scene()
        if sc is None:
            return None
        from floorplanner.roofclip import Pt, _dist_to_segment
        pa, pb = Pt(a.x(), a.y()), Pt(b.x(), b.y())
        for w in sc.items():
            if (not isinstance(w, WallItem) or w.floor != self.floor
                    or getattr(w, "wall_type", None) == "dormer"):
                continue
            tol = float(getattr(w, "thickness_in", EXTERIOR_T)) / 2.0 + 3.0
            p, q = Pt(w.p1.x(), w.p1.y()), Pt(w.p2.x(), w.p2.y())
            if (_dist_to_segment(pa, p, q) <= tol
                    and _dist_to_segment(pb, p, q) <= tol):
                return w
        return None

    def _dormer_wall_is_manual(self, a, b):
        """0454: is this dormer wall line (plan `(a, b)`) backed by a house wall
        the user DREW on this dormer's floor -- so the dormer YIELDS to it and it
        can carry openings -- rather than one the dormer mints itself? Drives the
        auto (teal) vs manual (violet) colouring of a SELECTED dormer's walls."""
        return self._wall_line_backing(a, b) is not None

    def _wall_line_aligned(self, a, b):
        """0489: the house `WallItem` a PLAIN ROOF's bearing-wall line `(a, b)`
        sits on -- parallel to it (within ~15deg), within the wall's half-thickness
        + 3in PERPENDICULAR, and OVERLAPPING it along its length -- or `None`.

        Unlike `_wall_line_backing` (both ends inside ONE wall, for a dormer's one
        short hand-drawn wall), this reads a wall that only PARTLY underlies the
        line and tracks what the SNAP does: a real house side is many wall
        segments broken by doorways and rooms, and a roof's eave or gable wall
        runs the whole side, so no single segment ever contains both ends. The
        line turns violet wherever a house wall runs under it -- short, broken, or
        running a little past -- and teal where none does. Same floor; auto
        `dormer` walls skip. Returns the nearest-parallel overlapping wall (its
        thickness sets the band width)."""
        sc = self.scene()
        if sc is None:
            return None
        ax, ay = a.x(), a.y()
        dx, dy = b.x() - ax, b.y() - ay
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            return None
        ux, uy = dx / ln, dy / ln              # the roof line's unit direction
        nx, ny = -uy, ux                       # and its normal
        best, best_gap = None, None
        for w in sc.items():
            if (not isinstance(w, WallItem) or w.floor != self.floor
                    or getattr(w, "wall_type", None) == "dormer"):
                continue
            wx1, wy1, wx2, wy2 = w.p1.x(), w.p1.y(), w.p2.x(), w.p2.y()
            wdx, wdy = wx2 - wx1, wy2 - wy1
            wl = math.hypot(wdx, wdy)
            if wl < 1e-6 or abs((wdx * ux + wdy * uy) / wl) < 0.966:
                continue                       # not parallel within ~15deg
            gap = (abs((wx1 - ax) * nx + (wy1 - ay) * ny)
                   + abs((wx2 - ax) * nx + (wy2 - ay) * ny)) / 2.0
            if gap > float(getattr(w, "thickness_in", EXTERIOR_T)) / 2.0 + 3.0:
                continue                       # not on the same line
            t1 = (wx1 - ax) * ux + (wy1 - ay) * uy
            t2 = (wx2 - ax) * ux + (wy2 - ay) * uy
            if min(ln, max(t1, t2)) - max(0.0, min(t1, t2)) <= 0.0:
                continue                       # no overlap along the line
            if best is None or gap < best_gap:
                best, best_gap = w, gap
        return best

    def dormer_face_window_spans(self):
        """Phase C (0291): each of the dormer's own face windows as a
        `(start, end)` segment along its face wall in plan -- a READ-ONLY
        projection of `self.openings` (the single record the dormer owns and
        the End-On dialog edits; `fp3d._face_openings` reads the same list for
        3D). `[]` for a roof with no host, no face wall, or no openings.

        The face wall is `_dormer_wall_lines()[0]` and the anchor is resolved
        along its OWN plan length, from its left end -- the twin of
        `viewer.fp3d.opening_span`, kept local so the scene layer never imports
        the Qt-free viewer. A window whose code will not parse, or that lands
        wholly off the face, is skipped (the dialog validates on entry)."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return []
        ops = getattr(self, "openings", None)
        if not ops:
            return []
        lines = self._dormer_wall_lines()
        if not lines:
            return []
        a, b = lines[0]                      # the face wall, left -> right
        dx, dy = b.x() - a.x(), b.y() - a.y()
        length = math.hypot(dx, dy)
        if length < _CLIP_EPS_IN:
            return []
        ux, uy = dx / length, dy / length

        def _span(anchor, width):
            frm = anchor.get("from", "v1")
            off = float(anchor.get("offset_in", 0.0))
            if frm == "v2":
                s0 = length - off - width
            elif frm == "center":
                s0 = length / 2.0 + off - width / 2.0
            else:
                s0 = off
            return s0, s0 + width

        out = []
        for o in ops:
            if (o.get("wall") or "face") != "face":
                continue                         # a cheek window is not on the face
            try:
                w, _h = parse_wwhh(o["code"])
            except (KeyError, ValueError, TypeError):
                continue
            u0, u1 = _span(o.get("anchor", {}), w)
            u0, u1 = max(0.0, u0), min(length, u1)
            if u1 - u0 <= 1e-6:
                continue
            out.append((QPointF(a.x() + ux * u0, a.y() + uy * u0),
                        QPointF(a.x() + ux * u1, a.y() + uy * u1)))
        return out

    # the dormer's own standing walls, by the name an opening's `wall` field
    # carries -- face == `_dormer_wall_lines()[0]`, then the two cheeks in the
    # order `sync_dormer_walls` mints them (left, right). A window on a wall the
    # dormer does not have here (a cheek on a SUNK gable side, which carries no
    # cheek) resolves to None and is dropped.
    _DORMER_WALL_INDEX = {"face": 0, "cheek_left": 1, "cheek_right": 2}

    def _dormer_wall_line_for(self, wall):
        lines = self._dormer_wall_lines()
        if not lines:
            return None
        idx = self._DORMER_WALL_INDEX.get(wall or "face", 0)
        return lines[idx] if idx < len(lines) else None

    def _window_wall_line(self, opening):
        """The plan base line a window band slides along, as `(v1_pt, v2_pt)`: a
        dormer wall line, or (0484) a plain roof's gable END line -- from the
        span_l eave corner (`from=v1`) to the span_r corner, so the drag's
        from-v1 offset matches `roof_gable_window_span`'s frame. None when
        absent (a hip end, or a dormer lacking that wall)."""
        wall = opening.get("wall", "face")
        if wall in ("gable_front", "gable_back"):
            if self.is_dormer():
                return None
            end = self.roof_gable_end_for_wall(wall)
            gable = list(getattr(self, "gable", [True, True]))
            if not gable[end]:
                return None
            span_l, span_r = (float(v) for v in self._span_in)
            _, _, nx, ny = self._axis()
            ep = self._clipped_end(end)
            return (QPointF(ep.x() + nx * span_l, ep.y() + ny * span_l),
                    QPointF(ep.x() - nx * span_r, ep.y() - ny * span_r))
        return self._dormer_wall_line_for(wall)

    def _dormer_centroid(self):
        """The dormer footprint's rough plan centre -- the mean of its standing
        walls' endpoints plus the ridge/high edge (`p1`, `p2`). Used to point a
        window band INWARD off whichever wall it sits on (face or cheek)."""
        xs, ys = [self.p1.x(), self.p2.x()], [self.p1.y(), self.p2.y()]
        for a, b in self._dormer_wall_lines():
            xs += [a.x(), b.x()]
            ys += [a.y(), b.y()]
        n = len(xs)
        return QPointF(sum(xs) / n, sum(ys) / n)

    def _dormer_cheek_for_view_side(self, side):
        """Which cheek wall -- 'cheek_left' or 'cheek_right' -- sits on the
        VIEWER's `side` ('left'/'right') when the dormer's face is seen straight
        on from outside. The dialog's three-panel elevation (left cheek | face |
        right cheek) must match the plan, but the two forms label their cheeks
        from OPPOSITE ends (a gable's `cheek_left` is the +normal end, a shed's
        is the p1 end), so the left panel cannot just be `cheek_left`. Resolve it
        from the actual plan geometry instead (Patrick 2026-12-20: a gable
        dormer's cheek window showed on the wrong panel). Falls back to the
        label when a wall is missing (a sunk gable)."""
        face = self._dormer_wall_line_for("face")
        cl = self._dormer_wall_line_for("cheek_left")
        cr = self._dormer_wall_line_for("cheek_right")
        if face is None or cl is None or cr is None:
            return "cheek_left" if side == "left" else "cheek_right"
        fa, fb = face
        fmx, fmy = (fa.x() + fb.x()) / 2.0, (fa.y() + fb.y()) / 2.0
        cen = self._dormer_centroid()
        ox, oy = fmx - cen.x(), fmy - cen.y()          # outward face normal
        # the viewer stands outside the face; in Qt (y DOWN) the viewer's LEFT
        # hand points along (-oy, ox) -- a window on that side of the face mid
        # belongs on the left panel.
        lx, ly = -oy, ox

        def _mid(line):
            a, b = line
            return (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0

        clm, crm = _mid(cl), _mid(cr)
        cl_left = (clm[0] - fmx) * lx + (clm[1] - fmy) * ly
        cr_left = (crm[0] - fmx) * lx + (crm[1] - fmy) * ly
        left_wall = "cheek_left" if cl_left >= cr_left else "cheek_right"
        if side == "left":
            return left_wall
        return "cheek_right" if left_wall == "cheek_left" else "cheek_left"

    def dormer_wall_display_name(self, wall):
        """The human label for one of the dormer's walls, DORMER-relative: "Left
        cheek" always names the dormer's own left cheek -- the one that falls on
        the VIEWER's RIGHT when the face is seen straight on (Patrick 2026-12-21:
        left and right are the dormer's, not the viewer's). The internal
        `cheek_left`/`cheek_right` keys number from opposite ends on a gable and a
        shed, so the label is resolved from the plan the same way the elevation
        panels are (`_dormer_cheek_for_view_side`), never from the raw key. Falls
        back to the key's own side when the geometry will not resolve."""
        wall = wall or "face"
        if wall == "face":
            return "Face"
        if wall not in ("cheek_left", "cheek_right"):
            return "Face"
        try:
            left_view = self._dormer_cheek_for_view_side("left")
        except Exception:
            left_view = None
        if left_view in ("cheek_left", "cheek_right"):
            # the wall drawn on the VIEWER's LEFT is the dormer's RIGHT cheek
            return "Right cheek" if wall == left_view else "Left cheek"
        return "Left cheek" if wall == "cheek_left" else "Right cheek"

    def roof_gable_window_span(self, opening):
        """0484: ONE of a PLAIN roof's own gable-end windows (`gable_front`/
        `gable_back`) as a plan `(a_pt, b_pt)` across the gable END line, or
        None. The twin of `wall_window_span` for a roof's gable windows: the
        window lies in the (vertical) gable plane, so in plan it is a thin band
        across the end at the window's width, centred at the window's offset from
        the ridge. The plan `DormerWindowItem` draws it and `fp3d` projects the
        same span into the climbing gable wall. None for a dormer, a hip end, an
        unparseable code, or a window wholly off the gable."""
        wall = opening.get("wall")
        if wall not in ("gable_front", "gable_back") or self.is_dormer():
            return None
        end = self.roof_gable_end_for_wall(wall)
        gable = list(getattr(self, "gable", [True, True]))
        if not gable[end]:
            return None
        try:
            w, _h = parse_wwhh(opening["code"])
        except (KeyError, ValueError, TypeError):
            return None
        span_l, span_r = (float(v) for v in self._span_in)
        width = span_l + span_r
        apex = span_l - width / 2.0
        centre = self._gable_opening_centre(opening, width, float(w))
        # the elevation frame: centre_in = apex - q for a perpendicular offset q
        # along +n (the span_l side); the window's two edges clamp to the eaves,
        # q in [-span_r, +span_l].
        q_c = apex - centre
        half = float(w) / 2.0
        lo, hi = max(-span_r, q_c - half), min(span_l, q_c + half)
        if hi - lo <= 1e-6:
            return None
        _, _, nx, ny = self._axis()
        end_pt = self._clipped_end(end)
        return (QPointF(end_pt.x() + nx * lo, end_pt.y() + ny * lo),
                QPointF(end_pt.x() + nx * hi, end_pt.y() + ny * hi))

    def _window_interior_point(self):
        """A plan point INSIDE this roof, for the plan window band to step toward
        (off the wall/end it sits on). The dormer centroid for a dormer; the
        ridge midpoint for a plain roof (so a gable band steps in off the end)."""
        if self.is_dormer():
            return self._dormer_centroid()
        return QPointF((self.p1.x() + self.p2.x()) / 2.0,
                       (self.p1.y() + self.p2.y()) / 2.0)

    def wall_window_span(self, opening):
        """ONE opening's `(a_pt, b_pt)` segment along the dormer wall its `wall`
        field names (face, cheek_left or cheek_right; missing == face), or None
        when the dormer has no host or that wall, the code will not parse, or the
        window lands wholly off the wall. Generalises `face_window_span` to any
        of the dormer's three walls, so a cheek window draws on its cheek
        (Patrick, 2026-12-20); the plan `DormerWindowItem` reads it per window.
        0484: a plain roof's gable window (`gable_front`/`gable_back`) delegates
        to `roof_gable_window_span`, so the one plan item serves both."""
        if (opening.get("wall") or "") in ("gable_front", "gable_back"):
            return self.roof_gable_window_span(opening)
        host = self.host
        if host is None or sip.isdeleted(host):
            return None
        line = self._dormer_wall_line_for(opening.get("wall", "face"))
        if line is None:
            return None
        a, b = line
        dx, dy = b.x() - a.x(), b.y() - a.y()
        length = math.hypot(dx, dy)
        if length < _CLIP_EPS_IN:
            return None
        ux, uy = dx / length, dy / length
        try:
            w, _h = parse_wwhh(opening["code"])
        except (KeyError, ValueError, TypeError):
            return None
        anchor = opening.get("anchor", {}) or {}
        frm = anchor.get("from", "v1")
        off = float(anchor.get("offset_in", 0.0))
        if frm == "v2":
            u0 = length - off - w
        elif frm == "center":
            u0 = length / 2.0 + off - w / 2.0
        else:
            u0 = off
        u1 = u0 + w
        u0, u1 = max(0.0, u0), min(length, u1)
        if u1 - u0 <= 1e-6:
            return None
        return (QPointF(a.x() + ux * u0, a.y() + uy * u0),
                QPointF(a.x() + ux * u1, a.y() + uy * u1))

    def face_window_span(self, opening):
        """P5 §2 (0294 §2): ONE FACE opening's `(a_pt, b_pt)` segment along the
        face wall in plan, or None. A cheek window returns None here, so it never
        leaks onto the face elevation (the End-On elevation + the camera
        house-elevation read this, face-only); the plan band reads the general
        `wall_window_span`."""
        if (opening.get("wall") or "face") != "face":
            return None
        return self.wall_window_span(opening)

    def gable_elevation(self, end=None, openings=None):
        """#3 (0294 §4): the data for the End-On dialog's ELEVATION tab -- this
        roof's gable end seen straight-on, to scale, with its window(s) LOCATED.
        A dict, or None when there is no gable end to draw.

        `kind` 'dormer': the dormer's own FACE gable and its `openings` (the
        windows the dialog edits). `kind` 'gable': a plain gable roof's end and
        the gable-end WALL's openings (the exterior wall perpendicular to the
        ridge at that end, found in the scene). Heights are measured from the
        elevation's own floor; `floor_abs_in` is that floor's absolute elevation
        (for the label). A window's `centre_in` is its centre's horizontal
        offset from the gable centreline (+ toward `span_in[1]`/`p2`),
        `sill_in`/`head_in` its heights above the floor. `apex_in` is the
        ridge peak's own offset from that centreline (0 when symmetric). `end`
        is the END INDEX drawn (0 = p1, 1 = p2), the dormer's face always 0.

        `end` (his order 2026-11-10): EITHER gable end may be drawn -- 0 (p1) or
        1 (p2); a live gable end is required, so a hip or non-gabled `end` falls
        back to a drawable one. None keeps the prior pick (the window-carrying
        end, else the marker). The drawing stays in the roof's ridge frame (the
        apex leans toward `span_in[1]` for both ends -- not mirrored per side).

        The minimal LOCATING set (his order 2026-11-09): per window its width,
        height, sill-above-floor and centre offset; more parameters land here
        as he orders them (0294 §4)."""
        from floorplanner.model import DEFAULT_SILL_IN
        if self.is_dormer():
            host = self.host
            if host is None or sip.isdeleted(host):
                return None
            lines = self._dormer_wall_lines()
            if not lines:
                return None
            a, b = lines[0]                       # the face wall, left -> right
            width = math.hypot(b.x() - a.x(), b.y() - a.y())
            if width < _CLIP_EPS_IN:
                return None
            ux, uy = (b.x() - a.x()) / width, (b.y() - a.y()) / width
            floor = float(self.dormer_sill_floor_in())
            span_l, span_r = (float(v) for v in getattr(self, "span_in", [width / 2, width / 2]))
            apex = (span_l - (span_l + span_r) / 2.0) if (span_l + span_r) > 0 else 0.0
            windows = []
            # 0461: the End-On dialog passes its live working copy of the face
            # openings so the Parameters thumbnail shows a window while it is
            # being added/edited (not only the saved state).
            src = openings if openings is not None else (getattr(self, "openings", None) or [])
            for o in src:
                seg = self.face_window_span(o)
                if seg is None:
                    continue
                try:
                    w, h = parse_wwhh(o["code"])
                except (KeyError, ValueError, TypeError):
                    continue
                p, q = seg
                along = ((p.x() + q.x()) / 2.0 - a.x()) * ux + ((p.y() + q.y()) / 2.0 - a.y()) * uy
                # 0458: heights are DATUM-relative (the host level's base), so the
                # Elevation tab reads the same R/H as the Parameters tab (Patrick
                # 2026-12-16). The stored sill is already above the datum.
                sill = o.get("sill_in", None)
                sill = float(sill) if sill is not None else floor + DEFAULT_SILL_IN
                windows.append({"centre_in": along - width / 2.0, "w_in": float(w),
                                "h_in": float(h), "sill_in": sill,
                                "head_in": sill + float(h), "kind": "window",
                                "code": o.get("code"),
                                "shape": o.get("shape", "rect")})
            # 0463 (Patrick 2026-12-17): where the HOST roof rises on the face.
            # A dormer set back up the slope has the host surface standing above
            # the dormer floor at the face, so the host roof climbs the face and
            # can foul a low window. Height is read in the dormer's OWN frame:
            # the apex is nailed to the host (ridge_in == host there), so the
            # host at the face is ridge_in minus how much the host drops from
            # apex to face -- datum-correct even cross-level.
            hs_apex = surface_height(host, Pt(self.p2.x(), self.p2.y()))
            hs_face = surface_height(host, Pt(self.p1.x(), self.p1.y()))
            host_face_in = float(self.ridge_h_in) - (hs_apex - hs_face)
            return {"kind": "dormer", "width_in": width, "end": 0,
                    "eaves_in": float(self.eaves_h_in),
                    "ridge_in": float(self.ridge_h_in),
                    "floor_abs_in": float(floor_elevation(host.floor)),
                    "dormer_floor_in": floor,     # the sill baseline, above the datum
                    "host_face_in": host_face_in,  # host roof's height on the face
                    "apex_in": apex, "shed": getattr(self, "form", "gable") == "shed",
                    "windows": windows, "doors": []}

        gable = list(getattr(self, "gable", [True, True]))
        if not any(gable):
            return None
        p1, p2 = self.p1, self.p2
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        span_l, span_r = (float(v) for v in getattr(self, "span_in", [144.0, 144.0]))
        width = span_l + span_r
        apex_in = span_l - width / 2.0
        wall, end = self._gable_end_wall(gable, (ux, uy), end=end)
        end_pt = p1 if end == 0 else p2
        windows, doors = self._gable_end_openings(wall, end_pt, (ux, uy), apex_in, width)
        return {"kind": "gable", "width_in": width, "end": end,
                "eaves_in": float(self.eaves_h_in),
                "ridge_in": float(self.ridge_h_in),
                "floor_abs_in": float(floor_elevation(self.floor)),
                "apex_in": apex_in,
                "shed": getattr(self, "form", "gable") == "shed",
                "windows": windows, "doors": doors}

    # -- a plain roof's OWN gable-end windows (Patrick 2026-12-21) -------------
    # A regular (non-dormer) roof carries its own gable-end windows, edited on
    # the new two-tab dialog's Windows tab exactly as a dormer carries its face
    # and cheek windows -- the attic/gable-triangle windows the wall below
    # cannot hold. Each opening's `wall` field names the END it sits on:
    # "gable_front" (the marker end, the blue dot in plan) or "gable_back" (the
    # other end). These helpers resolve that mapping and locate a window in the
    # end's own straight-on elevation frame. A hip end carries no gable and so
    # takes no window. When an end has no window it draws as a solid gable
    # (`gable_end_outline` with an empty window list).

    def roof_gable_end_for_wall(self, wall):
        """The END INDEX (0 = p1, 1 = p2) a gable `wall` key names. Front is the
        marker end (the blue dot); back is the other."""
        mk = 1 if getattr(self, "marker_end", 1) else 0
        return mk if wall == "gable_front" else (1 - mk)

    def roof_gable_wall_for_end(self, end):
        """The gable `wall` key for an end index -- the inverse of
        `roof_gable_end_for_wall`."""
        mk = 1 if getattr(self, "marker_end", 1) else 0
        return "gable_front" if int(end) == mk else "gable_back"

    def roof_gable_end_name(self, wall):
        """The human label for a gable end: "Front" (blue dot) or "Back"."""
        return "Front" if (wall or "gable_front") == "gable_front" else "Back"

    def roof_gable_window_walls(self):
        """The gable ends a window may sit on -- front and/or back, each only
        while that end is a live gable (a hip end is dropped). Front first."""
        gable = list(getattr(self, "gable", [True, True]))
        out = []
        for which in ("gable_front", "gable_back"):
            if gable[self.roof_gable_end_for_wall(which)]:
                out.append(which)
        return out

    def _gable_opening_centre(self, opening, width, w):
        """A gable window's centre offset from the gable centreline (+ toward the
        panel's RIGHT as the end is seen straight on), from its anchor: an offset
        to the near edge from the left end ("v1") or right end ("v2"), or of the
        centre from the wall centre ("center")."""
        anchor = opening.get("anchor", {}) or {}
        frm = anchor.get("from", "v1")
        off = float(anchor.get("offset_in", 0.0))
        if frm == "v2":
            return width / 2.0 - off - w / 2.0
        if frm == "center":
            return off
        return -width / 2.0 + off + w / 2.0

    def gable_end_outline(self, end=None):
        """The bare gable-end GEOMETRY for the Windows tab -- width, ridge, eaves,
        apex lean and the floor's absolute elevation -- with no openings (the
        roof's own windows are located separately by `roof_gable_window_elevation`
        and the house walls below are NOT drawn here, as the dormer tab shows only
        the dormer's own). `end` is resolved to a live gable end (0/1); None when
        the roof has no gable end at all. The twin of `gable_elevation`'s geometry
        without the scene wall scan."""
        gable = list(getattr(self, "gable", [True, True]))
        if not any(gable):
            return None
        span_l, span_r = (float(v) for v in getattr(self, "span_in", [144.0, 144.0]))
        width = span_l + span_r
        apex = span_l - width / 2.0
        mk = 1 if getattr(self, "marker_end", 1) else 0
        if end is not None and 0 <= int(end) <= 1 and gable[int(end)]:
            e = int(end)
        else:
            e = mk if gable[mk] else (1 - mk)
        return {"kind": "gable", "width_in": width, "end": e,
                "eaves_in": float(self.eaves_h_in),
                "ridge_in": float(self.ridge_h_in),
                "floor_abs_in": float(floor_elevation(self.floor)),
                "apex_in": apex,
                "shed": getattr(self, "form", "gable") == "shed",
                "windows": [], "doors": []}

    def roof_gable_window_elevation(self, end, openings):
        """Locate the roof's OWN gable windows on `end` (0/1) in that end's
        straight-on frame: one rec per opening whose `wall` names the end, each
        with `centre_in` (offset from the gable centreline, + to the panel's
        right), `w_in`/`h_in`, and `sill_in`/`head_in` above the roof's floor.
        Empty when the end is a hip or carries no window (then the end draws as a
        solid gable). `id`/`code`/`shape` ride along for the list and the editor."""
        from floorplanner.model import DEFAULT_SILL_IN
        gable = list(getattr(self, "gable", [True, True]))
        if end is None or not (0 <= int(end) <= 1) or not gable[int(end)]:
            return []
        want = self.roof_gable_wall_for_end(int(end))
        span_l, span_r = (float(v) for v in getattr(self, "span_in", [144.0, 144.0]))
        width = span_l + span_r
        half = width / 2.0
        apex = span_l - half
        eaves = float(self.eaves_h_in)
        ridge = float(self.ridge_h_in)

        def roofline(xin):
            run = (apex + half) if xin <= apex else (half - apex)
            frac = max(0.0, 1.0 - abs(xin - apex) / (run or 1.0))
            return eaves + (ridge - eaves) * frac

        out = []
        for o in openings or []:
            if (o.get("wall") or "") != want:
                continue
            try:
                w, h = parse_wwhh(o["code"])
            except (KeyError, ValueError, TypeError):
                continue
            centre = self._gable_opening_centre(o, width, float(w))
            sill = o.get("sill_in", None)
            sill = float(sill) if sill is not None else DEFAULT_SILL_IN
            head = sill + float(h)
            # the window pokes THROUGH the roof when its head clears the roof
            # line at the lower of its two edges (the edge farther from the apex).
            through = head > min(roofline(centre - float(w) / 2.0),
                                 roofline(centre + float(w) / 2.0)) + 0.5
            out.append({"id": o.get("id"), "centre_in": centre,
                        "w_in": float(w), "h_in": float(h),
                        "sill_in": sill, "head_in": head,
                        "through": through,
                        "code": o.get("code"), "shape": o.get("shape", "rect"),
                        "kind": "window"})
        out.sort(key=lambda d: d["centre_in"])
        return out

    def side_elevation(self, side, openings=None):
        """The CHEEK (side) wall of a dormer seen straight-on, to scale, with the
        dormer's own windows on it LOCATED -- the cheek twin of `gable_elevation`
        (Patrick 2026-12-20, so a window placed on a cheek shows in the dialog).
        `side` is the VIEWER's panel side ('left'/'right'); the cheek wall it
        shows is resolved from the plan so the panel matches the plan footprint
        (`_dormer_cheek_for_view_side`), not the raw cheek_left/cheek_right
        label. A dict, or None when this dormer has no such cheek (a sunk gable)
        or no host.

        The outline comes from `dormer_geometry.side_profile` in its (y, z) frame:
        y runs ALONG the ridge from the face (0) to the back (depth), z is the
        height above the dormer DATUM. Each window is located by its centre's y
        (distance from the face along the cheek) and its datum-relative sill/head,
        matching the face `gable_elevation` convention (0458)."""
        from floorplanner.model import DEFAULT_SILL_IN
        from floorplanner.parametric import dormer_geometry as _dg
        if not self.is_dormer() or not self.dormer_params:
            return None
        host = self.host
        if host is None or sip.isdeleted(host):
            return None
        wall_key = self._dormer_cheek_for_view_side(side)
        # the geometry side (which span/slope drives the profile) follows the
        # wall, not the panel: a gable's cheek_left keeps span_left.
        geo_side = "left" if wall_key == "cheek_left" else "right"
        cheek = self._dormer_wall_line_for(wall_key)
        if cheek is None:
            return None                       # no cheek this side (a sunk gable)
        a, b = cheek
        face = self._dormer_wall_line_for("face")
        if face is None:
            return None
        fa, fb = face
        fmid = Pt((fa.x() + fb.x()) / 2.0, (fa.y() + fb.y()) / 2.0)
        # the cheek's FACE corner is the endpoint nearer the face wall; the other
        # is the BACK corner (on the host). y runs from the face corner.
        da = math.hypot(a.x() - fmid.x(), a.y() - fmid.y())
        db = math.hypot(b.x() - fmid.x(), b.y() - fmid.y())
        face_c, back_c = (a, b) if da <= db else (b, a)
        clen = math.hypot(back_c.x() - face_c.x(), back_c.y() - face_c.y()) or 1.0
        cux, cuy = (back_c.x() - face_c.x()) / clen, (back_c.y() - face_c.y()) / clen
        st = _dg.normalize_state(self.dormer_params)
        ctx = self._dormer_param_context()
        z_face, slope = ctx.get("host_z_face_in"), ctx.get("host_slope")
        profile = _dg.side_profile(st, geo_side, z_face, slope)
        floor = float(self.dormer_sill_floor_in())
        windows = []
        src = openings if openings is not None else (getattr(self, "openings", None) or [])
        for o in src:
            if (o.get("wall") or "face") != wall_key:
                continue
            seg = self.wall_window_span(o)
            if seg is None:
                continue
            try:
                w, h = parse_wwhh(o["code"])
            except (KeyError, ValueError, TypeError):
                continue
            p, q = seg
            cx, cy = (p.x() + q.x()) / 2.0, (p.y() + q.y()) / 2.0
            y = (cx - face_c.x()) * cux + (cy - face_c.y()) * cuy
            sill = o.get("sill_in", None)
            sill = float(sill) if sill is not None else floor + DEFAULT_SILL_IN
            windows.append({"y_in": y, "w_in": float(w), "h_in": float(h),
                            "sill_in": sill, "head_in": sill + float(h),
                            "kind": "window", "code": o.get("code"),
                            "shape": o.get("shape", "rect")})
        return {"kind": "cheek", "side": side, "geo_side": geo_side,
                "wall": wall_key, "profile": profile,
                "eaves_in": float(self.eaves_h_in), "ridge_in": float(self.ridge_h_in),
                "dormer_floor_in": floor, "depth_in": float(st["depth_in"]),
                "top_in": profile.get("top"),
                "shed": getattr(self, "form", "gable") == "shed",
                "windows": windows, "doors": []}

    def dormer_elevation_derived(self, openings=None):
        """The `derived` dict `DormerFaceView` draws (0352) -- but carrying the
        dormer's OWN windows (the list the window dialog edits), not the windows
        of walls the user drew (the furnishing preview's source). So the window
        dialog can show the SAME three-panel elevation the properties view shows,
        with each window on the face or cheek the list assigns it (Patrick
        2026-12-20). None for a non-parametric roof or a dormer with no host.

        The dormer's own face and cheeks are real walls, so each panel draws
        SOLID (a full-extent `wall` span) and the view is told the dormer is
        asymmetric so BOTH cheeks show (a symmetric dormer otherwise folds the
        right onto the left)."""
        if not self.is_dormer() or not self.dormer_params:
            return None
        host = self.host
        if host is None or sip.isdeleted(host):
            return None
        from floorplanner.parametric import dormer_geometry as _dg
        st = _dg.normalize_state(self.dormer_params)
        ctx = self._dormer_param_context()
        z_face, slope = ctx.get("host_z_face_in"), ctx.get("host_slope")
        src = openings if openings is not None else (getattr(self, "openings", None) or [])

        def _recs(windows):
            out = []
            for wdw in windows:
                half = wdw["w_in"] / 2.0
                mid = wdw.get("centre_in", wdw.get("y_in", 0.0))
                out.append({"x0": mid - half, "x1": mid + half,
                            "sill_in": wdw["sill_in"], "head_in": wdw["head_in"],
                            "kind": wdw.get("kind", "window"),
                            "code": wdw.get("code"),
                            "shape": wdw.get("shape", "rect")})
            return out

        face_el = self.gable_elevation(openings=src) or {}
        width = float(face_el.get("width_in", 0.0)) or 1.0
        face_recs = _recs(face_el.get("windows", []))
        derived = {
            "state": {**st, "symmetric": False},   # show BOTH cheeks
            "face_profile": _dg.face_profile(st, z_face, slope),
            "face_wall": (-width / 2.0, width / 2.0),   # the dormer's own face wall
            "face_openings": _dg.face_openings(st, face_recs, None,
                                               (-width / 2.0, width / 2.0)),
            "ceiling_in": None, "sides": {}}
        for side in _dg.SIDES:                 # 'left' / 'right' = VIEWER panels
            el = self.side_elevation(side, openings=src)
            if el is None:
                continue
            depth = float(el["depth_in"]) or 1.0
            recs = _recs(el["windows"])
            # the opening judge (through-roof etc.) uses the GEOMETRY side the
            # panel actually shows, which may differ from the panel side -- a
            # gable's cheek_left is drawn on the right panel (0476 follow-up).
            geo = el.get("geo_side", side)
            derived["sides"][side] = {
                "profile": el["profile"], "wall": (0.0, depth),
                "openings": _dg.side_openings(st, geo, recs, None, (0.0, depth),
                                              z_face, slope)}
        return derived

    def _gable_floors(self):
        """The storeys standing under this gable end, as `{floor_name: rise}` --
        the roof's OWN floor (rise 0) and EVERY floor above it by elevation
        (rise = its elevation above the roof floor), so a two-storey gable shows
        both floors' openings, each lifted to its true height (his order
        2026-11-11: both floors on the elevation). A bare scene with no elevation
        cache yields just the roof's own floor at rise 0 -- a single level draws
        exactly as before."""
        base = float(floor_elevation(self.floor))
        floors = {self.floor: 0.0}
        for name, el in floor_elevations().items():
            if float(el) > base + 1e-6:
                floors[name] = float(el) - base
        return floors

    def _gable_end_openings(self, primary, end_pt, axis, apex_in, width):
        """Every DOOR and WINDOW in the wall(s) standing under this gable end --
        the gable-end wall `primary` AND any COLLINEAR segments of it (a gable
        wall split by a doorway or a tee leaves more than one `WallItem` on the
        same line), ACROSS every storey under the gable (the roof's floor and the
        floors above it -- a second-storey gable window is read and lifted to its
        true height), so no opening is dropped (his order 2026-11-11). Each is
        located in the elevation's own frame:

          * `centre_in` -- the opening centre's offset from the gable centreline,
            + toward the primary wall's p2; it reduces to the old `s - length/2`
            for a single wall centred on the ridge;
          * `sill_in` / `head_in` -- heights above the elevation floor, LIFTED by
            the opening's own storey (an upper floor's window rides at its
            floor-to-floor height plus its sill); a `door` or `gate` sits ON its
            storey's floor, a window on its own sill (its record's, else
            `DEFAULT_SILL_IN`);
          * `w_in` / `h_in` -- the opening's size (`OpeningItem.width/height`,
            set for every kind, so a door's height is real, not 0);
          * `kind` -- 'window' | 'door' | 'gate'.

        Returns `(windows, doors)` -- two SEPARATE lists (his word 2026-11-11, so
        a reader never has to tell them apart by a tag); each is empty when there
        is no end wall (a bare gable still draws its triangle). A gate rides with
        the doors -- it sits on the floor and draws the same."""
        from floorplanner.model import DEFAULT_SILL_IN
        windows, doors = [], []
        sc = self.scene()
        if primary is None or sc is None:
            return windows, doors
        floors = self._gable_floors()           # storey name -> its lift above the floor
        ux, uy = axis
        px, py = -uy, ux                                   # the width (perp) axis
        pa, pb = primary.p1, primary.p2
        if (pb.x() - pa.x()) * px + (pb.y() - pa.y()) * py < 0:
            px, py = -px, -py                              # sign it to the wall's p1->p2
        pmx, pmy = (pa.x() + pb.x()) / 2.0, (pa.y() + pb.y()) / 2.0
        a0 = (pmx - end_pt.x()) * ux + (pmy - end_pt.y()) * uy   # the gable line's depth
        for it in sc.items():
            if (not isinstance(it, WallItem) or sip.isdeleted(it)
                    or it.floor not in floors
                    or getattr(it, "wall_type", None) not in ("exterior", "dormer")):
                continue
            rise = floors[it.floor]             # lift this storey's openings to true height
            a, b = it.p1, it.p2
            wdx, wdy = b.x() - a.x(), b.y() - a.y()
            wl = math.hypot(wdx, wdy)
            if wl < _CLIP_EPS_IN:
                continue
            if abs((wdx / wl) * ux + (wdy / wl) * uy) > 0.25:    # not perpendicular
                continue
            mx, my = (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0
            if abs((mx - end_pt.x()) * ux + (my - end_pt.y()) * uy - a0) > 12.0:
                continue                                         # a different gable line
            if abs((mx - end_pt.x()) * px + (my - end_pt.y()) * py) > width / 2.0 + wl / 2.0 + 1.0:
                continue                                         # outside this gable's width
            dxr, dyr = wdx / wl, wdy / wl
            for op in it.openings:
                cx = a.x() + float(op.s) * dxr
                cy = a.y() + float(op.s) * dyr
                kind = getattr(op, "kind", "window")
                h = float(getattr(op, "height", 0.0) or 0.0)
                if kind == "window":
                    s = getattr(op, "sill_in", None)
                    sill = (float(s) if s is not None else DEFAULT_SILL_IN) + rise
                else:                                 # door / gate: on ITS storey's floor
                    sill = rise
                (windows if kind == "window" else doors).append(
                    {"centre_in": (cx - end_pt.x()) * px + (cy - end_pt.y()) * py + apex_in,
                     "w_in": float(op.width), "h_in": h,
                     "sill_in": sill, "head_in": sill + h, "kind": kind})
        windows.sort(key=lambda d: d["centre_in"])
        doors.sort(key=lambda d: d["centre_in"])
        return windows, doors

    def _gable_end_wall(self, gable, axis, end=None):
        """The exterior wall standing across a gable end of this (plain) roof --
        perpendicular to the ridge, within the eaves width, long enough to be the
        end wall. The anchor for the whole gable line; the roof's own floor wins,
        but a floor above is accepted when that end has no wall on the roof's own
        floor (an open lower storey). Returns `(wall, end)`: the wall (or None
        when the scene carries none) and the END INDEX searched (0 = p1, 1 = p2).

        With `end` a live gable end, ONLY that end is searched (#3's per-end
        elevation, 2026-11-10). Otherwise, of the live gable ends, the one whose
        wall carries windows is preferred, else the `marker_end`; `end` then
        reports whichever end that resolved to (so the triangle still draws when
        no wall is found)."""
        ux, uy = axis
        width = sum(float(v) for v in getattr(self, "span_in", [144.0, 144.0])) or 1.0
        mk = 1 if getattr(self, "marker_end", 1) else 0
        # which end(s) to search, and the fallback end to report with no wall
        if end is not None and 0 <= int(end) <= 1 and gable[int(end)]:
            order = [int(end)]
        else:
            order = [e for e in (mk, 1 - mk) if gable[e]]   # marker end first
        if not order:
            return None, mk
        fallback = order[0]
        sc = self.scene()
        if sc is None:
            return None, fallback
        floors = self._gable_floors()            # the roof's floor and every floor above
        pts = {0: self.p1, 1: self.p2}
        best = None                                          # (wall, end)
        for end_i in order:
            end_pt = pts[end_i]
            cand = None
            for it in sc.items():
                if (not isinstance(it, WallItem) or sip.isdeleted(it)
                        or it.floor not in floors
                        or getattr(it, "wall_type", None) not in ("exterior", "dormer")):
                    continue
                a, b = it.p1, it.p2
                wdx, wdy = b.x() - a.x(), b.y() - a.y()
                wl = math.hypot(wdx, wdy)
                if wl < max(24.0, 0.30 * width):   # a gable wall split by a door is
                    continue                       # two segments; keep both, skip stubs
                if abs((wdx / wl) * ux + (wdy / wl) * uy) > 0.25:   # not perpendicular
                    continue
                mx, my = (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0
                along = abs((mx - end_pt.x()) * ux + (my - end_pt.y()) * uy)
                if along > width:
                    continue
                # the roof's own floor anchors first, then the most-glazed, nearest
                key = (it.floor != self.floor, -len(it.openings), along)
                if cand is None or key < cand[0]:
                    cand = (key, it)
            if cand is not None:
                # prefer an end that actually has windows
                if best is None or (len(cand[1].openings) and not len(best[0].openings)):
                    best = (cand[1], end_i)
                if len(best[0].openings):
                    break
        if best is not None:
            return best
        return None, fallback

    def sync_dormer_walls(self):
        """P4 (0296): mint/sync the dormer's own walls -- face, cheek_left,
        cheek_right -- as real `dormer`-type `WallItem`s on the storey ABOVE the
        host, so the L2 attic room closes against them. Their vertices are DERIVED
        from `_dormer_wall_lines()` at every rebuild. Minted on by default once the
        storey above exists; removed when it goes, the roof stops being a dormer,
        or it is deleted (`remove_dormer_walls`). Read-only -- editable only from
        the dormer. A no-op for a non-dormer."""
        from floorplanner.walls import WallItem
        if getattr(self, "_syncing_walls", False):
            return
        host = self.host
        above = _level_above(host.floor) if (host is not None and not sip.isdeleted(host)) else None
        want = {}
        parts_on = getattr(self, "dormer_wall_parts", None)
        if parts_on is None:
            parts_on = {"face", "cheek_left", "cheek_right"}
        if above is not None and self.is_dormer() and parts_on:
            lines = self._dormer_wall_lines()
            for part, line in zip(("face", "cheek_left", "cheek_right"), lines,
                                  strict=False):
                if part not in parts_on:
                    continue
                a, b = line
                if math.hypot(b.x() - a.x(), b.y() - a.y()) > _CLIP_EPS_IN:
                    want[part] = (a, b)
        sc = self.scene()
        # EVERY scene wall that belongs to this dormer, grouped by part -- walls I
        # already bound, walls loaded with my `bound_to` (on `_v5_extra` or already
        # a `bound_to_roof`), and unbound walls whose endpoints match a derived
        # line. Grouping like this lets a save/reload re-adopt AND an undo restore
        # (which can leave a restored wall beside a freshly minted one) DEDUP to
        # one wall per part -- the "resurrected wall" P4.5's undo note warns of.
        mine = {}                          # part -> [candidate walls]
        my_id = getattr(self, "doc_id", None)
        if sc is not None:
            for w in sc.items():
                if not (isinstance(w, WallItem) and w.wall_type == "dormer"
                        and not sip.isdeleted(w)):
                    continue
                part = None
                if getattr(w, "bound_to_roof", None) is self:
                    part = getattr(w, "bound_part", None)
                elif getattr(w, "bound_to_roof", None) is None:
                    bt = (getattr(w, "_v5_extra", None) or {}).get("bound_to") or {}
                    if my_id is not None and bt.get("roof") == my_id and bt.get("part") in want:
                        part = bt["part"]
                    else:
                        for p, (a, b) in want.items():
                            if _endpoints_match(w, a, b):
                                part = p
                                break
                if part is not None:
                    mine.setdefault(part, []).append(w)
        def _reseat(w, attr, p):
            """Land dormer wall `w`'s `attr` end at the derived point `p`. If that
            corner is WELDED to another wall -- a hand-drawn knee wall sharing its
            `Vertex` -- RELOCATE the corner so every holder follows: deform-to-
            follow (0296 §2), the knee wall tracks the cheek when the dormer moves.
            A free end DETACHES to a fresh derived corner, the default (so a dormer
            with no welded wall is byte-identical to the pre-weld sync)."""
            v = w.end_vertex(attr)
            sharers = []
            if sc is not None and v is not None:
                for other in sc.items():
                    if (isinstance(other, WallItem) and other is not w
                            and not sip.isdeleted(other)):
                        for oattr in ("p1", "p2"):
                            if other.end_vertex(oattr) is v:
                                sharers.append((other, oattr))
            if sharers:
                new = v.relocated_to(p)
                w.set_end_vertex(attr, new)
                for other, oattr in sharers:
                    other.set_end_vertex(oattr, new)
                    other.rebuild()
            else:
                w.detach_end(attr, p)

        self._syncing_walls = True
        try:
            self._bound_walls = []
            for part, (a, b) in want.items():
                cands = mine.pop(part, [])
                w = next((c for c in cands if not sip.isdeleted(c)), None)
                for extra in cands:        # DEDUP: one wall per part, drop the rest
                    if extra is not w and not sip.isdeleted(extra) and sc is not None:
                        sc.removeItem(extra)
                if w is None:
                    w = WallItem(a, b, "dormer")
                    w.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
                    if sc is not None:
                        sc.addItem(w)
                else:
                    _reseat(w, "p1", a)
                    _reseat(w, "p2", b)
                    w.rebuild()
                w.bound_to_roof = self
                w.bound_part = part
                w.floor = above            # always the storey above the host
                self._bound_walls.append(w)
            # parts turned OFF (not wanted) but still in the scene as mine: drop
            for cands in mine.values():
                for w in cands:
                    if not sip.isdeleted(w) and sc is not None:
                        sc.removeItem(w)
        finally:
            self._syncing_walls = False

    def remove_dormer_walls(self):
        """Drop this dormer's minted walls (used when it is deleted)."""
        sc = self.scene()
        for w in getattr(self, "_bound_walls", []):
            if not sip.isdeleted(w) and sc is not None:
                sc.removeItem(w)
        self._bound_walls = []

    def dormer_sill_floor_in(self) -> float:
        """P5 (Patrick, 2026-11-06): the floor a dormer window's sill is measured
        FROM, as a height above the dormer's datum (its host's base). A dormer is
        a half-storey over a room: its window sits ABOVE that room's ceiling, so
        the sill reads from the TOP of the ceiling of the storey the dormer is
        over -- the HOST floor's height above the datum -- not from the ground.
        The window is clamped to `[this floor, the ridge]` (sill never below the
        floor it is on, head never above the dormer roof line). 0 for a
        non-dormer or when the host floor's height is unknown."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return 0.0
        v = self._view()
        win = getattr(v, "win", None) if v is not None else None
        for f in getattr(win, "floors", []) if win is not None else ():
            if getattr(f, "name", None) == host.floor:
                return float(getattr(f, "height_in", 0.0))
        return float(SETTINGS.get("ceiling_height_in", 96.0))

    def sync_windows(self):
        """P5 §2: reconcile the dormer's `DormerWindowItem` children with its
        `openings` -- one hit-testable band per face window whose span is valid.
        Called from `rebuild()`, so the End-On dialog's `apply()` (which sets
        `openings` then rebuilds) refreshes them. 0484: also a PLAIN roof's own
        gable windows (`wall_window_span` resolves either), so a roof gable
        window shows the same blue plan band a dormer face window does."""
        want = {}
        for o in (getattr(self, "openings", None) or []):
            oid = o.get("id")
            if oid is not None and self.wall_window_span(o) is not None:
                want[oid] = o
        have = {it.opening_id: it for it in getattr(self, "windows", [])
                if not sip.isdeleted(it)}
        for oid, it in have.items():
            if oid not in want:
                sc = self.scene()
                if sc is not None:
                    sc.removeItem(it)
        self.windows = []
        for oid in want:
            it = have.get(oid) or DormerWindowItem(self, oid)
            it.sync_geometry()
            self.windows.append(it)

    # 0454/0456: what the two wall colours mean, as hover text. Teal = the
    # dormer MINTS the wall itself (no drawn wall backs it); violet = a wall the
    # user DREW stands under it. The opening story splits the teal case: a teal
    # CHEEK can carry nothing, but the teal FACE still takes a dormer window
    # through the elevation tool (`openings`), with or without a wall under it.
    _DORMER_WALL_TIP = {
        "manual": (
            "Your wall under the dormer (violet)\n"
            "A wall you drew stands under this side, so it carries the windows "
            "and doors you place on it in plan."),
        "auto_face": (
            "Auto-generated dormer face (teal)\n"
            "No wall you drew stands under it. It still takes a dormer window "
            "through the elevation tool; draw a wall along this line if you want "
            "to place doors or windows on it in plan."),
        "auto_cheek": (
            "Auto-generated dormer cheek (teal)\n"
            "The dormer closes this side itself -- no wall you drew stands under "
            "it, so it can't carry a door or window. Draw a wall along this line "
            "to make it openable."),
    }

    def sync_dormer_wall_tips(self):
        """0456: reconcile the hover tooltips over a SELECTED dormer's coloured
        walls -- one transparent, click-through child band per wall line, with
        the auto/manual text (`_DORMER_WALL_TIP`). Shown only while selected, so
        the tips match the colours (which also show only then). The bands sit
        BELOW the grips, so hovering a grip still shows the grip's own tip. A
        no-op for a plain roof. Called from `rebuild()` (geometry) and
        `itemChange` (selection toggles visibility)."""
        lines = self._dormer_wall_lines() if self.is_dormer() else []
        tips = [t for t in getattr(self, "_wall_tips", []) if not sip.isdeleted(t)]
        sc = self.scene()
        while len(tips) > len(lines):               # too many -- drop the extras
            t = tips.pop()
            if sc is not None:
                sc.removeItem(t)
        while len(tips) < len(lines):               # too few -- mint more
            t = QGraphicsPathItem(self)
            t.setPen(QPen(Qt.PenStyle.NoPen))       # the band is never drawn --
            t.setBrush(QBrush())                     # the painted colour is in paint()
            t.setAcceptedMouseButtons(Qt.MouseButton.NoButton)   # clicks pass through
            # 0463: IN FRONT of the roof (so a cheek hover beats the roof's own
            # footprint hit shape, which now covers the cheek for the move-grab)
            # but BELOW the grips (WALL_Z+1.5), so a grip tip still wins; the
            # band draws nothing, so being in front changes no pixels. A press
            # falls through (NoButton) to the roof -> the whole-dormer move.
            t.setZValue(WALL_Z + 1.3)
            tips.append(t)
        self._wall_tips = tips
        show = self.isSelected()
        half = EXTERIOR_T / 2.0 + 1.5               # the painted band, a touch wider
        for i, (t, (a, b)) in enumerate(zip(tips, lines, strict=False)):
            dx, dy = b.x() - a.x(), b.y() - a.y()
            ln = math.hypot(dx, dy)
            path = QPainterPath()
            if ln >= 1e-6:
                ox, oy = -dy / ln * half, dx / ln * half
                path.addPolygon(QPolygonF([
                    QPointF(a.x() + ox, a.y() + oy), QPointF(b.x() + ox, b.y() + oy),
                    QPointF(b.x() - ox, b.y() - oy), QPointF(a.x() - ox, a.y() - oy)]))
            t.setPath(path)
            # line 0 is the face (it alone takes a dormer window); 1+ are cheeks
            if self._dormer_wall_is_manual(a, b):
                key = "manual"
            else:
                key = "auto_face" if i == 0 else "auto_cheek"
            t.setToolTip(self._DORMER_WALL_TIP[key])
            t.setVisible(show)

    def _valley_perp(self, host, sign, pitch):
        """The perpendicular distance from the ridge, at the FACE, where this
        side's cheek plane (sloping at `pitch` from the ridge) meets the host
        surface -- the roof line's outer reach. None when the face does not
        stand above the host, or the cheek never comes down to it."""
        from floorplanner.roofclip import Pt, surface_height
        _, _, nx, ny = self._axis()
        p1 = self.p1

        def f(d):
            pt = Pt(p1.x() + sign * nx * d, p1.y() + sign * ny * d)
            return (self.ridge_h_in - pitch * d) - surface_height(host, pt)

        if f(0.0) <= 0.0:                       # the face is not above the host
            return None
        hi = (self.ridge_h_in - self.eaves_h_in) / pitch + self.length() + 240.0
        if f(hi) > 0.0:                         # never comes down to the host
            return None
        lo = 0.0
        for _ in range(60):
            mid = (lo + hi) / 2.0
            if f(mid) > 0.0:
                lo = mid
            else:
                hi = mid
        return hi

    def _face_valley_perp(self, side):
        """This side's roof-line reach at the face (`_valley_perp` with the
        current pitch) -- the outer limit for the wall (C) and the eave (E).
        None when there is no host or no valley."""
        host = self.host
        if host is None or sip.isdeleted(host) or self._span_in[side] <= _CLIP_EPS_IN:
            return None
        pitch = (self.ridge_h_in - self.eaves_h_in) / self._span_in[side]
        if pitch <= _CLIP_EPS_IN:
            return None
        return self._valley_perp(host, 1.0 if side == 0 else -1.0, pitch)

    def _host_edge_perp(self, side):
        """How far this side's frame can reach before it leaves the host's
        footprint -- the spec's limit ("the roof's lower edge it sits on").
        None with no host or a face off the host."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return None
        from floorplanner.roofclip import Pt, _contains, footprint_polygon
        _, _, nx, ny = self._axis()
        sign = 1.0 if side == 0 else -1.0
        fp = footprint_polygon(host)
        p1 = self.p1
        if not _contains(fp, Pt(p1.x(), p1.y())):
            return None
        d, step = 0.0, 6.0
        while d < 4000.0 and _contains(fp, Pt(p1.x() + sign * nx * (d + step),
                                              p1.y() + sign * ny * (d + step))):
            d += step
        return d

    def drag_box_side(self, side: int, scene_pt: QPointF):
        """DORMER_CONROLS.md control B (left/right): stretch the frame's edge.
        It clips the roof line, so it stays between this side's WALL and the
        host's lower edge."""
        if self.form == "shed":
            self._drag_shed_width(scene_pt)      # shed frame edge = the WIDTH
            return
        reach = self._perp_of(scene_pt)
        reach = reach if side == 0 else -reach
        box = self.box_half_in
        if box is None:
            dv = self._face_valley_perp(side)
            box = [dv or self._span_in[0], None]
            box[1] = self._face_valley_perp(1) or self._span_in[1]
        lo = self.wall_span_in[side]
        hi = self._host_edge_perp(side)
        box[side] = max(lo, reach if hi is None else min(hi, reach))
        self.box_half_in = box
        self.rebuild()

    def _dormer_roof_lines(self):
        """DORMER_CONROLS.md: the two brown ROOF LINES -- where the dormer roof
        meets the host (the valleys). Returns `(solid, dashed)` segment lists.
        The full valley runs from the apex to the face corner (set by the pitch
        and the host); the EAVE (E = span + overhang) sets how far the roof
        actually CONTACTS the host -- SOLID from the apex down to where the
        eave meets the valley, DASHED beyond (where the roof line would be if
        the eaves, the walls or the ridge were changed). `[]` with no host."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return [], []
        box = self.box_half_in
        key = (self.geometry_key(), host.geometry_key(),
               None if box is None else tuple(box), tuple(self.wall_span_in))
        memo = getattr(self, "_roofline_memo", None)
        if memo is not None and memo[0] == key:
            return memo[1]
        _, _, nx, ny = self._axis()
        p1, p2 = self.p1, self.p2
        span = self._span_in
        wall = self.wall_span_in                        # control C: the walls
        solid, dashed = [], []
        for side in (0, 1):
            if span[side] <= _CLIP_EPS_IN:
                continue
            sign = 1.0 if side == 0 else -1.0
            pitch = (self.ridge_h_in - self.eaves_h_in) / span[side]
            if pitch <= _CLIP_EPS_IN:
                continue
            dv = self._valley_perp(host, sign, pitch)
            if dv is None or dv <= _CLIP_EPS_IN:
                continue
            # control B clips the line's OUTER end: it is drawn out to the frame
            # half-width, never past the valley
            qmax = dv if box is None else min(dv, box[side])
            # SOLID down to where the roof line crosses the wall (where the
            # cheek wall is truncated), DASHED below -- the projected valley
            qe = min(wall[side], qmax)
            # the valley runs from the apex (perp 0) to the corner (perp dv);
            # the point at perp q is that fraction of the way out
            cx = p1.x() + sign * nx * dv - p2.x()
            cy = p1.y() + sign * ny * dv - p2.y()
            if qe > _CLIP_EPS_IN:
                te = qe / dv
                solid.append((QPointF(p2),
                              QPointF(p2.x() + cx * te, p2.y() + cy * te)))
            if qmax > qe + _CLIP_EPS_IN:
                te, tm = qe / dv, qmax / dv
                dashed.append((QPointF(p2.x() + cx * te, p2.y() + cy * te),
                               QPointF(p2.x() + cx * tm, p2.y() + cy * tm)))
        out = (solid, dashed)
        self._roofline_memo = (key, out)
        return out

    def _dormer_eave_lines(self):
        """DORMER_CONROLS.md controls E and F: the dormer's eave outline as
        `(green_sides, orange_face)`. Each side eave (E) is the green line at
        `wall + overhang` from the face eave corner up to where it meets the
        host (the roof line). The face eave (F) is the orange line across the
        front, down-slope of the face by `end_overhang_in[0]`, joining the two
        green corners -- so the three meet at the corners."""
        host = self.host
        if host is None or sip.isdeleted(host):
            return [], []
        ux, uy, nx, ny = self._axis()
        p1, p2 = self.p1, self.p2
        if self.form == "shed":
            # A SHED dormer's eaves follow the SHED convention, like
            # `_dormer_wall_lines` (0469) and the `drag_soffit`/`drag_face_eave`
            # grips (0471): the roof is ONE plane running from the HIGH back edge
            # (`p1`->`p2`, which lies ON the host) out along `+n` by the depth
            # (`span_in[0]`) to the low FACE. Its overhangs are the FACE overhang
            # (`overhang_in[0]`, projecting `+n` past the face) and the two SIDE
            # overhangs (`end_overhang_in[side]`, projecting past each end cheek
            # along `u` -- `p1` is the side-0 cheek on the `-u` end, `p2` side 1).
            # The back edge sits on the host, so no eave is drawn there (as a
            # gable dormer draws none across its back). The gable branch below
            # read `p1` as the FACE and the sides as `u`, which is the shed's
            # layout rotated 90 degrees -- it drew the eaves wrong (stubs at one
            # corner) and left three sides missing.
            depth = self._span_in[0]
            oh_f = self._overhang_in[0]
            eos = list(self.end_overhang_in or ())
            eo0 = eos[0] if len(eos) > 0 else 0.0
            eo1 = eos[1] if len(eos) > 1 else 0.0
            fd = depth + oh_f
            hl = QPointF(p1.x() - ux * eo0, p1.y() - uy * eo0)   # high edge, p1 end
            hr = QPointF(p2.x() + ux * eo1, p2.y() + uy * eo1)   # high edge, p2 end
            fl = QPointF(hl.x() + nx * fd, hl.y() + ny * fd)     # face eave, p1 end
            fr = QPointF(hr.x() + nx * fd, hr.y() + ny * fd)     # face eave, p2 end
            return [(hl, fl), (hr, fr)], [(fl, fr)]
        eo = self.end_overhang_in[0]
        face = QPointF(p1.x() - ux * eo, p1.y() - uy * eo)   # the face eave line
        box = self.box_half_in
        green, corner = [], {}
        for side in (0, 1):
            sign = 1.0 if side == 0 else -1.0
            e = self._eave_reach(side)
            corner[side] = QPointF(face.x() + sign * nx * e, face.y() + sign * ny * e)
            dv = self._face_valley_perp(side)
            if dv is None or dv <= _CLIP_EPS_IN:
                green.append((corner[side],
                              QPointF(p1.x() + sign * nx * e, p1.y() + sign * ny * e)))
                continue
            qmax = dv if box is None else min(dv, box[side])
            qe = min(e, qmax)
            vx = p1.x() + sign * nx * dv - p2.x()
            vy = p1.y() + sign * ny * dv - p2.y()
            t = qe / dv
            green.append((corner[side], QPointF(p2.x() + vx * t, p2.y() + vy * t)))
        orange = [(corner[0], corner[1])] if 0 in corner and 1 in corner else []
        return green, orange

    def shape(self) -> QPainterPath:
        if not _roof_hittable(self):
            # "shown, not editable": empty, not just disabled -- a manual
            # scan (RoomItem._outranked_at, the ridge tool's own marker
            # pre-check) must miss this ridge exactly as setEnabled(False)
            # already makes Qt's own automatic dispatch miss it. boundingRect
            # is untouched, so paint() keeps drawing at full extent. R6.c:
            # the same for a roof of a level that is not being edited.
            return QPainterPath()
        stroker = QPainterPathStroker()
        stroker.setWidth(8.0)
        if self.is_clipped():
            # R4d: what paints is what hits (D85's lesson carried) -- the
            # part beyond the seam is neither drawn nor clickable, and the
            # seam itself is. Same clipped segments paint() draws.
            path = QPainterPath()
            for p, q in self._drawn_lines() + list(self._seams):
                path.moveTo(p)
                path.lineTo(q)
            return stroker.createStroke(path)
        hit = stroker.createStroke(self._path)
        # 0463 (Patrick 2026-12-17): a SELECTED dormer is grabbable across its
        # whole footprint box, so its outline can be dragged to MOVE the dormer
        # (the edit grips sit on top and still win their own spots). Only while
        # selected -- and selected == unclipped, so this never alters a clip.
        if self.is_dormer() and self.isSelected():
            box = QPainterPath()
            box.addPolygon(self.selection_outline())
            box.closeSubpath()
            hit = hit.united(box)
        return hit

    def _plan_lines(self):
        """Every plan line paint() draws, as `(kind, p, q)`: the dashed
        eave/end/hip lines and the heavy ridge -- one list, so the clipped
        and unclipped paths and the hit shape all agree. While clipped, a
        JOINED end (R4d: `_clip_ext` > 0 there) draws its eaves on into
        the extension and no end line at all -- the end is inside the
        other roof, not open (roofclip.py's module docstring)."""
        e1a, e1b, e2a, e2b = self._eave_ends()
        ext0, ext1 = self._clip_ext if self.is_clipped() else (0.0, 0.0)
        joined0, joined1 = ext0 > 1e-6, ext1 > 1e-6
        if joined0 or joined1:
            ux, uy, _, _ = self._axis()
            e1a = QPointF(e1a.x() - ux * ext0, e1a.y() - uy * ext0)
            e2a = QPointF(e2a.x() - ux * ext0, e2a.y() - uy * ext0)
            e1b = QPointF(e1b.x() + ux * ext1, e1b.y() + uy * ext1)
            e2b = QPointF(e2b.x() + ux * ext1, e2b.y() + uy * ext1)
        # the end-0 line is a dormer's FACE eave, end-1 its back; kinds kept
        # specific so paint() can colour a dormer's eaves (green sides, orange
        # face) while every other roof draws them all as one brown dash.
        # 0483: a user-clipped end's ridge/hip apex sit at the CUT, matching the
        # already-clipped eaves (`_clipped_end`); the drawn self.p1/self.p2 stay
        # the editing ridge.
        q1, q2 = self._clipped_end(0), self._clipped_end(1)
        lines = [("eave", e1a, e1b), ("eave", e2a, e2b)]
        if not joined0:
            lines.append(("end0", e1a, e2a))
            if not self.gable[0]:
                lines += [("hip", q1, e1a), ("hip", q1, e2a)]
        if not joined1:
            lines.append(("end1", e1b, e2b))
            if not self.gable[1]:
                lines += [("hip", q2, e1b), ("hip", q2, e2b)]
        lines.append(("ridge", q1, q2))
        return lines

    def _drawn_lines(self):
        """The plan lines clipped to the visible region (R4d), as `(p, q)`
        segments; every line when not clipped."""
        out = []
        for _, p, q in self._plan_lines():
            if self.is_clipped():
                out.extend(self._clipped(p, q))
            else:
                out.append((p, q))
        return out

    def _painted_plan_lines(self, clipped: bool):
        """`[(kind, [(p, q), ...])]`: the plan lines as painted -- cut to the
        visible region while clipped. 0279: computed once per change of the
        roof's geometry, its region and its join extension, not on every
        paint (a clipped roof re-cut its lines on each one, ~4 ms a roof,
        the bulk of what a room drag's frames still spent on roofs)."""
        key = (self.geometry_key(), clipped, self._clip_region if clipped else None,
               tuple(self._clip_ext))
        memo = getattr(self, "_lines_memo", None)
        if memo is not None and memo[0][0] == key[0] and memo[0][1] == key[1]                 and memo[0][2] is key[2] and memo[0][3] == key[3]:
            return memo[1]
        out = [(kind, self._clipped(p, q) if clipped else [(p, q)])
               for kind, p, q in self._plan_lines()]
        self._lines_memo = (key, out)
        return out

    def _clipped(self, p, q):
        """`p`-`q` clipped to the visible region, as QPointF pairs."""
        return [(QPointF(a.x(), a.y()), QPointF(b.x(), b.y()))
                for a, b in self._clip_region.clip_segment(p, q)]

    def geometry_key(self):
        """Everything of this roof's own that its clip trace and a wall's
        roof-clip dashes read: the ridge, the spans and overhangs, the two
        heights, the form, the ends and their hip runs, the floor. Plain
        values, compared by value (0276)."""
        runs = self.hip_run_in or (None, None)
        return (self.p1.x(), self.p1.y(), self.p2.x(), self.p2.y(),
                tuple(self.span_in), tuple(self.overhang_in),
                tuple(self.end_overhang_in),
                float(self.eaves_h_in), float(self.ridge_h_in), self.form,
                tuple(self.gable), tuple(runs), self.floor)

    def clip_trace(self):
        """`roof_clip_trace(scene, self)`, computed ONCE per change of what
        it reads (0276; 0275-report.md measured it at 27 ms a roof, run
        from every paint of every roof, 214 of a repaint's 246 ms): this
        roof's geometry, whether it is clipped and its join extension, and
        its floor's rooms and walls (`floor_rooms_key`). R5a's own worry --
        "rooms change without the roof hearing about it" -- is answered by
        the key, not by recomputing: the roof need not hear, it compares."""
        sc = self.scene()
        if sc is None or sip.isdeleted(self):
            return []
        own = (self.geometry_key(), self.is_clipped(), tuple(self._clip_ext))
        memo = self._trace_memo
        if memo is not None and rooms_held(sc) and memo[0][:3] == own:
            return list(memo[1])          # 0279: the rooms as at the press
        key = own + (floor_rooms_key(sc, self.floor),)
        if memo is None or memo[0] != key:
            # 0281: before computing, the scene's by-VALUE cache -- a reload
            # (an undo) makes new rooms and a new roof with the same
            # geometry, which the identity key cannot recognise
            vkey = own + (floor_rooms_value_key(sc, self.floor),)
            by_value = getattr(sc, "_trace_by_value", None)
            if by_value is None:
                by_value = sc._trace_by_value = {}
            segs = by_value.get(vkey)
            if segs is None:
                segs = roof_clip_trace(sc, self)
                if len(by_value) >= _TRACE_BY_VALUE_MAX:
                    by_value.clear()
                by_value[vkey] = [(QPointF(p), QPointF(q)) for p, q in segs]
            memo = self._trace_memo = (key, [(QPointF(p), QPointF(q)) for p, q in segs])
        return list(memo[1])

    def _drawn_trace(self):
        """R5a (0186-ruling.md sec2): the clip trace as drawn -- the
        roof's own locus (`clip_trace`), cut to the visible region while
        clipped, exactly as the plan lines are. Asked for at paint time and
        answered from the cache (0276): the trace is computed when what it
        reads changes, the cut when the region does."""
        segs = self.clip_trace()
        if not self.is_clipped():
            return segs
        key = (segs, self._clip_region)
        memo = self._drawn_memo
        if memo is not None and memo[0][1] is key[1] and memo[0][0] == segs:
            return list(memo[1])
        out = []
        for p, q in segs:
            out.extend(self._clipped(p, q))
        self._drawn_memo = (key, out)
        return list(out)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ghost = floor_display_mode(self.floor) != "active"
        ink = FLOOR_GHOST if ghost else QColor(133, 77, 14)  # roof-brown
        clipped = self.is_clipped()
        # 0264: the roof's document id at its ridge's middle, in the callout
        # ink, while Show > Item callouts is on
        from floorplanner.annotations import callout_text, callouts_shown, draw_callout
        if not ghost and callouts_shown() and callout_text(self):
            # 0267: the one callout font, beside the ridge's middle
            lod = max(option.levelOfDetailFromTransform(painter.worldTransform()), 1e-6)
            m = QPointF((self.p1.x() + self.p2.x()) / 2.0, (self.p1.y() + self.p2.y()) / 2.0)
            draw_callout(painter, lod, QPointF(m.x() + 4.0 / lod, m.y() - 4.0 / lod), callout_text(self))
        if getattr(self, "_show_outline", False) and not ghost:
            # the marker menu's "Outline": the roof's full footprint (eave
            # rectangle, hips and overhang included), a bold violet border on
            # a translucent fill, drawn UNDER the roof's own lines so they
            # still read. On regardless of selection, until toggled off.
            out_ink = QColor(150, 40, 200)
            painter.setPen(QPen(out_ink, 2.0, Qt.PenStyle.SolidLine))
            painter.setBrush(QBrush(QColor(150, 40, 200, 40)))
            painter.drawPolygon(self.selection_outline())
            painter.setBrush(Qt.BrushStyle.NoBrush)
        # the dashed lines: both eaves, each end's own line (a gable line
        # across the ridge end, or -- for a hip end, R4b -- the END EAVE
        # beyond it plus the two hip lines down to its corners), then the
        # heavy ridge. R4d: while clipped, every line is drawn only where
        # it lies inside the visible region (exact segment clipping,
        # `roofclip.ClipRegion`), and the seam is drawn after, solid -- a
        # real edge, distinct from the dashed lines.
        dash = QPen(ink, 1.4, Qt.PenStyle.DashLine)
        heavy = QPen(ink, 3.0, Qt.PenStyle.SolidLine)
        heavy.setCapStyle(Qt.PenCapStyle.RoundCap)
        # a dormer's own lines read like the picture: its two side eaves
        # GREEN, its face eave ORANGE, both dashed; the ridge and slopes stay
        # brown; its three standing walls are added solid black below. Every
        # other roof (and any ghosted one) draws every line brown as before.
        # P3 (0295 §1): a dormer shown GHOSTED on its other legal level still
        # draws its whole outline (cheeks, face, roof lines, wall bands) -- in
        # the ghost ink -- so the reference reads as the same dormer, not a bare
        # ridge. Only the colour changes with `ghost`; the geometry is the same.
        dormer = self.is_dormer()
        green = QPen(FLOOR_GHOST if ghost else QColor(0, 150, 0), 1.6, Qt.PenStyle.DashLine)
        orange = QPen(FLOOR_GHOST if ghost else QColor(230, 120, 20), 1.6, Qt.PenStyle.DashLine)
        for kind, segs in self._painted_plan_lines(clipped):
            if dormer and kind in ("eave", "end0", "end1"):
                continue                # a dormer's eaves are drawn explicitly
            pen = heavy if kind == "ridge" else dash
            painter.setPen(pen)
            for a, b in segs:
                painter.drawLine(a, b)
        if dormer:
            # control E (green side eaves, at wall + overhang) and control F
            # (the orange face eave, joining their front corners)
            green_e, orange_e = self._dormer_eave_lines()
            painter.setPen(green)
            for a, b in green_e:
                painter.drawLine(a, b)
            painter.setPen(orange)
            for a, b in orange_e:
                painter.drawLine(a, b)
            # the ROOF LINES (the valleys where the dormer roof meets the host):
            # SOLID brown where the roof contacts the host (out to the eave),
            # DASHED brown beyond -- where the line would be if the eaves, the
            # walls or the ridge changed. These stand in for a dormer's clip
            # seam, so the generic seam draw below is skipped for a dormer.
            solid_rl, dashed_rl = self._dormer_roof_lines()
            rl_solid = QPen(ink, 2.0, Qt.PenStyle.SolidLine)
            rl_solid.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(rl_solid)
            for a, b in solid_rl:
                painter.drawLine(a, b)
            painter.setPen(QPen(ink, 1.4, Qt.PenStyle.DashLine))
            for a, b in dashed_rl:
                painter.drawLine(a, b)
            # control C: the dormer's three outside walls (face + two cheeks),
            # drawn as FULL-THICKNESS BANDS in the exterior-wall format, not
            # thin lines -- Patrick, 2026-11: "the same size as the actual
            # outside walls on the plan view." Each segment becomes a rectangle
            # EXTERIOR_T wide, centred on the wall line, filled and outlined
            # exactly as walls.py draws an exterior wall.
            half = EXTERIOR_T / 2.0

            def _band(segs):
                path = QPainterPath()
                for a, b in segs:
                    dx, dy = b.x() - a.x(), b.y() - a.y()
                    ln = math.hypot(dx, dy)
                    if ln < 1e-6:
                        continue
                    ox, oy = -dy / ln * half, dx / ln * half
                    path.addPolygon(QPolygonF([
                        QPointF(a.x() + ox, a.y() + oy), QPointF(b.x() + ox, b.y() + oy),
                        QPointF(b.x() - ox, b.y() - oy), QPointF(a.x() - ox, a.y() - oy)]))
                path.setFillRule(Qt.FillRule.WindingFill)
                return path

            wall_lines = self._dormer_wall_lines()
            if ghost:                                        # a reference outline
                painter.setPen(QPen(FLOOR_GHOST, 1.0, Qt.PenStyle.SolidLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(_band(wall_lines))
            elif self.isSelected():
                # 0454: colour the SELECTED dormer's walls so the user can tell
                # the ones the dormer MINTS itself (auto, teal) from the ones a
                # house wall they DREW stands under (manual, violet -- those can
                # carry openings). The plain grey returns on deselect (the branch
                # below). Two bands, one fill each, so a mixed dormer reads at a
                # glance.
                auto, manual = [], []
                for a, b in wall_lines:
                    (manual if self._dormer_wall_is_manual(a, b)
                     else auto).append((a, b))
                for segs, col in ((auto, DORMER_WALL_AUTO),
                                  (manual, DORMER_WALL_MANUAL)):
                    if not segs:
                        continue
                    path = _band(segs)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(col))
                    painter.drawPath(path)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(col.darker(135), 0))
                    painter.drawPath(path)
            else:
                band = _band(wall_lines)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(60, 62, 68)))     # exterior-wall fill
                painter.drawPath(band)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(25, 25, 25), 0))      # exterior-wall edge
                painter.drawPath(band)
            # P5 §2 (0294 §2): the dormer's OWN face windows are drawn (and hit)
            # by their `DormerWindowItem` children (`sync_windows`), a second row
            # just inside the face -- not a read-only band painted here. The glance
            # tells the dormer row from the storey wall's own window below it.
        if clipped and not dormer:
            seam_pen = QPen(ink, 2.0, Qt.PenStyle.SolidLine)   # a real edge
            seam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(seam_pen)
            for p, q in self._seams:
                painter.drawLine(p, q)
        # R5a (0186-ruling.md sec2): the clip trace -- where this roof's
        # surface crosses the covered rooms' ceiling plane. The SAME ink
        # as R3b's wall dashes (walls.py), because it is the same fact:
        # each wall dash ends where its wall crosses this line. Ghosted
        # with the rest of a non-active floor, like the wall dash.
        trace = self._drawn_trace()
        if trace:
            trace_ink = FLOOR_GHOST if ghost else ROOF_CLIP_INK
            painter.setPen(QPen(trace_ink, 1.6, Qt.PenStyle.DashLine))
            for p, q in trace:
                painter.drawLine(p, q)
        if self.isSelected() and not ghost and self._is_plain_gable():
            # 0486/0488/0489: the plain gable's bearing WALLS -- the two long
            # EAVE-side walls and the gable-end faces, all at the WALL line
            # (`wall_span_in`) -- coloured LIKE A DORMER (Patrick 2026-12-22):
            # VIOLET where a same-floor house wall stands under it (the knob
            # snapped onto that wall) and TEAL where it floats. A plain roof never
            # mints walls, so teal just means "not yet anchored". Each a
            # full-thickness band at the backing wall's width (else EXTERIOR_T).
            for a, b in self._plain_gable_wall_lines():
                backing = self._wall_line_aligned(a, b)
                col = DORMER_WALL_MANUAL if backing is not None else DORMER_WALL_AUTO
                half = (float(getattr(backing, "thickness_in", EXTERIOR_T)) / 2.0
                        if backing is not None else EXTERIOR_T / 2.0)
                dx, dy = b.x() - a.x(), b.y() - a.y()
                ln = math.hypot(dx, dy) or 1.0
                ox, oy = -dy / ln * half, dx / ln * half
                band = QPolygonF([
                    QPointF(a.x() + ox, a.y() + oy), QPointF(b.x() + ox, b.y() + oy),
                    QPointF(b.x() - ox, b.y() - oy), QPointF(a.x() - ox, a.y() - oy)])
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(col))
                painter.drawPolygon(band)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(col.darker(135), 0))
                painter.drawPolygon(band)
        if self.isSelected():
            # Patrick's own check of R4b: the selection must hug the roof
            # -- the eave rectangle, oriented with the ridge -- not the
            # axis-aligned bounding box, which on a 45deg wing is a big
            # square with the roof drawn diagonally across it.
            painter.setPen(QPen(QColor(0, 120, 215), 1.0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(self.selection_outline())

    def _view(self):
        sc = self.scene()
        return sc.views()[0] if sc and sc.views() else None

    def open_end_on_dialog(self, select_opening=None):
        """The dialog's SECOND door (0140-ruling.md sec1: "selecting any
        ridge still reaches the same dialog ... one dialog, two doors") --
        the marker's own right-click is the first. R4b: the same dialog is
        now the parameters dialog (0154-ruling.md sec3), still one dialog.
        P5 §2: a `DormerWindowItem`'s double-click opens it with THAT window
        (`select_opening`, an opening id) selected in the window list."""
        from floorplanner.dialogs import RoofEndOnDialog  # late: cycle guard
        dlg = RoofEndOnDialog(self, self._view(), select_opening=select_opening)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            dlg.apply()
            v = self._view()
            if v is not None and dlg.binding is not None:
                v.win.status(dlg.binding.status_line())

    def open_dormer_editor(self, select_opening=None):
        """The one entry the generic doors (double-click on the outline, the
        'Edit dormer…' menu) reach (0445 slice 2). A PARAMETRIC dormer opens
        the furnishing's parametric control surface -- the dialog `DormerItem`
        used -- now editing this persistent RoofItem's `dormer_params`; every
        other roof keeps the End-On dialog. 0475: that control surface is the
        two-tab `DormerParametricDialog`, so the dormer's windows live on its
        "Windows" tab; 'Edit windows…' and a plan window's double-click
        (`select_opening`) open the same dialog on that tab."""
        if self.is_parametric_dormer():
            return self.open_parametric_dialog(select_opening=select_opening)
        return self.open_end_on_dialog(select_opening=select_opening)

    def open_parametric_dialog(self, parent=None, select_opening=None,
                               show_windows=False):
        """Open the furnishing dormer's parametric dialog on this parametric
        RoofItem dormer; apply the accepted state to `dormer_params` and rebuild
        (0445 slice 2). True when applied. No-op for a non-parametric roof.

        0475: the dialog is a two-tab `DormerParametricDialog` -- Properties and
        Windows -- so the same box edits the parameters AND the dormer's own
        windows. `select_opening` opens it on the Windows tab with that window
        selected (a plan window's double-click)."""
        if not self.is_parametric_dormer():
            return False
        from floorplanner.parametric import registry as _reg
        from floorplanner.parametric import dormer_geometry as _dg
        from floorplanner.parametric.dialog import DormerParametricDialog  # late: Qt widgets
        definition = _reg.get("dormer")
        if definition is None:
            return False
        if parent is None:
            v = self._view()
            parent = v.window() if v is not None else None
        dlg = DormerParametricDialog(
            definition, _dg.normalize_state(self.dormer_params),
            self._dormer_param_context(), self, parent,
            select_opening=select_opening, start_on_windows=show_windows)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        state = dlg.result_state()
        if state is None:
            return False
        # the windows are the dormer's own record, not a parameter: write them
        # next to the parameters, before the rebuild (as RoofEndOnDialog does).
        self.openings = dlg.windows_openings()
        self.apply_dormer_params(state)
        return True

    def apply_dormer_params(self, state):
        """Take an accepted parameter set for a parametric dormer and redraw --
        the roof twin of `FurnishingItem.apply_params` (0445 slice 2). The
        anchor and rotation hold; the geometry re-derives from the new state."""
        from floorplanner.parametric import dormer_geometry as _dg
        self.dormer_params = _dg.normalize_state(state)
        self.rebuild()
        self.update()

    def begin_translate(self, scene_pt: QPointF):
        """0463: start a whole-dormer MOVE -- remember the cursor and the
        current footprint so each move translates it rigidly in plan."""
        self._translate_from = QPointF(scene_pt)
        self._translate_p1 = QPointF(self.p1)
        self._translate_p2 = QPointF(self.p2)

    def drag_translate(self, scene_pt: QPointF):
        """0463 (Patrick 2026-12-17): move the whole dormer across its host.
        The plan footprint translates rigidly with the cursor (its width,
        depth and orientation hold); the APEX is re-pinned to the host surface
        at the new spot (`ridge_h_in = surface_height`), so the dormer always
        meets the roof. The move is REFUSED where the footprint would leave the
        one roof plane -- its apex cross the ridge, or its face run off past
        the eave."""
        host = self.host
        if host is None or sip.isdeleted(host) or not self.is_dormer():
            return
        dx = scene_pt.x() - self._translate_from.x()
        dy = scene_pt.y() - self._translate_from.y()
        depth = QPointF(self._translate_p2.x() - self._translate_p1.x(),
                        self._translate_p2.y() - self._translate_p1.y())
        face = QPointF(self._translate_p1.x() + dx, self._translate_p1.y() + dy)
        apex = QPointF(face.x() + depth.x(), face.y() + depth.y())
        # one plane only. Perp distance from the host ridge: face and apex stay
        # the same side of it, the apex no nearer than a dormer's minimum span
        # (not crossing the ridge), the face no further out than that side's
        # eave (not running off the roof).
        _, _, nx, ny = host._axis()
        pf = (face.x() - host.p1.x()) * nx + (face.y() - host.p1.y()) * ny
        pa = (apex.x() - host.p1.x()) * nx + (apex.y() - host.p1.y()) * ny
        if (pf >= 0.0) != (pa >= 0.0) or abs(pa) < DORMER_MIN_SPAN_IN:
            self._refuse_drag("keep the dormer on one roof plane -- its apex is "
                              "at the ridge")
            return
        side = 0 if pf >= 0.0 else 1
        eave = host._span_in[side] + host._overhang_in[side]
        if abs(pf) > eave:
            self._refuse_drag("keep the dormer's face on the roof -- it is at "
                              "the eave")
            return
        h = surface_height(host, Pt(apex.x(), apex.y()))
        if not math.isfinite(h) or h <= self.eaves_h_in + 1.0:
            self._refuse_drag("the roof is too low for the dormer here")
            return
        self.ridge_h_in = float(h)
        self.set_ridge(face, apex)

    def make_parametric_from_geometry(self):
        """Give a SKETCHED dormer the parametric control surface (0445 slice 3)
        by reading its OWN current geometry back into a dormer_geometry state --
        the inverse trip `from_roof_record` does on load. After this the dormer
        edits through the furnishing's parametric dialog and saves its state.
        False (left untouched) for a roof with no host to parametrise against."""
        host = self.host
        if host is None or sip.isdeleted(host) or not self.is_dormer():
            return False
        from floorplanner.parametric import dormer_geometry as _dg
        ws = getattr(self, "_wall_span_in", None)
        bh = getattr(self, "_box_half_in", None)
        rec = {
            "ridge": [[self.p1.x(), self.p1.y()], [self.p2.x(), self.p2.y()]],
            "eaves_h_in": float(self.eaves_h_in),
            "ridge_h_in": float(self.ridge_h_in),
            "span_in": [float(self.span_in[0]), float(self.span_in[1])],
            "overhang_in": [float(self.overhang_in[0]), float(self.overhang_in[1])],
            "end_overhang_in": list(self.end_overhang_in) if self.end_overhang_in
                               else [0.0, 0.0],
            "wall_span_in": [float(ws[0]), float(ws[1])] if ws else None,
            "box_half_in": [float(bh[0]), float(bh[1])] if bh else None,
            "form": self.form,
        }
        shift = float(floor_elevation(self.floor)) - float(floor_elevation(host.floor))
        state, face_pos, rotation, depth = _dg.from_roof_record(rec, datum_shift=shift)
        ux, uy = _dg.ridge_direction(rotation)
        self.dormer_params = state
        self._dormer_rotation = rotation
        self._dormer_anchor = QPointF(face_pos[0] + ux * depth,
                                      face_pos[1] + uy * depth)
        self.rebuild()
        return True

    def edit_geometry_then_resync(self, mutate):
        """0450: run a knob drag on a PARAMETRIC dormer. Its `drag_*` helpers
        move the LIVE geometry, but a parametric dormer re-derives that geometry
        from `dormer_params` every rebuild -- so a raw drag is wiped. This (a)
        SUSPENDS the re-derivation while `mutate` moves the geometry, then (b)
        reads the result back into the state (`make_parametric_from_geometry`,
        the same inverse trip load does), so the knob genuinely edits the dormer
        and the state stays the source of truth. A no-op wrapper for a
        non-parametric dormer (its geometry already IS the source of truth)."""
        if not self.is_parametric_dormer():
            mutate()
            return
        self._suspend_dormer_params = True
        try:
            mutate()
        finally:
            self._suspend_dormer_params = False
        self.make_parametric_from_geometry()

    def _dormer_param_context(self):
        """The context the furnishing's dormer dialog reads (0445 slice 2): the
        host plane at this dormer's ANCHOR, in the dormer's own level datum, so
        the dialog's coupling and its above-host/off-axis checks work. Mirrors
        the host block of `DormerItem.param_context`; the wall/room-below keys
        (furnishing-only, advisory) are left out, so no false warnings arise."""
        ctx = {}
        host = self.host
        if host is None or sip.isdeleted(host) or not self.dormer_params:
            return ctx
        from floorplanner.parametric import dormer_geometry as _dg
        from floorplanner.roofclip import surface_height
        st = _dg.normalize_state(self.dormer_params)
        anchor = self._dormer_anchor
        shift = float(floor_elevation(host.floor)) - float(floor_elevation(self.floor))
        direction = _dg.ridge_direction(self._dormer_rotation)
        z_anchor, slope = _dg.host_plane(
            lambda p: surface_height(host, QPointF(p[0], p[1])) + shift,
            (anchor.x(), anchor.y()), direction)
        if z_anchor is None:
            return ctx
        depth = max(st["depth_in"], 1.0)
        z_face = _dg.ridge_height(st) - slope * depth
        ctx.update(host_z_face_in=z_face, host_slope=slope,
                   host_ridge_in=float(host.ridge_h_in) + shift,
                   host_eave_in=float(host.eaves_h_in) + shift,
                   host_anchor_in=z_anchor)
        up = upslope_direction(host, anchor)
        if up is not None:
            dot = max(-1.0, min(1.0, direction[0] * up[0] + direction[1] * up[1]))
            ctx["host_offaxis_deg"] = math.degrees(math.acos(dot))
        _, _, nx, ny = host._axis()
        perp = (anchor.x() - host.p1.x()) * nx + (anchor.y() - host.p1.y()) * ny
        ctx["host_overhang_in"] = float(
            host.overhang_in[0] if perp >= 0 else host.overhang_in[1])
        return ctx

    def contextMenuEvent(self, e):
        menu = QMenu()
        a_windows = None
        if self.is_dormer():
            a_heights = menu.addAction("Edit dormer…")
            if self.is_parametric_dormer():
                a_windows = menu.addAction("Edit windows…")
            a_del = menu.addAction("Delete dormer")
        else:
            a_heights = menu.addAction("Roof parameters…")
            a_del = menu.addAction("Delete roof")
        a_outline = menu.addAction(
            "Hide outline" if getattr(self, "_show_outline", False) else "Show outline")
        chosen = menu.exec(e.screenPos())
        if chosen is None:
            e.accept()
            return
        if chosen is a_heights:
            self.open_dormer_editor()
        elif chosen is a_windows:
            self.open_parametric_dialog(show_windows=True)  # the merged Windows tab
        elif chosen is a_del:
            self.remove_with_dormers()
        elif chosen is a_outline:
            self.toggle_outline()
        e.accept()

    def mousePressEvent(self, e):
        # 0463 (Patrick 2026-12-17): grab a hosted dormer's outline to MOVE the
        # whole dormer; each move re-pins the apex to the host. Only in SELECT,
        # only a dormer -- a plain roof (and every other tool) keeps Qt default.
        v = self._view()
        tool = getattr(getattr(v, "win", None), "tool", None)
        if (e.button() == Qt.MouseButton.LeftButton and self.is_dormer()
                and self.host is not None and not sip.isdeleted(self.host)
                and tool in (None, TOOL_SELECT) and _roof_hittable(self)):
            if not self.isSelected():
                sc = self.scene()
                if sc is not None:
                    sc.clearSelection()
                self.setSelected(True)
            self._translating = True
            self.begin_translate(e.scenePos())
            hold_roof_clips(self.scene(), True)       # the clips are re-composed
            self._move_reclip_at = 0.0                # live, throttled (see below)
            self._move_reclip_interval = 0.0
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if getattr(self, "_translating", False):
            self.edit_geometry_then_resync(lambda: self.drag_translate(e.scenePos()))
            self._reclip_during_move()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def _reclip_during_move(self):
        """0463 (Patrick 2026-12-17): the host's clip (its brown roof-line notch
        around the dormer) is re-composed LIVE as the dormer is dragged, so the
        intersection follows the move instead of staying behind until release.
        The whole-building compose is costly (R6.b's reason for the hold), so it
        is SELF-THROTTLED: after each re-compose the interval is set to a few
        times its own measured cost -- a light plan re-clips many times a second
        (smooth), a heavy one every second or so, and the dragged dormer itself
        (selected, unclipped) tracks the cursor every frame regardless."""
        sc = self.scene()
        if sc is None:
            return
        now = time.perf_counter()
        if now - self._move_reclip_at < self._move_reclip_interval:
            return
        t0 = time.perf_counter()
        hold_roof_clips(sc, False)                    # drop the hold -> composes now
        hold_roof_clips(sc, True)                     # ...and re-arm for next frames
        self._move_reclip_at = time.perf_counter()
        self._move_reclip_interval = max(0.10, 3.0 * (self._move_reclip_at - t0))

    def mouseReleaseEvent(self, e):
        if getattr(self, "_translating", False) and e.button() == Qt.MouseButton.LeftButton:
            self._translating = False
            self.edit_geometry_then_resync(lambda: self.drag_translate(e.scenePos()))
            hold_roof_clips(self.scene(), False)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if getattr(self, "_translating", False):      # a press began a move/hold
            self._translating = False
            hold_roof_clips(self.scene(), False)
        # A double-click on a roof's ridge/outline opens its End-On dialog --
        # the same dialog its right-click menu and its apex grip reach (0140
        # sec1, "selecting any ridge still reaches the same dialog ... one
        # dialog, two doors"). This is the door a dormer REACHED BY Alt+click
        # cycling opens through, without having to find its small apex grip
        # (2026-11-07). Only in SELECT, and only while the roof is hittable, so
        # the ridge tool's own double-press is untouched.
        v = self._view()
        tool = getattr(getattr(v, "win", None), "tool", None)
        if (e.button() == Qt.MouseButton.LeftButton
                and tool in (None, TOOL_SELECT) and _roof_hittable(self)):
            self.open_dormer_editor()
            e.accept()
        else:
            super().mouseDoubleClickEvent(e)


MIN_RIDGE_LEN_IN = 12.0     # a gable-end drag cannot shorten the ridge past this
GRIP_END_OFFSET_IN = 18.0   # an end grip sits this far OUTSIDE its end line (clear of the marker at 1:1)


class RoofGripItem(QGraphicsItem):
    """One of a selected roof's five grips (R4c, 0154-ruling.md sec3): the
    two eave edges, the two gable ends, the ridge. A Qt CHILD of its
    `RoofItem`, like the marker, sitting at the midpoint of the line it
    drags; hidden unless the roof is selected (`RoofItem.itemChange`).
    Dragging calls the roof's own `drag_eave` / `drag_end` / `drag_ridge`
    on every move, so the plan follows the cursor live and the undo step
    is the settled gesture (the app's own debounced snapshot), as for
    every other drag. Hit region view-scaled, same as the marker."""

    KINDS = ("eave_l", "eave_r", "end_0", "end_1", "ridge")
    # 0486: the two per-END rake-overhang knobs (gable-end eave overhang), orange
    # like the dormer face eave. A plain GABLE roof shows the dormer-coloured set
    # below instead of the blue eave/span knobs (Patrick 2026-12-22).
    GABLE_OVERHANG_KINDS = ("end_oh_0", "end_oh_1")
    # a plain GABLE roof's knobs: the ridge, the two purple gable-end (face)
    # knobs, the two GREEN side-eave-overhang knobs (reusing the dormer soffit
    # grips, whose drag/position already read span+overhang), and the two ORANGE
    # gable-end-overhang knobs. NOT the blue eave/span knobs (the knee-wall
    # analog Patrick does not want) -- span stays a dialog field.
    PLAIN_GABLE_KINDS = ("ridge", "end_0", "end_1",
                         "wall_l", "wall_r",
                         "soffit_l", "soffit_r", "end_oh_0", "end_oh_1")
    # the Build-Dormer controls -- shown only on a selected DORMER, beside the
    # five universal grips above (the two side walls, the two side eaves, the
    # gable-face setback, the face eave, the frame box). The old "apex" knob (a
    # big circle) was dropped (Patrick 2026-12-20): it only duplicated the ridge
    # grip (both move the ridge) and the body double-click (both open the dialog),
    # and on a shed it floated mislocated inside the outline.
    DORMER_KINDS = ("wall_l", "wall_r", "soffit_l", "soffit_r",
                    "setback", "face_eave", "box_top",
                    "box_l", "box_r")
    SIZE = 5.0               # drawn half-size, scene inches
    HIT_PX = 12.0            # clickable half-size, view pixels
    _TIPS = {
        "eave_l": "Eave edge -- drag to change this side's span",
        "eave_r": "Eave edge -- drag to change this side's span",
        "end_0": "Gable end wall -- drag along the ridge to move it (lengthen "
                 "or shorten the roof); hidden when this end is clipped",
        "end_1": "Gable end wall -- drag along the ridge to move it (lengthen "
                 "or shorten the roof); hidden when this end is clipped",
        "ridge": "Ridge -- drag sideways between the eaves",
        "wall_l": "Side wall -- drag to set this side's span; snaps onto the "
                  "house wall below (violet when snapped, teal when floating)",
        "wall_r": "Side wall -- drag to set this side's span; snaps onto the "
                  "house wall below (violet when snapped, teal when floating)",
        "soffit_l": "Side eave -- drag to set this side's overhang",
        "soffit_r": "Side eave -- drag to set this side's overhang",
        "setback": "Gable face -- drag along the roof to set the setback",
        "face_eave": "Face eave -- drag down-slope to set the front overhang",
        "box_top": "Grow the dormer up or down the roof (keeps the pitch)",
        "box_l": "Frame edge -- drag in to clip this side's roof line",
        "box_r": "Frame edge -- drag in to clip this side's roof line",
        "end_oh_0": "Gable eave end overhang -- drag along the ridge to set how "
                    "far the roof overhangs past this gable end",
        "end_oh_1": "Gable eave end overhang -- drag along the ridge to set how "
                    "far the roof overhangs past this gable end",
    }
    # the dormer controls carry the picture's colours; everything else blue
    # DORMER_CONROLS.md: C walls yellow, E eaves green, D face purple,
    # F face eave orange, B frame blue
    _COLORS = {
        "wall_l": QColor(201, 149, 0), "wall_r": QColor(201, 149, 0),  # C walls
        "soffit_l": QColor(0, 150, 0), "soffit_r": QColor(0, 150, 0),  # E eaves
        "setback": QColor(147, 51, 234),                              # D face
        "face_eave": QColor(230, 120, 20),                            # F front eave
        "box_top": QColor(0, 120, 215),                               # B frame
        "box_l": QColor(0, 120, 215), "box_r": QColor(0, 120, 215),   # B frame
        # 0485: the gable-end-wall knob is PURPLE (like the dormer face), and
        # shown only on an UNCLIPPED end (a clipped end's position is the cut)
        "end_0": QColor(147, 51, 234), "end_1": QColor(147, 51, 234),
        # 0486: the gable-end (rake) eave-overhang knobs, ORANGE like the dormer
        # face eave (F)
        "end_oh_0": QColor(230, 120, 20), "end_oh_1": QColor(230, 120, 20),
    }

    def __init__(self, roof, kind: str):
        super().__init__(roof)
        self.roof = roof
        self.kind = kind
        # above the roof, BELOW the marker: on a gable end the end line
        # runs through the ridge endpoint the marker may sit at, and the
        # marker (the End-On dialog's first door) keeps its click
        self.setZValue(WALL_Z + 1.5)
        self.setVisible(False)
        self._dragging = False
        self.setToolTip(self._TIPS[kind])
        self.sync_position()

    def sync_position(self):
        self.prepareGeometryChange()
        if self.kind in ("wall_l", "wall_r") and self.roof._is_plain_gable():
            self.setPos(self._eave_wall_pos())   # 0489: plain-gable eave wall
            return
        if self.kind in RoofGripItem.DORMER_KINDS:
            self.setPos(self._dormer_pos())
            return
        if self.kind in RoofGripItem.GABLE_OVERHANG_KINDS:
            self.setPos(self._gable_overhang_pos())
            return
        if self.kind in ("end_0", "end_1") and self.roof._is_plain_gable():
            self.setPos(self._gable_wall_pos())
            return
        e1a, e1b, e2a, e2b = self.roof._eave_ends()
        a, b = {
            "eave_l": (e1a, e1b), "eave_r": (e2a, e2b),
            "end_0": (e1a, e2a), "end_1": (e1b, e2b),
            "ridge": (self.roof.p1, self.roof.p2),
        }[self.kind]
        mx, my = (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0
        if self.kind in ("end_0", "end_1"):
            # just outside the end line, along the axis, so a gable end's
            # grip does not sit on top of the ridge endpoint (and marker)
            ux, uy, _, _ = self.roof._axis()
            sign = -1.0 if self.kind == "end_0" else 1.0
            mx += ux * GRIP_END_OFFSET_IN * sign
            my += uy * GRIP_END_OFFSET_IN * sign
        self.setPos(QPointF(mx, my))

    def _eave_wall_pos(self) -> QPointF:
        """0489: a plain gable roof's YELLOW eave-side WALL knob (control C). It
        sits ON the wall line (`wall_span_in`) a third of the way along the ridge
        -- clear of the green soffit knob (0.68 along) and the gable-end knobs at
        the ridge ends. Dragging it runs `drag_wall`, which snaps the wall onto
        the house wall below (`_snap_wall_span`)."""
        r = self.roof
        _, _, nx, ny = r._axis()
        s = 0 if self.kind == "wall_l" else 1
        sign = 1.0 if s == 0 else -1.0
        wall = r.wall_span_in[s]
        ax = r.p1.x() + (r.p2.x() - r.p1.x()) * 0.32
        ay = r.p1.y() + (r.p2.y() - r.p1.y()) * 0.32
        return QPointF(ax + sign * nx * wall, ay + sign * ny * wall)

    def _gable_wall_pos(self) -> QPointF:
        """0486: a plain gable roof's PURPLE gable-WALL knob. It sits ON the
        gable WALL line (the ridge endpoint, the eaves-start -- NOT the eave,
        which the overhang pushes further out), pushed `GRIP_END_OFFSET_IN` to
        the +normal side so it clears the marker on the ridge axis. Because the
        wall is always INBOARD of its own eave, the purple knob is never outside
        the orange one (Patrick 2026-12-22)."""
        r = self.roof
        _, _, nx, ny = r._axis()
        w = r._clipped_end(0 if self.kind == "end_0" else 1)
        return QPointF(w.x() + nx * GRIP_END_OFFSET_IN, w.y() + ny * GRIP_END_OFFSET_IN)

    def _gable_overhang_pos(self) -> QPointF:
        """0486: a plain gable roof's ORANGE gable-end-overhang knob. It sits on
        that end's rake EAVE (the eave line, which carries the overhang, so it
        is outboard of the purple wall knob), pushed `GRIP_END_OFFSET_IN` to the
        -normal side -- the opposite side from the purple knob, so the two never
        overlap even when the overhang is zero."""
        r = self.roof
        _, _, nx, ny = r._axis()
        e1a, e1b, e2a, e2b = r._eave_ends()
        a, b = (e1a, e2a) if self.kind == "end_oh_0" else (e1b, e2b)
        mx, my = (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0
        return QPointF(mx - nx * GRIP_END_OFFSET_IN, my - ny * GRIP_END_OFFSET_IN)

    def _dormer_pos(self) -> QPointF:
        """The six dormer controls' positions: the two side walls on the span
        line (0.45 along the ridge), the two side eaves on the soffit line
        (0.68 along, so they clear the walls), the setback handle inside the
        face, and the face eave on its own eave line down-slope of the face."""
        r = self.roof
        ux, uy, nx, ny = r._axis()
        p1, p2 = r.p1, r.p2
        span, eo = r.span_in, r.end_overhang_in
        wall = r.wall_span_in                          # control C: the walls

        if r.form == "shed":
            return self._dormer_pos_shed(ux, uy, nx, ny, p1, p2, span, eo)

        def along(f):
            return (p1.x() + (p2.x() - p1.x()) * f, p1.y() + (p2.y() - p1.y()) * f)

        if self.kind in ("wall_l", "wall_r"):          # C: on the black cheek wall
            s = 0 if self.kind == "wall_l" else 1
            sign = 1.0 if s == 0 else -1.0
            base = QPointF(p1.x() + sign * nx * wall[s], p1.y() + sign * ny * wall[s])
            for a, b in r._dormer_wall_lines()[1:]:    # skip the face wall
                if abs(a.x() - base.x()) < 1e-6 and abs(a.y() - base.y()) < 1e-6:
                    return QPointF((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0)
            return base
        if self.kind == "soffit_l":                    # E: the eave, beyond the wall
            ax, ay = along(0.68)
            e0 = r._eave_reach(0)
            return QPointF(ax + nx * e0, ay + ny * e0)
        if self.kind == "soffit_r":
            ax, ay = along(0.68)
            e1 = r._eave_reach(1)
            return QPointF(ax - nx * e1, ay - ny * e1)
        if self.kind == "setback":                     # D: on the face wall, at p1
            return QPointF(p1)
        if self.kind == "box_top":
            # B top: beyond the apex, at the same ALONG offset as the end-1
            # grip (so `drag_box_top` can reuse `drag_end(1)`'s math), shifted
            # to the side so it does not sit on that grip
            return QPointF(p2.x() + ux * GRIP_END_OFFSET_IN + nx * GRIP_END_OFFSET_IN,
                           p2.y() + uy * GRIP_END_OFFSET_IN + ny * GRIP_END_OFFSET_IN)
        if self.kind in ("box_l", "box_r"):
            # B left/right: on the frame edge, at the mid-ridge, out at the box
            # half-width (the valley when the frame is not clipped in)
            s = 0 if self.kind == "box_l" else 1
            box = r.box_half_in
            edge = (box[s] if box is not None else r._face_valley_perp(s)) or span[s]
            sign = 1.0 if s == 0 else -1.0
            ax, ay = along(0.5)
            return QPointF(ax + sign * nx * edge, ay + sign * ny * edge)
        # face_eave: on the face eave line, down-slope of the face by eo[0]
        return QPointF(p1.x() - ux * eo[0], p1.y() - uy * eo[0])

    def _dormer_pos_shed(self, ux, uy, nx, ny, p1, p2, span, eo) -> QPointF:
        """SHED grip positions. A shed's `p1..p2` is the HIGH back edge across
        the WIDTH (axis `u`); the plane falls over the DEPTH (`span[0]`) along
        `+n` to the low FACE. The gable `_dormer_pos` reads `p1..p2` as the
        DEPTH, so every knob there lands rotated 90deg -- this lays them out in
        the shed frame instead, each in its control role (DORMER_CONROLS.md):
        C walls = the two end cheeks, D face = the front (low) edge, E eaves =
        the side overhangs past the cheeks, F face eave = the front overhang,
        B frame = the footprint box, A = the high-edge/seam centre."""
        r = self.roof
        depth = span[0]
        oh = r._overhang_in                                # F: the FACE overhang
        cx, cy = (p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0   # seam centre
        fx, fy = cx + nx * depth, cy + ny * depth                   # face centre
        if self.kind == "wall_l":                          # C: the p1-end cheek
            return QPointF(p1.x() + nx * depth / 2.0, p1.y() + ny * depth / 2.0)
        if self.kind == "wall_r":                          # C: the p2-end cheek
            return QPointF(p2.x() + nx * depth / 2.0, p2.y() + ny * depth / 2.0)
        if self.kind == "setback":                         # D: the FACE (front edge)
            return QPointF(fx, fy)
        if self.kind == "face_eave":                       # F: beyond the face
            return QPointF(fx + nx * oh[0], fy + ny * oh[0])
        if self.kind == "soffit_l":                        # E: side eave past p1 cheek
            return QPointF(p1.x() - ux * eo[0] + nx * depth * 0.68,
                           p1.y() - uy * eo[0] + ny * depth * 0.68)
        if self.kind == "soffit_r":                        # E: side eave past p2 cheek
            return QPointF(p2.x() + ux * eo[1] + nx * depth * 0.68,
                           p2.y() + uy * eo[1] + ny * depth * 0.68)
        if self.kind == "box_top":                         # B: grow depth, past the
            # face eave (orange sits at oh[0]; keep this one clear of it)
            d2 = oh[0] + GRIP_END_OFFSET_IN
            return QPointF(fx + nx * d2, fy + ny * d2)
        if self.kind == "box_l":                           # B: face-left corner
            return QPointF(p1.x() + nx * depth, p1.y() + ny * depth)
        # box_r: face-right corner
        return QPointF(p2.x() + nx * depth, p2.y() + ny * depth)

    def _view_scale(self) -> float:
        sc = self.scene()
        if sc and sc.views():
            return max(sc.views()[0].transform().m11(), 1e-6)
        return 1.0

    def _hit_half(self) -> float:
        return max(self.SIZE, self.HIT_PX / self._view_scale())

    def boundingRect(self) -> QRectF:
        # 0279: the ridge grip's diamond (1.4 x SIZE) plus its pen
        r = max(self._hit_half(), self.SIZE * 1.4) + 3.0
        return QRectF(-r, -r, 2.0 * r, 2.0 * r)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if not _roof_hittable(self.roof) or not self.isVisible():
            return path            # same "shown, not editable" reasoning
        h = self._hit_half()
        path.addRect(QRectF(-h, -h, 2.0 * h, 2.0 * h))
        return path

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        s = self.SIZE
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        painter.setPen(QPen(self._COLORS.get(self.kind, QColor(0, 120, 215)), 1.5))
        if self.kind == "ridge":
            d = s * 1.4
            painter.drawPolygon(QPolygonF([QPointF(0, -d), QPointF(d, 0),
                                           QPointF(0, d), QPointF(-d, 0)]))
        else:
            painter.drawRect(QRectF(-s, -s, 2.0 * s, 2.0 * s))

    def apply_drag(self, scene_pt: QPointF):
        # 0450: on a PARAMETRIC dormer the drag edits the geometry, then the
        # state is read back from it -- otherwise the next rebuild re-derives
        # the geometry from the (unchanged) state and the drag is lost.
        self.roof.edit_geometry_then_resync(lambda: self._dispatch_drag(scene_pt))

    def _dispatch_drag(self, scene_pt: QPointF):
        if self.kind == "eave_l":
            self.roof.drag_eave(0, scene_pt)
        elif self.kind == "eave_r":
            self.roof.drag_eave(1, scene_pt)
        elif self.kind == "end_0":
            (self.roof.drag_gable_end if self.roof._is_plain_gable()
             else self.roof.drag_end)(0, scene_pt)
        elif self.kind == "end_1":
            (self.roof.drag_gable_end if self.roof._is_plain_gable()
             else self.roof.drag_end)(1, scene_pt)
        elif self.kind == "wall_l":
            self.roof.drag_wall(0, scene_pt)
        elif self.kind == "wall_r":
            self.roof.drag_wall(1, scene_pt)
        elif self.kind == "soffit_l":
            self.roof.drag_soffit(0, scene_pt)
        elif self.kind == "soffit_r":
            self.roof.drag_soffit(1, scene_pt)
        elif self.kind == "setback":
            self.roof.drag_setback(scene_pt)
        elif self.kind == "face_eave":
            self.roof.drag_face_eave(scene_pt)
        elif self.kind == "box_top":
            self.roof.drag_box_top(scene_pt)
        elif self.kind == "box_l":
            self.roof.drag_box_side(0, scene_pt)
        elif self.kind == "box_r":
            self.roof.drag_box_side(1, scene_pt)
        elif self.kind == "end_oh_0":
            self.roof.drag_end_overhang(0, scene_pt)
        elif self.kind == "end_oh_1":
            self.roof.drag_end_overhang(1, scene_pt)
        else:                                       # the ridge grip moves the ridge
            self.roof.drag_ridge(scene_pt)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            hold_roof_clips(self.scene(), True)      # R6.b: compose at release
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._dragging:
            self.apply_drag(e.scenePos())
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging and e.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.apply_drag(e.scenePos())
            hold_roof_clips(self.scene(), False)     # ...once, here
            e.accept()
        else:
            super().mouseReleaseEvent(e)


class RoofEndMarkerItem(QGraphicsItem):
    """One marker per roof, snapping to either ridge end (0140-ruling.md
    sec1); a Qt CHILD of its `RoofItem` (parent sits at (0,0), so the
    marker's local position IS the scene position, same convention the
    parent itself uses).

    Plain click/drag moves it between the two ridge ends -- release snaps
    to whichever end is nearer, never a free position (§1: "which end
    persists in the roof object", a binary choice, not a coordinate).
    Right-click OR double-click opens the End-On dialog -- the first of
    its "two doors"; `RoofItem.contextMenuEvent` is the second. (A plain
    double-click with no override still reaches `mousePressEvent` twice,
    per Qt's own default -- giving it real behaviour instead of leaving
    that second press ambiguous is what closes off a wall underneath ever
    mistaking it for the start of a new ridge; see `_hit_radius`.)

    THE HIT REGION IS VIEW-SCALED, not a fixed scene-space radius -- same
    convention `FurnishingItem`'s rotator handle already uses
    (`_view_scale`/`HANDLE_PX`, items.py), for the same reason: a small
    handle sized in plan inches shrinks to a few PIXELS at any zoom out
    past a room or two, and a click or the second half of a double-click
    that misses by a couple of pixels used to fall through to the
    ridge-sketch tool's own press handler -- which, if it then landed on
    a wall, could misread as an eaves pick for an accidentally-started
    zero-length ridge, corrupting `span_in` toward zero and reading back
    as a near-90deg pitch. Caught from Patrick's own report, not a test."""

    RADIUS = 6.0             # the drawn glyph, in scene inches
    HIT_PX = 14.0             # the CLICKABLE radius, in view pixels

    def __init__(self, roof: RoofItem):
        super().__init__(roof)
        self.roof = roof
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(WALL_Z + 2)        # above the ridge it marks
        self.setToolTip("Roof end marker -- drag to the other ridge end, "
                        "double-click for heights, right-click to edit, "
                        "delete or outline")
        self._dragging = False
        self.sync_position()

    def sync_position(self):
        self.prepareGeometryChange()
        # a DORMER's marker sits at its APEX (p2 -- where the ridge meets the
        # host), the point that names the dormer; marker_end stays 0 (its face
        # is still p1 for the standing rule and openings)
        if self.roof.is_dormer():
            self.setPos(self.roof.p2)
        else:
            self.setPos(self.roof.p2 if self.roof.marker_end else self.roof.p1)

    def _view_scale(self) -> float:
        sc = self.scene()
        if sc and sc.views():
            return max(sc.views()[0].transform().m11(), 1e-6)
        return 1.0

    def _hit_radius(self) -> float:
        return max(self.RADIUS, self.HIT_PX / self._view_scale())

    def boundingRect(self) -> QRectF:
        r = self._hit_radius() + 2.0
        return QRectF(-r, -r, 2.0 * r, 2.0 * r)

    def shape(self) -> QPainterPath:
        if not _roof_hittable(self.roof):
            return QPainterPath()   # same "shown, not editable" reasoning
        path = QPainterPath()
        path.addEllipse(QPointF(0.0, 0.0), self._hit_radius(), self._hit_radius())
        return path

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ghost = floor_display_mode(self.roof.floor) != "active"
        fill = FLOOR_GHOST if ghost else QColor(0, 120, 215)
        painter.setBrush(QBrush(fill))
        painter.setPen(QPen(QColor(255, 255, 255), 1.5))
        painter.drawEllipse(QPointF(0.0, 0.0), self.RADIUS, self.RADIUS)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._dragging:
            self.setPos(e.scenePos())
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging and e.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            d1 = QLineF(e.scenePos(), self.roof.p1).length()
            d2 = QLineF(e.scenePos(), self.roof.p2).length()
            self.roof.marker_end = 0 if d1 <= d2 else 1
            self.sync_position()
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        # the blue dot's own menu (Patrick, 2026-11): edit, delete, and an
        # "outline" that highlights the footprint this roof governs -- so a
        # dot in a crowded plan can be read. The roof body carries the same
        # menu (`RoofItem.contextMenuEvent`); double-click still opens the
        # dialog straight.
        roof = self.roof
        menu = QMenu()
        move_actions = {}
        a_windows = None
        if roof.is_dormer():
            a_edit = menu.addAction("Edit dormer…")
            if roof.is_parametric_dormer():
                a_windows = menu.addAction("Edit windows…")
            a_del = menu.addAction("Delete dormer")
            # P3 (0295 §1, 0296 §1): move the dormer between its two legal
            # levels -- the host's and the one directly above. Only EXISTING
            # levels; on a one-layer plan nothing to move to, so disabled with
            # the note (0296 §1). The current level is ticked.
            legal = legal_dormer_levels(roof)
            sub = menu.addMenu("Move to level")
            if len(legal) <= 1:
                sub.setEnabled(False)
                sub.setTitle(f"Move to level (add a level above '{roof.floor}' first)")
            else:
                for lv in legal:
                    a = sub.addAction(lv)
                    a.setCheckable(True)
                    a.setChecked(lv == roof.floor)
                    if lv != roof.floor:
                        move_actions[a] = lv
        else:
            a_edit = menu.addAction("Roof parameters…")
            a_del = menu.addAction("Delete roof")
        a_outline = menu.addAction(
            "Hide outline" if getattr(roof, "_show_outline", False) else "Show outline")
        chosen = menu.exec(e.screenPos())
        if chosen is None:
            e.accept()
            return
        if chosen is a_edit:
            roof.open_dormer_editor()
        elif chosen is a_windows:
            roof.open_parametric_dialog(show_windows=True)  # the merged Windows tab
        elif chosen is a_del:
            roof.remove_with_dormers()
        elif chosen is a_outline:
            roof.toggle_outline()
        elif chosen in move_actions:
            v = roof._view()
            if v is not None:
                v.win.move_dormer_to_level(roof, move_actions[chosen])
        e.accept()

    def mouseDoubleClickEvent(self, e):
        # Qt's own default (unless overridden) re-delivers a double-click
        # as a second mousePressEvent -- defined here as "open the
        # dialog" instead, so it is never ambiguous with a drag.
        self._dragging = False
        if e.button() == Qt.MouseButton.LeftButton:
            self.roof.open_dormer_editor()
        e.accept()


class DormerWindowItem(QGraphicsItem):
    """P5 §2 (0294 §2): one of a dormer's OWN face windows, as a hit-testable
    plan band -- the SECOND ROW. A Qt CHILD of its `RoofItem` (like the grips and
    the marker), reconciled with `openings` by `RoofItem.sync_windows`. It draws a
    band PARALLEL to the face, offset to the UP-SLOPE side (into the dormer) by
    half the face wall's thickness plus a fixed screen gutter, so it never lies on
    the house wall's own storey window below; two short ties say "this face". Its
    mark is CATEGORICAL (a dashed outline with a small gable triangle at its
    centre, in dormer blue), not a weight on the shared face line. A face on NO
    wall (set-back) still reads as the dormer's row, just inside the face.

    Drag ALONG the face moves the anchor offset (snapped, never across); the
    width, sill, head and kind are the End-On dialog's, reached by a double-click.
    Drawn and hittable only while the dormer's level is active and roofs are
    editable (`_roof_hittable`); ghosted with the dormer otherwise."""

    GUTTER_PX = 11.0        # screen gap from the face line to the band
    BAND_HALF_PX = 4.0      # the band's half-thickness, view pixels
    GLYPH_PX = 5.0          # the gable triangle's half-size, view pixels
    HIT_PX = 7.0            # clickable half-thickness, view pixels

    def __init__(self, roof, opening_id):
        super().__init__(roof)
        self.roof = roof
        self.opening_id = opening_id
        self.setZValue(WALL_Z + 1.2)        # above the roof, below the grips/marker
        self._dragging = False
        self._a = self._b = None            # the band ends, scene coords
        self._fa = self._fb = None          # the face ends (for the ties)
        # 0484: the same item serves a dormer face window and a plain roof's own
        # gable window -- name it for what it is.
        what = ("Dormer face window" if roof.is_dormer()
                else "Roof gable window")
        self.setToolTip(f"{what} -- drag along the end to move it; "
                        "double-click to edit its size and sill")
        self.sync_geometry()

    def opening(self):
        for o in (getattr(self.roof, "openings", None) or []):
            if o.get("id") == self.opening_id:
                return o
        return None

    def _view_scale(self) -> float:
        sc = self.scene()
        if sc and sc.views():
            return max(sc.views()[0].transform().m11(), 1e-6)
        return 1.0

    def _offset_in(self) -> float:
        return EXTERIOR_T / 2.0 + self.GUTTER_PX / self._view_scale()

    def sync_geometry(self):
        """Recompute the band from the opening's wall span (face OR a cheek) and
        an inward offset. Leaves the ends None (and nothing drawn/hit) when the
        opening is gone or off its wall -- `sync_windows` then drops the item."""
        self.prepareGeometryChange()
        o = self.opening()
        span = self.roof.wall_window_span(o) if o is not None else None
        if span is None:
            self._a = self._b = self._fa = self._fb = None
            return
        fa, fb = span
        # offset INWARD, perpendicular to THIS wall, toward the dormer centre --
        # so a cheek window steps into the dormer off its cheek, not the face's
        # up-slope direction (which only suits the face).
        dx, dy = fb.x() - fa.x(), fb.y() - fa.y()
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        cen = self.roof._window_interior_point()
        mx, my = (fa.x() + fb.x()) / 2.0, (fa.y() + fb.y()) / 2.0
        if nx * (cen.x() - mx) + ny * (cen.y() - my) < 0:
            nx, ny = -nx, -ny
        off = self._offset_in()
        self._fa, self._fb = fa, fb
        self._a = QPointF(fa.x() + nx * off, fa.y() + ny * off)
        self._b = QPointF(fb.x() + nx * off, fb.y() + ny * off)

    def _band_poly(self, half) -> QPolygonF:
        a, b = self._a, self._b
        dx, dy = b.x() - a.x(), b.y() - a.y()
        ln = math.hypot(dx, dy) or 1.0
        ox, oy = -dy / ln * half, dx / ln * half     # perpendicular, scene
        return QPolygonF([QPointF(a.x() + ox, a.y() + oy), QPointF(b.x() + ox, b.y() + oy),
                          QPointF(b.x() - ox, b.y() - oy), QPointF(a.x() - ox, a.y() - oy)])

    def boundingRect(self) -> QRectF:
        if self._a is None:
            return QRectF()
        half = max(self.BAND_HALF_PX, self.HIT_PX) / self._view_scale() + self.GLYPH_PX / self._view_scale()
        pts = [self._a, self._b, self._fa, self._fb]
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        return QRectF(min(xs) - half - 2, min(ys) - half - 2,
                      max(xs) - min(xs) + 2 * half + 4, max(ys) - min(ys) + 2 * half + 4)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self._a is None or not _roof_hittable(self.roof):
            return path                              # shown, not editable
        path.addPolygon(self._band_poly(self.HIT_PX / self._view_scale()))
        path.closeSubpath()
        return path

    def paint(self, painter, option, widget=None):
        if self._a is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ghost = floor_display_mode(self.roof.floor) != "active"
        ink = FLOOR_GHOST if ghost else QColor(37, 99, 235)    # dormer blue
        vs = self._view_scale()
        half = self.BAND_HALF_PX / vs
        # the two ties, face -> band (so the row is read as "this face")
        painter.setPen(QPen(ink, 1.0, Qt.PenStyle.SolidLine))
        painter.drawLine(self._fa, self._a)
        painter.drawLine(self._fb, self._b)
        # the band: a dashed outline, a faint fill
        poly = self._band_poly(half)
        fill = QColor(ink)
        fill.setAlpha(45)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        painter.drawPolygon(poly)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(ink, 1.2, Qt.PenStyle.DashLine))
        painter.drawPolygon(poly)
        # the categorical mark: a small gable triangle at the band's centre
        cx = (self._a.x() + self._b.x()) / 2.0
        cy = (self._a.y() + self._b.y()) / 2.0
        g = self.GLYPH_PX / vs
        painter.setPen(QPen(ink, 1.2, Qt.PenStyle.SolidLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF([QPointF(cx - g, cy + g * 0.7),
                                       QPointF(cx, cy - g),
                                       QPointF(cx + g, cy + g * 0.7)]))

    # -- editing -----------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and _roof_hittable(self.roof):
            self._dragging = True
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not self._dragging:
            super().mouseMoveEvent(e)
            return
        o = self.opening()
        line = self.roof._window_wall_line(o) if o else None
        if o is None or line is None:
            e.accept()
            return
        fa, fb = line
        dx, dy = fb.x() - fa.x(), fb.y() - fa.y()
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        try:
            w, _h = parse_wwhh(o["code"])
        except (KeyError, ValueError, TypeError):
            w = 0.0
        # project the cursor onto this wall; the window CENTRES on it, snapped,
        # its left edge clamped to the wall (0294 §2: along, never across)
        s = (e.scenePos().x() - fa.x()) * ux + (e.scenePos().y() - fa.y()) * uy
        u0 = wall_snap_len(s - w / 2.0)
        u0 = max(0.0, min(length - w, u0))
        anchor = dict(o.get("anchor", {}) or {})
        frm = anchor.get("from", "v1")
        if frm == "v2":
            anchor["offset_in"] = length - u0 - w
        elif frm == "center":
            anchor["offset_in"] = (u0 + w / 2.0) - length / 2.0
        else:
            anchor["offset_in"] = u0
        o["anchor"] = anchor
        self.roof.rebuild()                 # re-syncs this item's geometry too
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._dragging and e.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            v = self.roof._view()
            if v is not None and hasattr(v, "win"):
                v.win._commit_if_changed()  # the settled gesture is the undo step
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self._dragging = False
        if e.button() == Qt.MouseButton.LeftButton:
            self.roof.open_end_on_dialog(select_opening=self.opening_id)
        e.accept()

    def contextMenuEvent(self, e):
        if not _roof_hittable(self.roof):
            return
        menu = QMenu()
        a_edit = menu.addAction("Edit window…")
        a_dup = menu.addAction("Duplicate window")
        a_del = menu.addAction("Delete window")
        chosen = menu.exec(e.screenPos())
        if chosen is a_edit:
            self.roof.open_end_on_dialog(select_opening=self.opening_id)
        elif chosen is a_dup:
            self._duplicate()
        elif chosen is a_del:
            self._delete()
        e.accept()

    def _commit(self):
        self.roof.rebuild()
        v = self.roof._view()
        if v is not None and hasattr(v, "win"):
            v.win._commit_if_changed()

    def _duplicate(self):
        o = self.opening()
        if o is None:
            return
        from floorplanner.dialogs import _mint_opening_id  # late: cycle guard
        clone = dict(o)
        clone["anchor"] = dict(o.get("anchor", {}) or {})
        clone["id"] = _mint_opening_id()
        # nudge it a foot along the face so the copy is visible, not stacked
        anchor = clone["anchor"]
        anchor["offset_in"] = float(anchor.get("offset_in", 0.0)) + 12.0
        self.roof.openings = list(self.roof.openings) + [clone]
        self._commit()

    def _delete(self):
        o = self.opening()
        if o is None:
            return
        self.roof.openings = [x for x in self.roof.openings if x is not o]
        self._commit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._delete()
            e.accept()
        else:
            super().keyPressEvent(e)
