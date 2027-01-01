#!/usr/bin/env python3
"""
fp3d.py -- standalone 3D viewer for FloorPlanner v5 design documents.

    python fp3d.py examples/symmetricP1.json
    python fp3d.py plan.json --level L1 --no-furnishings
    python fp3d.py plan.json --edges --xray      # drawn look, see-through walls
    python fp3d.py plan.json --dump              # headless: mesh stats + report
    python fp3d.py plan.json --obj out.obj       # export, no window
    python fp3d.py plan.json --shot view.png     # render offscreen to PNG

Nothing here imports `floorplanner`; it reads the v5 JSON directly, so it can
be run against any saved design and cannot affect the app.  The geometry half
(`build_model` and below) is pure numpy and Qt-free, so it is testable headless
and reusable when this becomes a popup in the app.

Requires: numpy, PyQt6, pyqtgraph, PyOpenGL   (only the last two are new)
    pip install pyqtgraph PyOpenGL

Conventions
-----------
* Plan coordinates are inches, x right / y DOWN (Qt scene).  3D world flips y
  so the plan reads correctly from above: world = (x, -y, z), z up.
* An opening is dimensioned per the v5 schema as an offset from a NAMED end.
* Openings that do not fit their wall are REPORTED, not silently dropped.
* Lighting is baked per face in numpy (key / fill / sky, world-fixed so the sun
  does not swim as you orbit).  No GLSL is compiled, so no driver or pyqtgraph
  version can refuse it; --flat falls back to pyqtgraph's own shader.
* Wall and floor colour come from two tables here, WALL_C by wall type and
  FLOOR_C by room category, because both are typed by the DOCUMENT.
* Furnishings are not: their size, height, elevation, form and material come
  from assets/furnishings/manifest.json + materials.json, read as data.  This
  file states no furnishing dimension of its own.
* A roof (0139-ruling.md's roofline plan) is two sloped planes off its ridge
  with open gable ends (the wall beneath climbs to the roof) and sloped
  hip faces; ridge/eaves heights are measured from the
  level's own base, pitch is DERIVED (rise over the ridge-to-eaves run, not
  the overhang tip), and the eaves span is re-derived from the nearest
  parallel wall on the fly -- it is a live-scene affordance, not a document
  field (`Roof`'s own docstring), so this file re-derives it exactly as the
  editor's own `nearest_eaves_wall` does, duplicated rather than imported
  because that function lives in a PyQt6-importing module.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import namedtuple
from dataclasses import dataclass, field

import numpy as np

# --------------------------------------------------------------------------
# defaults -- overridden by anything the document actually states
# --------------------------------------------------------------------------

def _load_wall_thickness():
    """The MODEL's thickness table, read rather than copied (D73).

    This file used to carry its own `WALL_T`, and it had drifted: `hedge` was
    12.0 here against 18.0 in the model. Two tables that are synced become two
    tables that disagree, so this one is deleted and the model's is read.

    LOADED BY PATH, NOT IMPORTED, and the reason is measured: `import
    floorplanner.design.validate` pulls in PyQt6, because
    `floorplanner/__init__.py` star-imports the editor -- and this module is
    deliberately Qt-free (numpy only; `--dump`, `--obj` and `--list-levels` run
    headless in CI). `validate.py` itself imports only `json`, `math` and
    `pathlib`, which is what makes loading it standalone safe.

    Falls back to the building types if the model cannot be found, because a
    viewer that cannot draw is worse than one drawing a partition at 3.5.
    """
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "design", "validate.py")
    try:
        spec = importlib.util.spec_from_file_location("_fp_wall_thickness", cand)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return dict(mod.STD_T)
    except (OSError, AttributeError, ImportError):
        return {"exterior": 6.0, "interior": 4.5, "partition": 3.5, "beam": 5.5}


def _load_roofclip():
    """R4e (0167-report.md sec2): the roof intersection clip the plan draws,
    `floorplanner/roofclip.py`, loaded BY PATH for the same reason
    `validate.py` is -- importing the package would drag in the editor.
    `roofclip.py` is plain Python (points are its own `Pt`), so loading it
    standalone is safe. None when it cannot be found: the meshes then
    build unclipped, as they did before R4e, and a note says so."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "roofclip.py")
    try:
        spec = importlib.util.spec_from_file_location("_fp_roofclip", cand)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except (OSError, AttributeError, ImportError):
        return None


ROOFCLIP = _load_roofclip()


def _load_dormer_geometry():
    """0352 phase 3: the dormer calculator, `parametric/dormer_geometry.py`,
    loaded BY PATH for the same reason `roofclip.py` is -- it is plain Python
    (imports only `math`), so the furnishing dormer's 3D reuses the ONE
    calculation the editor draws from. `to_roof_record` turns a dormer
    furnishing into a `roofs[]` record the existing roof/host machinery already
    renders. None when it cannot be found: a dormer then contributes no mesh and
    a note says so, exactly as in phase 2."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "parametric", "dormer_geometry.py")
    name = "_fp_dormer_geometry"
    try:
        spec = importlib.util.spec_from_file_location(name, cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    except (OSError, AttributeError, ImportError, SyntaxError):
        sys.modules.pop(name, None)
        return None


DORMERGEO = _load_dormer_geometry()


def _load_pyramid_geometry():
    """0367 stage 2: the pyramid-roof calculator, `parametric/pyramid_geometry.py`,
    loaded BY PATH for the same reason the dormer's and `roofclip.py` are -- it
    is plain Python (imports only `math`), so the furnishing's 3D faces read the
    ONE geometry the editor and the plan symbol draw from (condition C1). None
    when it cannot be found: a pyramid then contributes no mesh and a note says
    so."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "parametric", "pyramid_geometry.py")
    name = "_fp_pyramid_geometry"
    try:
        spec = importlib.util.spec_from_file_location(name, cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    except (OSError, AttributeError, ImportError, SyntaxError):
        sys.modules.pop(name, None)
        return None


PYRAMIDGEO = _load_pyramid_geometry()

WALL_T = _load_wall_thickness()  # thickness by type, inches -- the MODEL's
WALL_H = {                       # height by type; None = full level height
    "exterior": None, "interior": None, "partition": None,
    "railing": 36.0, "fence": 72.0, "hedge": 48.0, "retaining": 24.0,
    # `beam` is handled on its own path (hung below the ceiling); this entry
    # only keeps the table complete.
    "beam": None,
}
# a BEAM hangs this far below the ceiling (its top is the level ceiling); a
# drafting default, tune freely (cf. WALL_DECOR's note in walls.py)
BEAM_DROP_IN = 10.0
WALL_C = {                       # r, g, b, a
    "exterior": (0.82, 0.79, 0.74, 1.0), "interior": (0.90, 0.88, 0.85, 1.0),
    "partition": (0.93, 0.92, 0.90, 1.0), "railing": (0.62, 0.50, 0.38, 1.0),
    "fence": (0.58, 0.44, 0.30, 1.0), "hedge": (0.33, 0.53, 0.31, 1.0),
    "retaining": (0.58, 0.55, 0.50, 1.0),
    "beam": (0.45, 0.33, 0.20, 1.0),         # stained-timber brown
}
FLOOR_C = {                      # by room category
    "interior": (0.74, 0.66, 0.56, 1.0), "exterior": (0.70, 0.72, 0.74, 1.0),
    "site": (0.52, 0.70, 0.42, 1.0), "concept": (0.55, 0.60, 0.85, 0.45),
}
FLOATING_C = (0.95, 0.72, 0.28, 1.0)     # a room that is not placed
CEILING_C = (0.86, 0.84, 0.80, 1.0)      # a room's ceiling / the attic floor over it
DECK_C = (0.72, 0.56, 0.40, 1.0)         # a balcony deck where the host roof is cut (0352 P3)
# 0397 R2: a site room's paving surface colours the slab (asphalt/concrete/
# gravel/pavers). KEEP IN SYNC with `rooms.SURFACE_C` (QColor); pinned equal by
# tests/test_site_paving_0397.py -- this module is Qt-free, so it cannot share.
SURFACE_C = {
    "asphalt":  (0.239, 0.251, 0.271, 1.0),
    "concrete": (0.749, 0.741, 0.710, 1.0),
    "gravel":   (0.659, 0.620, 0.541, 1.0),
    "pavers":   (0.690, 0.420, 0.329, 1.0),
}
ROOF_C = (0.52, 0.30, 0.06, 1.0)         # roof-brown -- matches roofs.py's
                                          # 2D ink (QColor(133, 77, 14)), so
                                          # plan and 3D read as the same roof

DEFAULT_SILL = 36.0              # window sill when the document doesn't say -- the twin of
                                 # model.DEFAULT_SILL_IN (this module is Qt-free and standalone;
                                 # tests/test_opening_sill.py pins the two equal)
SLAB_T = 1.0                     # floor slab thickness, drawn below z0
SITE_SLAB_T = 4.0                # 0397 R3: a site room (paving) is a 4 in slab
ROOF_T = 4.0                      # roof-plane thickness, drawn below its top
# how far below a roof's TOP surface a wall under it is capped: the slab's
# own thickness (its underside), plus half an inch so no wall face ever
# coincides with a roof face -- Patrick's second look at the 3D wall clip
# (2026-09-13): capped exactly at the top surface, "the wall pokes through
# the roof in 3D view at some angles" (two coplanar faces fighting);
# "move the walls down just a little"
WALL_CAP_BELOW_ROOF_IN = ROOF_T + 0.5
# P5 §3: a nominal top for a climb-band window header -- far above any roof
# surface, so the climb caps it at the real surface and a non-climbing cell
# yields empty (never an inverted box). Any value above the tallest building.
_CLIMB_TOP_IN = 100000.0


# --------------------------------------------------------------------------
# the furnishing catalog -- READ, never restated
# --------------------------------------------------------------------------
# This file used to carry its own table of furnishing footprints, heights and
# material colours.  It was a second definition of data
# `assets/furnishings/manifest.json` already owned, and a measurably wrong one:
# 58 of the 95 catalog kinds were absent from it (drawn 24x24x30 in magenta),
# and of the 37 it shared, 22 disagreed on footprint -- three by transposing
# width and depth, so the item rendered rotated 90 degrees.  The tables are
# gone; the catalog is the source.
#
# THE ISOLATION IS PRESERVED BECAUSE THESE ARE DATA FILES.  Nothing here
# imports `floorplanner` -- the manifest is read as JSON, exactly as the design
# document is, so the viewer still cannot affect the editor and cannot be
# broken by an editor refactor.  The path is resolved by walking UP from this
# module to the directory that holds `assets/`, so it works whether the file is
# run as a script, imported, or executed from another working directory.

# Used only when the catalog cannot be read at all, and reported when it is.
CATALOG_DEFAULT = {"width_in": 24.0, "depth_in": 24.0, "height_in": 30.0,
                   "elevation_in": 0.0, "form": "box", "material": "unknown"}
# Last-resort material if materials.json is missing too.  Loud on purpose.
UNKNOWN_C = (0.85, 0.35, 0.55, 1.00)


def _assets_dir(start=None):
    """The repo's assets/furnishings, found by walking up from this module."""
    here = os.path.abspath(start or __file__)
    d = os.path.dirname(here)
    while True:
        cand = os.path.join(d, "assets", "furnishings")
        if os.path.isdir(cand):
            return cand
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def load_catalog(assets_dir=None):
    """(specs, materials, problems) straight off the generated asset files.

    `specs` is {kind: entry-dict}, `materials` is {name: {colour, roughness,
    metalness}}, and `problems` is a list of strings for the model's report.
    A MISSING CATALOG IS REPORTED, NOT RAISED: the viewer still draws, at the
    default box, and says in its report that it did -- silently guessing every
    size is the failure mode this whole change exists to remove."""
    d = assets_dir or _assets_dir()
    specs, materials, problems = {}, {}, []
    if d is None:
        return specs, materials, [
            "furnishing catalog not found (no assets/furnishings above "
            f"{os.path.dirname(os.path.abspath(__file__))}); every furnishing "
            "drawn at the default box in magenta"]
    for name, sink in (("manifest.json", "specs"),
                       ("materials.json", "materials")):
        path = os.path.join(d, name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            problems.append(
                f"furnishing catalog: cannot read {name} ({e}); "
                + ("every furnishing drawn at the default box"
                   if sink == "specs" else "materials fall back to magenta"))
            continue
        if sink == "specs":
            specs = {e["id"]: e for e in data if "id" in e}
        else:
            materials = dict(data)
    return specs, materials, problems


# --------------------------------------------------------------------------
# the plan symbol's outline -- what `prism` extrudes
# --------------------------------------------------------------------------
# THE DATA ALREADY EXISTS FOR EVERY ITEM. Each furnishing has a generated SVG
# whose viewBox is in inches and equals its real footprint, so the plan symbol
# IS a measured outline of the thing. `prism` extrudes it instead of guessing a
# rectangle, and needs no new authoring.
#
# ONLY FILLED CLOSED SHAPES COUNT. A stroke has no area and nothing to extrude,
# and a symbol drawn entirely in lines yields nothing -- which is a real answer
# ("this symbol cannot say what shape the object is"), not a failure to parse.
# Measured before this was written: of the 28 items that fall back, 19 carry a
# filled body, 6 carry a body plus line-art structure, and 3 carry no body at
# all (handoff 0012).

SVG_NS = "{http://www.w3.org/2000/svg}"
_NUM_RE = re.compile(r"-?\d*\.?\d+(?:[eE]-?\d+)?")
_CMD_RE = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)")
_CURVE_STEP = {"C": 6, "S": 4, "Q": 4, "A": 7}


def _nums(s):
    return [float(v) for v in _NUM_RE.findall(s or "")]


def _ring_area(pts):
    """Twice-signed area / 2 -- magnitude only; winding is normalised later."""
    if len(pts) < 3:
        return 0.0
    a = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def _pip(pt, poly):
    """Point in polygon, ray cast. Used only to drop shapes NESTED inside
    another -- a cushion line inside a sofa body, a deck circle inside a mower
    -- which would otherwise extrude to exactly the same height and z-fight
    with the face they sit on."""
    x, y = pt
    inside = False
    for i, (x0, y0) in enumerate(poly):
        x1, y1 = poly[(i + 1) % len(poly)]
        if (y0 > y) != (y1 > y):
            t = (y - y0) / (y1 - y0)
            if x < x0 + t * (x1 - x0):
                inside = not inside
    return inside


def _path_rings(d):
    """Closed subpaths of a path's `d`, as anchor-point rings.

    ANCHOR POINTS ONLY -- a curve contributes its endpoint, not its control
    points, so a rounded outline is extruded as its inscribed polygon. That is
    a deliberate under-approximation: the solid is never larger than the symbol
    drawn, which is the safe direction for something standing in a room.

    A subpath that never closes is a stroke and is dropped."""
    rings, cur, pos, start = [], [], (0.0, 0.0), (0.0, 0.0)
    for cmd, args in _CMD_RE.findall(d or ""):
        n, rel, up = _nums(args), cmd.islower(), cmd.upper()
        if up == "Z":
            if len(cur) >= 3:
                rings.append(cur)
            cur, pos = [], start
        elif up == "M":
            for i in range(0, len(n) - 1, 2):
                p = ((pos[0] + n[i], pos[1] + n[i + 1]) if rel
                     else (n[i], n[i + 1]))
                if i == 0:
                    if len(cur) >= 3:
                        rings.append(cur)
                    cur, start = [p], p
                else:
                    cur.append(p)
                pos = p
        elif up in ("L", "T"):
            for i in range(0, len(n) - 1, 2):
                pos = ((pos[0] + n[i], pos[1] + n[i + 1]) if rel
                       else (n[i], n[i + 1]))
                cur.append(pos)
        elif up == "H":
            for v in n:
                pos = (pos[0] + v if rel else v, pos[1])
                cur.append(pos)
        elif up == "V":
            for v in n:
                pos = (pos[0], pos[1] + v if rel else v)
                cur.append(pos)
        elif up in _CURVE_STEP:
            step = _CURVE_STEP[up]
            for i in range(0, len(n) - step + 1, step):
                ex, ey = n[i + step - 2], n[i + step - 1]
                pos = (pos[0] + ex, pos[1] + ey) if rel else (ex, ey)
                cur.append(pos)
    if len(cur) >= 3:
        rings.append(cur)
    return rings


def _is_filled(el):
    fill = (el.get("fill") or "").strip().lower()
    style = (el.get("style") or "").replace(" ", "").lower()
    return not (fill == "none" or "fill:none" in style)


def _ellipse_ring(cx, cy, rx, ry, n=24):
    return [(cx + rx * math.cos(2 * math.pi * i / n),
             cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


#: One extrudable piece of a symbol.
#:
#: `h` is the piece's TOP HEIGHT IN INCHES above the item's base, read from a
#: `data-h` attribute on the element, or `None` when it carries none.
#:
#: THE ANNOTATION CARRIES A HEIGHT AND NOTHING ELSE, and that boundary is the
#: ruling (2026-08-14): **the region's POSITION comes from the artwork; only its
#: HEIGHT is annotated.** The moment `data-h` could also say *where*, there are
#: two sources of truth about where a pillow is and they will disagree. Same
#: discipline as the thickness table (D73): one normative source per fact.
Part = namedtuple("Part", "ring h nested")


def svg_outlines(path):
    """(parts, (vw, vh)) for one furnishing symbol, in viewBox units.

    `parts` are the FILLED CLOSED shapes, largest first, each with the height
    its element annotates (or `None`). Empty when the symbol is line art -- the
    caller falls back to a box and says so.

    A ring NESTED inside a larger one is marked rather than dropped: with a
    height it is a region (a tub's well, a bed's pillow), and without one it is
    decoration that would z-fight the face it sits on, so the extruder skips
    it. Before regions existed this function dropped them here.

    A `transform` on any element makes the file UNUSABLE here rather than
    silently mis-placed: this reader does not apply transforms, and a shape
    extruded at the wrong place is worse than a box at the right one. No
    generated symbol carries one (measured, handoff 0012); if one ever does,
    the item falls back and the report names it.
    """
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return [], (0.0, 0.0)
    vb = _nums(root.get("viewBox") or "")
    if len(vb) < 4 or vb[2] <= 0 or vb[3] <= 0:
        return [], (0.0, 0.0)
    found = []                                   # (ring, annotated height)
    for el in root.iter():
        if el.get("transform"):
            return [], (vb[2], vb[3])
        tag = el.tag.replace(SVG_NS, "")
        if tag in ("svg", "g", "defs", "title", "desc") or not _is_filled(el):
            continue
        try:
            ah = float(el.get("data-h")) if el.get("data-h") else None
        except ValueError:
            ah = None                            # a bad height is no height
        if tag == "rect":
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            w, h = float(el.get("width", 0)), float(el.get("height", 0))
            if w > 0 and h > 0:
                found.append(([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                              ah))
        elif tag in ("circle", "ellipse"):
            rx = float(el.get("rx", el.get("r", 0)))
            ry = float(el.get("ry", el.get("r", 0)))
            if rx > 0 and ry > 0:
                found.append((_ellipse_ring(float(el.get("cx", 0)),
                                            float(el.get("cy", 0)), rx, ry), ah))
        elif tag in ("polygon", "polyline"):
            p = _nums(el.get("points", ""))
            if len(p) >= 6:
                found.append((list(zip(p[0::2], p[1::2], strict=False)), ah))
        elif tag == "path":
            for r in _path_rings(el.get("d", "")):
                found.append((r, ah))
    found = [(r, h) for r, h in found if _ring_area(r) > 1e-9]
    found.sort(key=lambda rh: _ring_area(rh[0]), reverse=True)
    parts, outer = [], []
    for ring, ah in found:
        c = (sum(p[0] for p in ring) / len(ring),
             sum(p[1] for p in ring) / len(ring))
        nested = any(_pip(c, o) for o in outer)
        if not nested:
            outer.append(ring)
        parts.append(Part(ring, ah, nested))
    return parts, (vb[2], vb[3])


def _ring_bbox(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _bboxes_touch(a, b, tol):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (ax1 + tol < bx0 or bx1 + tol < ax0
                or ay1 + tol < by0 or by1 + tol < ay0)


def extrudability(parts, viewbox=None):
    """(filled_count, body_fragments, has_region) for one symbol's
    `svg_outlines()` return -- the three facts handoff 0029's predicates ask
    of every catalog symbol.

    `filled_count` is `len(parts)`: zero means nothing here can be extruded
    at all (`glass_shower`, all strokes).

    `body_fragments` is NOT a count of top-level rings -- a chair's seat plus
    a separate backrest rect is TWO top-level rings and a perfectly ordinary
    `beside` body (`build_prism`'s own existing pattern), not a fragmented
    one. It is the number of CONNECTED COMPONENTS among the top-level
    (non-nested) rings' bounding boxes, where two rings are one component if
    their boxes touch or overlap within a small tolerance (3% of the
    viewBox's smaller dimension -- a drafting-scale allowance for two pieces
    drawn to meet, not a scalar identity threshold: this is "did the artist
    mean these to touch," not "how big is this relative to that," which is
    the shape the lawnmower/snowblower threshold got wrong). One component is
    a single connected body; more than one is disconnected pieces standing in
    for it (`boat_trailer`'s slabs, no trailer -- gaps of tens of viewBox
    units, nothing close to the tolerance). `viewbox=None` (or fewer than two
    top-level rings) skips the geometry and reports whatever `len(outer)` is.

    `has_region` is whether any NESTED part also carries an annotated height
    -- an internal feature distinct from the body, as opposed to a body with
    nothing inside it (a `box`/`slab` form, or a symbol not yet given one).

    A single, cheap function so a census and a gate test read the exact same
    fact rather than each re-deriving it from `parts` their own way.
    """
    outer = [p for p in parts if not p.nested]
    if viewbox is not None and len(outer) > 1:
        tol = 0.03 * min(viewbox)
        boxes = [_ring_bbox(p.ring) for p in outer]
        parent = list(range(len(boxes)))

        def find(i):
            while parent[i] != i:
                i = parent[i]
            return i

        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _bboxes_touch(boxes[i], boxes[j], tol):
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[ri] = rj
        fragments = len({find(i) for i in range(len(boxes))})
    else:
        fragments = len(outer)
    has_region = any(p.nested and p.h is not None for p in parts)
    return len(parts), fragments, has_region


def _ear_clip(ring):
    """Triangulate a simple polygon by ear clipping -> [(i, j, k), ...].

    Rings here are tens of points at most (a rect is 4, an ellipse 24), so the
    O(n^2) shape costs nothing and avoids a dependency. Returns [] rather than
    raising on a ring it cannot clip -- a furnishing that will not triangulate
    falls back to a box and is reported, which is this file's rule for
    everything it cannot draw."""
    n = len(ring)
    if n < 3:
        return []
    idx = list(range(n))
    if sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1]
           for i in range(n)) < 0:
        idx.reverse()                                # work counter-clockwise

    def cross(o, a, b):
        return ((ring[a][0] - ring[o][0]) * (ring[b][1] - ring[o][1])
                - (ring[a][1] - ring[o][1]) * (ring[b][0] - ring[o][0]))

    tris, guard = [], 0
    while len(idx) > 3 and guard < 4 * n:
        guard += 1
        for k in range(len(idx)):
            prev, cur, nxt = (idx[k - 1], idx[k], idx[(k + 1) % len(idx)])
            if cross(prev, cur, nxt) <= 0:           # reflex
                continue
            others = [i for i in idx if i not in (prev, cur, nxt)]
            if any(_pip(ring[i], [ring[prev], ring[cur], ring[nxt]])
                   for i in others):
                continue
            tris.append((prev, cur, nxt))
            idx.pop(k)
            guard = 0
            break
        else:
            return []                                # not a simple polygon
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def _segments_cross(a, b, c, d):
    """Do open segments ab and cd properly cross? Shared endpoints do not."""
    def side(p, q, r):
        return ((q[0] - p[0]) * (r[1] - p[1])
                - (q[1] - p[1]) * (r[0] - p[0]))
    if (a == c or a == d or b == c or b == d):
        return False
    d1, d2 = side(a, b, c), side(a, b, d)
    d3, d4 = side(c, d, a), side(c, d, b)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def _bridge_holes(outer, holes):
    """Splice each hole into `outer` with a two-way bridge -> one ring.

    THE STANDARD TRICK, and the reason it is here: a cap with a hole in it
    cannot be ear-clipped, but a cap whose boundary walks IN along a bridge,
    round the hole and back OUT along the same bridge can be -- the two bridge
    edges are coincident and enclose no area, so they vanish visually while
    making the polygon simply-connected.

    Bridges are chosen as the shortest outer-vertex/hole-vertex pair whose
    segment crosses no edge already in play. Returns `None` if any hole cannot
    be bridged, and the CALLER FALLS BACK TO A SOLID BODY AND REPORTS -- a
    wrong hole is worse than a missing one, and a silent wrong hole is worst.
    """
    ring = list(outer)
    for hole in sorted(holes, key=_ring_area, reverse=True):
        edges = ([(ring[i], ring[(i + 1) % len(ring)])
                  for i in range(len(ring))]
                 + [(hole[i], hole[(i + 1) % len(hole)])
                    for i in range(len(hole))])
        best = None
        for i, o in enumerate(ring):
            for j, hpt in enumerate(hole):
                d2 = (o[0] - hpt[0]) ** 2 + (o[1] - hpt[1]) ** 2
                if best is not None and d2 >= best[0]:
                    continue
                if any(_segments_cross(o, hpt, e0, e1) for e0, e1 in edges):
                    continue
                best = (d2, i, j)
        if best is None:
            return None
        _, i, j = best
        # ...out along the bridge, round the hole the OTHER way, back in
        loop = hole[j:] + hole[:j + 1]
        loop.reverse()
        ring = ring[:i + 1] + loop + ring[i:]
    return ring


def _cap(ring, holes, z, up):
    """A horizontal face over `ring` minus `holes`, or None if it cannot be
    triangulated."""
    poly = ring if not holes else _bridge_holes(ring, holes)
    if poly is None:
        return None
    tris = _ear_clip(poly)
    if not tris:
        return None
    v = np.array([(x, y, z) for x, y in poly], dtype=float)
    f = [[a, b, c] if up else [a, c, b] for a, b, c in tris]
    return v, np.array(f, dtype=int)


def _wall(ring, z0, z1, outward):
    """The vertical band swept by a ring between two heights."""
    n = len(ring)
    ccw = sum(ring[i][0] * ring[(i + 1) % n][1]
              - ring[(i + 1) % n][0] * ring[i][1] for i in range(n)) > 0
    v = np.array([(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring],
                 dtype=float)
    f = []
    for i in range(n):
        j = (i + 1) % n
        if ccw == outward:
            f += [[i, j, j + n], [i, j + n, i + n]]
        else:
            f += [[i, j + n, j], [i, i + n, j + n]]
    return v, np.array(f, dtype=int)


def _extrude(ring_world, z0, z1):
    """One closed ring -> a solid prism between two heights."""
    tris = _ear_clip(ring_world)
    if not tris:
        return None
    n = len(ring_world)
    v = np.array([(x, y, z0) for x, y in ring_world]
                 + [(x, y, z1) for x, y in ring_world], dtype=float)
    f = [[a, c, b] for a, b, c in tris]              # bottom, normal -z
    f += [[a + n, b + n, c + n] for a, b, c in tris]  # top, normal +z
    ccw = sum(ring_world[i][0] * ring_world[(i + 1) % n][1]
              - ring_world[(i + 1) % n][0] * ring_world[i][1]
              for i in range(n)) > 0
    for i in range(n):
        j = (i + 1) % n
        f += ([[i, j, j + n], [i, j + n, i + n]] if ccw
              else [[i, j + n, j], [i, i + n, j + n]])
    return v, np.array(f, dtype=int)


def load_outline(kind, specs, assets_dir=None, _cache=None):
    """`svg_outlines()` for a catalog kind, memoised per run.

    A plan can hold forty of the same chair; parsing its symbol forty times
    would be forty identical XML parses on the model-build path."""
    if _cache is None:
        _cache = _OUTLINE_CACHE
    if kind in _cache:
        return _cache[kind]
    spec = specs.get(kind) or {}
    d = assets_dir or _assets_dir()
    out = ([], (0.0, 0.0))
    if d and spec.get("file"):
        out = svg_outlines(os.path.join(d, spec["file"]))
    _cache[kind] = out
    return out


_OUTLINE_CACHE = {}


def _colour(materials, name):
    """(r, g, b, a) for a material name, or None if the catalog lacks it.

    0329: a name may carry its own colour as a "#rrggbb" suffix -- an
    appliance's custom finish is a SHEEN (a catalog material: its roughness
    and metalness) in a colour the user chose. The sheen must still exist;
    the hex replaces its colour and keeps its alpha."""
    name = str(name)
    if "#" in name:
        base, _sep, hexa = name.partition("#")
        col = _colour(materials, base)
        if col is None or len(hexa) != 6:
            return None
        try:
            rgb = [int(hexa[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        except ValueError:
            return None
        return (rgb[0], rgb[1], rgb[2], col[3])
    m = materials.get(name)
    if not isinstance(m, dict):
        return None
    col = m.get("colour")
    if not (isinstance(col, (list, tuple)) and len(col) == 4):
        return None
    return tuple(float(c) for c in col)


# --------------------------------------------------------------------------
# mesh primitives
# --------------------------------------------------------------------------

@dataclass
class Mesh:
    name: str
    verts: np.ndarray                    # (N, 3) float
    faces: np.ndarray                    # (M, 3) int
    color: tuple
    translucent: bool = False


@dataclass
class Model:
    meshes: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # things we could not place
    info: list = field(default_factory=list)       # routine tidying, --verbose
    bbox: tuple = None                             # (min xyz, max xyz)
    stats: dict = field(default_factory=dict)
    # 0333: the LIGHT SOURCES the plan's light fixtures give off, for a
    # renderer that can use them -- each {"pos": (x, y, z) world, "colour":
    # (r, g, b), "lumens", "kind": "point" | "spot" (a spot aims straight
    # down), "cone_deg", "id"}. Geometry is in `meshes`; this is the light.
    lights: list = field(default_factory=list)


def _roof_underside_at(lifted_of, x, y, above_z, pyramids=()):
    """0258 (plan E): the height of the underside of the LOWEST roof standing
    over PLAN point `(x, y)` (the document's frame) higher than `above_z` -- `lifted_of` is
    `build_model`'s `{id: Lifted}` of every roof in absolute height; a
    roof counts when its footprint (hip ends and overhangs included) holds
    the point. None when no roof stands over it. The underside is the
    surface less `ROOF_T`, the thickness the roof slab is drawn with.

    0367 stage 2: a PYRAMID-ROOF furnishing is a roof too, so a post under one
    rises to its underside. `pyramids` is `_pyramid_meshes`'s surface list; each
    reads its own `pyramid_geometry.surface_height` (C1) -- the pyramid is NOT a
    ridge-roof record and does not fit `roofclip`'s surface, so it is consulted
    separately here."""
    if ROOFCLIP is None:
        return None
    pt = ROOFCLIP.Pt(x, y)
    best = None
    for lf in (lifted_of or {}).values():
        try:
            if not ROOFCLIP._contains(ROOFCLIP.footprint_polygon(lf), pt):
                continue
            z = float(ROOFCLIP.surface_height(lf, pt)) - ROOF_T
        except Exception:                 # a degenerate roof: not a post's problem
            continue
        if z > above_z and (best is None or z < best):
            best = z
    for py in pyramids:
        if PYRAMIDGEO is None:
            break
        # `surface_height` is None past the eave AND (for an arc) in the open
        # pie wedge, so it alone decides whether a pyramid stands over the post
        # -- the eave-polygon test would wrongly close an arc fan's cut edge.
        local = PYRAMIDGEO.to_local(py["pos"], py["rot"], (x, y))
        h = PYRAMIDGEO.surface_height(py["st"], local)
        if h is None:
            continue
        z = py["z0"] + float(h) - ROOF_T
        if z > above_z and (best is None or z < best):
            best = z
    return best


def _box(corners_xy, z0, z1):
    """Prism over a 4-point plan quad, wound so every normal points OUTWARD.

    The callers build quads in whatever order suits them, so the winding is
    normalised here.  It only matters once the lighting is real: a shader that
    trusts the normal renders an inward-wound face black.
    """
    p = list(corners_xy)
    a2 = sum(p[i][0] * p[(i + 1) % 4][1] - p[(i + 1) % 4][0] * p[i][1]
             for i in range(4))
    if a2 < 0:                                   # make it counter-clockwise
        p = p[::-1]
    v = np.array([(x, y, z0) for x, y in p] + [(x, y, z1) for x, y in p],
                 dtype=float)
    f = [[0, 2, 1], [0, 3, 2],                   # bottom, normal -z
         [4, 5, 6], [4, 6, 7]]                   # top, normal +z
    for i in range(4):                           # sides, normals outward
        j = (i + 1) % 4
        f += [[i, j, j + 4], [i, j + 4, i + 4]]
    return v, np.array(f, dtype=int)


def _free_segments(length, gaps):
    """The sub-intervals of [0, length] NOT covered by any (s0, s1) gap --
    where a fence/railing has pickets and rails; a gate opening is a gap."""
    out, s = [], 0.0
    for a, b in sorted((max(0.0, a), min(length, b)) for a, b in gaps if b > a):
        if a > s + 1e-6:
            out.append((s, a))
        s = max(s, b)
    if length > s + 1e-6:
        out.append((s, length))
    return out


def _fence_mesh(p1, ux, uy, nx, ny, t, z0, length, height, gaps, kind):
    """0492: a fence or a railing as POSTS + RAILS + pickets/balusters, instead
    of a solid box, so it reads as a fence/railing in 3D. A FENCE is tall with
    close vertical pickets between a top and bottom rail; a RAILING is lower
    with thinner, more widely spaced balusters under a handrail. Posts stand at
    the ends, at each gate-opening edge, and at a regular interval between. A
    gate opening is a GAP: no pickets and the rails break across it.

    All boxes are built in this file's world frame (y already flipped), the
    same convention `_box` and the wall quads use. `p1` is the run's start,
    (ux, uy) its unit direction, (nx, ny) the left normal. Returns a list of
    `(verts, faces)`."""
    boxes = []

    def box(sa, sb, na, nb, za, zb):
        if sb - sa <= 1e-6 or nb - na <= 1e-6 or zb - za <= 1e-6:
            return

        def P(s, n):
            return (p1[0] + ux * s + nx * n, p1[1] + uy * s + ny * n)
        boxes.append(_box([P(sa, na), P(sb, na), P(sb, nb), P(sa, nb)], za, zb))

    railing = kind == "railing"
    post_w = max(t * (1.4 if railing else 1.7), 3.0 if railing else 3.5)
    rail_t = max(t * 0.9, 1.5)                     # rail depth across the run
    rail_h = 2.0 if railing else 3.0               # rail height
    bal_w = (max(t * 0.6, 0.9) if railing else 3.0)  # baluster / picket width
    clear = 3.5 if railing else 2.25               # space between them
    # posts stand to the full height (a balcony railing must rise only to
    # railing height -- DORMER_CONTROL_SPEC sec 8.3), the rails just under it
    post_h = height
    top_z = z0 + height
    bot_z0 = z0 + (3.0 if railing else 3.0)        # bottom rail underside
    hp, hr = post_w / 2.0, rail_t / 2.0

    segs = _free_segments(length, gaps)

    # posts: at every segment boundary (run ends + each gate edge), plus a
    # regular interval within a long segment, seeded off the centreline
    posts = set()
    for a, b in segs:
        posts.add(round(a, 3))
        posts.add(round(b, 3))
        span = b - a
        n = int(span // 72.0)                      # a post about every 6 ft
        for i in range(1, n + 1):
            posts.add(round(a + span * i / (n + 1), 3))
    for sc in posts:
        s = min(max(sc, hp), length - hp)
        box(s - hp, s + hp, -hp, hp, z0, post_h)

    for a, b in segs:
        # top and bottom rails break across the gaps, inset past the posts
        ia, ib = a + (hp if a > 1e-6 else 0.0), b - (hp if b < length - 1e-6 else 0.0)
        box(ia, ib, -hr, hr, top_z - rail_h, top_z)
        box(ia, ib, -hr, hr, bot_z0, bot_z0 + rail_h)
        # pickets / balusters between the rails
        pz0, pz1 = bot_z0 + rail_h, top_z - rail_h
        hb = bal_w / 2.0
        inner = ib - ia
        pitch = bal_w + clear
        count = max(1, int((inner - bal_w) // pitch) + 1)
        if count == 1 and inner < bal_w:
            continue
        gap = (inner - count * bal_w) / (count + 1) if count else 0.0
        s = ia + gap
        for _i in range(count):
            c = s + hb
            box(c - hb, c + hb, -hb, hb, pz0, pz1)
            s += bal_w + gap
    return boxes


def _riser_quad(p, q, lo_p, lo_q, hi_p, hi_q):
    """A flat, DOUBLE-SIDED vertical(-ish) quad closing the step between two
    adjacent roofs' skirts where their clipped regions meet at a boundary
    that is NOT a real seam (0174-report.md's own honestly-measured
    residual: the joining-end candidacy shape's own width limit can seat
    one roof's eaves height directly next to another's unrelated height
    there, and each side's own skirt -- `_prism_slab`'s constant `ROOF_T`
    drop -- is far too short to reach across a real height difference,
    leaving an open slot only visible from an oblique angle -- his own
    screenshot, confirmed by a straight-down ray-cast finding no gap at
    all in TOP-DOWN coverage). `(p, q)` is the shared PLAN segment;
    `lo_*`/`hi_*` are the world-z RANGE to close at each end (generous on
    both sides, so it overlaps -- never merely touches -- each roof's own
    skirt regardless of which one is higher there). Double-sided (both
    triangle windings) since which side faces the camera is not tracked
    here -- a thin fill patch is drawn twice rather than risk a backface
    a viewer never sees flip to the wrong one on a future camera angle."""
    v = np.array([(p[0], p[1], lo_p), (q[0], q[1], lo_q),
                 (q[0], q[1], hi_q), (p[0], p[1], hi_p)], dtype=float)
    f = np.array([[0, 1, 2], [0, 2, 3],
                 [0, 2, 1], [0, 3, 2]], dtype=int)
    return v, f


def _segment_overlap(a1, b1, a2, b2, tol=1e-4):
    """The overlapping sub-segment of two COLLINEAR segments a1-b1/a2-b2,
    as `(p, q)` plan points, or `None` if they are not collinear or do not
    overlap by more than `tol`. Each point is anything with `.x()`/`.y()`
    (roofclip's own `Pt` convention)."""
    dx, dy = b1.x() - a1.x(), b1.y() - a1.y()
    length = math.hypot(dx, dy)
    if length < tol:
        return None
    ux, uy = dx / length, dy / length

    def param(pt):
        return (pt.x() - a1.x()) * ux + (pt.y() - a1.y()) * uy

    def perp(pt):
        return abs((pt.x() - a1.x()) * -uy + (pt.y() - a1.y()) * ux)

    if perp(a2) > tol or perp(b2) > tol:
        return None
    lo = max(0.0, min(param(a2), param(b2)))
    hi = min(length, max(param(a2), param(b2)))
    if hi - lo < tol:
        return None
    return ((a1.x() + ux * lo, a1.y() + uy * lo),
            (a1.x() + ux * hi, a1.y() + uy * hi))


def _on_footprint_edge(geom, p, q, roofclip_mod, tol=1e-3):
    """Does plan segment `p`-`q` lie on an EDGE of `geom`'s own nominal
    footprint -- a rake (gable-end line), an eaves line, or a hip end's
    eave line? Both points within `tol` of the same edge's line, and
    within the edge's own extent."""
    rc = roofclip_mod
    fp = rc.footprint_polygon(geom)
    n = len(fp)
    for i in range(n):
        a, b = fp[i], fp[(i + 1) % n]
        if (rc._dist_to_segment(p, a, b) <= tol
                and rc._dist_to_segment(q, a, b) <= tol):
            return True
    return False


def _cross_roof_risers(geoms_and_clips, roofclip_mod):
    """For every pair of DIFFERENT live roofs on one level, find every
    boundary segment where their final clip regions touch, and -- where
    the two roofs' own heights there do NOT already agree (i.e. it is not
    a real, drawn seam) -- return the riser needed to visually close the
    step between their two separately-extruded skirts. `geoms_and_clips`
    is `[(geom, clip), ...]`; only roofs with a real `clip.region` (i.e.
    touched by at least one partner) can contribute a boundary at all.

    NO RISER ON AN EDGE OF THE HIGHER ROOF (Patrick, 2026-10-11, on his
    `short-angle-roofR2.json`, the 3D view, twice: *"the 'brown roof'
    components wrap around the gable ends and come down to the roof
    below. The brown roof material should not cover the gable ends"*;
    then, the gable ends right and the dormer's cheeks circled, *"the
    gable edges that overlap the roof are still not correct. They should
    not have any spill over on the edge of the roof."*). Where the higher
    roof's territory ends at its own footprint edge -- a rake tip, an
    overhang's end over a lower roof, a dormer's front or its eaves on
    the host -- the step down to the lower surface was closed with a
    riser: a vertical sheet of roof material hanging from the roof's
    edge. Nothing of roof material hangs from a roof's edge: a gable end
    is open (0223-report.md sec3) and the wall beneath climbs; under an
    overhang the lower roof runs in to that wall
    (`_hidden_overhang_pieces`); under an eave there is soffit, or the
    wall. So a riser on any footprint edge of the roof that is HIGHER
    there is skipped -- this retires 0177-ruling.md sec3's "real vertical
    face on a real footprint edge", the one jump it kept, and 0195's
    dormer closure (its cheeks were two such risers). What remains is
    the 0174 residual the riser was built for: a mismatched boundary
    INSIDE both footprints, where the candidacy strip's width limit
    seats one roof's height next to another's. The lower roof's own
    edge is not exempt: a riser rising from its edge to a higher roof
    above it is not hanging from anything."""
    rc = roofclip_mod
    items = [(geom, cell) for geom, clip in geoms_and_clips
            if clip is not None and clip.region is not None
            for cell in clip.region.cells]
    risers = []
    seen = set()
    for i in range(len(items)):
        g1, c1 = items[i]
        n1 = len(c1)
        for j in range(i + 1, len(items)):
            g2, c2 = items[j]
            if g1 is g2:
                continue
            n2 = len(c2)
            for ei in range(n1):
                a1, b1 = c1[ei], c1[(ei + 1) % n1]
                for ej in range(n2):
                    a2, b2 = c2[ej], c2[(ej + 1) % n2]
                    seg = _segment_overlap(a1, b1, a2, b2)
                    if seg is None:
                        continue
                    (px, py), (qx, qy) = seg
                    key = (round(px, 3), round(py, 3), round(qx, 3), round(qy, 3),
                          id(g1), id(g2))
                    if key in seen:
                        continue
                    seen.add(key)
                    p, q = rc.Pt(px, py), rc.Pt(qx, qy)
                    h1p, h1q = rc.surface_height(g1, p), rc.surface_height(g1, q)
                    h2p, h2q = rc.surface_height(g2, p), rc.surface_height(g2, q)
                    if abs(h1p - h2p) <= rc.EPS and abs(h1q - h2q) <= rc.EPS:
                        continue                   # a real seam -- already flush
                    higher = g1 if h1p + h1q >= h2p + h2q else g2
                    if _on_footprint_edge(higher, p, q, rc):
                        continue                   # nothing hangs from a roof's edge
                    risers.append(((px, py), (qx, qy),
                                  min(h1p, h2p), min(h1q, h2q),
                                  max(h1p, h2p), max(h1q, h2q)))
    return risers


def _prism_slab(corners_xyz, drop, bottom_z=None, bottom_zs=None):
    """`_box` generalised to a TOP RING WHOSE Z VARIES PER VERTEX -- a roof
    plane is not horizontal, so its top ring cannot be described by one z0.
    The bottom ring is the same (x, y), offset straight down in world z by
    `drop` -- the same "offset in z, not the plane's own normal"
    simplification `_box` already uses for vertical wall/floor prisms, not a
    new one. `corners_xy` may be any length >= 3 (a quad for a roof plane, a
    triangle for a gable end) -- both wind and cap by the same fan.
    `bottom_z` instead puts the bottom ring on one flat height -- a wall
    piece whose top follows the roof surface but whose base is the floor;
    `bottom_zs` gives the bottom ring its own z per vertex -- a dormer's
    cheek, standing on the sloped host roof under a flat eaves line.

    Winding is normalised the SAME WAY `_box` does: the 2D (x, y) signed
    area alone decides CCW, ignoring z. That still gives the outward
    direction here because the sweep is purely vertical (bottom = top minus
    a constant z), so a side face's outward-ness depends only on the
    tangential (x, y) winding, not on how the top ring's z happens to vary --
    and for any roof pitch under 90 degrees the top cap's normal keeps a
    positive z component under the same rule, so "CCW in plan" still reads
    as "outward, roughly up" for the sloped cap too.
    """
    p = list(corners_xyz)
    zb = list(bottom_zs) if bottom_zs is not None else None
    n = len(p)
    a2 = sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1]
             for i in range(n))
    if a2 < 0:
        p = p[::-1]
        if zb is not None:
            zb = zb[::-1]
    top = np.array(p, dtype=float)
    bot = top.copy()
    if zb is not None:                            # a sloped base, per vertex
        bot[:, 2] = zb
    elif bottom_z is None:
        bot[:, 2] -= drop
    else:                                         # a wall's flat base
        bot[:, 2] = bottom_z
    v = np.vstack([bot, top])
    f = []
    for i in range(1, n - 1):                     # bottom cap, fan, normal -z-ish
        f.append([0, i + 1, i])
    for i in range(1, n - 1):                     # top cap, fan, normal +z-ish
        f.append([n, n + i, n + i + 1])
    for i in range(n):                            # sides, outward
        j = (i + 1) % n
        f += [[i, j, j + n], [i, j + n, i + n]]
    return v, np.array(f, dtype=int)


DORMER_CHEEK_STEP_IN = 3.0   # the cheek follows the host's slope in pieces this long
# 0487: how far an EXTERIOR wall's centreline may sit from a roof's gable line
# and still be taken as the climbing gable wall that end yields to (so the roof
# does not also skin it). Small -- only a near-aligned wall climbs cleanly into
# the gable; a wall further off may not reach, so the roof builds its own face
# there instead (and the stray wall, not being on the line, does not block it).
GABLE_FACE_WALL_TOL_IN = 2.0


def _shed_face_wall_bands(dormer, walls, vx, base, roofclip_mod):
    """Window/door bands from the house exterior walls that stand UNDER a
    SHED dormer's eaves, in FRONT of its setback face and PARALLEL to it --
    so the generated setback face can be cut to see through to the opening
    in that wall (Patrick, 2026-11-20, on `twoGableOneShed.json`: a shed
    dormer set back from the house wall covered the window on it; his ruling
    -- keep the setback, cut the window through the panel). Mirrors the
    balcony wall-scan rule he set earlier: the wall "can be anywhere outside
    the face and under the dormer eaves".

    Returns `[(u0, u1, sill_z, head_z)]` in the face's own `u`-frame (from
    `ridge[0]` along the ridge, the same frame `_dormer_cheeks` side 0 uses)
    with ABSOLUTE z, so they drop straight into that side's bands. Empty for a
    non-shed dormer, or when no such wall carries an opening. `walls` is the
    document's wall list (with openings), `vx` its vertices, `base(level)` the
    level's floor elevation."""
    RC = roofclip_mod
    if RC is None or getattr(dormer, "form", "gable") != "shed":
        return []
    ux, uy, nx, ny = dormer._axis()
    p1 = dormer.p1
    depth = float(dormer.wall_span_in[0])                 # the face's offset from the ridge
    overhang = float((getattr(dormer, "overhang_in", None) or [0.0, 0.0])[0] or 0.0)
    length = dormer.length()
    bands = []
    for w in walls or ():
        if w.get("type") != "exterior":
            continue
        ops = w.get("openings") or []
        if not ops:
            continue
        a, b = vx.get(w.get("v1")), vx.get(w.get("v2"))
        if a is None or b is None:
            continue
        ax, ay = float(a["x"]), float(a["y"])
        wdx, wdy = float(b["x"]) - ax, float(b["y"]) - ay
        wl = math.hypot(wdx, wdy)
        if wl < 1e-6:
            continue
        wux, wuy = wdx / wl, wdy / wl
        if abs(wux * ux + wuy * uy) < math.cos(math.radians(10.0)):
            continue                                      # not parallel to the face
        nd = (ax - p1.x()) * nx + (ay - p1.y()) * ny      # along the face normal
        if not (depth - 1.0 <= nd <= depth + overhang + 1.0):
            continue                                      # not outside the face, under the eave
        z0 = base(w.get("level"))
        for o in ops:
            try:
                ow, oh = parse_wwhh(o["code"])
            except (KeyError, ValueError):
                continue
            s0, s1 = opening_span(o.get("anchor", {}), ow, wl)
            s0, s1 = max(0.0, s0), min(wl, s1)
            if s1 - s0 <= 1e-6:
                continue
            u0 = (ax + wux * s0 - p1.x()) * ux + (ay + wuy * s0 - p1.y()) * uy
            u1 = (ax + wux * s1 - p1.x()) * ux + (ay + wuy * s1 - p1.y()) * uy
            u0, u1 = sorted((u0, u1))
            u0, u1 = max(0.0, u0), min(length, u1)
            if u1 - u0 <= 1e-6:
                continue
            sill = float(o.get("sill_in",
                               0.0 if o.get("kind") != "window" else DEFAULT_SILL))
            head = float(o.get("head_in", sill + oh))
            bands.append((u0, u1, z0 + sill, z0 + head))
    return bands


def _dormer_cheeks(dormer, host, roofclip_mod, t, walls=(), openings=(), z_base=0.0,
                   floor_z=None, extra_bands=(), skirt_z=None):
    """THE DORMER'S SIDES, PROJECTED UP TO THE DORMER (Patrick, 2026-10-11,
    after the cheek risers went: *"the dormer sides should be generated so
    that they are projected up to the dormer."*). Along each side of the
    dormer -- its wall line, `span_in` from the ridge, the overhang not
    counted -- a wall piece stands on the HOST roof's surface and rises
    to the dormer's eaves, wherever the host lies below those eaves and
    inside the host's own footprint: the cheek, wall material, `t` thick
    inward. It is nothing like 0194's deleted `_dormer_walls`, which hung
    the dormer's walls DOWN to the floor (his word then: *"the walls of
    the dormer are being drawn down from the dormer"*); this stands on
    the roof. The front stays what a gable end is: open, with the house
    wall beneath it climbing into the dormer (`_wall_under_roofs`).

    Built as a run of short boxes (`DORMER_CHEEK_STEP_IN` along the line),
    each with its base on the host's surface at its own four corners --
    the host is planar between its cut lines, so a short box's base is
    flat to well under a sixteenth -- and its top half an inch under the
    dormer's eaves, inside the dormer's own slab (`ROOF_T` thick), so no
    face is shared with a roof and no slot is left. The run is cut at the
    station where the host reaches the eaves (interpolated), and a box
    whose midpoint lies outside the host's footprint is skipped: past the
    host's own eave there is nothing to stand on. `dormer` and `host`
    are LIFTED geoms (absolute heights); parts come back in this file's
    world frame (x, -y, z)."""
    RC = roofclip_mod
    Pt = RC.Pt
    ux, uy, nx, ny = dormer._axis()
    p1 = dormer.p1
    length = dormer.length()
    host_fp = RC.footprint_polygon(host)
    # plan B: a SHED dormer's front edge is its face -- its openings are
    # cut into the side-0 cheek, `u` along the ridge from `ridge[0]`
    shed = getattr(dormer, "form", "gable") == "shed"
    bands = _face_openings(openings, length, z_base) if shed else []
    if shed and extra_bands:
        # a house wall standing under the shed eaves, in front of the setback
        # face, carries the real window -- cut it through the generated face
        # (`_shed_face_wall_bands`, Patrick 2026-11-20)
        bands = list(bands) + list(extra_bands)
    parts = []
    n_seg = max(1, int(math.ceil(length / DORMER_CHEEK_STEP_IN)))
    stations = [length * k / n_seg for k in range(n_seg + 1)]
    for side, sign in ((0, 1.0), (1, -1.0)):
        # DORMER_CONROLS.md control C: the wall stands at `wall_span_in`, not
        # the eaves line; its top is the roof surface over the wall (the pitch
        # comes from `span_in`), so a wall pulled in from the eaves is taller.
        wall = float(dormer.wall_span_in[side])
        pitch_span = float(dormer.span_in[side])
        slope = ((dormer.ridge_h_in - dormer.eaves_h_in) / pitch_span
                 if pitch_span > RC.EPS else 0.0)
        top_z = dormer.ridge_h_in - slope * wall - 0.5
        ox, oy = sign * nx * wall, sign * ny * wall              # the wall line
        ix, iy = -sign * nx * t, -sign * ny * t                  # inward, the thickness
        side_bands = bands if side == 0 else []

        def at(s, ox=ox, oy=oy):
            return Pt(p1.x() + ux * s + ox, p1.y() + uy * s + oy)

        for s0, s1 in zip(stations, stations[1:], strict=False):
            for sa, sb, band in _split_by_bands(s0, s1, lambda s: s, side_bands):
                a, b = at(sa), at(sb)
                ha, hb = RC.surface_height(host, a), RC.surface_height(host, b)
                if ha >= top_z - RC.EPS and hb >= top_z - RC.EPS:
                    continue                                      # the host is above
                if (ha < top_z) != (hb < top_z):                  # the host reaches the eaves
                    f = (top_z - ha) / (hb - ha)
                    cut = Pt(a.x() + (b.x() - a.x()) * f, a.y() + (b.y() - a.y()) * f)
                    if ha < top_z:
                        b = cut
                    else:
                        a = cut
                if math.hypot(b.x() - a.x(), b.y() - a.y()) <= RC.EPS:
                    continue
                mid = Pt((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0)
                in_host = RC._contains(host_fp, mid)
                if _on_a_wall(a, b, walls, RC):
                    continue                                      # plan C: the wall climbs
                ring = [a, b, Pt(b.x() + ix, b.y() + iy), Pt(a.x() + ix, a.y() + iy)]
                if shed and side == 0 and extra_bands and floor_z is not None:
                    # THE SET-BACK SHED FACE IS A FULL WALL (Patrick, 2026-11-20,
                    # on `twoGableOneShed.json`: "the face of the dormer should
                    # grow the wall up to the dormer roof"). When a house wall
                    # under the shed eaves carries a window (`extra_bands`, so the
                    # face is SET BACK from that wall, over cut-away host), the face
                    # must grow DOWN to the dormer FLOOR -- not stop on the phantom
                    # host plane and float as a panel above the window. Grown to the
                    # floor it covers the window, which `extra_bands` then cuts
                    # through so you see out (his ruling: keep the set-back, cut the
                    # window). Gated on `extra_bands` so an eave-line face with no
                    # wall below is untouched.
                    base = [floor_z] * 4
                elif in_host:
                    base = [RC.surface_height(host, v) - 1.0 for v in ring]  # an inch into the host slab
                elif skirt_z is not None:
                    # 0360 stage 3 (inc 3), notes 7b/7c: a roof-skirt REPLACES the
                    # flat sec 8.4 floor, so the cheek sits on the SLOPED skirt
                    # here (bridging the dormer down to the host eave), not the
                    # flat attic floor -- no open strip under the cheek.
                    base = [skirt_z(v) for v in ring]
                else:
                    # CANTILEVER (sec 8.4, Patrick 2026-11-19): past the host eave
                    # the cheek drops to the attic FLOOR, which is closed
                    # underneath (`_cantilever_floor`) -- it no longer hangs open.
                    base = [floor_z if floor_z is not None else dormer.eaves_h_in] * 4
                parts.extend(_face_pieces(ring, [top_z] * 4, base, band))
    return parts


def _on_a_wall(a, b, walls, roofclip_mod, tol=0.5):
    """PLAN C (0248-report.md sec3): is plan segment `a`-`b` inside the body
    of one of `walls` -- `[(p, q, thickness), ...]`, the house walls of the
    dormer's level in plan -- both ends within half that wall's thickness
    (plus `tol`) of its centreline? Then a house wall stands where the
    dormer's side or face would be generated, and the generated piece
    yields: the wall beneath a dormer climbs into it already
    (`_wall_under_roofs`), with its own openings, and a generated piece on
    the same line would bury them (his house model, 0248 sec2 items 2
    and 3)."""
    rc = roofclip_mod
    sx, sy = b.x() - a.x(), b.y() - a.y()
    sl = math.hypot(sx, sy)
    if sl <= rc.EPS:
        return False
    for p, q, t in walls or ():
        reach = t / 2.0 + tol
        if (rc._dist_to_segment(a, p, q) > reach
                or rc._dist_to_segment(b, p, q) > reach):
            continue
        # ALONG the wall, not across it: a cheek that merely ends against a
        # wall standing across its line (R2's cheeks at the eaves wall) is
        # not on that wall
        wx, wy = q.x() - p.x(), q.y() - p.y()
        wl = math.hypot(wx, wy)
        if wl > rc.EPS and abs(sx * wx + sy * wy) / (sl * wl) >= math.cos(math.radians(10.0)):
            return True
    return False


def _face_openings(openings, length, z_base):
    """A dormer's face openings as bands along the face, `[(u0, u1, sill_z,
    head_z)]` with `u` from the face's left end (plan B, 0248 sec3): the
    wall convention -- `opening_span` for the anchor, `parse_wwhh` for the
    size, a window's sill `DEFAULT_SILL` unless the record says, a door's
    0, the head the sill plus the height unless the record says. A record
    that cannot be read is skipped (the wall path reports; a dormer has no
    note channel here)."""
    bands = []
    for o in openings or ():
        try:
            w, h = parse_wwhh(o["code"])
        except (KeyError, ValueError):
            continue
        u0, u1 = opening_span(o.get("anchor", {}), w, length)
        u0, u1 = max(0.0, u0), min(length, u1)
        if u1 - u0 <= 1e-6:
            continue
        sill = float(o.get("sill_in", 0.0 if o.get("kind") != "window" else DEFAULT_SILL))
        head = float(o.get("head_in", sill + h))
        bands.append((u0, u1, z_base + sill, z_base + head))
    return bands


def _roof_gable_bands(lf, openings, end, z_base):
    """0484/0487: a PLAIN roof's own gable windows on `end` as `[(lo, hi,
    sill_z, head_z)]` -- `lo`/`hi` the band's extent in the +normal offset `q`
    from the ridge (`q` in `[-span_r, span_l]`), sill/head absolute (the roof's
    floor `z_base` plus the sill/head). The centre frame mirrors
    `roofs.RoofItem._gable_opening_centre` (`centre_in = apex - q`). Shared by
    the gable-FACE builder (0487) and its climbing-wall CUTS, so plan, face and
    cut agree. Empty for a hip or clipped end, an unparseable code, or a window
    wholly off the gable."""
    out = []
    gable = list(getattr(lf, "gable", [True, True]))
    if end > 1 or not gable[end] or getattr(lf, "_clip_at", [None, None])[end] is not None:
        return out                                     # hip / clipped: no gable
    span_l, span_r = float(lf.span_in[0]), float(lf.span_in[1])
    width = span_l + span_r
    if width <= 1e-6:
        return out
    apex = span_l - width / 2.0
    mk = 1 if getattr(lf, "marker_end", 1) else 0
    for o in openings or ():
        wall = o.get("wall")
        if wall not in ("gable_front", "gable_back"):
            continue
        if (mk if wall == "gable_front" else (1 - mk)) != end:
            continue
        try:
            w, h = parse_wwhh(o["code"])
        except (KeyError, ValueError):
            continue
        anchor = o.get("anchor", {}) or {}
        frm = anchor.get("from", "v1")
        off = float(anchor.get("offset_in", 0.0))
        if frm == "v2":
            centre = width / 2.0 - off - w / 2.0
        elif frm == "center":
            centre = off
        else:
            centre = -width / 2.0 + off + w / 2.0
        q_c = apex - centre
        lo, hi = max(-span_r, q_c - w / 2.0), min(span_l, q_c + w / 2.0)
        if hi - lo <= 1e-6:
            continue                                   # off the gable
        sill = float(o.get("sill_in",
                           0.0 if o.get("kind") != "window" else DEFAULT_SILL))
        head = float(o.get("head_in", sill + h))
        out.append((lo, hi, z_base + sill, z_base + head))
    return out


def _roof_gable_faces(lf, walls, roofclip_mod, t, openings=(), z_base=0.0,
                      region_cells=None):
    """0487 (Patrick 2026-12-22): a PLAIN roof builds its OWN gable-end WALL --
    the triangle from the eaves plate up to the rake -- UNIFORM with the dormer
    face (`_dormer_face`); the 2026-10-06 ruling (the gable is only the climbing
    house wall, never roof material) is lifted so a roof over an interior or
    open end still closes its gable and shows its window.

    Returns `(parts, cuts)`: `parts` the generated gable-wall pieces, `cuts` the
    gable windows that fall on a CLIMBING house wall (recorded for the wall loop
    as the 0484 path, so the window cuts THAT wall and the roof skins nothing
    there -- no double wall). For each GABLE end that is not clipped, a run of
    `t`-thick pieces stands from the eaves plate (`lf.eaves_h_in`, absolute,
    `lf` is `Lifted`) to half an inch under the roof's own surface; each side's
    span is walked separately so the ridge apex is a station. Where a house wall
    stands under a sub-segment (`_on_a_wall`) the piece YIELDS and any window
    there is recorded as a cut; elsewhere the roof's own window is a void.

    `region_cells` is the roof's VISIBLE territory (`compute_roof_clips`): a
    gable face stands only where the end is EXPOSED (a probe just inside the
    gable line is in the region). An end joined to or covered by another roof is
    outside the region, so the roof skins nothing there and does not poke above
    the composed roofscape. `None` (a lone roof, whole footprint visible) builds
    every gable end."""
    RC = roofclip_mod
    Pt = RC.Pt
    if getattr(lf, "form", "gable") == "shed":
        return [], []                               # a shed has no gable triangle
    ux, uy, nx, ny = lf._axis()
    gable = list(getattr(lf, "gable", [True, True]))
    span_l, span_r = float(lf.span_in[0]), float(lf.span_in[1])
    if span_l + span_r <= RC.EPS:
        return [], []
    base_z = lf.eaves_h_in                              # absolute eaves plate
    parts, cuts = [], []
    for end in (0, 1):
        if not gable[end] or getattr(lf, "_clip_at", [None, None])[end] is not None:
            continue                                    # hip / clipped: no gable
        end_pt = lf._clipped_end(end)
        sgn_in = 1.0 if end == 0 else -1.0              # inward along the ridge
        ix, iy = sgn_in * ux * t, sgn_in * uy * t
        bands = _roof_gable_bands(lf, openings, end, z_base)
        for sgn in (1.0, -1.0):                         # the +n side, then -n
            span = span_l if sgn > 0 else span_r
            if span <= RC.EPS:
                continue
            n_seg = max(1, int(math.ceil(span / DORMER_CHEEK_STEP_IN)))
            stations = [span * k / n_seg for k in range(n_seg + 1)]

            def at(s, sgn=sgn, end_pt=end_pt):
                return Pt(end_pt.x() + sgn * nx * s, end_pt.y() + sgn * ny * s)

            def q_of(s, sgn=sgn):
                return sgn * s                          # the +n offset (band coord)

            for s0, s1 in zip(stations, stations[1:], strict=False):
                for sa, sb, band in _split_by_bands(s0, s1, q_of, bands):
                    a, b = at(sa), at(sb)
                    if math.hypot(b.x() - a.x(), b.y() - a.y()) <= RC.EPS:
                        continue
                    if region_cells is not None:
                        # exposed only where a probe just inside the gable line
                        # lies in the roof's visible territory
                        probe = Pt((a.x() + b.x()) / 2.0 + ix,
                                   (a.y() + b.y()) / 2.0 + iy)
                        if not any(RC._contains(c, probe) for c in region_cells):
                            continue
                    if _on_a_wall(a, b, walls, RC, tol=GABLE_FACE_WALL_TOL_IN):
                        if band is not None:
                            cuts.append((a, b, band))   # the climbing wall carries it
                        continue
                    # 0490 (Patrick 2026-12-22, his Wiscaway CENTRE roof): CENTRE
                    # the gable slab on the gable line -- half of `t` to either side
                    # -- instead of extruding a full `t` INWARD. The climbing house
                    # wall under the WALLED part of the same gable straddles its
                    # centreline, which sits on the gable line; a wholly-inward roof
                    # slab put its outer face a half-wall PROUD of that, so where the
                    # walled part met the open part a ~t/2 step stood up and read as a
                    # vertical SEAM. Centred, the roof's own gable face is flush with
                    # the wall it meets -- one continuous gable plane, no seam.
                    hx, hy = ix / 2.0, iy / 2.0
                    ring = [Pt(a.x() - hx, a.y() - hy), Pt(b.x() - hx, b.y() - hy),
                            Pt(b.x() + hx, b.y() + hy), Pt(a.x() + hx, a.y() + hy)]
                    top = [RC.surface_height(lf, v) - 0.5 for v in ring]
                    parts.extend(_face_pieces(ring, top, [base_z] * 4, band))
    return parts, cuts


def _split_by_bands(s0, s1, u_of, bands):
    """Split station `[s0, s1]` (with `u_of(s)` linear) at every band edge
    inside it: `[(sa, sb, band_or_None), ...]` in order."""
    cuts = {s0, s1}
    ua, ub = sorted((u_of(s0), u_of(s1)))
    if ub - ua <= 1e-9:
        return [(s0, s1, None)]
    for u0, u1, _, _ in bands:
        for u in (u0, u1):
            if ua < u < ub:
                cuts.add(s0 + (s1 - s0) * (u - u_of(s0)) / (u_of(s1) - u_of(s0)))
    stations = sorted(cuts)
    out = []
    for sa, sb in zip(stations, stations[1:], strict=False):
        um = u_of((sa + sb) / 2.0)
        band = next((b for b in bands if b[0] - 1e-9 <= um <= b[1] + 1e-9), None)
        out.append((sa, sb, band))
    return out


def _face_pieces(ring, top, base, band):
    """The generated-face piece over plan `ring` with per-vertex `top` and
    `base` z, cut by `band` (sill_z, head_z) -- the part under the sill and
    the part over the head, as `_prism_slab` parts; the whole piece when
    there is no band. A part thinner than half an inch is not built."""
    if band is None:
        return [_prism_slab([(v.x(), -v.y(), tz) for v, tz in zip(ring, top, strict=False)],
                            0.0, bottom_zs=base)]
    _u0, _u1, sill, head = band
    parts = []
    if sill > max(base) + 0.5:                              # under the sill
        parts.append(_prism_slab([(v.x(), -v.y(), min(sill, tz)) for v, tz in zip(ring, top, strict=False)],
                                 0.0, bottom_zs=base))
    if head + 0.5 < min(top):                               # over the head
        parts.append(_prism_slab([(v.x(), -v.y(), tz) for v, tz in zip(ring, top, strict=False)],
                                 0.0, bottom_zs=[max(head, bz) for bz in base]))
    return parts


def _dormer_face(dormer, host, roofclip_mod, t, walls=(), openings=(), z_base=0.0,
                 face_cuts_out=None, floor_z=None, skirt_z=None):
    """THE DORMER'S FACE, WHEN IT STANDS ON THE ROOF (Patrick, 2026-10-11,
    on his `short-angle-roofR3.json`, the dormer set back from the eaves:
    *"the dormer ends look good when the outside wall beneath it is
    climbed. There is one more problem, when the dormer is set back then
    the dormer face needs to climb up from the roof itself."*). Across
    the dormer's face line -- the end whose ridge point stands highest
    above the host; the back end sits ON the host plane -- from one wall
    line to the other, a run of wall pieces stands on the host's surface
    and rises to half an inch under the dormer's OWN surface there: its
    rake, the ridge height at the middle falling to the eaves at the
    sides. The gable of the dormer, in wall, `t` thick inward along the
    ridge. Built only where the host lies below the dormer's surface and
    the point is inside the host's footprint: a face that stands past
    the host's eave (R2, 6in out) gets nothing here -- the house wall
    beneath it climbs into the dormer instead (`_wall_under_roofs`), his
    "outside wall beneath it climbed". Same construction as
    `_dormer_cheeks`: short boxes, a per-vertex base an inch into the
    host's slab, the top ring on the dormer's surface per vertex, the run
    cut where the host meets it, the ridge itself a station so the kink
    is honoured."""
    RC = roofclip_mod
    Pt = RC.Pt
    ux, uy, nx, ny = dormer._axis()
    ends = (dormer.p1, dormer.p2)
    rise = [dormer.ridge_h_in - RC.surface_height(host, e) for e in ends]
    # the face is the end standing highest above the host; a SHED dormer
    # (0248 plan A) has its high edge ON the host, both ends alike, and
    # both are faces -- its two sides
    top_rise = max(rise)
    faces = [(e, 1.0 if k == 0 else -1.0) for k, e in enumerate(ends)
             if rise[k] >= top_rise - RC.EPS]
    host_fp = RC.footprint_polygon(host)
    # plan B: the face's openings as bands along it, `u` from its LEFT end
    # (the span_in[0] side) -- a gable dormer's one face carries them; a
    # shed dormer's two ends do not (its openings are on its front edge,
    # `_dormer_cheeks`)
    span_l, span_r = float(dormer.span_in[0]), float(dormer.span_in[1])
    bands = _face_openings(openings, span_l + span_r, z_base) if len(faces) == 1 else []
    parts = []
    for face, sgn in faces:
        ix, iy = sgn * ux * t, sgn * uy * t                      # inward along the ridge
        for side, sign in ((0, 1.0), (1, -1.0)):
            span = float(dormer.wall_span_in[side])               # control C: the walls
            if span <= RC.EPS:
                continue                                          # a shed's empty side
            n_seg = max(1, int(math.ceil(span / DORMER_CHEEK_STEP_IN)))
            stations = [span * k / n_seg for k in range(n_seg + 1)]

            def at(s, sign=sign, face=face):
                return Pt(face.x() + sign * nx * s, face.y() + sign * ny * s)

            def gap(q):
                return RC.surface_height(dormer, q) - 0.5 - RC.surface_height(host, q)

            def u_of(s, side=side):
                return span_l - s if side == 0 else span_l + s

            for s0, s1 in zip(stations, stations[1:], strict=False):
                for sa, sb, band in _split_by_bands(s0, s1, u_of, bands):
                    a, b = at(sa), at(sb)
                    ga, gb = gap(a), gap(b)
                    if ga <= RC.EPS and gb <= RC.EPS:
                        continue                                  # the host is above
                    if (ga > 0) != (gb > 0):                      # the host meets the rake
                        f = ga / (ga - gb)
                        cut = Pt(a.x() + (b.x() - a.x()) * f, a.y() + (b.y() - a.y()) * f)
                        if ga > 0:
                            b = cut
                        else:
                            a = cut
                    if math.hypot(b.x() - a.x(), b.y() - a.y()) <= RC.EPS:
                        continue
                    mid = Pt((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0)
                    in_host = RC._contains(host_fp, mid)
                    if _on_a_wall(a, b, walls, RC):
                        # plan C: a wall below this sub-segment climbs (a plain-wall
                        # dormer), whether on the host or at/past the eave -- no
                        # generated face. P5 §3 (0294 §3): the dormer's face opening
                        # here is cut into THAT climbing wall; record it for the
                        # wall loop (sill_z/head_z absolute). One projection.
                        if face_cuts_out is not None and band is not None:
                            face_cuts_out.append((a, b, band))
                        continue
                    ring = [a, b, Pt(b.x() + ix, b.y() + iy), Pt(a.x() + ix, a.y() + iy)]
                    top = [RC.surface_height(dormer, v) - 0.5 for v in ring]
                    if in_host:
                        base = [RC.surface_height(host, v) - 1.0 for v in ring]
                    elif skirt_z is not None:
                        # 0360 stage 3 (inc 3), notes 7b/7c: with a roof-skirt the
                        # face sits on the SLOPED skirt (the dormer bridges down to
                        # the host eave) instead of hanging to the flat attic floor.
                        base = [skirt_z(v) for v in ring]
                    else:
                        # CANTILEVER (sec 8.4, Patrick 2026-11-19): past the host
                        # eave, with NO wall below, the face drops to the attic
                        # FLOOR, which is closed underneath (`_cantilever_floor`)
                        # -- it no longer hangs open at the dormer's eave line.
                        base = [floor_z if floor_z is not None else dormer.eaves_h_in] * 4
                    parts.extend(_face_pieces(ring, top, base, band))
    return parts


def _cantilever_floor(dormer, host, roofclip_mod, others=(), floor_z=None):
    """DORMER_CONTROL_SPEC.md sec 8.4 (Patrick, 2026-11-19): the part of a
    dormer's footprint that reaches PAST its host -- over open air -- as plan
    polygons, so a flat floor can close the attic underneath a cantilevered
    dormer. Empty for a dormer that sits wholly on the host (no overhang). The
    host footprint is the convex eave rectangle, so splitting the dormer
    footprint by its edges and keeping the pieces whose centroid is outside it
    is exactly the overhang.

    THE FLOOR CLOSES OPEN AIR ONLY (0372 item B). Where ANOTHER roof is drawn
    under the overhang -- a lower roof whose footprint covers the piece and whose
    surface there is at or below the dormer floor `floor_z` -- the floor is NOT
    laid: that roof already closes the attic, and a flat slab over it stands
    proud (0372 §3 measured a hipped skirt 12 in below the floor, the slab proud
    at its corners and hanging in air past the hips). `others` are the building's
    other roofs (absolute geometry); only those dipping to or below `floor_z` are
    considered, so a plan with no lower roof under the overhang -- every design
    before this -- splits and keeps exactly as before (byte-identical)."""
    RC = roofclip_mod
    d_fp = RC.footprint_polygon(dormer)
    h_fp = RC.footprint_polygon(host)

    def _split_all(polys, cutter):
        out = polys
        n = len(cutter)
        for i in range(n):
            a, b = cutter[i], cutter[(i + 1) % n]
            d = RC.Pt(b.x() - a.x(), b.y() - a.y())
            if math.hypot(d.x(), d.y()) <= RC.EPS:
                continue
            out = [q for p in out for q in RC._split_by_line(p, a, d)]
        return out

    overhang = [p for p in _split_all([d_fp], h_fp)
                if not RC._contains(h_fp, RC._centroid(p))]
    if floor_z is None or not others:
        return overhang
    other_fps = [(g, RC.footprint_polygon(g)) for g in others]

    def _trim(piece, g, fp):
        """Keep the parts of `piece` where roof `g` is NOT a lower roof drawn
        beneath the floor: outside `g`'s footprint, or where its surface is at
        or ABOVE the floor. Where `g` is drawn BELOW the floor (the slab would
        stand proud) the part is dropped -- cut at the exact equal-height line
        (`surface(g) == floor_z`), split first by `g`'s own plane-change lines
        so each cell is affine, as the weld and territory cuts are."""
        kept = []
        for q in _split_all([piece], fp):
            if not RC._contains(fp, RC._centroid(q)):
                kept.append(q)                 # outside this roof: unaffected
                continue
            cells = [q]
            for pt, d in RC._cut_lines(g):
                cells = [c for cell in cells for c in RC._split_by_line(cell, pt, d)]
            for cell in cells:
                vals = [RC.surface_height(g, v) - floor_z for v in cell]
                if min(vals) >= -RC.EPS:
                    kept.append(cell)          # roof at/above the floor: keep
                    continue
                if max(vals) <= RC.EPS:
                    continue                   # roof below the floor: drop (proud)
                above, _ = RC._clip_by_values(cell, vals)   # keep surface >= floor
                if len(above) >= 3 and RC._area(above) > RC.MIN_CELL_AREA:
                    kept.append(above)
        return kept

    out = []
    for p in overhang:
        # a lower roof matters to THIS piece only if its footprint meets the
        # piece and it dips to or below the floor somewhere on it -- a roof
        # wholly ABOVE the floor over the piece (the common case) leaves the
        # piece untouched, so a plan with nothing truly beneath is unchanged.
        relevant = [(g, fp) for g, fp in other_fps
                    if (RC._contains(fp, RC._centroid(p))
                        or any(RC._contains(fp, v) for v in p))
                    and min(RC.surface_height(g, v) for v in p) <= floor_z + RC.EPS]
        pieces = [p]
        for g, fp in relevant:
            pieces = [k for q in pieces for k in _trim(q, g, fp)]
        out.extend(pieces)
    return out


def _balcony_overhang_deck(terr, host, RC):
    """DORMER_CONTROL_SPEC.md sec 8.5 (Patrick, 2026-11-19): the part of a BOUNDED
    balcony terrace (face -> front wall, across the width) that lies PAST the host
    footprint -- the cantilever, where there is no host roof to cut into a deck.
    Returns plan rings, so a cantilevered balcony's floor still reaches the walls.
    Empty when the terrace is unbounded (no wall) or sits wholly on the host."""
    _hid, face, u, n, wl, wr, _dz, lim = terr
    if not math.isfinite(lim):
        return []
    fwd = (-u[0], -u[1])
    bl = RC.Pt(face[0] + n[0] * wl, face[1] + n[1] * wl)
    br = RC.Pt(face[0] - n[0] * wr, face[1] - n[1] * wr)
    rect = [bl, RC.Pt(bl.x() + fwd[0] * lim, bl.y() + fwd[1] * lim),
            RC.Pt(br.x() + fwd[0] * lim, br.y() + fwd[1] * lim), br]
    h_fp = RC.footprint_polygon(host)
    pieces = [rect]
    nn = len(h_fp)
    for i in range(nn):
        a, b = h_fp[i], h_fp[(i + 1) % nn]
        pieces = [q for p in pieces
                  for q in RC._split_by_line(p, a, RC.Pt(b.x() - a.x(), b.y() - a.y()))]
    return [p for p in pieces if not RC._contains(h_fp, RC._centroid(p))]


def _wall_loops(walls, rooms, vx, level):
    """The closed loops the walls of `level` enclose, in PLAN space (no
    y-flip): every bounded face of the level's wall graph, plus every
    room outline of the level. A point inside any of them is INSIDE the
    level -- enclosed by its walls; outside all of them it is in the
    open, under nothing of that level but a roof's overhang.

    The faces are walked the standard way: each directed wall edge once,
    at every vertex turning to the next edge counter-clockwise (by
    `atan2` on raw plan coordinates) from the one it arrived on, so every
    face is traced with one orientation and the unbounded face with the
    other -- the bounded faces are the ones with NEGATIVE signed area in
    raw plan coordinates (`test_roof_overhang_3d.py` pins the sign on a
    box). A dangling wall is walked both ways inside its face and adds a
    zero-area spike; two walls that cross without sharing a vertex are
    not joined here any more than they are joined in the plan, so the
    loop they would bound does not exist. Each loop is `[(x, y), ...]`,
    for `_pip`."""
    edges = set()
    for w in walls:
        if w.get("level") != level:
            continue
        if w.get("type") == "beam":
            continue                    # a beam is not an enclosing wall
        a, b = w.get("v1"), w.get("v2")
        if a is None or b is None or a == b or a not in vx or b not in vx:
            continue
        pa, pb = vx[a], vx[b]
        if math.hypot(float(pb["x"]) - float(pa["x"]),
                      float(pb["y"]) - float(pa["y"])) < 1e-9:
            continue
        edges.add((a, b))
        edges.add((b, a))
    around = {}
    for a, b in edges:
        around.setdefault(a, []).append(b)
    xy = {vid: (float(vx[vid]["x"]), float(vx[vid]["y"])) for vid in around}
    for a, nbrs in around.items():
        ax, ay = xy[a]
        nbrs.sort(key=lambda b: math.atan2(xy[b][1] - ay, xy[b][0] - ax))
    loops = []
    seen = set()
    for start in sorted(edges):
        if start in seen:
            continue
        ring, cur = [], start
        while cur not in seen:
            seen.add(cur)
            a, b = cur
            ring.append(xy[a])
            nbrs = around[b]
            k = nbrs.index(a)
            cur = (b, nbrs[(k + 1) % len(nbrs)])
        if len(ring) < 3:
            continue
        signed = sum(ring[i][0] * ring[(i + 1) % len(ring)][1]
                     - ring[(i + 1) % len(ring)][0] * ring[i][1]
                     for i in range(len(ring))) / 2.0
        if signed < -1e-6:
            loops.append(ring)
    for r in rooms:
        if r.get("level") != level:
            continue
        ring = []
        for e in r.get("outline", []):
            v = vx.get(e.get("v"))
            if v is not None:
                ring.append((float(v["x"]), float(v["y"])))
        if len(ring) >= 3:
            loops.append(ring)
    return loops


def _dormer_wall_box(cover, roofclip_mod, grow=0.0):
    """The dormer's CHEEK-WALL BOX in plan: +/-`wall_span` off the ridge, face
    wall at p1 to the apex at p2 -- the ground where `_hidden_overhang_pieces`
    leaves the host unbuilt (a shed's FACE overhang extends the +normal side, as
    there). `grow` pushes every edge out by that much (0375 §2: a wall climbs
    into a dormer only inside this box grown by HALF the wall's own thickness;
    outside it the wall stops under the roof below). `grow=0.0` reproduces
    `_hidden_overhang_pieces`' own `wall_fp` exactly."""
    RC = roofclip_mod
    _, _, nx, ny = cover._axis()
    p1, p2 = cover.p1, cover.p2
    wl, wr = cover.wall_span_in
    if getattr(cover, "form", "gable") == "shed":
        wl = wl + float((getattr(cover, "overhang_in", None) or [0.0, 0.0])[0] or 0.0)
    if grow:
        ux, uy = p2.x() - p1.x(), p2.y() - p1.y()
        ln = math.hypot(ux, uy) or 1.0
        ux, uy = ux / ln, uy / ln
        p1 = RC.Pt(p1.x() - ux * grow, p1.y() - uy * grow)   # extend along the ridge
        p2 = RC.Pt(p2.x() + ux * grow, p2.y() + uy * grow)
        wl, wr = wl + grow, wr + grow                        # and across it
    return [RC.Pt(p1.x() + nx * wl, p1.y() + ny * wl),
            RC.Pt(p2.x() + nx * wl, p2.y() + ny * wl),
            RC.Pt(p2.x() - nx * wr, p2.y() - ny * wr),
            RC.Pt(p1.x() - nx * wr, p1.y() - ny * wr)]


def _hidden_overhang_pieces(geom, lifted, clip, terr, loops_of, roofclip_mod):
    """THE LOWER ROOF RUNS UNDER THE OVERHANG (Patrick, 2026-10-11, on his
    `short-angle-roof.json`, 0239-report.md read back and ordered at
    0240-report.md: *"When the gable ends overhang the walls they should
    not project the roof down. Instead the gable end that they cover
    should be projected up ... I want to see the lower roof intersect the
    upper floor then the gable ends of that floor project up to the
    second floor roof."*). The plan's clip hides a roof wherever a
    higher roof covers it, and until this the 3D mesh was the visible
    region and nothing else -- so under an upper roof's 12-inch gable
    overhang the lower roof stopped 12 inches short of the gable wall it
    should meet, with a vertical cut face, and the upper roof's open
    gable-end slab stood over a gap. The plan is right to show the upper
    roof there; the 3D builder is where the lower roof's hidden ground
    exists physically.

    THE RULE: the cells of this roof's OWN NOMINAL FOOTPRINT that the
    clip hid are meshed at the roof's own surface wherever the covering
    roof merely overhangs them -- the cell's centroid lies OUTSIDE EVERY
    WALL LOOP OF THE COVERING ROOF'S LEVEL (`_wall_loops`; his word:
    "the wall loop test is right"). Inside those loops the hidden ground
    is inside the upper storey, where it stays unbuilt, exactly as before
    (a joined end's closing ground under the second floor). The roof
    model has no overhang of its own on a gable end -- the ridge end is
    the rake tip -- so the walls are the only statement of where the
    covering level ends, and an eaves overhang comes out the same way.
    Nothing beyond the nominal footprint is considered: a joined end's
    extension is the clip's own ground, not the roof's.

    THE SEAM: where this roof's surface would rise ABOVE the covering
    roof's inside such a cell (a steep lower roof under a shallow upper
    eave), the cell is cut at the equal-height line and only the part
    below is built -- to the seam, not through it (`_clip_by_values` on
    the height difference, the same exact cut the clip's seams are).

    `geom` is the roof's own (relative) geometry, `lifted` the same in
    absolute height, `clip` its `RoofClip`; `terr` is `build_model`'s
    territory list `[(lifted, cells, dormer, level), ...]` for every roof
    of the building, `loops_of(level)` the covering level's wall loops.
    A cell under no other roof (blank ground the clip erased) is left as
    it was; a cell covered by a DORMER is not under an overhang -- the
    dormer stands on this roof -- and is left too; and a covering level
    WITH NO WALL LOOPS AT ALL states nothing about where it ends, so
    nothing is built under its roofs (the wall-less roof fixtures of
    `test_viewer_model.py` build as before). Returns the pieces
    to mesh as plan polygons, each split by the roof's own plane-change
    lines so it lies in one plane. Empty whenever nothing is hidden
    outside the covering walls, which is every design before his."""
    RC = roofclip_mod
    own = list(clip.region.cells)
    fp = RC.footprint_polygon(geom)
    xs = [p.x() for p in fp]
    ys = [p.y() for p in fp]
    bx0, bx1, by0, by1 = min(xs) - 1.0, max(xs) + 1.0, min(ys) - 1.0, max(ys) + 1.0

    def near(cell):
        cx = [c.x() for c in cell]
        cy = [c.y() for c in cell]
        return not (max(cx) < bx0 or min(cx) > bx1
                    or max(cy) < by0 or min(cy) > by1)

    others = [(lf, [c for c in cells if near(c)], dm, lid)
              for lf, cells, dm, lid in terr if lf is not lifted]
    others = [(lf, cs, dm, lid) for lf, cs, dm, lid in others if cs]
    if not others:
        return []
    pieces = [fp]
    for cells in [own] + [cs for _, cs, _, _ in others]:
        for cell in cells:
            n = len(cell)
            for i in range(n):
                a, b = cell[i], cell[(i + 1) % n]
                d = RC.Pt(b.x() - a.x(), b.y() - a.y())
                if math.hypot(d.x(), d.y()) <= RC.EPS:
                    continue
                pieces = [q for pc in pieces for q in RC._split_by_line(pc, a, d)]
    for pt, d in RC._cut_lines(geom):
        pieces = [q for pc in pieces for q in RC._split_by_line(pc, pt, d)]
    # A DORMER STANDS ONLY WITHIN ITS CHEEK-WALL BOX. Split the pieces along
    # each covering dormer's wall-box edges (±wall_span off its ridge, face
    # wall at p1 to apex at p2), so the strip under its EAVE OVERHANG parts
    # from the box as its own piece. Without this the whole hidden region is
    # one piece, centred in the box, and the overhang strip is skipped with
    # it -- the host then stops at the overhang, not the cheek walls
    # (Patrick, 2026-11: "the host roof must project all the way to the cheek
    # walls ... the cheek wall eaves are truncating the host roof").
    for lf, _cs, dm, _lid in others:
        if not dm:
            continue
        _, _, nx, ny = lf._axis()
        wl, wr = lf.wall_span_in
        bp1, bp2 = lf.p1, lf.p2
        box = [RC.Pt(bp1.x() + nx * wl, bp1.y() + ny * wl),
               RC.Pt(bp2.x() + nx * wl, bp2.y() + ny * wl),
               RC.Pt(bp2.x() - nx * wr, bp2.y() - ny * wr),
               RC.Pt(bp1.x() - nx * wr, bp1.y() - ny * wr)]
        for i in range(4):
            a, b = box[i], box[(i + 1) % 4]
            d = RC.Pt(b.x() - a.x(), b.y() - a.y())
            if math.hypot(d.x(), d.y()) <= RC.EPS:
                continue
            pieces = [q for pc in pieces for q in RC._split_by_line(pc, a, d)]
        # ...and along the dormer's whole roof FOOTPRINT, so each piece lies
        # wholly inside or outside it -- the eave cut below (which hollows the
        # dormer's room out of the host) then places a piece by its centroid.
        fpd = RC.footprint_polygon(lf)
        for i in range(len(fpd)):
            a, b = fpd[i], fpd[(i + 1) % len(fpd)]
            d = RC.Pt(b.x() - a.x(), b.y() - a.y())
            if math.hypot(d.x(), d.y()) <= RC.EPS:
                continue
            pieces = [q for pc in pieces for q in RC._split_by_line(pc, a, d)]

    # A DORMER'S ROOM IS ABOVE ITS EAVES. Host roof standing above a covering
    # dormer's eave plane, within that dormer's footprint, fills the dormer's
    # room and shows through its open gable face (Patrick, 2026-11-14, looking
    # in a dormer window: "I see what appears to be an extrusion of the roof").
    # Clip every host piece to AT OR BELOW the eaves of each dormer over it:
    # below the eaves the host is untouched, so it still projects to the cheek
    # walls (his 2026-11 request); above them it is the dormer's room, removed.
    # The chosen `coverer` can be an UNRELATED higher roof (a wing lapping over
    # the same ground), so this cut rides on the dormer's FOOTPRINT, not on the
    # coverer being the dormer -- it is applied to every piece built below.
    dormer_fps = [(lf, RC.footprint_polygon(lf))
                  for lf, _cs, dm, _lid in others if dm]

    def _below_dormer_eaves(pc):
        res = [pc]
        for lf_d, fpd_d in dormer_fps:
            res2 = []
            for q in res:
                if not RC._contains(fpd_d, RC._centroid(q)):
                    res2.append(q)
                    continue
                vals = [lf_d.eaves_h_in - RC.surface_height(lifted, v) for v in q]
                if min(vals) >= -RC.EPS:
                    res2.append(q)
                    continue
                under, _ = RC._clip_by_values(q, vals)
                if len(under) >= 3 and RC._area(under) > RC.MIN_CELL_AREA:
                    res2.append(under)
            res = res2
        return res

    out = []
    for pc in pieces:
        c = RC._centroid(pc)
        if any(RC._contains(cell, c) for cell in own):
            continue                                # visible: built already
        coverer = None
        for lf, cells, dm, lid in others:
            if any(RC._contains(cell, c) for cell in cells):
                h = RC.surface_height(lf, c)
                if coverer is None or h > coverer[0]:
                    coverer = (h, lf, dm, lid)
        if coverer is None:
            continue                                # blank ground: as before
        _h, cover, dormer, lid = coverer
        if dormer:
            # A dormer stands on this roof only within its CHEEK-WALL box
            # (±wall_span off the ridge, face wall at p1 to the apex at p2);
            # there the host stays unbuilt. Beyond the box, under the dormer's
            # EAVE OVERHANG, the host projects to the cheek walls (Patrick,
            # 2026-11: "the host roof must project all the way to the cheek
            # walls ... the cheek wall eaves are truncating the host roof under
            # the eaves") -- then `_below_dormer_eaves` cuts back whatever of
            # that would rise above the dormer's own eaves.
            # A SHED's FACE overhang hangs in front of its face, over the alcove
            # down to the house wall -- and the host under it, projected here,
            # rose right across that wall's window and buried it (Patrick,
            # 2026-11-20, `twoGableOneShed.json`: "the roof under the shed dormer
            # must be cut in a similar manner as the gable end dormer"). A gable's
            # own face has no such overhang, so its front is clean. The box
            # extends forward by the shed's FACE overhang (`_dormer_wall_box`),
            # so the host is CUT under the whole face the way it is cut under the
            # gable's footprint -- the cheek (side) overhangs, off the ridge ENDS,
            # are untouched, so their soffit still projects.
            wall_fp = _dormer_wall_box(cover, RC)
            if RC._contains(wall_fp, c):
                continue                            # the dormer box stands here
        else:
            loops = loops_of(lid)
            if not loops:
                continue                            # no walls: nothing stated
            if any(_pip((c.x(), c.y()), loop) for loop in loops):
                continue                            # inside the upper storey
        vals = [RC.surface_height(cover, v) - RC.surface_height(lifted, v)
                for v in pc]
        if min(vals) >= -RC.EPS:
            out.extend(_below_dormer_eaves(pc))
            continue
        under, _ = RC._clip_by_values(pc, vals)
        if len(under) >= 3 and RC._area(under) > RC.MIN_CELL_AREA:
            out.extend(_below_dormer_eaves(under))
    return out


def _wall_under_roofs(corners_xy, z_lo, z_hi, terr, z_base, roofclip_mod, t,
                      to_top=False, level=None, gable_dir=None, storey_above=None,
                      climb_cap=None, base_drop=False):
    """The solid piece of a wall over plan quad `corners_xy` (this file's
    world frame) between `z_lo` and `z_hi`, CAPPED AT THE ROOF SURFACE
    wherever a roof on its level is lower than `z_hi` -- Patrick's own
    instruction on R5a's check (2026-09-13): *"clip the walls to the roof
    when viewing in 3D. At the moment the walls stick up through the
    roof."* Returns `(verts, faces)` parts; exactly `[_box(...)]` when no
    roof touches the piece, so a plan without roofs (or with every roof
    above its wall tops) builds byte-identically to before.

    WHOSE SURFACE. `terr` is the level's roofs as `(geom, cells)` -- each
    roof's TERRITORY, the visible-region cells R4d/R4g assigned it (its
    whole footprint when it has no partner). The quad is split by every
    nearby cell's edge lines, so each resulting piece lies wholly inside or
    outside every cell; a piece inside a roof's territory is capped by THAT
    roof's surface (the one really over it -- not the lowest of every plane
    that happens to pass overhead, which under a cross gable would be the
    main's phantom plane continuing beneath the wing). A piece under no
    territory at all but within the wall's own thickness `t` of one -- the
    outer half of an eaves wall with no overhang, where the eave line sits
    on the wall's centreline -- takes that roof's surface CONTINUED past
    its edge (`surface_height` extends the planes), because otherwise a
    thin fin of wall would stand up beside every zero-overhang eave.
    Anything further from every roof keeps its full height: the roof does
    not cover it, and the model does not pretend.

    THE CAP. Within one territory piece the owner's surface is split into
    single planes by its own `_cut_lines` (ridge, hip lines), so on each
    sub-piece the height is affine; the level set at `z_hi` (roof above the
    wall top -> full height, `_clip_by_values` on the vertex differences,
    exact) and at `z_lo` (roof below the piece's base -> the piece is gone:
    a window header wholly above the roof) are the only two more cuts. A
    capped piece is a `_prism_slab` with its top ring `WALL_CAP_BELOW_ROOF_IN`
    under the surface -- the slab's underside and a half-inch of clearance
    -- and a flat bottom at `z_lo`. His first look had the cap ON the top
    surface, and the wall showed through the roof at grazing angles: two
    coplanar faces, one the roof's and one the wall's, and a depth test
    cannot order them. Nothing of the wall may share a face with the roof.
    Plan-space arithmetic throughout (`roofclip.py`'s own convex tools, on
    plan points with the y-flip undone), converted back at emission.

    UNDER A DORMER THE WALL RISES. `terr` entries are `(geom, cells,
    dormer)`; a piece whose owner is a dormer, when `to_top` says the
    piece runs to the wall's top (a pier or a header, not the wall under a
    sill), is capped at the DORMER's plane whether that is below or ABOVE
    the wall's own top -- Patrick's look at the first dormer (2026-09-24):
    *"the walls of the dormer are being drawn down from the dormer. It
    should show only the roof line and intersect with the walls under
    it."* So there are no dormer walls of its own; the house walls under
    it climb into its roof, the way a gable wall climbs into a gable.

    ACROSS LEVELS (R6.b). `terr` holds every roof of the BUILDING, each
    entry `(geom, cells, dormer, level)` with `geom` lifted to absolute
    height, so a wall on one level is capped by whichever roof is really
    over it, whatever level that roof stands on -- a ground-storey roof
    rising through the upper storey caps the upper walls it passes. The
    CLIMB stays on the dormer's own level (`level` is the wall's): a wall
    a storey below a dormer does not climb through the floor between --
    and, since 0254, the same for the GABLE climb below: a first-floor
    gable wall does not climb into a second-floor roof through the
    storey above (his house model's iteration 10: its header rose from
    the window head to the rake, through the upper wall and its window).

    THE GABLE WALL CLIMBS (Patrick, 2026-10-06, on his gable-end check plan:
    *"I want the roof to extend out as speced, then the wall which is
    covered by the roof to extend up to meet the roof"*). `gable_dir` is
    the wall's own plan direction when the wall is EXTERIOR, else None. A
    piece of such a wall whose owner is a roof (not a dormer) and whose
    direction is PERPENDICULAR to that roof's ridge (within
    `GABLE_WALL_ANGLE_TOL_DEG`) climbs exactly as a wall under a dormer
    does -- its top is the roof's underside wherever that is above the
    piece's base, however far above the wall's own height. That is the
    gable: the roof no longer closes its end with a triangle of roof
    material, so the wall beneath the rake must rise to it, to the ridge.
    Interior walls do not climb -- a partition under the ridge stops at
    the ceiling, as before -- and a wall parallel to the ridge (an eaves
    wall) meets the roof at the eaves as before."""
    if not terr or roofclip_mod is None:
        return [_box(corners_xy, z_lo, z_hi)]
    RC = roofclip_mod
    Pt = RC.Pt

    # 0367 stage 2: a territory may be a PYRAMID-ROOF surface, which does not fit
    # `roofclip`'s ridge-roof `surface_height` / `_cut_lines` / gable test. These
    # dispatch by type; for a ridge roof they are exactly the calls as before, so
    # a plan with no pyramid builds byte-identically (C3).
    def _surf(geom, c):
        return (geom.height_at(c) if isinstance(geom, _PyramidSurface)
                else RC.surface_height(geom, c))

    def _cuts(geom):
        return (geom.cut_lines(Pt) if isinstance(geom, _PyramidSurface)
                else RC._cut_lines(geom))

    def _climbs(geom):
        # a wall climbs into a pyramid when it is EXTERIOR (gable_dir set); a
        # pyramid has no single ridge, so the gable-perpendicular test is moot.
        if isinstance(geom, _PyramidSurface):
            return gable_dir is not None
        return gable_wall_of(geom)

    quad = [Pt(x, -y) for x, y in corners_xy]         # world -> plan
    xs = [q.x() for q in quad]
    ys = [q.y() for q in quad]
    bx0, bx1 = min(xs) - t, max(xs) + t
    by0, by1 = min(ys) - t, max(ys) + t

    def near(cell):
        cx = [c.x() for c in cell]
        cy = [c.y() for c in cell]
        return not (max(cx) < bx0 or min(cx) > bx1
                    or max(cy) < by0 or min(cy) > by1)

    # P1 (0297 §2): the climb is granted by ABSOLUTE height from any level, so
    # `nearby` carries the roof's own dormer flag `dm` (not `dm and lid==level`)
    # and `same` (lid==level) only as information; the climb no longer gates on
    # it -- the storey-above bound (`above_bounds`) replaces the level test.
    nearby = [(geom, [c for c in cells if near(c)], dm, lid == level)
              for geom, cells, dm, lid in terr]
    nearby = [(g, cs, dm, same) for g, cs, dm, same in nearby if cs]
    if not nearby:
        return [_box(corners_xy, z_lo, z_hi)]

    # split the quad by every nearby cell edge: each piece then lies wholly
    # inside or outside every cell
    pieces = [quad]
    for _, cells, _, _ in nearby:
        for cell in cells:
            n = len(cell)
            for i in range(n):
                a, b = cell[i], cell[(i + 1) % n]
                d = Pt(b.x() - a.x(), b.y() - a.y())
                pieces = [q for pc in pieces for q in RC._split_by_line(pc, a, d)]

    def owner_of(pc):
        # THE LOWEST ROOF OVER A PIECE OWNS IT. Territories do not overlap
        # except where a roof's hidden strip under another's overhang was
        # added to its territory (`_hidden_overhang_pieces`, 0242): there
        # the wall meets the lower roof first, and is capped by it -- the
        # eaves wall under the overhang keeps the same profile as beside
        # it (Patrick's "strange step where the overhang sits", 2026-10-11).
        c = RC._centroid(pc)
        best, best_h = (None, False, False), None
        for geom, cells, dm, same in nearby:
            if any(RC._contains(cell, c) for cell in cells):
                h = _surf(geom, c)
                if best_h is None or h < best_h:
                    best, best_h = (geom, dm, same), h
        if best[0] is not None:
            return best
        best_d = None
        for geom, cells, dm, same in nearby:
            for cell in cells:
                n = len(cell)
                d = min(RC._dist_to_segment(c, cell[i], cell[(i + 1) % n])
                        for i in range(n))
                if d > t:
                    continue
                h = _surf(geom, c)
                if (best_d is None or d < best_d - RC.EPS
                        or (abs(d - best_d) <= RC.EPS and h < best_h)):
                    best, best_d, best_h = (geom, dm, same), d, h
        return best

    def gable_wall_of(geom):
        """Is the wall a gable wall of `geom`: exterior, and perpendicular
        to its ridge?"""
        if gable_dir is None:
            return False
        rx, ry = geom.p2.x() - geom.p1.x(), geom.p2.y() - geom.p1.y()
        ln = math.hypot(rx, ry)
        if ln < 1e-9:
            return False
        cos = abs(gable_dir[0] * rx + gable_dir[1] * ry) / ln
        return cos <= math.sin(math.radians(GABLE_WALL_ANGLE_TOL_DEG))

    # 0375 §2: a wall climbs INTO a dormer only where it stands inside the
    # dormer's wall box (`_dormer_wall_box`, the ground the host is left unbuilt)
    # grown by HALF the wall's own thickness; outside it, under the overhangs,
    # `owner_of` -- the host/skirt really drawn below -- caps the wall as for any
    # wall (0370/0371 §3). The pieces are split at those grown-box edges below,
    # so a straddling piece is cut at the edge, never half-climbed as a whole.
    dormer_boxes = ([(g, cells, _dormer_wall_box(g, RC, t * 0.5))
                     for g, cells, dm, _s in nearby if dm] if to_top else [])

    def climb_dormer(pc):
        """A WALL UNDER A DORMER RISES TO IT, but only where it lies in the
        dormer's TERRITORY CELLS *and* inside its grown wall box (Patrick,
        2026-11: the gable ends of his front dormers were open; 0375 §2: and NOT
        the house walls that merely pass under its overhangs; 0380 §3: the box
        alone was not enough -- `dormer_over` at 2f39c90 also required the
        territory, and dropping it let a cheek wall uphill of the valley be cut
        at the dormer plane buried in the host. BOTH conditions hold). Where a
        dormer stands on a host, `owner_of` caps a wall at the HOST, leaving the
        dormer gable open; inside the box the wall must instead climb to the
        DORMER, closing the gable (its own window stays a void -- the 0248
        invariant, no dormer face generated). P1 (0297 §2): the dormer may be on
        ANY level. Returns the covering dormer whose surface is highest here, or
        None outside every box (or outside its territory)."""
        c = RC._centroid(pc)
        best, best_h = None, None
        for g, cells, box in dormer_boxes:
            if (any(RC._contains(cell, c) for cell in cells)
                    and RC._contains(box, c)):
                h = _surf(g, c)
                if best_h is None or h > best_h:
                    best, best_h = g, h
        return best

    def roof_beneath(sub):
        """The FIRST roof drawn beneath this piece's base (0375 §4 B): the
        highest NON-dormer roof whose territory covers the piece and whose
        surface is below the wall's base `z_lo`. None when the base stands over
        open air, OR when any roof drawn over the piece is AT OR ABOVE the base
        (0380 §4: that roof already buries the base, so the base is closed and
        nothing drops -- this is why the hipped CENTRE, where the hip is above
        the base, does not drop while the outer corners do, and why the lean-to
        face wall, with `rf4` drawn above the base across its whole width, drops
        nowhere). The old `h <= z_lo` test took the highest roof below and so
        skipped the one burying the base, dropping through it."""
        c = RC._centroid(sub)
        best, best_h = None, None
        for g, cells, dm, _s in nearby:
            if dm or not any(RC._contains(cell, c) for cell in cells):
                continue
            h = _surf(g, c)
            if h >= z_lo - RC.EPS:
                return None
            if best_h is None or h > best_h:
                best, best_h = g, h
        return best

    for _g, _cells, box in dormer_boxes:
        n = len(box)
        for i in range(n):
            a, b = box[i], box[(i + 1) % n]
            d = Pt(b.x() - a.x(), b.y() - a.y())
            if math.hypot(d.x(), d.y()) <= RC.EPS:
                continue
            pieces = [q for pc in pieces for q in RC._split_by_line(pc, a, d)]

    out, touched = [], False
    for pc in pieces:
        geom, dormer, _same = owner_of(pc)
        # a wall piece under a dormer climbs INTO the dormer, not up to the lower
        # host it caps against (above) -- only for the pieces that climb
        # (`to_top`); an under-sill band is unaffected
        if to_top:
            d_over = climb_dormer(pc)
            if d_over is not None:
                geom, dormer = d_over, True
        if geom is None:
            out.append(("flat", pc))
            continue
        # P1 (0297 §2, 0293 §2a): the climb is granted by ABSOLUTE height from
        # whatever level the roof stands on -- a gable wall, or any wall inside a
        # dormer's territory -- and BOUNDED at the base of the storey above
        # wherever that storey stands over the piece (`above_bounds`): a wall of
        # it on the line (`_on_a_wall`, reused) or a room of it over the piece.
        # Where nothing of the storey above is there, the climb runs to the roof
        # as before. This replaces the old same-level test, and so delivers
        # 0254's fix (an L1 gable no longer climbs through L2 to an L2 roof) by
        # the bound rather than by the level: L1 stops at L2's base and L2 closes
        # the gable with its own wall and window (0290 §3 item 2, 0293 §2a).
        climb = to_top and (dormer or _climbs(geom))
        def cap_z(v, geom=geom):
            return z_base + _surf(geom, v) - WALL_CAP_BELOW_ROOF_IN

        def climb_top(v, cap=climb_cap):
            tz = cap_z(v)
            return tz if cap is None else min(tz, cap)

        def above_bounds(sub):
            """The base of the storey directly above, where that storey stands
            over `sub` -- a room of it over the piece (its enclosing loops), or a
            wall of it ALONG the piece's line (`_on_a_wall`'s predicate, on a
            short segment through the centroid down the wall direction so the
            test is 'along the wall', as `_on_a_wall` requires). None otherwise."""
            if storey_above is None:
                return None
            ab_base, ab_walls, ab_loops = storey_above
            c = RC._centroid(sub)
            if any(_pip((c.x(), c.y()), loop) for loop in ab_loops):
                return ab_base
            if ab_walls and gable_dir is not None:
                gx, gy = gable_dir
                gl = math.hypot(gx, gy) or 1.0
                ax, ay = gx / gl * 3.0, gy / gl * 3.0
                if _on_a_wall(Pt(c.x() - ax, c.y() - ay),
                              Pt(c.x() + ax, c.y() + ay), ab_walls, RC):
                    return ab_base
            return None

        planar = [pc]
        for pt, d in _cuts(geom):
            planar = [q for cell in planar for q in RC._split_by_line(cell, pt, d)]
        # Split, too, at the edge of the storey above, so a climb piece never
        # STRADDLES where that storey begins or ends. `above_bounds` judges a
        # piece by its CENTROID: a header or pier that reaches a few inches past
        # the end of the storey-above wall (at a gable, the top/bottom wall of
        # the floor above) would then be capped at that storey's base over its
        # whole width -- with no wall climbing the overhang -- leaving a thin
        # vertical hole in the gable at the wall's end (Patrick, 2026-11-08: the
        # slivers at the ends of the L2 walls). The storey boundary that crosses
        # a gable wall is a wall of that storey running ACROSS the gable; split
        # by its line (the ones ALONG the gable only slice the plane uselessly).
        if climb and gable_dir is not None and storey_above is not None:
            gx, gy = gable_dir
            gl = math.hypot(gx, gy) or 1.0
            for ap, aq, _at in (storey_above[1] or ()):
                adx, ady = aq.x() - ap.x(), aq.y() - ap.y()
                al = math.hypot(adx, ady)
                if al <= RC.EPS:
                    continue
                if abs((gx * adx + gy * ady) / (gl * al)) > math.cos(math.radians(45.0)):
                    continue                       # runs along the gable: skip
                planar = [c for cell in planar
                          for c in RC._split_by_line(cell, ap, Pt(adx, ady))]
        for sub in planar:
            hs = [cap_z(v) for v in sub]
            if climb:
                bnd = above_bounds(sub)
                if bnd is not None:
                    # the storey above stands here: the wall stops at its base
                    # (that storey's wall climbs the rest). A flat piece.
                    if bnd > z_lo + RC.EPS:
                        touched = True
                        out.append(("boxto", (sub, bnd)))
                    continue
                # the wall climbs into the roof -- a dormer's, or the roof
                # whose gable this wall is: its top is the roof plane
                # wherever that is above the base. `climb_cap` (P5 §3, 2026-11-08:
                # a dormer face window sat ABOVE the host roof, so its under-sill
                # -- built to the host roof by `to_top=False` -- left the gable
                # open from the roof up to the sill, a slot down to the floor): the
                # under-sill of a wall-yield face window climbs the gable too, but
                # only to the SILL, so the wall below the window is solid.
                kept, _ = RC._clip_by_values(sub, [climb_top(v) - z_lo for v in sub])
                if len(kept) >= 3 and RC._area(kept) > RC.MIN_CELL_AREA:
                    touched = True
                    out.append(("capped", [(v.x(), -v.y(), climb_top(v)) for v in kept]))
                # 0375 §4 B (option b): a wall on a dormer's face/cheek line (it
                # climbed INTO the dormer, `dormer`) takes the generated piece's
                # BASE too -- it runs DOWN to the first roof drawn beneath its
                # base, only downward (where that roof is below `z_lo`), no infill
                # of another material: the same exterior wall, continued to meet
                # the skirt/host so no gap hangs under the face wall at the corner.
                if base_drop and dormer:
                    bg = roof_beneath(sub)
                    if bg is not None:
                        below, _ = RC._clip_by_values(
                            sub, [z_lo - _surf(bg, v) for v in sub])
                        if len(below) >= 3 and RC._area(below) > RC.MIN_CELL_AREA:
                            touched = True
                            out.append(("basedrop", (below, bg)))
                continue
            if min(hs) >= z_hi - RC.EPS:            # roof clear of the top
                out.append(("flat", sub))
                continue
            touched = True                          # the roof intrudes here
            above, _ = RC._clip_by_values(sub, [h - z_hi for h in hs])
            if len(above) >= 3 and RC._area(above) > RC.MIN_CELL_AREA:
                out.append(("flat", above))
            below, _ = RC._clip_by_values(sub, [z_hi - h for h in hs])
            if len(below) < 3 or RC._area(below) <= RC.MIN_CELL_AREA:
                continue
            hs_b = [cap_z(v) for v in below]
            kept, _ = RC._clip_by_values(below, [h - z_lo for h in hs_b])
            if len(kept) < 3 or RC._area(kept) <= RC.MIN_CELL_AREA:
                continue                            # wholly above the roof
            ring = [(v.x(), -v.y(), cap_z(v))
                    for v in kept]
            out.append(("capped", ring))
    if not touched:
        # P5 §3 / P4: a CLIMB-BAND HEADER (its nominal top is the `_CLIMB_TOP_IN`
        # sentinel far above any roof) that capped NOTHING lies wholly ABOVE the
        # roof -- there is no wall there, so it builds nothing. Without this the
        # `_box` fallback would extrude it up to ~100000 and blow the model's
        # z-extent (the dormer walls on the storey above hit this). A real wall
        # piece keeps the old meaning: no roof intrudes, so the full box stands.
        if z_hi - z_lo >= _CLIMB_TOP_IN - 1.0:
            return []
        return [_box(corners_xy, z_lo, z_hi)]       # nothing to cap: as before
    parts = []
    for kind, ring in out:
        if kind == "flat":
            world = [(v.x(), -v.y()) for v in ring]
            solid = _extrude(world, z_lo, z_hi)
            if solid is not None:
                parts.append(solid)
        elif kind == "boxto":
            sub, top_z = ring                       # P1: a flat cap at the storey-above base
            world = [(v.x(), -v.y()) for v in sub]
            solid = _extrude(world, z_lo, top_z)
            if solid is not None:
                parts.append(solid)
        elif kind == "basedrop":
            # 0375 §4 B: the face/cheek wall run DOWN to the roof below -- a flat
            # top at the wall base `z_lo`, a sloped bottom on the roof surface.
            below, bg = ring
            top_ring = [(v.x(), -v.y(), z_lo) for v in below]
            bottom_zs = [_surf(bg, v) for v in below]
            parts.append(_prism_slab(top_ring, 0.0, bottom_zs=bottom_zs))
        else:
            parts.append(_prism_slab(ring, 0.0, bottom_z=z_lo))
    return parts

def _heading_deg(p1, p2):
    """Plain-(x, y)-tuple heading, in degrees -- a Qt-free duplicate of
    `geometry.py`'s `heading_deg`, needed because that module's caller,
    `roofs.py`'s `nearest_eaves_wall`, imports PyQt6 directly (`from
    PyQt6.QtCore import *`), and this file must not (VIEWER_NOTES s1,
    `test_build_model_imports_neither_qt_nor_floorplanner`). Unlike
    `WALL_T` (data, loadable by path from a Qt-free module), this is
    behaviour reached only through a Qt-importing module, so there is no
    load-by-path escape -- the handful of lines are duplicated instead,
    same algorithm, asserted so a future drift shows up as a numeric
    mismatch rather than a silent one."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return None
    return math.degrees(math.atan2(dy, dx))


def _dist_point_segment(p, a, b):
    """Qt-free duplicate of `geometry.py`'s `dist_point_segment` -- see
    `_heading_deg`'s docstring for why this is a duplicate, not an import."""
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    ln2 = dx * dx + dy * dy
    if ln2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ln2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


ROOF_EAVES_ANGLE_TOL_DEG = 20.0   # matches roofs.py's EAVES_SEARCH_ANGLE_TOL_DEG
GABLE_WALL_ANGLE_TOL_DEG = 15.0   # a wall this close to perpendicular to a ridge is its gable wall
ROOF_DEFAULT_HALF_SPAN_IN = 144.0  # matches roofs.py's DEFAULT_HALF_SPAN_IN


# --------------------------------------------------------------------------
# furnishing solids -- one generator per `form` in the catalog
# --------------------------------------------------------------------------
# The catalog names a form per item; this is where a name becomes geometry.
# FIRST PASS: `box` and `slab` are built.  The rest are RECOGNISED but not yet
# implemented, and an item using one is built as a box and SAID SO in the
# report -- a known gap that announces itself is a different thing from a
# silent guess, which is what the deleted FURN table was.
#
# `prism` -- extruding the symbol's true SVG outline -- IS NOW BUILT, and it is
# also THE FALLBACK: a form whose own generator does not exist yet is drawn from
# its plan symbol rather than as a rectangle. See PRISM IS THE FALLBACK below.
KNOWN_FORMS = ("box", "slab", "seat", "bed", "basin", "enclosure", "vessel",
               "vehicle", "planting", "prism", "column")
BUILT_FORMS = ("box", "slab", "prism", "column")


# --------------------------------------------------------------------------
# vehicles -- lofted from a SIDE ELEVATION (0325)
# --------------------------------------------------------------------------
# A plan symbol is a top view, and a top view extruded is a block: the hood,
# the windshield rake, the wheel arches and the daylight under the sills are
# in the SIDE view. A vehicle may therefore carry `<id>.side.svg` (the
# manifest's `side_file`), and this is where it becomes a solid. The format
# is authored and documented in `_gen_assets.py` (SIDE_PROFILES); the short
# form: viewBox "0 0 LENGTH HEIGHT" in inches, nose at x = 0, ground at the
# bottom edge; each part a filled <polygon> or <circle> carrying
# data-material, data-inset and, for a part that exists once at each side,
# data-width.
#
# THE METHOD IS A LOFT BY STATIONS. Each part is cut by vertical lines along
# the vehicle; at each one the part is the span from its lowest to its highest
# point, and that span is given a WIDTH -- the vehicle's half-width, less the
# part's inset, less the plan rounding at the nose and tail, less the
# tumblehome above the beltline. Consecutive stations are joined. So one flat
# drawing yields a body that narrows toward its ends and leans in above the
# windows, with no second or third view to keep in agreement with it.
VEHICLE_STATION_IN = 3.0        # the longest slice, inches along the vehicle
_VEHICLE_EPS = 1e-3


def load_side_profile(path):
    """A vehicle side elevation as data, or None when the file is missing,
    malformed, or carries a `transform` (which this reader does not apply --
    the same refusal `svg_outlines` makes, for the same reason).

    Returns {"length", "height", "belt", "roof", "tumble", "round_front",
    "round_rear", "parts": [{"ring": [(s, z)], "material", "inset",
    "width" or None, "name"}]} with `z` already measured UP from the ground."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    vb = _nums(root.get("viewBox") or "")
    if len(vb) < 4 or vb[2] <= 0 or vb[3] <= 0:
        return None
    length, height = vb[2], vb[3]

    def attr(el, name, default):
        try:
            return float(el.get(name))
        except (TypeError, ValueError):
            return default

    parts = []
    for el in root.iter():
        if el.get("transform"):
            return None
        tag = el.tag.replace(SVG_NS, "")
        if tag not in ("polygon", "circle") or not _is_filled(el):
            continue
        if tag == "polygon":
            p = _nums(el.get("points", ""))
            ring = [(x, height - y) for x, y in zip(p[0::2], p[1::2], strict=False)]
        else:
            r = attr(el, "r", 0.0)
            ring = [(x, height - y) for x, y in
                    _ellipse_ring(attr(el, "cx", 0.0), attr(el, "cy", 0.0), r, r)]
        if len(ring) < 3 or _ring_area(ring) <= 1e-9:
            continue
        width = attr(el, "data-width", None)
        half = attr(el, "data-half", None)
        parts.append({"ring": ring,
                      "material": el.get("data-material") or "unknown",
                      "inset": attr(el, "data-inset", 0.0),
                      "width": width if width and width > 0 else None,
                      "half": half if half and half > 0 else None,
                      "name": el.get("data-part") or tag})
    if not parts:
        return None
    # data-plan: the top view's half-width along the vehicle, "s:half" pairs
    plan = []
    for token in (root.get("data-plan") or "").split():
        pair = token.split(":")
        try:
            plan.append((float(pair[0]), float(pair[1])))
        except (IndexError, ValueError):
            return None                   # a plan that cannot be read is no plan
    plan.sort()
    return {"length": length, "height": height, "plan": plan,
            "belt": attr(root, "data-belt", height),
            "roof": attr(root, "data-roof", height),
            "tumble": attr(root, "data-tumble", 0.0),
            "round_front": attr(root, "data-round-front", 0.0),
            "round_rear": attr(root, "data-round-rear", 0.0),
            "parts": parts}


def _span_at(ring, s):
    """(lowest, highest) point of a side-view ring on the vertical line at
    `s`, or None where the line misses it."""
    lo = hi = None
    n = len(ring)
    for i in range(n):
        (s0, z0), (s1, z1) = ring[i], ring[(i + 1) % n]
        if (s0 - s) * (s1 - s) > 0:
            continue                                  # both ends on one side
        if abs(s1 - s0) < 1e-12:
            cand = (z0, z1)
        else:
            t = (s - s0) / (s1 - s0)
            cand = (z0 + t * (z1 - z0),)
        for z in cand:
            lo = z if lo is None or z < lo else lo
            hi = z if hi is None or z > hi else hi
    return None if lo is None else (lo, hi)


def _vehicle_stations(ring, step):
    """Where to cut a part: just inside each end, just either side of every
    corner (so a step in the outline stays a step instead of smearing across
    a slice), and never further apart than `step`."""
    ss = sorted({p[0] for p in ring})
    s_min, s_max = ss[0], ss[-1]
    if s_max - s_min <= 4 * _VEHICLE_EPS:
        return []
    cuts = {s_min + _VEHICLE_EPS, s_max - _VEHICLE_EPS}
    for v in ss[1:-1]:
        cuts.add(v - _VEHICLE_EPS)
        cuts.add(v + _VEHICLE_EPS)
    n = max(1, int(math.ceil((s_max - s_min) / step)))
    for i in range(1, n):
        cuts.add(s_min + (s_max - s_min) * i / n)
    return sorted(c for c in cuts if s_min < c < s_max)


def _loft(sections):
    """One closed solid through a run of quadrilateral sections, each four
    `(x, y, z)` points in the same order. The sections share their vertices,
    so there are no interior walls; the two ends are capped. Wound outward by
    the sign of the enclosed volume -- the points come through `place`, which
    mirrors, so no fixed order could be trusted."""
    if len(sections) < 2:
        return None
    v = np.array([pt for sec in sections for pt in sec], dtype=float)
    faces = []
    for k in range(len(sections) - 1):
        a, b = 4 * k, 4 * k + 4
        for i in range(4):
            j = (i + 1) % 4
            faces.append((a + i, a + j, b + j))
            faces.append((a + i, b + j, b + i))
    last = 4 * (len(sections) - 1)
    faces += [(0, 2, 1), (0, 3, 2), (last, last + 1, last + 2),
              (last, last + 2, last + 3)]
    f = np.array(faces, dtype=int)
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    f = f[np.einsum("ij,ij->i", n, n) > 1e-16]          # drop collapsed slivers
    if len(f) == 0:
        return None
    tri = v[f]
    vol = float(np.einsum("ij,ij->i", tri[:, 0],
                          np.cross(tri[:, 1], tri[:, 2])).sum())
    if vol < 0.0:
        f = f[:, ::-1]
    return v, np.ascontiguousarray(f)


def build_vehicle(place, w, d, h, z0, profile):
    """{material: [(verts, faces), ...]} for one vehicle, lofted from its
    side elevation; {} when nothing could be built (the caller then draws the
    plan symbol, as before, and says so).

    `d` runs along the vehicle and `w` across it, the catalog's own sense.
    The profile is scaled to the catalog size rather than assumed equal to
    it. The nose is at the plan symbol's TOP edge, which is local +y here --
    the y flip `build_prism` documents."""
    if not profile or not profile.get("parts"):
        return {}
    L, H = profile["length"], profile["height"]
    if L <= 0 or H <= 0:
        return {}
    ks, kz = d / L, h / H
    half = w / 2.0
    belt, roof, tumble = profile["belt"], profile["roof"], profile["tumble"]
    rf, rr = profile["round_front"], profile["round_rear"]

    def rounding(s):
        """How far the plan outline has drawn in at `s`: a quarter circle of
        radius `rf` at the nose and `rr` at the tail, zero between."""
        if rf > 0 and s < rf:
            return rf - math.sqrt(max(rf * rf - (rf - s) ** 2, 0.0))
        if rr > 0 and s > L - rr:
            t = s - (L - rr)
            return rr - math.sqrt(max(rr * rr - t * t, 0.0))
        return 0.0

    def lean(z):
        if tumble <= 0 or roof - belt <= 1e-9:
            return 0.0
        return tumble * min(max((z - belt) / (roof - belt), 0.0), 1.0)

    plan = profile.get("plan") or []

    def side(s):
        """The body side at `s`, from the centreline: the footprint's half
        width, or the top view's own outline when the file gives one."""
        if not plan:
            return half
        if s <= plan[0][0]:
            return min(plan[0][1], half)
        for (s0, h0), (s1, h1) in zip(plan[:-1], plan[1:], strict=True):
            if s <= s1:
                t = 0.0 if s1 - s0 < 1e-12 else (s - s0) / (s1 - s0)
                return min(h0 + t * (h1 - h0), half)
        return min(plan[-1][1], half)

    def at(s, z, x):
        px, py = place(x, d / 2.0 - s * ks)
        return (px, py, z0 + z * kz)

    out = {}
    for part in profile["parts"]:
        ring = part["ring"]
        cuts = _vehicle_stations(ring, VEHICLE_STATION_IN)
        rows = []
        for s in cuts:
            span = _span_at(ring, s)
            if span is None:
                continue
            lo, hi = span
            if part.get("half") is not None:
                # placed from the CENTRELINE: not rounded, not leaned
                edge_lo = edge_hi = min(part["half"], half)
            else:
                base = side(s) - part["inset"] - rounding(s)
                edge_lo = min(base - lean(lo), half)
                edge_hi = min(base - lean(hi), half)
            rows.append((s, lo, hi, edge_lo, edge_hi))
        if len(rows) < 2:
            continue
        if part["width"] is None:
            sides = [(-1.0, 1.0)]                       # one solid, side to side
        else:
            sides = [(1.0, None), (-1.0, None)]         # a slab at each side
        for sign, other in sides:
            sections = []
            for s, lo, hi, e_lo, e_hi in rows:
                if other is None:
                    o_lo, o_hi = sign * e_lo, sign * e_hi
                    i_lo = sign * max(e_lo - part["width"], 0.0)
                    i_hi = sign * max(e_hi - part["width"], 0.0)
                else:
                    o_lo, o_hi = max(e_lo, 0.0), max(e_hi, 0.0)
                    i_lo, i_hi = -o_lo, -o_hi
                sections.append([at(s, lo, i_lo), at(s, lo, o_lo),
                                 at(s, hi, o_hi), at(s, hi, i_hi)])
            solid = _loft(sections)
            if solid is not None:
                out.setdefault(part["material"], []).append(solid)
    return out


_SIDE_CACHE = {}


def load_side(kind, specs, assets_dir=None):
    """`load_side_profile()` for a catalog kind, memoised per build."""
    if kind in _SIDE_CACHE:
        return _SIDE_CACHE[kind]
    spec = specs.get(kind) or {}
    d = assets_dir or _assets_dir()
    out = None
    if d and spec.get("side_file"):
        out = load_side_profile(os.path.join(d, str(spec["side_file"])))
    _SIDE_CACHE[kind] = out
    return out


def _load_parametric(filename, name):
    """A pure calculator from `floorplanner/parametric/`, loaded BY PATH for
    the reason `roofclip.py` is. None when it cannot be found."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "parametric", filename)
    try:
        spec = importlib.util.spec_from_file_location(name, cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod            # @dataclass looks its module up
        spec.loader.exec_module(mod)
        return mod
    except (OSError, AttributeError, ImportError, SyntaxError):
        sys.modules.pop(name, None)
        return None


# 0329: cabinets and appliances as PARTS. None when the file is missing: a
# cabinet then draws as the catalog box it always was, and the report says so.
CABGEO = _load_parametric("cabinet_geometry.py", "_fp_cabinet_geometry")

# 0492: the post / column calculator. None -> a post draws as the plain column
# box it always was.
POSTGEO = _load_parametric("post_geometry.py", "_fp_post_geometry")

# 0493: the sauna calculator. None -> a sauna draws as the catalog enclosure
# block it always was.
SAUNAGEO = _load_parametric("sauna_geometry.py", "_fp_sauna_geometry")

# 0493: sauna part -> the base material, tinted with a "#rrggbb" suffix
# (`_colour` resolves a sheen + a chosen colour). The glowing rocks reuse the
# warm `lamp` sheen; a renderer that honours lights also gets a point light.
_SAUNA_MATS = {
    "walls": "wood",
    "boards_light": "wood#c89a6b",
    "boards_dark": "wood#8a5a2b",
    "bench": "wood#b07d4a",
    "stove": "metal#3a3a3e",
    "stones": "stone",
    "rocks": "lamp#ff6a2a",
}


def build_sauna(state, place, z0):
    """({material: [(verts, faces), ...]}, light) for a parametric sauna whose
    floor is at `z0`, or ({}, None) when the calculator is missing. `light` is a
    warm point light at the glowing rocks (world coords, no id yet) for a
    renderer that uses `Model.lights`."""
    if SAUNAGEO is None:
        return {}, None
    g = SAUNAGEO.parts_3d(state or {})
    out = {}

    # The geometry is in the PLAN frame (y = depth, front at -d/2). A furnishing's
    # 3D local y is the NEGATION of that (the plan symbol is drawn y-DOWN, the
    # world is y-UP -- the flip `build_prism`/`build_cabinet` document as
    # `depth/2 - f`). Negate y here so the 3D matches the plan symbol instead of
    # mirroring it; `_box` re-winds, so the swap of y0/y1 is only to keep the
    # rectangle's min/max order.
    def add(mat, x0, x1, y0, y1, za, zb):
        if zb - za <= 1e-6 or x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6:
            return
        out.setdefault(mat, []).append(
            _box(_plan_quad(place, x0, x1, -y1, -y0), z0 + za, z0 + zb))

    for box in g["walls"]:
        add(_SAUNA_MATS["walls"], *box)
    for box, tone in g["boards"]:
        add(_SAUNA_MATS["boards_%s" % tone], *box)
    for box in g["bench"]:
        add(_SAUNA_MATS["bench"], *box)
    for box in g["stove"]:
        add(_SAUNA_MATS["stove"], *box)

    def lump(mat, cx, cy, cz, r):
        ring = [place(cx + r * math.cos(2.0 * math.pi * (i + 0.5) / 8),
                      -cy + r * math.sin(2.0 * math.pi * (i + 0.5) / 8))
                for i in range(8)]
        solid = _extrude(ring, z0 + cz - r * 0.5, z0 + cz + r * 0.5)
        if solid is not None:
            out.setdefault(mat, []).append(solid)

    for rock in g["stones"]:
        lump(_SAUNA_MATS["stones"], *rock)
    for rock in g["rocks"]:
        lump(_SAUNA_MATS["rocks"], *rock)

    light = None
    if g.get("glow"):
        gx, gy, gz = g["glow"]
        wx, wy = place(gx, -gy)
        light = {"pos": (wx, wy, z0 + gz), "colour": (1.0, 0.45, 0.16),
                 "lumens": 300.0, "kind": "point", "cone_deg": 0.0}
    return out, light


def build_post(state, place, w, height, z0):
    """[(verts, faces), ...] for a styled post of total `height`, standing on
    `z0`. `place(lx, ly) -> (x, y)` carries the item's rotation and position.
    Falls back to a plain square column when the calculator is missing."""
    if POSTGEO is None:
        return [_box(_plan_quad(place, -w / 2, w / 2, -w / 2, w / 2),
                     z0, z0 + height)]
    out = []
    for seg in POSTGEO.profile(state or {}, height):
        za, zb = z0 + seg["z0"], z0 + seg["z1"]
        if zb - za <= 1e-6:
            continue
        r = seg["r"]
        if seg["shape"] == "ngon" and seg["n"] >= 3:
            n = int(seg["n"])
            ring = [place(r * math.cos(2.0 * math.pi * (i + 0.5) / n),
                          r * math.sin(2.0 * math.pi * (i + 0.5) / n))
                    for i in range(n)]
            solid = _extrude(ring, za, zb)
            if solid is not None:
                out.append(solid)
        else:                                   # a square box
            out.append(_box(_plan_quad(place, -r, r, -r, r), za, zb))
    return out


def build_cabinet(preset, state, room_style, place, floor_z, ceiling_in=96.0):
    """({material: [(verts, faces), ...]}, light) for a cabinet, an
    appliance, an island or a light fixture, or ({}, None) when it cannot be
    built. `light` is the fixture's LIGHT SOURCE in world coordinates (see
    `Model.lights`), or None for anything that gives off none.

    `preset` is the manifest's `cabinet` entry, `state` the furnishing's own
    parameters, `room_style` its room's `properties.style`. A part's `f` is
    distance out from the wall, and the plan symbol is drawn back-up, so it
    maps to local y as `depth / 2 - f` -- the y flip `build_prism` documents.
    Heights are above the LEVEL's floor: a wall cabinet's parts already start
    at its mounting height, so the catalog's `elevation_in` is not added."""
    cg = CABGEO
    if cg is None or not preset:
        return {}, None
    st = cg.normalize_state(state, preset)
    _w, d = cg.footprint(st)
    mats = cg.resolve_materials(st, room_style)
    # 0439: a part's `f` is normally distance out from the BACK wall, so it maps
    # to local y as `d/2 - f` (a REFLECTION, back-up). The wet room authors its
    # plan with f = 0 at the FRONT and draws its 2D symbol back-up via `flip_f`,
    # so its correct local y is `f - d/2` (a TRANSLATION) -- without this the 3D
    # is a front/back MIRROR of the plan and the dialog (Patrick, 2026-12-13).
    flip_wet = st.get("model") == "wet_room"

    def plan_y(f):
        return (f - d / 2.0) if flip_wet else (d / 2.0 - f)

    out = {}
    for part in cg.cabinet_parts(st, room_style, ceiling_in):
        faces = getattr(part, "faces", None)
        if faces is not None:
            # 0398 §2: a Mesh part carries its own verts and triangles. Each
            # vertex (x, f, z) maps to the world the same way a quad corner does
            # -- place(x, plan_y(f)), z above the level floor. The default map is
            # a REFLECTION, which reverses winding, so each triangle is flipped
            # (0398 §3.6) to keep a helper's outward faces outward; the wet room's
            # map is a translation, so there its winding is kept as-is.
            verts = [(*place(x, plan_y(f)), floor_z + z) for x, f, z in part.verts]
            tris = (list(faces) if flip_wet
                    else [(t[0], t[2], t[1]) for t in faces])
            solid = (np.array(verts, dtype=float), np.array(tris, dtype=int))
        else:
            quad = [place(x, plan_y(f)) for x, f in part.quad]
            # 0338: a part's plan outline is a quad or any CONVEX ring (a toilet
            # bowl, a tub's rounded corner)
            solid = (_box(quad, floor_z + part.z0, floor_z + part.z1)
                     if len(quad) == 4
                     else _ngon_prism(quad, floor_z + part.z0, floor_z + part.z1))
        out.setdefault(mats.get(part.role, "unknown"), []).append(solid)
    light = None
    src = cg.light_source(st, ceiling_in)
    if src is not None:
        lx, lf, lz = src["pos"]
        wx, wy = place(lx, d / 2.0 - lf)
        light = dict(src, pos=(wx, wy, floor_z + lz))
    return out, light


def _ngon_prism(ring_xy, z0, z1):
    """Prism over a CONVEX plan ring of any length, wound outward -- `_box`
    for more than four corners."""
    p = list(ring_xy)
    n = len(p)
    a2 = sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1]
             for i in range(n))
    if a2 < 0:
        p = p[::-1]
    v = np.array([(x, y, z0) for x, y in p] + [(x, y, z1) for x, y in p],
                 dtype=float)
    f = []
    for i in range(1, n - 1):
        f += [[0, i + 1, i], [n, n + i, n + i + 1]]
    for i in range(n):
        j = (i + 1) % n
        f += [[i, j, j + n], [i, j + n, i + n]]
    return v, np.array(f, dtype=int)


def _clip_half(ring, a, b, keep_left):
    """The part of a convex `ring` on one side of the line a->b."""
    out = []
    n = len(ring)
    ex, ey = b[0] - a[0], b[1] - a[1]
    sign = 1.0 if keep_left else -1.0

    def side(p):
        return sign * (ex * (p[1] - a[1]) - ey * (p[0] - a[0]))

    for i in range(n):
        p, q = ring[i], ring[(i + 1) % n]
        sp, sq = side(p), side(q)
        if sp >= 0.0:
            out.append(p)
        if (sp > 0.0 and sq < 0.0) or (sp < 0.0 and sq > 0.0):
            t = sp / (sp - sq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def _ring_area2(ring):
    n = len(ring)
    return sum(ring[i][0] * ring[(i + 1) % n][1]
               - ring[(i + 1) % n][0] * ring[i][1] for i in range(n))


def _minus_convex(ring, hole):
    """A convex `ring` with the convex `hole` cut out of it, as convex
    pieces. Peels the ring one hole edge at a time: what lies OUTSIDE edge i
    is kept, what lies inside goes on to edge i + 1; whatever survives every
    edge is inside the hole and is dropped."""
    h = list(hole)
    if _ring_area2(h) < 0:
        h = h[::-1]                                  # counter-clockwise
    pieces, rest = [], list(ring)
    m = len(h)
    for i in range(m):
        if len(rest) < 3:
            break
        a, b = h[i], h[(i + 1) % m]
        outside = _clip_half(rest, a, b, keep_left=False)
        if len(outside) >= 3 and abs(_ring_area2(outside)) > 1e-6:
            pieces.append(outside)
        rest = _clip_half(rest, a, b, keep_left=True)
    return pieces


def _cut_holes(tri, holes):
    """One floor triangle less every stairwell quad: convex 2D rings."""
    pieces = [list(tri)]
    for hole in holes:
        nxt = []
        for ring in pieces:
            nxt.extend(_minus_convex(ring, hole))
        pieces = nxt
    return pieces


def stair_openings(doc, lv):
    """[(z_foot, z_head, quad)] -- for every PARAMETRIC stair, the world-frame
    quads of its stairwell and the heights of its foot and head (0338). A floor between
    the stair's foot and its head, and its own storey's ceiling, are cut
    open over these. A legacy stair (no parameters) cuts nothing."""
    sg = STAIRGEO
    if sg is None:
        return []
    elevs = [float(L.get("elevation_in", 0.0) or 0.0)
             for L in doc.get("levels", [])]
    out = []
    for fu in doc.get("furnishings", []):
        if fu.get("kind") != "stairs" or fu.get("level") not in lv:
            continue
        z0 = float(lv[fu["level"]].get("elevation_in", 0.0) or 0.0)
        rise, quads = sg.stairwell(fu.get("state"), z0, elevs)
        if not quads:
            continue
        pos = fu.get("pos") or [0, 0]
        cx, cy = float(pos[0]), -float(pos[1])
        a = math.radians(-float(fu.get("rotation", 0.0)))
        ca, sa = math.cos(a), math.sin(a)
        for q in quads:
            world = [(cx + x * ca - (-y) * sa, cy + x * sa + (-y) * ca)
                     for x, y in q]
            out.append((z0, z0 + rise, world))
    return out


def _load_stair_geometry():
    """0323: the stair calculator, `floorplanner/parametric/stair_geometry.py`,
    loaded BY PATH for the reason `roofclip.py` is -- importing the package
    would drag in the editor. That file imports nothing but `math` and
    `dataclasses`, so the editor's plan symbol, its properties dialog and
    this viewer's solid all come from ONE calculation. None when it cannot
    be found: a parametric stair then falls back to the catalog box, and the
    report says so. (Registered in `sys.modules` because `dataclasses`
    looks its defining module up there.)"""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "parametric", "stair_geometry.py")
    name = "_fp_stair_geometry"
    try:
        spec = importlib.util.spec_from_file_location(name, cand)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    except (OSError, AttributeError, ImportError, SyntaxError):
        sys.modules.pop(name, None)
        return None


STAIRGEO = _load_stair_geometry()


def _prism8(near, far):
    """A solid between two matching quads -- `near` and `far` are four
    `(x, y, z)` points each, corresponding in order. Used for a stair
    stringer, which is a sloped slab and so not a plan-quad `_box`.

    The winding is settled BY THE CENTROID rather than by trusting the
    caller's point order: the solid is convex, so a face whose normal points
    toward the centroid is simply flipped. The points arrive through
    `place`, which mirrors y, so no fixed order would survive anyway."""
    v = np.array(list(near) + list(far), dtype=float)
    quads = [(0, 1, 2, 3), (4, 7, 6, 5)]
    for i in range(4):
        j = (i + 1) % 4
        quads.append((i, i + 4, j + 4, j))
    c = v.mean(axis=0)
    faces = []
    for a, b, cc, d in quads:
        for tri in ((a, b, cc), (a, cc, d)):
            p0, p1, p2 = v[tri[0]], v[tri[1]], v[tri[2]]
            n = np.cross(p1 - p0, p2 - p0)
            if float(np.dot(n, n)) < 1e-18:
                continue                              # a degenerate sliver
            if float(np.dot(n, (p0 + p1 + p2) / 3.0 - c)) < 0.0:
                tri = (tri[0], tri[2], tri[1])
            faces.append(tri)
    return v, np.array(faces, dtype=int).reshape(-1, 3)


def build_stair(state, place, z0, this_elev, elevations):
    """[(verts, faces), ...] for a PARAMETRIC stair, or None when `state`
    carries no stair parameters (a stair saved before 0323), the calculator
    is missing, or the parameters do not make a stair -- the caller then
    draws the catalog box, as it always did.

    `place` takes the item's own local axes, centred on its footprint; the
    calculator works from the foot of the first flight with y running DOWN
    the plan, so a point is shifted to the footprint centre and its y
    negated -- the same flip `build_prism` documents."""
    sg = STAIRGEO
    if sg is None or not sg.is_parametric_state(state):
        return None
    try:
        geom, _rise, _ok = sg.geometry_from_state(state, this_elev, elevations)
    except sg.StairError:
        return None
    if geom.tread_count < 1:
        return None
    cx = (geom.bbox[0] + geom.bbox[2]) / 2.0
    cy = (geom.bbox[1] + geom.bbox[3]) / 2.0

    def at(x, y):
        return place(x - cx, -(y - cy))

    parts = []
    for solid in sg.solids(geom):
        if solid[0] == "box":
            _tag, quad, lo, hi = solid
            if hi - lo <= 1e-9:
                continue
            parts.append(_box([at(x, y) for x, y in quad], z0 + lo, z0 + hi))
        else:
            _tag, near, far = solid
            parts.append(_prism8([(*at(x, y), z0 + z) for x, y, z in near],
                                 [(*at(x, y), z0 + z) for x, y, z in far]))
    return parts


def _plan_quad(place, x0, x1, y0, y1):
    """The four world corners of a local axis-aligned rectangle."""
    return [place(x0, y0), place(x1, y0), place(x1, y1), place(x0, y1)]


def build_prism(place, w, d, h, z0, outline, form="prism"):
    """The plan symbol, extruded. `outline` is `svg_outlines()`'s return.

    `form` is the item's CATALOG form (`"vessel"`, `"enclosure"`, ...), not the
    generic `"prism"` dispatch tag `build_model` reassigns once it decides to
    fall back here -- the caller must pass the real one through, or this
    cannot tell a tub from a shower stall. Defaults to `"prism"`, which is
    deliberately not `"enclosure"`: an item whose catalog form literally is
    `prism` was never a room, so it keeps the general (vessel-shaped) rule
    below rather than needing a special case of its own.

    THE MAPPING, and the y flip in it is not cosmetic. A symbol point `(sx, sy)`
    sits at `(px - W/2 + sx, py - H/2 + sy)` in the EDITOR's scene, where y
    grows downward; this viewer's world has y growing the other way (`cy` is
    `-pos[1]`). So local y is `H/2 - sy`, not `sy - H/2`. Get it wrong and every
    asymmetric item renders mirrored -- which is exactly the class of fault the
    deleted furniture table shipped for months (three kinds rotated 90 degrees
    because width and depth were transposed).

    Scaled by `w/W`, `d/H` rather than assumed equal, so an item whose document
    size differs from its symbol's viewBox still comes out the right size.

    RETURNS (body_parts, region_parts) -- TWO LISTS, NOT ONE (handoff 0018
    SS6: "materials attach to PARTS, not to ITEMS"). `region_parts` is the
    well or the raised region -- a vessel's water, an enclosure's bench or
    stove -- which the caller may colour differently from the body. A
    "beside" part (a chair back beside its seat, not covered by this
    ruling's table) stays grouped with the body, so every item this ruling
    does not touch keeps today's one-material behaviour unchanged. Both
    lists are `[]` when nothing could be extruded, which the caller reports.
    """
    shapes, (vw, vh) = outline
    if not shapes or vw <= 0 or vh <= 0:
        return [], []
    sx, sy = w / vw, d / vh

    def to_world(ring):
        return [place((x - vw / 2.0) * sx, (vh / 2.0 - y) * sy)
                for x, y in ring]

    # THE BODY may state its own height. A sofa's catalog `height_in` is 32 --
    # the BACK -- so a body that used it extruded the whole seat to back height
    # and read as a slab. `height_in` stays the item's OVERALL height, which is
    # what the box fallback needs; the body says how far IT rises.
    body = shapes[0]
    body_h = body.h if body.h is not None else h

    # A VESSEL'S INTERNAL REGION IS A RECESS; AN ENCLOSURE'S IS A SOLID
    # STANDING ON THE FLOOR (handoff 0018 SS4) -- and "ON THE FLOOR" IS THE
    # PART THAT CHANGES THE EXTRUSION, NOT JUST THE CLASSIFICATION.
    #
    # "on_body" (a pillow on a mattress, a back on a seat) sits ON TOP of the
    # body: it extrudes from body_h up to its own height, and that formula
    # ONLY makes sense when body_h is the item's own surface -- furniture,
    # where the region genuinely rests on something.
    #
    # An enclosure's body_h is the WALL height, not a surface anything rests
    # on, so a bench or a stove must extrude from THE FLOOR (z0) to its own
    # height -- THE SAME FORMULA "beside" already uses. The first cut of this
    # fix reused the on_body formula for enclosures too and built walk_in_
    # shower's bench spanning 18in TO 78in -- a column hanging near the
    # ceiling -- instead of 0 to 18in standing on the floor. Caught by
    # dumping the mesh's own bounding box, not by the roof-over signal, which
    # only ever asked about the CAP and had nothing to say about where the
    # bench itself ended up.
    #
    # NOT A HEIGHT THRESHOLD: the split is categorical, on the catalog's own
    # form, not on body_h -- a threshold here would repeat the
    # lawnmower/snowblower mistake (0012-ruling.md) one level up.
    is_enclosure = form == "enclosure"
    wells, on_body, grounded, beside = [], [], [], []
    for p in shapes[1:]:
        if not p.nested:
            beside.append(p)
        elif p.h is None:
            continue                 # decoration: it would z-fight the face
        elif is_enclosure:
            grounded.append(p)       # a bench, a stove -- stands on the floor
        elif p.h < body_h:
            wells.append(p)          # a tub's well, a sink's bowl
        else:
            on_body.append(p)        # a pillow, a headrest -- sits ON the body

    body_parts, region_parts = [], []
    well_rings = [to_world(p.ring) for p in wells]
    body_ring = to_world(body.ring)

    if well_rings:
        top = _cap(body_ring, well_rings, z0 + body_h, up=True)
        if top is None:
            # A hole that will not bridge falls back to a SOLID body rather
            # than to a wrong one, and the caller reports it.
            body_parts.append(_extrude(body_ring, z0, z0 + body_h))
            well_rings = []
        else:
            body_parts.append(top)
            body_parts.append(_cap(body_ring, [], z0, up=False))
            body_parts.append(_wall(body_ring, z0, z0 + body_h, outward=True))
            for p, wr in zip(wells, well_rings, strict=True):
                region_parts.append(_wall(wr, z0 + p.h, z0 + body_h,
                                          outward=False))
                region_parts.append(_cap(wr, [], z0 + p.h, up=True))
    else:
        body_parts.append(_extrude(body_ring, z0, z0 + body_h))

    for p in on_body:                 # sits ON the body -- a region
        region_parts.append(_extrude(to_world(p.ring), z0 + body_h, z0 + p.h))
    for p in grounded:                 # stands on the FLOOR -- also a region
        region_parts.append(_extrude(to_world(p.ring), z0, z0 + p.h))
    for p in beside:                 # its own column, from the floor -- BODY
        top = z0 + (p.h if p.h is not None else h)
        body_parts.append(_extrude(to_world(p.ring), z0, top))

    return ([o for o in body_parts if o is not None],
            [o for o in region_parts if o is not None])


def build_solid(form, place, w, d, h, z0, outline=None):
    """[(verts, faces), ...] for one furnishing, in its own local frame.

    `place(lx, ly) -> (x, y)` carries rotation and position, so a generator
    only has to think in the item's own axes.  `z0` is the UNDERSIDE (the
    level's floor plus the catalog's elevation_in), so a wall-hung item is
    built exactly like a floor-standing one, higher up.

    `outline` is the item's plan symbol when one could be read; `prism` needs
    it and every other generator ignores it.

    THIS FUNCTION'S CONTRACT STAYS A SINGLE FLAT LIST -- `build_prism`'s own
    body/region split (0018 SS6) is flattened back together here, because
    `build_solid` has no `region_material` parameter to route a second list
    to. Only `build_model`'s direct call to `build_prism` uses the split;
    every other caller of THIS function keeps one material per item, exactly
    as before."""
    z1 = z0 + h
    if form == "column":
        # 0258 (plan E): a post -- the plan footprint as one prism from the
        # underside to `h` above it, where `build_model` has already made
        # `h` the height to the roof over it (`_roof_underside_at`), or the
        # catalog's own height when nothing stands over it
        return [_box(_plan_quad(place, -w / 2, w / 2, -d / 2, d / 2), z0, z1)]
    if form == "prism":
        body, region = build_prism(place, w, d, h, z0,
                                   outline or ([], (0.0, 0.0)))
        parts = body + region
        if parts:
            return parts
        # falls through to the box -- the CALLER reports it, because only the
        # caller knows which kind this was
    if form == "slab":
        # A top on legs: table, desk, workbench, machine table.  The top is a
        # real thickness rather than a plane, because a zero-thickness top
        # z-fights and casts no shadow under the Qt Quick 3D path.
        t = min(2.0, max(0.75, h * 0.08))
        leg = min(3.0, w / 8.0, d / 8.0)
        parts = [_box(_plan_quad(place, -w / 2, w / 2, -d / 2, d / 2),
                      z1 - t, z1)]
        if leg > 0.1 and z1 - t > z0 + 1e-6:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    x0 = sx * (w / 2 - leg) if sx > 0 else sx * w / 2
                    x1 = sx * w / 2 if sx > 0 else sx * (w / 2 - leg)
                    y0 = sy * (d / 2 - leg) if sy > 0 else sy * d / 2
                    y1 = sy * d / 2 if sy > 0 else sy * (d / 2 - leg)
                    parts.append(_box(_plan_quad(place, x0, x1, y0, y1),
                                      z0, z1 - t))
        return parts
    # box, and every form whose own generator is still to come
    return [_box(_plan_quad(place, -w / 2, w / 2, -d / 2, d / 2), z0, z1)]


def _merge(parts):
    """Concatenate (verts, faces) pairs into one mesh."""
    vs, fs, off = [], [], 0
    for v, f in parts:
        vs.append(v)
        fs.append(f + off)
        off += len(v)
    if not vs:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    return np.vstack(vs), np.vstack(fs)


# --------------------------------------------------------------------------
# polygon triangulation (ear clipping -- keeps this file dependency-free)
# --------------------------------------------------------------------------

def _area2(poly):
    s = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s


def _in_tri(p, a, b, c):
    def sign(u, v, w):
        return (u[0] - w[0]) * (v[1] - w[1]) - (v[0] - w[0]) * (u[1] - w[1])
    d1, d2, d3 = sign(p, a, b), sign(p, b, c), sign(p, c, a)
    neg = (d1 < -1e-12) or (d2 < -1e-12) or (d3 < -1e-12)
    pos = (d1 > 1e-12) or (d2 > 1e-12) or (d3 > 1e-12)
    return not (neg and pos)


def clean_ring(poly, eps=1e-6):
    """Make a ring safe to ear-clip.  Returns (points, [what was removed]).

    Three degeneracies actually occur in saved plans, so all three are handled
    and each is NAMED rather than silently swallowed:
      * repeated points  -- a corner stored twice
      * spikes / slits   -- the outline runs out to a vertex and back along the
                            same line (ring[i-1] == ring[i+1]); zero area, but
                            it stalls ear clipping dead
      * collinear points -- a corner where a wall was split; carries no shape
    """
    pts = [tuple(map(float, p)) for p in poly]
    notes = []

    def dedupe(seq):
        out = []
        for p in seq:
            if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
                out.append(p)
        while (len(out) > 1 and abs(out[0][0] - out[-1][0]) <= eps
               and abs(out[0][1] - out[-1][1]) <= eps):
            out.pop()
        return out

    n0 = len(pts)
    pts = dedupe(pts)
    if len(pts) != n0:
        notes.append(f"{n0 - len(pts)} repeated corner(s)")

    spikes = 0
    changed = True
    while changed and len(pts) > 3:
        changed = False
        m = len(pts)
        for i in range(m):
            a, c = pts[(i - 1) % m], pts[(i + 1) % m]
            if abs(a[0] - c[0]) <= eps and abs(a[1] - c[1]) <= eps:
                j = (i + 1) % m
                for k in sorted((i, j), reverse=True):
                    del pts[k]
                pts = dedupe(pts)
                spikes += 1
                changed = True
                break
    if spikes:
        notes.append(f"{spikes} zero-width spur(s)")

    m = len(pts)
    keep = []
    for i in range(m):
        a, b, c = pts[(i - 1) % m], pts[i], pts[(i + 1) % m]
        cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cr) > 1e-7:
            keep.append(b)
    if len(keep) >= 3 and len(keep) != m:
        notes.append(f"{m - len(keep)} collinear corner(s)")
        pts = keep

    return pts, notes


def triangulate(poly):
    """Ear-clip a simple polygon.  Returns index triples into `poly`.

    Assumes `poly` has already been through `clean_ring`.  Degenerate input
    yields a partial fan rather than an exception -- the caller checks the
    count and reports the shortfall.
    """
    n = len(poly)
    if n < 3:
        return []
    idx = list(range(n))
    if _area2(poly) < 0:
        idx.reverse()                       # work counter-clockwise
    tris, guard = [], 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        m, cut = len(idx), False
        best = None
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            cross = ((b[0] - a[0]) * (c[1] - a[1])
                     - (b[1] - a[1]) * (c[0] - a[0]))
            if cross <= 1e-9:               # reflex or collinear -- not an ear
                continue
            if any(_in_tri(poly[j], a, b, c)
                   for j in idx if j not in (i0, i1, i2)):
                if best is None:
                    best = k                # remember a convex fallback
                continue
            tris.append((i0, i1, i2))
            del idx[k]
            cut = True
            break
        if not cut:
            if best is None:
                break                       # nothing convex left: give up
            k = best                        # forced cut, slightly wrong but
            m = len(idx)                    # better than a hole
            tris.append((idx[(k - 1) % m], idx[k], idx[(k + 1) % m]))
            del idx[k]
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


# --------------------------------------------------------------------------
# v5 document -> meshes
# --------------------------------------------------------------------------

def parse_wwhh(code):
    """'3680' -> (36.0, 80.0);  'WWWHH' / 'WWWHHH' for wide openings."""
    code = str(code).strip()
    if not code.isdigit() or len(code) not in (4, 5, 6):
        raise ValueError(f"bad size code {code!r}")
    split = 2 if len(code) == 4 else 3
    return float(code[:split]), float(code[split:])


def opening_span(anchor, width, length):
    """Resolve a v5 anchor to (start, end) along the wall from v1.

    from=v1 : offset is v1 -> the opening's near edge
    from=v2 : offset is v2 -> the opening's near edge
    center  : offset is the wall midpoint -> the opening's centre
    """
    frm = anchor.get("from", "v1")
    off = float(anchor.get("offset_in", 0.0))
    if frm == "v1":
        s0 = off
    elif frm == "v2":
        s0 = length - off - width
    else:                                    # center
        s0 = length / 2.0 + off - width / 2.0
    return s0, s0 + width


def _ceiling_pieces(tri_world, cz, lifts, RC, dormer_lf_ids=frozenset()):
    """A room ceiling over the world-frame triangle `tri_world` (plan y already
    flipped), clipped so its height is the LESSER of the ceiling line `cz` and
    the underside of any roof standing over it (Patrick, 2026-11-07: a flat
    ceiling poked through the roof). `lifts` is the lifted roof geoms (absolute
    height); `RC` is the `roofclip` module or None. `dormer_lf_ids` is the set
    of `id(lf)` for the dormer roofs among `lifts`.

    Returns convex pieces, each a world-frame ring `[(x, y, z)]`. A triangle is
    convex, so roofclip's convex splitters are safe on it (a whole room can be
    non-convex -- the caller triangulates first). Each piece is split along
    every covering roof's cut lines and its knee (where the roof underside
    crosses `cz`), so the clamped z is planar across it and fan-triangulates.

    A DORMER REPLACES THE HOST ROOF WITHIN ITS FOOTPRINT -- the host is cut away
    there -- so inside a dormer's footprint the host roof's underside must NOT
    clamp the ceiling; only the dormer's own does. Without this the ceiling
    dives to follow the (absent) host slope down to the dormer's gable, and the
    dormer's own roof underside shows through from inside the room (Patrick,
    2026-11-14, looking into a front dormer: brown roof streaks and a sloped
    ceiling where the dormer's gable ceiling, flat ceiling and knee wall should
    read). This is the interior dual of `_hidden_overhang_pieces`' eave cut."""
    if RC is None or not lifts:
        return [[(x, y, cz) for x, y in tri_world]]
    cov = []
    for lf in lifts:
        try:
            cov.append((lf, RC.footprint_polygon(lf), id(lf) in dormer_lf_ids))
        except Exception:                 # a degenerate roof: skip it
            continue
    if not cov:
        return [[(x, y, cz) for x, y in tri_world]]
    dormer_fps = [fp for _lf, fp, dm in cov if dm]

    def under(lf, v):                     # the roof underside at a plan point
        return float(RC.surface_height(lf, v)) - ROOF_T

    pieces = [[RC.Pt(x, -y) for x, y in tri_world]]     # world -> plan (x, -y)
    for lf, _fp, _dm in cov:
        for p, d in RC._cut_lines(lf):
            pieces = [q for cell in pieces
                      for q in RC._split_by_line(cell, p, d)]
        split = []
        for cell in pieces:
            try:
                vals = [under(lf, v) - cz for v in cell]
            except Exception:
                split.append(cell)
                continue
            for signed in (vals, [-x for x in vals]):     # knee: both sides
                kept, _ = RC._clip_by_values(cell, signed)
                if len(kept) >= 3 and RC._area(kept) > RC.MIN_CELL_AREA:
                    split.append(kept)
        pieces = split
    # Split along every dormer FOOTPRINT edge too, so each piece lies wholly
    # inside or outside a dormer -- the host-skip below is then consistent
    # across the piece (its clamped z stays planar and fan-triangulates).
    for fp in dormer_fps:
        n = len(fp)
        for i in range(n):
            a, b = fp[i], fp[(i + 1) % n]
            d = RC.Pt(b.x() - a.x(), b.y() - a.y())
            if math.hypot(d.x(), d.y()) <= RC.EPS:
                continue
            pieces = [q for cell in pieces
                      for q in RC._split_by_line(cell, a, d)]
    out = []
    for cell in pieces:
        ring = []
        for v in cell:
            in_dormer = any(RC._contains(fp, v) for fp in dormer_fps)
            z = cz
            for lf, fp, dm in cov:
                if not RC._contains(fp, v):
                    continue
                if in_dormer and not dm:
                    continue              # host cut away inside the dormer
                try:
                    z = min(z, under(lf, v))
                except Exception:
                    pass
            ring.append((v.x(), -v.y(), z))                # plan -> world
        if len(ring) >= 3:
            out.append(ring)
    return out


def _front_wall_limit(doc, lid, face, fwd, n, wl, wr):
    """DORMER_CONTROL_SPEC.md sec 8.1: the forward distance to the nearest wall
    on level `lid` that crosses the balcony strip IN FRONT of the face (within
    the dormer width `[-wr, wl]` across `n`). The deck and the host cut stop
    there -- the wall is the balcony's outer edge. `inf` when no wall stands in
    the strip, so the strip then runs to the eave (the default)."""
    verts = {v.get("id"): v for v in doc.get("vertices", [])}
    lo, hi = -wr - 1.0, wl + 1.0
    best = math.inf
    for w in doc.get("walls", []):
        if w.get("level") != lid:
            continue
        a, b = verts.get(w.get("v1")), verts.get(w.get("v2"))
        if not a or not b:
            continue
        ax, ay = float(a["x"]) - face[0], float(a["y"]) - face[1]
        bx, by = float(b["x"]) - face[0], float(b["y"]) - face[1]
        pa, pb = ax * n[0] + ay * n[1], bx * n[0] + by * n[1]      # across width
        fa, fb = ax * fwd[0] + ay * fwd[1], bx * fwd[0] + by * fwd[1]   # forward
        t0, t1 = 0.0, 1.0                     # clip the segment to the width band
        dp = pb - pa
        if abs(dp) < 1e-9:
            if not lo <= pa <= hi:
                continue
        else:
            ta, tb = (lo - pa) / dp, (hi - pa) / dp
            t0, t1 = max(0.0, min(ta, tb)), min(1.0, max(ta, tb))
            if t0 > t1:
                continue                      # the wall misses the width band
        d = min(fa + (fb - fa) * t0, fa + (fb - fa) * t1)     # near edge, forward
        if d < -1.0:
            continue                          # the wall is behind the face
        best = min(best, max(d, 0.0))
    return best


def _balcony_terraces(doc, base, RC):
    """0352 phase 3 (Patrick, 2026-11-19): for each BALCONY dormer, a terrace
    strip in FRONT of its face -- (host_id, face_pt, u, n, wl, wr, deck_z,
    fwd_limit). The host roof over the strip is cut away and a flat deck laid at
    the dormer level's floor (the attic floor). The face is the terrace's back
    edge; the user's walls stand on the deck. The strip runs forward to the
    nearest front wall (`fwd_limit`, DORMER_CONTROL_SPEC.md sec 8.1) or, with no
    wall, to the eave (the host pieces that exist out there)."""
    checks = []
    by_id = {r.get("id"): r for r in doc.get("roofs", [])}
    for rf in doc.get("roofs", []):
        if rf.get("face_mode") != "balcony":
            continue
        hid = rf.get("host")
        ridge = rf.get("ridge") or []
        if hid not in by_id or len(ridge) != 2:
            continue
        r0x, r0y = float(ridge[0][0]), float(ridge[0][1])
        r1x, r1y = float(ridge[1][0]), float(ridge[1][1])
        dx, dy = r1x - r0x, r1y - r0y
        ln = math.hypot(dx, dy) or 1.0
        if rf.get("form") == "shed":
            # A SHED's `ridge` is its high edge ACROSS the width, not face->back:
            # the width axis is along it, the downhill (toward-face) axis is its
            # +normal, and the face lies `span_in[0]` (the depth) forward of the
            # high edge's midpoint. The strip is in FRONT of that face.
            uw = (dx / ln, dy / ln)                 # across the width
            fwd = (-uw[1], uw[0])                    # toward the face (downhill)
            depth = float((rf.get("span_in") or [40.0, 0.0])[0])
            mx, my = (r0x + r1x) / 2.0, (r0y + r1y) / 2.0
            face = (mx + fwd[0] * depth, my + fwd[1] * depth)
            half = ln / 2.0
            n, wl, wr = uw, half, half
            u = (-fwd[0], -fwd[1])          # u = -fwd so `along < 0` is forward
        else:
            u = (dx / ln, dy / ln)                   # face -> apex (uphill)
            n = (-u[1], u[0])
            face = (r0x, r0y)
            wl, wr = (float(v) for v in (rf.get("wall_span_in") or [40.0, 40.0])[:2])
            fwd = (-u[0], -u[1])                      # downhill, toward the eave
        lim = _front_wall_limit(doc, rf.get("level"), face, fwd, n, wl, wr)
        checks.append((hid, face, u, n, wl, wr, base(rf.get("level")), lim))
    return checks


def _in_terrace(c, face, u, n, wl, wr, fwd_limit=math.inf):
    """`c` (a roofclip Pt, plan coords) is in the balcony strip: in FRONT of the
    face (downhill), within the dormer width, and no farther forward than the
    front wall (`fwd_limit`; `inf` = out to the eave)."""
    dx, dy = c.x() - face[0], c.y() - face[1]
    along = dx * u[0] + dy * u[1]       # + toward the apex (uphill); front is < 0
    perp = dx * n[0] + dy * n[1]
    return (-fwd_limit - 1e-6 <= along < -1e-6
            and -wr - 1.0 <= perp <= wl + 1.0)


def _terrace_boundary_lines(terr, RC, bounded=True):
    """The infinite lines bounding a balcony terrace -- the face (back edge), the
    two sides, and (when `bounded`) the front at the user's wall -- as (point,
    direction) pairs for `RC._split_by_line`. Splitting a host cell by these
    before the centroid test cuts the host EXACTLY at the terrace, so a thin
    strip is cut cleanly instead of missed cell-by-cell. `bounded=False` drops
    the front line, for the open (to-the-eave) footprint that frees the walls."""
    _hid, face, u, n, wl, wr, _dz, lim = terr
    fx, fy = face
    lines = [(RC.Pt(fx, fy), RC.Pt(n[0], n[1])),                       # face
             (RC.Pt(fx + n[0] * wl, fy + n[1] * wl), RC.Pt(u[0], u[1])),   # left
             (RC.Pt(fx - n[0] * wr, fy - n[1] * wr), RC.Pt(u[0], u[1]))]   # right
    if bounded and math.isfinite(lim):                     # fwd = -u (downhill)
        lines.append((RC.Pt(fx - u[0] * lim, fy - u[1] * lim),
                      RC.Pt(n[0], n[1])))                  # front (the wall)
    return lines


def _cells_minus_terraces(cells, rid, terrace_checks, RC):
    """A host roof's territory `cells` with the balcony FOOTPRINT (face -> eave,
    not merely face -> wall) removed, so a wall standing in the balcony is NOT
    capped by the host roof but rises to its own top (DORMER_CONTROL_SPEC.md sec
    8.2/8.3: balcony walls reach the attic ceiling, railings their 36"). The
    host MESH beyond the deck wall still renders; only the WALL-CAP territory is
    opened. Each cell is split at the open terrace boundary and the inside
    dropped."""
    my = [t for t in terrace_checks if t[0] == rid]
    if not my:
        return cells
    out = []
    for cell in cells:
        subs = [cell]
        for t in my:
            for a, d in _terrace_boundary_lines(t, RC, bounded=False):
                subs = [q for s in subs for q in RC._split_by_line(s, a, d)]
        for s in subs:
            c0 = RC._centroid(s)
            if not any(_in_terrace(c0, fc, u, nn, wl, wr)   # unbounded, to eave
                       for _h, fc, u, nn, wl, wr, _dz, _lim in my):
                out.append(s)
    return out


def _pick_dormer_host(hosts, anchor, lid, base, RC):
    """The real roof whose footprint holds the dormer ANCHOR, on the dormer's
    level or one below it; the highest such wins. `hosts` is
    `[(id, level, footprint_polygon), ...]`. None when the dormer sits over no
    roof -- it then contributes no 3D, as phase 2 already reported."""
    here = base(lid)
    best = None
    ap = RC.Pt(anchor[0], anchor[1])
    for hid, hlid, fp in hosts:
        if base(hlid) > here + 1e-6:
            continue                        # a roof ABOVE the dormer is no host
        if RC._contains(fp, ap) and (best is None or base(hlid) > base(best[1])):
            best = (hid, hlid)
    return best


def _dormer_roof_records(doc, lv, base, nearest_span, RC, DG):
    """0352 phase 3: each furnishing dormer, turned into a `roofs[]` record the
    existing roof/host machinery already renders (`to_roof_record`). The host is
    resolved by the anchor (derive-at-build, DORMER_CONTROL_SPEC.md §7); the
    dormer's own-level heights are shifted to the host's datum so `fp3d` lifts it
    where the editor drew it. Returns [] when there is nothing to add."""
    if DG is None or RC is None:
        return []
    hosts = []
    for rf in doc.get("roofs", []):
        if rf.get("host") is not None:
            continue                        # an existing dormer is not a host
        lid, ridge = rf.get("level"), (rf.get("ridge") or [])
        if lid not in lv or len(ridge) != 2:
            continue
        try:
            p1 = (float(ridge[0][0]), float(ridge[0][1]))
            p2 = (float(ridge[1][0]), float(ridge[1][1]))
            geom = RC.RoofGeom.from_record(rf, span_fallback=nearest_span(lid, p1, p2))
            hosts.append((rf.get("id"), lid, RC.footprint_polygon(geom)))
        except (KeyError, ValueError, TypeError, IndexError):
            continue
    out, n = [], 0
    for fu in doc.get("furnishings", []):
        if fu.get("kind") != "dormer" or fu.get("level") not in lv:
            continue
        lid = fu.get("level")
        try:
            st = DG.normalize_state(fu.get("state") or {})
            pos = fu.get("pos") or [0.0, 0.0]
            anchor = (float(pos[0]), float(pos[1]))
            rot = float(fu.get("rotation", 0.0) or 0.0)
            depth = max(float(st["depth_in"]), 1.0)
            ux, uy = DG.ridge_direction(rot)
            face = (anchor[0] - ux * depth, anchor[1] - uy * depth)
        except (KeyError, ValueError, TypeError):
            continue
        host = _pick_dormer_host(hosts, anchor, lid, base, RC)
        if host is None:
            continue                        # over no roof: no 3D
        hid, hlid = host
        out.append(DG.to_roof_record(
            st, face, rot, depth, datum_shift=base(lid) - base(hlid),
            id=f"_dormer_{n}", level=lid, host=hid,
            face_mode=st.get("face_mode", "auto"),
            skirt_mode=st.get("skirt_mode", "auto"),   # 0360 stage 3: render reads it
            openings=fu.get("openings") or []))
        n += 1
    return out


def _pyramid_room_ceiling(doc, lid, cx, cy):
    """The ceiling of the room a pyramid roof sits on (its centre `(cx, cy)` in
    the document plan frame, on level `lid`) -- the smallest room on that level
    holding the point. Read from `ceiling_in` or `properties.ceiling_height_in`,
    whichever the record carries. None when no room holds it (an open site)."""
    vx = {v["id"]: v for v in doc.get("vertices", [])}
    best = None
    for r in doc.get("rooms", []):
        if r.get("level") != lid:
            continue
        ring, ok = [], True
        for e in r.get("outline", []):
            v = vx.get(e.get("v"))
            if v is None:
                ok = False
                break
            ring.append((float(v["x"]), float(v["y"])))
        if not ok or len(ring) < 3 or not _pip((cx, cy), ring):
            continue
        cin = r.get("ceiling_in")
        if cin is None:
            cin = (r.get("properties") or {}).get("ceiling_height_in")
        if cin is None:
            continue
        area = _ring_area(ring)
        if best is None or area < best[0]:
            best = (area, float(cin))
    return None if best is None else best[1]


class _PyramidSurface:
    """0367 stage 2: a pyramid-roof furnishing seen as a wall-climb / underside
    SURFACE -- the small subset of the roof API `_wall_under_roofs` reads: an
    ABSOLUTE surface height at a plan point, and the hip lines a wall piece over
    it is split into planes by. Backed by `pyramid_geometry` (condition C1: one
    height formula, `plane_height`). It is NOT a ridge-roof `RoofGeom` and does
    not fit `roofclip.surface_height`; the dispatchers in `_wall_under_roofs`
    consult it on its own."""
    __slots__ = ("pos", "rot", "st", "z0")

    def __init__(self, pos, rot, st, z0):
        self.pos, self.rot, self.st, self.z0 = pos, rot, st, float(z0)

    def height_at(self, pt):
        local = PYRAMIDGEO.to_local(self.pos, self.rot, (pt.x(), pt.y()))
        return self.z0 + PYRAMIDGEO.plane_height(self.st, local)

    def cut_lines(self, Pt):
        """The hips, as lines through the apex (the centre in plan) toward each
        eave corner -- where the surface changes face (the pyramid's version of
        a roof's `_cut_lines`), so each wall piece is split into single planes."""
        out, (cx, cy) = [], self.pos
        for v in PYRAMIDGEO.eaves_polygon(self.st):
            wx, wy = PYRAMIDGEO.to_plan(self.pos, self.rot, v)
            out.append((Pt(cx, cy), Pt(wx - cx, wy - cy)))
        return out


def _pyramid_surfaces(doc, lv, base):
    """0367 stage 2: every pyramid-roof furnishing as a surface descriptor --
    its eave footprint (plan, y DOWN, the document frame), centre, rotation,
    state (eaves re-bound to the room ceiling under room_top, R3) and level
    base, plus whether it can be built. Pure data; the faces, the posts' rise
    and the walls' climb all read it. [] when the geometry cannot be loaded."""
    PG = PYRAMIDGEO
    out = []
    if PG is None:
        return out
    n = 0
    for fu in doc.get("furnishings", []):
        if fu.get("kind") != "pyramid_roof" or fu.get("level") not in lv:
            continue
        lid = fu.get("level")
        try:
            pos = fu.get("pos") or [0.0, 0.0]
            cx, cy = float(pos[0]), float(pos[1])
            rot = float(fu.get("rotation", 0.0) or 0.0)
        except (TypeError, ValueError):
            continue
        st = PG.normalize_state(fu.get("state") or {})
        if st.get("eaves_bind", "room_top") == "room_top":        # R3
            ceiling = _pyramid_room_ceiling(doc, lid, cx, cy)
            if ceiling is not None:
                st = dict(st)
                st["eaves_h_in"] = ceiling
        n += 1
        out.append({
            "id": fu.get("id") or f"pyramid_{n}", "lid": lid,
            "pos": (cx, cy), "rot": rot, "st": st, "z0": base(lid),
            "fp": [PG.to_plan((cx, cy), rot, v) for v in PG.eaves_polygon(st)],
            # convex plan cells (0367 arc): one eave n-gon when whole, one
            # triangle per facet for an arc -- the wall-climb and the weld split
            # on these so a partial (even reflex) fan stays convex.
            "cells": [[PG.to_plan((cx, cy), rot, v) for v in cell]
                      for cell in PG.convex_cells(st)],
            "full": PG.is_full(st),
            "buildable": st["pitch_12"] > 0.0})
    return out


def _pyramid_face_meshes(surfaces, model, roof_comps=()):
    """0367: the pyramid faces, each a ROOF_T slab over a triangle (as a dormer
    plane is). Stage 3 -- the WELD: a buildable `weld: auto` pyramid is drawn
    only where it is the HIGHER surface, each face cut at the equal-height line
    against the roofs under it (`roof_comps`); `weld: off`, and an unbuildable
    pyramid, are drawn WHOLE. C5: an unbuildable pyramid is drawn RED and said in
    `model.notes`; the build never aborts."""
    PG = PYRAMIDGEO
    if PG is None:
        if surfaces:
            model.notes.append("pyramid-roof geometry not found -- not built")
        return
    good, bad = [], []
    for s in surfaces:
        st, (cx, cy), rot, z0 = s["st"], s["pos"], s["rot"], s["z0"]
        parts = good if s["buildable"] else bad
        welds = s["buildable"] and st.get("weld", "auto") == "auto" and roof_comps

        def h_fn(pt, cx=cx, cy=cy, rot=rot, st=st, z0=z0):
            return z0 + PG.plane_height(st, PG.to_local((cx, cy), rot, (pt.x(), pt.y())))

        for face in PG.face_planes(st):
            plan = [ROOFCLIP.Pt(*PG.to_plan((cx, cy), rot, (lx, ly)))
                    for lx, ly, _lz in face["tri"]]
            kept = (_weld_keep(plan, h_fn, roof_comps) if welds else [plan])
            for poly in kept:
                parts.append(_prism_slab(
                    [(c.x(), -c.y(), h_fn(c)) for c in poly], ROOF_T))
        if not s["buildable"]:
            model.notes.append(
                f"pyramid roof {s['id']}: pitch {st['pitch_12']:.3g} in 12 is not "
                "above zero -- it cannot be built as drawn, shown red")
    if good:
        v, f = _merge(good)
        model.meshes.append(Mesh("roofs", v, f, ROOF_C))
    if bad:
        v, f = _merge(bad)
        model.meshes.append(Mesh("pyramid_error", v, f, (0.85, 0.11, 0.11, 1.0)))


def _pyramid_terr(surfaces, Pt):
    """0367 stage 2: buildable pyramids as wall-climb territories for
    `_wall_under_roofs` -- `(surface, cells, is_dormer=False, level)`. A whole
    gazebo's eave polygon is convex, so it is one cell; an arc is a fan of
    convex facet triangles (its `cells`), so only walls under a present facet
    climb and none climbs under the open wedge."""
    return [(_PyramidSurface(s["pos"], s["rot"], s["st"], s["z0"]),
             [[Pt(x, y) for x, y in cell] for cell in s["cells"]],
             False, s["lid"])
            for s in surfaces if s["buildable"]]


# ---------------------------------------------------------------------------
# the weld (0367 stage 3). Where a pyramid and a roof overlap in plan, each is
# drawn only where it is the HIGHER surface; the boundary is the equal-height
# line, exact. A pairwise pass built from roofclip's convex leaf tools -- NEVER
# `compute_roof_clips` (0350 §1's non-returning roof-roof walk). See the C2
# read-back, docs/evidence/0367-pyramid-roof/C2-weld-readback.md.
# ---------------------------------------------------------------------------
def _edges_as_lines(poly):
    """A convex polygon's edges as (point, direction) lines, for splitting."""
    n = len(poly)
    return [(poly[i], ROOFCLIP.Pt(poly[(i + 1) % n].x() - poly[i].x(),
                                  poly[(i + 1) % n].y() - poly[i].y()))
            for i in range(n)]


def _weld_keep(cell, this_h, comps):
    """The convex sub-cells of plan `cell` (Pt, doc frame) where `this_h(pt)`
    (absolute height) is >= every competitor present there. Each competitor is
    `{fp, h, cuts}` -- a convex footprint, an absolute height, its plane-change
    lines. `cell` must already be ONE plane of `this` surface, so `this_h - h`
    is affine on every sub-cell and the equal-height boundary is one exact line
    (`_clip_by_values`). `comps` empty -> `[cell]`."""
    RC = ROOFCLIP
    cells = [list(cell)]
    for comp in comps:
        for a, d in _edges_as_lines(comp["fp"]) + comp["cuts"]:
            cells = [q for c in cells for q in RC._split_by_line(c, a, d)]
    out = []
    for sub in cells:
        if len(sub) < 3 or RC._area(sub) <= RC.MIN_CELL_AREA:
            continue
        c = RC._centroid(sub)
        poly, alive = sub, True
        for comp in comps:
            if not RC._contains(comp["fp"], c):
                continue                      # this surface alone stands here
            poly, _ = RC._clip_by_values(poly, [this_h(v) - comp["h"](v) for v in poly])
            if len(poly) < 3 or RC._area(poly) <= RC.MIN_CELL_AREA:
                alive = False
                break
        if alive:
            out.append(poly)
    return out


def _emit_welded(parts, ring3d, plan_poly, h_fn, comps):
    """Emit a roof surface slab. With no competing pyramid it appends the
    ORIGINAL `ring3d` unchanged, so a plan with no weld builds byte-identically
    (C3). With competitors it keeps only where this roof is the higher surface
    (`_weld_keep`), re-lifting each kept piece by `h_fn` (doc-frame Pt -> abs z);
    the pyramid draws the rest."""
    if not comps:
        parts.append(_prism_slab(ring3d, ROOF_T))
        return
    for poly in _weld_keep(plan_poly, h_fn, comps):
        parts.append(_prism_slab([(c.x(), -c.y(), h_fn(c)) for c in poly], ROOF_T))


def _pyr_competitors(s):
    """A buildable, welding pyramid as competitor(s) to the roofs under it.
    A whole gazebo is ONE competitor -- its convex eave polygon, split into
    single planes by its hip cut-lines, exactly as before (byte-identical). An
    arc is ONE competitor PER facet triangle: each is a single plane over a
    convex cell, so no cut-lines are needed and a reflex fan stays convex."""
    surf = _PyramidSurface(s["pos"], s["rot"], s["st"], s["z0"])
    if s["full"]:
        return [{"fp": [ROOFCLIP.Pt(x, y) for x, y in s["cells"][0]],
                 "h": surf.height_at, "cuts": surf.cut_lines(ROOFCLIP.Pt)}]
    return [{"fp": [ROOFCLIP.Pt(x, y) for x, y in cell],
             "h": surf.height_at, "cuts": []} for cell in s["cells"]]


def build_model(doc, levels=None, furnishings=True, wall_height=None,
                floors=True, openings=True, catalog=None, roofs=True,
                ceilings=True, cut_near_walls=False, view_azimuth_deg=0.0,
                near_cut_in=42.0):
    """v5 design dict -> Model.  Pure numpy; no Qt, no floorplanner import.

    `catalog` is a (specs, materials, problems) triple as `load_catalog()`
    returns; it defaults to the repo's own.  It is a parameter so a test can
    hand in a catalog that is missing, or one naming a form nothing
    implements, without moving files around on disk.

    `ceilings` draws each room's ceiling / attic floor over it; set it False
    (together with `roofs=False`) for a DOLLHOUSE view -- one floor seen from
    above with an OPEN TOP, no lid overhead.  It is independent of `roofs`
    because the ceiling pass is gated on `floors`, not `roofs` (a ceiling is
    the attic floor a level owns, not part of the roof above it).

    `cut_near_walls` lowers the EXTERIOR walls that FACE the camera to
    `near_cut_in` inches, so you see over them into the rooms (0411, the
    camera-facing dollhouse cut).  `view_azimuth_deg` is the compass direction
    IN THIS FILE'S WORLD FRAME (x right, y = -plan_y) that the camera looks
    FROM -- a wall is "near" when its outward normal is within ~72 deg of it.
    The caller feeds the live orbit azimuth and rebuilds as it changes."""
    model = Model()

    lv = {L["id"]: L for L in doc.get("levels", [])}
    if levels:
        lv = {k: v for k, v in lv.items() if k in levels}
    if not lv:
        model.notes.append("no matching levels in this document")
        return model

    vx = {v["id"]: v for v in doc.get("vertices", [])}
    rooms = doc.get("rooms", [])
    walls = doc.get("walls", [])

    def base(level_id):
        return float(lv[level_id].get("elevation_in", 0.0))

    def top(level_id):
        h = wall_height or lv[level_id].get("height_in", 96.0)
        return base(level_id) + float(h)

    def pt(vid):
        v = vx[vid]
        return (float(v["x"]), -float(v["y"]))      # y flips: plan y is down

    n_wall = n_open = n_floor = n_furn = 0
    by_prism, still_box = set(), set()      # which kinds got which solid

    # ---- floor slabs -----------------------------------------------------
    if floors:
        by_colour = {}
        ceiling_jobs = []
        wells = stair_openings(doc, lv)
        n_well_cuts = 0

        def holes_at(z_lo, z_hi):
            """Stairwell quads of every stair that passes through a surface
            somewhere in z_lo..z_hi: above its foot, at or below its head."""
            return [q for foot, head, q in wells
                    if foot + 1.0 < z_hi and z_lo <= head + 1.0]
        for r in rooms:
            if r.get("level") not in lv:
                continue
            ring = [e["v"] for e in r.get("outline", [])]
            if len(ring) < 3:
                model.notes.append(
                    f"room {r.get('name') or r['id']}: outline has "
                    f"{len(ring)} corners -- no floor drawn")
                continue
            label = r.get("name") or r["id"]
            try:
                raw = [pt(v) for v in ring]
            except KeyError as e:
                model.notes.append(f"room {label}: unknown vertex {e}")
                continue
            poly, cleaned = clean_ring(raw)
            # A collinear corner is ROUTINE -- every split wall makes one -- so
            # it is information, not a fault.  A repeated point or a zero-width
            # spur is a real outline degeneracy and gets said out loud.
            routine = [c for c in cleaned if "collinear" in c]
            real = [c for c in cleaned if "collinear" not in c]
            if routine:
                model.info.append(f"room {label}: " + ", ".join(routine))
            if real:
                model.notes.append(
                    f"room {label}: degenerate outline -- " + ", ".join(real)
                    + " (drawn without them)")
            if len(poly) < 3:
                model.notes.append(
                    f"room {label}: outline collapses to {len(poly)} corner(s)"
                    f" -- no floor drawn")
                continue
            tris = triangulate(poly)
            if not tris:
                model.notes.append(
                    f"room {label}: could not triangulate outline "
                    f"({len(poly)} corners)")
                continue
            if len(tris) < len(poly) - 2:
                model.notes.append(
                    f"room {label}: floor is PARTIAL -- {len(tris)} of "
                    f"{len(poly) - 2} triangles; the outline may self-intersect")
            z = base(r["level"])
            placement = r.get("placement") or {}
            floating = placement.get("state") == "floating"
            cat = r.get("category", "interior")
            if floating:
                col = FLOATING_C
            elif cat == "site":                                 # 0397 R2
                surf = (r.get("properties") or {}).get("surface")
                col = SURFACE_C.get(surf, FLOOR_C["site"])
            else:
                col = FLOOR_C.get(cat, FLOOR_C["interior"])
            slab_t = SITE_SLAB_T if cat == "site" else SLAB_T   # 0397 R3
            key = (col, cat == "concept" or floating)

            # 0338: a floor a stair comes up through is cut open over the
            # stairwell -- built as convex pieces instead of one indexed slab.
            holes = holes_at(z, z)
            if holes:
                n_well_cuts += 1
                for (i, j, k) in tris:
                    for ring in _cut_holes([poly[i], poly[j], poly[k]], holes):
                        by_colour.setdefault(key, []).append(
                            _ngon_prism(ring, z - slab_t, z))
            else:
                v_lo = np.array([(x, y, z - slab_t) for x, y in poly])
                v_hi = np.array([(x, y, z) for x, y in poly])
                n = len(poly)
                f = []
                for (i, j, k) in tris:
                    f.append([i + n, j + n, k + n])          # top face
                    f.append([i, k, j])                      # bottom face
                for i in range(n):                           # edge band
                    j = (i + 1) % n
                    f += [[i, j, j + n], [i, j + n, i + n]]
                by_colour.setdefault(key, []).append(
                    (np.vstack([v_lo, v_hi]), np.array(f, dtype=int)))
            n_floor += 1

            # P5 (Patrick, 2026-11-06: "there are no ceilings/floors over the 1st
            # floor"): an enclosed room's CEILING -- the top of its storey, which
            # over a 1-1/2 storey is the attic floor the dormer sits on. Built for
            # an interior room only (a porch/site/concept room is open above). The
            # geometry is stashed and built once `lifted_of` is known, below, so
            # the ceiling can be clamped to the roof underside (Patrick,
            # 2026-11-07: a flat ceiling poked through the roof).
            if cat == "interior" and not floating:
                cin = r.get("ceiling_in")
                cz = base(r["level"]) + float(cin) if cin is not None else top(r["level"])
                ceiling_jobs.append((poly, tris, cz, holes_at(cz, cz + SLAB_T)))

        for (col, translucent), parts in by_colour.items():
            v, f = _merge(parts)
            model.meshes.append(Mesh("floors", v, f, col, translucent))
        if n_well_cuts:
            model.info.append(
                f"{n_well_cuts} floor(s) cut open over a stairwell "
                f"({len(wells)} opening quad(s) from parametric stairs)")

    # ---- roof clips, FIRST -------------------------------------------------
    # Computed before the walls: the walls are capped at the roof surface
    # (Patrick, 2026-09-13: "clip the walls to the roof when viewing in 3D"),
    # so the walls need every roof's territory and surface before any wall
    # prism is built. The roof section below reuses `clips`/`riser_parts`.
    clips, riser_parts, terr_all, hidden_of, lifted_of = {}, [], [], {}, {}
    terrace_checks = []
    cantilever_floor_rings = []
    skirt_rings = []   # 0360 stage 3 (inc 3): S deg roof-skirts replacing a sec 8.4 floor
    cheek_parts = []
    # P5 §3 (0294 §3): where a dormer's face yields to a climbing wall, the
    # face openings are collected here (plan segment + band, sill_z/head_z
    # absolute) and cut into that wall as climb-band voids in the wall loop.
    wall_face_cuts = []
    loop_cache = {}

    def loops_of(level_id):
        """The wall loops of a level, in plan (`_wall_loops`), built once."""
        if level_id not in loop_cache:
            loop_cache[level_id] = _wall_loops(walls, rooms, vx, level_id)
        return loop_cache[level_id]

    if roofs:
        # The wall endpoints this roof's nearest-eaves search needs, in world
        # (x, y) -- a Qt-free duplicate of `roofs.py`'s `nearest_eaves_wall`
        # search (see `_heading_deg`'s docstring for why it is a duplicate,
        # not an import). Built once, independent of `by_type` above, which
        # only kept solid PARTS, not endpoints or level ids.
        wall_segs = []
        for w in walls:
            if w.get("level") not in lv:
                continue
            try:
                wall_segs.append((w.get("level"), pt(w["v1"]), pt(w["v2"])))
            except KeyError:
                continue

        def nearest_span(level_id, p1, p2):
            ang = _heading_deg(p1, p2)
            if ang is None:
                return ROOF_DEFAULT_HALF_SPAN_IN
            ang %= 180.0
            best = None
            for lvl, wp1, wp2 in wall_segs:
                if lvl != level_id:
                    continue
                wang = _heading_deg(wp1, wp2)
                if wang is None:
                    continue
                wang %= 180.0
                d_ang = abs(wang - ang)
                d_ang = min(d_ang, 180.0 - d_ang)
                if d_ang > ROOF_EAVES_ANGLE_TOL_DEG:
                    continue
                mid = ((wp1[0] + wp2[0]) / 2.0, (wp1[1] + wp2[1]) / 2.0)
                d = _dist_point_segment(mid, p1, p2)
                if best is None or d < best:
                    best = d
            return best if best is not None else ROOF_DEFAULT_HALF_SPAN_IN

        # R4e (0167-report.md sec2): the intersection clip, computed on
        # the document's own roofs per level -- the same pure function the
        # plan draws from -- BEFORE any mesh is built. A roof with no
        # partner (clip region None) builds exactly as it did before R4e.
        clips = {}
        riser_parts = []
        if ROOFCLIP is not None:
            # 0352 phase 3: fold each furnishing dormer in as a roof record (its
            # host resolved by the anchor) so everything below -- the clip, the
            # host cut, the cheeks and the face -- renders it like any dormer.
            _dormer_recs = _dormer_roof_records(
                doc, lv, base, nearest_span, ROOFCLIP, DORMERGEO)
            if _dormer_recs:
                doc = {**doc, "roofs": list(doc.get("roofs", [])) + _dormer_recs}
                model.notes.append(
                    f"{len(_dormer_recs)} dormer furnishing(s) built as roofs")
            geoms_by_level = {}
            for rf in doc.get("roofs", []):
                rid, lid = rf.get("id", "?"), rf.get("level")
                ridge = rf.get("ridge") or []
                if lid not in lv or len(ridge) != 2:
                    continue
                w1 = (float(ridge[0][0]), -float(ridge[0][1]))
                w2 = (float(ridge[1][0]), -float(ridge[1][1]))
                if math.hypot(w2[0] - w1[0], w2[1] - w1[1]) < 1e-6:
                    continue
                geom = ROOFCLIP.RoofGeom.from_record(
                    rf, span_fallback=nearest_span(lid, w1, w2))
                geoms_by_level.setdefault(lid, []).append((rid, geom))
            # R5b: which records are dormers (a `host`) -- the walls under
            # a dormer climb into its roof rather than being capped by it
            dormer_ids = {rf.get("id") for rf in doc.get("roofs", [])
                          if rf.get("host") is not None}
            host_of = {rf.get("id"): rf.get("host") for rf in doc.get("roofs", [])}
            level_of = {rid: lid for lid, pairs in geoms_by_level.items()
                        for rid, _g in pairs}
            # R6.b (0186-ruling.md sec4, ordered at 0197-ruling.md sec5): ONE
            # ROOFSCAPE. Every roof of every built level composes against
            # every other in ABSOLUTE height -- `Lifted` adds the level's
            # own base to the two heights; the clip itself is unchanged.
            # The meshes below still lift each roof's own (relative) geom
            # by its own level base, so nothing in them moves; what changes
            # is WHICH ground each roof owns, the risers between roofs of
            # different levels, and which roof caps a wall.
            #
            # A DORMER IS ANCHORED TO ITS HOST'S LEVEL (Patrick, 2026-11): its
            # own `level` is where it is drawn and edited (which floor's walls
            # climb into it), but its geometry sits on the host roof, so it
            # lifts by the HOST's base, not its own -- re-levelling the drawn
            # floor does not move it. The territory below keeps the dormer's
            # drawn `lid`, so a same-level wall still climbs into it.
            def _lift_base(rid, lid):
                if rid in dormer_ids:
                    host_lid = level_of.get(host_of.get(rid))
                    if host_lid is not None:
                        return base(host_lid)
                return base(lid)
            every = [(rid, lid, g, ROOFCLIP.Lifted(g, _lift_base(rid, lid)))
                     for lid, pairs in geoms_by_level.items() for rid, g in pairs]
            if every:
                per = ROOFCLIP.compute_roof_clips([lf for _, _, _, lf in every])
                for rid, _lid, g, lf in every:
                    clips[rid] = (g, per[id(lf)])
                    lifted_of[rid] = lf
                # the walls' own cap (below): each roof's TERRITORY in the
                # building -- its visible region's cells when clipped, its
                # whole footprint otherwise -- with its ABSOLUTE surface
                # and the level it stands on
                terr_all = [
                    (lf, list(per[id(lf)].region.cells)
                     if per[id(lf)].region is not None
                     else [ROOFCLIP.footprint_polygon(lf)],
                     rid in dormer_ids, lid)
                    for rid, lid, _g, lf in every]
                # THE LOWER ROOF RUNS UNDER THE OVERHANG (0240-report.md
                # sec1): each clipped roof's own-footprint cells the clip
                # hid, outside the covering level's walls, computed HERE
                # -- against the territories as the clip gave them -- so
                # the roof section meshes them and the walls beneath are
                # capped by the roof really over them: the strip joins
                # its roof's territory for `_wall_under_roofs`.
                for rid, _lid, g, lf in every:
                    c = per[id(lf)]
                    if c.region is not None:
                        pcs = _hidden_overhang_pieces(g, lf, c, terr_all, loops_of, ROOFCLIP)
                        if pcs:
                            hidden_of[rid] = pcs
                if hidden_of:
                    terr_all = [
                        (lf, cells + hidden_of.get(rid, []), dm, lid)
                        for (lf, cells, dm, lid), (rid, _l, _g, _lf)
                        in zip(terr_all, every, strict=True)]
                # BALCONY (sec 8.2): drop each balcony terrace from its host's
                # wall-capping territory, so a wall in the balcony rises to its
                # own top instead of being capped by the cut-away host roof.
                terrace_checks = _balcony_terraces(doc, base, ROOFCLIP)
                if terrace_checks:
                    terr_all = [
                        (lf, _cells_minus_terraces(cells, rid, terrace_checks,
                                                   ROOFCLIP), dm, lid)
                        for (lf, cells, dm, lid), (rid, _l, _g, _lf)
                        in zip(terr_all, every, strict=True)]
                # THE DORMER'S SIDES AND FACE, projected up to the dormer
                # from the host roof (`_dormer_cheeks`, `_dormer_face`);
                # wall material, emitted with the exterior walls below
                # (`host_of`/`level_of` are built above, with the lift)
                cheek_t = float(WALL_T.get("exterior", 6.0))
                # plan C: the house walls of each level, in plan, with their
                # thickness -- a generated side or face yields to one
                plan_walls = {}
                # 0487: EXTERIOR walls only -- the ones that climb into a gable.
                # A plain roof's gable yields to one of these; an interior wall
                # under the gable does NOT climb, so the roof must build its face
                # there (what the 2026-10-06 ruling missed for an interior end).
                ext_plan_walls = []
                for w in walls:
                    try:
                        a, b = vx[w["v1"]], vx[w["v2"]]
                    except KeyError:
                        continue
                    wt = float(w.get("thickness_in") or WALL_T.get(w.get("type", "interior"), 4.5))
                    pq = (ROOFCLIP.Pt(float(a["x"]), float(a["y"])),
                          ROOFCLIP.Pt(float(b["x"]), float(b["y"])), wt)
                    plan_walls.setdefault(w.get("level"), []).append(pq)
                    if w.get("type") == "exterior":
                        ext_plan_walls.append(pq)
                opens_of = {rf.get("id"): rf.get("openings") or [] for rf in doc.get("roofs", [])}
                face_mode_of = {rf.get("id"): rf.get("face_mode")
                                for rf in doc.get("roofs", [])}
                skirt_mode_of = {rf.get("id"): rf.get("skirt_mode")
                                 for rf in doc.get("roofs", [])}
                # P3 (0293 §2c): the generated cheek/face yields to a house wall
                # on its line from ANY level, not the dormer's own `level` -- a
                # wall on any floor climbs into the dormer by absolute height (P1),
                # so which floor it is drawn on must not change the 3D. This is
                # what makes a promotion a byte-identical `build_model` (0293 §3).
                all_plan_walls = [w for ws in plan_walls.values() for w in ws]
                for rid, lid, _g, lf in every:
                    host_lf = lifted_of.get(host_of.get(rid))
                    if host_lf is not None:
                        near = all_plan_walls
                        # the face openings lift in the dormer's frame, which is
                        # its HOST's level (the dormer is anchored there)
                        ops, zb = opens_of.get(rid, []), _lift_base(rid, lid)
                        # sec 8.4: a cantilevered dormer's walls drop to the attic
                        # floor (base(lid)), which is then CLOSED underneath. A
                        # BALCONY's own deck already floors its overhang (sec 8.5),
                        # so it takes no separate cantilever floor.
                        fz = base(lid)
                        # a house wall under the shed eaves carries the real
                        # window -- cut it through the generated setback face so
                        # it is not buried (Patrick 2026-11-20, twoGableOneShed)
                        shed_bands = _shed_face_wall_bands(lf, walls, vx, base, ROOFCLIP)
                        # 0360 stage 3 (inc 3), DORMER_EDGE_ORDERINGS notes 7b/7c:
                        # decide the roof-skirt (S deg) FIRST -- a skirt REPLACES the
                        # flat sec 8.4 floor when the host eave sits BELOW the
                        # dormer, so the face/cheeks that hang into the overhang
                        # must sit on the SLOPED skirt (a ramp from the host fascia,
                        # low and continuous with the host roof, up to the attic
                        # floor at the overhang's outer edge), not the flat floor.
                        # `skirt_mode` off keeps the flat floor; `auto` draws the
                        # ramp only where that rise exists; `on` forces it.
                        skirt_z = None
                        # 0372 item B: the flat floor closes OPEN AIR only, so a
                        # roof drawn under the overhang (a lower wing or skirt,
                        # the hipped `rf4` of his plan) is dropped from it. Pass
                        # every OTHER roof of the building and the floor height.
                        other_roofs = [olf for _r, _l, _og, olf in every
                                       if olf is not lf and olf is not host_lf]
                        rings = (_cantilever_floor(lf, host_lf, ROOFCLIP,
                                                   others=other_roofs, floor_z=fz)
                                 if face_mode_of.get(rid) != "balcony" else [])
                        if rings and (skirt_mode_of.get(rid) or "auto") != "off":
                            # note 7c scopes this S deg skirt to the true-overhang
                            # (A < C) rows: the face itself stands PAST the host
                            # fascia (outside the host footprint). The A >= C rows
                            # (eave past the fascia but the face at/behind it) are
                            # the separate "S" strip-of-host-roof skirt, specified
                            # later -- they keep the flat floor for now.
                            ends = (lf.p1, lf.p2)
                            rise = [lf.ridge_h_in - ROOFCLIP.surface_height(host_lf, e)
                                    for e in ends]
                            face_end = ends[0] if rise[0] >= rise[1] else ends[1]
                            host_fp = ROOFCLIP.footprint_polygon(host_lf)
                            hz = {(c.x(), c.y()): ROOFCLIP.surface_height(host_lf, c)
                                  for ring in rings for c in ring}
                            h_max, den = max(hz.values()), max(hz.values()) - min(hz.values())
                            # ... and only where the host eave actually sits BELOW
                            # the dormer floor, so the ramp rises (note 7b).
                            if (den > 1e-6 and fz - h_max > 0.5
                                    and not ROOFCLIP._contains(host_fp, face_end)):
                                def skirt_z(pt, host_lf=host_lf, h_max=h_max,
                                            den=den, fz=fz):
                                    return h_max + (fz - h_max) * (
                                        h_max - ROOFCLIP.surface_height(host_lf, pt)) / den
                        cheek_parts.extend(_dormer_cheeks(lf, host_lf, ROOFCLIP, cheek_t,
                                                          near, ops, zb, floor_z=fz,
                                                          extra_bands=shed_bands,
                                                          skirt_z=skirt_z))
                        cheek_parts.extend(_dormer_face(lf, host_lf, ROOFCLIP, cheek_t,
                                                        near, ops, zb,
                                                        face_cuts_out=wall_face_cuts,
                                                        floor_z=fz, skirt_z=skirt_z))
                        if skirt_z is not None:
                            for ring in rings:
                                skirt_rings.append([(c.x(), -c.y(), skirt_z(c))
                                                    for c in ring])
                        elif rings:
                            for ring in rings:
                                cantilever_floor_rings.append(
                                    [(c.x(), -c.y(), fz) for c in ring])
                    else:
                        # 0487: a PLAIN roof builds its OWN gable-end wall (the
                        # triangle from the eaves plate to the rake), uniform with
                        # the dormer face -- so a roof over an interior or open end
                        # still closes its gable and shows its window. Where a house
                        # wall already climbs the gable the roof yields and records
                        # the window as a cut into THAT wall (the 0484 path), so
                        # there is no double wall.
                        _reg = per[id(lf)].region
                        gparts, gcuts = _roof_gable_faces(
                            lf, ext_plan_walls, ROOFCLIP, cheek_t,
                            opens_of.get(rid, []), base(lid),
                            region_cells=(_reg.cells if _reg is not None else None))
                        cheek_parts.extend(gparts)
                        wall_face_cuts.extend(gcuts)
            if every:
                # 0174-report.md's own honestly-measured residual, closed
                # here rather than in roofclip.py: the joining-end
                # candidacy shape's own width limit can seat one roof's
                # eaves height directly next to another's unrelated height
                # at a boundary that is NOT a real seam -- each side's own
                # skirt (a constant ROOF_T drop) is far too short to reach
                # across a real height difference, leaving a slot only
                # visible from an oblique angle (his own screenshot; a
                # straight-down ray-cast finds no gap in top-down coverage
                # at all -- the 2D partition itself is exact, per
                # 0174-report.md). A pure ADD: closes the visual step
                # without touching which roof owns which 2D territory, so
                # it cannot revisit the D85 regression two wider candidacy
                # shapes already caused there.
                # R6.b: absolute heights in, absolute heights out -- the
                # lifted geoms already carry each level's base
                for (px, py), (qx, qy), lo_p, lo_q, hi_p, hi_q in \
                        _cross_roof_risers([(lf, per[id(lf)])
                                            for _, _, _, lf in every], ROOFCLIP):
                    # plan (x, y) -> this file's own world frame (x, -y, z)
                    riser_parts.append(_riser_quad(
                        (px, -py), (qx, -qy),
                        lo_p - ROOF_T, lo_q - ROOF_T, hi_p, hi_q))
        else:
            model.info.append("roof clip unavailable (roofclip.py not "
                              "found) -- roofs drawn unclipped")

    # ---- ceilings, clipped to the roof -----------------------------------
    # Built HERE, after `lifted_of` is known: a ceiling is the LESSER of its
    # storey's ceiling line and the underside of the roof above it (Patrick,
    # 2026-11-07), so an attic ceiling follows the roof slope and no ceiling
    # pokes through. Each room triangle (triangulated above -- a room may be
    # non-convex) is clipped to the roof and fan-built into a thin slab whose
    # underside is the ceiling and whose top is the attic floor over it.
    if floors and ceilings and ceiling_jobs:
        lifts = list(lifted_of.values())
        # which lifted roofs are dormers (a `host`): inside a dormer's
        # footprint the host roof is cut away, so it must not clamp the
        # ceiling -- see `_ceiling_pieces`. Computed here from the doc so it
        # does not depend on the `if roofs:` block having run.
        _host_of = {rf.get("id"): rf.get("host")
                    for rf in doc.get("roofs", [])}
        dormer_lf_ids = frozenset(
            id(lf) for rid, lf in lifted_of.items()
            if _host_of.get(rid) is not None)
        ceil_parts = []
        for poly, tris, cz, holes in ceiling_jobs:
            # 0338: a ceiling a stair rises through is cut open over the
            # stairwell before it is clipped to the roof
            if holes:
                cut = []
                for (i, j, k) in tris:
                    for piece in _cut_holes([poly[i], poly[j], poly[k]], holes):
                        cut += [[piece[0], piece[a], piece[a + 1]]
                                for a in range(1, len(piece) - 1)]
            else:
                cut = [[poly[i], poly[j], poly[k]] for (i, j, k) in tris]
            for tri in cut:
                for ring in _ceiling_pieces(
                        tri, cz, lifts, ROOFCLIP,
                        dormer_lf_ids):
                    m = len(ring)
                    lo = np.array([(x, y, z) for x, y, z in ring])
                    hi = np.array([(x, y, z + SLAB_T) for x, y, z in ring])
                    cf = []
                    for a in range(1, m - 1):             # fan (convex piece)
                        cf.append([m, a + m, a + 1 + m])  # top: the attic floor
                        cf.append([0, a + 1, a])          # bottom: the ceiling
                    for a in range(m):                    # edge band
                        b = (a + 1) % m
                        cf += [[a, b, b + m], [a, b + m, a + m]]
                    ceil_parts.append(
                        (np.vstack([lo, hi]), np.array(cf, dtype=int)))
        if ceil_parts:
            v, f = _merge(ceil_parts)
            model.meshes.append(Mesh("ceilings", v, f, CEILING_C))

    # 0367 stage 2: the pyramid-roof furnishings' surfaces, computed once --
    # the walls below climb to them (added to the wall territory), the posts
    # rise to them, and their faces are meshed in the furnishings section. Only
    # when furnishings are drawn (a pyramid is a furnishing).
    pyramid_surfaces = _pyramid_surfaces(doc, lv, base) if furnishings else []
    pyramid_up = [s for s in pyramid_surfaces if s["buildable"]]
    pyramid_terr = (_pyramid_terr(pyramid_up, ROOFCLIP.Pt)
                    if ROOFCLIP is not None else [])

    # ---- walls -----------------------------------------------------------
    # P1 (0297 §2): per level, the storey DIRECTLY ABOVE it -- its base
    # (absolute), its plan walls (for `_on_a_wall`) and its enclosing loops
    # (walls + rooms, for the room-over-piece test). `_wall_under_roofs` bounds
    # a wall's climb at that base wherever the storey above stands over it.
    _bases = sorted({base(lid) for lid in lv})

    def _storey_above(level_id):
        here = base(level_id)
        higher = [e for e in _bases if e > here + 1e-6]
        if not higher:
            return None
        ab = higher[0]
        ab_levels = [lid for lid in lv if abs(base(lid) - ab) < 1e-6]
        ab_walls = []
        for aw in walls:
            if aw.get("level") not in ab_levels or aw.get("type") in ("beam", "partition"):
                continue
            try:
                a, b = vx[aw["v1"]], vx[aw["v2"]]
            except KeyError:
                continue
            awt = float(aw.get("thickness_in") or WALL_T.get(aw.get("type", "interior"), 4.5))
            ab_walls.append((ROOFCLIP.Pt(float(a["x"]), float(a["y"])),
                             ROOFCLIP.Pt(float(b["x"]), float(b["y"])), awt))
        ab_loops = []
        for lid in ab_levels:
            ab_loops.extend(_wall_loops(walls, rooms, vx, lid))
        return (ab, ab_walls, ab_loops)

    above_cache = {lid: _storey_above(lid) for lid in lv} if ROOFCLIP is not None else {}

    # 0411: the near-wall cut needs a centre to tell a wall's OUTWARD side from
    # its inward one, and the camera's horizontal direction. Both are computed
    # once from this view's own walls (not model.bbox, which isn't known yet).
    near_cx = near_cy = 0.0
    near_camdx = near_camdy = 0.0
    if cut_near_walls:
        _n = 0
        for w in walls:
            if w.get("level") not in lv:
                continue
            try:
                a, b = pt(w["v1"]), pt(w["v2"])
            except KeyError:
                continue
            near_cx += a[0] + b[0]
            near_cy += a[1] + b[1]
            _n += 2
        if _n:
            near_cx /= _n
            near_cy /= _n
        # `view_azimuth_deg` is the orbit yaw -- the origin node's
        # eulerRotation.y that fp3dq pushes back. At yaw th the orbit camera's
        # forward in QML is (-sin th, 0, -cos th) (the tested first-person
        # convention in fp3dq.plan_to_qml_pose); the camera therefore SITS in
        # the opposite, (sin th, 0, cos th), which maps to the fp3d world frame
        # (x, -y) as (sin th, -cos th). A near wall -- between the camera and
        # the rooms -- has its outward normal pointing that way, so that is the
        # direction a wall must face to be cut.
        _az = math.radians(view_azimuth_deg or 0.0)
        near_camdx, near_camdy = math.sin(_az), -math.cos(_az)

    by_type = {}
    for w in walls:
        if w.get("level") not in lv:
            continue
        try:
            p1, p2 = pt(w["v1"]), pt(w["v2"])
        except KeyError as e:
            model.notes.append(f"wall {w['id']}: unknown vertex {e}")
            continue
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            model.notes.append(f"wall {w['id']}: zero length -- skipped")
            continue
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux                                  # left normal

        wtype = w.get("type", "interior")
        t = float(w.get("thickness_in") or WALL_T.get(wtype, 4.5))
        z0 = base(w["level"])
        z1 = top(w["level"])
        # A PARTITION divides rooms in plan but builds NO 3D volume
        # (Patrick, 2026-11). It is still a real wall everywhere else -- it
        # splits the wall graph, so detection reads rooms either side of it.
        if wtype == "partition":
            continue
        # A BEAM is a ceiling beam: a box hung `BEAM_DROP_IN` below the level
        # ceiling, running the wall's full length at its own width, no
        # openings. It is not a divider (excluded from the room graph in
        # `bridge.face_at`), so it carries no left/right rooms.
        if wtype == "beam":
            # p1/p2 are already this file's world frame (pt() flipped y), and
            # _box takes world-frame corners -- same convention as quad() below
            half = t / 2.0
            corners = [(p1[0] + nx * half, p1[1] + ny * half),
                       (p2[0] + nx * half, p2[1] + ny * half),
                       (p2[0] - nx * half, p2[1] - ny * half),
                       (p1[0] - nx * half, p1[1] - ny * half)]
            bz1 = top(w["level"])
            bz0 = bz1 - BEAM_DROP_IN
            by_type.setdefault("beam", []).append(_box(corners, bz0, bz1))
            n_wall += 1
            continue
        # 0398 §3.3: a HEDGE renders as a RUN OF OVERLAPPING leafy CLUMPS (the
        # stage-1 Mesh part's blob) instead of a smooth box -- a hedgerow. The
        # clumps are ROUND in plan (so no rotation to the run is needed), stacked
        # in a few layers to the hedge height, staggered row to row, and seeded
        # from the wall id so the same hedge is the same mesh byte for byte. No
        # opening cuts (a hedge has none); the mesh takes WALL_C["hedge"] green.
        if wtype == "hedge":
            hh = WALL_H.get("hedge", 48.0)
            d = max(t * 1.7, 16.0)                  # clump plan diameter
            rows = max(1, round(hh / (d * 0.78)))   # vertical layers
            step = d * 0.6                          # overlap along the run
            n = max(2, int(L / step) + 1)
            sb = abs(hash(("hedge", w.get("id", "")))) & 0xFFFFFFFF
            k = 0
            for r in range(rows):
                zc = z0 + hh * (r + 0.5) / rows
                for i in range(n):
                    s = L * (i + 0.5) / n + (step * 0.25 if r % 2 else -step * 0.25)
                    s = min(max(s, d * 0.35), L - d * 0.35)
                    cx, cy = p1[0] + ux * s, p1[1] + uy * s
                    cl = CABGEO.clump("hedge-%s-%d" % (w.get("id", ""), k),
                                      "hedge", (cx, cy, zc),
                                      (d, d, d * 1.25), sb + k)
                    by_type.setdefault("hedge", []).append(
                        (np.array(cl.verts, dtype=float),
                         np.array(cl.faces, dtype=int)))
                    k += 1
            n_wall += 1
            continue
        # 0492: a FENCE or a RAILING is built as posts + rails + pickets /
        # balusters, so it reads as a fence/railing instead of a solid slab. A
        # gate opening is a GAP: the rails break across it and no pickets stand
        # there. Openings are resolved to (s0, s1) spans the same way the solid
        # wall below resolves its cuts.
        if wtype in ("fence", "railing"):
            fh = WALL_H.get(wtype, 36.0)
            gaps = []
            if openings:
                for o in w.get("openings", []):
                    try:
                        ow, _oh = parse_wwhh(o["code"])
                    except (KeyError, ValueError):
                        continue
                    s0, s1 = opening_span(o.get("anchor", {}), ow, L)
                    if s1 > 0.01 and s0 < L - 0.01:
                        gaps.append((max(0.0, s0), min(L, s1)))
                        n_open += 1
            for vf in _fence_mesh(p1, ux, uy, nx, ny, t, z0, L, fh, gaps, wtype):
                by_type.setdefault(wtype, []).append(vf)
            n_wall += 1
            continue
        cap = WALL_H.get(wtype)
        if cap is not None:
            z1 = min(z1, z0 + cap)

        # 0411: a camera-facing EXTERIOR wall is cut down to `near_cut_in` so
        # the view looks over it into the rooms. Outward normal = the left
        # normal flipped to point away from the view centre; "facing" = within
        # ~72 deg (cos 0.30) of the camera direction. Interior walls, and walls
        # facing away, keep their full height. Lowering z1 here clips the
        # openings below too (they are resolved against z1 next).
        if cut_near_walls and wtype == "exterior":
            mx, my = (p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5
            if (mx - near_cx) * nx + (my - near_cy) * ny >= 0.0:
                onx, ony = nx, ny
            else:
                onx, ony = -nx, -ny
            if onx * near_camdx + ony * near_camdy > 0.30:
                z1 = min(z1, z0 + near_cut_in)

        # resolve openings to (start, end, sill, head) along the wall
        cuts = []
        if openings:
            for o in w.get("openings", []):
                try:
                    ow, oh = parse_wwhh(o["code"])
                except (KeyError, ValueError) as e:
                    model.notes.append(f"wall {w['id']} opening "
                                       f"{o.get('id')}: {e}")
                    continue
                s0, s1 = opening_span(o.get("anchor", {}), ow, L)
                if s1 <= 0.01 or s0 >= L - 0.01:
                    model.notes.append(
                        f"wall {w['id']} opening {o.get('id')} ({o.get('kind')}"
                        f" {o.get('code')}): does not fit -- spans "
                        f"{s0:.1f}..{s1:.1f} of a {L:.1f}\" wall; not cut")
                    continue
                if s0 < -0.01 or s1 > L + 0.01:
                    model.notes.append(
                        f"wall {w['id']} opening {o.get('id')}: overhangs the "
                        f"wall ({s0:.1f}..{s1:.1f} of {L:.1f}\"); clamped")
                s0, s1 = max(0.0, s0), min(L, s1)
                sill = float(o.get("sill_in", 0.0 if o.get("kind") != "window"
                                   else DEFAULT_SILL))
                head = float(o.get("head_in", sill + oh))
                cuts.append((s0, s1, sill, min(head, z1 - z0), False))
                n_open += 1
        # P5 §3 (0294 §3): a dormer face opening whose face yields to THIS wall
        # (recorded in `wall_face_cuts` during the roof pass) becomes a CLIMB-BAND
        # void -- its head is NOT clamped to the wall top and its header climbs to
        # the dormer surface, because the band sits ABOVE the storey top. Sill and
        # head arrive absolute (host datum); rebase to this wall's z0.
        if wall_face_cuts:
            wa = vx.get(w["v1"])
            wb = vx.get(w["v2"])
            if wa is not None and wb is not None:
                wax, way = float(wa["x"]), float(wa["y"])
                wdx, wdy = float(wb["x"]) - wax, float(wb["y"]) - way
                wl = math.hypot(wdx, wdy)
                if wl > 1e-6:
                    wux, wuy = wdx / wl, wdy / wl
                    for (fa, fb, band) in wall_face_cuts:
                        sa = (fa.x() - wax) * wux + (fa.y() - way) * wuy
                        sb = (fb.x() - wax) * wux + (fb.y() - way) * wuy
                        pa = abs(-(fa.x() - wax) * wuy + (fa.y() - way) * wux)
                        pb = abs(-(fb.x() - wax) * wuy + (fb.y() - way) * wux)
                        if max(pa, pb) > t:                 # not on this wall
                            continue
                        c0, c1 = sorted((sa, sb))
                        c0, c1 = max(0.0, c0), min(L, c1)
                        if c1 - c0 <= 1e-6:
                            continue
                        _u0, _u1, sill_z, head_z = band
                        cuts.append((c0, c1, sill_z - z0, head_z - z0, True))
                        n_open += 1
        cuts.sort()

        # loop variables bound as defaults (the repo's idiom, cf.
        # extract._span): a closure over a loop variable is a footgun
        # the moment anyone defers the call (B023)
        def quad(a, b, p1=p1, ux=ux, uy=uy, nx=nx, ny=ny, t=t):
            return [(p1[0] + ux * a + nx * t / 2, p1[1] + uy * a + ny * t / 2),
                    (p1[0] + ux * b + nx * t / 2, p1[1] + uy * b + ny * t / 2),
                    (p1[0] + ux * b - nx * t / 2, p1[1] + uy * b - ny * t / 2),
                    (p1[0] + ux * a - nx * t / 2, p1[1] + uy * a - ny * t / 2)]

        # each solid piece of the wall, capped at the roof surface where a
        # roof on this level is lower than the piece's top (`_wall_under_roofs`).
        # 0367 stage 2: pyramid-roof territories join the ridge roofs, so a wall
        # under a pyramid rises to it (R3) -- exterior to the surface, interior
        # to the lower of surface and ceiling.
        terr = terr_all + pyramid_terr

        # the gable climb (`_wall_under_roofs`): an exterior wall's plan
        # direction, in PLAN space (the y-flip undone, as the roofs are)
        gable_dir = (ux, -uy) if wtype == "exterior" else None

        storey_above = above_cache.get(w["level"])

        def piece(corners, za, zb, to_top, climb_cap=None, base_drop=False, terr=terr, t=t,
                  level=w["level"], gable_dir=gable_dir, storey_above=storey_above):
            # R6.b: the territories carry ABSOLUTE surfaces, so the base
            # the cap is measured from is the building's datum, 0
            return _wall_under_roofs(corners, za, zb, terr, 0.0, ROOFCLIP, t,
                                     to_top, level, gable_dir, storey_above,
                                     climb_cap=climb_cap, base_drop=base_drop)

        parts, cursor = [], 0.0
        for (s0, s1, sill, head, climb_band) in cuts:
            if s0 - cursor > 1e-6:
                # solid pier: full height from the wall's floor base -- the one
                # piece whose base may run DOWN to the roof below (0375 §4 B)
                parts += piece(quad(cursor, s0), z0, z1, True, base_drop=True)
            if sill > 1e-6:
                if climb_band:
                    # P5 §3 (2026-11-08): the wall below a dormer FACE window is
                    # the gable, which can sit ABOVE the host roof -- it climbs
                    # into the dormer like the piers do, but capped at the SILL so
                    # the window stays a hole, not a slot down to the floor.
                    # It must NOT re-fill a DOOR or WINDOW already cut in the HOST
                    # wall below it, though (Patrick, 2026-11: an L1 door under a
                    # front dormer was filled solid in 3D). The host wall is built
                    # with its own openings by the ordinary loop, so OVER a host
                    # opening the gable starts above the host wall top (leaving
                    # that opening its hole and header); elsewhere it fills from
                    # z0 exactly as before (a plain gable below a dormer window).
                    top_z = z0 + sill
                    host = [(c0, c1) for (c0, c1, _cs, _ch, cb) in cuts
                            if not cb and c1 > s0 + 1e-6 and c0 < s1 - 1e-6]
                    edges = sorted({s0, s1} | {e for (c0, c1) in host
                                               for e in (c0, c1) if s0 < e < s1})
                    for a, b in zip(edges, edges[1:], strict=False):
                        mid = 0.5 * (a + b)
                        over = any(c0 - 1e-6 <= mid <= c1 + 1e-6 for (c0, c1) in host)
                        band_base = z1 if over else z0
                        if top_z > band_base + 1e-6:
                            parts += piece(quad(a, b), band_base, top_z, True,
                                           climb_cap=top_z)
                else:
                    # under the sill: a block to min(surface, sill) -- `to_top=
                    # False` already caps it at the roof where the roof is lower.
                    parts += piece(quad(s0, s1), z0, z0 + sill, False)
            if climb_band:
                # P5 §3: the header is ABOVE the storey top and climbs to the
                # dormer surface. `to_top=True` caps it at the surface in the
                # dormer's territory; the nominal top MUST stay ABOVE the base
                # (`z0 + head`) so a cell OUTSIDE the climb (the host's own
                # territory, where this wall does not climb) yields EMPTY -- the
                # wall ended at the host surface below -- rather than extruding an
                # inverted box over the void (z_lo > z_hi fills the window).
                parts += piece(quad(s0, s1), z0 + head, z0 + head + _CLIMB_TOP_IN, True)
            elif z0 + head < z1 - 1e-6:
                parts += piece(quad(s0, s1), z0 + head, z1, True)  # header
            cursor = max(cursor, s1)
        if L - cursor > 1e-6:
            parts += piece(quad(cursor, L), z0, z1, True, base_drop=True)
        if parts:
            by_type.setdefault(wtype, []).extend(parts)
            n_wall += 1

    if cheek_parts:                       # a dormer's sides and face are exterior wall
        by_type.setdefault("exterior", []).extend(cheek_parts)
    for wtype, parts in by_type.items():
        v, f = _merge(parts)
        model.meshes.append(
            Mesh(f"walls:{wtype}", v, f, WALL_C.get(wtype, WALL_C["interior"])))

    # ---- roofs -------------------------------------------------------------
    # 0139-ruling.md's roofline plan, R3: a gable roof is two sloped planes
    # off the ridge plus vertical gable-end triangles (0139 sec2). Heights
    # are measured from the level's own base (0140-ruling.md sec3); pitch is
    # DERIVED, never stored -- rise over the ridge-to-EAVES (wall) run, not
    # to the overhang tip, exactly as `RoofEndOnDialog._recompute` derives it
    # in the editor. The overhang continues the SAME plane at the SAME slope
    # past the eaves line, which is why one quad (ridge to outer edge) is the
    # whole plane rather than a separate flat overhang strip.
    n_roof = n_overhang = 0
    if roofs:
        roof_parts = list(riser_parts)
        # 0367 stage 3: the welding pyramids, as competitors that CUT the roofs
        # under them -- a roof is drawn only where it is higher than the pyramid.
        _pyr_weld = [c for s in pyramid_up
                     if s["st"].get("weld", "auto") == "auto"
                     for c in _pyr_competitors(s)]
        # 0352 phase 3 balcony: the host roof in FRONT of a balcony dormer's face
        # is cut away and a flat deck laid at the dormer level's floor.
        # `terrace_checks` was computed with the clips above (also used to free
        # the balcony walls from the host cap).
        balcony_deck_rings = []
        # P3 (0293 §2c): a dormer's roof SECTION is anchored to the HOST's level
        # base, not its own -- the same base the clip's `_lift_base` used -- so
        # re-levelling the dormer does not move it (the byte-identical
        # `build_model` promotion receipt, 0293 §3). `base(lid)` for any other roof.
        _roof_by_id = {r.get("id"): r for r in doc.get("roofs", [])}

        def _roof_z0(rf):
            h = _roof_by_id.get(rf.get("host"))
            return base((h or rf).get("level"))
        for rf in doc.get("roofs", []):
            rid = rf.get("id", "?")
            lid = rf.get("level")
            if lid not in lv:
                continue
            ridge = rf.get("ridge") or []
            if len(ridge) != 2:
                model.notes.append(
                    f"roof {rid}: ridge needs 2 points -- skipped")
                continue
            p1 = (float(ridge[0][0]), -float(ridge[0][1]))
            p2 = (float(ridge[1][0]), -float(ridge[1][1]))
            ridge_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if ridge_len < 1e-6:
                model.notes.append(f"roof {rid}: zero-length ridge -- skipped")
                continue
            ux, uy = (p2[0] - p1[0]) / ridge_len, (p2[1] - p1[1]) / ridge_len
            nx, ny = -uy, ux

            geom, clip = clips.get(rid, (None, None))
            pyr_comps = ([c for c in _pyr_weld
                          if ROOFCLIP._convex_intersection(
                              ROOFCLIP.footprint_polygon(geom), c["fp"])]
                         if _pyr_weld and geom is not None else [])
            if clip is not None and clip.region is not None:
                # CLIPPED: build the mesh from the visible region's cells.
                # Each cell is split by this roof's own plane boundaries
                # (its ridge line and any hip end's equal-height lines) so
                # every piece lies in ONE plane, then lifted onto the
                # surface -- z from the same `surface_height` the plan's
                # seam was found with -- and emitted in this file's world
                # frame (x, -y, z). The seam in 3D falls out where the two
                # roofs' cells meet at equal height; a JOINED end (clip.ext
                # > 0 there) gets no end face -- it is inside the other
                # roof; an unjoined GABLE end keeps its vertical triangle.
                z0 = _roof_z0(rf)
                pieces = list(clip.region.cells)
                for pt, d in ROOFCLIP._cut_lines(geom):
                    pieces = [q for cell in pieces
                              for q in ROOFCLIP._split_by_line(cell, pt, d)]
                # cut each cell EXACTLY at any balcony terrace on this host, so a
                # thin strip is removed cleanly rather than by whole-cell centroid
                _my_terrs = [t for t in terrace_checks if t[0] == rid]
                for t in _my_terrs:
                    for a, dd in _terrace_boundary_lines(t, ROOFCLIP):
                        pieces = [q for cell in pieces
                                  for q in ROOFCLIP._split_by_line(cell, a, dd)]
                for piece in pieces:
                    c0 = ROOFCLIP._centroid(piece)
                    deck_z = next((dz for hid, fc, u, nn, wl, wr, dz, lim
                                   in terrace_checks
                                   if hid == rid
                                   and _in_terrace(c0, fc, u, nn, wl, wr, lim)),
                                  None)
                    if deck_z is not None:
                        # BALCONY: cut the host here, lay the deck at the attic floor
                        balcony_deck_rings.append(
                            [(c.x(), -c.y(), deck_z) for c in piece])
                        continue
                    _emit_welded(
                        roof_parts,
                        [(c.x(), -c.y(), z0 + ROOFCLIP.surface_height(geom, c))
                         for c in piece], piece,
                        (lambda c, z0=z0, geom=geom:
                         z0 + ROOFCLIP.surface_height(geom, c)), pyr_comps)
                # sec 8.5: a cantilevered balcony reaches PAST the host, where no
                # host cell exists to deck -- lay its floor out to the front wall.
                for t in _my_terrs:
                    for ring in _balcony_overhang_deck(t, geom, ROOFCLIP):
                        balcony_deck_rings.append([(c.x(), -c.y(), t[6]) for c in ring])
                # THE LOWER ROOF RUNS UNDER THE OVERHANG (0240-report.md
                # sec1): the cells of this roof's own footprint the clip
                # hid, built at its own surface wherever the roof covering
                # them merely overhangs the walls of its level, cut at the
                # seam where this surface would rise above the cover's
                # (computed with the clips above, so the walls saw them).
                for piece in hidden_of.get(rid, []):
                    _emit_welded(
                        roof_parts,
                        [(c.x(), -c.y(), z0 + ROOFCLIP.surface_height(geom, c))
                         for c in piece], piece,
                        (lambda c, z0=z0, geom=geom:
                         z0 + ROOFCLIP.surface_height(geom, c)), pyr_comps)
                    n_overhang += 1
                # A GABLE END IS OPEN (Patrick, 2026-10-06; 0223-report.md
                # sec3): no roof-material triangle closes it -- the wall
                # under it climbs to the roof instead (`_wall_under_roofs`,
                # THE GABLE WALL CLIMBS). This retires R3's "gables closed"
                # line and R4g's `_gable_fascia_pieces`, which clipped that
                # triangle's degenerate plan line against the region; the
                # history is in 0174-report.md sec5 and 0176-ruling.md sec4.
                for w in clip.warnings:
                    model.info.append(f"roof {rid}: {w}")
                n_roof += 1
                continue

            # R4a: span_in/overhang_in are [left, right] in PLAN space
            # (roofs.py's own convention: left = the ridge direction's own
            # +90deg-rotated normal, BEFORE this file's y-flip). That flip
            # reverses handedness -- this world frame's own +n (nx, ny)
            # is roofs.py's RIGHT (index 1), not its left, so e_pos below
            # reads index 1 and e_neg reads index 0. Get this backwards and
            # an asymmetric roof still builds two planes, just mirrored
            # left-right against what the 2D plan shows for the same
            # document -- test_viewer_model.py's own cross-check test
            # exists so a future edit here cannot get away with that.
            span_raw = rf.get("span_in")
            if isinstance(span_raw, (list, tuple)) and len(span_raw) == 2:
                span_left, span_right = float(span_raw[0]), float(span_raw[1])
            else:
                span_left = span_right = nearest_span(lid, p1, p2)
            overhang_raw = rf.get("overhang_in", 0.0) or 0.0
            if isinstance(overhang_raw, (list, tuple)):
                oh_left, oh_right = float(overhang_raw[0]), float(overhang_raw[1])
            else:
                oh_left = oh_right = float(overhang_raw)
            reach_pos, reach_neg = span_right + oh_right, span_left + oh_left

            eaves_h = float(rf.get("eaves_h_in", 96.0))
            ridge_h = float(rf.get("ridge_h_in", 132.0))
            slope_pos = (ridge_h - eaves_h) / span_right if span_right > 1e-6 else 0.0
            slope_neg = (ridge_h - eaves_h) / span_left if span_left > 1e-6 else 0.0
            edge_h_pos = ridge_h - slope_pos * reach_pos
            edge_h_neg = ridge_h - slope_neg * reach_neg

            # R4b: a HIP end (`gable[i] == False`) pushes that end's eave
            # corners PAST the ridge end along the axis by the hip run
            # (the mean of the two side spans -- equal to the side span on
            # every symmetric roof, so all faces share one pitch) plus the
            # mean overhang, exactly as `roofs.py`'s `RoofItem.hip_extension`
            # defines it (duplicated, not imported: this file stays Qt-free).
            # The end face is then the same apex-to-two-corners triangle a
            # gable end already is, just tilted instead of vertical -- and
            # each side plane becomes a trapezoid, still planar because the
            # extended corner keeps its side's own perp offset and height.
            gable = rf.get("gable") or [True, True]
            hip_oh = (oh_left + oh_right) / 2.0
            # 0258: the hip run is the END'S OWN `hip_run_in` when the record
            # says, else the mean of the spans (`RoofItem.hip_extension`)
            runs_raw = rf.get("hip_run_in") or [None, None]
            hip_runs = [((span_left + span_right) / 2.0)
                        if (i >= len(runs_raw) or runs_raw[i] is None) else float(runs_raw[i])
                        for i in (0, 1)]
            # the per-end RAKE overhang (a GABLE end's `end_overhang_in`, and a
            # dormer's face eave): a gable end extends BOTH its ridge end and
            # its eaves flat along the axis, so the plane overhangs the gable
            # wall; a hip end extends only its eaves (`hip_ext`, its ridge end
            # is the apex). `RoofItem._extended_ridge`, mirrored Qt-free.
            eo_raw = rf.get("end_overhang_in") or [0.0, 0.0]
            end_oh = ([float(eo_raw[0]), float(eo_raw[1])]
                      if isinstance(eo_raw, (list, tuple)) else [float(eo_raw)] * 2)
            hip_ext = [0.0 if (i < len(gable) and gable[i]) else hip_runs[i] + hip_oh
                       for i in (0, 1)]
            rake = [end_oh[i] if (i < len(gable) and gable[i]) else 0.0 for i in (0, 1)]
            ext = [hip_ext[i] + rake[i] for i in (0, 1)]
            a1 = (p1[0] - ux * ext[0], p1[1] - uy * ext[0])
            a2 = (p2[0] + ux * ext[1], p2[1] + uy * ext[1])

            z0 = _roof_z0(rf)
            ridge_z = z0 + ridge_h
            edge_z_pos = z0 + edge_h_pos
            edge_z_neg = z0 + edge_h_neg
            r1 = (p1[0] - ux * rake[0], p1[1] - uy * rake[0], ridge_z)
            r2 = (p2[0] + ux * rake[1], p2[1] + uy * rake[1], ridge_z)

            def corner(a, sign, reach, edge_z, end, hip_ext=hip_ext, hip_runs=hip_runs,
                       z0=z0, ridge_h=ridge_h, eaves_h=eaves_h, nx=nx, ny=ny):
                # (loop variables bound as defaults: the repo's idiom, B023)
                # a side with no plane (a SHED's right side, 0248 plan A)
                # has its corner ON the ridge line -- and at a hip end that
                # corner sits on the HIP plane, which descends along the
                # ridge line too, exactly as `surface_height` says beyond
                # the ridge end (the clipped path already builds it so);
                # at ridge height the hip face would be a flat shelf
                if reach <= 1e-6 and hip_ext[end] > 1e-6 and hip_runs[end] > 1e-6:
                    return (a[0], a[1], z0 + ridge_h - (ridge_h - eaves_h) / hip_runs[end] * hip_ext[end])
                return (a[0] + sign * nx * reach, a[1] + sign * ny * reach, edge_z)

            e_pos1 = corner(a1, 1.0, reach_pos, edge_z_pos, 0)
            e_pos2 = corner(a2, 1.0, reach_pos, edge_z_pos, 1)
            e_neg1 = corner(a1, -1.0, reach_neg, edge_z_neg, 0)
            e_neg2 = corner(a2, -1.0, reach_neg, edge_z_neg, 1)

            # the two roof planes -- one on each side of the ridge; a
            # SHED (0248 plan A) has only the left one, its right reach 0,
            # and a zero-width slab is not built (a degenerate ring)
            def _wh(c, z0=z0, geom=geom):
                return z0 + ROOFCLIP.surface_height(geom, c)
            if reach_pos > 1e-6:
                _emit_welded(
                    roof_parts, [r1, r2, e_pos2, e_pos1],
                    [ROOFCLIP.Pt(p[0], -p[1]) for p in (r1, r2, e_pos2, e_pos1)],
                    _wh, pyr_comps)
            if reach_neg > 1e-6:
                _emit_welded(
                    roof_parts, [r1, e_neg1, e_neg2, r2],
                    [ROOFCLIP.Pt(p[0], -p[1]) for p in (r1, e_neg1, e_neg2, r2)],
                    _wh, pyr_comps)

            # the end faces: (R4b) a hip end's sloped face, one triangle
            # with its apex at the ridge end. A GABLE END IS OPEN (Patrick,
            # 2026-10-06): the roof ends at the ridge end as drawn, and the
            # exterior wall beneath climbs to meet it (`_wall_under_roofs`).
            ends = ((r1, e_pos1, e_neg1), (r2, e_pos2, e_neg2))
            for end, (apex, ep, en) in enumerate(ends):
                if end < len(gable) and gable[end]:
                    continue
                _emit_welded(
                    roof_parts, [apex, ep, en],
                    [ROOFCLIP.Pt(p[0], -p[1]) for p in (apex, ep, en)],
                    _wh, pyr_comps)
            n_roof += 1

        if roof_parts:
            v, f = _merge(roof_parts)
            model.meshes.append(Mesh("roofs", v, f, ROOF_C))
        if balcony_deck_rings:
            v, f = _merge([_prism_slab(ring, SLAB_T) for ring in balcony_deck_rings])
            model.meshes.append(Mesh("balcony", v, f, DECK_C))
        # sec 8.4: the attic floor closed under a cantilevered (non-balcony) dormer
        if cantilever_floor_rings:
            v, f = _merge([_prism_slab(ring, SLAB_T) for ring in cantilever_floor_rings])
            model.meshes.append(Mesh("dormer_floor", v, f, FLOOR_C["interior"]))
        # 0360 stage 3 (inc 3), notes 7b/7c: the roof-skirt (S deg) that REPLACES
        # that flat floor -- a sloped roof surface, so it carries the roof material
        if skirt_rings:
            v, f = _merge([_prism_slab(ring, ROOF_T) for ring in skirt_rings])
            model.meshes.append(Mesh("roofs", v, f, ROOF_C))

    # ---- furnishings -----------------------------------------------------
    if furnishings:
        specs, materials, problems = (catalog if catalog is not None
                                      else load_catalog())
        model.notes.extend(problems)
        # 0367 stage 2/3: build the pyramid-roof face slabs. Stage 3 welds a
        # `weld: auto` pyramid against the roofs under it -- each roof's TERRITORY
        # cells (the clip region, or its footprint when unclipped) and its
        # surface are the competitors, so the pyramid is drawn only where it is
        # the higher surface.
        roof_comps_for_pyr = []
        if ROOFCLIP is not None and pyramid_up:
            for _rid, _lf in lifted_of.items():
                _g, _clip = clips.get(_rid, (None, None))
                _cells = (list(_clip.region.cells)
                          if _clip is not None and _clip.region is not None
                          else [ROOFCLIP.footprint_polygon(_lf)])
                _cuts = ROOFCLIP._cut_lines(_lf)
                for _cell in _cells:
                    roof_comps_for_pyr.append({
                        "fp": _cell, "cuts": _cuts,
                        "h": (lambda pt, lf=_lf: ROOFCLIP.surface_height(lf, pt))})
        _pyramid_face_meshes(pyramid_surfaces, model, roof_comps_for_pyr)
        parts = {}
        unknown_kind, unknown_mat, unknown_form, pending_form = (
            set(), set(), set(), set())
        no_roof_posts = set()
        n_param_stairs = 0
        level_elevs = [float(L.get("elevation_in", 0.0) or 0.0)
                       for L in doc.get("levels", [])]
        outline_dir = _assets_dir()
        _OUTLINE_CACHE.clear()      # per build, so a test can swap the catalog
        _SIDE_CACHE.clear()
        by_side, side_failed = set(), set()
        by_parts = set()
        by_sauna = set()                  # 0493: saunas built from parts
        by_dormer = set()                 # 0352: furnishing dormers (3D in phase 3)
        room_style_of = {r.get("id"): (r.get("properties") or {}).get("style")
                         for r in rooms}
        room_ceiling_of = {r.get("id"): (r.get("properties") or {}).get(
            "ceiling_height_in") for r in rooms}
        for fu in doc.get("furnishings", []):
            if fu.get("level") not in lv:
                continue
            pos = fu.get("pos") or [0, 0]
            cx, cy = float(pos[0]), -float(pos[1])
            kind = fu.get("kind", "")
            if kind == "dormer":
                # 0352 phase 3: a dormer furnishing's 3D is its ROOF -- it was
                # folded into `doc["roofs"]` above (`_dormer_roof_records`,
                # host resolved by the anchor) and the roof/host machinery has
                # already meshed it. Here it is only COUNTED as a furnishing (its
                # mesh is not a catalog box), never drawn twice.
                by_dormer.add(kind)
                n_furn += 1
                continue
            if kind == "pyramid_roof":
                # 0367 stage 2: a pyramid roof's 3D is its FACE SLAB, already
                # built by `_pyramid_meshes` above (its own geometry, not a
                # catalog box). Counted here, never drawn as a box.
                by_dormer.add(kind)
                n_furn += 1
                continue
            spec = specs.get(kind)
            if spec is None:
                unknown_kind.add(kind or "?")
                spec = CATALOG_DEFAULT
            fw = float(spec.get("width_in", CATALOG_DEFAULT["width_in"]))
            fd = float(spec.get("depth_in", CATALOG_DEFAULT["depth_in"]))
            fh = float(spec.get("height_in", CATALOG_DEFAULT["height_in"]))
            elev = float(spec.get("elevation_in", 0.0) or 0.0)
            mat = spec.get("material") or "unknown"
            form = spec.get("form") or "box"
            # PRESERVED BEFORE `form` GETS OVERWRITTEN TO THE GENERIC "prism"
            # DISPATCH TAG BELOW -- `build_prism` needs the real catalog form
            # ("vessel" vs "enclosure") to decide whether an internal region
            # may recess (handoff 0018 SS4), and by the time `form == "prism"`
            # is checked further down, this is the only place that still knows.
            catalog_form = form
            outline = None
            # 0325: a vehicle's side elevation, when the catalog names one and
            # it can be read. Looked up BEFORE the form is sorted, so a lofted
            # vehicle is not also counted as a pending form drawn from its
            # plan symbol.
            side_profile = None
            if spec.get("side_file"):
                side_profile = load_side(kind, specs, outline_dir)
                if side_profile is None:
                    side_failed.add(kind)
            if form not in KNOWN_FORMS:
                # A form nothing recognises is a catalog the viewer cannot
                # read, so it is loud, exactly like an unknown kind.
                unknown_form.add(form)
                form, mat = "box", "unknown"
            elif form not in BUILT_FORMS and side_profile is None:
                # PRISM IS THE FALLBACK, in place of the box (handoff 0012's
                # ruling). A form whose own generator is not written yet is
                # drawn from the item's PLAN SYMBOL -- data that already exists
                # for every item, at its true footprint -- rather than as a
                # rectangle that is merely the right size.
                #
                # The box is still there behind it, for a symbol drawn entirely
                # in strokes: those have no outline to extrude, and a prism
                # would have to invent one. Which items land where is REPORTED,
                # because "a third of the catalog renders as a box" is a claim
                # that has to stay checkable.
                pending_form.add(form)
                outline = load_outline(kind, specs, outline_dir)
                if outline[0]:
                    form = "prism"
                else:
                    still_box.add(kind)
            if _colour(materials, mat) is None:
                unknown_mat.add(mat)
                mat = "unknown"
            a = math.radians(-float(fu.get("rotation", 0.0)))
            ca, sa = math.cos(a), math.sin(a)

            def place(lx, ly, cx=cx, cy=cy, ca=ca, sa=sa):
                # loop variables bound as defaults (B023, the repo's idiom)
                return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

            # elevation_in is the UNDERSIDE above the level's floor: 0 for
            # anything floor-bearing, non-zero for the wall-hung and
            # counter-mounted items, which used to sit on the floor.
            z = base(fu.get("level")) + elev
            if catalog_form == "column":
                # 0258 (plan E): a post rises from its level to the ROOF
                # ABOVE IT -- the lowest roof whose footprint covers the
                # point, its underside there; the catalog's height only
                # when no roof stands over it (said in the report)
                # (the lifted geoms are in the DOCUMENT's plan frame, y down,
                # as `from_record` builds them -- not this mesh's world frame)
                top = _roof_underside_at(lifted_of, float(pos[0]), float(pos[1]),
                                         z + 12.0, pyramids=pyramid_up)
                if top is None:
                    no_roof_posts.add(kind)
                else:
                    fh = top - z
            if kind == "post":
                # 0492: a post is built in its chosen STYLE (square timber,
                # newel, fluted or round) up to the roof underside above it, or
                # -- with no roof -- its own stand-alone `height_in`, instead of
                # a plain column box at the catalog height.
                pst = fu.get("state") or {}
                roof_over = catalog_form == "column" and top is not None
                ph = fh if roof_over else (
                    POSTGEO.normalize_state(pst)["height_in"]
                    if POSTGEO is not None else fh)
                for solid in build_post(pst, place, fw, ph, z):
                    parts.setdefault(mat, []).append(solid)
                n_furn += 1
                continue
            if kind == "sauna":
                # 0493: a sauna is a wooden box lined with horizontal teak
                # boards, a raised backless L-bench, a stone stove with a
                # cluster of GLOWING rocks (a warm point light), and a real
                # door cut-out -- instead of the catalog enclosure block.
                built, light = build_sauna(fu.get("state"), place,
                                           base(fu.get("level")))
                if built:
                    if light is not None:
                        model.lights.append(dict(light, id=fu.get("id")))
                    for part_mat, solids in built.items():
                        if _colour(materials, part_mat) is None:
                            unknown_mat.add(part_mat)
                            part_mat = "unknown"
                        parts.setdefault(part_mat, []).extend(solids)
                    by_sauna.add(kind)
                    n_furn += 1
                    continue
            if spec.get("cabinet"):
                # 0329: a cabinet or an appliance is built from PARTS -- doors,
                # drawers, toe kick, countertop -- in the materials its own
                # parameters and its ROOM'S STYLE resolve to. With the
                # calculator missing it falls through to the catalog box.
                try:
                    ceiling = float(room_ceiling_of.get(fu.get("room"))
                                    or lv[fu.get("level")].get("height_in", 96.0))
                except (TypeError, ValueError):
                    ceiling = 96.0
                built, light = build_cabinet(
                    spec["cabinet"], fu.get("state"),
                    room_style_of.get(fu.get("room")), place,
                    base(fu.get("level")), ceiling)
                if light is not None:
                    model.lights.append(dict(light, id=fu.get("id")))
                if built:
                    for part_mat, solids in built.items():
                        if _colour(materials, part_mat) is None:
                            unknown_mat.add(part_mat)
                            part_mat = "unknown"
                        parts.setdefault(part_mat, []).extend(solids)
                    by_parts.add(kind)
                    n_furn += 1
                    continue
            if side_profile is not None:
                # 0325: a vehicle with a SIDE ELEVATION is lofted from it --
                # paint, glass, tyres and trim each in their own material. One
                # whose file cannot be read was sorted above like any other
                # form (drawn from its plan symbol) and is NAMED in the report
                # rather than quietly a block again.
                lofted = build_vehicle(place, fw, fd, fh, z, side_profile)
                if lofted:
                    for part_mat, solids in lofted.items():
                        if _colour(materials, part_mat) is None:
                            unknown_mat.add(part_mat)
                            part_mat = "unknown"
                        parts.setdefault(part_mat, []).extend(solids)
                    by_side.add(kind)
                    n_furn += 1
                    continue
                side_failed.add(kind)        # read, but nothing to build: a box
            if kind == "stairs":
                # 0323: a stair that carries PARAMETERS is built from them --
                # treads, risers, stringers, landing -- by the calculator the
                # editor drew its plan symbol with. A stair without them (one
                # saved before 0323) falls through to the catalog box below.
                stair = build_stair(fu.get("state"), place, z,
                                    base(fu.get("level")), level_elevs)
                if stair:
                    parts.setdefault(mat, []).extend(stair)
                    n_param_stairs += 1
                    n_furn += 1
                    continue
            if form == "prism" and outline is None:      # an explicit `prism`
                outline = load_outline(kind, specs, outline_dir)
            # THE PRISM IS ATTEMPTED HERE RATHER THAN INSIDE `build_solid`, so
            # the bookkeeping can never claim a prism that is really a box.
            # `build_solid` falls back silently by design (it does not know the
            # kind, so it cannot name it), which means its return is non-empty
            # either way and tells the caller nothing.
            # BODY and REGION may carry DIFFERENT materials (0018 SS6): a
            # vessel's region is its declared contents (water, translucent);
            # an enclosure's is a solid standing on the floor (a bench, a
            # stove). Falls back to the body's own material when the catalog
            # states none, which is every item this ruling does not touch.
            region_mat = spec.get("region_material") or mat
            if _colour(materials, region_mat) is None:
                unknown_mat.add(region_mat)
                region_mat = "unknown"

            body_solid, region_solid = None, None
            if form == "prism":
                body_solid, region_solid = build_prism(
                    place, fw, fd, fh, z, outline or ([], (0.0, 0.0)),
                    form=catalog_form)
                if body_solid or region_solid:
                    by_prism.add(kind)
                else:                    # a ring that would not triangulate
                    form = "box"
                    by_prism.discard(kind)
                    still_box.add(kind)
            if not body_solid and not region_solid:
                body_solid = build_solid(form, place, fw, fd, fh, z, outline)
            parts.setdefault(mat, []).extend(body_solid or [])
            if region_solid:
                parts.setdefault(region_mat, []).extend(region_solid)
            n_furn += 1
        for mat, plist in parts.items():
            v, f = _merge(plist)
            col = _colour(materials, mat) or UNKNOWN_C
            model.meshes.append(Mesh(f"furnishings:{mat}", v, f, col,
                                     translucent=col[3] < 1.0))
        if by_parts:
            model.info.append(
                f"{len(by_parts)} cabinet / appliance kind(s) BUILT FROM PARTS "
                f"in their room's style: " + ", ".join(sorted(by_parts)))
        if by_sauna:
            model.info.append(
                f"{len(by_sauna)} sauna(s) BUILT FROM PARTS (a teak-lined box, "
                f"an L-bench, a stone stove with glowing rocks, a door cut-out): "
                + ", ".join(sorted(by_sauna)))
        if by_side:
            model.info.append(
                f"{len(by_side)} vehicle kind(s) LOFTED FROM THEIR SIDE "
                f"ELEVATION: " + ", ".join(sorted(by_side)))
        if by_dormer:
            model.info.append(
                f"{len(by_dormer)} dormer furnishing(s) NOT YET BUILT in 3D "
                "(their roof comes from to_roof_record in phase 3, 0352): "
                + ", ".join(sorted(by_dormer)))
        if side_failed:
            model.notes.append(
                "vehicle side elevation(s) named in the catalog but unusable, "
                "drawn without them: "
                + ", ".join(sorted(side_failed)))
        if n_param_stairs:
            model.info.append(
                f"{n_param_stairs} stair(s) built from their parameters "
                f"(treads, risers, stringers)")
        if no_roof_posts:
            model.info.append(
                "post kind(s) with no roof over them, drawn at the catalog "
                "height: " + ", ".join(sorted(no_roof_posts)))
        if unknown_kind:
            model.notes.append(
                "furnishing kind(s) in no catalog, drawn at the default box "
                "in magenta: " + ", ".join(sorted(unknown_kind)))
        if unknown_mat:
            model.notes.append(
                "furnishing material(s) not in materials.json, drawn in "
                "magenta: " + ", ".join(sorted(unknown_mat)))
        if unknown_form:
            model.notes.append(
                "furnishing form(s) this viewer does not recognise, drawn as "
                "a box in magenta: " + ", ".join(sorted(unknown_form)))
        if pending_form:
            # INFO, not a note: a recognised form whose generator is a later
            # pass is a known gap, not a document that could not be drawn.
            model.info.append(
                "furnishing form(s) recognised but not yet built, drawn from "
                "the plan symbol where there is one: "
                + ", ".join(sorted(pending_form)))
        if by_prism:
            model.info.append(
                f"{len(by_prism)} kind(s) EXTRUDED FROM THEIR PLAN SYMBOL "
                f"(prism): " + ", ".join(sorted(by_prism)))
        if still_box:
            # NAMED, not counted. "A third of the catalog renders as a box" was
            # the sentence that sized this work, and the only way it stays
            # checkable is if the survivors are listed rather than totalled --
            # a count cannot be argued with and cannot be acted on.
            model.info.append(
                f"{len(still_box)} kind(s) STILL DRAWN AS A BOX -- the plan "
                f"symbol has no closed filled shape to extrude: "
                + ", ".join(sorted(still_box)))

    # ---- bounds ----------------------------------------------------------
    allv = [m.verts for m in model.meshes if len(m.verts)]
    if allv:
        a = np.vstack(allv)
        model.bbox = (a.min(axis=0), a.max(axis=0))
    model.stats = {"levels": list(lv), "walls": n_wall, "openings": n_open,
                   "rooms": n_floor, "furnishings": n_furn, "roofs": n_roof,
                   "triangles": int(sum(len(m.faces) for m in model.meshes)),
                   # WHICH kinds, not how many: the sentence this work is
                   # measured against ("a third of the catalog renders as a
                   # box") can only be falsified by a list
                   "prism_kinds": sorted(by_prism),
                   "box_fallback_kinds": sorted(still_box),
                   # 0325: the kinds lofted from a side elevation -- a third
                   # list, so a vehicle is never counted as a prism it is not
                   "side_profile_kinds": sorted(by_side) if furnishings else [],
                   # 0329: the kinds built from cabinet PARTS
                   "cabinet_kinds": sorted(by_parts) if furnishings else [],
                   # 0493: the sauna(s) built from parts (their own list, so a
                   # sauna is not counted as a cabinet it is not)
                   "sauna_kinds": sorted(by_sauna) if furnishings else [],
                   # 0352: furnishing dormers, counted but not yet meshed
                   # (their 3D roof is phase 3, via to_roof_record)
                   "dormer_kinds": sorted(by_dormer) if furnishings else [],
                   "lights": len(model.lights)}
    return model


def export_obj(model, path):
    """Wavefront OBJ, one group per mesh -- opens in anything."""
    with open(path, "w") as fh:
        fh.write("# FloorPlanner v5 -> OBJ (fp3d.py)\n")
        off = 1
        for m in model.meshes:
            fh.write(f"g {m.name}\n")
            for x, y, z in m.verts:
                fh.write(f"v {x:.4f} {z:.4f} {y:.4f}\n")   # OBJ is y-up
            for a, b, c in m.faces:
                fh.write(f"f {a + off} {b + off} {c + off}\n")
            off += len(m.verts)


# --------------------------------------------------------------------------
# Qt viewer
# --------------------------------------------------------------------------

# Key / fill / sky rig, applied in numpy rather than GLSL.
#
# An earlier version of this file registered a custom shader.  It compiled
# against desktop GLSL and failed hard on stacks that build with "#version 100"
# (GLSL ES), where gl_Normal / gl_Color / ftransform do not exist.  Since the
# rig is deliberately WORLD-fixed -- the sun must not swim while you orbit --
# nothing is lost by baking it into per-face colours, and it now works on every
# driver and every pyqtgraph version, with no shader compilation at all.
_KEY = np.array([0.352, -0.554, 0.755])
_FILL = np.array([-0.701, 0.409, 0.584])


def shade_faces(verts, faces, color):
    """Per-face RGBA for a mesh, lit by the rig above.  (M, 4) float32.

    Relies on `_box` and the floor builder winding every face outward; a face
    wound inward would come out dark, which is why the winding is normalised
    at source rather than papered over with abs() here.
    """
    tri = verts[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    n = n / ln
    key = np.maximum(n @ _KEY, 0.0)
    fill = np.maximum(n @ _FILL, 0.0)
    sky = 0.5 + 0.5 * n[:, 2]                    # up-facing reads lighter
    lit = np.minimum(0.24 + 0.58 * key + 0.16 * fill + 0.18 * sky, 1.30)
    rgb = np.clip(lit[:, None] * np.asarray(color[:3])[None, :], 0.0, 1.0)
    alpha = color[3] if len(color) > 3 else 1.0
    return np.hstack([rgb, np.full((len(rgb), 1), alpha)]).astype(np.float32)


def make_view(model, edges=False, xray=False, flat=False, parent=None):
    """A GLViewWidget showing `model`, recentred on the origin.

    Recentring (rather than moving the camera target) keeps this working
    across pyqtgraph versions, which disagree about the type of opts['center'].
    """
    import pyqtgraph.opengl as gl

    class _View(gl.GLViewWidget):
        """Adds architectural view presets: T top, F front, S side, I iso."""

        PRESETS = {"t": (90, -90), "f": (0, -90), "s": (0, 0), "i": (28, -60)}

        def keyPressEvent(self, ev):
            k = ev.text().lower()
            if k in self.PRESETS:
                el, az = self.PRESETS[k]
                self.setCameraPosition(elevation=el, azimuth=az)
                ev.accept()
                return
            if k == "r":
                self.setCameraPosition(distance=self._home, elevation=28,
                                       azimuth=-60)
                ev.accept()
                return
            super().keyPressEvent(ev)

    view = _View(parent)
    view.setBackgroundColor((26, 28, 32))

    if model.bbox is not None:
        lo, hi = model.bbox
        ctr = (lo + hi) / 2.0
        span = float(max(hi - lo)) or 100.0
        floor_z = float(lo[2]) - ctr[2] - SLAB_T
    else:
        ctr, span, floor_z = np.zeros(3), 100.0, 0.0

    grid = gl.GLGridItem()
    grid.setSize(span * 1.7, span * 1.7)
    grid.setSpacing(60.0, 60.0)                    # 5 ft
    grid.translate(0, 0, floor_z)
    view.addItem(grid)

    for m in model.meshes:
        if not len(m.faces):
            continue
        col, translucent = m.color, m.translucent
        if xray and m.name.startswith("walls:"):
            col = (col[0], col[1], col[2], 0.30)       # see the plan through it
            translucent = True
        opts = dict(smooth=False, drawEdges=edges, edgeColor=(0, 0, 0, 0.25),
                    glOptions="translucent" if translucent else "opaque")
        if flat:
            # Escape hatch: pyqtgraph's own shader, flat colour.  Floors go
            # dark -- it has one hard-coded light and no sky term -- but it is
            # the configuration that is known to work everywhere.
            view.addItem(gl.GLMeshItem(vertexes=m.verts - ctr, faces=m.faces,
                                       color=col, shader="shaded", **opts))
        else:
            md = gl.MeshData(vertexes=m.verts - ctr, faces=m.faces,
                             faceColors=shade_faces(m.verts, m.faces, col))
            view.addItem(gl.GLMeshItem(meshdata=md, shader=None, **opts))

    view._home = span * 1.4
    view.setCameraPosition(distance=view._home, elevation=28, azimuth=-60)
    return view


def Plan3DWidget(model, edges=False, xray=False, flat=False, parent=None):
    """The reusable piece: view + a one-line status strip, as a QWidget.

    This is what to drop into a QDialog when the app grows a 3D popup:

        from fp3d import build_model, Plan3DWidget
        dlg = QDialog(self); lay = QVBoxLayout(dlg)
        lay.addWidget(Plan3DWidget(build_model(self.snapshot())))
        dlg.resize(1100, 780); dlg.show()
    """
    from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

    w = QWidget(parent)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    view = make_view(model, edges=edges, xray=xray, flat=flat)
    lay.addWidget(view, 1)

    s = model.stats
    msg = (f"  {s['rooms']} rooms · {s['walls']} walls · {s['openings']} "
           f"openings · {s['furnishings']} furnishings · "
           f"{s['triangles']:,} triangles")
    if model.notes:
        msg += f"  ·  ⚠ {len(model.notes)} needing attention"
    msg += ("      drag orbit · middle-drag pan · wheel zoom · "
            "T top  F front  S side  I iso  R reset")
    bar = QLabel(msg)
    bar.setStyleSheet("color:#98a0ac; background:#16181c; padding:5px 2px;")
    if model.notes:
        bar.setToolTip("\n".join(model.notes))
    lay.addWidget(bar)
    w.view = view
    return w


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", help="a v5 design JSON file")
    ap.add_argument("--level", action="append", default=None,
                    help="level id to show (repeatable); default all")
    ap.add_argument("--list-levels", action="store_true")
    ap.add_argument("--no-furnishings", action="store_true")
    ap.add_argument("--no-floors", action="store_true")
    ap.add_argument("--no-openings", action="store_true",
                    help="draw walls solid, ignoring doors and windows")
    ap.add_argument("--no-roofs", action="store_true")
    ap.add_argument("--no-ceilings", action="store_true",
                    help="omit room ceilings / attic floors (open top)")
    ap.add_argument("--dollhouse", action="store_true",
                    help="open-top single floor: implies --no-roofs and "
                         "--no-ceilings (pair with --level to pick the floor)")
    ap.add_argument("--wall-height", type=float, default=None,
                    help='override level height, inches (default: the level\'s)')
    ap.add_argument("--edges", action="store_true",
                    help="draw mesh edges (reads more like a drawing)")
    ap.add_argument("--flat", action="store_true",
                    help="use pyqtgraph's own shader instead of baked lighting")
    ap.add_argument("--xray", action="store_true",
                    help="walls translucent, so the whole plan reads at once")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="also list the routine items (outline tidy-ups, "
                         "forms not yet built)")
    ap.add_argument("--dump", action="store_true",
                    help="print stats and the placement report, then exit")
    ap.add_argument("--obj", metavar="PATH", help="write OBJ and exit")
    ap.add_argument("--shot", metavar="PATH", help="render to PNG and exit")
    ap.add_argument("--azimuth", type=float, default=None,
                    help="camera azimuth in degrees for --shot (the viewer's own: "
                         "-60 is the home view, -90 looks at the -y side square on)")
    ap.add_argument("--elevation", type=float, default=None,
                    help="camera elevation in degrees for --shot (home: 28)")
    ap.add_argument("--distance", type=float, default=None,
                    help="camera distance for --shot as a multiple of the home distance (1.0)")
    a = ap.parse_args(argv)

    with open(a.design) as fh:
        doc = json.load(fh)
    if doc.get("format") != "floorplanner-design" or doc.get("version") not in (5, 6):
        print(f"warning: {a.design} is not a v5/v6 design document "
              f"(format={doc.get('format')!r} version={doc.get('version')!r})",
              file=sys.stderr)

    if a.list_levels:
        for L in doc.get("levels", []):
            print(f"{L['id']:<6} {L.get('name',''):<16} "
                  f"elev {L.get('elevation_in',0):>8.1f}\"  "
                  f"height {L.get('height_in',96):>6.1f}\"  {L.get('kind','')}")
        return 0

    model = build_model(doc, levels=a.level,
                        furnishings=not a.no_furnishings,
                        floors=not a.no_floors,
                        openings=not a.no_openings,
                        roofs=not (a.no_roofs or a.dollhouse),
                        ceilings=not (a.no_ceilings or a.dollhouse),
                        wall_height=a.wall_height)

    s = model.stats
    print(f"{a.design}: levels {','.join(s['levels'])} · {s['rooms']} rooms · "
          f"{s['walls']} walls · {s['openings']} openings · "
          f"{s['furnishings']} furnishings · {s['roofs']} roofs · "
          f"{s['triangles']:,} triangles")
    if model.bbox is not None:
        lo, hi = model.bbox
        print(f"  extent  {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x "
              f"{hi[2]-lo[2]:.1f} inches")
    if model.notes:
        print(f"  {len(model.notes)} item(s) needed attention:")
        for n in model.notes:
            print(f"    - {n}")
    if model.info:
        if a.verbose:
            print(f"  {len(model.info)} routine item(s):")
            for n in model.info:
                print(f"    - {n}")
        else:
            print(f"  ({len(model.info)} routine items; -v to list)")

    if a.obj:
        export_obj(model, a.obj)
        print(f"  wrote {a.obj}")
        return 0
    if a.dump:
        return 0

    from PyQt6.QtWidgets import QApplication, QMainWindow
    app = QApplication(sys.argv[:1])
    win = QMainWindow()
    win.setWindowTitle(f"FloorPlanner 3D \u2014 {a.design}")
    body = Plan3DWidget(model, edges=a.edges, xray=a.xray, flat=a.flat)
    win.setCentralWidget(body)
    win.resize(1200, 820)
    win.show()
    if a.shot:
        # a repeatable viewpoint for a shot (0252-report.md): the three camera
        # terms, each defaulting to the home view's own
        if any(v is not None for v in (a.azimuth, a.elevation, a.distance)):
            body.view.setCameraPosition(
                distance=body.view._home * (a.distance if a.distance is not None else 1.0),
                elevation=a.elevation if a.elevation is not None else 28,
                azimuth=a.azimuth if a.azimuth is not None else -60)
        for _ in range(3):
            app.processEvents()
        body.view.grabFramebuffer().save(a.shot)
        print(f"  wrote {a.shot}")
        return 0
    body.view.setFocus()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
