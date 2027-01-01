"""Wall graphics items (WallItem/OpeningItem) and the wall-network
algorithms: spatial indices, coalescing, welding, fracturing, junction
clipping, and the full-scene rebuild.

rebuild_all_walls() refreshes rooms and a couple of WallItem actions touch
room binding; those are LATE imports from floorplanner.rooms so this module
stays importable before rooms (which imports this one)."""
from floorplanner import labels as _labels   # 0265: one session-label mint
import math
from collections import namedtuple

from PyQt6 import sip
from PyQt6.QtCore import *  # noqa: F401
from PyQt6.QtGui import *  # noqa: F401
from PyQt6.QtWidgets import *  # noqa: F401

from floorplanner.config import *  # noqa: F401
from floorplanner.design.validate import STD_T   # D73: the one thickness table

from floorplanner.design.topology import (
    ON_SEG_TOL, GraphView, OpeningView, WallView, bucket_reach, line_bucket,
    plan_merge_collinear, plan_split_edge,
)
from floorplanner.geometry import *  # noqa: F401
from floorplanner.vertex import Vertex

#: The wall types a user may set, in menu order, with their labels.  The KEYS
#: are the document's `wall.type` enum (P0.7) -- this list exists to order and
#: name them, never to define them, so a type added to the schema and left out
#: here is unsettable rather than silently renamed.
#: The landscape types: they carry no finishes and admit only gates (I7).
LANDSCAPE_TYPES = ("railing", "fence", "hedge", "retaining")

WALL_TYPE_LABELS = [
    ("exterior", "Exterior wall"), ("interior", "Interior wall"),
    # `partition` divides rooms in plan but builds no 3D volume; `beam` is a
    # ceiling beam in 3D that does NOT divide a room (2026-11, Patrick).
    ("partition", "Partition"), ("beam", "Beam"), ("railing", "Railing"),
    ("fence", "Fence"), ("hedge", "Hedge"), ("retaining", "Retaining wall"),
]

#: DECORATION ALONG THE RUN -- the second channel (D74).
#:
#: THICKNESS CANNOT CARRY IDENTITY, and the first cut of settable wall types
#: asked it to. A fence and a railing are BOTH 2.0" because both really are
#: about two inches thick, so at working zoom they are the same drawing and no
#: amount of care in the table fixes that: **a channel committed to representing
#: a real quantity cannot also carry identity.** Thickness is spent on real
#: thickness -- `wall.thickness_in` is a document contract (D73) -- and `hedge`
#: and `retaining` only appeared to work because they genuinely ARE fatter.
#:
#: So the identity moves to what is drawn ALONG the run. Not colour and not
#: dash: dash is spoken for twice already (a floating room's boundary, and the
#: P4.5 fault signature) and colour is spoken for in 3D (`WALL_C`, a deliberate
#: 2D/3D asymmetry recorded in VIEWER_NOTES).
#:
#: `pitch` is the spacing along the run and `reach` the half-height of a tick or
#: the radius of a scallop, both in inches; `grey` is the ink level.
#:
#: THESE ARE DRAFTING CONVENTIONS, NOT A STANDARD. The numbers are meant to be
#: adjusted once they have been seen at working zoom -- **the channel is the
#: ruling, the values are not.** A type absent from this table draws plain,
#: which is why `retaining` is not here: it keeps thickness, and thickness
#: already works for it.
#:
#: THE VALUES WERE ALREADY ADJUSTED ONCE, BY LOOKING (`evidence/d74-*.png`, and
#: the render is why they exist). The first cut gave fence 12"/4.0 and railing
#: 6"/2.5, and at working zoom the two rendered as THE SAME LADDER differing
#: only in how fine it was -- a distinction you make by comparing, not one you
#: make at a glance. The check is "tell a fence from a railing WITHOUT
#: CLICKING", so the two axes the ruling names (closer, lighter) are pushed
#: until the textures separate, and the fence gains a FILLED POST at each tick:
#: which is what a post IS in plan, and what makes the two read as different
#: things rather than as two densities of the same thing.
#:
#: THE POST IS THE PART THAT ACTUALLY WORKS, and it is ruled IN (D74):
#: **IDENTITY NEEDS A CATEGORICAL CHANNEL, NOT A SCALAR ONE.** Pitch and weight
#: are scalars, and a scalar cannot separate two similar things -- which is the
#: same reason thickness failed one level up. Two ladders at different pitches
#: are one ladder at any zoom a person actually works at. Fill-versus-stroke has
#: no intermediate values, so it survives the glance. **Adjust the numbers
#: freely; do not remove the post.**
WallDecor = namedtuple("WallDecor", "form pitch reach grey post")

WALL_DECOR = {
    # regular perpendicular POST TICKS, each carrying its post
    "fence":   WallDecor("ticks", 16.0, 5.0, 45, 3.0),
    # closer and lighter, reading as RELATED BUT LIGHTER -- which is correct,
    # a railing and a fence are related and the drawing should say so
    "railing": WallDecor("ticks", 4.0, 2.0, 130, 0.0),
    # a SCALLOPED EDGE, bulging out along both sides
    "hedge":   WallDecor("scallop", 9.0, 4.5, 70, 0.0),
}

#: A GATE'S SWING ARC, lighter than a door's (D74).  A door's ink is
#: `QColor(20, 20, 20)`; the jambs stay that dark either way, so what separates
#: the two symbols is the WEIGHT OF THE ARC, which is the drafting convention.
GATE_INK = QColor(105, 105, 105)


SHARE_TOL = 0.6        # two ends this close ARE one corner (== vertex_weld_in)


class _DragVertex:
    """One corner being moved by a drag (P3.3): the vertex, where it started,
    and every wall end that references it.

    `ends` is resolved ONCE, at drag start, so the per-event cost is the size of
    the corner and not the size of the plan -- the view repaints everything on
    every change, so anything per-event that scales with the scene is the thing
    that stalls a big plan."""

    __slots__ = ("v", "orig", "ends", "edges")

    def __init__(self, vertex):
        self.v = vertex
        self.orig = QPointF(vertex.point())
        self.ends = []
        self.edges = []       # room OutlineEdges holding this same corner (P3.5)

    def apply(self, dx, dy):
        """Move the corner. Every end follows because it IS the corner."""
        self.v = self.v.relocated_to(QPointF(self.orig.x() + dx,
                                             self.orig.y() + dy))
        for w, attr in self.ends:
            w.set_end_vertex(attr, self.v)
        for e in self.edges:
            e.v = self.v


def nearest_wall_endpoint(scene, p: QPointF, tol: float, exclude=None):
    """Closest endpoint of any wall (other than `exclude`) within `tol`."""
    best, best_d = None, tol
    if scene is None:
        return None
    active = active_floor()
    for it in scene.items():
        if (isinstance(it, WallItem) and it is not exclude
                and it.floor == active):         # weld only to active-floor walls
            for q in (it.p1, it.p2):
                d = QLineF(p, q).length()
                if d < best_d:
                    best_d, best = d, QPointF(q)
    return best


def nearest_wall_body(scene, p: QPointF, tol: float, exclude=None,
                      exact=False):
    """Closest (wall, centreline point) within reach of `p`, or None.

    This is the fuse target for T-junctions: a wall end that stops at (or
    inside) the body of another wall snaps onto that wall's centreline so
    the two paint as one solid joint."""
    best, best_d = None, float("inf")
    if scene is None:
        return None
    active = active_floor()
    for it in scene.items():
        if (isinstance(it, WallItem) and it is not exclude
                and it.floor == active):         # weld only to active-floor walls
            length = it.length()
            if length < 1e-6:
                continue
            u = it.unit()
            s = (p.x() - it.p1.x()) * u.x() + (p.y() - it.p1.y()) * u.y()
            s = max(0.0, min(length, s))
            q = it.point_at(s)
            d = QLineF(p, q).length()
            # `exact` (0210-report.md): a GESTURE reaches `tol` and no further.
            # The default widens to the wall's own half thickness plus an
            # inch, which is 3.25in on an interior wall -- and that caught a
            # drawn end the 3in rule says is out of reach.
            reach = tol if exact else max(tol, it.t * 0.5 + 1.0)
            if d <= reach + 1e-9 and d < best_d:
                best_d, best = d, (it, QPointF(q))
    return best


def nearest_wall_body_point(scene, p: QPointF, tol: float, exclude=None):
    hit = nearest_wall_body(scene, p, tol, exclude)
    return hit[1] if hit is not None else None


class _WallIndex:
    """Per-rebuild spatial cache so each wall's rebuild() is O(local) instead
    of O(all walls): the corner fold (joined ends) + per-line buckets
    (coincident party walls).  Built once by rebuild_all_walls and passed to
    every wall; the exact predicates are unchanged, the index just narrows the
    candidate set to a guaranteed superset.

    P3.4 (iii) took the endpoint hash out: `joined_at` reads a `_CornerIndex`,
    so "is this end joined" is a DEGREE lookup rather than a 3x3 cell search,
    and it answers from the same fold that decides what one corner is
    everywhere else in this module. The LINE buckets stay, and stay here --
    they are a spatial index, not detection machinery -- but the bucketing
    POLICY does not: `topology.line_bucket` owns it, so this and the planner
    narrow candidates by one definition rather than two transcriptions."""

    def __init__(self, scene):
        items = [w for w in (scene.items() if scene is not None else [])
                 if isinstance(w, WallItem)]
        self.corners = _CornerIndex(items)   # every wall, open and grouped too
        self.lines = {}          # ("h"|"v", n) -> [walls on that line offset]
        self.diag = []           # non-axis-aligned real walls (rare)
        for w in items:
            if w.length() < 1e-6:
                continue
            b = line_bucket((w.p1.x(), w.p1.y()), (w.p2.x(), w.p2.y()))
            if b is None:
                self.diag.append(w)
            else:
                self.lines.setdefault(b, []).append(w)

    def joined_at(self, wall, attr) -> bool:
        return self.corners.joined(wall, attr)

    def coincident_candidates(self, wall, reach=1):
        b = line_bucket((wall.p1.x(), wall.p1.y()), (wall.p2.x(), wall.p2.y()))
        if b is None:                                  # diagonal query: rare
            return [w for ws in self.lines.values() for w in ws] + self.diag
        axis, n = b
        return [w for d in range(-reach, reach + 1)
                for w in self.lines.get((axis, n + d), ())] + self.diag


def coincident_walls(scene, wall, index=None, perp_tol=1.5):
    """Real walls that lie on (within `perp_tol` of) the same line as `wall` and
    overlap its span.  At the default 1.5" this finds the duplicate party walls
    on a shared boundary (so a plain wall opens for a coincident wall's door);
    coalescing passes the wider wall-snap grid so near-parallel walls merge.
    With perp_tol > the index buckets, pass index=None for a full scan."""
    if scene is None or wall.length() < 1e-6:
        return []
    u = wall.unit()
    length = wall.length()
    out = []
    if index is not None:
        reach = bucket_reach(perp_tol)
        cands = index.coincident_candidates(wall, reach)
    else:
        cands = scene.items()
    for w in cands:
        if not isinstance(w, WallItem) or w is wall \
                or w.length() < 1e-6 or w.scene() is None \
                or w.floor != wall.floor:        # coalesce stays on one floor
            continue
        wu = w.unit()
        if abs(wu.x() * u.y() - wu.y() * u.x()) > 0.02:        # not parallel
            continue
        d1 = abs((w.p1.x() - wall.p1.x()) * u.y()              # off the line?
                 - (w.p1.y() - wall.p1.y()) * u.x())
        d2 = abs((w.p2.x() - wall.p1.x()) * u.y()
                 - (w.p2.y() - wall.p1.y()) * u.x())
        if d1 > perp_tol or d2 > perp_tol:
            continue
        s1 = (w.p1.x() - wall.p1.x()) * u.x() + (w.p1.y() - wall.p1.y()) * u.y()
        s2 = (w.p2.x() - wall.p1.x()) * u.x() + (w.p2.y() - wall.p1.y()) * u.y()
        if max(s1, s2) > 0.5 and min(s1, s2) < length - 0.5:   # spans overlap
            out.append(w)
    return out


# ------------------------------------------------------ topology ops (P3.4)
# The SCENE half of the planner/applier split. The decision logic lives once,
# pure, in `design.topology`; everything here either feeds it a view of the live
# scene or executes the delta it returns. See that module's header for why this
# is neither "lift the scene to a Design" nor a scene-side reimplementation.

def _corner_at(pos, cells, cell, x, y, floor):
    """The existing corner key within SHARE_TOL of (x, y) on `floor`, or None."""
    ci, cj = round(x / cell), round(y / cell)
    best, best_d = None, SHARE_TOL
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for k in cells.get((floor, ci + di, cj + dj), ()):
                d = math.hypot(pos[k][0] - x, pos[k][1] - y)
                if d <= best_d:
                    best, best_d = k, d
    return best


class _CornerIndex:
    """Wall ends folded into CORNERS -- the vertex adjacency the task line asks
    for, and the single definition of "these ends are the same corner".

    Two ends are one corner when they hold the same `Vertex` OR sit within
    SHARE_TOL of each other. Both halves are needed and neither is redundant:
    identity is the real answer, but P3.1 is split-on-write and load
    deliberately does not weld, so most coincident ends in a loaded plan are
    still distinct objects and only position can see the corner. That second
    half is also, exactly, the 0.6" endpoint hash `_WallIndex` used to keep --
    which is why `joined_at` can move onto this without changing a pixel."""

    def __init__(self, walls):
        self.pos, self.anchor, self.of, self.walls_at = {}, {}, {}, {}
        self._cells, self._seen = {}, {}
        cell = max(SHARE_TOL, 1e-6)
        for w in walls:
            for attr in ("p1", "p2"):
                v = w.end_vertex(attr)
                key = self._seen.get(id(v))
                if key is None:
                    p = v.point()
                    key = _corner_at(self.pos, self._cells, cell,
                                     p.x(), p.y(), w.floor)
                    if key is None:
                        key = len(self.pos)
                        self.pos[key] = (p.x(), p.y())
                        self.anchor[key] = v
                        self._cells.setdefault(
                            (w.floor, round(p.x() / cell),
                             round(p.y() / cell)), []).append(key)
                    self._seen[id(v)] = key
                self.of[(id(w), attr)] = key
                self.walls_at.setdefault(key, []).append(w)

    def joined(self, wall, attr) -> bool:
        """True when another wall meets `wall` at this end -- a degree query,
        where `_WallIndex` ran a 3x3 cell search per call."""
        return len(self.walls_at.get(self.of.get((id(wall), attr)), ())) > 1

    def vertex_at(self, p, floor):
        """The corner `Vertex` at scene point `p` on `floor`, or None -- the
        point-keyed lookup a room outline needs to adopt the corner its walls
        already meet at (P3.5)."""
        key = _corner_at(self.pos, self._cells, max(SHARE_TOL, 1e-6),
                         p.x(), p.y(), floor)
        return self.anchor.get(key) if key is not None else None


def graph_from_scene(scene, floor=None):
    """A `GraphView` of the live wall network for `design.topology`'s planners.

    THE CORNERS ARE THE VERTEX ADJACENCY the task line calls for: two ends
    holding the same `Vertex` object are one corner, and ends within SHARE_TOL
    of one another are folded into one corner for planning. The fold is not a
    concession -- P3.1 is split-on-write and P3.3 shares only the corners a drag
    touches, so most coincident ends in a loaded plan are still distinct
    objects. Folding by position is what lets the planner see the corner that is
    physically there; the applier then makes it real, by adopting one `Vertex`.

    `floor=None` views every floor at once. Level is part of the planner's
    grouping key, so floors stay apart there rather than by one pass per floor.

    GROUPED WALLS ARE IN THE VIEW SINCE P4.5, and the exclusion that used to
    sit here was load-bearing for exactly one reason: a grouped wall was a
    COPY, so admitting it would have doubled every edge the copy shadowed.
    With `duplicate_wall` dead a grouped wall IS a plan wall, and the same
    line inverts in meaning -- it stops preventing duplicates and starts
    hiding real geometry from the one view the planner reasons over. A
    planner that cannot see a wall produces a plan that disagrees with the
    scene, which is F1 and F2 rebuilt by hand.

    THIS IS VISIBILITY ONLY. What the planner may DO with a grouped wall is
    governed separately, by `merge_wall` and `weld_scene`, and those still
    refuse -- so the state after this change is coherent: complete
    information, no new action. (Working agreement: retire visibility before
    permission.)"""
    if scene is None:
        return GraphView([], {}, {})
    walls = sorted((w for w in scene.items()
                    if isinstance(w, WallItem)
                    and w.length() > 1e-6
                    and (floor is None or w.floor == floor)),
                   key=lambda w: (w.p1.x(), w.p1.y(), w.p2.x(), w.p2.y(),
                                  w.wall_type))
    corners = _CornerIndex(walls)
    views = [WallView(w, w.floor, corners.of[(id(w), "p1")],
                      corners.of[(id(w), "p2")], w.wall_type,
                      tuple(OpeningView(i, op.s, op.width, (op.kind, op.code),
                                        op.anchor_from())
                            for i, op in enumerate(w.openings)))
             for w in walls]
    return GraphView(views, corners.pos, corners.anchor)


def _adopt_end(wall, attr, vertex, xy):
    """Put a merged end on the corner the plan named -- REAL SHARING, which is
    what coalesce never created -- or, when the plan named none, move it to the
    planned coordinate. The second case splits on write, correctly: that end is
    landing where no corner was."""
    if vertex is not None:
        if wall.end_vertex(attr) is not vertex:
            wall.set_end_vertex(attr, vertex)
        return
    wall.detach_end(attr, QPointF(xy[0], xy[1]))


def apply_merge_plan_to_scene(scene, plan, rebuild=True):
    """Execute a merge delta on the live items, touching ONLY what it names.

    No full-plan rebuild, so selection, in-flight drag state, group membership
    and the P3.1 uids all survive -- the property that disqualified
    lift-to-Design-and-apply-back. Returns the surviving walls."""
    survivors = []
    for m in plan:
        surv = m.survivor
        if sip.isdeleted(surv) or surv.scene() is not scene:
            continue
        # openings are read off the PRE-merge geometry, before anything moves
        specs = []
        for po in m.openings:
            src = po.wall
            if sip.isdeleted(src) or po.index >= len(src.openings):
                continue
            op = src.openings[po.index]
            specs.append((op if src is surv else None, op.kind, op.code,
                          po.s, op.data()))
        rooms = list(surv.rooms)               # the survivor borders them all
        for w in m.absorbed:
            if sip.isdeleted(w):
                continue
            for r in w.rooms:
                if r not in rooms:
                    rooms.append(r)
            for r in list(w.rooms):
                r.unbind_wall(w)
            if w.scene() is not None:
                scene.removeItem(w)
        _adopt_end(surv, "p1", m.v1, m.p1)
        _adopt_end(surv, "p2", m.v2, m.p2)
        keep = []
        for op, kind, code, s, data in specs:
            if op is not None:                 # the survivor's own: it rides on
                op.s = s
                keep.append(op)
                continue
            try:
                new = OpeningItem(surv, kind, code, s)
            except ValueError as exc:          # wider than the merged wall
                report_opening_failure(surv.scene(), surv, kind, code, s,
                                       f"{exc} (merging collinear walls)")
                continue
            new.adopt(data)
            keep.append(new)
        for op in surv.openings:               # deduped away (defect 9)
            if op not in keep and not sip.isdeleted(op):
                op.setParentItem(None)
                if op.scene() is not None:
                    scene.removeItem(op)
        surv.openings = keep
        # THE OUTLINE DECIDES WHICH WALLS ARE A ROOM'S -- register row 36,
        # fixed at source at P4.5. This rebind used to be unconditional: every
        # room that bordered an ABSORBED wall was bound to the survivor,
        # whether or not the survivor ran along any edge that room actually
        # has. A room 5" from the survivor's line came away bound to a wall no
        # outline edge named -- binding without naming -- and the wall then
        # rode out with the room on the next extract until step 1b started
        # releasing it.
        #
        # That release is a NET UNDER THE HOLE, not a closed hole: every time
        # the producer's surface widened (a grouped wall may merge since
        # P4.5(7)) the net's coverage became a fresh question. Closing it here
        # retires the question. And the condition is not invented for the
        # occasion -- it is the thesis this phase has enforced everywhere
        # else (`room_walls()` over `bounding_walls()`, the outline as the
        # single answer to which walls are a room's). This rebind was the last
        # site holding a different answer.
        from floorplanner.rooms import _wall_spans_segment  # late (cycle)
        for r in rooms:
            corners = r.corners or []
            n = len(corners)
            if n and not any(_wall_spans_segment(surv, corners[i],
                                                 corners[(i + 1) % n])
                             for i in range(n)):
                continue                   # spans no edge this room has
            r.bind_wall(surv)
        survivors.append(surv)
        if rebuild:
            surv.rebuild()
    return survivors


def merge_collinear_scene(scene, floor=None, perp_tol=None, max_passes=6):
    """Merge every collinear run in the scene -- P3.4's replacement for
    coalesce, and the same planner `design.topology.merge_collinear` runs, so a
    scene and its document merge identically by construction.

    `perp_tol` defaults to the wall-snap grid, which is the tolerance coalesce
    used and therefore exactly the set of duplicates the editor has always
    cleaned up. Returns the number of walls absorbed."""
    if scene is None:
        return 0
    if perp_tol is None:
        perp_tol = SETTINGS.get("wall_snap_in", WALL_SNAP_DEFAULT)
    absorbed = 0
    for _ in range(max_passes):                # runs are maximal; a fuse only
        plan = plan_merge_collinear(graph_from_scene(scene, floor),
                                    perp_tol=perp_tol)
        if not plan:
            break
        apply_merge_plan_to_scene(scene, plan)
        absorbed += sum(len(m.absorbed) for m in plan)
    return absorbed


def share_coincident_ends(scene, floor=None):
    """Fold wall ends that already sit at the same point onto ONE `Vertex`.

    THE HALF `weld_all` NEVER HAD. A welded corner used to be two coordinates
    that happened to agree -- which is exactly what P3.3's drag then had to
    rediscover by scanning, at every press. "What counts as one corner" is
    decided by `graph_from_scene`'s fold, so this module has one definition of
    it and not two.

    Adopting a corner can move an end by up to SHARE_TOL (0.6"). That is the
    schema's own `vertex_weld_in`: at or below it two points ARE one vertex, so
    by the document's own definition nothing moved (P2.1's noise-floor rule).
    Returns the number of ends rebound."""
    view = graph_from_scene(scene, floor)
    rebound = 0
    for wv in view.walls:
        for attr, key in (("p1", wv.v1), ("p2", wv.v2)):
            anchor = view.anchor.get(key)
            if anchor is not None and wv.key.end_vertex(attr) is not anchor:
                wv.key.set_end_vertex(attr, anchor)
                rebound += 1
    return rebound


def split_body_landings(scene, floor=None, max_passes=6):
    """Split every wall on which another wall's END lands -- the split rule's
    second half, applied plan-wide rather than at one drag's press.

    A pass splits each wall at most once, so it iterates. A landing inside a
    doorway is declined by `split_wall_at` (P3.6's case) and stays unsplit.
    Returns the number of splits made."""
    made = 0
    for _ in range(max_passes):
        view = graph_from_scene(scene, floor)
        plans, done = [], set()
        for wv in view.walls:
            if id(wv.key) in done:
                continue
            for key, p in view.pos.items():
                if key in (wv.v1, wv.v2):
                    continue
                sp = plan_split_edge(view, wv.key, p[0], p[1])
                if sp is not None and not sp.straddled:
                    plans.append(sp)
                    done.add(id(wv.key))
                    break
        if not plans:
            break
        for sp in plans:
            if apply_split_plan_to_scene(scene, sp) is not None:
                made += 1
    return made


def _axis_aligned(u) -> bool:
    """Does the unit vector `u` run along a coordinate axis? A6's landing
    rule applies only there; an angled wall has no single grid coordinate
    to land on (and is out of A6 by Patrick's word, 0205-report.md)."""
    return abs(u.x()) < 1e-9 or abs(u.y()) < 1e-9


def _snap_wall_ends(scene, wall, tol=JOIN_TOL):
    """Move each free end of `wall` onto a nearby wall's end, or onto the body
    of a wall it stops on (T-junction), within JOIN_TOL. Never grows a wall
    toward a far one -- if it doesn't reach, the gap is left for the user.

    Lifted from `WallItem.join_endpoints` (P3.4 (iii)) so that method can be
    retired. It stays a COORDINATE snap on purpose: closing a 9" gap is a
    geometry repair, not topology, and it is the only way a drawn or
    pixel-extracted plan closes its junctions at all. The topology follows in
    `share_coincident_ends`, once the ends actually coincide.

    `tol` is JOIN_TOL for the explicit passes. A GESTURE passes
    `GESTURE_WELD_IN` (A6, 0207-report.md sec4.3): under one grid step, so an
    end released 6in short of another is left there -- a reveal -- where
    9in used to pull it shut."""
    moved = 0
    for attr, other in (("p1", "p2"), ("p2", "p1")):
        p = getattr(wall, attr)
        q = nearest_wall_endpoint(scene, p, tol + 1e-9, exclude=wall)
        if q is None:
            hit = nearest_wall_body(scene, p, tol, exclude=wall,
                                    exact=tol < JOIN_TOL)
            if hit is not None:
                target, q = hit
                ip = axis_wall_intersection(target, getattr(wall, other), p)
                if ip is not None and QLineF(ip, p).length() <= tol * 2:
                    q = ip
        if q is not None:
            if QLineF(q, p).length() > 1e-9:
                moved += 1
            wall.detach_end(attr, q)
    return moved


def weld_wall_ends(scene, wall, rebuild=True, tol=JOIN_TOL):
    """Weld ONE wall's ends -- P3.4 (iii)'s replacement for
    `WallItem.join_endpoints`, called on draw release.

    Snap, then SHARE: once the geometry lands, the ends that are now coincident
    are folded onto one `Vertex`, so a drawn corner is topology from the moment
    it is drawn rather than two coordinates a later drag must rediscover.

    Deliberately does NOT split a wall whose body this end landed on, though
    the machinery is right here. That is a real edit to a wall the user did not
    touch, and making it silently on every draw is a wider blast radius than a
    call-site migration should have. It belongs to the EXPLICIT pass
    (`normalize_walls`) -- and a drag makes it at press anyway (P3.4 (ii))."""
    if scene is None or wall is None or wall.scene() is None:
        return
    _snap_wall_ends(scene, wall, tol)
    share_coincident_ends(scene, wall.floor)
    if rebuild:
        wall.rebuild()


def weld_scene(scene, max_passes=6):
    """Weld the whole plan -- P3.4 (iii)'s replacement for `weld_all`.

    Two stages, deliberately different kinds of thing: the GEOMETRY snap that
    closes gaps (iterated to a fixed point, as `weld_all` was, so a welded plan
    doesn't move on a further pass), then the TOPOLOGY `weld_all` had no way to
    do -- folding the now-coincident ends onto one vertex.

    IT DOES NOT SPLIT BODY LANDINGS, and that is the same rule `weld_wall_ends`
    follows: splitting is an edit to a wall the user did not touch, so it
    belongs to the EXPLICIT pass (`normalize_walls`) and nowhere else. Applied
    here it would silently turn a 5-wall extracted plan into a 7-wall one --
    correct topology, but a behaviour change smuggled in under a call-site
    migration. P3.5 will want plan-wide planarity for `enclosing_face`; that is
    P3.5's to ask for, through the pass that exists for it.

    Returns `(moved, shared)`."""
    if scene is None:
        return (0, 0)
    moved = 0
    for _ in range(max_passes):
        # GROUPED WALLS SNAP SINCE P4.5 -- the last of the four exemptions,
        # and by then the smallest: this filter only ever covered the SNAP
        # half. The SHARE half is `share_coincident_ends`, which scopes
        # itself by `graph_from_scene` and so opened at the visibility
        # retirement (measured: (0,0) -> (0,1)). The census entry that said
        # "grouped ends never weld" was therefore half wrong, which is why
        # behavioural claims get measured like counts. The reason the filter
        # existed is the reason all four had: a grouped wall was a COPY lying
        # on its original, and snapping one to the other would have closed a
        # gap that did not exist between two walls that were the same wall.
        walls = sorted((w for w in scene.items()
                        if isinstance(w, WallItem)),
                       key=lambda w: (w.p1.x(), w.p1.y(), w.p2.x(), w.p2.y()))
        step = sum(_snap_wall_ends(scene, w) for w in walls)
        moved += step
        if not step:
            break
    shared = share_coincident_ends(scene)
    if shared:
        # RESTORE THE P3.5 INVARIANT -- the same repair `close_gap` makes, at
        # the site that never got it (D62). The fold above re-binds WALL ends
        # onto one anchor per corner and leaves every room outline holding
        # whichever twin lost; a drag then gathers by `id(e.v)` and skips it.
        # Measured before this line existed: 0 re-adoptions needed on a plan
        # as loaded, 146 straight after this call on Patrick's -- and the
        # second call returns 0, so it converges in one pass.
        from floorplanner.rooms import share_outline_vertices   # late (cycle)
        for room in scene.items():
            if getattr(room, "outline", None):
                share_outline_vertices(room)
    return moved, shared


def normalize_walls(scene):
    """THE EXPLICIT PLAN-WIDE NORMALIZATION -- Edit ▸ Coalesce all walls now.

    The menu item outlives the implementation it was named after. Same command,
    same user intent ("tidy my walls"), new machinery: merge every collinear
    run, then weld -- close the gaps, fold coincident ends onto one vertex, and
    split a wall wherever another's end lands on its body. Ungated by
    `auto_coalesce`, because the user asked for it explicitly.

    Returns `(merged, moved, shared, split)`."""
    if scene is None:
        return (0, 0, 0, 0)
    merged = merge_collinear_scene(scene)
    moved, shared = weld_scene(scene)
    return merged, moved, shared, split_body_landings(scene)


def merge_wall(scene, wall, perp_tol=None, force=False):
    """Merge just the run `wall` sits in -- P3.4 (iii)'s replacement for
    `coalesce_wall`, and gated by the same `auto_coalesce` setting (through
    `editing_enabled`, so shuffle mode implies off -- P4.3). `force=True` is
    for EXPLICIT operations (the join): "rooms are joined explicitly, not
    silently" is the schema's own contract, so an explicit join must merge
    coincident walls whatever the automatic flags say.

    `wall` is forced to be the run's SURVIVOR, which is not a detail: the
    caller has just drawn or dragged that item and holds a reference to it,
    and it carries the selection. The planner takes the run's first wall in the
    caller's own order, so putting `wall` first is all it takes to say so.

    A GROUPED WALL MAY MERGE SINCE P4.5 -- the second of the four exemptions
    to come down, and the first that grants PERMISSION rather than sight. The
    refusal existed because a grouped wall was a COPY sitting exactly on the
    original it was copied from: merging those two would have "fused" a wall
    with its own shadow and destroyed the group's contents. Nothing is copied
    now, so a grouped wall is a plan wall that happens to be selected, and
    refusing it left the plan un-normalised for as long as anything stayed
    grouped -- which is the state a user works in, not an edge case."""
    if not force and not editing_enabled("auto_coalesce"):
        return wall
    if (scene is None or wall is None or wall.scene() is None
            or wall.length() < 1e-6):
        return wall
    if perp_tol is None:
        perp_tol = SETTINGS.get("wall_snap_in", WALL_SNAP_DEFAULT)
    view = graph_from_scene(scene, wall.floor)
    view = view._replace(walls=sorted(view.walls, key=lambda v: v.key is not wall))
    plan = [m for m in plan_merge_collinear(view, perp_tol=perp_tol)
            if m.survivor is wall]
    if plan:
        apply_merge_plan_to_scene(scene, plan)
    return wall


def merge_all(scene):
    """Plan-wide auto-merge (load, import, ungroup) -- P3.4 (iii)'s replacement
    for `coalesce_all`, gated by `auto_coalesce` exactly as that was (through
    `editing_enabled`, so shuffle implies off -- P4.3). Returns
    the number of walls absorbed."""
    if not editing_enabled("auto_coalesce"):
        return 0
    return merge_collinear_scene(scene)


def apply_split_plan_to_scene(scene, split, rebuild=True):
    """Execute a split delta on the live items. The source wall keeps its
    identity and becomes the FIRST segment; a new `WallItem` takes the second.

    Vertex-native throughout: the split corner and the far corner are both
    handed over with `set_end_vertex`, so a split costs ZERO split-on-writes and
    whatever sharing the far end already had survives it."""
    src = split.wall
    if sip.isdeleted(src) or src.scene() is not scene:
        return None
    at = QPointF(split.at[0], split.at[1])
    vsplit = split.v if split.v is not None else Vertex.at(at)
    far = src.end_vertex("p2")
    moved = [(src.openings[po.index], po.s) for po in split.move_openings
             if po.index < len(src.openings)]
    kept = [src.openings[po.index] for po in split.keep_openings
            if po.index < len(src.openings)]

    seg = WallItem(at, QPointF(far.point()), src.wall_type)
    seg.floor = src.floor
    seg.set_end_vertex("p1", vsplit)
    seg.set_end_vertex("p2", far)
    scene.addItem(seg)
    src.set_end_vertex("p2", vsplit)

    for op, s in moved:
        try:
            new = OpeningItem(seg, op.kind, op.code, s)
        except ValueError as exc:              # wider than the second segment
            report_opening_failure(seg.scene(), seg, op.kind, op.code, s,
                                   f"{exc} (splitting a wall)")
            continue
        new.adopt(op.data())
        seg.openings.append(new)
        op.setParentItem(None)
        if op.scene() is not None:
            scene.removeItem(op)
    src.openings = kept
    for r in list(src.rooms):                  # both halves run the same edges
        r.bind_wall(seg)
    if rebuild:
        src.rebuild()
        seg.rebuild()
    return seg


def split_wall_at(scene, wall, p, on_seg_tol=ON_SEG_TOL, report=None):
    """Split `wall` at the scene point `p` -- THE SPLIT RULE'S SECOND HALF:
    a vertex landing on another wall's body splits that wall. Returns the new
    segment, or None when there is nothing to split.

    **THE DECLINE IS GONE (R2c).** A split whose point falls inside an opening
    used to return None here while `topology.split_edge` raised -- one planner,
    two policies. Both are retired for the same reason, and it is defect 17's:
    a gesture that silently does nothing is the worst of the three options, and
    keeping a second case of it on purpose is how folklore starts. The split now
    happens; the opening lands on the segment holding its anchor (R2b) and is
    appended to `report` if the caller passes one.

    The remaining asymmetry is not one: `topology.split_edge` and this take the
    same delta from the same planner and now do the same thing with it. What
    differs is only where each one's report is surfaced -- the conversion report
    for a load, a status line for an edit (R5)."""
    if scene is None or wall is None:
        return None
    split = plan_split_edge(graph_from_scene(scene, wall.floor), wall,
                            p.x(), p.y(), on_seg_tol=on_seg_tol)
    if split is None:
        return None
    if split.straddled and report is not None:
        for po in split.straddled:
            op = wall.openings[po.index] if po.index < len(wall.openings) else None
            report.append(
                f"{op.kind if op else 'opening'} "
                f"{op.code if op else po.index} on a wall at "
                f"({wall.p1.x():.0f}, {wall.p1.y():.0f}): a junction lands "
                f"inside it, so it no longer fits the segment it sits on")
    return apply_split_plan_to_scene(scene, split)


def delete_wall(scene, wall, settle=True):
    """Delete `wall` outright (P4.1).  A bordering room SURVIVES by
    construction: its stored outline holds the corners (P3.2/P3.5), so the
    vacated edge simply becomes an open edge (`wall: null`, drawn dashed by
    the room itself).  Nothing is fractured, trimmed or rebound -- deletion
    is deletion."""
    if scene is None or wall.scene() is None:
        return
    for r in list(wall.rooms):
        r.unbind_wall(wall)
    scene.removeItem(wall)
    if settle:
        rebuild_all_walls(scene)


def wall_endpoint_open(scene, p: QPointF, ignore=(), floor=None) -> bool:
    """True when `p` is a free, dangling wall end: no other (non-open) wall has
    an endpoint within JOIN_TOL of it.  Walls in `ignore` are skipped (the
    endpoint's own wall, and the wall being drawn). `floor`, when given,
    restricts the scan to that floor's own network -- otherwise a wall on a
    different floor that happens to land nearby could mark an active-floor
    end as joined when its own floor's network leaves it dangling (0061-ruling.md).

    THIS IS RIGHTLY SPATIAL, AND IT STAYS THAT WAY -- it is not a survivor of
    the pre-vertex world awaiting migration to vertex degree, so please do not
    "finish the job" by converting it.

    The tolerance is JOIN_TOL, the GESTURE tolerance, and gesture questions are
    inherently spatial. Degree answers the MODELLING question ("are these ends
    one corner?"); this answers the AIMING question ("is there something near
    enough to snap to?"), and those are different questions with different
    right answers. Degree cannot serve here even in principle, because the ends
    worth offering the user are precisely the ones NOT yet welded -- a degree
    query would report every one of them as free and the snap would have
    nothing to aim at.

    (`WallItem._joined_at` is the one that did migrate, at P3.4 (iii): its
    tolerance was SHARE_TOL, it asked the modelling question, and vertex
    adjacency answers it exactly.)"""
    if scene is None:
        return False
    for w in scene.items():
        if not isinstance(w, WallItem) or w in ignore:
            continue
        if floor is not None and w.floor != floor:
            continue
        if (QLineF(w.p1, p).length() < JOIN_TOL
                or QLineF(w.p2, p).length() < JOIN_TOL):
            return False
    return True


def wall_bbox(w) -> QRectF:
    """A wall's scene bbox padded by its thickness."""
    t = w.t
    return QRectF(QPointF(min(w.p1.x(), w.p2.x()), min(w.p1.y(), w.p2.y())),
                  QPointF(max(w.p1.x(), w.p2.x()), max(w.p1.y(), w.p2.y()))
                  ).adjusted(-t, -t, t, t)


class _WallBBoxIndex:
    """Walls hashed by bbox cells so 'which walls are near this box' is
    O(local) instead of a scan.

    RIGHTLY SPATIAL, PERMANENTLY -- the third of three, and the reason it is
    worth naming as a category. P3.4 (iii) reframed `wall_endpoint_open` this
    way (its tolerance is JOIN_TOL, the GESTURE tolerance, and "is there
    something near enough to snap to?" is inherently a question about distance,
    which degree cannot answer even in principle). P3.4 (iv) then REFUSED the
    adjacency swap in `_compute_wall_junctions` for the same kind of reason: two
    walls can cross mid-span sharing no corner at all, so adjacency finds
    nothing where the bodies genuinely overlap.

    This index is what that refusal runs on. P3.4 (iv) forecast it as P3.5's on
    the grounds that the memoized room dirty-check was its last caller; P3.5
    deleted that check and the index stayed, because the same sub-commit's
    junction ruling had already created the caller that outlives it. A line dies
    when its LAST caller dies -- and here one correct decision invalidated
    another's forecast, which is what per-task ledgers are for.

    None of the three is a survivor of the old world. They are the queries whose
    question is about SPACE rather than about topology, and vertex adjacency was
    never the right instrument for any of them."""

    CELL = 60.0          # 5 ft cells

    def __init__(self, scene, floor=None):
        # floor=None indexes every wall; pass a floor to index only that floor's
        # walls (the junction pass scopes neighbours to the wall's own floor).
        self.cells = {}
        for w in (scene.items() if scene is not None else []):
            if not isinstance(w, WallItem):
                continue
            if floor is not None and w.floor != floor:
                continue
            wb = wall_bbox(w)
            for i in range(int(wb.left() / self.CELL),
                           int(wb.right() / self.CELL) + 1):
                for j in range(int(wb.top() / self.CELL),
                               int(wb.bottom() / self.CELL) + 1):
                    self.cells.setdefault((i, j), []).append((w, wb))

    def near(self, box):
        seen, out = set(), []
        for i in range(int(box.left() / self.CELL),
                       int(box.right() / self.CELL) + 1):
            for j in range(int(box.top() / self.CELL),
                           int(box.bottom() / self.CELL) + 1):
                for w, wb in self.cells.get((i, j), ()):
                    if id(w) not in seen and wb.intersects(box):
                        seen.add(id(w))
                        out.append(w)
        return out


# --------------------------------------------------- R5: one vocabulary
def describe_opening(wall, kind, code, s, why) -> str:
    """One entry in the `openings_failed` vocabulary (P3.6 / R5): what the
    opening was, which wall it was going on, where it was aimed, and why it
    could not be placed. The same sentence shape the walk files, so a load
    report and an edit report read alike."""
    where = (f"({wall.p1.x():.0f}, {wall.p1.y():.0f})"
             if wall is not None else "an unknown wall")
    at = f" at {s:.0f}\"" if s is not None else ""
    return f"{kind} {code} on the wall at {where}{at}: {why}"


def report_opening_failure(scene, wall, kind, code, s, why):
    """File an opening that could not be placed, on the SCENE.

    P3.6 replaces eight `except ValueError: continue` sites that dropped an
    opening in silence -- including on load, which is defect 6's "incl. on
    load". Scene-scoped rather than global for the same reason the weld
    baseline is: two windows must not share a report. `MainWindow` drains it at
    the debounce point and says it once."""
    if scene is None:
        return
    if not hasattr(scene, "_fp_opening_failures"):
        scene._fp_opening_failures = []
    scene._fp_opening_failures.append(
        describe_opening(wall, kind, code, s, why))


def drain_opening_failures(scene) -> list:
    """Take and clear whatever has been filed since the last drain."""
    out = list(getattr(scene, "_fp_opening_failures", ()) or ())
    if out:
        scene._fp_opening_failures = []
    return out


def report_gesture_fault(scene, msg):
    """File a gesture-time fault, on the SCENE -- defect 25's channel (P4.1b).

    The defect-6 discipline exactly (`report_opening_failure` above): scene-
    scoped, drained by `MainWindow` at the debounce point, said once, the
    sentence naming the edit and the thing in the way. A separate list only
    because the head differs -- nothing here failed to be PLACED, a junction
    was declined -- so draining it through "Could not place ..." would blame
    an opening that is perfectly fine."""
    if scene is None:
        return
    if not hasattr(scene, "_fp_gesture_faults"):
        scene._fp_gesture_faults = []
    scene._fp_gesture_faults.append(msg)


def drain_gesture_faults(scene) -> list:
    """Take and clear whatever has been filed since the last drain."""
    out = list(getattr(scene, "_fp_gesture_faults", ()) or ())
    if out:
        scene._fp_gesture_faults = []
    return out


def snap_end_to_doorway_jamb(scene, wall, ends=("p1", "p2")):
    """RULING 2's first tier (P4.3): a gesture that leaves a wall end resting
    on another wall's body INSIDE a doorway snaps the end to the nearest JAMB
    (the opening's edge on the host) when one lies within the gesture's join
    tolerance -- almost certainly the junction the user meant, visible the
    instant it happens, and a legitimate gesture-tolerance move: gestures are
    exactly where `JOIN_TOL` is allowed to act (defect 13's ruling -- the
    tolerance picks the TARGET; the committed point is the jamb, a scene-space
    fact). Beyond the tolerance nothing moves and the P4.1b report stands as
    the fallback. NEVER splits the host and NEVER refuses the landing, by the
    same ruling. Returns the number of ends moved.

    Callers gate this with `editing_enabled("auto_weld")`: the doorway case is
    a sub-case of the weld pass's target-finding, not a fifth flag."""
    if scene is None or wall is None or wall.scene() is None:
        return 0
    moved = 0
    view = None
    for attr in ends:
        p = getattr(wall, attr)
        hit = nearest_wall_body(scene, p, ON_SEG_TOL, exclude=wall)
        if hit is None:
            continue
        host = hit[0]
        if view is None:
            view = graph_from_scene(scene, wall.floor)
        sp = plan_split_edge(view, host, p.x(), p.y())
        if sp is None or not sp.straddled:
            continue
        u, L = host.unit(), host.length()
        s_p = (p.x() - host.p1.x()) * u.x() + (p.y() - host.p1.y()) * u.y()
        best = None
        for po in sp.straddled:
            op = (host.openings[po.index]
                  if po.index < len(host.openings) else None)
            if op is None:
                continue
            for sj in (op.s - op.width / 2.0, op.s + op.width / 2.0):
                if 0.0 <= sj <= L and abs(sj - s_p) <= JOIN_TOL:
                    if best is None or abs(sj - s_p) < abs(best - s_p):
                        best = sj
        if best is not None:
            wall.detach_end(attr, host.point_at(best))
            moved += 1
    if moved:
        wall.rebuild()
    return moved


def report_doorway_landings(scene, wall, gesture, ends=("p1", "p2")):
    """DEFECT 25's gesture arm (P4.1b): a wall end has come to rest on another
    wall's BODY inside a doorway -- say so NOW, naming the edit and the door.

    The scene is self-consistent (the door still fits its wall), but the
    document must split the host at the junction and no segment can then hold
    the door: the walk reports it (R2c, `openings_failed`) and the join
    machinery declines to split through the opening (`split_body_landings`
    skips straddled plans), so the end stays unwelded -- all correct, and all
    of it silent at the moment the user could still act on it. The only later
    signal is the generic torn-network warning, which sends the user hunting
    for a tear rather than a doorway (Gate 3, first real-user confirmation).

    REPORT ONLY, by ruling: what the gesture DOES (decline / split / weld) is
    untouched -- that policy is P4.3's, with the `auto_*` flags. The straddle
    question is asked of `plan_split_edge`, the ONE definition of "a junction
    lands inside this opening" (P3.4 point 1: no second planner). The body
    search uses ON_SEG_TOL, not JOIN_TOL, on purpose: an end deliberately
    stopped short of a wall (a reveal) is legitimate design and must not be
    nagged about -- only an end ON the body, whose junction is genuinely owed
    a split, reports.

    `ends` limits the check to the end(s) the gesture actually moved, so an
    old landing on the far end is not re-announced by an unrelated drag.
    Returns the number of messages filed."""
    if scene is None or wall is None or wall.scene() is None:
        return 0
    filed = 0
    view = None
    for attr in ends:
        p = getattr(wall, attr)
        hit = nearest_wall_body(scene, p, ON_SEG_TOL, exclude=wall)
        if hit is None:
            continue
        host = hit[0]
        if view is None:
            view = graph_from_scene(scene, wall.floor)
        sp = plan_split_edge(view, host, p.x(), p.y())
        if sp is None or not sp.straddled:
            continue
        for po in sp.straddled:
            op = (host.openings[po.index]
                  if po.index < len(host.openings) else None)
            kind = op.kind if op is not None else "opening"
            code = op.code if op is not None else str(po.index)
            report_gesture_fault(
                scene,
                f"The wall end at ({p.x():.0f}, {p.y():.0f}) lands inside "
                f"{kind} {code} on the wall at "
                f"({host.p1.x():.0f}, {host.p1.y():.0f}): a junction cannot "
                f"weld through a {kind}, so the end stays unwelded until it "
                f"or the {kind} moves ({gesture})")
            filed += 1
    return filed


def collapse_degenerate_outline_edges(scene, floor=None, tol=1e-6):
    """Drop zero-length OPEN outline edges -- two consecutive corners at one
    point with no wall between them. Two producers (both P4.2): closing a
    reviewed gap welds a pair of corners a room held as distinct outline
    corners, leaving a zero-length open edge between them; and a drag's
    mixed-corner STEP collapses to zero length when the drag ends where it
    began. Purely hygiene: only `wall is None` edges of zero extent go, so
    nothing a wall backs and nothing with area can ever be dropped.
    Returns the number of edges removed."""
    if scene is None:
        return 0
    floor = floor if floor is not None else active_floor()
    removed = 0
    for room in scene.items():                # duck-typed: the cycle rule
        if getattr(room, "floor", None) != floor:
            continue
        outline = getattr(room, "outline", None) or []
        n = len(outline)
        if n < 4:
            continue
        keep, dropped_walls, drop = [], [], 0
        for i, e in enumerate(outline):
            nxt = outline[(i + 1) % n]
            zero = (e.v is nxt.v
                    or (abs(e.v.x - nxt.v.x) <= tol
                        and abs(e.v.y - nxt.v.y) <= tol))
            if zero and n - drop > 4:
                drop += 1
                if e.wall is not None:
                    dropped_walls.append(e.wall)
                continue
            keep.append(e)
        if len(keep) != n and len(keep) >= 3:
            if hasattr(room, "prepareGeometryChange"):
                room.prepareGeometryChange()
            removed += n - len(keep)
            room.outline[:] = keep
            # a wall whose ONLY naming edge was the zero-length one backs
            # nothing of this room any more -- the outline is the authority
            # on which walls are the room's (P3.5)
            for w in dropped_walls:
                if (not any(k.wall is w for k in keep)
                        and hasattr(room, "unbind_wall")):
                    room.unbind_wall(w)
        # collinear SPIKES (P4.2, finding 6's residue): the boundary
        # overshoots along a line and doubles straight back -- zero area,
        # left where a stationary corner was passed by its sliding side.
        # The room's true boundary runs A -> C direct, so the fold corner
        # goes. Iterate: removing one spike can expose another.
        for _ in range(len(room.outline)):
            outline = room.outline
            n = len(outline)
            if n < 4:
                break
            spike = None
            for i in range(n):
                a = outline[i].v.point()
                b = outline[(i + 1) % n].v.point()
                c = outline[(i + 2) % n].v.point()
                d1x, d1y = b.x() - a.x(), b.y() - a.y()
                d2x, d2y = c.x() - b.x(), c.y() - b.y()
                l1 = math.hypot(d1x, d1y)
                l2 = math.hypot(d2x, d2y)
                if l1 < 1e-6 or l2 < 1e-6:
                    continue
                dot = (d1x * d2x + d1y * d2y) / (l1 * l2)
                cross = abs(d1x * d2y - d1y * d2x) / (l1 * l2)
                if dot < -0.999 and cross < 1e-3:
                    spike = (i + 1) % n
                    break
            if spike is None:
                break
            if hasattr(room, "prepareGeometryChange"):
                room.prepareGeometryChange()
            dropped = outline[spike]
            del outline[spike]
            removed += 1
            if (dropped.wall is not None
                    and not any(k.wall is dropped.wall for k in outline)
                    and hasattr(room, "unbind_wall")):
                room.unbind_wall(dropped.wall)
    return removed


def close_gap(scene, a: QPointF, b: QPointF, floor=None, tol=0.75):
    """DEFECT 34's apply half (P4.2): make the two corners at `a` and `b`
    ONE corner at `a` -- explicitly, one pair at a time, from the review op.
    Never automatic: a deliberate reveal is legitimate design and nothing
    can tell it from a mistake, so the user picks the pair.

    Every wall end and room-outline corner whose vertex sits at `b` (within
    `tol`, and nearer `b` than `a`) is RELOCATED to `a` -- identity-carrying,
    so every holder follows by construction, exactly as `_translate` moves a
    room -- then coincident ends fold onto one vertex and the walls rebuild.
    Returns the number of vertices relocated."""
    if scene is None:
        return 0
    floor = floor if floor is not None else active_floor()
    relocated = {}

    def _near_b(v):
        db = QLineF(v.point(), b).length()
        return db <= tol and db < QLineF(v.point(), a).length()

    def _moved(v):
        if id(v) not in relocated:
            relocated[id(v)] = v.relocated_to(QPointF(a))
        return relocated[id(v)]

    for w in [it for it in scene.items()
              if isinstance(it, WallItem) and it.floor == floor]:
        for attr in ("p1", "p2"):
            v = w.end_vertex(attr)
            if _near_b(v):
                w.set_end_vertex(attr, _moved(v))
    for room in scene.items():                # duck-typed: the cycle rule
        if getattr(room, "floor", None) != floor:
            continue
        for e in getattr(room, "outline", None) or ():
            if id(e.v) in relocated:
                e.v = relocated[id(e.v)]
            elif _near_b(e.v):
                e.v = _moved(e.v)
    if relocated:
        share_coincident_ends(scene, floor)
        # RESTORE THE P3.5 INVARIANT: the fold above re-binds WALL ends onto
        # one anchor vertex per corner, and an outline left holding a
        # coincident-but-distinct twin is a stranding the NEXT drag turns
        # into a diagonal tear (found at the P4.2 mini-gate: close the gaps,
        # drag a wall, and M Bath / Hall / Lounge drew dashed diagonals to
        # corners their walls no longer held). Every room on the floor
        # re-adopts its walls' corner vertices -- idempotent, and the same
        # discipline the load path applies.
        from floorplanner.rooms import share_outline_vertices  # late (cycle)
        for room in scene.items():
            if (getattr(room, "floor", None) == floor
                    and getattr(room, "outline", None)):
                share_outline_vertices(room)
        # a room that held BOTH corners of the closed pair as its own outline
        # corners is left with a zero-length open edge between them -- gone
        collapse_degenerate_outline_edges(scene, floor)
        rebuild_all_walls(scene)
    return len(relocated)


def rebuild_all_walls(scene):
    """Rebuild every wall's geometry and the junction clips.

    IT NO LONGER TOUCHES ROOMS (P3.5). This used to end in `refresh_rooms`,
    which re-detected every room whose nearby walls had changed -- the editor's
    hot path, and the reason a wall edit cost a raster flood-fill plus a planar
    face walk. A room's region now DERIVES from its outline, and the outline
    holds the very vertices the walls hold, so a wall edit updates the rooms it
    borders before this function is even called."""
    if scene is None:
        return
    index = _WallIndex(scene)                # shared: rebuild is O(local), not
    walls = [it for it in scene.items() if isinstance(it, WallItem)]
    for it in walls:                         # O(all walls) per wall
        it.rebuild(cascade=False, index=index)
    _compute_wall_junctions(scene, walls)


def _compute_wall_junctions(scene, walls=None):
    """For each wall, cache an outline clip = its bounds minus the bodies of the
    walls it overlaps, so the dark outline is drawn only on the OUTER boundary
    of the wall network -- T/cross/L joints read as one solid piece, not a seam.
    Runs once after every wall's footprint (`_solid`) is up to date."""
    if walls is None:
        walls = [it for it in scene.items() if isinstance(it, WallItem)]
    bbi = _WallBBoxIndex(scene)
    for w in walls:
        wb = w._solid.boundingRect()
        union = QPainterPath()
        found = False
        for other in bbi.near(wb):
            if (other is w or not isinstance(other, WallItem)
                    or other._solid.isEmpty()
                    or other.floor != w.floor):   # junctions don't cross floors
                continue
            if (other._solid.boundingRect().intersects(wb)
                    and other._solid.intersects(w._solid)):
                union = union.united(other._solid)
                found = True
        if found:
            clip = QPainterPath()
            clip.addRect(wb.adjusted(-2, -2, 2, 2))
            w._outline_clip = clip.subtracted(union)
        else:
            w._outline_clip = None
        w.update()




class WallItem(QGraphicsItem):
    """A straight wall segment.  Local coords == scene coords (pos stays 0,0).

    Geometry is defined by endpoints p1, p2 plus a standard thickness.
    Door/window OpeningItems are child items; each remembers its distance
    `s` along the wall from p1, so they ride along when the wall moves.
    """

    def __init__(self, p1: QPointF, p2: QPointF, wall_type: str = "exterior"):
        super().__init__()
        self.wall_type = wall_type
        self._uid = None              # minted lazily on first read, see `uid`
        # P3.1: the geometry lives in VERTICES now. p1/p2 are read-through
        # properties over them, so every existing caller keeps working; two
        # wall ends referencing the SAME Vertex object are the same corner.
        self._v1 = Vertex.at(p1)
        self._v2 = Vertex.at(p2)
        self.floor = active_floor()   # tagged with the active floor (load overrides)
        self.openings = []            # OpeningItem children
        self.rooms = []               # RoomItems this wall borders ([] = free)
        self._corners_unlocked = False  # endpoints draggable while in a room
        self._drawing = False         # True while being rubber-banded
        self._mode = None             # None | 'p1' | 'p2' | 'move'
        self._vmoves = []             # P3.3: the corners a body-drag moves
        self._ep_move = None          # the ONE corner an endpoint drag detaches
        self._path = QPainterPath()
        self._solid = QPainterPath()     # body footprint, no opening holes
        self._decor = None               # D74: decoration along the run, or None
        self._outline_clip = None        # outline-clip so junctions read solid
        self._hit = QPainterPath()
        self._bounds = QRectF()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(WALL_Z)           # above the translucent room fill (3)
        self.rebuild()

    @property
    def uid(self) -> str:
        """A stable, session-local identity for this wall item -- `"W1"`,
        `"W2"`, ... Minted lazily on first read, then fixed for this item's
        lifetime, same shape as `Vertex.uid`. NOT the id a saved document
        assigns (`design_from_scene` renumbers geometrically at export --
        `vertex.py`'s own module note); this is for a live editing session
        only (the status bar, debugging), where lifting the whole scene to a
        `Design` just to name one wall would be the per-event rebuild P3.4
        forbids on the edit path."""
        if self._uid is None:
            self._uid = _labels.mint("W")
        return self._uid

    @property
    def name(self) -> str:
        """A user-given name (Patrick, 2026-10-10: the wall-properties
        dialog). Lives in the document's optional `name` field, which rides
        the round trip in `_v5_extra` like `thickness_in`; empty = unnamed."""
        extra = getattr(self, "_v5_extra", None) or {}
        return str(extra.get("name") or "")

    @name.setter
    def name(self, value: str):
        extra = dict(getattr(self, "_v5_extra", None) or {})
        value = (value or "").strip()
        if value:
            extra["name"] = value
        else:
            extra.pop("name", None)
        self._v5_extra = extra

    # -- vertices (P3.1) -----------------------------------------------------
    # p1/p2 read through to the vertex table; ASSIGNMENT IS SPLIT-ON-WRITE --
    # it mints a fresh vertex for this end and leaves any sharer where it was,
    # preserving today's independent-ends semantics exactly. Shared movement is
    # P3.3's wall-move operation, never a side effect of assignment.
    @property
    def v1(self) -> str:
        """Stable uid of the start vertex (persistent across edits)."""
        return self._v1.uid

    @property
    def v2(self) -> str:
        return self._v2.uid

    @property
    def p1(self) -> QPointF:
        return self._v1.point()

    @property
    def p2(self) -> QPointF:
        return self._v2.point()

    def detach_end(self, attr: str, p: QPointF):
        """Land this end at `p` ON A NEW CORNER, leaving every sharer behind.

        THE `p1`/`p2` SETTERS' OPERATION, under a name that says which of the
        two it is. Assignment was ONE SPELLING FOR TWO THINGS -- this, and
        `relocated_to`'s "the corner moved and everything on it came along" --
        and a reader could not tell them apart at a call site. The setters went
        at P4.5; the operation did not, because four call sites genuinely mean
        this: a merge landing an end where the plan named no corner, a snap, a
        jamb landing, and the drag's `tee` branch.

        THE ANCHOR CARRY IS WHY THIS IS NOT `set_end_vertex(attr,
        Vertex.at(p))`, and it is the trap that made this a method rather than
        two lines at each site. `set_end_vertex` routes through
        `_fuse_anchors`, which deliberately does NOT move an opening's anchor
        when the replacement vertex is somewhere ELSE -- that is a swap or a
        deliberate share, and moving anchors there would shift a wall's
        openings when it is merely reversed (R1(b)). Here the end really has
        moved, and an anchor still naming the old vertex is orphaned; an
        orphaned anchor re-seats on `p1`, which for an opening dimensioned off
        `p2` MIRRORS it down the wall. Measured on `planc1` before the carry
        existed: 12 of 41 openings changed position on load."""
        old = self.end_vertex(attr)
        new = Vertex.at(p)
        if attr == "p1":
            self._v1 = new
        else:
            self._v2 = new
        if old is not None and old is not new:
            for op in getattr(self, "openings", ()):
                if op.anchor_v is old:
                    op.anchor_v = new

    def _fuse_anchors(self, old, new):
        """The WELD case: two ends at one corner fuse onto a single `Vertex`.
        Same physical corner, so an anchor on the absorbed vertex follows it --
        but only when the replacement really is in the same place. A
        `set_end_vertex` to a vertex ELSEWHERE is a swap or a deliberate share,
        and there the anchor must stay put or reversing a wall would move its
        openings (R1(b)). A RELOCATION lands here too and is left alone on
        purpose: it carries its uid, so `_anchor_attr` re-seats it for free."""
        if old is None or old is new:
            return
        a, b = old.point(), new.point()
        if abs(a.x() - b.x()) > SHARE_TOL or abs(a.y() - b.y()) > SHARE_TOL:
            return
        for op in getattr(self, "openings", ()):
            if op.anchor_v is old:
                op.anchor_v = new

    def end_vertex(self, attr: str) -> Vertex:
        """The Vertex object behind `p1` or `p2` -- the corner's IDENTITY, not
        its position. Two ends are the same corner iff this returns the same
        object for both (`is`, never `==`)."""
        return self._v1 if attr == "p1" else self._v2

    def set_end_vertex(self, attr: str, vertex: Vertex):
        """Point this end AT `vertex`, sharing it.

        The deliberate counterpart to assigning `p1`/`p2`, which splits on write
        and therefore cannot express sharing at all. P3.3's wall move is the
        first caller: it shares the corners it is about to move, then moves the
        vertex once for every end on it."""
        old = self._v1 if attr == "p1" else self._v2
        if attr == "p1":
            self._v1 = vertex
        else:
            self._v2 = vertex
        self._fuse_anchors(old, vertex)

    @property
    def primary_room(self):
        """A representative owning room (the first), or None when free."""
        return self.rooms[0] if self.rooms else None

    def itemChange(self, change, value):
        # when removed from the scene, release every room that borders this wall
        # so no RoomItem.walls keeps a reference to a deleted item
        if (change == QGraphicsItem.GraphicsItemChange.ItemSceneChange
                and value is None and self.rooms):
            for r in list(self.rooms):
                if not sip.isdeleted(r):
                    r.unbind_wall(self)
        return super().itemChange(change, value)

    # -- basic geometry ------------------------------------------------------
    @property
    def t(self) -> float:
        """This wall's thickness: THE OVERRIDE IF PRESENT, ELSE THE TYPE'S
        NORMATIVE DEFAULT.

        Resolved in that order deliberately. A type lookup that discarded the
        override would turn a display divergence into a DATA one -- the document
        carries `wall.thickness_in` ("Override; omitted = the standard for
        `type`"), it survives an editor round trip in `_v5_extra`, and a `t`
        that ignored it would draw one number while the file says another and
        then keep saving the file's.

        MEASURED BEFORE THIS WAS WRITTEN: `site_demo.json` carries six
        overrides; a load/save round trip preserves all six; and the scene drew
        a `retaining` wall of 8.0 at **4.5**, because this property used to be
        `EXTERIOR_T if exterior else INTERIOR_T` -- two answers for seven types.

        `STD_T` is the model's table and the one definition (D73); the
        `INTERIOR_T` fallback survives only for a type the model does not name.
        """
        extra = getattr(self, "_v5_extra", None) or {}
        try:
            over = float(extra.get("thickness_in"))
        except (TypeError, ValueError):
            over = None
        if over and over > 0:
            return over
        return STD_T.get(self.wall_type, INTERIOR_T)

    def length(self) -> float:
        return math.hypot(self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y())

    def angle_rad(self) -> float:
        return math.atan2(self.p2.y() - self.p1.y(), self.p2.x() - self.p1.x())

    def unit(self) -> QPointF:
        length = self.length()
        if length < 1e-9:
            return QPointF(1.0, 0.0)
        return QPointF((self.p2.x() - self.p1.x()) / length,
                       (self.p2.y() - self.p1.y()) / length)

    def point_at(self, s: float) -> QPointF:
        u = self.unit()
        return QPointF(self.p1.x() + u.x() * s, self.p1.y() + u.y() * s)

    def s_of(self, p: QPointF) -> float:
        """Project a scene point onto the wall axis -> distance from p1."""
        u = self.unit()
        s = (p.x() - self.p1.x()) * u.x() + (p.y() - self.p1.y()) * u.y()
        return max(0.0, min(self.length(), s))

    # -- geometry cache ------------------------------------------------------
    def _joined_at(self, attr: str, index=None) -> bool:
        """True when another wall meets this wall at `attr` ("p1" / "p2").

        A VERTEX-DEGREE question (P3.4 (iii)), where it used to be a 0.6"
        coordinate search. The corner fold behind it treats same-`Vertex` and
        within-0.6" ends alike, so the answer is unchanged on a plan that was
        never welded -- and on one that was, it is now the real question rather
        than a proximity proxy for it."""
        if index is not None:
            return index.joined_at(self, attr)
        sc = self.scene()
        if sc is None:
            return False
        p = getattr(self, attr)
        for it in sc.items():
            if isinstance(it, WallItem) and it is not self:
                if (QLineF(p, it.p1).length() < 0.6
                        or QLineF(p, it.p2).length() < 0.6):
                    return True
        return False

    def _opening_spans(self, index=None):
        """Where this wall's run is cut open, as `(s0, s1)` intervals in local
        coords -- its own openings, plus those of any coincident party wall.

        ONE DEFINITION, and it has two consumers on purpose (D74): the body's
        holes, and the break in the decoration along the run. A gate's break
        must land exactly where the gap in the wall is, and the cheap way to
        guarantee that is for both to be the same list rather than two
        computations that agree today.

        NO CLAMP (P3.6). This used to read
            op.s = min(max(op.s, half), max(half, length - half))
        which silently SLID a door back onto a wall that had shrunk under it --
        repairing stored data on the render path, where nobody could see it
        happen. An opening that no longer fits is a fact about the plan
        (`op.fits()`), reported, not corrected in passing.
        """
        length = self.length()
        spans = [(op.s - op.width / 2, op.s + op.width / 2)
                 for op in self.openings]
        # open the body where a coincident wall carries a door/window, so a
        # plain party wall doesn't cover the opening on the wall next to it
        u = self.unit()
        for w in coincident_walls(self.scene(), self, index):
            for op in w.openings:
                p = w.point_at(op.s)
                sl = ((p.x() - self.p1.x()) * u.x()
                      + (p.y() - self.p1.y()) * u.y())
                half = op.width / 2
                if -half < sl < length + half:
                    spans.append((sl - half, sl + half))
        return spans

    def _build_decor(self, length, t, spans):
        """The decoration along the run for this wall's type, in local coords --
        or `None` for a type that draws plain.

        Built HERE rather than in `paint` for the reason the junction clip is:
        the view repaints every item on every change, so path work per repaint
        stalls a big plan. Costs nothing at all on an ordinary plan -- a type
        absent from `WALL_DECOR` returns before the first loop.
        """
        spec = WALL_DECOR.get(self.wall_type)
        if spec is None or length < 1e-6:
            return None

        def open_at(x):
            """True where the wall is cut -- the tick or scallop is SKIPPED,
            which is what gives a gate its break either side."""
            return any(s0 - 1.0 <= x <= s1 + 1.0 for s0, s1 in spans)

        path = QPainterPath()
        pitch, reach = spec.pitch, spec.reach
        if spec.form == "ticks":
            # centred on the run, so the decoration reads as regular from both
            # ends rather than crowding whichever end it was started from
            n = int(length // pitch)
            x0 = (length - n * pitch) / 2.0
            half_post = spec.post / 2.0
            for i in range(n + 1):
                x = x0 + i * pitch
                if open_at(x):
                    continue
                path.moveTo(x, -reach)
                path.lineTo(x, reach)
                if half_post > 0:
                    # the POST itself, filled at paint time. A tick line has no
                    # area, so filling the whole path leaves the ticks alone and
                    # solidifies only these.
                    path.addRect(QRectF(x - half_post, -half_post,
                                        spec.post, spec.post))
        elif spec.form == "scallop":
            half = t / 2.0
            n = int(length // pitch)
            x0 = (length - n * pitch) / 2.0
            for i in range(n):
                x = x0 + i * pitch
                if open_at(x + pitch / 2.0):
                    continue
                for side, start in ((-1.0, 0.0), (1.0, 180.0)):
                    # Qt's arc angles run counterclockwise on a y-DOWN axis, so
                    # 0..180 is the visually upper half and 180..360 the lower:
                    # each bulges AWAY from the body, which is the scallop.
                    box = QRectF(x, side * half - reach, pitch, 2 * reach)
                    path.arcMoveTo(box, start)
                    path.arcTo(box, start, 180.0)
        return path if not path.isEmpty() else None

    def rebuild(self, cascade=True, index=None):
        """Recompute the painted path (with openings cut out) and hit shape.

        When `cascade`, also rebuild any coincident party walls so they reopen
        for this wall's openings (and re-solidify when an opening leaves).
        rebuild_all_walls passes cascade=False since it rebuilds every wall."""
        self.prepareGeometryChange()
        length, t, ang = self.length(), self.t, self.angle_rad()

        # extend joined ends by half a thickness so corners fill in solid
        ext1 = t * 0.5 if self._joined_at("p1", index) else 0.0
        ext2 = t * 0.5 if self._joined_at("p2", index) else 0.0

        body = QPainterPath()
        body.addRect(QRectF(-ext1, -t / 2, length + ext1 + ext2, t))
        solid_local = QPainterPath(body)   # footprint before openings are cut
        holes = QPainterPath()
        spans = self._opening_spans(index)
        for s0, s1 in spans:
            holes.addRect(QRectF(s0, -t / 2 - 0.5, s1 - s0, t + 1.0))
        if not holes.isEmpty():
            body = body.subtracted(holes)

        tr = QTransform()
        tr.translate(self.p1.x(), self.p1.y())
        tr.rotateRadians(ang)
        self._path = tr.map(body)
        self._solid = tr.map(solid_local)
        decor = self._build_decor(length, t, spans)      # D74: the 2nd channel
        self._decor = None if decor is None else tr.map(decor)
        # cleared here; rebuild_all_walls' junction pass recomputes the clip so
        # neighbouring wall bodies hide this wall's inner seams (T/cross joints)
        self._outline_clip = None

        # hit shape: stroked centreline (no holes -> easy to click)
        line = QPainterPath()
        line.moveTo(self.p1)
        line.lineTo(self.p2)
        stroker = QPainterPathStroker()
        stroker.setWidth(max(t, 1.0))
        stroker.setCapStyle(Qt.PenCapStyle.FlatCap)
        self._hit = stroker.createStroke(line)
        if length < 0.01:
            self._hit.addEllipse(self.p1, t, t)

        b = self._path.boundingRect().united(self._hit.boundingRect())
        if self._decor is not None:                   # ticks/scallops overhang
            b = b.united(self._decor.boundingRect())
        self._bounds = b.adjusted(-24, -24, 24, 24)   # room for handles/label

        for op in self.openings:
            op.sync()
        self.update()
        if cascade:
            for w in coincident_walls(self.scene(), self):
                w.rebuild(cascade=False)

    # -- QGraphicsItem interface ---------------------------------------------
    def boundingRect(self) -> QRectF:
        return self._bounds

    def shape(self) -> QPainterPath:
        return self._hit

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ghost = floor_display_mode(self.floor) != "active"
        if ghost:                            # non-active floor: flat gray, no UI
            fill, outline = FLOOR_GHOST, FLOOR_GHOST
        elif self.wall_type in ("exterior", "dormer"):
            # a DORMER wall (0296) is exterior material on the storey above the
            # host; it reads as an exterior wall, with the categorical mark below
            fill, outline = QColor(60, 62, 68), QColor(25, 25, 25)
        else:
            fill, outline = QColor(150, 152, 158), QColor(25, 25, 25)
        if self.wall_type in ("beam", "partition"):
            # DASHED, NOT A SOLID BODY (Patrick, 2026-11): a BEAM is overhead
            # and a PARTITION is a light, non-structural divider -- both read
            # as a dashed plan line rather than a wall you build. They stay
            # ordinary walls otherwise: selection, the endpoint knobs, the
            # length label and the callouts below all still apply, so a
            # partition edits and moves like any wall. The two are drawn in
            # DIFFERENT inks so they are told apart at a glance: a beam in
            # timber brown (its 3D colour), a partition in grey.
            if ghost:
                ink = FLOOR_GHOST
            elif self.wall_type == "beam":
                ink = QColor(115, 84, 51)        # stained-timber brown (cf. 3D)
            else:
                ink = QColor(90, 90, 90)         # partition grey
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ink, 0, Qt.PenStyle.DashLine))
            painter.drawPath(self._path)
        else:
            # fill the body with NO outline so overlapping walls read as one solid
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawPath(self._path)
            # dark outline, clipped to the wall-network's outer boundary so the
            # seams INSIDE a T/cross/L junction don't show (one solid wall)
            painter.save()
            if self._outline_clip is not None:
                painter.setClipPath(self._outline_clip)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(outline, 0))
            painter.drawPath(self._path)
            painter.restore()
            # 0296: a DORMER wall carries a CATEGORICAL mark (not colour alone,
            # WA 2026-08-12) -- a dashed dormer-blue centreline down its run --
            # so it is told apart from a drawn exterior wall and reads as "the
            # dormer's, edited from the dormer".
            if self.wall_type == "dormer" and not ghost:
                painter.setPen(QPen(QColor(37, 99, 235), 0, Qt.PenStyle.DashLine))
                painter.drawLine(self.p1, self.p2)

        # DECORATION ALONG THE RUN (D74) -- what says which type this is, now
        # that thickness has been ruled unable to. Drawn OUTSIDE the junction
        # clip: the clip exists to hide seams between wall BODIES, and a post
        # tick is not a seam. Ghosted with the rest of a non-active floor, but
        # still drawn -- it is what the wall IS, not a piece of UI, and a ghost
        # fence that stopped being a fence would be a worse ghost.
        if self._decor is not None:
            spec = WALL_DECOR[self.wall_type]
            g = spec.grey
            ink = FLOOR_GHOST if ghost else QColor(g, g, g)
            # the brush solidifies the posts; the tick lines have no area, so
            # they are unaffected by it
            painter.setBrush(QBrush(ink) if spec.post
                             else Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ink, 0))
            painter.drawPath(self._decor)

        # ROOF-CLIP DOTTED LINE (R3b, 0145-ruling.md sec3): the sub-span(s)
        # of this wall a roof on its own floor covers below the room's own
        # ceiling height. A permanent design fact about the wall, same as
        # the decoration above -- ghosted with the rest of a non-active
        # floor rather than skipped. Late import: roofs.py imports THIS
        # module, so importing it back at module level would be a real
        # cycle -- same treatment this file already gives the walls<->rooms
        # cycle elsewhere.
        from floorplanner.roofs import roof_clip_spans  # late (cycle)
        clip_spans = roof_clip_spans(self.scene(), self)
        if clip_spans:
            ink = FLOOR_GHOST if ghost else ROOF_CLIP_INK
            painter.setPen(QPen(ink, 2.0, Qt.PenStyle.DashLine))
            for s0, s1 in clip_spans:
                painter.drawLine(self.point_at(s0), self.point_at(s1))

        if ghost:                            # skip selection knobs + length label
            return

        lod = option.levelOfDetailFromTransform(painter.worldTransform())
        lod = max(lod, 1e-6)

        if self.isSelected():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(0, 122, 255), 0))
            painter.drawPath(self._path)
            if self._ends_editable():       # endpoint knobs only when active
                hs = 13.0 / lod             # bigger knob -> easier to aim at
                painter.setPen(QPen(QColor(40, 40, 40), 0))
                painter.setBrush(QBrush(QColor(255, 200, 0)))
                for q in (self.p1, self.p2):
                    painter.drawRect(QRectF(q.x() - hs / 2, q.y() - hs / 2,
                                            hs, hs))

        if self.isSelected() or self._drawing:
            u = self.unit()
            n = QPointF(-u.y(), u.x())
            mid = QPointF((self.p1.x() + self.p2.x()) / 2,
                          (self.p1.y() + self.p2.y()) / 2)
            off = self.t / 2 + 12.0 / lod
            tp = QPointF(mid.x() + n.x() * off, mid.y() + n.y() * off)
            f = QFont()
            f.setPixelSize(max(2, int(13.0 / lod)))
            painter.setFont(f)
            painter.setPen(QPen(QColor(0, 90, 200), 0))
            painter.drawText(tp, fmt_ftin(self.length()))
        # THE CALLOUTS (0263, 0264 -- his review): the wall's DOCUMENT ID
        # and its name, and each corner's, in the plan's callout ink, on
        # every wall of the active floor while Show > Item callouts is on
        # -- the ids the problem report names, so a reported wall can be
        # found on the plan. The text is set clear of the wall body on
        # the side away from the length label.
        from floorplanner.annotations import callout_font, callout_text, callouts_shown, draw_callout
        if floor_display_mode(self.floor) == "active" and callouts_shown():
            u = self.unit()
            n = QPointF(-u.y(), u.x())
            mid = QPointF((self.p1.x() + self.p2.x()) / 2,
                          (self.p1.y() + self.p2.y()) / 2)
            h = QFontMetricsF(callout_font(lod)).height()
            text = callout_text(self)
            if text:
                # clear of the body, on the side away from the length label
                off = self.t / 2 + 4.0 / lod + h / 2
                c = QPointF(mid.x() - n.x() * off, mid.y() - n.y() * off)
                draw_callout(painter, lod, QPointF(c.x(), c.y() + h * 0.35), text, "center")
            for end in ("p1", "p2"):
                v = self.end_vertex(end)
                vtext = callout_text(v) if v is not None else ""
                if vtext:
                    q = getattr(self, end)
                    draw_callout(painter, lod, QPointF(q.x() + 5.0 / lod, q.y() - 5.0 / lod), vtext)

    # -- interaction ----------------------------------------------------------
    def _view_scale(self) -> float:
        sc = self.scene()
        if sc and sc.views():
            return max(sc.views()[0].transform().m11(), 1e-6)
        return 1.0

    def _ends_editable(self) -> bool:
        """Every wall's endpoints are draggable.  In the shared-wall model a
        wall IS the room boundary (not a hidden copy), so the user edits it
        directly: a free wall re-angles/projects, a room wall moves its end
        along the wall axis (pulling a corner away opens that side)."""
        return True

    def _hit_endpoint(self, scene_pos):
        """"p1" / "p2" / `None` -- which end (if either) `scene_pos` is
        close enough to for an endpoint-targeted action, using the SAME
        catch radius `mousePressEvent` picks its drag mode with. Factored
        out so `contextMenuEvent`'s "Snap to Grid Orthogonal" (0110-ruling.md
        SS2) can reuse the identical hit test rather than inventing a
        second one -- the ruling's own words."""
        tol = max(12.0, 20.0 / self._view_scale())
        ep_tol = min(tol, self.length() / 3.0)
        ends = self._ends_editable()       # endpoints locked while in a room
        if ends and QLineF(scene_pos, self.p1).length() <= ep_tol:
            return "p1"
        if ends and QLineF(scene_pos, self.p2).length() <= ep_tol:
            return "p2"
        return None

    def mousePressEvent(self, e):
        if self.group() is not None:
            # grouped: let the group own the drag.  Running the wall-slide
            # / join logic on a group child mutates p1/p2 in the wrong
            # coordinate space and join_endpoints/grow_walls can collapse
            # walls -- ignore so the press falls through to the group.
            self._mode = None
            e.ignore()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(e)
            return
        sp = e.scenePos()
        # generous endpoint catch radius (~20 px on screen, larger when zoomed
        # in) so the little end-knob is easy to grab without missing -- but
        # never more than a third of the wall, so a SHORT wall keeps a grabbable
        # middle to body-slide perpendicular (else the end zones cover it all)
        hit = self._hit_endpoint(sp)
        near_p1 = hit == "p1"
        near_p2 = hit == "p2"
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if ctrl and not (near_p1 or near_p2):
            # Ctrl+click on the body toggles selection-set membership; Ctrl on
            # an endpoint instead starts an angle-snapped drag (handled below)
            self.setSelected(not self.isSelected())
            self._mode = None
            e.accept()
            return
        if not self.isSelected() and not ctrl:
            self.scene().clearSelection()
        self.setSelected(True)
        if self.rooms:                     # bring an owning room to the front
            self.primary_room.raise_to_front()
        # ...then lift THIS wall above its siblings so clicking the wall you
        # want never buries it behind a coincident/crossing room wall
        bring_to_front(self)

        self._ep_move = None               # a fresh gesture detaches nothing yet
        if near_p1:
            self._mode = "p1"
            self._anchor = QPointF(self.p2)
        elif near_p2:
            self._mode = "p2"
            self._anchor = QPointF(self.p1)
        else:
            self._mode = "move"
            self._press = QPointF(sp)
            self._o1 = QPointF(self.p1)
            self._o2 = QPointF(self.p2)
            # the whole collinear side slides as one (so an open-wall gap rides
            # along); perpendicular walls attached to the SIDE's endpoints then
            # stretch -- corner joints fully, T-joints sideways only
            self._slide_u = self.unit()
            self._run = self._collinear_run()
            run_ids = {id(w) for w in self._run}
            run_ends = [(w, a) for w in self._run for a in ("p1", "p2")]
            run_pts = [getattr(w, a) for w, a in run_ends]
            self._attached = []
            self._continuations = []      # collinear -- split, never dragged
            sc = self.scene()
            if sc is not None:
                for w in sc.items():
                    # SAME LEVEL ONLY (defect 12a). This scan was one of defect
                    # 12's unfiltered paths, and the promotion below raises the
                    # stakes: a cross-floor coincident end used to be a
                    # TRANSIENT mis-drag that ended with the mouse-up, but a
                    # shared vertex carries exactly one level, so sharing across
                    # floors would violate I2 outright or silently rewrite a
                    # wall's level, permanently. Filtered at the loop head, so
                    # cross-level sharing is impossible by construction rather
                    # than avoided by luck.
                    if (not isinstance(w, WallItem) or id(w) in run_ids
                            or w.floor != self.floor):
                        continue
                    for attr in ("p1", "p2"):
                        q = getattr(w, attr)
                        if any(QLineF(q, rp).length() < SHARE_TOL
                               for rp in run_pts):
                            if self._is_continuation(w):
                                self._continuations.append((w, attr))
                            else:
                                # RETIRED AT P4.5: this used to read
                                #   kind = "corner" if w.group() is None
                                #          else "rigid"
                                # and its justification, verbatim, was:
                                #
                                #   "a GROUPED neighbour still follows, but on
                                #    the old coordinate path -- grouping
                                #    duplicates a room's walls onto the
                                #    originals, so promoting one would wire a
                                #    group member to an outside wall
                                #    permanently, and what a group even IS
                                #    topologically is P4.5's question. Same
                                #    instinct as the `group() is None` gate
                                #    that keeps grouped walls out of coalesce."
                                #
                                # BOTH clauses expired here, in the same task
                                # the comment named. Grouping no longer
                                # duplicates anything (`duplicate_wall` is
                                # deleted), so a grouped coincident end is an
                                # ordinary coincident end and promoting it
                                # wires nothing that was not already one
                                # corner; and what a group IS is now answered
                                # -- a membership list over real items. A
                                # carve-out whose stated reason has expired is
                                # how a workaround becomes folklore, so it goes
                                # rather than being re-justified by silence.
                                self._attached.append(
                                    (w, attr, QPointF(q), "corner"))
                        else:
                            # a body-landing on ANY run wall, not just self
                            # (P4.2, mini-gate finding 5): the run slides as
                            # ONE line, so an end resting mid-span of any
                            # member must ride -- testing only self's body
                            # left a mid-run corner floating when the line
                            # moved out from under it
                            for rw in self._run:
                                rl = rw.length()
                                if rl < 1e-6:
                                    continue
                                ru = rw.unit()
                                vx = q.x() - rw.p1.x()
                                vy = q.y() - rw.p1.y()
                                s = vx * ru.x() + vy * ru.y()
                                if (0.0 < s < rl
                                        and abs(vy * ru.x()
                                                - vx * ru.y()) <= 0.75):
                                    self._attached.append(
                                        (w, attr, QPointF(q), "tee"))
                                    break
            run_ends = self._split_body_landings(run_ends)
            run_ends = self._split_outline_landings(run_ends)
            self._plan_vertex_moves(run_ends)

        if self._mode in ("p1", "p2"):
            moving = self.p1 if self._mode == "p1" else self.p2
            d = QLineF(self._anchor, moving)
            if d.length() > 1e-6:
                self._axis = QPointF(d.dx() / d.length(), d.dy() / d.length())
            else:
                self._axis = QPointF(1.0, 0.0)
        e.accept()

    def _endpoint_target(self, sp: QPointF, mods) -> QPointF:
        """Lengthen / shorten this wall.  The end rides the wall's own axis,
        grid-snapped, and STICKS to the projected line of a close orthogonal
        wall when it lines up (so you can pull an end into a corner) -- it
        never fuses to another wall's endpoint or body.  Shift = free re-angle;
        Ctrl = re-angle in fixed increments (45 deg etc.)."""
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return QPointF(sp)      # A6: unconstrained -- no grid, any angle
        if mods & Qt.KeyboardModifier.ControlModifier:
            return self._angle_snapped_target(sp)
        return self._axis_target(sp)

    def _angle_snapped_target(self, sp: QPointF) -> QPointF:
        """Ctrl-drag: swing the dragged end around the anchored end in fixed
        angular increments (SETTINGS['rotate_snap_deg'], default 15 deg), with a
        grid-snapped length -- so the user can build 45 deg and other off-axis
        walls, not just lengthen along the existing axis."""
        o = self._anchor
        dx, dy = sp.x() - o.x(), sp.y() - o.y()
        if math.hypot(dx, dy) < 1e-6:
            dx, dy = self._axis.x(), self._axis.y()
        step = math.radians(max(1.0, SETTINGS.get("rotate_snap_deg", 15.0)))
        ang = round(math.atan2(dy, dx) / step) * step
        length = max(MIN_WALL_LEN, wall_snap_len(math.hypot(dx, dy)))
        return QPointF(o.x() + math.cos(ang) * length,
                       o.y() + math.sin(ang) * length)

    def _axis_target(self, sp: QPointF) -> QPointF:
        o, u = self._anchor, self._axis
        s = (sp.x() - o.x()) * u.x() + (sp.y() - o.y()) * u.y()
        proj = self._project_to_orthogonal(o, u, s)
        if proj is not None:
            s = proj
        elif _axis_aligned(u):
            # A6 (0207 sec4.1): the end LANDS on the grid -- its coordinate
            # along the axis is rounded, not its distance from the anchor
            s = wall_snap_landing(o.x() * u.x() + o.y() * u.y(), s)
        else:
            s = wall_snap_len(s)    # an angled wall: out of A6, unchanged
        if s < MIN_WALL_LEN:                        # never collapse the wall
            s = MIN_WALL_LEN
        return QPointF(o.x() + u.x() * s, o.y() + u.y() * s)

    def _project_to_orthogonal(self, o: QPointF, u: QPointF, s: float):
        """The exact axis distance at which this wall's axis crosses the
        projected line of a NEARBY ORTHOGONAL wall, when the drag is within the
        stick tolerance of it -- else None (so it falls back to the grid).
        Snaps only to such lines, never to endpoints or bodies.

        THE STICK IS SCENE-SPACE, by the defect-13 ruling (P4.2): a gesture
        tolerance may pick the TARGET, but committed geometry derives from
        scene-space rules -- this threshold decides where the end LANDS, so a
        wall's final position must not depend on zoom. It used to widen by
        `16.0 / view_scale` (64" at 0.25x), which is exactly the zoom-
        dependent geometry defect 13 measured. The value is the vocabulary's
        own: WALL_PROJECT_STICK (3" since 0210-report.md -- it was 9", the
        schema's gesture
        tolerance -- the same radius draw-release already snaps ends within).
        The ~20px endpoint CATCH radius in `mousePressEvent` stays
        zoom-scaled by the same ruling: it only decides what you grabbed."""
        sc = self.scene()
        if sc is None:
            return None
        stick = WALL_PROJECT_STICK
        best_s, best_d = None, stick
        for w in sc.items():
            if (not isinstance(w, WallItem) or w is self
                    or w.length() < 1e-6):
                continue
            v = w.unit()
            if abs(u.x() * v.x() + u.y() * v.y()) > 0.12:      # not orthogonal
                continue
            p = line_intersection(o, u, w.p1, v)
            if p is None:
                continue
            sp_ = (p.x() - o.x()) * u.x() + (p.y() - o.y()) * u.y()
            if sp_ <= MIN_WALL_LEN:                 # behind / at the anchor
                continue
            d = abs(sp_ - s)                         # drag distance to the line
            if d <= best_d and \
                    dist_point_segment(p, w.p1, w.p2) <= WALL_PROJECT_NEAR:
                best_s, best_d = sp_, d
        return best_s

    def _corner_target(self, sp: QPointF, mods) -> QPointF:
        """Endpoint target for a room wall: move the end along the wall
        (Shift = any direction, Ctrl = fixed 15 deg increments), grid-snapped
        and sticking to an orthogonal wall's projected line, WITHOUT fusing to
        neighbours -- so the corner can be pulled away to open a side."""
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return QPointF(sp)      # A6: unconstrained -- no grid, any angle
        if mods & Qt.KeyboardModifier.ControlModifier:
            return self._angle_snapped_target(sp)
        return self._axis_target(sp)

    def _collinear_run(self):
        """The full room 'side' this wall lies on: every wall of the same room
        (real and dashed open walls) that is collinear with it.  Body-sliding
        the wall moves the whole side -- including the open-wall gap -- as one,
        so the dashed segment travels with the wall.

        THE ROOM-LESS `[self]` SHORT-CIRCUIT STAYS, and the P2.3 row's second
        predicted fix is REFUTED (P4.2). Ruling (e) asked for a
        vertex-adjacency gather here so an undo-split wall body-drags as one;
        implemented, it turned P3.3's anti-shear tests red -- `_tee_scene`
        (a wall, its collinear continuation, a stem at the shared corner) is
        topologically IDENTICAL to the undo-split segments, and P3.3's
        settled rule ("split first, shear never": the continuation keeps its
        vertex and stays exactly where it is) occupies that topology with
        three pinned tests. The representation cannot distinguish "one wall
        stored as two segments" from "two walls drawn end-to-end", so one
        rule must own the topology, and the settled one does. Pinned by the
        xfail `test_a_roomless_split_wall_body_drags_as_one_run`; the row
        needs a RULING (carry vs stay), not a third predicted fix."""
        if self.length() < 1e-6:
            return [self]
        u = self.unit()
        if not self.rooms:
            return [self]
        run = []
        side = {self}
        for r in self.rooms:
            side.update(r.walls)
        for w in side:
            if w is self:
                run.append(w)
                continue
            if w.length() < 1e-6:
                continue
            wu = w.unit()
            if abs(wu.x() * u.y() - wu.y() * u.x()) > 0.02:   # not parallel
                continue
            d = abs((w.p1.x() - self.p1.x()) * u.y()           # off this line?
                    - (w.p1.y() - self.p1.y()) * u.x())
            if d <= 1.5:
                run.append(w)
        return run

    def _is_continuation(self, w) -> bool:
        """True when `w` runs along the SAME LINE as the slide -- a collinear
        continuation past one of the run's endpoints.

        Same parallel tolerance as `_collinear_run`, because it is the same
        question asked of a wall that answered no to being in the run (it
        belongs to another room, or to none)."""
        if w.length() < 1e-6:
            return False
        wu, u = w.unit(), self._slide_u
        return abs(wu.x() * u.y() - wu.y() * u.x()) <= 0.02

    def _run_wall_under(self, p: QPointF, tol=0.75):
        """The run wall whose BODY (not its ends) the point `p` lands on."""
        for w in self._run:
            if w.length() < MIN_WALL_LEN:
                continue
            u = w.unit()
            vx, vy = p.x() - w.p1.x(), p.y() - w.p1.y()
            s = vx * u.x() + vy * u.y()
            if (SHARE_TOL < s < w.length() - SHARE_TOL
                    and abs(vy * u.x() - vx * u.y()) <= tol):
                return w
        return None

    def _split_body_landings(self, run_ends):
        """THE SPLIT RULE'S SECOND HALF (P3.4 (ii)). A neighbour's end resting
        on the run's BODY has, until now, had no vertex to be: P3.3 could only
        stretch it sideways from coordinates, which is a split-on-write per
        mouse event. Cutting the run wall at the landing point MAKES the vertex,
        and the landing is then promoted exactly as a corner is -- a T-junction
        stops being a coincidence the drag has to remember and becomes topology.

        Declines quietly wherever it cannot cut: a landing inside a doorway
        (P3.6's case, which `split_wall_at` refuses), or a wall too short to
        halve. Those stay `tee` on P3.3's coordinate path, so the worst case is
        the previous behaviour rather than a broken drag.

        Returns the run_ends, extended with each new segment's two ends."""
        if not any(kind == "tee" for *_rest, kind in self._attached):
            return run_ends
        sc = self.scene()
        for i, (w, attr, orig, kind) in enumerate(self._attached):
            if kind != "tee":
                continue
            host = self._run_wall_under(orig)
            if host is None:
                continue
            seg = split_wall_at(sc, host, orig, on_seg_tol=0.75)
            if seg is None:
                continue
            self._run.append(seg)
            run_ends = run_ends + [(seg, "p1"), (seg, "p2")]
            self._attached[i] = (w, attr, orig, "corner")
        return run_ends

    def _split_outline_landings(self, run_ends):
        """A ROOM CORNER resting on the run's BODY is a tee the wall gather
        cannot see (P4.2, mini-gate finding 6 -- fiveRoomDragSplit2 line 13):
        no wall END sits there, only an outline vertex, so the run slid out
        from under it and tore the room diagonal. Cut the run wall at the
        corner and point every coincident outline corner AT THE SPLIT VERTEX
        -- identity is what rides -- so the corner travels exactly as a
        promoted tee does. Duck-typed on `outline` (the cycle rule).
        Returns run_ends, extended with each new segment's ends."""
        sc = self.scene()
        if sc is None:
            return run_ends
        run_vids = {id(w.end_vertex(a)) for w, a in run_ends}
        for room in list(sc.items()):
            if getattr(room, "floor", None) != self.floor:
                continue
            for e in getattr(room, "outline", None) or ():
                if id(e.v) in run_vids:
                    continue
                p = QPointF(e.v.point())
                host = self._run_wall_under(p)
                if host is None:
                    continue
                seg = split_wall_at(sc, host, p, on_seg_tol=0.75)
                if seg is None:
                    continue
                self._run.append(seg)
                run_ends = run_ends + [(host, "p2"), (seg, "p1"),
                                       (seg, "p2")]
                vs = seg.end_vertex("p1")       # the junction vertex
                run_vids.add(id(vs))
                for other in sc.items():        # every coincident corner
                    if getattr(other, "floor", None) != self.floor:
                        continue
                    for oe in getattr(other, "outline", None) or ():
                        if (oe.v is not vs
                                and QLineF(oe.v.point(), p).length()
                                <= SHARE_TOL):
                            oe.v = vs
        return run_ends

    def _plan_vertex_moves(self, run_ends):
        """Turn the 0.6" coincidence discovery into REAL VERTEX SHARING, once,
        at drag start -- P3.3's whole content.

        Until now the drag *scanned* for coincident ends and moved each one by
        hand, which is split-on-write: the corner came apart and was rebuilt
        from coordinates on every mouse event. After this pass the ends that ARE
        one corner reference ONE `Vertex`, and the drag moves the vertex -- so a
        neighbour follows because it is the same corner, not because a loop
        remembered to drag it. That is the difference between geometry that
        happens to agree and topology.

        THE SPLIT RULE COMES FIRST, and it is a rule about what must NOT be
        shared. A wall collinear with the slide that continues past an endpoint
        cannot ride the corner: the slide is perpendicular, so moving the shared
        end would swing the continuation's far end and SHEAR it. So the corner
        is split -- the continuation gets its own vertex and stays exactly where
        it is -- before any sharing is created. Split first, shear never.

        Tee attachments are deliberately NOT promoted: they land on the dragged
        wall's BODY, not on a corner, so there is no vertex to share. They keep
        the sideways-only stretch, and become real topology at P3.4, where
        `split_edge` gives a body-landing a vertex to be."""
        # 1. split off the collinear continuations, before anything is shared.
        # Each split leaves a STATIONARY twin of the corner, recorded here --
        # step 4 must know where a continuation-bordered room's corner now
        # lives.
        stat_by_old = {}
        for w, attr in self._continuations:
            v = w.end_vertex(attr)
            if any(rw.end_vertex(ra) is v for rw, ra in run_ends):
                nv = Vertex.at(v.point())
                w.set_end_vertex(attr, nv)
                stat_by_old[id(v)] = nv

        # 2. the run's own ends are the corners this drag moves
        moves, by_id = [], {}
        for w, attr in run_ends:
            v = w.end_vertex(attr)
            dv = by_id.get(id(v))
            if dv is None:
                dv = by_id[id(v)] = _DragVertex(v)
                moves.append(dv)
            dv.ends.append((w, attr))

        # 3. promote each coincident neighbour end onto the corner it sits on
        self._promoted = 0
        for w, attr, orig, kind in self._attached:
            if kind != "corner":
                continue
            host = min(((rw, ra) for rw, ra in run_ends),
                       key=lambda t: QLineF(orig, getattr(t[0], t[1])).length())
            v = host[0].end_vertex(host[1])
            if w.end_vertex(attr) is not v:
                w.set_end_vertex(attr, v)
                self._promoted += 1
            by_id[id(v)].ends.append((w, attr))

        # 4. the room outlines holding these corners ride along (P3.5). A room
        # region is DERIVED from its outline, so this is the whole of "the rooms
        # either side resize when a party wall slides" -- there is no detection
        # pass left to do it, and there does not need to be.
        #
        # WHICH WAY A ROOM'S CORNER GOES IS DECIDED BY ITS OWN BOUNDARY
        # (defect 30, P4.2 -- and CORRECTED at the P4.2 mini-gate, where the
        # first cut's blanket follow tore a diagonal across the off-run rooms,
        # caught by Patrick's screenshot). The anti-shear split (step 1) makes
        # the old corner TWO corners: the run's, which the drag moves, and the
        # continuation's, which stays exactly where it was. A room bordered at
        # the corner by a RUN wall follows the run's vertex -- its edge must
        # stay on the dragged wall. A room bordered by the CONTINUATION keeps
        # the stationary vertex -- its edge must stay on the wall that did not
        # move, and dragging its corner is what drew the diagonal. The
        # perpendicular walls stretch between the two corners. Duck-typed on
        # `outline` because walls cannot import rooms (the cycle rule);
        # identity lookup makes a floor filter redundant (I2).
        # A room can also be bordered by BOTH at one corner -- a run wall on
        # one side and the continuation on the other, both along the slide
        # line (the run covers only PART of that room's side; found at the
        # P4.2 mini-gate, third finding: Master Suite's south side slides,
        # Hall's top side extends past the run's end). One corner cannot
        # serve two stretches that now sit on different lines, so it becomes
        # TWO corners with an OPEN step edge between them (`wall: null`,
        # drawn dashed -- there genuinely is no wall on the jog).
        sc = self.scene()
        run = set(self._run)
        su = self._slide_u

        def _run_backed(edge):
            return edge is not None and edge.wall is not None and edge.wall in run

        def _along_line(pa, pb):
            dx, dy = pb.x() - pa.x(), pb.y() - pa.y()
            ln = math.hypot(dx, dy)
            return (ln > 1e-6
                    and abs((dx / ln) * su.y() - (dy / ln) * su.x()) <= 0.05)

        for room in (sc.items() if sc is not None else ()):
            outline = getattr(room, "outline", None) or ()
            n = len(outline)
            steps = []                       # (index, kind) -- applied after
            for i, e in enumerate(outline):
                dv = by_id.get(id(e.v))
                if dv is None:
                    continue
                prev = outline[i - 1] if n > 1 else None
                run_prev, run_e = _run_backed(prev), _run_backed(e)
                stat = stat_by_old.get(id(e.v))
                if run_prev and not run_e and stat is not None \
                        and _along_line(e.v.point(),
                                        outline[(i + 1) % n].v.point()):
                    steps.append((i, "after"))   # prev moves, e stays
                elif run_e and not run_prev and stat is not None \
                        and _along_line(outline[i - 1].v.point(),
                                        e.v.point()):
                    steps.append((i, "before"))  # e moves, prev stays
                elif run_prev or run_e:
                    dv.edges.append(e)      # bordered by the dragged run:
                    continue                # the corner carries the room
                elif stat is not None:
                    e.v = stat              # bordered by the continuation:
                                            # the room keeps the old corner
            if steps and hasattr(room, "prepareGeometryChange"):
                room.prepareGeometryChange()
            for i, kind in reversed(steps):
                e = outline[i]
                dv = by_id[id(e.v)]
                stat = stat_by_old[id(e.v)]
                if kind == "after":
                    # ... prev_edge -> [moved] --step-- [stat] -> e ...
                    step = type(e)(e.v, None)
                    e.v = stat
                    room.outline.insert(i, step)
                    dv.edges.append(step)
                else:
                    # ... prev_edge -> [stat] --step-- [moved] -> e ...
                    room.outline.insert(i, type(e)(stat, None))
                    dv.edges.append(e)
        self._vmoves = moves

    def _drag_end_to(self, attr, p: QPointF):
        """Stretch ONE end to `p` -- the endpoint drag, on the vertex ops.

        THE SEMANTICS ARE UNCHANGED AND ARE THE POINT: an endpoint drag DETACHES
        this end from any corner it shared ("this wall's end moved, and anything
        sharing it did not") -- `Vertex.at`'s contract, and the designed
        open-side behaviour (defect 30's row draws exactly this line against the
        BODY drag, where the corner carries everything on it).

        What changes is WHEN the detach happens. Assigning `p1`/`p2` split on
        every mouse-move event, so one gesture minted a fresh `Vertex` -- and a
        fresh uid -- several times over, re-seating the end's opening anchors
        each time. **The split belongs to the GESTURE, not to the event.** So it
        happens once, lazily, on the first event that actually moves the end;
        afterwards the detached corner is RELOCATED, which is identity-carrying,
        exactly as the body drag has done since P3.3.

        Lazily, because a press-and-release that never moves must not take a
        corner apart. That no-op is behaviour worth keeping, not an accident --
        it is why `relocated_to` also returns `self` when nothing moved."""
        dv = self._ep_move
        if dv is None:
            cur = self.end_vertex(attr)
            here = cur.point()
            if p.x() == here.x() and p.y() == here.y():
                return                      # not moved yet: stay shared
            # the one deliberate split of this gesture. `set_end_vertex` carries
            # any opening anchored to the old corner across, because the
            # replacement is in the same place (`_fuse_anchors`).
            fresh = Vertex.at(here)
            self.set_end_vertex(attr, fresh)
            dv = self._ep_move = _DragVertex(fresh)
            dv.ends.append((self, attr))
        dv.apply(p.x() - dv.orig.x(), p.y() - dv.orig.y())

    def mouseMoveEvent(self, e):
        if self._mode is None:
            return
        sp = e.scenePos()
        target = (self._corner_target if self.rooms
                  else self._endpoint_target)
        if self._mode in ("p1", "p2"):
            self._drag_end_to(self._mode, target(sp, e.modifiers()))
            sc = self.scene()
            win = sc.parent() if sc is not None else None
            if hasattr(win, "show_wall_readout"):
                win.show_wall_readout(self, self._mode)
        elif self._mode == "move":
            delta = QPointF(sp.x() - self._press.x(), sp.y() - self._press.y())
            # slide only orthogonally to the wall: each end rides the line
            # projected perpendicular from its starting point, so attached
            # rooms stay rectangular instead of shearing. (A "Ctrl: move
            # freely" branch stood here; a Ctrl press on the body toggles
            # selection and never starts a drag, so it could not be reached
            # -- 0207-report.md sec3, removed with A6.)
            ux, uy = self._slide_u.x(), self._slide_u.y()
            nx_, ny_ = -uy, ux
            s = delta.x() * nx_ + delta.y() * ny_
            if _axis_aligned(self._slide_u):
                # A6 (0207 sec4.1): the wall LANDS on the grid -- its own
                # coordinate across is rounded, not the distance slid, so
                # an off-grid wall comes onto the grid when it is moved.
                # WHEN IT IS MOVED: a drag with under an inch of sideways
                # travel -- a click that wobbled, a drag ALONG the wall --
                # is not a slide and moves nothing. Without this an off-grid
                # wall jumped to its grid line on any touch; measured on
                # `dragWallFuseStraggler.fpm`, whose line 5 drags down the
                # interior column and shifted it 1.44in sideways.
                if abs(s) < SNAP_STEP:
                    s = 0.0
                else:
                    s = wall_snap_landing(
                        self._o1.x() * nx_ + self._o1.y() * ny_, s)
            else:
                s = wall_snap_len(s)    # an angled wall: out of A6
            dx, dy = nx_ * s, ny_ * s
            # P3.3: MOVE THE VERTICES. One move per corner carries the whole
            # collinear side (self + the open-wall gap + any collinear
            # neighbour) AND every promoted corner joint, because they are all
            # ends of the same vertices now -- there is nothing left to keep in
            # step by hand.
            for dv in self._vmoves:
                dv.apply(dx, dy)
            for w in self._run:
                if w is not self:
                    w.rebuild()
            # what could not be promoted still moves by coordinate. T-joints
            # follow only the sideways part of the slide so they stretch
            # instead of tilting -- a body-landing has no vertex to share
            # until P3.4 makes one. The `rigid` kind retired at P4.5 with the
            # group carve-out that produced it, so "tee" is the only
            # coordinate case left here.
            ux, uy = self._slide_u.x(), self._slide_u.y()
            along = dx * ux + dy * uy
            px, py = dx - along * ux, dy - along * uy
            for w, attr, orig, kind in self._attached:
                if kind == "tee":
                    w.detach_end(attr, QPointF(orig.x() + px,
                                               orig.y() + py))
                w.rebuild()
        self.rebuild()
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._mode is not None:
            # A wall is left exactly where the drag put it -- never snapped to
            # another wall on release, so a body-slide can't yank an end over
            # and tilt the wall.  Stretching an end (p1/p2) only sticks to an
            # orthogonal projected line while dragging (and a free wall fuses
            # if it now overlaps a same-type one); the angle changes only with
            # Shift.
            endpoint_edit = self._mode in ("p1", "p2")
            corner_drag = endpoint_edit and bool(self.rooms)
            if self._mode == "move":
                # a mixed-corner STEP inserted at press collapses to nothing
                # when the drag ends where it began (P4.2)
                collapse_degenerate_outline_edges(self.scene(), self.floor)
            # fuse if it now overlaps -- at the GESTURE tolerance (A6's 3in;
            # 0210-report.md sec6), so a wall slid to one grid step from a
            # parallel one stays a wall, not a merge
            merge_wall(self.scene(), self, perp_tol=GESTURE_WELD_IN)
            sc_after = self.scene()
            if (endpoint_edit and sc_after is not None
                    and editing_enabled("auto_weld")):
                # ruling 2, tier 1 (P4.3): an end dragged to rest inside a
                # doorway snaps to a jamb within the join tolerance -- a
                # deliberate, narrow exception to "left exactly where the
                # drag put it", taken by the ruling; only the end this drag
                # moved is considered. Runs BEFORE the binding repairs so
                # they re-derive from the final geometry.
                snap_end_to_doorway_jamb(sc_after, self, ends=(self._mode,))
            if sc_after is not None:
                # derived-state repair at the gesture's end (P4.2, mini-gate
                # findings 4+5): the merge can absorb a wall a neighbour's
                # outline still names (dead ref), and a stretched/shrunk
                # perpendicular can leave an edge only PARTLY covered by its
                # named wall -- a latent tear the NEXT drag turns diagonal.
                # Bindings and outline structure re-derive; no coordinate
                # moves.
                from floorplanner.rooms import (  # late (cycle)
                    repair_edge_bindings, share_outline_vertices,
                    split_partially_covered_edges)
                for room in sc_after.items():
                    if (getattr(room, "outline", None)
                            and getattr(room, "floor", None) == self.floor):
                        repair_edge_bindings(sc_after, room)
                        # re-adopt the walls' corner vertices: an outline
                        # corner left coincident-but-DISTINCT from the wall
                        # network's vertex cannot ride the next drag (the
                        # close_gap stranding class; fiveRoomDragSplit2
                        # line 13 accumulated one through a long sequence)
                        share_outline_vertices(room)
                        split_partially_covered_edges(sc_after, room)
            if (endpoint_edit and self.scene() is not None
                    and editing_enabled("auto_weld")):
                # defect 25 (P4.1b): an end dragged into a doorway reports at
                # the gesture, not at the next document walk -- and only the
                # end this drag moved, so an old landing is not re-announced.
                # Gated with the weld pass (P4.3, ruling 2): with auto_weld
                # off or under shuffle an unwelded end is the intended state,
                # and the message would be nagging the mode for working.
                report_doorway_landings(self.scene(), self,
                                        "dragging a wall end",
                                        ends=(self._mode,))
            rebuild_all_walls(self.scene())
            # dragging a corner back so the room is fully walled again fuses
            # the wall back in: re-lock its corners (right-click to detach
            # again)
            # P3.5: "fully walled again" is a question about the room's OUTLINE
            # -- does a wall span every edge? -- which is what `open_edges()`
            # answers. It used to be asked of a dashed placeholder item, and
            # asking THAT would have re-locked the wall on the very drag that
            # opened the side. The placeholder went at P3.7.
            if (corner_drag and self._corners_unlocked
                    and not any(r.open_edges() for r in self.rooms)):
                self._corners_unlocked = False
                self.primary_room.raise_to_front()   # normalise z to siblings
            # D42 (G4): the SAME report the group bake gives, at a second
            # caller. P4.5 §2a put the gesture-time self-intersection check in
            # at bake and recorded that the drag was knowingly uncovered,
            # because there is no shared vertex-translation applier to attach
            # it to -- three structurally identical ones exist. This does NOT
            # unify them (that is the Phase 6 applier task, and D42 stays open
            # for it); it adds the missing caller.
            #
            # AT RELEASE, NOT IN `_DragVertex.apply`. The applier runs on every
            # mouse-move event, and the view repaints the whole scene on each
            # one -- an edges-squared check there would be the per-event cost
            # the drag was built to avoid, and the message would fire and clear
            # dozens of times mid-gesture. A fault is worth saying once, when
            # the gesture ends.
            #
            # SCOPED BY IDENTITY, which is defect 30's lesson: ask the corner
            # who holds it. `self.rooms` is the wrong gather -- a room can hold
            # a moved corner while owning no wall in the dragged run, and that
            # room is exactly the one that deforms.
            self._report_deformed_rooms()
        self._mode = None
        self._ep_move = None
        e.accept()

    def _report_deformed_rooms(self):
        """Say so if this drag left a room's outline crossing itself (D42).

        The rooms this gesture CARRIED, by identity: the corners a body drag
        moved (`_vmoves`) plus the one an endpoint drag detached (`_ep_move`),
        each holding its CURRENT vertex -- `apply` relocates the vertex and
        rebinds `dv.v`, so this is the corner as it now stands, not as it
        started. `rooms_holding` then asks which outlines hold those corners.

        Returns the rooms reported, so a caller (and a test) can see what it
        said rather than inferring it from a status line.
        """
        sc = self.scene()
        if sc is None:
            return []
        from floorplanner.rooms import (  # late (cycle)
            report_self_intersections, rooms_holding,
        )
        moved = [dv.v for dv in (self._vmoves or [])]
        if self._ep_move is not None:
            moved.append(self._ep_move.v)
        if not moved:
            return []
        return report_self_intersections(
            sc, rooms_holding(sc, {id(v) for v in moved}))

    def mouseDoubleClickEvent(self, e):
        """The wall's property sheet (Patrick, 2026-10-10: "a dialog box when
        I double click on a wall"). The press that precedes a double-click
        has already armed a drag; disarm it, since the dialog takes over."""
        if self.group() is not None or e.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(e)
            return
        self._mode = None
        self.open_properties()
        e.accept()

    def open_properties(self):
        """Open the wall-properties dialog; apply on OK, nothing on Cancel.
        Returns the dialog's result code."""
        from floorplanner.wallprops import WallPropertiesDialog   # late (UI, above walls)
        sc = self.scene()
        view = sc.views()[0] if sc is not None and sc.views() else None
        dlg = WallPropertiesDialog(self, view)
        code = dlg.exec()
        if code == QDialog.DialogCode.Accepted:
            dlg.apply()
            win = sc.parent() if sc is not None else None
            if hasattr(win, "_commit_if_changed"):
                win._commit_if_changed()
        return code

    def contextMenuEvent(self, e):
        from floorplanner.rooms import detach_wall_from_room  # late (cycle)
        menu = QMenu()
        # SNAP TO GRID ORTHOGONAL (0110-ruling.md, built first of the two
        # snap actions SS5 orders -- the safer variant). The anchor is
        # WHICHEVER END THE CLICK LANDED NEAR, `_hit_endpoint` reusing
        # `mousePressEvent`'s own hit test rather than a second one. Always
        # shown, only enabled with an anchor -- a stable menu shape reads
        # better than one that reflows by click position.
        hit_end = self._hit_endpoint(e.scenePos())
        a_snap_ortho = menu.addAction("Snap to Grid Orthogonal")
        a_snap_ortho.setEnabled(hit_end is not None)
        if hit_end is None:
            a_snap_ortho.setToolTip("Right-click near one end to choose it "
                                    "as the anchor.")
        # SNAP TO GRID (plain, 0108-ruling.md, built second per
        # 0110-ruling.md SS5 -- its tilt hazard is now a named limitation,
        # not a surprise: both ends round INDEPENDENTLY, no anchor, so a
        # wall whose ends straddle a grid line can come out tilted. Always
        # enabled -- no endpoint proximity needed, unlike the orthogonal
        # variant. MULTI-SELECT APPLIES TO EACH SELECTED WALL IN TURN
        # (0108-ruling.md SS4), handled in `_snap_to_grid` itself.
        a_snap_plain = menu.addAction("Snap to Grid")
        # THE 15-DEGREE PLACEHOLDER (0110-ruling.md SS4/SS5 tier 3): DISABLED,
        # not silent -- a menu item that does nothing when clicked is a
        # defect, so it exists and says why it cannot be clicked. No
        # arithmetic exists for it (SS3: `tan 15deg` is irrational, so no
        # wall at 15 degrees can have both ends on any grid, at any length).
        a_snap_15 = menu.addAction("Snap to 15deg grid…")
        a_snap_15.setEnabled(False)
        a_snap_15.setToolTip("Not yet specified -- a wall at 15 degrees "
                             "cannot have both ends on the grid; see "
                             "0110-ruling.md SS3.")
        menu.addSeparator()
        # SETTABLE WALL TYPES (Phase 5). The seven the document already knows,
        # not the two this menu used to offer -- `wall.type` has carried the
        # landscape types since P0.7 and nothing could set them. Labels carry
        # the thickness from the model's table (D73) rather than a literal, so
        # a menu entry cannot drift from what the wall will actually be.
        a_types = {}
        for _k, _label in WALL_TYPE_LABELS:
            _act = menu.addAction(f"{_label} ({fmt_in(STD_T[_k])})")
            _act.setCheckable(True)
            _act.setChecked(self.wall_type == _k)
            a_types[_act] = _k
        a_detach = None
        if self.rooms:
            menu.addSeparator()
            a_detach = menu.addAction("Detach wall from room")
        menu.addSeparator()
        a_del = menu.addAction("Delete wall")
        a_front, a_back = add_front_back_actions(menu)
        chosen = menu.exec(e.screenPos())
        if handle_front_back(self, chosen, a_front, a_back):
            e.accept()
            return
        sc = self.scene()
        if chosen is a_snap_ortho and hit_end is not None:
            self._snap_to_grid_orthogonal(hit_end)
        elif chosen is a_snap_plain:
            self._snap_to_grid()
        elif chosen in a_types:
            self.wall_type = a_types[chosen]
            self.rebuild()
        elif a_detach is not None and chosen is a_detach and sc is not None:
            self.setSelected(True)
            detach_wall_from_room(sc, self)   # opens the vacated edge
        elif chosen is a_del and sc is not None:
            delete_wall(sc, self)   # room survives via its outline; edge opens
        e.accept()

    def _snap_to_grid_orthogonal(self, which):
        """0110-ruling.md SS2: make THIS wall exactly axis-aligned AND both
        ends land on the alignment grid, anchored at `which` ("p1" / "p2",
        whichever end the context menu was opened near).

        Walks the scene into a document (the same `report=` seam
        0101-ruling.md named), resolves this `WallItem` to its document id
        via the out-param map, and the CLICKED end to 'v1'/'v2' by nearest
        SCENE POSITION rather than trusting any p1/p2-to-v1/v2 label
        convention -- the bridge's own v1/v2 assignment is not guaranteed to
        preserve scene orientation across a merge or split.

        Refuses (nothing applied, status line says why) or applies via
        `close_gap` -- the SAME identity-carrying relocation primitive the
        batch repair uses, so a shared corner's other walls and any room
        outline holding it follow by construction (P3.1) -- one call per
        vertex, both folded into the one undo step the app's own debounced
        commit already gives a single scene mutation."""
        from floorplanner.design.bridge import design_from_scene  # late (cycle)
        from floorplanner.design.validate import snap_wall_to_grid_orthogonal
        sc = self.scene()
        win = sc.parent() if sc is not None else None
        if win is None or not hasattr(win, "status"):
            return
        import warnings
        rep = {}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            doc = design_from_scene(win, report=rep).to_dict()
        wall_items = rep.get("wall_items", {})
        wall_id = next((k for k, v in wall_items.items() if v is self), None)
        w = next((x for x in doc["walls"] if x["id"] == wall_id), None)
        if wall_id is None or w is None:
            win.status("Could not identify this wall in the document -- "
                      "nothing changed.")
            return
        V = {v["id"]: (v["x"], v["y"]) for v in doc["vertices"]}
        clicked_pt = self.p1 if which == "p1" else self.p2
        d1 = QLineF(clicked_pt, QPointF(*V[w["v1"]])).length()
        d2 = QLineF(clicked_pt, QPointF(*V[w["v2"]])).length()
        endpoint_attr = "v1" if d1 <= d2 else "v2"

        res = snap_wall_to_grid_orthogonal(
            doc, wall_id, endpoint_attr, SETTINGS["wall_snap_in"])
        if res["refused"] is not None:
            win.status(f"Snap to Grid Orthogonal refused ({res['refused']}) "
                      f"-- nothing changed.")
            return
        if not res["relocations"]:
            win.status("Already exactly orthogonal and on grid -- nothing "
                      "to snap.")
            return
        levels = {lv["id"]: lv["name"] for lv in doc.get("levels", [])}
        moved_desc = []
        for lvl, old, new in res["relocations"]:
            close_gap(sc, QPointF(*new), QPointF(*old),
                     floor=levels.get(lvl, lvl), tol=1e-4)
            moved_desc.append(
                f"({fmt_ft2(old[0])}, {fmt_ft2(old[1])}) -> "
                f"({fmt_ft2(new[0])}, {fmt_ft2(new[1])})ft")
        msg = f"Snapped wall {wall_id} to grid, exactly orthogonal: " \
              f"{', '.join(moved_desc)}."
        if res["worsened"]:
            msg += (f" Less aligned now: {', '.join(res['worsened'])} "
                   f"-- unchanged, just worse; select and snap it next.")
        win.status(msg)

    def _snap_to_grid(self):
        """0108-ruling.md, amended by 0109-ruling.md SS3: both of THIS
        wall's endpoints snap independently to the nearest grid point --
        NO anchor, unlike `_snap_to_grid_orthogonal`, so no endpoint hit
        test is needed to fire it.

        MULTI-SELECT APPLIES TO EACH SELECTED WALL IN TURN (0108-ruling.md
        SS4): if more than one `WallItem` is selected when the menu opens,
        every one of them snaps, not just the wall that was right-clicked.
        THE GUARDS ARE RE-EVALUATED BETWEEN WALLS, NOT PRECOMPUTED
        (0082-ruling.md SS3's stale-predicate lesson, which the batch
        repair paid for once already): the document is walked FRESH before
        each wall's turn, so a snap that moved a shared corner is already
        visible to the next wall sharing it, rather than judged against a
        snapshot taken before the batch started."""
        sc = self.scene()
        win = sc.parent() if sc is not None else None
        if win is None or not hasattr(win, "status"):
            return
        selected = [it for it in sc.selectedItems() if isinstance(it, WallItem)]
        targets = selected if self in selected else [self]

        from floorplanner.design.bridge import design_from_scene  # late (cycle)
        from floorplanner.design.validate import snap_wall_to_grid
        step = SETTINGS["wall_snap_in"]
        n_snapped, refusals, worsened_all = 0, [], []
        for wall_item in targets:
            import warnings
            rep = {}
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                doc = design_from_scene(win, report=rep).to_dict()
            wall_items = rep.get("wall_items", {})
            wall_id = next((k for k, v in wall_items.items()
                           if v is wall_item), None)
            if wall_id is None:
                continue
            res = snap_wall_to_grid(doc, wall_id, step)
            if res["refused"] is not None:
                refusals.append(f"{wall_id} ({res['refused']})")
                continue
            if not res["relocations"]:
                continue                       # already exactly on grid
            levels = {lv["id"]: lv["name"] for lv in doc.get("levels", [])}
            for lvl, old, new in res["relocations"]:
                close_gap(sc, QPointF(*new), QPointF(*old),
                         floor=levels.get(lvl, lvl), tol=1e-4)
            n_snapped += 1
            worsened_all.extend(res["worsened"])

        parts = []
        if n_snapped:
            parts.append(f"{n_snapped} wall(s) snapped to grid")
        if refusals:
            parts.append(f"{len(refusals)} refused: {', '.join(refusals)}")
        if not parts:
            parts.append("Already exactly on grid -- nothing to snap.")
        msg = "; ".join(parts) + "."
        if worsened_all:
            msg += (f" Less aligned now: "
                   f"{', '.join(sorted(set(worsened_all)))}.")
        win.status(msg)


class OpeningItem(QGraphicsItem):
    """A door, window or GATE.  Child of its wall; local x runs along the
    wall, local y across the thickness.

    A GATE is constructed exactly as a door and paints exactly as a door; the
    only thing that differs is the wall it is in, and therefore its THICKNESS
    -- a railing is 2" against an exterior wall's 6", so the gate is drawn at
    2" without a single line of gate-specific drawing code. **Thinness is the
    channel, because thinness is what is actually different**, and it costs no
    dash and no new colour -- both of which already carry other meanings here
    (a floating room's boundary, and the P4.5 fault signature).

    **ANCHORED TO A NAMED END (P3.6), not measured from `p1`.** The opening
    holds the `Vertex` it is dimensioned off and `offset_in`, the distance from
    that corner to its NEAR EDGE -- which is how a drawing dimensions a door,
    and what the v5 schema stores. `s` (the centre's distance from `p1`) stays
    as a read-through property so every existing caller keeps working: the
    compat-shim discipline P3.1 used for `p1`/`p2` and P3.2 for `corners`.

    The anchor is a VERTEX and not the string "v1"/"v2", which is what makes
    the schema's three claims true rather than approximately true:
      * STRETCHED at the far end -- the offset is from the corner that did not
        move, so nothing slides;
      * REVERSED -- swapping which end is `p1` renames the ends and moves no
        geometry, and an opening anchored to a corner does not care what that
        corner is currently called;
      * SPLIT -- the opening goes with the segment its anchor corner is on,
        which is R2's rule stated literally rather than reconstructed from
        coordinates.
    Absolute `s` survives none of the three, which is the whole of defect 7."""

    def __init__(self, wall: WallItem, kind: str, code: str, s: float):
        super().__init__(wall)
        self.wall = wall
        self.kind = kind                  # 'door' | 'window'
        self.code = "3280"
        self.width, self.height = 32.0, 80.0
        self.door_type = "LH"
        self.swing = -1                   # -1 / +1 : which face it swings to
        # 0255: the window's sill over its level's base; None = the plan's
        # default (`DEFAULT_SILL_IN` in model.py), which the 3D builder, the
        # DXF export and the property sheet all use when the record does
        # not say. Written only once it is set, so a record that never said
        # goes on not saying. `_v5_extra` carries the opening keys the scene
        # does not model (`head_in`) across a round trip, as a wall's does.
        self.sill_in = None
        self._v5_extra = {}
        self._uid = None                  # 0265: the session label, O<n>, minted on first read
        self.anchor_v = None              # the Vertex this is dimensioned off
        self.offset_in = 0.0              # ...to the opening's NEAR EDGE
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(OPENING_Z)
        self.set_code(code, rebuild=False)      # sets width, which s needs
        # NEARER END, ties toward v1 (R4) -- the same rule `bridge._walls_of`
        # already emits with, so the scene and the document agree on which end
        # a given opening is dimensioned off and canonical form round-trips.
        length = wall.length()
        self.anchor_v = wall.end_vertex("p1" if s <= length / 2.0 else "p2")
        self.s = s
        self.sync()

    # -- the anchor -----------------------------------------------------------
    def _anchor_attr(self) -> str:
        """"p1" / "p2" -- which end this opening is dimensioned off, resolved by
        IDENTITY and SELF-HEALING.

        Object identity first, because it holds in the common case and costs
        nothing. When it fails the corner has been RELOCATED (P3.3 mints a new
        `Vertex` carrying the same uid), so the uid still matches and the anchor
        is re-pointed at the new object -- once per move, not once per read.
        That matters: `s` is read on every rebuild and every paint, and forcing
        a uid mint per read is exactly the allocation P3.1 had to remove."""
        w = self.wall
        # A DELETED WALL IS A HARD CRASH, not an exception (P3.6). `s` became a
        # property here, so it now touches `self.wall` on every read -- and an
        # `OpeningItem` outlives its wall's C++ object often enough to matter
        # (teardown, undo restore, a fractured wall's discarded segments). The
        # old stored float never dereferenced anything. Same `sip.isdeleted`
        # guard `WallItem.itemChange` and `RoomItem.itemChange` already carry.
        if w is None or sip.isdeleted(w):
            return "p1"
        v1, v2 = w.end_vertex("p1"), w.end_vertex("p2")
        if self.anchor_v is v1:
            return "p1"
        if self.anchor_v is v2:
            return "p2"
        if self.anchor_v is not None:
            uid = self.anchor_v._uid          # no mint: None means never named
            if uid is not None:
                if v1._uid == uid:
                    self.anchor_v = v1
                    return "p1"
                if v2._uid == uid:
                    self.anchor_v = v2
                    return "p2"
        self.anchor_v = v1                    # orphaned -> re-seat on v1
        return "p1"

    def anchor_from(self, wall=None) -> str:
        """"v1" / "v2" -- the anchor as the DOCUMENT names it."""
        return "v1" if self._anchor_attr() == "p1" else "v2"

    @property
    def s(self) -> float:
        """Distance of the opening's CENTRE from `wall.p1` -- derived from the
        anchor, so it moves when the anchored corner does and not otherwise."""
        if self.wall is None or sip.isdeleted(self.wall):
            return self.offset_in + self.width / 2.0
        if self._anchor_attr() == "p2":
            return self.wall.length() - self.offset_in - self.width / 2.0
        return self.offset_in + self.width / 2.0

    @s.setter
    def s(self, value: float):
        """Place the centre at `value` from `p1`, re-expressed against the end
        this opening is dimensioned off. The drag writes through here."""
        if self._anchor_attr() == "p2":
            self.offset_in = (self.wall.length() - float(value)
                              - self.width / 2.0)
        else:
            self.offset_in = float(value) - self.width / 2.0

    def fits(self) -> bool:
        """False when the opening no longer lies within its wall -- the
        condition `rebuild`'s clamp used to hide by sliding the door (P3.6)."""
        half = self.width / 2.0
        return -1e-6 <= self.s - half and self.s + half <= self.wall.length() + 1e-6

    # -- data -----------------------------------------------------------------
    def set_code(self, code: str, rebuild: bool = True):
        w, h = parse_wwhh(code)
        if w > self.wall.length():
            raise ValueError("Opening is wider than the wall.")
        # A RESIZE IS ABOUT THE CENTRE, not about the anchored edge (P3.6).
        # `offset_in` runs to the NEAR EDGE, so leaving it alone while the width
        # changes grows the opening away from its anchor -- which pushed an
        # auto-sized garage door clean off the end of its wall and was caught by
        # shadow mode as I7. Widening a door in place is what a user means, so
        # the centre is held and the offset re-derived.
        centre = self.s if self.anchor_v is not None else None
        self.code = code.strip()
        self.prepareGeometryChange()
        self.width, self.height = w, h
        self._v5_extra.pop("head_in", None)   # a head the record said was for the old height
        if centre is not None:
            self.s = centre
        if rebuild:
            self.wall.rebuild()           # re-cuts the gap, re-syncs children

    @property
    def uid(self) -> str:
        """The opening's session label (`O3`), minted on first read; a load
        adopts the file's own id (labels.py)."""
        if self._uid is None:
            self._uid = _labels.mint("O")
        return self._uid

    def set_sill(self, sill_in):
        """0255: the window's sill over the level (None = the plan's default).
        A head the record carried was measured from the old sill: dropped."""
        self.sill_in = None if sill_in is None else float(sill_in)
        self._v5_extra.pop("head_in", None)
        self.update()

    def data(self) -> dict:
        """What a copy of this opening carries besides kind, code and station:
        the door's type and swing, the window's sill, the unmodelled keys.
        Every site that re-makes an opening (a merge, a split, an extract,
        a paste) takes this and hands it to `adopt`, so a new field is
        carried everywhere by being named here once."""
        return {"door_type": self.door_type, "swing": self.swing,
                "sill_in": self.sill_in, "extra": dict(self._v5_extra)}

    def adopt(self, data: dict):
        """The inverse of `data`; a dict from an older clipboard (no sill) is
        fine -- the window then sits at the plan's default."""
        self.door_type = data.get("door_type", self.door_type)
        self.swing = data.get("swing", self.swing)
        sill = data.get("sill_in")
        self.sill_in = None if sill is None else float(sill)
        self._v5_extra = dict(data.get("extra") or {})

    def set_door_type(self, name: str):
        """Change the door type; garage doors auto-size an undersized
        opening to their standard size (if the wall is long enough)."""
        self.prepareGeometryChange()
        self.door_type = name
        if name in GARAGE_DEFAULTS:
            code, min_w = GARAGE_DEFAULTS[name]
            if self.width < min_w:
                try:
                    self.set_code(code)
                except ValueError:
                    pass                  # wall too short: keep the size
        self.update()

    def sync(self):
        """Reposition/orient on the wall after any wall geometry change."""
        self.prepareGeometryChange()
        self.setPos(self.wall.point_at(self.s))
        self.setRotation(math.degrees(self.wall.angle_rad()))
        self.update()

    # -- QGraphicsItem ---------------------------------------------------------
    def boundingRect(self) -> QRectF:
        # Tightly bound only what paint() actually draws (local coords: x
        # along the wall, y across it).  A swing arc / overhead outline
        # reaches out on its swing side; everything else stays in the
        # opening footprint.  (A symmetric width+16 margin made the rect
        # huge for wide openings, ballooning any enclosing group's box.)
        w, t = self.width, self.wall.t
        x0, x1, y0, y1 = -w / 2, w / 2, -t / 2, t / 2
        if self.kind in ("door", "gate"):
            # 0279: a GATE paints a door's leaf and swing (`_paint_door`)
            # and was bounded as a window -- its arc reached ~40in past the
            # box, a trail under a minimal repaint
            dt = self.door_type
            reach = {"LH": w, "RH": w, "FRENCH": w / 2,
                     "BIFOLD": 0.4 * w}.get(dt, w if self.kind == "gate" else 0.0)
            if dt in GARAGE_DEFAULTS:
                reach = min(self.height, 96.0)
            if self.swing < 0:
                y0 -= reach
            else:
                y1 += reach
            if dt == "POCKET":
                x0 -= w               # the panel slides into the wall
        pad = 18.0                    # line widths + the WWHH label
        return QRectF(x0 - pad, y0 - pad,
                      (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad)

    def shape(self) -> QPainterPath:
        w, t = self.width, self.wall.t
        p = QPainterPath()
        p.addRect(QRectF(-w / 2, -t / 2 - 1, w, t + 2))
        return p

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, t = self.width, self.wall.t
        ghost = floor_display_mode(self.wall.floor) != "active"
        ink = QPen(FLOOR_GHOST if ghost else QColor(20, 20, 20), 0)
        painter.setPen(ink)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # jambs (the cut ends of the wall)
        painter.drawLine(QPointF(-w / 2, -t / 2), QPointF(-w / 2, t / 2))
        painter.drawLine(QPointF(w / 2, -t / 2), QPointF(w / 2, t / 2))
        if ghost:                            # gray jambs only on non-active floors
            return

        if self.kind == "window":
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawRect(QRectF(-w / 2, -t / 2, w, t))
            painter.drawLine(QPointF(-w / 2, 0), QPointF(w / 2, 0))   # glazing
        else:
            # A GATE IS DRAWN LIGHTER THAN A DOOR (D74). The conventional gate
            # is a break in the run plus a quarter-circle swing arc, lighter
            # than a door's -- and the BREAK now comes for free, because the
            # wall's decoration skips its opening spans, so the ticks stop
            # either side of this opening and resume after it.
            #
            # Thinness used to be asked to carry the whole difference and could
            # not: it is a real quantity (the railing's 2"), so it says how
            # thick the gate is and nothing about what it is.
            if self.kind == "gate":
                painter.setPen(QPen(GATE_INK, 0))
            self._paint_door(painter, w, t)
            painter.setPen(ink)

        # WWHH label, kept clear of the swing side -- the opening's callout
        # (0263): in the plan's callout ink, and only while Show > Item
        # callouts is on (the selected opening keeps it)
        from floorplanner.annotations import callout_text, callouts_shown, draw_callout
        f = QFont()
        f.setPixelSize(6)
        painter.setFont(f)
        # the size code is part of the opening's symbol and always draws, in
        # its own grey; the SESSION LABEL is the item annotation (0267): the
        # one callout font and colour, on the other side of the wall from
        # the code so neither covers the other
        painter.setPen(QPen(QColor(70, 70, 90) if not self.isSelected()
                            else QColor(0, 122, 255), 0))
        label = (self.code if self.kind in ("window", "gate")
                 else f"{self.code} {self.door_type}")
        if self.kind == "door" and self.swing < 0:
            ty, cy = t / 2 + 9, -t / 2 - 3
        else:
            ty, cy = -t / 2 - 3, t / 2 + 9
        painter.drawText(QPointF(-w / 2, ty), label)
        if callouts_shown() and floor_display_mode(self.wall.floor) == "active":
            lod = max(option.levelOfDetailFromTransform(painter.worldTransform()), 1e-6)
            draw_callout(painter, lod, QPointF(-w / 2, cy), callout_text(self))

        if self.isSelected():
            painter.setPen(QPen(QColor(0, 122, 255), 0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(-w / 2, -t / 2 - 1, w, t + 2))

    def _swing_arc(self, painter, hx, hy, sy, radius, hinge_left):
        """Door panel + quarter-circle swing arc from a hinge point."""
        painter.drawLine(QPointF(hx, hy), QPointF(hx, hy + sy * radius))
        rect = QRectF(hx - radius, hy - radius, 2 * radius, 2 * radius)
        if sy < 0:
            start = 0 if hinge_left else 90      # ends at N (visually up)
        else:
            start = 270 if hinge_left else 180   # ends at S (visually down)
        painter.drawArc(rect, start * 16, 90 * 16)

    def _paint_door(self, painter, w, t):
        sy = self.swing
        face = sy * t / 2
        dt = self.door_type
        white = QBrush(QColor(255, 255, 255))

        if dt == "LH":
            self._swing_arc(painter, -w / 2, face, sy, w, hinge_left=True)
        elif dt == "RH":
            self._swing_arc(painter, w / 2, face, sy, w, hinge_left=False)
        elif dt == "FRENCH":
            self._swing_arc(painter, -w / 2, face, sy, w / 2, hinge_left=True)
            self._swing_arc(painter, w / 2, face, sy, w / 2, hinge_left=False)
        elif dt == "BIFOLD":
            rise = sy * 0.35 * w
            painter.drawPolyline(QPolygonF([
                QPointF(-w / 2, face), QPointF(-w / 4, face + rise),
                QPointF(0, face)]))
            painter.drawPolyline(QPolygonF([
                QPointF(0, face), QPointF(w / 4, face + rise),
                QPointF(w / 2, face)]))
        elif dt == "POCKET":
            dash = QPen(QColor(20, 20, 20), 0, Qt.PenStyle.DashLine)
            painter.setPen(dash)
            painter.setBrush(white)
            painter.drawRect(QRectF(-w / 2 - w, -t / 2 + 0.75, w, t - 1.5))
            painter.setPen(QPen(QColor(20, 20, 20), 0))
            painter.drawRect(QRectF(-w / 2, -t / 6, w / 2, t / 3))
        elif dt == "SLIDER":
            painter.setBrush(white)
            pw = 0.55 * w
            painter.drawRect(QRectF(-w / 2, -t * 0.35, pw, t * 0.30))
            painter.drawRect(QRectF(w / 2 - pw, t * 0.05, pw, t * 0.30))
        elif dt == "DOORWAY":
            dash = QPen(QColor(20, 20, 20), 0, Qt.PenStyle.DashLine)
            painter.setPen(dash)
            painter.drawLine(QPointF(-w / 2, -t / 2), QPointF(w / 2, -t / 2))
            painter.drawLine(QPointF(-w / 2, t / 2), QPointF(w / 2, t / 2))
        elif dt in GARAGE_DEFAULTS:
            # closed panel in the opening + dashed OVERHEAD outline of the
            # open door projecting inward (the swing side), as deep as the
            # door is tall
            painter.setBrush(white)
            painter.drawRect(QRectF(-w / 2, -t * 0.25, w, t * 0.5))
            depth = sy * min(self.height, 96.0)
            y0 = sy * t / 2
            dash = QPen(QColor(20, 20, 20), 0, Qt.PenStyle.DashLine)
            painter.setPen(dash)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(-w / 2, min(y0, y0 + depth),
                                    w, abs(depth)))
            if dt == "GARAGE-2":          # double-wide: two-car divider
                painter.drawLine(QPointF(0, y0), QPointF(0, y0 + depth))

    # -- interaction -------------------------------------------------------------
    def mousePressEvent(self, e):
        if self.wall is not None and self.wall.group() is not None:
            # the opening's wall is grouped: let the group own the drag
            # instead of sliding the opening along its wall
            e.ignore()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(e)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.setSelected(not self.isSelected())    # toggle membership
            e.accept()
            return
        if not self.isSelected():
            self.scene().clearSelection()
        self.setSelected(True)
        if self.wall is not None and self.wall.rooms:
            self.wall.primary_room.raise_to_front()
        e.accept()

    def mouseMoveEvent(self, e):
        if self.wall is not None and self.wall.group() is not None:
            e.ignore()
            return
        # slide along the wall, snapping to the nearest inch.
        # THIS CLAMP LIVES, DELIBERATELY (P3.6 / R3), and it is not the one that
        # died in `rebuild`. That one silently repaired STORED DATA on the
        # render path; this one BOUNDS A GESTURE -- it stops the user dragging a
        # door off the end of its wall, which is the drag's job. Same
        # distinction that keeps `wall_endpoint_open` and `_WallBBoxIndex`:
        # rightly spatial, permanently. Do not remove it as a leftover of P3.6.
        s = round(self.wall.s_of(e.scenePos()))
        half = self.width / 2
        self.s = min(max(s, half), max(half, self.wall.length() - half))
        self.wall.rebuild()             # cascades to the coincident party wall
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self._prompt_size()
        e.accept()

    def _view(self):
        sc = self.scene()
        return sc.views()[0] if sc and sc.views() else None

    def _prompt_size(self):
        """The opening's property sheet.  NAMES THE KIND (D74) -- it used to be
        a bare size prompt with the kind in the title bar, so a user who placed
        a door in a railing and got a GATE was never told."""
        from floorplanner.dialogs import (  # late (dialogs is above walls)
            OpeningPropertiesDialog,
        )
        v = self._view()
        dlg = OpeningPropertiesDialog(self, v)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.set_code(dlg.code())
        except ValueError as ex:
            QMessageBox.warning(v, "Invalid size", str(ex))
            return
        if self.kind == "window":            # 0255: the sill is the sheet's too
            self.set_sill(dlg.sill_in())
        if self.kind == "gate":              # 0492: single / double / opening
            gdt = dlg.gate_door_type()
            if gdt is not None:
                self.set_door_type(gdt)

    def contextMenuEvent(self, e):
        menu = QMenu()
        type_actions = {}
        if self.kind == "door":
            tmenu = menu.addMenu("Type")
            for name in DOOR_TYPES:
                a = tmenu.addAction(name)
                a.setCheckable(True)
                a.setChecked(name == self.door_type)
                type_actions[a] = name
            a_flip = menu.addAction("Flip swing side")
        elif self.kind == "gate":
            # 0492: a gate opens three ways; each sets the door_type it paints
            gmenu = menu.addMenu("Gate")
            cur = gate_type_of(self.door_type)
            for key, label in GATE_TYPES:
                a = gmenu.addAction(label)
                a.setCheckable(True)
                a.setChecked(key == cur)
                type_actions[a] = GATE_TO_DOOR[key]
            # flipping the hinge side only means something with a leaf
            a_flip = (menu.addAction("Flip swing side")
                      if cur != "opening" else None)
        else:
            a_flip = None
        # renamed with D74: the sheet behind it now names the KIND as well as
        # taking the size, and "Set size" would go on hiding the half that was
        # the whole complaint
        a_size = menu.addAction("Properties\u2026")
        menu.addSeparator()
        a_del = menu.addAction(f"Delete {self.kind}")
        a_front, a_back = add_front_back_actions(menu)

        chosen = menu.exec(e.screenPos())
        if handle_front_back(self, chosen, a_front, a_back):
            e.accept()
            return
        if chosen in type_actions:
            self.set_door_type(type_actions[chosen])
        elif chosen is a_flip and a_flip is not None:
            self.swing = -self.swing
            self.update()
        elif chosen is a_size:
            self._prompt_size()
        elif chosen is a_del:
            wall, sc = self.wall, self.scene()
            if self in wall.openings:
                wall.openings.remove(self)
            sc.removeItem(self)
            wall.rebuild()
        e.accept()
