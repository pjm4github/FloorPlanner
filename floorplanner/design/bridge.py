"""The scene -> v5 `Design` walk (P1.4).

`design_from_scene(win)` reads the live `QGraphicsScene` into a P1.1 `Design`.
The reverse direction (`apply_design_to_scene`) is P1.5; P1.6 runs both under
`--verify-design` to check the document against the scene after every edit.

This is the one module in `floorplanner/design/` that imports Qt -- it is the
seam between the scene layer and the Qt-free document, so it has to. It is
deliberately NOT re-exported from `floorplanner/design/__init__.py`, which keeps
`model`/`topology`/`legacy`/`validate` importable without dragging the scene
layer in behind them.

Three rules govern the walk; they are the task's, not local taste.

**Level-scoped by construction.** Levels are the OUTER loop and items the inner
one, so a level's walk is handed only its own items and physically cannot see
another level's. This is what closes defect 12 (ten query paths that ignore the
floor filter): there is no global query here to forget to filter. Vertex tables,
wall graphs and room polygons are all per level, so cross-level contamination is
not merely prevented -- it is unrepresentable.

**Outlines come from the scene, not from the geometry.** Room outlines are built
from each `RoomItem.corners`, never from `topology.trace_faces`. The bridge
reports what the scene BELIEVES, not what the wall graph implies it should
believe. Repairing on the way past would make P1.6's shadow comparison diverge
from the very scene it is shadowing; repair happens once, at P2.1's import.

**The 9" weld is a CHECK here, never an edit.** The scene is `p1`/`p2`-based
until P3.1, so reaching a vertex table needs `legacy.py`'s pre-vertex pass. Only
the weld-on-insert half of that runs for real: `VertexTable` fuses coordinates
within `WELD_TOL` (0.6"), which is modelling precision -- two points that close
ARE one vertex -- and `split_params` cuts walls at junctions and room corners so
one wall spans one outline edge. Both are representation. `weld_endpoints`, the
9" gesture-tolerance repair, runs only on a COPY, to count what it WOULD move;
the emitted geometry is always the scene's own. A non-zero count means the scene
disagrees with itself and is surfaced (`report["unwelded_ends"]`, a warning, and
`strict=True` raises -- the hook P1.6's `--verify-design` pulls), because that is
a finding about the scene, not something to silently fix here.

Expect a non-zero count on any plan loaded from a legacy file: welds happen at
draw release only, never on load (corrected F5 in `docs/CODE_REVIEW_v2.md`).

`unwelded_ends` counts ends whose COORDINATE MOVES, which is deliberately not
what `weld_endpoints` returns. That return value counts weld OPERATIONS, and
most of them are no-ops on junctions that are already exact: on `planc1.json` it
reports 31 operations, of which 5 move anything -- four real 1.5" divider gaps
and one 0.001" float nudge. 31 is the right number for "welds attempted" and the
wrong number for "geometry that disagrees with itself"; this key is the latter.
"""
import copy
import json
import math
import warnings
from collections import defaultdict

from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QGraphicsScene

from floorplanner.config import (
    DEFAULT_FLOOR, DEFAULT_SETTINGS, JOIN_TOL, SETTINGS, active_floor,
    coerce_setting, set_floor_state,
)
from floorplanner.design.canonical import canonicalize
from floorplanner.design.legacy import (
    MIN_SPAN, ON_SEG_TOL, WELD_TOL, VertexTable, _d, split_params, weld_endpoints,
)
from floorplanner.design.model import Design
from floorplanner.geometry import parse_wwhh
from floorplanner.items import (
    FurnishingItem, GroupItem, ReferenceImageItem, furnishing_spec,
    make_furnishing,
)
from floorplanner.cameras import CameraItem   # 0313: plan viewpoints
from floorplanner.model import Floor
from floorplanner.vertex import Vertex
from floorplanner.roofs import RoofItem, hold_roof_clips, nearest_eaves_wall
from floorplanner import labels as _labels   # 0265: session labels adopted on load
from floorplanner.rooms import (
    OutlineEdge, RoomItem, poly_area_sqft, room_path_from_corners,
)
from floorplanner.walls import (
    OpeningItem, WallItem, _compute_wall_junctions, _WallIndex, rebuild_all_walls,
)

# names that make a room exterior rather than interior.  Kept identical to
# tools/migrate_to_design_v5.py so a plan walked from the scene and the same
# plan imported at P2.1 classify alike.  Deliberately NOT extended to
# area_accounting: the scene already states that, per room, in
# properties["include_sqft"].
EXTERIOR_NAMES = ("porch", "deck", "patio", "terrace", "lanai")

# what the SCENE actually models. Everything else in a v5 wall/room is stashed
# on the item at apply and re-emitted by the walk, so a load->save round trip
# cannot quietly drop a field the editor has no widget for yet.
#
# LIFETIME, accepted rather than engineered around: the stash lives ON THE ITEM,
# so it survives ordinary edits but DIES WITH THE ITEM. A wall carrying
# thickness_in that gets coalesced away, or a room deleted and re-detected,
# silently loses its stash. That is acceptable only because these fields have no
# editor yet -- P4/P5 model them properly (nominal_size at P4.4,
# area_accounting and the finishes at P5.1-P5.3) and the stash retires then.
# `placement` retired at P4.2 exactly this way: modelled on RoomItem, emitted
# by the walk, applied on load, and no longer stashed.
# Written down here so it is a known limit, not a mystery discovered later.
_WALL_MODELLED = frozenset(("id", "level", "v1", "v2", "type", "left", "right",
                            "openings", "bound_to", "uid"))
# 0255: an opening's keys the scene models; the rest (`head_in`) ride on the
# item as `_v5_extra`, the wall's and the room's discipline. 0316: `uid` is
# modelled (set from the live item's session label) so it is NOT stashed in
# `_v5_extra` and re-emitted stale over the top of the live value.
_OPENING_MODELLED = frozenset(("id", "kind", "code", "anchor", "door_type",
                               "hinge", "swings_toward", "sill_in", "uid"))
_ROOM_MODELLED = frozenset(("id", "level", "name", "outline", "label",
                            "properties", "placement",
                            # P4.4: modelled on the item, like `placement`
                            "category", "nominal_size", "uid"))
# settings keys the walk re-emits itself; anything else in a document's
# settings (e.g. `name`) is likewise retained rather than lost
WALK_SETTINGS = frozenset(DEFAULT_SETTINGS) | {"vertex_weld_in", "join_tol_in",
                                               "area_basis", "editing"}


# ------------------------------------------------------------------ small math
def _area2(pts):
    n = len(pts)
    return sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
               for i in range(n))


def _pip(q, pts):
    x, y = q
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def _unit(a, b):
    L = math.dist(a, b)
    return ((b[0] - a[0]) / L, (b[1] - a[1]) / L) if L > 1e-9 else (1.0, 0.0)


def _proj(p, a, u):
    vx, vy = p[0] - a[0], p[1] - a[1]
    return vx * u[0] + vy * u[1], abs(vy * u[0] - vx * u[1])


# ------------------------------------------------------------------ the source
def _resolve(source, floors):
    """(scene, floor roster) from a MainWindow or a bare QGraphicsScene.

    The roster must come from `MainWindow.floors` where there is one: an empty
    floor owns no items, so it cannot be derived from the scene. A bare scene
    (tests, headless walks) has no roster, so the floors are discovered from the
    items and ordered deterministically -- default floor first, then by name."""
    if isinstance(source, QGraphicsScene):
        scene, roster = source, floors
    else:
        scene = source.scene
        roster = floors if floors is not None else list(source.floors)
    if roster is None:
        names = {getattr(it, "floor", DEFAULT_FLOOR) for it in scene.items()}
        ordered = ([DEFAULT_FLOOR] if DEFAULT_FLOOR in names else []) + \
                  sorted(n for n in names if n != DEFAULT_FLOOR)
        roster = [Floor(n) for n in (ordered or [DEFAULT_FLOOR])]
    return scene, list(roster)


def _by_floor(scene):
    """Every scene item bucketed by its floor tag, in one pass.

    The buckets are the ONLY thing the per-level walk ever sees, which is what
    makes the level scoping structural rather than a filter it could forget."""
    out = defaultdict(list)
    for it in scene.items():
        out[getattr(it, "floor", DEFAULT_FLOOR)].append(it)
    return out


def _partitions(items):
    """One level's items split into VERTEX NAMESPACES: the plan, then each
    floating room with its own walls.

    Extracted from `design_from_scene` at G2 so the walk and
    `scene_identity_report` share ONE definition of "these ends may be compared
    with each other". They must agree: a floating room has EXPLICITLY broken its
    sharing with the plan (I12, P4.2), so two coincident ends across that
    boundary are correct rather than a fault, and a checker that did not know it
    would report every parked float as broken. A second copy of this rule would
    drift, and this project has measured what that costs.
    """
    floating = [r for r in items if isinstance(r, RoomItem)
                and getattr(r, "placement_state", "placed") == "floating"]
    fids = {id(r) for r in floating}
    fids |= {id(w) for r in floating for w in r.walls}
    parts = [[it for it in items if id(it) not in fids]]
    parts += [[r] + [w for w in r.walls if w.scene() is not None]
              for r in floating]
    return parts


def scene_identity_report(source, floors=None, tol=WELD_TOL):
    """D48: does geometric coincidence imply IDENTITY in the live scene?

    REPORT-ONLY. It gates nothing, raises nothing, and no operation calls it.

    THE HOLE IT MEASURES. `design_from_scene` WELDS on the way out, so a scene
    whose corners are not shared at all emits a document every one of the
    fifteen invariants accepts. Measured on the `fragment` product: 20 distinct
    `Vertex` objects on 10 geometric points, collapsing to 20 -> 10 vertices and
    16 -> 12 walls in the walk, with `check(doc, deep=True)` CLEAN throughout.
    So a green `check()` never meant "the scene is sound" -- only "the WELDED
    PROJECTION of the scene is sound", and nothing had ever looked at the
    difference. This looks at the difference.

    THE PROPERTY, in `WallItem.end_vertex`'s own words: *two ends are the same
    corner iff this returns the same object for both (`is`, never `==`)*. So for
    every pair of wall ends within `tol`, the check asks whether they are the
    same object -- identity, never coordinates.

    SCOPED THE WAY THE WALK IS SCOPED, and this is what keeps it quiet on
    correct scenes: per floor, then per vertex namespace via `_partitions`. A
    floating room has deliberately broken its sharing with the plan, so its
    coincidences are not faults; comparing across that boundary would report
    every parked float.

    Returns a dict. `split` is the finding list -- one entry per geometric point
    that more than one `Vertex` object claims:

        {"ends": N, "points": N, "split": [{"floor", "x", "y",
                                            "vertices", "ends", "walls"}],
         "extra_vertices": N}

    `extra_vertices` is the honest headline: how many `Vertex` objects exist
    beyond one per point. Zero on a scene whose corners are shared.
    """
    scene, roster = _resolve(source, floors)
    buckets = _by_floor(scene)
    split, n_ends, n_points = [], 0, 0

    for f in roster:
        for part in _partitions(buckets.get(f.name, [])):
            ends = []
            for w in part:
                if isinstance(w, WallItem):
                    ends.append((w.end_vertex("p1"), w))
                    ends.append((w.end_vertex("p2"), w))
            n_ends += len(ends)

            # Cluster by proximity. A grid of cell `tol` plus its eight
            # neighbours keeps this local instead of O(n^2) over the plan; the
            # union-find then makes the clustering order-independent, which a
            # naive sweep is not.
            cells = defaultdict(list)
            for i, (v, _w) in enumerate(ends):
                cells[(int(v.x // tol), int(v.y // tol))].append(i)
            parent = list(range(len(ends)))

            def find(i, parent=parent):
                while parent[i] != i:
                    parent[i] = parent[parent[i]]
                    i = parent[i]
                return i

            def union(a, b, parent=parent):
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra

            for (cx, cy), idxs in cells.items():
                near = []
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        near += cells.get((cx + dx, cy + dy), [])
                for i in idxs:
                    vi = ends[i][0]
                    for j in near:
                        if j <= i:
                            continue
                        vj = ends[j][0]
                        if math.hypot(vi.x - vj.x, vi.y - vj.y) <= tol:
                            union(i, j)

            groups = defaultdict(list)
            for i in range(len(ends)):
                groups[find(i)].append(i)
            n_points += len(groups)

            for members in groups.values():
                objs = {id(ends[i][0]) for i in members}
                if len(objs) > 1:
                    v0 = ends[members[0]][0]
                    split.append({
                        "floor": f.name,
                        "x": round(v0.x, 3), "y": round(v0.y, 3),
                        "vertices": len(objs), "ends": len(members),
                        "walls": len({id(ends[i][1]) for i in members}),
                    })

    split.sort(key=lambda d: (-d["vertices"], d["floor"], d["x"], d["y"]))
    return {"ends": n_ends, "points": n_points, "split": split,
            "extra_vertices": sum(d["vertices"] - 1 for d in split)}


def _ordered(items, kind, key):
    """This level's items of one type, in a GEOMETRIC order.

    `scene.items()` returns items in stacking order, so without this the ids the
    walk mints would depend on z -- and "Bring to front" would rewrite the whole
    document. Sorting by geometry instead is the same z-independence
    `Project.to_dict` already gives the v4 snapshot (`model.py:221-224`), and
    P1.5's round-trip identity rests on it: rebuilding a scene from a `Design`
    reverses insertion order, so unsorted ids would not survive one apply."""
    return sorted((it for it in items if isinstance(it, kind)), key=key)


def _wall_key(w):
    return (w.p1.x(), w.p1.y(), w.p2.x(), w.p2.y(), w.wall_type)


def _room_key(r):
    return (r.name, r.anchor.x(), r.anchor.y())


def _furn_key(f):
    return (f.pos().x(), f.pos().y(), f.kind, f.rotation())


def _roof_key(rf):
    return (rf.p1.x(), rf.p1.y(), rf.p2.x(), rf.p2.y())


# ------------------------------------------------------------------ weld check
def _weld_delta(raw):
    """How many wall ends `weld_endpoints` WOULD move on this level's geometry,
    run against a copy so nothing here is mutated.  0 on a scene that agrees
    with itself; non-zero is a finding, reported by the caller.

    Movement is counted above `WELD_TOL` (0.6"), the SAME floor the importer's
    `ends_moved` uses -- two coordinates that close ARE one vertex by the
    schema's own definition, so a smaller displacement is not a gap. One
    question deserves one floor: before this, telemetry counted planc1 at 5 and
    the conversion report at 4, which is the 31-vs-4 trap in miniature. The two
    NAMES stay distinct (`unwelded_ends` is telemetry, `ends_moved` is a user
    report) because they serve different masters."""
    probe = copy.deepcopy(raw)
    weld_endpoints(probe)
    moved = 0
    for before, after in zip(raw, probe, strict=False):
        for k in ("p1", "p2"):
            if math.dist(tuple(before[k]), tuple(after[k])) > WELD_TOL:
                moved += 1
    return moved


# ------------------------------------------------------------------ chain walk
def _walk(va, vb, edge, adj, vt, max_hops=10):
    """The wall chain from `va` to `vb` as directed (u, v) hops, or None when no
    run of walls covers it.  A room edge whose span was split at a T-junction is
    several walls, not one; each hop becomes its own outline edge so that every
    outline edge maps to exactly one wall (invariant I5)."""
    if (va, vb) in edge:
        return [(va, vb)]
    A, B = vt.xy(va), vt.xy(vb)
    L = math.dist(A, B)
    if L < 1e-6:
        return None
    u = _unit(A, B)
    chain, cur, guard = [], va, 0
    while cur != vb and guard < max_hops:
        guard += 1
        cs, _ = _proj(vt.xy(cur), A, u)
        best, bs = None, -1.0
        for nxt in adj[cur]:
            s, perp = _proj(vt.xy(nxt), A, u)
            if perp <= ON_SEG_TOL and cs + 1e-6 < s <= L + ON_SEG_TOL and s > bs:
                best, bs = nxt, s
        if best is None:
            return None
        chain.append((cur, best))
        cur = best
    return chain if cur == vb else None


# ------------------------------------------------- the unwelded-ends warning
_BASELINE_ATTR = "_fp_unwelded_baseline"
_WARNED_ATTR = "_fp_unwelded_warned"


def rebase_weld_baseline(scene):
    """Forget what the scene's weld state was, so the next walk re-reads it.

    Called by both load paths. A load REPLACES the document, so whatever it
    arrives with is its baseline -- not a tear some edit made."""
    for a in (_BASELINE_ATTR, _WARNED_ATTR):
        if hasattr(scene, a):
            delattr(scene, a)


def _warn_unwelded(scene, n):
    """Report unwelded ends BY CAUSE, and at most once per distinct state.

    The old message said one thing for every case: "expected on a plan loaded
    from a legacy file". That is true of the ends a legacy file arrives with and
    false of the ends an EDIT tears open, and it fired on every debounced
    snapshot -- so a user watching a plan that opened clean got a stream of
    warnings, with a count that moved as they worked, all blaming the file. A
    correct warning that misattributes is worse than none: it teaches people to
    ignore the channel that will one day be right.

    So: the first walk after a load sets the BASELINE, and only a walk that
    finds MORE than the baseline warns -- naming the split between what the plan
    arrived with and what has appeared since. Equal or better is silent.

    GATE 3 SILENCED THE OPENED-WITH BRANCH FOR A V5 PLAN, because measurement
    showed it had nothing to tell the user. On `planc1TestV5.json` (5 ends at
    open):

        Edit > Coalesce all walls now : scene count 5 -> 0
        the document's own gaps       : 4 -> 4, UNCHANGED
        saved file                    : byte-identical, 62 vertices either way

    The command silences the count without closing anything. It can, because
    this count is computed on the SCENE's decomposition of the walls, and
    merging collinear runs removes the ends that would weld without moving a
    coordinate. Meanwhile the same measurement found `planc1.json` and
    `symmetricP1.json` each carrying TWO 6.003" document gaps and warning about
    neither -- so the channel both cried wolf and missed the wolf.

    A 6" gap is very likely deliberate: the schema calls `join_tol_in` a GESTURE
    tolerance and says in as many words that "a wall deliberately stopping 6"
    short of another is a legitimate design (a reveal, a pilaster gap), and
    nothing may silently close it". So the document-side gaps are not
    automatically faults either, and nothing here can tell a reveal from a
    mistake.

    WHAT IS LEFT IS THE ONE CASE THAT IS ACTIONABLE: an EDIT that tears the wall
    network, where the count rises above what the plan opened with. That branch
    stays. On open, a v5 plan says nothing (there is nothing the user could do
    that would change the file) and a LEGACY plan still warns, because there the
    ends really are the file's own unwelded coordinates and the command really
    does repair them.

    The real repair gap -- a document that carries a 1.53" gap no command
    closes -- is defect 34, and is not this function's to fix."""
    base = getattr(scene, _BASELINE_ATTR, None)
    if base is None:
        setattr(scene, _BASELINE_ATTR, n)
        base = n
        if n and getattr(scene, "_v5_source", False):
            return                   # nothing to repair -- see the docstring
        if n:
            msg = (f"design_from_scene: this legacy (v1-v4) plan OPENED with {n} "
                   f"wall "
                   f"end(s) sitting within the {JOIN_TOL}\" join tolerance of "
                   f"a neighbour without sharing a corner with it -- the "
                   f"file's own coordinates, which load never welds (F5 in "
                   f"docs/CODE_REVIEW_v2.md). Edit > Coalesce all walls now "
                   f"closes them, and saving afterwards writes them closed.")
        else:
            return
    elif n > base:
        msg = (f"design_from_scene: {n} wall end(s) now sit within the "
               f"{JOIN_TOL}\" join tolerance of a neighbour without being "
               f"welded to it -- {base} were there when the plan opened and "
               f"{n - base} are NEW. An edit has torn the wall network; this is "
               f"not the legacy-load case.")
    else:
        return                       # unchanged, or repaired -- nothing to say
    if getattr(scene, _WARNED_ATTR, None) == n:
        return                       # same state, already reported
    setattr(scene, _WARNED_ATTR, n)
    warnings.warn(msg, stacklevel=3)


# ------------------------------------------------------------------ level walk
def _new_walk_report() -> dict:
    """THE shape of the walk's report. One definition, because there were two.

    `_walls_of` does not merely count into this: it `append`s to
    `openings_failed` and `add`s to `openings_failed_ids`, so the VALUE TYPES
    are part of the contract and a bare counter will not do. `design_from_scene`
    built the right shape; `face_at` passed `defaultdict(int)`, which made
    `rep["openings_failed"]` the integer 0 -- and the first plan to reach the
    `if straddles:` branch died there with `'int' object has no attribute
    'append'`, taking the process with it (D57).

    Writing the shape out a second time is what caused that, so it is written
    out ONCE. A `try/except` at the append would have silenced the crash and
    left both spellings free to drift again.
    """
    return {"levels": 0, "segments": 0, "merged": 0,
            "open_edges": 0, "openings_dropped": 0, "openings_deduped": 0,
            "rooms_without_outline": 0, "unwelded_ends": 0,
            # R5's one vocabulary. Strings for a human; ids for `verify`,
            # which exempts an I7 only for openings that were actually
            # filed -- an unreported I7 stays a full regression.
            "openings_failed": [], "openings_failed_ids": set()}


def _note_vertices(vt, items, note):
    """0264: `note(row id, live Vertex)` for every table row a live corner
    of `items` sits on (the same position match `_name_rows` uses)."""
    live = []
    for it in items:
        if isinstance(it, WallItem):
            live += [it.end_vertex(a) for a in ("p1", "p2")]
        elif isinstance(it, RoomItem):
            live += [e.v for e in it.outline]
    live = [v for v in live if v is not None]
    for row in vt.rows:
        for v in live:
            if _d((row["x"], row["y"]), (v.x, v.y)) <= vt.tol:
                note(row["id"], v)


def stamp_document_ids(scene, ids):
    """0264: write `doc_id` onto every live item the walk named --
    `ids` is `design_from_scene`'s `ids_out`, `{id(live): [doc ids]}`;
    the live objects are found again by identity among the scene's
    items, their openings and their corners. An item the walk did not
    name keeps whatever it had.

    Returns how many items' ids CHANGED (0276): the settle walk repaints
    the callouts only then -- an unconditional repaint emitted
    `scene.changed`, which re-armed the settle timer, which walked again:
    a document walk and a full repaint every ~280 ms, forever, with the
    app idle (measured in 0276-report.md)."""
    if scene is None or not ids:
        return 0
    live = {}
    changed = 0
    for it in scene.items():
        live[id(it)] = it
        if isinstance(it, WallItem):
            for op in it.openings:
                live[id(op)] = op
            for a in ("p1", "p2"):
                v = it.end_vertex(a)
                if v is not None:
                    live[id(v)] = v
        elif isinstance(it, RoomItem):
            for e in it.outline:
                if e.v is not None:
                    live[id(e.v)] = e.v
    for key, doc_ids in ids.items():
        obj = live.get(key)
        if obj is None or not doc_ids:
            continue
        distinct = list(dict.fromkeys(doc_ids))
        try:
            # a WALL the walk split carries every segment's id; everything
            # else (a corner the table named in two partitions, say) takes
            # the first -- one id, always a string, for the dialog and the
            # callout alike
            new = distinct if (isinstance(obj, WallItem) and len(distinct) > 1) else distinct[0]
            if getattr(obj, "doc_id", None) != new:
                obj.doc_id = new
                changed += 1
        except AttributeError:
            pass
    return changed


def _name_rows(vt, items):
    """Stamp each vertex row of `vt` with the name of the live corner at its
    position, if that corner was named. First name at a position wins."""
    named = []
    for it in items:
        if isinstance(it, WallItem):
            named += [it.end_vertex(a) for a in ("p1", "p2")]
        elif isinstance(it, RoomItem):
            named += [e.v for e in it.outline]
    named = [v for v in named if v is not None and v.name]
    if not named:
        return
    for row in vt.rows:
        if row.get("name"):
            continue
        for v in named:
            if _d((row["x"], row["y"]), (v.x, v.y)) <= vt.tol:
                row["name"] = v.name
                break


def _label_rows(vt, items):
    """0316: stamp each vertex row with the SESSION LABEL (uid) of the live
    corner at its position, so a V-number survives a save/open cycle -- the
    same position match `_name_rows` uses, but for every corner (not only
    named ones). First at a position wins. `_persist_labels` later drops a
    uid the canonical id already recovers, so a clean plan's vertices stay
    bare."""
    live = []
    for it in items:
        if isinstance(it, WallItem):
            live += [it.end_vertex(a) for a in ("p1", "p2")]
        elif isinstance(it, RoomItem):
            live += [e.v for e in it.outline]
    live = [v for v in live if v is not None and getattr(v, "_uid", None)]
    for row in vt.rows:
        if row.get("uid"):
            continue
        for v in live:
            if _d((row["x"], row["y"]), (v.x, v.y)) <= vt.tol:
                row["uid"] = v._uid               # never mint in a walk
                break


def _walls_of(items, lid, nid, vt, rep, src=None, weld_check=True):
    """This level's walls, split at every junction and room corner, as v5 wall
    dicts.  Openings are re-anchored from absolute `s` to {from, offset_in} on
    the segment that carries them.

    Pass `src` (a dict) to receive `{(v1, v2) sorted: WallItem}` -- which scene
    wall each emitted segment came from.  `face_at` needs it and nothing else
    does, so it is an out-param rather than a field on the wall dicts: the
    Design is a document and a `QGraphicsItem` has no business in one.
    `weld_check=False` skips the O(n^2) disagreement count, which only exists to
    warn a human and has no reader on the detection path."""
    w_items = _ordered(items, WallItem, _wall_key)
    r_items = _ordered(items, RoomItem, _room_key)
    # 0296: a dormer wall carries `bound_to` (the dormer item + part). Kept in a
    # SIDE MAP keyed by the WallItem's identity -- `raw` below is deep-copied by
    # `_weld_delta`, and a QGraphicsItem (the dormer) cannot be copied. Resolved
    # to the dormer's minted id in `design_from_scene`'s cross-level pass.
    bound_of = {id(wi): (wi.bound_to_roof, wi.bound_part)
                for wi in w_items if wi.wall_type == "dormer"
                and getattr(wi, "bound_to_roof", None) is not None}
    raw = [{"p1": [w.p1.x(), w.p1.y()], "p2": [w.p2.x(), w.p2.y()],
            "type": w.wall_type,
            "openings": sorted(
                [{"kind": o.kind, "code": o.code, "s": float(o.s),
                  "width": float(o.width), "door_type": o.door_type,
                  "swing": float(o.swing),
                  # 0255: the window's sill (None = never said) and the
                  # unmodelled keys, written back as they came
                  "sill_in": getattr(o, "sill_in", None),
                  "extra": dict(getattr(o, "_v5_extra", None) or {}),
                  # R4b: the end this opening is ACTUALLY dimensioned off, and
                  # its stored offset -- carried so the emit can honour them
                  # rather than recompute a nearer-end anchor over the top
                  "from": o.anchor_from(), "offset_in": float(o.offset_in)}
                 for o in w.openings],
                key=lambda o: o["s"]),
            "extra": getattr(w, "_v5_extra", None) or {}}
           for w in w_items]
    # 0264: which live opening each raw opening dict came from, by the dict's
    # identity -- a side map, never a key in the dict itself: `_weld_delta`
    # deep-copies `raw` for its probe, and a QGraphicsItem cannot be copied
    live_opening = {}
    for w, wi in zip(raw, w_items, strict=True):
        by_s = sorted(wi.openings, key=lambda o: float(o.s))
        for od, o in zip(w["openings"], by_s, strict=True):
            live_opening[id(od)] = o
    if weld_check:
        rep["unwelded_ends"] += _weld_delta(raw)

    loops = [[(c.x(), c.y()) for c in r.corners] for r in r_items if r.corners]
    prep, cuts = split_params(raw, loops)

    walls, by_pair = [], {}
    for i, w in enumerate(raw):
        a, _b, u, L = prep[i]
        stops = sorted({0.0, L} |
                       {c for c in cuts[i] if MIN_SPAN < c < L - MIN_SPAN})
        # WHICH SEGMENT OWNS EACH OPENING, decided ONCE per opening rather than
        # re-derived per segment (R2b). Extent decides: an opening wholly inside
        # one segment lands there. A STRADDLER -- one the cuts run through --
        # goes to the segment on the same side as its anchor: the lowest it
        # overlaps for a `v1` anchor, the highest for a `v2` one. Deciding this
        # per segment, as a centre-containment test used to, put a door whose
        # centre sat exactly ON a cut into BOTH segments.
        owner = {}
        for oi, o in enumerate(w["openings"]):
            lo = o["s"] - o["width"] / 2.0
            hi = o["s"] + o["width"] / 2.0
            over = [k for k in range(len(stops) - 1)
                    if stops[k] - 1e-6 < hi and lo < stops[k + 1] + 1e-6]
            if not over:
                continue
            whole = [k for k in over
                     if stops[k] - 1e-6 <= lo and hi <= stops[k + 1] + 1e-6]
            if whole:
                owner[oi] = whole[0]
            else:
                owner[oi] = over[-1] if o.get("from") == "v2" else over[0]
        for k in range(len(stops) - 1):
            s0, s1 = stops[k], stops[k + 1]
            if s1 - s0 < MIN_SPAN:
                continue
            v1 = vt.get((a[0] + u[0] * s0, a[1] + u[1] * s0), lid)
            v2 = vt.get((a[0] + u[0] * s1, a[1] + u[1] * s1), lid)
            if v1 == v2:
                continue
            rep["segments"] += 1
            seg_ops, seg_len = [], s1 - s0
            for oi, o in enumerate(w["openings"]):
                s = o["s"]
                if owner.get(oi) != k:
                    continue
                ow = o["width"]
                if ow > seg_len + 1e-6:
                    rep["openings_dropped"] += 1
                    continue
                loc = s - s0
                # R4b -- FIDELITY WHERE THE ANCHORED END SURVIVES, re-seat where
                # it does not, and mint nowhere here.
                #
                # A wall is emitted as one or more SEGMENTS. If the end this
                # opening is dimensioned off is still an end of the segment it
                # lands on -- `p1` and the segment starts at 0, or `p2` and the
                # segment ends at the wall's far end -- the stored anchor is
                # carried VERBATIM, offset and all. Recomputing a nearer-end
                # anchor over the top is what R4b overrules: the anchor end
                # decides which way the opening moves when the wall is
                # stretched, so rewriting it on save is a silent loss of intent.
                #
                # When a split has cut the anchored end off this segment, the
                # anchor RE-SEATS to the same-side end of the segment (R2b) --
                # low end for a `v1` anchor, high end for a `v2` one -- which
                # preserves the opening's position exactly and changes only its
                # description. Never the NEARER end: that would flip the anchor
                # for openings that happen to sit past the midpoint.
                held = o.get("from")
                at_v1 = held != "v2" and s0 <= 1e-6
                at_v2 = held == "v2" and s1 >= L - 1e-6
                # R2c -- THE WALK IS TOTAL: it reports and emits, it never
                # slides. `max(0.0, off)` used to pull a straddling opening back
                # onto the segment, which is the same silent repair the charter
                # deletes from `rebuild`, hiding in a different room. A door the
                # document must cut in half is a real fault; it is emitted where
                # R2b puts it and FILED, and `verify` learns to expect an I7
                # for exactly the openings that were filed.
                straddles = not (s0 - 1e-6 <= s - ow / 2.0
                                 and s + ow / 2.0 <= s1 + 1e-6)
                if at_v1 or at_v2:
                    frm = held
                    off = float(o.get("offset_in", 0.0))
                else:
                    # SAME SIDE (R2b), for a re-seat and for a straddler alike:
                    # low end for a v1 anchor, high end for a v2 one. Position
                    # is preserved exactly; only the description changes.
                    frm = "v2" if held == "v2" else "v1"
                    off = ((loc if frm == "v1" else seg_len - loc) - ow / 2.0)
                oid = nid("o")
                rec = {"id": oid, "kind": o["kind"], "code": o["code"],
                       "anchor": {"from": frm, "offset_in": round(off, 3)}}
                if straddles:
                    rep["openings_failed"].append(
                        f"{oid}: {o['kind']} {o['code']} on the wall at "
                        f"{tuple(round(v, 1) for v in a)} is cut by a junction "
                        f"-- anchored {round(off, 1)}\" from {frm}, and no "
                        f"segment can hold it")
                    rep["openings_failed_ids"].add(oid)
                near1 = frm != "v2"
                # 0255: a GATE is drawn as the door it is (walls.py:
                # "constructed exactly as a door and paints exactly as a
                # door"), so its type and swing are written too -- they
                # were lost on every save before, and a reloaded gate
                # swung the default way
                if o["kind"] in ("door", "gate"):
                    dt = o["door_type"]
                    rec["door_type"] = dt
                    m = ({"LH": "v1", "RH": "v2"} if near1
                         else {"LH": "v2", "RH": "v1"})
                    rec["hinge"] = m.get(dt, "none")
                    rec["swings_toward"] = "left" if o["swing"] < 0 else "right"
                if o.get("sill_in") is not None:        # 0255: only once set
                    rec["sill_in"] = float(o["sill_in"])
                rec.update(o.get("extra") or {})        # head_in, as it came
                if _sig(rec) in {_sig(x) for x in seg_ops}:
                    rep["openings_deduped"] += 1   # stacked identical opening
                    continue
                seg_ops.append(rec)
                live = live_opening.get(id(o))
                if live is not None and getattr(live, "_uid", None):
                    rec["uid"] = live._uid         # 0316: persisted session label
                if src is not None and live is not None:
                    src[("op", id(live))] = (oid, live)              # 0264

            key = (*sorted((v1, v2)),)
            if src is not None:
                src.setdefault(key, w_items[i])    # which scene wall covers it
            if key in by_pair:                     # invariant I4 enforced here
                ex = by_pair[key]
                rep["merged"] += 1
                if w["type"] == "exterior":
                    ex["type"] = "exterior"
                have = {_sig(x) for x in ex["openings"]}
                for o in seg_ops:
                    if _sig(o) not in have:
                        have.add(_sig(o))
                        ex["openings"].append(o)
                continue
            rec = {"id": nid("w"), "level": lid, "v1": v1, "v2": v2,
                   "type": w["type"], "left": None, "right": None,
                   "openings": seg_ops}
            rec.update(w["extra"])         # thickness_in / finish_*: unmodelled
            # 0316: the persisted session label. Read `_uid` (never mint here --
            # a walk must not assign labels, only report the ones items carry),
            # so an undisplayed/programmatic scene emits none. A split wall
            # stamps every segment it became; `_persist_labels` drops the
            # duplicates, and `snapshot()` strips the lot (undo/dirty are
            # label-free). It rides the FILE, via `design_document()`.
            if getattr(w_items[i], "_uid", None):
                rec["uid"] = w_items[i]._uid
            bound = bound_of.get(id(w_items[i]))
            if bound is not None:          # 0296: resolved to `bound_to` later
                rec["_bound_roof_item"], rec["_bound_part"] = bound
            walls.append(rec)
            by_pair[key] = rec
    return walls


def _sig(op):
    return (op["kind"], op["code"], op["anchor"]["from"],
            round(op["anchor"]["offset_in"], 1))


def _rooms_of(items, lid, nid, vt, walls, rep, src=None):
    """This level's rooms, outlined from each `RoomItem.corners` -- the scene's
    own belief about its shape.  An edge no run of walls covers is emitted OPEN
    (`wall: null`) rather than invented; the room keeps its exact shape."""
    edge, adj = {}, defaultdict(list)
    for wr in walls:
        edge[(wr["v1"], wr["v2"])] = wr
        edge[(wr["v2"], wr["v1"])] = wr
        adj[wr["v1"]].append(wr["v2"])
        adj[wr["v2"]].append(wr["v1"])

    rooms = []
    for r in _ordered(items, RoomItem, _room_key):
        if not r.corners or len(r.corners) < 3:
            rep["rooms_without_outline"] += 1     # flood-fill only, no perimeter
            continue
        cv = [vt.get((c.x(), c.y()), lid) for c in r.corners]
        cv = [v for i, v in enumerate(cv) if v != cv[i - 1]]
        if len(cv) < 3:
            rep["rooms_without_outline"] += 1
            continue
        loop = []
        for i in range(len(cv)):
            va, vb = cv[i], cv[(i + 1) % len(cv)]
            chain = _walk(va, vb, edge, adj, vt)
            if chain is None:
                loop.append({"v": va, "wall": None})
                rep["open_edges"] += 1
            else:
                for a_, b_ in chain:
                    loop.append({"v": a_, "wall": edge[(a_, b_)]["id"]})
        if len(loop) < 3:
            rep["rooms_without_outline"] += 1
            continue

        pts = [vt.xy(e["v"]) for e in loop]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        props = dict(r.properties)
        # the outline IS the perimeter now; keeping the v4 mirror would store
        # the same geometry twice and let the two disagree (P3.2 drops it from
        # the scene side too)
        props.pop("perimeter_corners", None)
        low = r.name.lower()
        rec = {
            "id": nid("r"), "level": lid, "name": r.name,
            # P4.4: the item's own category wins; the name heuristic is the
            # FALLBACK for a room that was never told one (which is every
            # room drawn before concept rooms existed)
            "category": (getattr(r, "category", None)
                         or ("exterior" if any(k in low for k in EXTERIOR_NAMES)
                             else "interior")),
            "outline": loop,
            # P4.2: placement is MODELLED on the item now -- the walk reads it
            # rather than stamping "placed", so a floating room round-trips
            # through save, undo and verify without the stash
            "placement": {
                "state": getattr(r, "placement_state", None) or "placed",
                "rotation": float(getattr(r, "placement_rotation", 0.0) or 0.0),
                "extracted_from": getattr(r, "extracted_from", None)},
            "label": {"offset": [round(r.anchor.x() + r.label_offset.x() - cx, 3),
                                 round(r.anchor.y() + r.label_offset.y() - cy, 3)],
                      "show_dimensions": bool(r.show_dims),
                      "show_area": True},
            "properties": props,
        }
        if getattr(r, "nominal_size", None):     # P4.4, modelled on the item
            rec["nominal_size"] = dict(r.nominal_size)
        # v5 fields the SCENE has no home for (area_accounting, holes) ride
        # back out verbatim, or a save would quietly drop them -- measured: symmetricP1's Garage lost area_accounting:
        # "unconditioned". The derived defaults above stand for a scene that
        # was never loaded from a v5 document. (`placement` left the stash at
        # P4.2 -- it is modelled above.)
        rec.update(getattr(r, "_v5_extra", None) or {})
        if getattr(r, "_uid", None):      # 0316: the persisted session label
            rec["uid"] = r._uid
        if src is not None:               # which scene room (P4.5)
            src[rec["id"]] = r
        rooms.append(rec)
    return rooms


def _bind_sides(rooms, walls, vt):
    """Fill each wall's `left`/`right` from the outlines that name it.

    Direction is derived, never stored: probe just off the midpoint of the
    outline edge on the wall's `(dy, -dx)` side and ask whether that lands
    inside the room.  Invariant I6 checks the result against the outlines."""
    poly = {rm["id"]: [vt.xy(e["v"]) for e in rm["outline"]] for rm in rooms}
    wmap = {w["id"]: w for w in walls}
    for rm in rooms:
        pts = poly[rm["id"]]
        n = len(rm["outline"])
        for i, e in enumerate(rm["outline"]):
            if not e["wall"]:
                continue
            a = vt.xy(e["v"])
            b = vt.xy(rm["outline"][(i + 1) % n]["v"])
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(dx, dy) or 1.0
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            probe = (m[0] + dy / ln * 2.0, m[1] - dx / ln * 2.0)  # (dy,-dx)=left
            side = "left" if _pip(probe, pts) else "right"
            if wmap[e["wall"]]["v1"] != e["v"]:      # outline runs v2 -> v1
                side = "right" if side == "left" else "left"
            wmap[e["wall"]][side] = rm["id"]
    return poly


def _furnishings_of(items, lid, nid, rooms, poly, src=None):
    """This level's furnishings, each owned by the SMALLEST room containing it
    (a closet inside a bedroom belongs to the closet)."""
    out = []
    for it in _ordered(items, FurnishingItem, _furn_key):
        p = (it.pos().x(), it.pos().y())
        owner, best = None, None
        for rm in rooms:
            pts = poly[rm["id"]]
            if _pip(p, pts):
                a = abs(_area2(pts))
                if best is None or a < best:
                    best, owner = a, rm["id"]
        rec = {"id": nid("f"), "level": lid, "kind": it.kind, "room": owner,
               "pos": [p[0], p[1]], "rotation": float(it.rotation())}
        name = (getattr(it, "user_name", "") or "").strip()
        if name:                           # 0394 Phase B: the user-given name
            rec["name"] = name
        if not bool(getattr(it, "print_pdf", True)):   # 0406: PDF opt-out
            rec["print_pdf"] = False       # omitted when printing (the default)
        state = dict(it.extra_state())
        if state:
            rec["state"] = state
        if getattr(it, "_uid", None):     # 0316: the persisted session label
            rec["uid"] = it._uid
        if src is not None:               # which scene item (P4.5)
            src[rec["id"]] = it
        out.append(rec)
    return out


def _annotations_of(items, lid, nid):
    """This level's annotations (0263): texts, measures, the datum and the
    leaders (0270), each item's own record, in a stable order (kind, then
    position)."""
    from floorplanner.annotations import DatumItem, DimensionItem, LeaderItem, TextAnnotationItem
    out = []
    kinds = (TextAnnotationItem, DimensionItem, DatumItem, LeaderItem)
    for it in _ordered(items, kinds, lambda a: (a.kind, round(a.to_record("", "")["pos"][0], 3),
                                                round(a.to_record("", "")["pos"][1], 3))):
        out.append(it.to_record(nid("an"), lid))
    return out


def _cameras_of(items, lid, nid):
    """This level's cameras (0313): a viewpoint record each (id, level, pos, aim),
    position-ordered so the document is deterministic."""
    out = []
    for it in _ordered(items, CameraItem,
                       lambda c: (round(c.pos().x(), 3), round(c.pos().y(), 3))):
        out.append(it.to_record(nid("cam"), lid))
    return out


def _roofs_of(items, lid, nid, src=None):
    """This level's roofs (0139-ruling.md P1.1, R2's first writer).

    R4a (0154-ruling.md): `span_in` and `overhang_in` are now written as
    `[left, right]` -- the footprint is the document's own since this
    tranche, not re-derived from the nearest wall on every load. Every
    live `RoofItem`, loaded or freshly sketched, already carries both as a
    real pair (`RoofItem.span_in`/`.overhang_in` are properties that
    normalise a bare number to `[v, v]`), so this writer never needs to
    know which case it is."""
    out = []
    by_item = {}
    for it in _ordered(items, RoofItem, _roof_key):
        rec = {"id": nid("rf"), "level": lid,
               "ridge": [[it.p1.x(), it.p1.y()], [it.p2.x(), it.p2.y()]],
               "eaves_h_in": float(it.eaves_h_in),
               "ridge_h_in": float(it.ridge_h_in),
               "overhang_in": [float(it.overhang_in[0]), float(it.overhang_in[1])],
               "span_in": [float(it.span_in[0]), float(it.span_in[1])],
               "eaves_bind": it.eaves_bind,
               "gable": [bool(it.gable[0]), bool(it.gable[1])],
               "marker_end": 1 if it.marker_end else 0}
        if getattr(it, "form", "gable") != "gable":   # plan A: omitted when gable
            rec["form"] = it.form
        runs = list(getattr(it, "hip_run_in", None) or [None, None])
        if any(r is not None for r in runs):          # 0258: only once an end is set
            rec["hip_run_in"] = [None if r is None else float(r) for r in runs]
        eo = [float(v) for v in getattr(it, "end_overhang_in", [0.0, 0.0])]
        if any(v != 0.0 for v in eo):                 # omitted when both ends are 0
            rec["end_overhang_in"] = eo
        ws = getattr(it, "_wall_span_in", None)        # control C, dormers only
        if ws is not None and [float(v) for v in ws] != rec["span_in"]:
            rec["wall_span_in"] = [float(ws[0]), float(ws[1])]
        bh = getattr(it, "_box_half_in", None)         # control B, dormers only
        if bh is not None:
            rec["box_half_in"] = [float(bh[0]), float(bh[1])]
        if getattr(it, "openings", None):             # plan B: a dormer's face openings
            rec["openings"] = [dict(o) for o in it.openings]
        ec = [bool(v) for v in getattr(it, "end_clip", [False, False])]
        if any(ec):                                   # 0483: the per-end clip toggle
            rec["end_clip"] = ec
            at = getattr(it, "_clip_at", [None, None])
            rec["end_clip_at"] = [None if at[e] is None else [at[e].x(), at[e].y()]
                                  for e in (0, 1)]
            into = getattr(it, "_clip_into", [None, None])
            if any(into):
                rec["end_clip_into"] = [into[0], into[1]]
        if getattr(it, "dormer_params", None):        # 0445: a PARAMETRIC dormer's state
            rec["dormer_params"] = dict(it.dormer_params)
            anc = getattr(it, "_dormer_anchor", None)
            if anc is not None:
                rec["dormer_anchor"] = [float(anc.x()), float(anc.y())]
            rec["dormer_rotation"] = float(getattr(it, "_dormer_rotation", 0.0))
        # 0296: which of a dormer's walls are minted -- written only when NARROWED
        # from the default (all three), so an ordinary dormer's record is clean
        # and a load defaults to all on
        parts = getattr(it, "dormer_wall_parts", None)
        if parts is not None and set(parts) != {"face", "cheek_left", "cheek_right"}:
            rec["dormer_walls"] = sorted(parts)
        if getattr(it, "_uid", None):     # 0316: the persisted session label
            rec["uid"] = it._uid
        if src is not None:
            src[rec["id"]] = it
        by_item[id(it)] = rec
        out.append(rec)
    # R5b: a dormer names its host by the id THIS walk just minted -- a
    # second pass, since the host may sort after the dormer
    for it in _ordered(items, RoofItem, _roof_key):
        host = getattr(it, "host", None)
        if host is not None and id(host) in by_item:
            by_item[id(it)]["host"] = by_item[id(host)]["id"]
    return out


# ------------------------------------------------------------------ public API
def _persist_labels(doc, full=False):
    """Decide which records keep their SESSION LABEL (`uid`) in a document.

    Two modes, because the walk has two consumers with opposite needs:

    * **default (`full=False`)** -- keep a uid only where a reload cannot
      recover it from the geometric `id`: a record whose uid matches its
      canonical id (`w7` is `W7`, `labels.matches`) needs none, since a load
      adopts the same number straight from the id. This keeps the walk a FIXED
      POINT -- scene -> Design -> scene -> Design is identical -- which the
      round-trip acceptance (`test_design_bridge`) and the dirty flag rest on.

    * **`full=True`** (0394, the SAVE path only) -- keep the uid on EVERY
      record, so the stable `F172`/`W7` handle is PRESENT in the saved file,
      not merely recoverable from it. Before 0394 the file showed only the
      volatile lowercase `id` for ~every item; a reader (the reviewer, the test
      system) saw `f172`, the one number that renumbers by geometry each save,
      never the stable `F172`. Patrick's ruling (0394): the durable handle is
      the one visible in the JSON. This touches only the bytes written by
      `design_document()`; `snapshot()` strips every label with `strip_labels`,
      so the dirty flag, undo and the walk fixed point are untouched.

    THE DE-DUPLICATION IS IN BOTH MODES: one scene wall split into several
    SEGMENT records stamps its label on each, and only the first (in
    canonical/geometric order) keeps it, so no two records ever claim one label
    -- which is what keeps a Find by W/O/... number unambiguous."""
    def prune(records, keep_all):
        seen = set()
        for rec in records:
            uid = rec.get("uid")
            if not uid:
                continue
            if uid in seen or (not keep_all and _labels.matches(uid, rec.get("id"))):
                rec.pop("uid", None)
            else:
                seen.add(uid)
    # VERTICES are always on the default rule, even when full=True: a corner is
    # not the handle a reference quotes, a V-label is recoverable from the
    # canonical id, and the walk deliberately never mints one (the vertex note
    # in `_vertices_of`). Keeping them bare also keeps save a fixed point without
    # minting every corner.
    prune(doc.get("vertices") or [], False)
    prune(doc.get("walls") or [], full)
    # openings are one global sequence across all walls (canonical.py renumbers
    # them o1..oN in wall order), so they dedupe against that one sequence
    prune([o for w in doc.get("walls") or [] for o in w.get("openings") or []], full)
    prune(doc.get("rooms") or [], full)
    prune(doc.get("furnishings") or [], full)
    prune(doc.get("roofs") or [], full)
    prune(doc.get("cameras") or [], full)
    return doc


def strip_labels(doc):
    """0316: remove every record's session label (`uid`) from `doc`, in place.

    The session labels are a FILE concern -- they ride `design_document()` so a
    W/O/... number survives save/open. They must NOT be in `snapshot()`, which
    defines the dirty flag and the undo comparison: a label is PER LIVE ITEM,
    so a plan held as one long wall and the same plan held as that wall's split
    segments carry different labels, and `snapshot()` is required to planarise
    both to ONE document (granularity invariance, `snapshot`'s own docstring).
    Stripping here keeps that invariant and keeps an edit that only re-mints a
    label from reading as a change."""
    def drop(records):
        for rec in records:
            rec.pop("uid", None)
    drop(doc.get("vertices") or [])
    drop(doc.get("walls") or [])
    drop([o for w in doc.get("walls") or [] for o in w.get("openings") or []])
    drop(doc.get("rooms") or [])
    drop(doc.get("furnishings") or [])
    drop(doc.get("roofs") or [])
    drop([o for rf in doc.get("roofs") or [] for o in rf.get("openings") or []])
    drop(doc.get("cameras") or [])
    return doc


def design_from_scene(source, floors=None, report=None, strict=False, ids_out=None,
                      full_labels=False) -> Design:
    """Walk the live scene into a v5 `Design`.

    `source` is a `MainWindow` (preferred -- it owns the authoritative floor
    roster) or a bare `QGraphicsScene`.  Pass a dict as `report` to receive the
    walk's counts AND `report["wall_items"]` (0101-ruling.md): `{final
    (canonical) wall id: WallItem}` -- the composition of the `src` out-param
    `_walls_of` already builds (live item -> pre-canonical id) with
    `canonicalize()`'s own renumbering (pre-canonical id -> final id), which
    were computed separately and both discarded on every prior call. Correlated
    by Python object identity on the wall dict itself (`canonicalize` mutates
    the SAME dicts in place, never copies), not by re-deriving a geometric
    match -- so it survives a merge or a split exactly as `of_item` (the
    group-membership map two lines below) already does for the reverse
    direction. A snapshot of this one walk: stale the instant the scene
    changes again, same as everything else this function returns.
    `strict=True` raises instead of warning when the weld check finds the
    scene disagreeing with itself (P1.6's `--verify-design` hook)."""
    scene, roster = _resolve(source, floors)
    _removals = getattr(source, "_removals", None) or []   # 0394 Phase C
    _site = getattr(source, "_site", None) or {}           # 0412 site datum
    _exterior = getattr(source, "_exterior", None) or None  # 0431 A1 exterior-art scheme
    seq = defaultdict(int)

    def nid(prefix):
        seq[prefix] += 1
        return f"{prefix}{seq[prefix]}"

    rep = report if report is not None else {}
    rep.update(_new_walk_report())
    rep["levels"] = len(roster)

    buckets = _by_floor(scene)
    levels, vertices, walls, rooms, furnishings, roofs = [], [], [], [], [], []
    groups = []                            # P4.5, defect 3
    annotations = []                       # 0263: texts, measures, the datum
    cameras = []                           # 0313: plan viewpoints
    # id(wall dict object) -> live WallItem (0101-ruling.md), ACROSS ALL
    # LEVELS -- unlike `of_item` a few lines below (per-level on purpose,
    # consumed within the same iteration for that level's own groups),
    # this one is read only once, after the whole roster loop, against the
    # FULLY ACCUMULATED `walls` list -- so it must accumulate too, not
    # reset per floor.
    wall_of_item = {}
    # P3 (0293 §2c): a dormer may be DRAWN on a different level from its host
    # (its host roof stands a storey below). `_roofs_of` names a dormer's host
    # by the id this walk minted, but only within its OWN level's roofs -- a
    # cross-level host is on another floor's bucket, never in that pass's
    # `by_item`, so the link is dropped and `build_model` then re-datums the
    # dormer to its own level (it pops up a storey). These two accumulate every
    # roof item's minted id and every record's live item ACROSS ALL LEVELS, so a
    # final pass below can resolve a host wherever it stands.
    roof_id_of_item = {}                   # id(live RoofItem) -> minted "rfN"
    roof_live_of_recid = {}                # minted "rfN" -> live RoofItem
    for f in roster:                       # LEVELS OUTER -- see the module note
        lid = nid("L")
        # R6.0 (D50): the roster's own elevation and height, not literals
        levels.append({"id": lid, "name": f.name,
                       "elevation_in": float(getattr(f, "elevation_in", 0.0)),
                       "height_in": float(getattr(f, "height_in", 96.0)),
                       "kind": "storey", "reference": bool(f.reference)})
        items = buckets.get(f.name, [])    # ...ITEMS INNER, and only these
        # P4.2: a FLOATING room folds among its own items only. The lift's
        # "coincident coordinates are one corner" rule is exactly the sharing
        # a floating room has explicitly broken (I12), so each floating room
        # walks with its OWN vertex table -- a room parked over its old berth
        # emits private vertices instead of being silently re-welded to the
        # plan, and a floating room a gesture-width from a wall is not an
        # "unwelded end" (the weld check runs per partition too).
        parts = _partitions(items)
        lw_all, lr_all, poly_all = [], [], {}
        # P4.5 (defect 3): which live item produced which document id, so a
        # GROUP can be emitted as the member ids it actually holds. The wall
        # map is the `src` out-param that already exists for `face_at` -- one
        # mechanism, not a second geometric match -- and a live wall may map
        # to SEVERAL document walls, because the walk splits it at junctions.
        # That is why membership is a set of document objects rather than a
        # 1:1 id: the group holds whatever its member became.
        of_item = {}                       # id(live) -> [document ids]

        def _note(doc_id, live, of_item=of_item):   # bound: B023
            of_item.setdefault(id(live), []).append(doc_id)

        for part in parts:
            vt = VertexTable(lambda: nid("v"))
            wsrc, rsrc = {}, {}
            lw = _walls_of(part, lid, nid, vt, rep, src=wsrc)
            lr = _rooms_of(part, lid, nid, vt, lw, rep, src=rsrc)
            # 0264: the document ids of this partition's live corners, by
            # position against the table the walk just built
            _note_vertices(vt, part, _note)
            for key, val in wsrc.items():
                if isinstance(key, tuple) and key and key[0] == "op":
                    _note(val[0], val[1])          # an opening's id, its live item
            for rec in lw:
                live = wsrc.get((*sorted((rec["v1"], rec["v2"])),))
                if live is not None:
                    _note(rec["id"], live)
                    # keyed by the DICT OBJECT, not its (about to be
                    # renumbered) "id" string -- canonicalize() mutates this
                    # same object in place, so the correlation survives its
                    # own renumbering without re-deriving anything.
                    wall_of_item[id(rec)] = live
            for rid_, live in rsrc.items():
                _note(rid_, live)
            poly_all.update(_bind_sides(lr, lw, vt))
            # I10: emit only the vertices some wall or outline actually uses
            used = {v for w in lw for v in (w["v1"], w["v2"])}
            used |= {e["v"] for rm in lr for e in rm["outline"]}
            # a corner's NAME (vertex.py): the walk rebuilt its rows from
            # coordinates, so the live vertices' names are matched back onto
            # them by position, at the table's own weld tolerance
            _name_rows(vt, part)
            _label_rows(vt, part)                    # 0316: the V-number, persisted
            vertices += [row for row in vt.rows if row["id"] in used]
            lw_all += lw
            lr_all += lr
        fsrc = {}
        lf = _furnishings_of(items, lid, nid, lr_all, poly_all, src=fsrc)
        for fid_, live in fsrc.items():
            _note(fid_, live)
        rfsrc = {}
        lroofs = _roofs_of(items, lid, nid, src=rfsrc)
        for rfid_, live in rfsrc.items():
            _note(rfid_, live)
            roof_id_of_item[id(live)] = rfid_      # P3: cross-level host resolve
            roof_live_of_recid[rfid_] = live
        # ...and the groups themselves: a membership list over what the walk
        # emitted, per the schema's "a group NEVER copies anything".
        for g in _ordered(items, GroupItem, lambda g: (id(g),)):
            members = sorted({d for ch in g.childItems()
                              for d in of_item.get(id(ch), ())})
            if not members:                # schema: minItems 1
                continue
            rec = {"id": nid("g"), "level": lid, "members": members}
            rot = float(g.rotation() or 0.0)
            if rot:
                rec["rotation"] = rot
            groups.append(rec)
        walls += lw_all
        rooms += lr_all
        furnishings += lf
        roofs += lroofs
        annotations += _annotations_of(items, lid, nid)
        cameras += _cameras_of(items, lid, nid)
        if ids_out is not None:               # 0264: id(live) -> [document ids]
            ids_out.update(of_item)

    # P3 (0293 §2c): resolve every dormer's host across ALL levels, now that
    # each level's roofs are minted. `_roofs_of` already set a SAME-level host;
    # this re-sets it (idempotent there) and, crucially, sets a CROSS-LEVEL host
    # the per-level pass could not see -- so a dormer drawn a storey above its
    # host keeps its `host` through the round trip and stays datumed to the host
    # (no storey-high pop-up in 3D). A host no longer in the scene leaves the
    # link as the per-level pass left it.
    for r in roofs:
        live = roof_live_of_recid.get(r["id"])
        host_item = getattr(live, "host", None) if live is not None else None
        if host_item is not None:
            hid = roof_id_of_item.get(id(host_item))
            if hid is not None:
                r["host"] = hid

    # 0296: resolve each DORMER WALL's `bound_to` now that the dormers are minted
    # -- the `_bound_*` temp keys (set in `_walls_of`) become the schema field.
    for w in walls:
        item = w.pop("_bound_roof_item", None)
        part = w.pop("_bound_part", None)
        if item is not None and part is not None:
            rid = roof_id_of_item.get(id(item))
            if rid is not None:
                w["bound_to"] = {"roof": rid, "part": part}

    n = rep["unwelded_ends"]
    if n and strict:
        raise ValueError(
            f"design_from_scene: {n} wall end(s) sit within the {JOIN_TOL}\" "
            f"join tolerance of a neighbour without being welded to it. The "
            f"scene disagrees with itself; the Design reports the scene's own "
            f"coordinates unchanged.")
    _warn_unwelded(scene, n)

    settings = dict(SETTINGS)
    # the editing block is emitted from the LIVE flags (P4.3 -- the hardcoded
    # block predates the runtime half existing); the flat copies are popped so
    # each flag exists once, inside `editing`, where the schema puts it
    editing = {"shuffle": bool(settings.pop("shuffle", False)),
               "auto_coalesce": bool(settings.pop("auto_coalesce", True)),
               "auto_weld": bool(settings.pop("auto_weld", True)),
               "auto_bind": bool(settings.pop("auto_bind", True))}
    settings["vertex_weld_in"] = WELD_TOL
    settings["join_tol_in"] = JOIN_TOL
    # centerline, NOT the migrator's inside_face: the scene's areas ARE
    # centreline areas, and declaring the better basis would be a repair
    settings["area_basis"] = "centerline"
    settings["editing"] = editing

    design_doc = canonicalize({
        "format": "floorplanner-design",
        # 0271 (Patrick, 2026-10-12: "use V6 here"): every document this
        # app writes is version 6 -- the schema's own `version` description
        # names what 6 holds; a loaded 5 is read as it is and written as 6.
        # (Before 0271, R1's discipline wrote 5 until a plan had roofs.)
        "version": 6,
        "units": "inches",
        "settings": settings, "levels": levels, "vertices": vertices,
        "walls": walls, "rooms": rooms, "furnishings": furnishings,
        **({"roofs": roofs} if roofs else {}),
        **({"annotations": annotations} if annotations else {}),
        **({"cameras": cameras} if cameras else {}),
        # DEFECT 3 CLOSES AT P4.5. The old note here said a grouped wall
        # "has no single id -- it splits into segments", and that is still
        # true: the answer is that membership is a SET of document objects,
        # so a wall that split contributes every segment it became. The
        # `src` out-param that `face_at` already uses is what maps live item
        # to emitted id, so no second (geometric) matcher was invented.
        "groups": groups,
        # 0394 Phase C: the removal audit log is side-state the scene cannot
        # hold (its items are gone), carried on the window and emitted here so it
        # rides snapshot() -- and is therefore rewound by undo. Absent when empty
        # so a plan nothing was removed from carries no block and never dirties.
        **({"removals": [dict(e) for e in _removals]} if _removals else {}),
        # 0412: the geographic site (lat/lon + North heading). Side-state the
        # scene cannot hold -- carried on the window and emitted here so it
        # rides snapshot() and is rewound by undo. Absent until set, so a plan
        # with no site carries no block and never dirties over it.
        **({"site": dict(_site)} if _site else {}),
        # 0431 A1: the exterior-art scheme (palettes/materials/kinds) is
        # document side-state the scene cannot hold -- carried on the window
        # and emitted here so it rides snapshot() (A2's undo rewinds it) and
        # design_document() (the file). deepcopy so the snapshot is an
        # independent record; absent when empty so a plan with no scheme
        # carries no block and never dirties over it (R7).
        **({"exterior": copy.deepcopy(_exterior)} if _exterior else {}),
    })
    # 0101-ruling.md: canonicalize() mutated `walls`' dicts IN PLACE (sorted
    # the list, renumbered each "id"), so the same objects `wall_of_item`
    # keyed by identity are still these ones -- read the id it wrote.
    rep["wall_items"] = {w["id"]: wall_of_item[id(w)] for w in walls
                         if id(w) in wall_of_item}
    # 0316/0394: default keeps only a uid the id can't recover (the walk stays a
    # fixed point); the SAVE path passes full_labels=True to keep every label.
    _persist_labels(design_doc, full=full_labels)
    return Design.from_dict(design_doc)


# -------------------------------------------------- "detect room here" (P3.5)
def _prune_spurs(ids):
    """Drop out-and-back excursions from a traced face loop.

    A wall that dangles into (or off) a room -- a stub with a degree-1 end --
    is part of the wall graph and therefore part of the face walk, which enters
    it and comes straight back out. That is correct for a FACE (the excursion
    encloses no area, so it costs nothing) and wrong for a room OUTLINE: the
    room would carry a corner at the stub's free end, miles off its boundary,
    and every consumer that asks "is this room inside the rubber band" or "how
    long is its perimeter" would answer from it.

    A tip is a vertex whose predecessor and successor in the loop are the same
    vertex. Removing it and one of the two visits to that neighbour leaves a
    loop whose consecutive pairs are still graph edges, so the edge -> wall
    mapping survives. Repeated, because a stub can hang off a stub."""
    out = list(ids)
    guard = 0
    while len(out) > 3 and guard < 4 * len(ids) + 8:
        guard += 1
        n = len(out)
        tip = next((i for i in range(n)
                    if out[(i - 1) % n] == out[(i + 1) % n]), None)
        if tip is None:
            break
        for k in sorted((tip, (tip + 1) % n), reverse=True):
            del out[k]
    return out


def _floor_levels(scene, floor_name):
    """`(elevation_in, height_in)` of the named floor on the window that owns
    `scene`, or the defaults when the scene has no window (a bare test
    scene) -- R6.0 (D50): even the throwaway detect design reads the roster
    rather than emitting a literal."""
    for view in (scene.views() if scene is not None else []):
        win = getattr(view, "win", None)
        for f in getattr(win, "floors", []) or []:
            if f.name == floor_name:
                return (float(getattr(f, "elevation_in", 0.0)),
                        float(getattr(f, "height_in", 96.0)))
    return 0.0, 96.0


def face_at(scene, point, floor=None):
    """The wall-graph face enclosing `point`, as `[(QPointF corner, WallItem
    covering the edge that STARTS there), ...]`, or None.

    THE ONE-SHOT LIFT. This is P3.5's replacement for the flood-fill room
    detector: the scene's walls are lifted to a `Design` and
    `topology.enclosing_face` answers on it -- the room a click falls in is the
    face around it, which is a question about the wall graph and was never a
    question about pixels.

    Lifting a whole level per call is exactly what P3.4's point 1 rejected for
    edit ops, and the distinction is the reason this is allowed: an edit happens
    per mouse event and must touch only what it names, but "detect room here" is
    a ONE-SHOT gesture -- six call sites, each once per user action. Paying a
    plan walk there costs no more than the `_RoomGrid` + `_WallGraph` pair it
    replaces (both were rebuilt per call too, and the graph's split-finding was
    O(walls^2)), and it single-sources the topology instead of keeping a second
    implementation of it in the editor.

    THREE THINGS COME FOR FREE, and they are the reason the swap is worth making
    rather than merely equivalent:
      * the walk is unbounded, so DEFECT 16 closes structurally -- the raster
        grid was clipped to `canvas_rect()` and silently lost the edge rooms of
        any plan larger than the canvas;
      * every returned edge names the wall covering it, so a room binds its
        outline at creation instead of searching for its own walls afterwards;
      * a wall split at a T-junction yields one edge per SEGMENT, which is
        invariant I5 ("every outline edge maps to exactly one wall") holding by
        construction. The old tracer dropped those pass-through corners, so a
        room could carry an edge no single wall covered.
    """
    from floorplanner.design import topology as T

    lid = "L1"
    items = _by_floor(scene).get(floor or active_floor(), [])
    # A BEAM does not divide a room (Patrick, 2026-11): keep it out of the
    # graph that detection walks, so a beam drawn across a room is not a
    # boundary of it. It is still serialized and drawn like any other wall.
    items = [it for it in items
             if not (isinstance(it, WallItem) and it.wall_type == "beam")]
    seq = defaultdict(int)

    def nid(prefix):
        seq[prefix] += 1
        return f"{prefix}{seq[prefix]}"

    vt = VertexTable(lambda: nid("v"))
    src = {}
    # D57: the report SHAPE is a contract, not a counter -- `_walls_of` appends
    # to it. This used to pass `defaultdict(int)` and died on the first plan
    # whose opening no segment could hold. `face_at` still discards the report;
    # that a straddler is recorded here and thrown away is filed separately.
    walls = _walls_of(items, lid, nid, vt, _new_walk_report(), src,
                      weld_check=False)
    if not walls:
        return None
    used = {v for w in walls for v in (w["v1"], w["v2"])}
    elev, height = _floor_levels(scene, floor or active_floor())
    design = Design.from_dict({
        "levels": [{"id": lid, "name": "detect", "elevation_in": elev,
                    "height_in": height, "kind": "storey"}],
        "vertices": [r for r in vt.rows if r["id"] in used],
        "walls": walls, "rooms": [], "furnishings": [],
    })
    face = T.enclosing_face(design, (point.x(), point.y()), lid)
    if face is None:
        return None
    ids = _prune_spurs(face.vertices)
    if len(ids) < 3:
        return None
    # CANONICAL WINDING, and it is not cosmetic. `_inner_faces` picks the inner
    # sign by MAJORITY, which is decisive from two rooms on but a tie at one:
    # a lone wall loop traces two faces of equal area and opposite winding, so
    # which one comes back depends on the rest of the plan. The vertex set is
    # the same either way, but the outline's ORDER is not -- and that order is
    # serialized, so the same room round-tripped through save/load came back
    # wound the other way. Fixed here at the one-shot entry, to the sign the
    # document already uses for inner faces (positive shoelace, interior on the
    # `left` side of each edge -- verified against every face of symmetricP1).
    if _area2([vt.xy(v) for v in ids]) < 0:
        ids = ids[:1] + ids[:0:-1]             # reverse, keeping the start
    out = []
    for i, vid in enumerate(ids):
        x, y = vt.xy(vid)
        nxt = ids[(i + 1) % len(ids)]
        out.append((QPointF(x, y), src.get((*sorted((vid, nxt)),))))
    return out


# ------------------------------------------------------- Design -> scene (P1.5)
def _opening_s(frm, off, ow, L):
    """Distance of an opening's CENTRE from the wall's v1 -- the exact inverse
    of the s -> anchor conversion in `_walls_of`.

    v4's absolute `s` is not stored; `{from, offset_in}` is an offset from a
    NAMED end to the opening's near edge, so recovering `s` means adding back
    half the width on the correct side. Getting this wrong by half a width is
    the failure that would look like a door sliding on every save/load cycle."""
    if frm == "v1":
        return off + ow / 2.0
    if frm == "v2":
        return L - off - ow / 2.0
    return L / 2.0 + off                       # "center": offset of the centre


def _build_walls(scene, doc, lname, rep):
    """0283: the vertices, walls and their openings of `doc` (every
    record it carries), as the full apply builds them. Returns
    `(pos, vmap, wmap)`: document vertex id -> point / live `Vertex`,
    document wall id -> live `WallItem`."""
    pos = {v["id"]: QPointF(v["x"], v["y"]) for v in doc.get("vertices", [])}
    # THE DOCUMENT'S VERTEX IDENTITY, CARRIED INTO THE SCENE (P3.5). One live
    # `Vertex` per document vertex, handed to every wall end and every outline
    # edge that names it -- so a corner two walls share in the file is one
    # corner in the scene, and a room's outline is holding the very object its
    # walls hold. Reconstructing that by WELDING here would be a repair, and
    # apply must not repair: a file whose corner has drifted 0.3" is malformed
    # and is reported as such, not quietly closed up
    # (`test_malformed_v5_is_reported_not_rewelded`).
    # fresh uids, NOT the document's ids: those are canonical (renumbered by
    # geometry at every save), and a live uid is persistent. P3.1 settled that
    # the two id spaces stay separate and `canonicalize` bridges them.
    vmap = {}
    for vd in doc.get("vertices", []):           # 0264/0265/0316: the file's ids, and
        vx = Vertex(float(vd["x"]), float(vd["y"]), name=vd.get("name") or None)
        vx.doc_id = vd["id"]                      # the session label from the stored
        vx._uid = _labels.adopt("V", vd.get("uid") or vd["id"])   # `uid`, else the id
        vmap[vd["id"]] = vx

    wmap = {}
    for wd in doc.get("walls", []):
        wall = WallItem(pos[wd["v1"]], pos[wd["v2"]], wd.get("type", "interior"))
        wall.set_end_vertex("p1", vmap[wd["v1"]])
        wall.set_end_vertex("p2", vmap[wd["v2"]])
        wall.floor = lname.get(wd["level"], DEFAULT_FLOOR)   # never the global
        wall._v5_extra = {k: v for k, v in wd.items() if k not in _WALL_MODELLED}
        wall.doc_id = wd.get("id")                            # 0264
        wall._uid = _labels.adopt("W", wd.get("uid") or wd.get("id"))   # 0265/0316
        scene.addItem(wall)
        wmap[wd["id"]] = wall
        rep["walls"] += 1
        L = wall.length()
        for od in wd.get("openings") or []:
            a = od["anchor"]
            ow = parse_wwhh(od["code"])[0]
            s = _opening_s(a["from"], float(a["offset_in"]), ow, L)
            try:
                op = OpeningItem(wall, od["kind"], od["code"], s)
            except ValueError as exc:
                # NOT the silent `except ValueError: continue` of the v4 path
                # (13 sites, replaced by a reported list at P3.6) -- collected,
                # surfaced, and escalated under strict
                rep["openings_failed"].append(f"{od['id']}: {exc}")
                continue
            # R4b -- FIDELITY: the document's anchor is adopted VERBATIM, not
            # re-derived. `OpeningItem.__init__` mints against the nearer end,
            # which is right for an opening that has never had an anchor and
            # wrong for one that arrived with a deliberate far-end dimension.
            # Re-basing it here would lose that intent on every load, silently
            # -- the same category as the clamp this task deletes.
            op.anchor_v = wall.end_vertex("p1" if a["from"] != "v2" else "p2")
            op.offset_in = float(a["offset_in"])
            # v5 carries door_type for DOORS only ("meaningful only when
            # kind == door"), so absent means "not applicable", not "empty" --
            # clobbering it would rewrite a window's harmless default and make
            # a round trip look like an edit.
            op.door_type = od.get("door_type", op.door_type)
            op.swing = -1 if od.get("swings_toward", "left") == "left" else 1
            # 0255: the sill as the record says (None = the plan's default,
            # never materialised), and the keys the scene does not model
            sill = od.get("sill_in")
            op.sill_in = None if sill is None else float(sill)
            op._v5_extra = {k: v for k, v in od.items() if k not in _OPENING_MODELLED}
            op.doc_id = od.get("id")                           # 0264
            op._uid = _labels.adopt("O", od.get("uid") or od.get("id"))   # 0265/0316
            wall.openings.append(op)

    # rendering only, and deliberately BEFORE any RoomItem exists: refresh_rooms
    # returns at `if not rooms` so no flood-fill can overwrite a stored outline
    return pos, vmap, wmap


def _build_rooms(scene, doc, pos, vmap, wmap, lname, rep):
    """0283: the rooms of `doc`, bound to the walls `wmap` built. Returns
    document room id -> live `RoomItem`."""
    rmap = {}
    for rd in doc.get("rooms", []):
        corners = [pos[e["v"]] for e in rd["outline"]]
        cx = sum(c.x() for c in corners) / len(corners)
        cy = sum(c.y() for c in corners) / len(corners)
        off = (rd.get("label") or {}).get("offset") or [0.0, 0.0]
        # v5 stores ONE label offset, relative to the centroid; the scene splits
        # the same information across anchor + label_offset. Folding it all into
        # the anchor round-trips exactly (the walk re-derives centroid + offset).
        room = RoomItem(rd["name"], QPointF(cx + off[0], cy + off[1]),
                        room_path_from_corners(corners),
                        poly_area_sqft(corners),
                        rd.get("properties") or {},
                        [OutlineEdge(vmap[e["v"]], wmap.get(e.get("wall")))
                         for e in rd["outline"]])
        room.floor = lname.get(rd["level"], DEFAULT_FLOOR)   # never the global
        room._v5_extra = {k: v for k, v in rd.items() if k not in _ROOM_MODELLED}
        pl = rd.get("placement") or {}
        room.placement_state = pl.get("state") or "placed"
        room.extracted_from = pl.get("extracted_from")
        room.placement_rotation = float(pl.get("rotation") or 0.0)
        room.category = rd.get("category")           # P4.4, modelled
        room.nominal_size = rd.get("nominal_size")
        room.show_dims = bool((rd.get("label") or {}).get("show_dimensions",
                                                          False))
        room.label_offset = QPointF(0.0, 0.0)
        room.doc_id = rd.get("id")                             # 0264
        room._uid = _labels.adopt("R", rd.get("uid") or rd.get("id"))   # 0265/0316
        scene.addItem(room)
        rmap[rd["id"]] = room
        for e in room.outline:                  # the outline IS the binding --
            if e.wall is not None:                       # read, not detected
                room.bind_wall(e.wall)
            # An edge with `wall: null` -- an archway or a detached side --
            # stays null. Until P3.5 this branch built a dashed placeholder
            # item so undo would not silently drop an archway; the outline
            # carries that fact itself (`RoomItem.open_edges`), so the
            # placeholder was a second representation of it and went with the
            # rest of them. Since P3.7 a null edge renders dashed directly,
            # drawn by the room from its own outline.
        rep["rooms"] += 1

    return rmap


def _build_furnishings(scene, doc, lname, rep):
    """0283: the furnishings of `doc`. Returns document id -> live item."""
    fmap = {}
    for fd in doc.get("furnishings", []):
        if fd.get("kind") == "dormer":
            continue        # 0445 slice 4: converted to a parametric roof dormer
        if furnishing_spec(fd["kind"]) is None:
            rep["unknown_furnishings"].append(fd["kind"] or "?")
            continue
        item = make_furnishing(fd["kind"], QPointF(*fd["pos"]),
                               float(fd.get("rotation", 0.0)),
                               fd.get("state") or {})
        item.floor = lname.get(fd["level"], DEFAULT_FLOOR)   # never the global
        item.doc_id = fd.get("id")                             # 0264
        item.user_name = (fd.get("name") or "").strip()        # 0394 Phase B
        item.print_pdf = bool(fd.get("print_pdf", True))       # 0406: default on
        item._uid = _labels.adopt("F", fd.get("uid") or fd.get("id"))   # 0265/0316
        scene.addItem(item)
        fmap[fd["id"]] = item
        rep["furnishings"] += 1

    return fmap


def _convert_furnishing_dormers(scene, doc, lname, rep, fmap):
    """0445 slice 4: a legacy furnishing `DormerItem` becomes a PARAMETRIC
    `RoofItem` dormer on load -- the one dormer system (decision 2026-12-14).
    The host is resolved by the anchor the way `DormerItem.as_camera_roof` did.
    A dormer that HAS a host runs once through a throwaway DormerItem in the
    scene (`_recompute`) so its geometry is COUPLED to the host exactly as the
    furnishing drew it -- that also migrates a LEGACY record (pos = face, no
    `anchored`) through the furnishing's own `_migrate_to_anchor`. A dormer over
    NO resolvable host is KEPT as the furnishing, untouched, so nothing is lost
    and its saved state round-trips. Runs AFTER the roofs exist -- the host must
    already be in the scene, and is kept in `fmap` so a group still resolves it."""
    from PyQt6 import sip
    from floorplanner.roofs import _host_roof_on
    from floorplanner.roofclip import Pt
    from floorplanner.parametric import dormer_geometry as _dg
    # the DOC's own level elevations -> the floor one below, independent of the
    # global floor state (a headless/bare-scene load does not set it), the same
    # way `_build_roofs` resolves a cross-level dormer's host.
    _elev = {lv.get("name", DEFAULT_FLOOR): float(lv.get("elevation_in", 0.0))
             for lv in (doc.get("levels") or [])}

    def _doc_floor_below(fl):
        here = _elev.get(fl)
        if here is None:
            return None
        lower = [(el, nm) for nm, el in _elev.items() if el < here - 1e-6]
        return max(lower)[1] if lower else None

    def _host_at(anchor, fl):
        p = Pt(anchor.x(), anchor.y())
        hit = _host_roof_on(scene, p, fl)       # the dormer's own level first
        if hit is not None:
            return hit
        below = _doc_floor_below(fl)            # then the level directly below
        return _host_roof_on(scene, p, below) if below is not None else None

    migrated = 0
    for fd in doc.get("furnishings", []) or []:
        if fd.get("kind") != "dormer":
            continue
        floor = lname.get(fd["level"], DEFAULT_FLOOR)
        # the SAVED pos is the anchor (anchored) or the face (legacy); either way
        # it sits over the host, so resolve the host from it before touching state.
        if _host_at(QPointF(*fd["pos"]), floor) is None:
            # no host -- keep the dormer AS the furnishing, exactly as
            # `_build_furnishings` would (no `_recompute`, so its state is intact)
            item = make_furnishing("dormer", QPointF(*fd["pos"]),
                                   float(fd.get("rotation", 0.0)), fd.get("state") or {})
            item.floor = floor
            item.doc_id = fd.get("id")
            item.user_name = (fd.get("name") or "").strip()
            item.print_pdf = bool(fd.get("print_pdf", True))
            item._uid = _labels.adopt("F", fd.get("uid") or fd.get("id"))
            scene.addItem(item)
            fmap[fd["id"]] = item
            rep["furnishings"] += 1
            continue
        probe = make_furnishing("dormer", QPointF(*fd["pos"]),
                                float(fd.get("rotation", 0.0)), fd.get("state") or {})
        probe.floor = floor
        scene.addItem(probe)
        probe._recompute()            # couple to the host; migrate a legacy (face) record
        anchor, rotation = probe.pos(), probe.rotation()
        state = _dg.normalize_state(probe.params)
        host = _host_at(anchor, floor)
        if host is None or sip.isdeleted(host):
            # migration slid the anchor off every roof (essentially never, since a
            # host resolved at the saved pos) -- keep the furnishing, not lost
            probe.doc_id = fd.get("id")
            probe.user_name = (fd.get("name") or "").strip()
            probe.print_pdf = bool(fd.get("print_pdf", True))
            probe._uid = _labels.adopt("F", fd.get("uid") or fd.get("id"))
            fmap[fd["id"]] = probe
            rep["furnishings"] += 1
            continue
        scene.removeItem(probe)
        d = RoofItem.parametric_dormer(anchor, rotation, state, host, floor)
        d.doc_id = fd.get("id")       # keep the id so references still resolve
        scene.addItem(d)
        d.rebuild()
        rep["roofs"] += 1
        migrated += 1
    if migrated:
        rep["dormers_migrated"] = rep.get("dormers_migrated", 0) + migrated


def _build_annotations(scene, doc, lname):
    """0283: the annotations of `doc`."""
    # ANNOTATIONS (0263): texts, measures, the datum -- each its own item
    from floorplanner.annotations import item_from_record
    for ad in doc.get("annotations", []) or []:
        item = item_from_record(ad, lname.get(ad.get("level"), DEFAULT_FLOOR))
        if item is None:
            continue
        scene.addItem(item)


def _build_cameras(scene, doc, lname, rep):
    """0313: the cameras of `doc` -- each a viewpoint item on its level."""
    for cd in doc.get("cameras", []) or []:
        item = CameraItem.from_record(cd, lname.get(cd.get("level"), DEFAULT_FLOOR))
        item._uid = _labels.adopt("C", cd.get("uid") or cd.get("id"))   # 0316
        scene.addItem(item)
        rep["cameras"] = rep.get("cameras", 0) + 1



def _build_roofs(scene, doc, lname, rep):
    """0283: the roofs of `doc`, dormers resolved to their hosts, the
    building composed once at the end."""
    # ROOFS (0139-ruling.md R1's block, R2's first reader; R4a re-plans the
    # footprint into the schema -- 0154-ruling.md). A document written
    # before R4a has no `span_in` at all: MATERIALIZE it here, once, the
    # same way every load used to derive it live -- `nearest_eaves_wall`'s
    # single shared span becomes `[span, span]` on the live roof, and the
    # NEXT save writes it, so a second load never re-derives it again.
    # `overhang_in` migrates the same way, scalar -> `[v, v]`, since it
    # changed shape at the same tranche. A document already carrying the
    # array form (this app's own output from here on) is used as-is.
    # R5b (0191-ruling.md sec1): a dormer's `host` is resolved AFTER every
    # roof exists (the host may follow it in the document); a dangling host
    # is reported and the record skipped -- never a silent floating roof.
    roof_by_id, dormer_hosts = {}, []
    # R6.b: every roof added used to re-clip its floor; composing the whole
    # building per roof is too dear, so the clips are held for the loop
    # and the building composes ONCE, after the last host is resolved
    hold_roof_clips(scene, True)
    for rfd in doc.get("roofs", []) or []:
        p1 = QPointF(*rfd["ridge"][0])
        p2 = QPointF(*rfd["ridge"][1])
        floor = lname.get(rfd["level"], DEFAULT_FLOOR)
        span_raw = rfd.get("span_in")
        if isinstance(span_raw, (list, tuple)) and len(span_raw) == 2:
            span_in = [float(span_raw[0]), float(span_raw[1])]
        else:
            _, legacy_span = nearest_eaves_wall(scene, p1, p2, floor)
            span_in = legacy_span                    # RoofItem normalises
        overhang_raw = rfd.get("overhang_in", 0.0)
        item = RoofItem(p1, p2, eaves_h_in=float(rfd["eaves_h_in"]),
                        ridge_h_in=float(rfd["ridge_h_in"]),
                        overhang_in=overhang_raw,      # RoofItem normalises
                        gable=list(rfd.get("gable", [True, True])),
                        span_in=span_in,
                        marker_end=int(rfd.get("marker_end", 1)),
                        eaves_bind=rfd.get("eaves_bind", "manual"),
                        form=rfd.get("form", "gable"),
                        openings=rfd.get("openings"),
                        hip_run_in=rfd.get("hip_run_in"),
                        end_overhang_in=rfd.get("end_overhang_in"),
                        wall_span_in=rfd.get("wall_span_in"),
                        box_half_in=rfd.get("box_half_in"),
                        dormer_params=rfd.get("dormer_params"),
                        dormer_anchor=rfd.get("dormer_anchor"),
                        dormer_rotation=float(rfd.get("dormer_rotation", 0.0)),
                        end_clip=rfd.get("end_clip"),
                        end_clip_at=rfd.get("end_clip_at"),
                        end_clip_into=rfd.get("end_clip_into"))
        item.floor = floor   # never the global
        item.doc_id = rfd.get("id")                            # 0264
        item._uid = _labels.adopt("RF", rfd.get("uid") or rfd.get("id"))   # 0265/0316
        scene.addItem(item)
        rep["roofs"] += 1
        roof_by_id[rfd.get("id")] = item
        if rfd.get("dormer_walls") is not None:        # 0296: which walls are on
            item.dormer_wall_parts = set(rfd["dormer_walls"])
        if rfd.get("host") is not None:
            dormer_hosts.append((item, rfd.get("id"), rfd["host"]))
    # Cross-level dormers (PR #101): a dormer's host may be on its own floor OR
    # the floor directly below it -- `roofs.host_roof_at` looks DOWN a level when
    # the dormer is drawn on the storey its gable occupies, and `fp3d` then
    # anchors the dormer to the host's level. The load must accept the same
    # range, or a saved cross-level dormer is dropped on reload (0292 sec2). The
    # floor-below is read from this doc's own level elevations, not the live
    # global, so the resolution does not depend on load order.
    _elev = {lv.get("name", DEFAULT_FLOOR): float(lv.get("elevation_in", 0.0))
             for lv in (doc.get("levels") or [])}

    def _one_floor_below(floor):
        here = _elev.get(floor)
        if here is None:
            return None
        lower = [(el, nm) for nm, el in _elev.items() if el < here - 1e-6]
        return max(lower)[1] if lower else None

    for item, rid, hid in dormer_hosts:
        host = roof_by_id.get(hid)
        ok = (host is not None and host is not item
              and host.floor in (item.floor, _one_floor_below(item.floor)))
        if not ok:
            rep.setdefault("roofs_skipped", []).append(
                f"{rid}: host {hid!r} is not a roof on its level or the one "
                f"below -- skipped")
            scene.removeItem(item)
            rep["roofs"] -= 1
            continue
        item.host = host
        item.rebuild()             # derives the back end against the host
    hold_roof_clips(scene, False)


def apply_design_to_scene(target, design, report=None, strict=False,
                          keep_backdrop=False):
    """Build the scene from a v5 `Design`.  The mirror of `design_from_scene`,
    and held to `scene -> Design -> scene -> Design` identity at the second
    `Design`.

    `target` is a `MainWindow` or a bare `QGraphicsScene`.  Four rules, all of
    them in service of that identity:

    **No coalesce, no weld, no detection.**  `apply_project_to_scene` runs
    `coalesce_all`; this must not.  Coalesce MOVES geometry -- it re-snaps the
    surviving wall's endpoints onto the 6" grid (`walls.py:200-201`, the
    corrected F5 mechanism) -- so a single pass would make the second `Design`
    differ from the first through no fault of the bridge.  Walls are built, then
    `rebuild_all_walls` runs once for rendering only.

    **Rooms are read, never re-detected.**  Each `RoomItem` takes its corners
    straight from the stored outline, and its region derives from those.  This
    used to need two defences -- rebuilding before any room existed, so
    `refresh_rooms` hit its empty-list guard, and then priming each room's
    detection memo so a later rebuild left it alone.  P3.5 deleted the pass both
    were guarding against, so the rule now holds because there is nothing that
    could break it.

    **Openings invert exactly.**  See `_opening_s`.

    **Every item's `floor` is assigned from its level explicitly**, never left
    to the `active_floor()` global that constructors read -- that global lies
    during a load, which is why `mainwindow.py:1348` needs its band-aid.

    `keep_backdrop` detaches the tracing image across the rebuild instead of
    letting `scene.clear()` delete it -- undo must not throw away the backdrop
    the user is tracing over (wired at P2.3, which is what made undo go through
    this function)."""
    scene, win = ((target, None) if isinstance(target, QGraphicsScene)
                  else (target.scene, target))
    doc = design.to_dict() if isinstance(design, Design) else design
    rep = report if report is not None else {}
    rep.update({"walls": 0, "rooms": 0, "furnishings": 0, "roofs": 0,
                "openings_failed": [], "unknown_furnishings": []})

    settings = doc.get("settings") or {}
    editing = settings.get("editing") or {}
    for key, default in DEFAULT_SETTINGS.items():
        val = editing.get(key, settings.get(key, default))
        SETTINGS[key] = coerce_setting(key, val, default)
    if win is not None:
        # close any live camera 3D views before the scene is rebuilt -- a view
        # left bound to a camera this reload is about to delete is exactly the
        # stale-binding re-entrancy behind the 0xC0000409 crash.
        closer = getattr(win, "close_all_camera_3d_views", None)
        if closer is not None:
            closer()
        # settings the walk does not re-emit (a document `name`, anything a
        # later phase adds) would otherwise evaporate on the first save
        win._doc_settings = {k: v for k, v in settings.items()
                             if k not in WALK_SETTINGS and k != "active_floor"}
        # the v5 open path never reaches _apply_canvas, so the editing-mode
        # UI (the shuffle toggle) re-syncs here (P4.3)
        sync = getattr(win, "_sync_editing_ui", None)
        if sync is not None:
            sync()
        # same reasoning, R2c (0145-ruling.md sec2): the Roof menu's own
        # Show/Edit checkboxes and the ridge-sketch tool's enabled state
        sync = getattr(win, "_sync_roof_ui", None)
        if sync is not None:
            sync()

    backdrops = []
    if keep_backdrop:
        backdrops = [it for it in scene.items()
                     if isinstance(it, ReferenceImageItem)]
        for b in backdrops:
            scene.removeItem(b)
    # a reload frees every scene item: take the plan-check overlay and its
    # navigator down FIRST, while their rect items are still live. The overlay's
    # red boxes are QGraphicsRectItems the scene owns; once scene.clear() deletes
    # them the overlay's Python wrappers dangle (a QGraphicsRectItem is not a
    # QObject, so sip cannot invalidate a freed one), and the next Check plan's
    # removeItem touches freed memory and corrupts the heap (0xC0000374, his
    # crash on Check plan after reopening a design file without saving).
    if win is not None and hasattr(win, "_reset_plan_problems"):
        win._reset_plan_problems()
    scene.clear()
    for b in backdrops:
        scene.addItem(b)
    levels = doc.get("levels") or [{"id": "L1", "name": DEFAULT_FLOOR}]
    lname = {lv["id"]: lv.get("name", DEFAULT_FLOOR) for lv in levels}
    if win is not None:
        # R6.0 (D50, measured first at 0198-report.md sec1): the loader used
        # to drop both fields on the way in -- `Floor` had nowhere to put
        # them -- so a writer fixed alone would still round-trip to 0.0
        win.floors = [Floor(lv.get("name", DEFAULT_FLOOR),
                            bool(lv.get("reference", False)),
                            float(lv.get("elevation_in", 0.0)),
                            float(lv.get("height_in", 96.0))) for lv in levels]
        # R6.b: the roofs loaded below compose in ABSOLUTE height, so the
        # elevations must be in the runtime cache before the first roof
        # arrives -- not only when `_sync_floor_state` runs after the load
        set_floor_state(elevations={f.name: f.elevation_in for f in win.floors})
        # active_floor is view state and is not carried by the document; keep
        # the current one when the new roster still has it
        # active_floor is VIEW state. The v5 root is a closed schema, so a saved
        # document carries it inside `settings` (the designated open bag) -- the
        # same in-on-load / out-on-save arrangement v4 has via `_write_plan`.
        # It is stripped here and NEVER re-emitted by the walk, so switching
        # floors still cannot dirty the document.
        names = [f.name for f in win.floors]
        want = settings.get("active_floor")
        if want not in names:
            want = win.active_floor if win.active_floor in names else names[0]
        win.active_floor = want
        set_floor_state(active=win.active_floor)

    pos, vmap, wmap = _build_walls(scene, doc, lname, rep)

    rebuild_all_walls(scene)

    rmap = _build_rooms(scene, doc, pos, vmap, wmap, lname, rep)
    fmap = _build_furnishings(scene, doc, lname, rep)
    _build_annotations(scene, doc, lname)
    _build_cameras(scene, doc, lname, rep)
    _build_roofs(scene, doc, lname, rep)
    _convert_furnishing_dormers(scene, doc, lname, rep, fmap)   # 0445 slice 4: after roofs

    # GROUPS (P4.5, defect 3). Rebuilt last, once every member exists, and
    # only from ids the document actually resolved -- a group whose members
    # all vanished is dropped rather than restored empty. `adopt` keeps each
    # child's scene position, which is what lets the group sit at (0,0) and
    # the members keep the absolute coordinates the document gave them.
    for gd in doc.get("groups", []) or []:
        members = [m for m in (gd.get("members") or [])
                   if m in wmap or m in rmap or m in fmap]
        live = [wmap.get(m) or rmap.get(m) or fmap.get(m) for m in members]
        live = [x for x in live if x is not None and not isinstance(x, RoomItem)]
        if len(live) < 2:
            continue                    # a group of one is not a group
        grp = GroupItem()
        grp.floor = lname.get(gd["level"], DEFAULT_FLOOR)
        scene.addItem(grp)
        for x in live:
            grp.adopt(x)
        if gd.get("rotation"):
            grp.setRotation(float(gd["rotation"]))

    if win is not None:
        win._sync_floor_state()
    # P1.6: apply is a LOAD -- it replaces the whole document, so its faults are
    # the new document's, not ones an operation introduced. Rebase, exactly as
    # apply_project_to_scene does. (Also stops the wall-decomposition change
    # from reading as a regression: Design walls are edge-granular, so a plan
    # rebuilt from an identical Design has more, shorter walls than it started
    # with.)
    from floorplanner.design.verify import rebase   # late: verify imports this
    rebase(target)
    rebase_weld_baseline(scene)        # ...and the weld counter, for the same reason

    # 0413: the on-plan North arrow is not a serialized scene object -- rebuild
    # it from the window's `_site` now that the scene has been replaced.
    if win is not None and hasattr(win, "refresh_site_marker"):
        win.refresh_site_marker()

    if rep["openings_failed"]:
        msg = ("apply_design_to_scene: %d opening(s) could not be placed: %s"
               % (len(rep["openings_failed"]), "; ".join(rep["openings_failed"])))
        if strict:
            raise ValueError(msg)
        warnings.warn(msg, stacklevel=2)
    return scene


# ---------------------------------------------------------------------------
# 0283 -- RESTORE BY DIFFERENCE (Patrick: "go ahead with option A")
# ---------------------------------------------------------------------------
# An undo restores a whole document; `apply_design_to_scene` rebuilt the whole
# scene from it. `apply_design_difference` rebuilds only what differs between
# the document the scene shows and the one being restored, and says False --
# so the caller reloads in full, as before -- whenever it cannot be sure:
#
#   * anything outside the six blocks it understands differs (settings,
#     levels, groups, reference images, provenance ...);
#   * a vertex is shared between levels, or an unused vertex differs;
#   * groups exist and the walls, rooms or furnishings they could name differ.
#
# THE COMPARISON IS BY CONTENT, NOT BY ID: every walk renumbers the document's
# ids by geometry, so the same wall can be `w7` in one state and `w8` in the
# next. Records are compared with their ids removed and every reference
# (a wall's vertices, a room's outline vertices and walls, a dormer's host)
# replaced by what it refers to. Vertex SHARING is compared too -- each
# vertex's coordinates with the number of references it carries -- so a
# welded corner and two unwelded corners at the same point never compare
# equal. A spurious difference costs only a larger rebuild; a false equality
# would be wrong, which is why the rules above err towards the full reload.
#
# The unit of rebuild is the LEVEL for the coupled web (vertices, walls with
# their openings, rooms -- a corner is one shared object across all three),
# and the level for furnishings and for annotations; the roofs are rebuilt as
# one roofscape (a dormer names its host). Every item is built by the same
# helpers the full apply uses, so the two cannot build one differently.

_DIFF_WEB = ("vertices", "walls", "rooms")
_DIFF_KINDS = ("furnishings", "annotations", "roofs", "cameras")


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _web_by_level(doc):
    """`(by_level, orphans, shared, used)`: per level, the id-free canonical
    walls, rooms and vertex-sharing signature; the canonical unused
    vertices; the ids of vertices referenced from more than one level; and
    vertex id -> the levels referencing it."""
    vx = {v["id"]: v for v in doc.get("vertices", []) or []}

    def vkey(vid):
        v = vx.get(vid)
        return None if v is None else {k: x for k, x in v.items() if k != "id"}

    used, refs = {}, {}

    def note(vid, lv):
        used.setdefault(vid, set()).add(lv)
        refs[vid] = refs.get(vid, 0) + 1

    walls_by, wkey = {}, {}
    for w in doc.get("walls", []) or []:
        lv = w.get("level")
        note(w["v1"], lv)
        note(w["v2"], lv)
        rec = {k: x for k, x in w.items() if k not in ("id", "v1", "v2", "openings")}
        rec["v1"], rec["v2"] = vkey(w["v1"]), vkey(w["v2"])
        rec["openings"] = [{k: x for k, x in o.items() if k != "id"}
                           for o in w.get("openings") or []]
        c = _canon(rec)
        wkey[w["id"]] = c
        walls_by.setdefault(lv, []).append(c)
    rooms_by = {}
    for r in doc.get("rooms", []) or []:
        lv = r.get("level")

        def loop(edges, lv=lv):
            out = []
            for e in edges:
                note(e["v"], lv)
                d = {k: x for k, x in e.items() if k not in ("v", "wall")}
                d["v"] = vkey(e["v"])
                d["wall"] = wkey.get(e.get("wall")) if e.get("wall") else None
                out.append(d)
            return out
        rec = {k: x for k, x in r.items() if k not in ("id", "outline", "holes")}
        rec["outline"] = loop(r.get("outline") or [])
        rec["holes"] = [loop(h) for h in r.get("holes") or []]
        rooms_by.setdefault(lv, []).append(_canon(rec))
    sharing_by = {}
    for vid, lvs in used.items():
        if len(lvs) == 1:
            sharing_by.setdefault(next(iter(lvs)), []).append(_canon([vkey(vid), refs[vid]]))
    levels = set(walls_by) | set(rooms_by) | set(sharing_by)
    by_level = {lv: (sorted(walls_by.get(lv, [])), sorted(rooms_by.get(lv, [])),
                     sorted(sharing_by.get(lv, []))) for lv in levels}
    orphans = sorted(_canon(vkey(v)) for v in vx if v not in used)
    shared = {v for v, lvs in used.items() if len(lvs) > 1}
    return by_level, orphans, shared, used


def _records_by_level(doc, key):
    out = {}
    for rec in doc.get(key, []) or []:
        out.setdefault(rec.get("level"), []).append(
            _canon({k: x for k, x in rec.items() if k != "id"}))
    return {lv: sorted(v) for lv, v in out.items()}


def _roofs_canon(doc):
    roofs = doc.get("roofs", []) or []
    base = {r.get("id"): _canon({k: x for k, x in r.items() if k not in ("id", "host")})
            for r in roofs}
    return sorted(_canon([base[r.get("id")], base.get(r.get("host")) if r.get("host") else None])
                  for r in roofs)


def apply_design_difference(win, current, target) -> bool:
    """Make the scene of `win` -- which shows the document `current` -- show
    `target`, rebuilding only what differs. True when done; False when the
    difference is outside what this applies with certainty, and the caller
    must reload in full (`load_data`). Never partially done on False."""
    if not isinstance(current, dict) or not isinstance(target, dict):
        return False
    # 0296: a plan with DORMER WALLS reloads in FULL on undo. They are derived
    # from the dormer and re-minted on load, so the diff path -- which rebuilds a
    # level's wall web AND re-mints from the dormer -- would leave the restored
    # wall beside a fresh one (P4.5's "resurrected wall"). The full reload adopts
    # them (one per part); declining here is the discipline's "whenever unsure".
    if any(w.get("type") == "dormer"
           for doc in (current, target) for w in (doc.get("walls") or [])):
        return False
    for k in set(current) | set(target):
        if k in _DIFF_WEB or k in _DIFF_KINDS:
            continue
        if current.get(k) != target.get(k):
            return False
    cw, co, cshared, _ = _web_by_level(current)
    tw, to, tshared, tused = _web_by_level(target)
    if co != to or cshared or tshared:
        return False
    web = {lv for lv in set(cw) | set(tw) if cw.get(lv) != tw.get(lv)}
    cf, tf = _records_by_level(current, "furnishings"), _records_by_level(target, "furnishings")
    furn = {lv for lv in set(cf) | set(tf) if cf.get(lv) != tf.get(lv)}
    ca, ta = _records_by_level(current, "annotations"), _records_by_level(target, "annotations")
    ann = {lv for lv in set(ca) | set(ta) if ca.get(lv) != ta.get(lv)}
    cc, tc = _records_by_level(current, "cameras"), _records_by_level(target, "cameras")
    cam = {lv for lv in set(cc) | set(tc) if cc.get(lv) != tc.get(lv)}
    roofs = _roofs_canon(current) != _roofs_canon(target)
    if (current.get("groups") or target.get("groups")) and (web or furn):
        return False                    # a group names members by id
    if not (web or furn or ann or roofs or cam):
        return True
    scene = win.scene if not isinstance(win, QGraphicsScene) else win
    lname = {lv["id"]: lv.get("name", DEFAULT_FLOOR) for lv in target.get("levels") or []}
    rep = {"walls": 0, "rooms": 0, "furnishings": 0, "roofs": 0, "cameras": 0,
           "openings_failed": [], "unknown_furnishings": []}

    def remove(kinds, floor=None):
        for it in list(scene.items()):
            if (isinstance(it, kinds) and it.parentItem() is None and it.scene() is scene
                    and (floor is None or getattr(it, "floor", None) == floor)):
                scene.removeItem(it)

    for lv in web:
        floor = lname.get(lv, DEFAULT_FLOOR)
        remove((WallItem, RoomItem), floor)
        sub = {"vertices": [v for v in target.get("vertices", []) if tused.get(v["id"]) == {lv}],
               "walls": [w for w in target.get("walls", []) if w.get("level") == lv],
               "rooms": [r for r in target.get("rooms", []) if r.get("level") == lv]}
        pos, vmap, wmap = _build_walls(scene, sub, lname, rep)
        built = list(wmap.values())
        index = _WallIndex(scene)
        for w in built:
            w.rebuild(cascade=False, index=index)
        _compute_wall_junctions(scene, built)
        _build_rooms(scene, sub, pos, vmap, wmap, lname, rep)
    for lv in furn:
        remove(FurnishingItem, lname.get(lv, DEFAULT_FLOOR))
        _build_furnishings(scene, {"furnishings": [f for f in target.get("furnishings", [])
                                                   if f.get("level") == lv]}, lname, rep)
    if ann:
        from floorplanner.annotations import _AnnotationBase
        for lv in ann:
            remove(_AnnotationBase, lname.get(lv, DEFAULT_FLOOR))
            _build_annotations(scene, {"annotations": [a for a in target.get("annotations", []) or []
                                                       if a.get("level") == lv]}, lname)
    if cam:
        for lv in cam:
            remove(CameraItem, lname.get(lv, DEFAULT_FLOOR))
            _build_cameras(scene, {"cameras": [c for c in target.get("cameras", []) or []
                                               if c.get("level") == lv]}, lname, rep)
    if roofs:
        hold_roof_clips(scene, True)
        remove(RoofItem)
        hold_roof_clips(scene, False)
        _build_roofs(scene, target, lname, rep)
    if not isinstance(win, QGraphicsScene):
        win._sync_floor_state()
    from floorplanner.design.verify import rebase   # late: verify imports this
    rebase(win)
    rebase_weld_baseline(scene)
    if rep["openings_failed"]:
        warnings.warn("apply_design_difference: %d opening(s) could not be placed: %s"
                      % (len(rep["openings_failed"]), "; ".join(rep["openings_failed"])),
                      stacklevel=2)
    return True
