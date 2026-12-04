#!/usr/bin/env python3
"""
fp2pdf -- FloorPlanner v5 design JSON -> dimensioned floor-plan PDF,
formatted to a residential designer's transmittal spec:

  * one 11x17 (tabloid) landscape sheet per storey level
  * auto-selected standard architectural scale (1/4", 3/16", 1/8" ... = 1'-0")
  * walls drawn as face pairs with gray poche, broken at openings
  * door symbols (leaf + swing arc / slider panels), window glazing lines,
    every opening tagged with its WWHH size code
  * room labels: NAME / clear WxL size / ceiling height
  * dimension strings -- THE PLAN'S OWN, when it has drawn any (0268,
    Patrick: "when dimensioning is drawn on the plan, then render that
    dimension without the auto dimension feature"): each `dimension`
    annotation of the level as the screen draws it -- one thin line, a
    slash at each callout point, extension lines, the length in the plan's
    `dimension_units` -- and NO auto rows; otherwise the auto strings
    (arch ticks, whole-inch feet-inches text, grid-aware
    decluttering against the document's own wall_snap_in):
      row 1: features -- every wall endpoint (no openings -- 0128-ruling.md)
      row 2: overall, within the same row's own family (0130-ruling.md)
    on the bottom (x) and left (y) of the plan, for orthogonal walls; each
    off-axis angle family (45 degrees, 135 degrees, ...) gets its own lane
    outside the drawing, for rooms with `label.show_dimensions` on
    (0120-ruling.md)
  * text annotations and leaders (a text with an arrow, 0270), while the
    plan's Show > Annotations is on (0268)
  * title block: project, level, scale, date, wall-assembly note,
    dimension-reference note, an openings-not-dimensioned note,
    NOT FOR CONSTRUCTION

Dimension reference: WALL CENTERLINES (stated in the title block --
0129-ruling.md sec3(c), matching the document's own `area_basis:
centerline` convention). The receiving designer converts to their own
convention (e.g. stud-stud); wall assemblies are called out so that
conversion is deterministic.

Requires: reportlab  (pip install reportlab)

Usage:
    python fp2pdf.py design.json [-o out.pdf] [--title "Wiscaway Crest"]
        [--assembly-note "2x6 exterior / 2x4 interior, conventional framing"]
        [--level ID ...] [--set exterior=6.5 ...] [--include-concept]
        [--include-furnishings]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path


def _load_stdt_module():
    """`_stdt.py`, loaded BY PATH -- the leaf `0077-ruling.md` sec5 built so
    this file and `fp2dxf.py` share one loader instead of one execing the
    other (execing the whole 23KB `fp2dxf.py` just to reach its seven-line
    loader needed a `sys.modules` registration to satisfy ITS OWN
    `ConvertResult` `@dataclass` -- a coupling this leaf removes; `_stdt.py`
    has no dataclasses to trip over).

    Not `from floorplanner.export._stdt import ...`: importing ANY
    `floorplanner` submodule first runs `floorplanner/__init__.py`, which
    star-imports the whole Qt editor (`export/__init__.py`'s own
    docstring)."""
    path = Path(__file__).resolve().parent / "_stdt.py"
    spec = importlib.util.spec_from_file_location("_fp2pdf_stdt", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_default_thickness_cache = None


def _default_thickness() -> dict[str, float]:
    """THE NORMATIVE thickness table, read live from
    `floorplanner.design.validate` via `_stdt.py` -- REUSED, not
    transcribed (0072-ruling.md sec2(1): this file once shipped a THIRD
    wall-thickness table, disagreeing with the normative one in 4 of 7
    rows).

    LAZY, NOT MODULE SCOPE (0077-ruling.md sec5, the same shape the
    deferred `reportlab` import already has): nothing runs merely by
    importing this file. Cached after the first call within one process."""
    global _default_thickness_cache
    if _default_thickness_cache is None:
        _default_thickness_cache = _load_stdt_module().load_std_thickness()
    return _default_thickness_cache


PAGE = (17 * 72, 11 * 72)                     # 17x11 landscape, in points
MARGIN = 0.5 * 72
DIM_LANE = 0.30 * 72                          # per dimension row
TITLE_H = 0.85 * 72
SCALES = [1 / 48, 1 / 64, 1 / 96, 1 / 128, 1 / 192]   # in/in: 1/4",3/16",1/8",3/32",1/16"
SCALE_NAMES = {1 / 48: '1/4" = 1\'-0"', 1 / 64: '3/16" = 1\'-0"',
               1 / 96: '1/8" = 1\'-0"', 1 / 128: '3/32" = 1\'-0"',
               1 / 192: '1/16" = 1\'-0"'}

GRAY_POCHE = 0.82
GRAY_LT = 0.55
GRAY_PARTITION = 0.62   # 0365: a partition is a light, non-structural divider
                         # -- a faint dashed plan line, not a solid poche body
                         # (matches walls.py's own dashed on-screen treatment)
def _load_annot_module():
    """`_annot.py` -- the drawn dimensions' geometry and the ft-in label, a
    leaf shared with `fp2dxf.py` (0285), loaded BY PATH as `_stdt.py` is.
    Standard library only, so loading it at import runs nothing else."""
    path = Path(__file__).resolve().parent / "_annot.py"
    spec = importlib.util.spec_from_file_location("_fp2pdf_annot", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ANNOT = _load_annot_module()
#: 0268: a DRAWN dimension's geometry, in plan inches -- the screen's own
#: numbers, now kept once in `_annot.py` (0285)
DRAWN_TICK_IN = _ANNOT.DRAWN_TICK_IN
DRAWN_EXT_GAP_IN = _ANNOT.DRAWN_EXT_GAP_IN
ftin = _ANNOT.ftin


_stair_module_cache = None


def _stair_geometry():
    """`parametric/stair_geometry.py`, loaded BY PATH -- it imports only `math`
    and `dataclass`, so the PDF draws a stair from the SAME plan-symbol and
    stairwell engine the editor and the 3D viewer use, without importing the Qt
    editor package (see `_load_stdt_module` for why `from floorplanner...` is
    out). 0407."""
    global _stair_module_cache
    if _stair_module_cache is None:
        path = (Path(__file__).resolve().parent.parent
                / "parametric" / "stair_geometry.py")
        spec = importlib.util.spec_from_file_location("_fp2pdf_stair", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _stair_module_cache = mod
    return _stair_module_cache


def _legacy_stair_state(legacy):
    """A pre-0323 stair stores only flight / turn / direction. Map it to a
    minimal parametric state (the engine fills the rest from its defaults) so
    one code path draws both: a half flight that turns becomes an L, anything
    else a straight run."""
    st = {"direction": legacy.get("direction")
          if legacy.get("direction") in ("up", "down") else "up"}
    if legacy.get("flight") == "half" and legacy.get("turn") in ("left", "right"):
        st["type"] = "L"
        st["turn_deg"] = 90 if legacy.get("turn") == "right" else -90
    else:
        st["type"] = "straight"
    return st


def _stair_geom_and_plan(f, this_elev, all_elevs):
    """(geom, plan, normalized_state) for a stair furnishing `f`, or None when
    its state makes no drawable stair. `plan` is the natural-coords symbol
    primitives (rects / steps / line / label)."""
    sg = _stair_geometry()
    state = f.get("state") or {}
    if not sg.is_parametric_state(state):
        state = _legacy_stair_state(state)
    try:
        geom, _rise, _ok = sg.geometry_from_state(state, this_elev, all_elevs)
    except sg.StairError:
        return None
    if geom.tread_count < 1:
        return None
    return geom, sg.plan(geom), state


_STAIR_CUT_IN = 48.0   # the plan cutting plane, 4'-0" above the lower floor


def _stair_break_y(geom):
    """Natural-coords y on the FIRST flight where the plan break line sits --
    where the run rises to the cutting plane (`_STAIR_CUT_IN` above the lower
    floor), clamped to the middle of the flight so the break always reads. The
    first flight rises along +y from the origin, so this y also splits the run:
    the floor BELOW draws the whole stair with the break across it, the floor
    ABOVE only the top section (y >= this). None when the flight is too short."""
    try:
        run = geom.flights[0].run
    except (IndexError, AttributeError):
        return None
    if run <= 1e-6 or geom.riser_height <= 1e-6:
        return None
    yb = _STAIR_CUT_IN * geom.tread_depth / geom.riser_height
    return min(max(yb, run * 0.4), run * 0.75)


def _clip_rect_y(r, yb):
    """`(x, y, w, h)` kept to the part with y >= yb, or None if nothing left."""
    x, y, w, h = r
    ny = max(y, yb)
    nh = y + h - ny
    return (x, ny, w, nh) if nh > 1e-6 else None


def _clip_line_y(line, yb):
    """The sub-polyline of `line` with y >= yb, the crossing points inserted --
    the top section's travel line, for the DOWN arrow on the floor above."""
    out, prev = [], None
    for (x, y) in line:
        if prev is not None and (prev[1] < yb) != (y < yb) and y != prev[1]:
            t = (yb - prev[1]) / (y - prev[1])
            out.append((prev[0] + t * (x - prev[0]), yb))
        if y >= yb - 1e-9:
            out.append((x, y))
        prev = (x, y)
    return out


# -- wall fusion (0409): the PDF drew each wall as its own stroked rectangle, so
# a T / L / cross joint showed the inner rectangle edges as seams. The editor
# instead fills each wall's body (extended half a thickness into a joined end so
# the corner fills solid) and strokes its outline MINUS the neighbours' bodies.
# These pure-geometry helpers do the same without Qt or a polygon library.
def _seg_in_convex(a, b, poly, eps=0.1):
    """The sub-interval (t0, t1) of the segment a->b (t in [0, 1]) that lies
    STRICTLY inside convex polygon `poly` by at least `eps`, or None. Cyrus-Beck
    against each edge's inward half-plane; orientation is detected, so `poly` may
    wind either way. `eps` (inches) keeps an edge merely resting on a neighbour's
    boundary from counting as inside, so flush/collinear outlines aren't erased."""
    n = len(poly)
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1]
               for i in range(n))
    ccw = area >= 0.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for i in range(n):
        p0, p1 = poly[i], poly[(i + 1) % n]
        ex, ey = p1[0] - p0[0], p1[1] - p0[1]
        nlen = math.hypot(ex, ey)
        if nlen < 1e-9:
            continue
        # inward unit normal (interior to the LEFT of a CCW edge)
        if ccw:
            inx, iny = -ey / nlen, ex / nlen
        else:
            inx, iny = ey / nlen, -ex / nlen
        num = inx * (a[0] - p0[0]) + iny * (a[1] - p0[1])    # signed dist at t=0
        den = inx * dx + iny * dy
        # keep where num + t*den >= eps (strictly inside this half-plane)
        if abs(den) < 1e-12:
            if num < eps:
                return None
        else:
            t = (eps - num) / den
            if den > 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 >= t1:
                return None
    return (t0, t1) if t1 - t0 > 1e-9 else None


def _subtract_unit(holes):
    """[0, 1] minus the union of (t0, t1) `holes`, as a list of kept intervals."""
    hs = sorted((max(0.0, h[0]), min(1.0, h[1])) for h in holes if h and h[1] > h[0])
    kept, cur = [], 0.0
    for h0, h1 in hs:
        if h0 > cur + 1e-9:
            kept.append((cur, h0))
        cur = max(cur, h1)
    if cur < 1.0 - 1e-9:
        kept.append((cur, 1.0))
    return kept


def _dist_pt_seg(p, a, b):
    """Distance from point `p` to segment a->b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    dd = dx * dx + dy * dy
    if dd < 1e-12:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / dd))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


_furnishing_sizes_cache = None


def _furnishing_sizes() -> dict:
    """`{kind: (name, width_in, depth_in)}` from the bundled furnishing
    library (`assets/furnishings/manifest.json`), read BY PATH and cached --
    the same discipline `_default_thickness` uses for the wall table, and for
    the same reason: `floorplanner.catalog`, which owns this library, imports
    PyQt6 (`QtSvg`), and nothing in `export/` loads from `floorplanner` (the
    package's own docstring). Only the name and the true footprint are read;
    the PDF draws a reference footprint box, not the SVG symbol."""
    global _furnishing_sizes_cache
    if _furnishing_sizes_cache is None:
        path = (Path(__file__).resolve().parent.parent.parent
                / "assets" / "furnishings" / "manifest.json")
        out = {}
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            entries = []
        for ent in entries if isinstance(entries, list) else []:
            try:
                out[str(ent["id"])] = (str(ent.get("name", ent["id"])),
                                       float(ent["width_in"]),
                                       float(ent["depth_in"]))
            except (KeyError, TypeError, ValueError):
                continue
        _furnishing_sizes_cache = out
    return _furnishing_sizes_cache


_furnishing_svg_cache = None


def _furnishing_svg(kind):
    """The Path to a furnishing kind's plan SVG symbol (`assets/furnishings`),
    from the manifest, cached -- or None. Qt-free: the PDF parses the SVG itself
    (this module imports neither Qt nor floorplanner), so a furnishing prints as
    its real catalog symbol rather than a reference box."""
    global _furnishing_svg_cache
    if _furnishing_svg_cache is None:
        base = (Path(__file__).resolve().parent.parent.parent
                / "assets" / "furnishings")
        out = {}
        try:
            for ent in json.loads((base / "manifest.json").read_text(encoding="utf-8")):
                fn = ent.get("file")
                if fn:
                    out[str(ent["id"])] = base / fn
        except (OSError, ValueError, KeyError, TypeError):
            out = {}
        _furnishing_svg_cache = out
    return _furnishing_svg_cache.get(kind)


def _bez(pts, t):
    """de Casteljau: point at parameter t on the bezier of control `pts`."""
    while len(pts) > 1:
        pts = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
               for a, b in zip(pts, pts[1:], strict=False)]
    return pts[0]


def _svg_path_loops(d, n=8):
    """Flatten an SVG path `d` into point loops (one per M..Z), in viewBox
    coords. Handles M/L/H/V/C/Q/Z (absolute + relative); curves are sampled to
    `n` segments. Returns [] on an unsupported command (S/T/A/arc), so the rest
    of the symbol still draws."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE]-?\d+)?", d)
    loops, loop = [], []
    i, cx, cy, sx, sy, cmd = 0, 0.0, 0.0, 0.0, 0.0, None

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    try:
        while i < len(toks):
            if toks[i].isalpha():
                cmd = toks[i]
                i += 1
            rel, C = cmd.islower(), cmd.upper()
            if C == "M":
                if loop:
                    loops.append(loop)
                    loop = []
                x, y = num(), num()
                if rel:
                    x, y = x + cx, y + cy
                cx, cy = sx, sy = x, y
                loop.append((x, y))
                cmd = "l" if rel else "L"
            elif C == "L":
                x, y = num(), num()
                if rel:
                    x, y = x + cx, y + cy
                cx, cy = x, y
                loop.append((x, y))
            elif C == "H":
                x = num()
                cx = cx + x if rel else x
                loop.append((cx, cy))
            elif C == "V":
                y = num()
                cy = cy + y if rel else y
                loop.append((cx, cy))
            elif C in ("C", "Q"):
                k = 6 if C == "C" else 4
                v = [num() for _ in range(k)]
                if rel:
                    v = [v[j] + (cx if j % 2 == 0 else cy) for j in range(k)]
                ctrl = [(cx, cy)] + [(v[j], v[j + 1]) for j in range(0, k, 2)]
                for s in range(1, n + 1):
                    loop.append(_bez(ctrl, s / n))
                cx, cy = ctrl[-1]
            elif C == "Z":
                if loop:
                    loops.append(loop)
                    loop = []
                cx, cy = sx, sy
            else:
                return []                     # S/T/A: leave the path to the box
    except (IndexError, ValueError):
        return []
    if loop:
        loops.append(loop)
    return loops


def _svg_loops(tag, el, n=28):
    """A shape element -> (list of (x, y) point loops, is_closed) in viewBox
    coords, or (None, False). Circles/ellipses are sampled to `n` points."""
    g = el.get
    if tag == "rect":
        x, y = float(g("x", 0) or 0), float(g("y", 0) or 0)
        w, h = float(g("width", 0) or 0), float(g("height", 0) or 0)
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]], True
    if tag in ("circle", "ellipse"):
        cx, cy = float(g("cx", 0) or 0), float(g("cy", 0) or 0)
        rx = float(g("r", 0) or 0) if tag == "circle" else float(g("rx", 0) or 0)
        ry = rx if tag == "circle" else float(g("ry", 0) or 0)
        return [[(cx + rx * math.cos(2 * math.pi * k / n),
                  cy + ry * math.sin(2 * math.pi * k / n)) for k in range(n)]], True
    if tag == "line":
        return [[(float(g("x1", 0) or 0), float(g("y1", 0) or 0)),
                 (float(g("x2", 0) or 0), float(g("y2", 0) or 0))]], False
    if tag in ("polygon", "polyline"):
        nums = [float(v) for v in re.split(r"[\s,]+", g("points", "").strip()) if v]
        loop = list(zip(nums[0::2], nums[1::2], strict=False))
        return ([loop], tag == "polygon") if len(loop) >= 2 else (None, False)
    if tag == "path":
        loops = _svg_path_loops(g("d", ""))
        return (loops, True) if loops else (None, False)
    return None, False


def parse_code(code: str) -> tuple[float, float]:
    cut = 2 if len(code) == 4 else 3
    return float(code[:cut]), float(code[cut:])


STATION_TOL_IN = 1.0   # 0118-ruling.md sec2 step 1: the sheet's own resolution


def cluster_stations(values, tol: float = STATION_TOL_IN) -> list[float]:
    """Merge dimension stations closer than `tol` into their mean.

    0118-ruling.md sec2: a drifted wall's near-duplicate vertex used to mint
    its own station a fraction of an inch from a clean one, cramming a full
    dimension segment -- extension lines, ticks, a 45-rotated label -- into
    a sliver of the page (the "mess of dimensions on top of each other").
    After whole-inch labels, a segment under `tol` cannot be expressed on
    the sheet at all, so keeping it separate loses nothing the paper could
    say. Chains transitively: a run of stations each within `tol` of its
    predecessor collapses to one, even if the run's own span exceeds `tol`.
    """
    if not values:
        return []
    groups = [[values[0]]]
    for v in values[1:]:
        if v - groups[-1][-1] < tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


WALL_SNAP_DEFAULT_IN = 6.0   # floorplanner/config.py:WALL_SNAP_DEFAULT --
                               # not imported (config.py pulls in PyQt6),
                               # the same constraint _door_symbol's own
                               # vocabulary transcription already documents
GRID_TOL_IN = 0.1   # 0129-ruling.md sec3(a): how close counts as "on-grid"


def _on_grid(station: float, snap_in: float) -> bool:
    if snap_in <= 0:
        return False
    return abs(station - round(station / snap_in) * snap_in) <= GRID_TOL_IN


def grid_filter_stations(stations, snap_in: float) -> list[float]:
    """0129-ruling.md sec3(a): a second decluttering pass, after
    `cluster_stations`'s own 1" merge. When stations that survived
    clustering still sit closer together than the document's own grid
    step (`snap_in`, `wall_snap_in` read from the document -- "drop the
    ones that are fractions of an inch or not close to the grid"), the
    OFF-GRID one is dropped; a grid station is never dropped. An
    all-off-grid crowd keeps clustering's own mean, unchanged -- there is
    no grid station to prefer. Chains transitively, the same convention
    `cluster_stations` already uses."""
    if len(stations) < 2 or snap_in <= 0:
        return list(stations)
    groups = [[stations[0]]]
    for s in stations[1:]:
        if s - groups[-1][-1] < snap_in:
            groups[-1].append(s)
        else:
            groups.append([s])
    out = []
    for g in groups:
        on_grid = [s for s in g if _on_grid(s, snap_in)]
        out.append(sum(on_grid) / len(on_grid) if on_grid
                    else sum(g) / len(g))
    return out


def _rounded_stations(coords):
    """Nearest whole inch, per 0118-ruling.md sec2 step 2 -- computed once
    and shared by row 1's adjacent-pair differences and row 2's overall
    difference, so they telescope BY CONSTRUCTION (integer arithmetic, no
    compounding). Rounding each label independently -- `ftin(b - a)` on the
    raw stations -- does not: it is the classic drafting bug where the
    parts stop summing to the whole."""
    return [round(c) for c in coords]


def _door_symbol(kind: str, door_type) -> str | None:
    """Which PDF symbol a door/gate opening gets -- the vocabulary is
    `floorplanner/config.py:DOOR_TYPES`, drawn in the editor by
    `walls.py:_paint_door`, transcribed here rather than invented.
    Returns None for a non-door/gate kind (window/cased/pass-through,
    handled by `draw_opening`'s own fallback) and `"unknown"` for a
    `door_type` string outside the catalog -- D81's own finding is that
    `door_type == "sliding"` can never match any of these, so that string
    (and any other stray value) now falls through here, drawn as a generic
    swing but named in a warning, not silently absorbed."""
    if kind == "gate":
        return "swing"
    if kind != "door":
        return None
    dt = (door_type or "").upper()
    if dt in ("LH", "RH", ""):
        return "swing"
    if dt == "FRENCH":
        return "french"
    if dt == "BIFOLD":
        return "bifold"
    if dt == "POCKET":
        return "pocket"
    if dt == "SLIDER":
        return "slider"
    if dt == "DOORWAY":
        return "doorway"
    if dt.startswith("GARAGE"):
        return "garage"
    return "unknown"


FAMILY_ANGLE_TOL = 1.0   # deg -- 0120-ruling.md sec2 step 1's own
                          # near-cardinal bound, reused as the family
                          # clustering tolerance (0118's machinery, rotated)


def _wall_angle_deg(dx: float, dy: float) -> float:
    """A wall's orientation, undirected -- v1->v2 and v2->v1 read the same
    family, so the raw angle is folded into [0, 180)."""
    return math.degrees(math.atan2(dy, dx)) % 180.0


def _near_cardinal(angle_deg: float, tol: float = FAMILY_ANGLE_TOL) -> bool:
    """Within `tol` of horizontal OR vertical -- already covered by the X/Y
    rows (`_features()`'s own `abs(uy) < 1e-6` / `abs(ux) < 1e-6` tests), so
    0120-ruling.md sec2 step 1 excludes it from every angle family."""
    return (angle_deg <= tol or angle_deg >= 180.0 - tol
            or abs(angle_deg - 90.0) <= tol)


class Sheet:
    """One storey plan sheet. Plan coords in inches (y already flipped up);
    self.k = points per plan-inch."""

    def __init__(self, c, doc, level, thickness, include_concept, meta,
                 include_furnishings=False):
        self.c, self.doc, self.level = c, doc, level
        self.th, self.inc_concept, self.meta = thickness, include_concept, meta
        self.inc_furnishings = include_furnishings
        self.vx = {v["id"]: v for v in doc["vertices"]}
        self.rooms = {r["id"]: r for r in doc["rooms"]}
        self.walls = [w for w in doc["walls"] if w["level"] == level["id"]
                      and w["type"] not in ("fence", "hedge")]
        self.warnings = []
        # 0129-ruling.md sec3(a): read the DOCUMENT's own grid, not a
        # hardcoded 6 -- the default is only what config.py:WALL_SNAP_DEFAULT
        # already uses when a plan's settings block omits it.
        settings = doc.get("settings") or {}
        self.wall_snap_in = float(
            settings.get("wall_snap_in") or WALL_SNAP_DEFAULT_IN)
        # 0268: the level's annotations, and the plan's Show switches --
        # a hidden kind is not on the plan, so it is not on the sheet
        self.annotations = [a for a in (doc.get("annotations") or [])
                            if a.get("level") == level["id"]]
        self.show_annotations = bool(settings.get("show_annotations", True))
        self.show_dimensions = bool(settings.get("show_dimensions", True))
        self.dimension_units = settings.get("dimension_units", "ftin")
        # 0365: this level's furnishings, drawn as reference footprints only
        # when the export opts in (the transmittal to the architect is
        # structure, not furniture). Gathered regardless of the switch so
        # `draw_furnishings` is the only place that reads it.
        self.furnishings = [f for f in (doc.get("furnishings") or [])
                            if f.get("level") == level["id"]]
        self._frame()

    def warn(self, msg: str) -> None:
        # COLLECTED, NOT PRINTED -- `convert()` is a library call from a Qt
        # menu handler as well as the CLI, same shape as fp2dxf.py's
        # `Ctx.warn` (this file's own sibling).
        self.warnings.append(msg)

    # ---------- setup ----------
    def pt(self, vid):
        v = self.vx[vid]
        return float(v["x"]), -float(v["y"])

    def wall_t(self, w):
        return float(w.get("thickness_in") or self.th[w["type"]])

    def is_concept(self, w):
        sides = [s for s in (w.get("left"), w.get("right")) if s]
        return bool(sides) and all(
            self.rooms[s]["category"] == "concept" for s in sides
            if s in self.rooms)

    def _frame(self):
        xs, ys = [], []
        for w in self.walls:
            if self.is_concept(w) and not self.inc_concept:
                continue
            t2 = self.wall_t(w) / 2
            for vid in (w["v1"], w["v2"]):
                x, y = self.pt(vid)
                xs += [x - t2, x + t2]
                ys += [y - t2, y + t2]
        for d in self.drawn_dims():           # 0268: the drawn dimension lines are plan too
            for x, y in d["page_pts"]:
                xs.append(x)
                ys.append(y)
        if self.show_annotations:             # 0270: a leader's two ends as well
            for ann in self.annotations:
                if ann.get("kind") == "leader":
                    for pt in (ann["pos"], ann.get("p2") or ann["pos"]):
                        xs.append(float(pt[0]))
                        ys.append(-float(pt[1]))
        self.bx0, self.bx1 = min(xs), max(xs)
        self.by0, self.by1 = min(ys), max(ys)
        w_in, h_in = self.bx1 - self.bx0, self.by1 - self.by0
        avail_w = PAGE[0] - 2 * MARGIN - 3 * DIM_LANE
        avail_h = PAGE[1] - 2 * MARGIN - TITLE_H - 3 * DIM_LANE
        self.k = None
        for s in SCALES:
            if w_in * s * 72 <= avail_w and h_in * s * 72 <= avail_h:
                self.k = s * 72
                self.scale_name = SCALE_NAMES[s]
                break
        if self.k is None:                       # fit-to-page fallback
            self.k = min(avail_w / w_in, avail_h / h_in)
            self.scale_name = "NTS"
        # plan origin -> page: center in available area, left+bottom lanes
        px = MARGIN + 3 * DIM_LANE + (avail_w - w_in * self.k) / 2
        py = MARGIN + TITLE_H + 3 * DIM_LANE + (avail_h - h_in * self.k) / 2
        self.ox = px - self.bx0 * self.k
        self.oy = py - self.by0 * self.k

    def X(self, x):  return self.ox + x * self.k
    def Y(self, y):  return self.oy + y * self.k

    # ---------- drawing primitives ----------
    def line(self, x1, y1, x2, y2, w=0.7, gray=0.0, dash=None):
        c = self.c
        c.saveState()
        c.setLineWidth(w)
        c.setStrokeGray(gray)
        if dash:
            c.setDash(dash)
        c.line(self.X(x1), self.Y(y1), self.X(x2), self.Y(y2))
        c.restoreState()

    def text(self, x, y, s, size=7, rot=0.0, bold=False, gray=0.0,
             center=True):
        c = self.c
        c.saveState()
        c.translate(self.X(x), self.Y(y))
        c.rotate(rot)
        c.setFillGray(gray)
        font = "Helvetica-Bold" if bold else "Helvetica"
        c.setFont(font, size)
        w = c.stringWidth(s, font, size)
        c.drawString(-w / 2 if center else 0, -size * 0.36 if center else 0, s)
        c.restoreState()
        return self.c.stringWidth(s, font, size)

    # ---------- walls & openings ----------
    def opening_span(self, w, op, L):
        wd, _ = parse_code(op["code"])
        off = float(op["anchor"]["offset_in"])
        frm = op["anchor"]["from"]
        if frm == "v1":
            s0 = off
        elif frm == "v2":
            s0 = L - off - wd
        else:
            s0 = L / 2 + off - wd / 2
        return max(0.0, s0), min(L, s0 + wd)

    # -- wall geometry helpers (0409) ----------------------------------------
    def _wall_pt(self, g, s, side):
        """Plan point at station `s` along wall `g`'s centreline, offset `side`
        (+1 / -1) by its half-thickness."""
        return (g["p1"][0] + g["ux"] * s + g["nx"] * g["t2"] * side,
                g["p1"][1] + g["uy"] * s + g["ny"] * g["t2"] * side)

    def _wall_quad(self, g, s0, s1):
        return [self._wall_pt(g, s0, 1), self._wall_pt(g, s1, 1),
                self._wall_pt(g, s1, -1), self._wall_pt(g, s0, -1)]

    def _end_joined(self, pt, g, solids):
        """True when wall end `pt` meets another solid wall (a shared corner or a
        T onto its body) -- then the end extends half a thickness to fill solid,
        as the editor's `_joined_at` does."""
        return any(o is not g
                   and _dist_pt_seg(pt, o["p1"], o["p2"]) <= o["t2"] + 0.5
                   for o in solids)

    def _wall_fill_spans(self, g):
        """The (a, b) stations of a wall's poche pieces (between its openings),
        the first and last extended into a joined end."""
        cuts = [0.0]
        for (s0, s1), _ in g["spans"]:
            cuts += [s0, s1]
        cuts.append(g["L"])
        out = []
        for i in range(0, len(cuts) - 1, 2):
            a, b = cuts[i], cuts[i + 1]
            if i == 0:
                a -= g.get("ext1", 0.0)
            if i == len(cuts) - 2:
                b += g.get("ext2", 0.0)
            if b - a > 1e-9:
                out.append((a, b))
        return out

    def _stroke_wall_edge(self, e0, e1, quads, skip):
        """Stroke segment e0->e1 except the parts inside another wall body
        (`quads`, skipping index `skip`) -- the fused network's outer line."""
        holes = [iv for j, q in enumerate(quads) if j != skip
                 and (iv := _seg_in_convex(e0, e1, q)) is not None]
        dx, dy = e1[0] - e0[0], e1[1] - e0[1]
        for s0, s1 in _subtract_unit(holes) if holes else [(0.0, 1.0)]:
            self.line(e0[0] + s0 * dx, e0[1] + s0 * dy,
                      e0[0] + s1 * dx, e0[1] + s1 * dy, w=0.9, gray=0.0)

    def draw_walls(self):
        c = self.c
        solids, faints, openings = [], [], []
        for w in self.walls:
            concept = self.is_concept(w)
            if concept and not self.inc_concept:
                continue
            # A PARTITION divides rooms in plan but is NOT printed on the
            # transmittal (Patrick, 2026-12): a non-structural divider, like a
            # beam, and the plan set is structure. Skipped entirely.
            if w.get("type") == "partition":
                continue
            p1, p2 = self.pt(w["v1"]), self.pt(w["v2"])
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            L = math.hypot(dx, dy)
            if L < 1e-9:
                continue
            ux, uy = dx / L, dy / L
            spans = sorted((self.opening_span(w, op, L), op)
                           for op in (w.get("openings") or []))
            g = {"p1": p1, "p2": p2, "ux": ux, "uy": uy, "nx": -uy, "ny": ux,
                 "t2": self.wall_t(w) / 2, "L": L, "spans": spans}
            (faints if concept else solids).append(g)
            for (s0, s1), op in spans:
                openings.append((op, p1, ux, uy, -uy, ux, g["t2"], s0, s1,
                                 bool(w.get("left"))))

        # extend each solid end that joins another solid wall, so corners fill
        for g in solids:
            g["ext1"] = g["t2"] if self._end_joined(g["p1"], g, solids) else 0.0
            g["ext2"] = g["t2"] if self._end_joined(g["p2"], g, solids) else 0.0
            g["quad"] = self._wall_quad(g, -g["ext1"], g["L"] + g["ext2"])
        quads = [g["quad"] for g in solids]

        # FILL: every wall body (no stroke) -> one continuous poche, no seams
        c.saveState()
        c.setFillGray(GRAY_POCHE)
        for g in solids:
            for a, b in self._wall_fill_spans(g):
                poly = self._wall_quad(g, a, b)
                p = c.beginPath()
                p.moveTo(self.X(poly[0][0]), self.Y(poly[0][1]))
                for q in poly[1:]:
                    p.lineTo(self.X(q[0]), self.Y(q[1]))
                p.close()
                c.drawPath(p, stroke=0, fill=1)
        c.restoreState()

        # STROKE: each body's outline minus the neighbours' bodies
        for gi, g in enumerate(solids):
            for a, b in self._wall_fill_spans(g):
                poly = self._wall_quad(g, a, b)
                for e0, e1 in zip(poly, poly[1:] + poly[:1], strict=True):
                    self._stroke_wall_edge(e0, e1, quads, gi)

        # CONCEPT walls: a faint dashed outline, no fill, not fused
        for g in faints:
            for a, b in self._wall_fill_spans(g):
                poly = self._wall_quad(g, a, b)
                c.saveState()
                c.setStrokeGray(GRAY_LT)
                c.setDash([3, 2])
                c.setLineWidth(0.9)
                p = c.beginPath()
                p.moveTo(self.X(poly[0][0]), self.Y(poly[0][1]))
                for q in poly[1:]:
                    p.lineTo(self.X(q[0]), self.Y(q[1]))
                p.close()
                c.drawPath(p, stroke=1, fill=0)
                c.restoreState()

        for op, p1, ux, uy, nx, ny, t2, s0, s1, left in openings:
            self._host_wall_left = left
            self.draw_opening(op, p1, ux, uy, nx, ny, t2, s0, s1)

    def draw_opening(self, op, p1, ux, uy, nx, ny, t2, s0, s1):
        wd = s1 - s0
        mid = (s0 + s1) / 2
        kind = op["kind"]

        def A(s, d):   # point at station s, offset d from centerline
            return (p1[0] + ux * s + nx * d, p1[1] + uy * s + ny * d)

        def rect(sa, da, sb, db, w=0.7, dash=None):
            pts = [A(sa, da), A(sb, da), A(sb, db), A(sa, db)]
            for a, b in zip(pts, pts[1:] + pts[:1], strict=True):
                self.line(*a, *b, w=w, dash=dash)

        def leaf(hinge_s, radius, direction, sgn):
            """One swing leaf + quarter-circle arc, hinged at `hinge_s`.
            `direction` = +1 if the jamb it swings toward sits at a HIGHER
            station, -1 if lower. Reference: `walls.py:_paint_door`'s
            `_swing_arc` -- same shape (hinge -> perpendicular open-leaf
            tip, arc back to the jamb), this file's own coordinate frame."""
            hx, hy = A(hinge_s, 0)
            jx, jy = A(hinge_s + direction * radius, 0)
            lx, ly = hx + nx * radius * sgn, hy + ny * radius * sgn
            self.line(hx, hy, lx, ly, w=0.8)
            a_leaf = math.degrees(math.atan2(ly - hy, lx - hx))
            a_jamb = math.degrees(math.atan2(jy - hy, jx - hx))
            if (a_leaf - a_jamb) % 360.0 <= 180.0:
                start, ext = a_jamb, (a_leaf - a_jamb) % 360.0
            else:
                start, ext = a_leaf, (a_jamb - a_leaf) % 360.0
            c = self.c
            c.saveState()
            c.setLineWidth(0.5)
            c.arc(self.X(hx - radius), self.Y(hy - radius),
                  self.X(hx + radius), self.Y(hy + radius), start, ext)
            c.restoreState()

        # jamb lines closing the wall poche
        for s in (s0, s1):
            a, b = A(s, t2), A(s, -t2)
            self.line(*a, *b, w=0.9)

        symbol = _door_symbol(kind, op.get("door_type"))
        if symbol is None:                           # window / cased / pass
            for d in (t2 * 0.25, -t2 * 0.25):
                self.line(*A(s0, d), *A(s1, d), w=0.6)
            if kind == "window":
                self.line(*A(mid, t2 * 0.25), *A(mid, -t2 * 0.25), w=0.6)
        else:
            if symbol == "unknown":
                self.warn(f"opening {op.get('code')}: unrecognized "
                          f"door_type {op.get('door_type')!r}, drawn as a "
                          f"generic swing")
            hinge = op.get("hinge") if op.get("hinge") in ("v1", "v2") else "v1"
            swing = op.get("swings_toward")
            if swing not in ("left", "right"):
                # default: swing toward whichever side of the wall has a
                # room (Qt-left maps to geometric left under the y-flip)
                swing = "left" if self._host_wall_left else "right"
            sgn = 1.0 if swing == "left" else -1.0
            if symbol in ("swing", "unknown"):
                if hinge == "v1":
                    leaf(s0, wd, 1.0, sgn)
                else:
                    leaf(s1, wd, -1.0, sgn)
            elif symbol == "french":
                leaf(s0, wd / 2, 1.0, sgn)
                leaf(s1, wd / 2, -1.0, sgn)
            elif symbol == "bifold":
                face_d = sgn * t2
                rise = sgn * 0.35 * wd
                for a, m, b in ((s0, s0 + 0.25 * wd, mid),
                                (mid, s0 + 0.75 * wd, s1)):
                    self.line(*A(a, face_d), *A(m, face_d + rise), w=0.8)
                    self.line(*A(m, face_d + rise), *A(b, face_d), w=0.8)
            elif symbol == "pocket":
                # dashed panel slid INTO the wall run before s0, plus the
                # short solid stub still visible at the opening's near half
                rect(s0 - wd, -t2 + 0.75, s0, t2 - 0.75, w=0.7, dash=[3, 2])
                rect(s0, -t2 / 3, mid, t2 / 3, w=0.8)
            elif symbol == "slider":
                pw = 0.55 * wd
                rect(s0, -0.70 * t2, s0 + pw, -0.10 * t2, w=0.8)
                rect(s1 - pw, 0.10 * t2, s1, 0.70 * t2, w=0.8)
            elif symbol == "doorway":
                for d in (t2, -t2):
                    self.line(*A(s0, d), *A(s1, d), w=0.6, dash=[3, 2])
            elif symbol == "garage":
                _wd_code, h = parse_code(op["code"])
                rect(s0, -t2 * 0.25, s1, t2 * 0.25, w=0.8)
                depth = sgn * min(h, 96.0)
                y0 = sgn * t2
                rect(s0, y0, s1, y0 + depth, w=0.6, dash=[3, 2])
                if (op.get("door_type") or "").upper() == "GARAGE-2":
                    self.line(*A(mid, y0), *A(mid, y0 + depth), w=0.6,
                              dash=[3, 2])

        rot = math.degrees(math.atan2(uy, ux))
        if rot > 90 or rot <= -90:
            rot += 180
        tx, ty = A(mid, t2 + 8.0 / self.k)               # 8 pt off face
        self.text(tx, ty, op["code"], size=6, rot=rot)

    # ---------- rooms ----------
    def draw_rooms(self):
        for room in self.doc["rooms"]:
            if room["level"] != self.level["id"]:
                continue
            if room["category"] == "concept" and not self.inc_concept:
                continue
            pts = [self.pt(e["v"]) for e in room["outline"]]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            # clear size for axis-aligned rectangles: centerline bbox
            # minus half-thickness of each bounding wall
            name = room["name"].upper()
            lines = [(name, 9, True)]
            if len(pts) == 4 and self._axis_aligned(pts):
                w_clear, h_clear = self._clear_dims(room, xs, ys)
                lines.append((f"{ftin(w_clear)} x {ftin(h_clear)}", 7, False))
            clg = (room.get("properties") or {}).get("ceiling_height_in") \
                or self.level.get("height_in")
            if clg:
                lines.append((f"CLG {ftin(float(clg))}", 6, False))
            if room.get("area_accounting") == "unconditioned":
                lines.append(("UNCONDITIONED", 5.5, False))
            lh = 12.0 / self.k                      # 12 pt in plan inches
            yy = cy + (len(lines) - 1) * lh / 2
            for i, (s, size, bold) in enumerate(lines):
                self.text(cx, yy - i * lh, s,
                          size=size, bold=bold,
                          gray=GRAY_LT if room["category"] == "concept"
                          else 0.0)

    @staticmethod
    def _axis_aligned(pts):
        for i in range(4):
            a, b = pts[i], pts[(i + 1) % 4]
            if abs(a[0] - b[0]) > 1e-6 and abs(a[1] - b[1]) > 1e-6:
                return False
        return True

    def _clear_dims(self, room, xs, ys):
        wmap = {}
        for w in self.walls:
            wmap[frozenset((w["v1"], w["v2"]))] = w
        # half-thickness per edge orientation
        sub_x, sub_y = [0.0, 0.0], [0.0, 0.0]   # [min-side, max-side]
        n = len(room["outline"])
        for i, e in enumerate(room["outline"]):
            if e.get("wall") is None:
                continue
            v1 = e["v"]
            v2 = room["outline"][(i + 1) % n]["v"]
            w = wmap.get(frozenset((v1, v2)))
            if not w:
                continue
            t2 = self.wall_t(w) / 2
            a, b = self.pt(v1), self.pt(v2)
            if abs(a[0] - b[0]) < 1e-6:          # vertical edge
                side = 0 if abs(a[0] - min(xs)) < 1e-6 else 1
                sub_x[side] = max(sub_x[side], t2)
            else:                                 # horizontal edge
                side = 0 if abs(a[1] - min(ys)) < 1e-6 else 1
                sub_y[side] = max(sub_y[side], t2)
        return (max(xs) - min(xs) - sub_x[0] - sub_x[1],
                max(ys) - min(ys) - sub_y[0] - sub_y[1])

    # ---------- furnishings (0365) ----------
    def draw_furnishings(self):
        """Each furnishing on this level drawn as its REAL CATALOG SYMBOL -- the
        same top-view the canvas shows (`assets/furnishings`), at true scale,
        `pos` and `rotation` -- when the export opts in. NO name / size callout
        and no item annotation: the symbol speaks for itself and the plan set
        stays readable (Patrick, 2026-12). A furnishing whose symbol cannot be
        parsed (or a kind not in the catalog) falls back to a light dashed
        footprint box.

        0406: a furnishing whose `print_pdf` is False (the context menu's
        "Print in PDF" toggle, on by default) is skipped here -- it still shows
        on the canvas, just not on this sheet."""
        if not self.inc_furnishings:
            return
        sizes = _furnishing_sizes()
        for f in self.furnishings:
            if not f.get("print_pdf", True):   # 0406: per-item PDF opt-out
                continue
            kind = f.get("kind")
            known = sizes.get(kind)
            if known is None:
                self.warn(f"furnishing {kind!r}: not in the catalog, drawn "
                          f"at a nominal 24x24 footprint box")
                w_in, d_in = 24.0, 24.0
            else:
                _name, w_in, d_in = known
            try:
                px, py = float(f["pos"][0]), float(f["pos"][1])
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            theta = math.radians(float(f.get("rotation", 0.0) or 0.0))
            if kind == "stairs" and self._draw_stair(f, px, py, theta):
                continue                        # 0407: real geometry, UP arrow
            if self._draw_symbol(kind, px, py, theta, w_in, d_in):
                continue
            # fallback: a light dashed footprint box, no label
            cos_t, sin_t = math.cos(theta), math.sin(theta)

            def to_plan(lx, ly, cos_t=cos_t, sin_t=sin_t, px=px, py=py):
                return px + lx * cos_t - ly * sin_t, -(py + lx * sin_t + ly * cos_t)

            corners = [to_plan(lx, ly) for lx, ly in
                       ((-w_in / 2, -d_in / 2), (w_in / 2, -d_in / 2),
                        (w_in / 2, d_in / 2), (-w_in / 2, d_in / 2))]
            for (ax, ay), (bx, by) in zip(
                    corners, corners[1:] + corners[:1], strict=True):
                self.line(ax, ay, bx, by, w=0.5, gray=0.45, dash=[2, 2])
        self._draw_stair_projections()       # 0407: stairs from the level below

    def _draw_symbol(self, kind, px, py, theta, w_in, d_in):
        """Draw the furnishing's catalog SVG symbol at (`px`, `py`), rotated by
        `theta` radians, its viewBox (inches) scaled to `w_in` x `d_in`. The
        y-flip and rotation match the plan frame `pt()` uses. Returns True when
        something was drawn, False to fall back to a footprint box."""
        svg = _furnishing_svg(kind)
        if svg is None or not svg.is_file():
            return False
        try:
            root = ET.parse(str(svg)).getroot()
        except (ET.ParseError, OSError, ValueError):
            return False
        try:
            vb = root.get("viewBox")
            if vb:
                _ox, _oy, vw, vh = (float(v) for v in re.split(r"[\s,]+", vb.strip()))
            else:
                vw, vh = float(root.get("width", w_in)), float(root.get("height", d_in))
        except (ValueError, TypeError):
            return False
        if vw <= 0 or vh <= 0:
            return False
        from reportlab.lib.colors import HexColor
        skx, sky = w_in / vw, d_in / vh          # viewBox units -> real inches
        cos_t, sin_t = math.cos(theta), math.sin(theta)

        def tx(ux, uy):
            lx, ly = (ux - vw / 2.0) * skx, (uy - vh / 2.0) * sky
            return (self.X(px + lx * cos_t - ly * sin_t),
                    self.Y(-(py + lx * sin_t + ly * cos_t)))

        def col(s):
            s = (s or "").strip().lower()
            if not s or s in ("none", "transparent") or not s.startswith("#"):
                return None
            try:
                return HexColor(s)
            except (ValueError, TypeError):
                return None

        c, drew = self.c, False
        for el in root.iter():
            loops, closed = _svg_loops(el.tag.rsplit("}", 1)[-1], el)
            if not loops:
                continue
            fc = col(el.get("fill", "none"))
            sc = col(el.get("stroke"))
            if fc is None and sc is None:
                continue
            c.saveState()
            if fc is not None:
                c.setFillColor(fc)
            if sc is not None:
                c.setStrokeColor(sc)
                c.setLineWidth(0.5)
            for loop in loops:
                if len(loop) < 2:
                    continue
                p = c.beginPath()
                p.moveTo(*tx(*loop[0]))
                for ux, uy in loop[1:]:
                    p.lineTo(*tx(ux, uy))
                if closed:
                    p.close()
                c.drawPath(p, fill=1 if (fc is not None and closed) else 0,
                           stroke=1 if sc is not None else 0)
                drew = True
            c.restoreState()
        return drew

    # ---------- stairs (0407) ----------
    def _level_elev(self, level_id):
        for lv in self.doc.get("levels") or []:
            if lv.get("id") == level_id:
                try:
                    return float(lv.get("elevation_in") or 0.0)
                except (TypeError, ValueError):
                    return 0.0
        return 0.0

    def _all_level_elevs(self):
        out = []
        for lv in self.doc.get("levels") or []:
            try:
                out.append(float(lv.get("elevation_in") or 0.0))
            except (TypeError, ValueError):
                pass
        return out

    def _draw_stair(self, f, px, py, theta, *, project=False):
        """Draw a stair furnishing from its REAL geometry (0407) -- the flights,
        the tread lines, and the travel arrow pointing the CORRECT way (the
        catalog SVG's arrow is fixed, so it printed backwards), with a break
        line across the first flight at the cutting plane. `project=True` draws
        it on the level ABOVE as a DOWN arrow over a dashed stairwell cutout,
        showing only the TOP SECTION (down to the break), so a stair placed once
        reads on both floors. Returns True when it drew, False to fall back to
        the catalog symbol."""
        info = _stair_geom_and_plan(f, self._level_elev(f.get("level")),
                                    self._all_level_elevs())
        if info is None:
            return False
        geom, pl, state = info
        cx = (geom.bbox[0] + geom.bbox[2]) / 2.0
        cy = (geom.bbox[1] + geom.bbox[3]) / 2.0
        cos_t, sin_t = math.cos(theta), math.sin(theta)

        def Pl(lx, ly):            # already-centred coords -> plan (x, y), flipped
            return (px + lx * cos_t - ly * sin_t,
                    -(py + lx * sin_t + ly * cos_t))

        def P(nx, ny):             # natural coords -> plan
            return Pl(nx - cx, ny - cy)

        def seg(a, b, **kw):
            self.line(a[0], a[1], b[0], b[1], **kw)

        going_down = project or state.get("direction") == "down"
        rect_w = 0.5 if project else 0.7
        rect_g = GRAY_LT if project else 0.0
        rect_dash = [3, 2] if project else None
        ink = 0.2 if project else 0.0
        # the break line splits the first flight at the cutting plane. The floor
        # ABOVE shows only the TOP SECTION (y >= yb); the floor below the whole
        # run with the break drawn across it (0407).
        yb = _stair_break_y(geom)
        rects, steps, line = pl["rects"], pl["steps"], pl["line"]
        if project and yb is not None:
            rects = [r for r in (_clip_rect_y(r, yb) for r in rects) if r]
            steps = [s for s in steps if min(s[1], s[3]) >= yb - 1e-6]
            clipped = _clip_line_y(line, yb)
            line = clipped if len(clipped) >= 2 else line
        # the flights + landing outline
        for (rx, ry, rw, rh) in rects:
            cs = [P(rx, ry), P(rx + rw, ry), P(rx + rw, ry + rh), P(rx, ry + rh)]
            for a, b in zip(cs, cs[1:] + cs[:1], strict=True):
                seg(a, b, w=rect_w, gray=rect_g, dash=rect_dash)
        # the lines between treads
        for (x1, y1, x2, y2) in steps:
            seg(P(x1, y1), P(x2, y2), w=0.4, gray=0.6 if project else 0.35,
                dash=[2, 2] if project else None)
        # the floor opening (the stairwell), only on the level above
        if project:
            _rise, quads = _stair_geometry().stairwell(
                state, self._level_elev(f.get("level")), self._all_level_elevs())
            for q in quads:
                pts = [Pl(x, y) for x, y in q]
                for a, b in zip(pts, pts[1:] + pts[:1], strict=True):
                    seg(a, b, w=0.8, gray=0.1)
        # the break line -- two parallel diagonals across the first flight
        if yb is not None:
            wdt = geom.stair_width
            slant = min(geom.tread_depth * 0.7, wdt * 0.5)
            gap = min(geom.tread_depth * 0.35, 3.0)
            for off in (-gap / 2.0, gap / 2.0):
                seg(P(0.0, yb - slant / 2.0 + off),
                    P(wdt, yb + slant / 2.0 + off), w=0.7, gray=ink)
        # the travel arrow -- foot to head, reversed when going down
        pts = [P(x, y) for x, y in line]
        if going_down:
            pts = pts[::-1]
        for a, b in zip(pts[:-1], pts[1:], strict=False):
            seg(a, b, w=1.0, gray=ink)
        if len(pts) >= 2:
            hx, hy = pts[-1]
            ang = math.atan2(hy - pts[-2][1], hx - pts[-2][0])
            for da in (math.radians(150), math.radians(-150)):
                seg((hx, hy), (hx + 7.0 * math.cos(ang + da),
                               hy + 7.0 * math.sin(ang + da)), w=1.0, gray=ink)
        lx, ly = P(*pl["label"])
        self.text(lx, ly, "DN" if going_down else "UP", size=7, bold=True,
                  gray=ink, center=False)
        return True

    def _draw_stair_projections(self):
        """On this sheet, draw the stairwell of every stair that stands on the
        level immediately below -- its DOWN view and dashed cutout, so one stair
        shows on both floors (0407). Honours the per-item Print-in-PDF flag."""
        if not self.inc_furnishings:
            return
        here = self._level_elev(self.level["id"])
        below_id, best = None, None
        for lv in self.doc.get("levels") or []:
            e = self._level_elev(lv.get("id"))
            if lv.get("id") != self.level["id"] and e < here - 1e-6:
                if best is None or e > best:
                    best, below_id = e, lv.get("id")
        if below_id is None:
            return
        for f in self.doc.get("furnishings") or []:
            if (f.get("kind") != "stairs" or f.get("level") != below_id
                    or not f.get("print_pdf", True)):
                continue
            try:
                px, py = float(f["pos"][0]), float(f["pos"][1])
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            theta = math.radians(float(f.get("rotation", 0.0) or 0.0))
            self._draw_stair(f, px, py, theta, project=True)

    # ---------- dimensions ----------
    def _features(self):
        """Wall endpoints ONLY -- no opening centrelines. 0128-ruling.md
        sec1, global and explicit: "drop the doors, opening and windows
        from the callouts for the PDF. This will be the reference that
        will be sent to the architect who will redraw those windows and
        doors." Openings still DRAW (symbols + W/H tags); only the
        dimension STATIONS drop them, here and in the angled lanes
        (`_lane_geometry`).

        NEAR-CARDINAL WALLS ONLY -- 0130-ruling.md sec1: "a wall
        contributes stations only to the row family matching its own
        angle." A 45/135 wall's endpoints go to its own lane
        (`_angled_families`/`_lane_geometry`) and nowhere else; a shared
        corner between an orthogonal and an angled wall still appears in
        both, but once from EACH wall, not by this loop double-counting
        one. Withdraws 0119-ruling.md sec2's "corner stations" bullet.

        Then `cluster_stations` (0118) and `grid_filter_stations`
        (0129 sec3(a)) -- the document's own grid step declutters what
        1" clustering alone still leaves crowded."""
        fx, fy = set(), set()
        for w in self.walls:
            if self.is_concept(w):
                continue
            p1, p2 = self.pt(w["v1"]), self.pt(w["v2"])
            angle = _wall_angle_deg(p2[0] - p1[0], p2[1] - p1[1])
            if not _near_cardinal(angle):
                continue
            for p in (p1, p2):
                fx.add(round(p[0], 3))
                fy.add(round(p[1], 3))
        fx = grid_filter_stations(cluster_stations(sorted(fx)), self.wall_snap_in)
        fy = grid_filter_stations(cluster_stations(sorted(fy)), self.wall_snap_in)
        return fx, fy

    def dim_row_along(self, ext_pairs, station_pts, labels, rot_deg):
        """One dimension string -- extension lines, the row line + arch
        ticks, and labels -- shared by the two orthogonal rows and (a
        later, angled-lane tranche). 0119-ruling.md sec3: "the same
        routine with the axis baked in... one generalisation, not a
        third copy." Entirely in PAGE POINTS; a caller does its own
        plan-to-page projection (the near-drawing gaps and overshoot are
        the one part that genuinely differs per row, not the part named
        as triplicated).

        `ext_pairs`: [(start_pt, end_pt), ...], one per station, drawn
        as-is. `station_pts`: the row-line points themselves, ticked and
        connected. `labels`: len(station_pts) - 1 strings, one per
        adjacent pair. `rot_deg`: text rotation, already flipped upright
        by the caller -- the same one-line idiom `draw_opening` and
        `draw_extras` use for their own labels."""
        if len(station_pts) < 2:
            return
        c = self.c
        for start, end in ext_pairs:
            c.saveState()
            c.setLineWidth(0.4)
            c.setStrokeGray(0.25)
            c.line(start[0], start[1], end[0], end[1])
            c.restoreState()
        c.saveState()
        c.setLineWidth(0.5)
        (x0, y0), (x1, y1) = station_pts[0], station_pts[-1]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        c.line(x0 - 4 * ux, y0 - 4 * uy, x1 + 4 * ux, y1 + 4 * uy)
        for px, py in station_pts:                # arch ticks
            c.setLineWidth(0.9)
            c.line(px - 3, py - 3, px + 3, py + 3)
        c.restoreState()
        for (ax, ay), (bx, by), label in zip(
                station_pts, station_pts[1:], labels, strict=False):
            seg_len = math.hypot(bx - ax, by - ay)
            mx, my = (ax + bx) / 2, (ay + by) / 2
            c.setFont("Helvetica", 6.5)
            wpt = c.stringWidth(label, "Helvetica", 6.5)
            c.saveState()
            c.translate(mx, my)
            c.rotate(rot_deg)
            if wpt + 4 < seg_len:
                c.drawCentredString(0, 2.5, label)
            else:
                c.rotate(45)
                c.drawString(3, 1, label)
            c.restoreState()

    def dim_row_x(self, coords, y_pt):
        """horizontal dimension string at page-y y_pt (points)"""
        if len(coords) < 2:
            return
        rounded = _rounded_stations(coords)
        labels = [ftin(rb - ra) for ra, rb in
                  zip(rounded, rounded[1:], strict=False)]
        station_pts = [(self.X(x), y_pt) for x in coords]
        ext_base = self.oy + self.by0 * self.k - 4
        ext_pairs = [((self.X(x), ext_base), (self.X(x), y_pt - 5))
                     for x in coords]
        self.dim_row_along(ext_pairs, station_pts, labels, 0.0)

    def dim_row_y(self, coords, x_pt):
        if len(coords) < 2:
            return
        rounded = _rounded_stations(coords)
        labels = [ftin(rb - ra) for ra, rb in
                  zip(rounded, rounded[1:], strict=False)]
        station_pts = [(x_pt, self.Y(y)) for y in coords]
        ext_base = self.ox + self.bx0 * self.k - 4
        ext_pairs = [((ext_base, self.Y(y)), (x_pt + 5, self.Y(y)))
                     for y in coords]
        self.dim_row_along(ext_pairs, station_pts, labels, 90.0)

    def draw_dims(self):
        fx, fy = self._features()
        y1 = self.oy + self.by0 * self.k - DIM_LANE
        y2 = y1 - DIM_LANE
        self.dim_row_x(fx, y1)
        self.dim_row_x([fx[0], fx[-1]], y2)
        x1 = self.ox + self.bx0 * self.k - DIM_LANE
        x2 = x1 - DIM_LANE
        self.dim_row_y(fy, x1)
        self.dim_row_y([fy[0], fy[-1]], x2)

    # ---------- angled dimension lanes (0120-ruling.md) ----------
    def _angled_families(self):
        """Rooms with `label.show_dimensions` on, cycled for their
        non-cardinal outline edges, grouped into angle families (angle
        mod 180, clustered at `FAMILY_ANGLE_TOL` -- 0118's station
        clustering, rotated onto degrees instead of inches).
        0120-ruling.md sec2 step 1 / sec3: a 45 wall in no show-dims room,
        or in a dims-off room, is never visited here at all -- "that is
        the feature, not a gap."""
        wall_by_id = {w["id"]: w for w in self.walls}
        seen = set()
        members = []
        for room in self.doc["rooms"]:
            if room["level"] != self.level["id"]:
                continue
            if not (room.get("label") or {}).get("show_dimensions"):
                continue
            for e in room["outline"]:
                wid = e.get("wall")
                if wid is None or wid in seen:
                    continue
                w = wall_by_id.get(wid)
                if w is None:
                    continue
                seen.add(wid)
                p1, p2 = self.pt(w["v1"]), self.pt(w["v2"])
                angle = _wall_angle_deg(p2[0] - p1[0], p2[1] - p1[1])
                if _near_cardinal(angle):
                    continue
                members.append((angle, w))
        if not members:
            return []
        members.sort(key=lambda m: m[0])
        families = [[members[0]]]
        for angle, w in members[1:]:
            if angle - families[-1][-1][0] < FAMILY_ANGLE_TOL:
                families[-1].append((angle, w))
            else:
                families.append([(angle, w)])
        return [{"angle": sum(a for a, _ in fam) / len(fam),
                 "walls": [w for _, w in fam]} for fam in families]

    def draw_angled_dims(self):
        for fam in self._angled_families():
            self._draw_angled_lane(fam)

    def _lane_geometry(self, fam):
        """`fam`'s own axis (`u`), perpendicular (`n`), projection origin
        (`cc`) and CLUSTERED stations -- every member wall's TWO ENDPOINTS
        ONLY, projected onto `u` and clustered exactly as the orthogonal
        rows are (0118-ruling.md sec2 step 1).

        NO OPENING CENTRELINES -- 0127-ruling.md sec1 / 0128-ruling.md
        sec1 (global, all rows): "drop the doors, opening and windows
        from the callouts for the PDF. This will be the reference that
        will be sent to the architect who will redraw those windows and
        doors." Supersedes 0119-ruling.md sec1 / 0120-ruling.md sec2 step
        3's own instruction to include them -- a live correction against
        the real, rendered page beats a spec nobody had looked at
        rendered yet.

        Also returns `reach`, the family's OWN outward perpendicular
        extent (the projection of its own farthest point onto the
        OUTWARD `n`, decided by which side of the plan bbox centre the
        family's centroid sits on) -- `_draw_angled_lane` anchors BOTH
        the lane's clearance and its extension lines' near edge to this,
        not to the whole plan bbox (0127-ruling.md sec2: the rotated
        equivalent of the orthogonal rows' own `ext_base` -- the family's
        own outer envelope plus `DIM_LANE`, extension lines starting at
        that envelope rather than at the family's centroid, never
        crossing its geometry to reach the lane). Split out from
        `_draw_angled_lane` so both are directly testable without a
        canvas.

        Grid-filtered same as the orthogonal rows (0129-ruling.md
        sec3(a)) -- but "on-grid" here means a multiple of `wall_snap_in`
        ALONG THE FAMILY'S OWN AXIS from its centroid, not an absolute
        canvas coordinate: an angled wall's absolute (x, y) is not a
        round number even when correctly snapped (6" along a 45 ray is
        dx = dy = 6/sqrt(2)), so relative distance along the ray is the
        only grid concept that applies here at all."""
        theta = math.radians(fam["angle"])
        u = (math.cos(theta), math.sin(theta))
        n = (-math.sin(theta), math.cos(theta))
        walls = fam["walls"]

        pts = []
        for w in walls:
            pts += [self.pt(w["v1"]), self.pt(w["v2"])]
        ccx = sum(p[0] for p in pts) / len(pts)
        ccy = sum(p[1] for p in pts) / len(pts)

        def proj_u(p):
            return (p[0] - ccx) * u[0] + (p[1] - ccy) * u[1]

        def proj_n(p):
            return (p[0] - ccx) * n[0] + (p[1] - ccy) * n[1]

        bcx = (self.bx0 + self.bx1) / 2
        bcy = (self.by0 + self.by1) / 2
        sign = 1.0 if (ccx - bcx) * n[0] + (ccy - bcy) * n[1] >= 0 else -1.0

        stations = cluster_stations(sorted(proj_u(p) for p in pts))
        stations = grid_filter_stations(stations, self.wall_snap_in)
        reach = max((proj_n(p) * sign for p in pts), default=0.0)

        return {"theta": theta, "u": u, "n": (n[0] * sign, n[1] * sign),
                "ccx": ccx, "ccy": ccy, "stations": stations, "reach": reach}

    def _draw_angled_lane(self, fam):
        """One dimension lane for `fam`, drawn snug against its own
        outermost wall (0120-ruling.md sec2 step 2 read against Patrick's
        own check: outside the family's own footprint, not the whole plan
        bbox), stations clustered and whole-inch telescoped exactly as
        the orthogonal rows are."""
        geo = self._lane_geometry(fam)
        theta, u, nx_ny = geo["theta"], geo["u"], geo["n"]
        ccx, ccy, stations, reach = (
            geo["ccx"], geo["ccy"], geo["stations"], geo["reach"])
        if len(stations) < 2:
            return

        nx, ny = nx_ny
        gap_in = 4.0 / self.k
        ext_offset = reach + gap_in            # the family's own outer edge
        lane_offset = ext_offset + DIM_LANE / self.k

        def to_page(px, py):
            return (self.X(px), self.Y(py))

        def lane_plan(s, extra=0.0):
            off = lane_offset + extra
            return ccx + u[0] * s + nx * off, ccy + u[1] * s + ny * off

        def ext_plan(s):
            return ccx + u[0] * s + nx * ext_offset, ccy + u[1] * s + ny * ext_offset

        station_pts = [to_page(*lane_plan(s)) for s in stations]
        ext_pairs = [(to_page(*ext_plan(s)),
                      to_page(*lane_plan(s, 5.0 / self.k)))
                     for s in stations]
        rounded = _rounded_stations(stations)
        labels = [ftin(rb - ra) for ra, rb in
                  zip(rounded, rounded[1:], strict=False)]
        rot = math.degrees(theta)
        if rot > 90 or rot <= -90:
            rot += 180
        self.dim_row_along(ext_pairs, station_pts, labels, rot)

    # ---------- annotations, open edges ----------
    def draw_extras(self):
        for room in self.doc["rooms"]:
            if room["level"] != self.level["id"]:
                continue
            loops = [room["outline"]] + list(room.get("holes") or [])
            for loop in loops:
                n = len(loop)
                for i, e in enumerate(loop):
                    if e.get("wall") is None:
                        a = self.pt(e["v"])
                        b = self.pt(loop[(i + 1) % n]["v"])
                        self.line(*a, *b, w=0.6, gray=GRAY_LT, dash=[4, 3])
                        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                        rot = math.degrees(math.atan2(b[1] - a[1],
                                                      b[0] - a[0]))
                        if rot > 90 or rot <= -90:
                            rot += 180
                        self.text(mx, my, "OPEN", size=5.5, rot=rot,
                                  gray=GRAY_LT)
        # 0268 (Patrick: "when annotations are displayed then render that
        # annotation for printing to pdf"): the plan's texts, while its
        # Show > Annotations switch is on
        if not self.show_annotations:
            return
        for ann in self.annotations:
            if ann.get("kind") == "text" and ann.get("text"):
                x, y = float(ann["pos"][0]), -float(ann["pos"][1])
                self.text(x, y, ann["text"], size=6, gray=0.2,
                          rot=-float(ann.get("rotation", 0)), center=False)
            elif ann.get("kind") == "leader" and ann.get("text"):
                self._draw_leader(ann)

    def _draw_leader(self, ann):
        """A leader (0270) as the screen draws it: the line from the text's
        end to the arrow's tip, a filled arrowhead, a short shoulder under
        the text on the side away from the tip. In page points."""
        c = self.c
        tx, ty = self.X(float(ann["pos"][0])), self.Y(-float(ann["pos"][1]))
        p2 = ann.get("p2") or ann["pos"]
        ax, ay = self.X(float(p2[0])), self.Y(-float(p2[1]))
        side = 1.0 if ax >= tx else -1.0
        sx = ax + side * 8.0
        c.saveState()
        c.setLineWidth(0.5)
        c.setStrokeGray(0.2)
        c.setFillGray(0.2)
        c.line(ax, ay, tx, ty)
        c.line(ax, ay, sx, ay)
        dx, dy = tx - ax, ty - ay
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        L, hw = 6.0, 2.2
        bx, by = tx - ux * L, ty - uy * L
        p = c.beginPath()
        p.moveTo(tx, ty)
        p.lineTo(bx - uy * hw, by + ux * hw)
        p.lineTo(bx + uy * hw, by - ux * hw)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.setFont("Helvetica", 6)
        if side > 0:
            c.drawString(sx + 1.5, ay - 2.0, ann["text"])
        else:
            c.drawRightString(sx - 1.5, ay - 2.0, ann["text"])
        c.restoreState()

    # ---------- the plan's own dimensions (0268) ----------
    def drawn_dims(self):
        """The level's `dimension` annotations, while the plan shows its
        measurements, each resolved to plan coordinates (y up): the two
        measured points, the two ends of the dimension line, the label's
        point and text. Empty when there are none or the switch is off --
        then the auto rows draw, as before."""
        if not self.show_dimensions:
            return []
        out = []
        for ann in self.annotations:
            d = _ANNOT.dimension_geometry(ann, self.dimension_units)   # 0285: shared with fp2dxf
            if d is not None:
                d["page_pts"] = d.pop("pts")
                out.append(d)
        return out

    def draw_drawn_dims(self):
        """The plan's own dimensions, as the screen draws them: the
        extension lines, one thin line, a slash at each callout point, the
        length above the line at its label point."""
        for d in self.drawn_dims():
            for (x1, y1), (x2, y2) in d["ext"]:
                self.line(x1, y1, x2, y2, w=0.4, gray=0.25)
            (x1, y1), (x2, y2) = d["line"]
            self.line(x1, y1, x2, y2, w=0.5)
            for (x1, y1), (x2, y2) in d["slashes"]:
                self.line(x1, y1, x2, y2, w=0.9)
            c = self.c
            c.saveState()
            c.translate(self.X(d["label_at"][0]), self.Y(d["label_at"][1]))
            c.rotate(d["rot"])
            c.setFillGray(0.0)
            c.setFont("Helvetica", 6.5)
            c.drawCentredString(0, 2.5, d["label"])
            c.restoreState()

    # ---------- title block ----------
    def _title_north_arrow(self, cx, cy, r, north_deg):
        """0413: the surveyor's North arrow in the title block -- a slim needle
        with a filled flag near the tip and an 'N' beside it. `north_deg` is the
        compass bearing, CLOCKWISE, of plan-up; the plan is drawn plan-up =
        sheet-up, so on the sheet (reportlab y UP) the North direction is
        (sin, cos) from up -- 0 points the needle up the sheet, 90 to the
        right. The flag sits on the LEFT of the needle, as the symbol he gave."""
        import math
        c = self.c
        th = math.radians(float(north_deg or 0.0))
        ux, uy = math.sin(th), math.cos(th)        # toward North, sheet y-up
        px, py = -uy, ux                            # left of the needle
        flag_len, flag_w = r * 0.80, r * 0.28
        tipx, tipy = cx + ux * r, cy + uy * r
        tailx, taily = cx - ux * r, cy - uy * r
        shx, shy = cx + ux * (r - flag_len), cy + uy * (r - flag_len)
        c.saveState()
        c.setLineWidth(0.9)
        c.setStrokeGray(0.1)
        c.line(tailx, taily, tipx, tipy)           # the needle
        flag = c.beginPath()                        # the filled flag, left side
        flag.moveTo(tipx, tipy)
        flag.lineTo(shx, shy)
        flag.lineTo(shx + px * flag_w, shy + py * flag_w)
        flag.close()
        c.setFillGray(0.1)
        c.drawPath(flag, fill=1, stroke=1)
        c.setFont("Helvetica-Bold", 7)              # the 'N' beside the tip
        c.setFillGray(0.1)
        c.drawCentredString(tipx + px * -4.0 + ux * 3.0,
                            tipy + py * -4.0 + uy * 3.0 - 2.5, "N")
        c.restoreState()

    @staticmethod
    def _site_address_line(site):
        """The one-line postal address from a `site` block, '' if none."""
        street = (site.get("street") or "").strip()
        city = (site.get("city") or "").strip()
        locality = " ".join(p for p in ((site.get("state") or "").strip(),
                                        (site.get("zip") or "").strip()) if p)
        return ", ".join(p for p in (street, city, locality) if p)

    @staticmethod
    def _site_latlon_line(site):
        """The 'LAT/LON  nn.nnnnn, nn.nnnnn' line from a `site` block, '' when no
        coordinates are set. Both-zero is treated as unset (no house is at 0,0),
        so a site that carries only a North heading shows no coordinates."""
        lat, lon = site.get("lat"), site.get("lon")
        if lat is None and lon is None:
            return ""
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return ""
        if abs(lat) < 1e-6 and abs(lon) < 1e-6:
            return ""
        return f"LAT/LON  {lat:.5f}, {lon:.5f}"

    def title_block(self, sheet_no, total):
        c = self.c
        m = self.meta
        y0 = MARGIN
        c.saveState()
        c.setLineWidth(1.0)
        c.rect(MARGIN, y0, PAGE[0] - 2 * MARGIN, TITLE_H)
        cols = [MARGIN, MARGIN + 5.4 * 72, MARGIN + 10.2 * 72,
                MARGIN + 13.4 * 72, PAGE[0] - MARGIN]
        for x in cols[1:-1]:
            c.line(x, y0, x, y0 + TITLE_H)
        # 0416: the plan's location rides the title cell, under the subtitle --
        # only when the plan carries a site, so a siteless export is unchanged
        # (title and the reference note keep their original baselines).
        site = self.doc.get("site") or {}
        addr = self._site_address_line(site)
        latlon = self._site_latlon_line(site)
        has_geo = bool(addr or latlon)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(cols[0] + 8, y0 + TITLE_H - (16 if has_geo else 18), m["title"])
        c.setFont("Helvetica", 7.5)
        c.drawString(cols[0] + 8, y0 + TITLE_H - (28 if has_geo else 32), m["subtitle"])
        if has_geo:
            c.setFont("Helvetica", 6.5)
            yy = y0 + TITLE_H - 38
            for line in (addr, latlon):
                if line:
                    c.drawString(cols[0] + 8, yy, line)
                    yy -= 9.0
        c.setFont("Helvetica", 7)
        c.drawString(cols[0] + 8, y0 + (5 if has_geo else 8),
                     "DESIGN REFERENCE ONLY - NOT FOR CONSTRUCTION")
        c.setFont("Helvetica-Bold", 11)
        c.drawString(cols[1] + 8, y0 + TITLE_H - 18,
                     self.level.get("name", self.level["id"]).upper()
                     + " - FLOOR PLAN")
        c.setFont("Helvetica", 7.5)
        c.drawString(cols[1] + 8, y0 + TITLE_H - 32,
                     f"SCALE: {self.scale_name}   (11x17 SHEET)")
        c.drawString(cols[1] + 8, y0 + 15,
                     "Dimensions as drawn on the plan" if self.drawn_dims()
                     else m["dim_note"])
        c.setFont("Helvetica", 6)
        c.drawString(cols[1] + 8, y0 + 6,
                     "Openings shown for reference; not dimensioned")
        c.setFont("Helvetica", 7.5)
        c.drawString(cols[2] + 8, y0 + TITLE_H - 16, "WALL ASSEMBLIES:")
        c.drawString(cols[2] + 8, y0 + TITLE_H - 28, m["assembly_note"])
        c.drawString(cols[2] + 8, y0 + 8,
                     "Openings tagged W/H in inches (e.g. 3080 = 3'-0\" x 6'-8\")")
        c.setFont("Helvetica", 7.5)
        c.drawString(cols[3] + 8, y0 + TITLE_H - 16,
                     time.strftime("DATE: %Y-%m-%d"))
        c.drawString(cols[3] + 8, y0 + TITLE_H - 28, f"BY: {m['author']}")
        c.setFont("Helvetica-Bold", 16)
        c.drawRightString(cols[4] - 10, y0 + 10, f"P{sheet_no}")
        c.setFont("Helvetica", 7)
        c.drawRightString(cols[4] - 10, y0 + TITLE_H - 16,
                          f"SHEET {sheet_no} OF {total}")
        # 0412: the site's North arrow, centre-bottom of the last cell -- drawn
        # only when the plan carries a site, so a siteless export is unchanged.
        site = self.doc.get("site") or {}
        if site:
            self._title_north_arrow((cols[3] + cols[4]) / 2.0, y0 + 20.0, 12.0,
                                    site.get("north_deg", 0.0))
        c.restoreState()

    def render(self, sheet_no, total):
        self.draw_walls()
        self.draw_rooms()
        self.draw_furnishings()
        self.draw_extras()
        if self.drawn_dims():                 # 0268: the plan's own, no auto rows
            self.draw_drawn_dims()
        else:
            self.draw_dims()
            self.draw_angled_dims()
        self.title_block(sheet_no, total)
        self.c.showPage()


@dataclass
class ConvertResult:
    """Everything a caller needs to show a completion summary -- a GUI menu
    handler as much as the CLI below, per 0072-ruling.md sec2(3), the same
    shape `fp2dxf.ConvertResult` already settled: the module has no
    business deciding where its progress and warnings are READ, only
    collecting them."""
    out: Path = None
    sheets: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


#: the document versions this reader accepts -- the schema's own enum: 5, and
#: 6 = 5 plus an optional `roofs` block, which the plan sheets do not draw
SUPPORTED_VERSIONS = (5, 6)


def convert(doc, out: Path, meta, only_levels=None,
            thickness_overrides=None, include_concept=False,
            include_furnishings=False) -> ConvertResult:
    if doc.get("format") != "floorplanner-design" or doc.get("version") not in SUPPORTED_VERSIONS:
        # VERSION 6 IS VERSION 5 PLUS AN OPTIONAL `roofs` BLOCK (the schema's
        # own enum, R-B; `design_document()` writes 6 the moment a plan has a
        # roof). Patrick, 2026-10-11: "When I try and save them it says
        # 'This is not version 5'" -- every plan of his with a roof was
        # refused here. The plan sheets do not draw roofs, so a 6 reads as a 5.
        # A NORMAL EXCEPTION, NOT `raise SystemExit` (0038-ruling.md sec4 /
        # 0072-ruling.md sec2(2)): this is a library call from a Qt menu
        # handler as well as the CLI, and `SystemExit` inside a Qt call
        # stack is not something a `try/except Exception` around the menu
        # action would even see coming.
        raise ValueError(
            f"not a floorplanner-design document of version 5 or 6 "
            f"(format={doc.get('format')!r}, version={doc.get('version')!r})")
    try:
        # DEFERRED, NOT A MODULE-TOP IMPORT (0072-ruling.md sec2(4) / D40):
        # reportlab is optional (requirements-viewer.txt's own precedent --
        # "optional; the editor runs without it"), so importing it only
        # inside convert() means the module itself, and the app that wires
        # it in, still load without it -- only an actual export attempt
        # fails, with a reason.
        from reportlab.pdfgen import canvas as rl_canvas
    except ImportError as exc:
        raise ValueError(
            "reportlab is not installed; PDF export is unavailable "
            "(pip install reportlab)") from exc
    th = dict(_default_thickness())
    th.update(thickness_overrides or {})
    levels = [lv for lv in doc["levels"]
              if lv.get("kind", "storey") != "site"
              and (not only_levels or lv["id"] in only_levels)]
    result = ConvertResult(out=out)
    c = rl_canvas.Canvas(str(out), pagesize=PAGE)
    c.setTitle(f"{meta['title']} - floor plans")
    c.setAuthor(meta["author"])
    for i, lv in enumerate(levels):
        sheet = Sheet(c, doc, lv, th, include_concept, meta,
                      include_furnishings=include_furnishings)
        sheet.render(i + 1, len(levels))
        n_drawn = len(sheet.drawn_dims())
        result.sheets.append(
            f"sheet P{i + 1}: {lv.get('name', lv['id'])}"
            + (f" ({n_drawn} dimension{'s' if n_drawn != 1 else ''} as drawn)" if n_drawn else ""))
        result.warnings.extend(sheet.warnings)
    c.save()
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("design", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("plans.pdf"))
    ap.add_argument("--title", default="RESIDENCE")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--author", default="Owner")
    ap.add_argument("--assembly-note",
                    default="2x6 exterior / 2x4 interior, conventional framing")
    ap.add_argument("--dim-note",
                    default="All dimensions to wall centerlines")
    ap.add_argument("--level", action="append", dest="levels")
    ap.add_argument("--set", action="append", default=[], metavar="TYPE=IN")
    ap.add_argument("--include-concept", action="store_true")
    ap.add_argument("--include-furnishings", action="store_true")
    a = ap.parse_args(argv)
    overrides = {}
    for kv in a.set:
        k, _, v = kv.partition("=")
        overrides[k] = float(v)
    meta = {"title": a.title, "subtitle": a.subtitle, "author": a.author,
            "assembly_note": a.assembly_note, "dim_note": a.dim_note}
    doc = json.loads(a.design.read_text(encoding="utf-8"))
    print(f"fp2pdf: {a.design}")
    result = convert(doc, a.out, meta, a.levels, overrides, a.include_concept,
                     include_furnishings=a.include_furnishings)
    for line in result.sheets:
        print(f"  {line}")
    for msg in result.warnings:
        print(f"  WARNING: {msg}")
    print(f"  wrote {result.out}")


if __name__ == "__main__":
    main()
