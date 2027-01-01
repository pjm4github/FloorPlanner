"""The POST calculator (0492): a post / column furnishing in a chosen STYLE
and SIZE -- its plan symbol and the stacked segments its 3D is built from.

Pure Python, NO imports: the 3D viewer (`fp3d.py`) loads this by path, exactly
as it loads `cabinet_geometry` / `stair_geometry` / `dormer_geometry`, so the
style and size are defined ONCE and both the dialog and the model read them.

A post is a COLUMN: `fp3d` runs it from its level to the underside of the roof
over it, so the real 3D height is dynamic. `height_in` is only what it stands
at when no roof covers it. The shape is a stack of SEGMENTS, each a square
(`box`) or a regular polygon (`ngon`) over a z-range in inches from the base;
`fp3d` realises each with the item's placement.
"""

#: style key -> label, in dialog order. `square_timber` is the plain post the
#: catalog has always drawn; the rest add a base, a shaft profile and a cap.
STYLES = [
    ("square_timber", "Square timber"),
    ("newel", "Newel post"),
    ("fluted", "Fluted column"),
    ("round", "Round column"),
]
STYLE_KEYS = tuple(k for k, _l in STYLES)

MIN_SIZE_IN = 1.5
MAX_SIZE_IN = 36.0
MIN_HEIGHT_IN = 12.0
MAX_HEIGHT_IN = 240.0

STATE_DEFAULTS = {
    "style": "square_timber",
    "size_in": 6.0,          # the square side, or the shaft diameter
    "height_in": 96.0,       # stand-alone height (a roof over it wins)
}


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def normalize_state(state):
    """A complete, type-clean copy on the defaults."""
    st = dict(STATE_DEFAULTS)
    st.update(state or {})
    style = st.get("style")
    st["style"] = style if style in STYLE_KEYS else STATE_DEFAULTS["style"]
    try:
        st["size_in"] = _clamp(float(st["size_in"]), MIN_SIZE_IN, MAX_SIZE_IN)
    except (TypeError, ValueError):
        st["size_in"] = STATE_DEFAULTS["size_in"]
    try:
        st["height_in"] = _clamp(float(st["height_in"]),
                                 MIN_HEIGHT_IN, MAX_HEIGHT_IN)
    except (TypeError, ValueError):
        st["height_in"] = STATE_DEFAULTS["height_in"]
    return st


def footprint(state):
    """(width, depth) -- a square, the size either way."""
    s = normalize_state(state)["size_in"]
    return s, s


def is_round(style):
    return style in ("fluted", "round")


def profile(state, height):
    """The 3D stack for a post of total `height` (inches, base at 0). A list of
    segments `{"shape", "r", "n", "z0", "z1"}`:
      * shape "box"  -- a square, half-width `r`;
      * shape "ngon" -- a regular polygon, circumradius `r`, `n` sides.
    Centred on the origin; `fp3d` places and extrudes each. The base block and
    cap scale with the size but never eat a short post (they are clamped to a
    fraction of the height)."""
    st = normalize_state(state)
    s = st["size_in"]
    h = max(float(height), MIN_HEIGHT_IN)
    half = s / 2.0
    style = st["style"]

    if style == "square_timber":
        return [{"shape": "box", "r": half, "n": 0, "z0": 0.0, "z1": h}]

    # a base block and a cap, each a slab a little wider than the shaft
    blk = min(max(s * 0.6, 3.0), h * 0.18)        # base / cap block height
    wide = half * 1.18
    segs = []
    if style == "newel":
        cap = min(max(s * 0.5, 2.5), h * 0.14)
        segs.append({"shape": "box", "r": wide, "n": 0, "z0": 0.0, "z1": blk})
        segs.append({"shape": "box", "r": half, "n": 0,
                     "z0": blk, "z1": h - cap})
        # a wider neck band then a smaller pyramidal-ish top box
        segs.append({"shape": "box", "r": wide, "n": 0,
                     "z0": h - cap, "z1": h - cap * 0.45})
        segs.append({"shape": "box", "r": half * 0.72, "n": 0,
                     "z0": h - cap * 0.45, "z1": h})
        return segs

    # fluted / round: an octagon (fluted) or near-circle (round) shaft between a
    # square plinth and abacus (fluted) or round base and cap (round)
    n = 8 if style == "fluted" else 16
    if style == "fluted":                         # square plinth + abacus
        segs.append({"shape": "box", "r": wide, "n": 0, "z0": 0.0, "z1": blk})
        segs.append({"shape": "ngon", "r": half, "n": n,
                     "z0": blk, "z1": h - blk})
        segs.append({"shape": "box", "r": wide, "n": 0,
                     "z0": h - blk, "z1": h})
    else:                                         # round base + cap
        segs.append({"shape": "ngon", "r": wide, "n": n,
                     "z0": 0.0, "z1": blk})
        segs.append({"shape": "ngon", "r": half, "n": n,
                     "z0": blk, "z1": h - blk})
        segs.append({"shape": "ngon", "r": wide, "n": n,
                     "z0": h - blk, "z1": h})
    return segs


def plan_prims(state):
    """Plan-symbol primitives in the item frame (x across, f DOWN from the top
    edge), matching `FurnishingItem._paint_plan_symbol`. A square post keeps the
    timber section (square + diagonals); a newel adds an inner cap square; a
    round / fluted column draws its circle (and the fluted one its plinth)."""
    st = normalize_state(state)
    s = st["size_in"]
    half = s / 2.0

    def f(y):
        return y + half

    style = st["style"]
    if is_round(style):
        prims = []
        if style == "fluted":
            prims.append(("poly", "dashed",
                          [(-half, f(-half)), (half, f(-half)),
                           (half, f(half)), (-half, f(half))]))
        prims.append(("dot", 0.0, f(0.0), half * 0.94))
        prims.append(("dot", 0.0, f(0.0), max(half * 0.18, 0.4)))
        return prims
    # square timber / newel
    corners = [(-half, f(-half)), (half, f(-half)),
               (half, f(half)), (-half, f(half))]
    prims = [("poly", "solid", corners),
             ("line", -half, f(-half), half, f(half)),
             ("line", half, f(-half), -half, f(half))]
    if style == "newel":
        q = half * 0.55
        prims.append(("poly", "solid",
                      [(-q, f(-q)), (q, f(-q)), (q, f(q)), (-q, f(q))]))
    return prims
