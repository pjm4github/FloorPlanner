"""The SAUNA calculator (0493): a wooden sauna box -- its plan symbol and the
3D parts it is built from (walls lined with horizontal teak boards, a raised
backless L-bench on two abutting walls, a stone stove with a cluster of glowing
rocks, and a real door cut-out in the wall opposite the bench).

Pure Python, NO imports except `math`: the 3D viewer (`fp3d.py`) loads this BY
PATH exactly as it loads `cabinet_geometry` / `post_geometry`, so the layout is
defined ONCE and the dialog, the plan symbol and the model all read it.

Local frame, centred on the origin: x across the WIDTH (left-right), y across
the DEPTH (the FRONT wall -- the door wall -- is the low-y edge, y = -D/2), z
up from the floor. `layout(state)` derives every number; `parts_3d` turns them
into box/rock tuples; `plan_prims` draws the symbol. A box tuple is
`(x0, x1, y0, y1, z0, z1)`; a rock is `(cx, cy, cz, r)`.
"""

import math

HANDS = [("right", "Bench on the right"), ("left", "Bench on the left")]
DOOR_SIDES = [("left", "Door on the left"), ("right", "Door on the right")]
HAND_KEYS = tuple(k for k, _ in HANDS)
DOOR_KEYS = tuple(k for k, _ in DOOR_SIDES)

MIN_W_IN, MAX_W_IN = 48.0, 144.0
MIN_D_IN, MAX_D_IN = 48.0, 144.0
MIN_H_IN, MAX_H_IN = 72.0, 120.0
MIN_DOOR_IN = 18.0

WALL_T = 3.0            # the sauna's own wall thickness
BOARD_T = 0.6          # how far a teak board stands proud of the wall face
BOARD_H = 10.5         # a teak course's height (stacked up the wall)
BOARD_GAP = 0.4        # the reveal between courses
SEAT_T = 2.5           # the bench seat slab thickness
APRON_T = 1.5          # the bench apron / skirt thickness
STOVE_H = 30.0         # the stove body height
STOVE_W = 16.0         # the stove footprint (square)
MARGIN = 2.0           # clearance from a wall face

STATE_DEFAULTS = {
    "width_in": 72.0,
    "depth_in": 72.0,
    "height_in": 84.0,
    "bench_height_in": 24.0,   # a 24" backless bench (his spec)
    "bench_depth_in": 18.0,
    "door_width_in": 48.0,     # 48" door opposite the bench (his spec)
    "layout_hand": "right",    # the L-bench corner; door defaults opposite it
    "door_side": "left",
}


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def normalize_state(state):
    """A complete, type-clean copy on the defaults."""
    st = dict(STATE_DEFAULTS)
    st.update(state or {})

    def num(key, lo, hi):
        try:
            return _clamp(float(st[key]), lo, hi)
        except (TypeError, ValueError):
            return STATE_DEFAULTS[key]

    st["width_in"] = num("width_in", MIN_W_IN, MAX_W_IN)
    st["depth_in"] = num("depth_in", MIN_D_IN, MAX_D_IN)
    st["height_in"] = num("height_in", MIN_H_IN, MAX_H_IN)
    st["bench_height_in"] = num("bench_height_in", 12.0, 36.0)
    # the bench may take at most ~40% of each inner run
    bd_hi = max(MIN_DOOR_IN, min(st["width_in"], st["depth_in"]) * 0.4)
    st["bench_depth_in"] = num("bench_depth_in", 10.0, bd_hi)
    # the door fits between the corners of the front wall
    door_hi = max(MIN_DOOR_IN, st["width_in"] - 2 * WALL_T - 2 * MARGIN)
    st["door_width_in"] = num("door_width_in", MIN_DOOR_IN, door_hi)
    st["layout_hand"] = (st["layout_hand"] if st["layout_hand"] in HAND_KEYS
                         else STATE_DEFAULTS["layout_hand"])
    st["door_side"] = (st["door_side"] if st["door_side"] in DOOR_KEYS
                       else STATE_DEFAULTS["door_side"])
    return st


def footprint(state):
    st = normalize_state(state)
    return st["width_in"], st["depth_in"]


def layout(state):
    """Every derived number in the local frame, shared by the 3D build and the
    plan symbol so the two never drift. `bench_sign`/`door_sign` are +1 to the
    right (+x), -1 to the left."""
    st = normalize_state(state)
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    t = WALL_T
    xi0, xi1 = -w / 2 + t, w / 2 - t
    yi0, yi1 = -d / 2 + t, d / 2 - t          # yi0 = front (door) side inner
    bd = st["bench_depth_in"]
    bench_sign = 1.0 if st["layout_hand"] == "right" else -1.0
    door_sign = 1.0 if st["door_side"] == "right" else -1.0

    # the L-bench: a back run (full inner width) + a side run on the bench side
    # that stops short of the front so the stove corner stays clear.
    back_bench = (xi0, xi1, yi1 - bd, yi1)
    side_len = (yi1 - yi0) * 0.55
    if bench_sign > 0:
        side_bench = (xi1 - bd, xi1, yi1 - side_len, yi1)
        stove_x0, stove_x1 = xi1 - STOVE_W, xi1      # stove: front on bench side
    else:
        side_bench = (xi0, xi0 + bd, yi1 - side_len, yi1)
        stove_x0, stove_x1 = xi0, xi0 + STOVE_W
    stove = (stove_x0, stove_x1, yi0, yi0 + STOVE_W)

    # the door gap in the FRONT wall (y = -d/2), opposite the bench by default
    dw = st["door_width_in"]
    reach = w / 2 - t - MARGIN - dw / 2
    door_cx = _clamp(door_sign * reach, -reach, reach)
    door = (door_cx - dw / 2, door_cx + dw / 2)

    return {
        "w": w, "d": d, "h": h, "t": t,
        "xi0": xi0, "xi1": xi1, "yi0": yi0, "yi1": yi1,
        "bench_h": st["bench_height_in"],
        "back_bench": back_bench, "side_bench": side_bench,
        "stove": stove, "door": door, "door_cx": door_cx,
        "bench_sign": bench_sign, "door_sign": door_sign,
    }


def _courses(z_top):
    """Board course (z0, z1) pairs stacked from the floor up to `z_top`."""
    out = []
    z = 0.0
    step = BOARD_H + BOARD_GAP
    while z + BOARD_H <= z_top + 1e-6:
        out.append((z, z + BOARD_H))
        z += step
    if z < z_top - 1.0:                       # a short final board to the top
        out.append((z, z_top))
    return out


def parts_3d(state):
    """The 3D build, in the local frame. A dict of box tuples
    `(x0, x1, y0, y1, z0, z1)` and rock tuples `(cx, cy, cz, r)`:

      walls  -- the four exterior wood walls, the front split around the door
      boards -- horizontal teak courses lining the inner faces; each is
                `(box, tone)` with tone "light" or "dark" (alternating)
      bench  -- the L-bench seat slabs + their aprons
      stove  -- the stove body box
      stones -- stone lumps cladding the stove top edge
      rocks  -- the glowing rocks piled on the stove
      glow   -- (cx, cy, cz) for a warm point light, or None
    """
    g = layout(state)
    w, d, h = g["w"], g["d"], g["h"]
    xi0, xi1, yi0, yi1 = g["xi0"], g["xi1"], g["yi0"], g["yi1"]
    dx0, dx1 = g["door"]

    walls = [
        (-w / 2, w / 2, yi1, d / 2, 0.0, h),       # back wall
        (-w / 2, xi0, -d / 2, d / 2, 0.0, h),      # left wall
        (xi1, w / 2, -d / 2, d / 2, 0.0, h),       # right wall
        # front wall, split left + right of the door gap
        (xi0, dx0, -d / 2, yi0, 0.0, h),
        (dx1, xi1, -d / 2, yi0, 0.0, h),
    ]

    boards = []
    for i, (z0, z1) in enumerate(_courses(h)):
        tone = "light" if i % 2 == 0 else "dark"
        # back
        boards.append(((xi0, xi1, yi1 - BOARD_T, yi1, z0, z1), tone))
        # left / right
        boards.append(((xi0, xi0 + BOARD_T, yi0, yi1, z0, z1), tone))
        boards.append(((xi1 - BOARD_T, xi1, yi0, yi1, z0, z1), tone))
        # front, either side of the door
        boards.append(((xi0, dx0, yi0, yi0 + BOARD_T, z0, z1), tone))
        boards.append(((dx1, xi1, yi0, yi0 + BOARD_T, z0, z1), tone))

    bench = []
    bh = g["bench_h"]
    for (x0, x1, y0, y1) in (g["back_bench"], g["side_bench"]):
        bench.append((x0, x1, y0, y1, bh - SEAT_T, bh))                 # seat
        bench.append((x0, x1, y1 - APRON_T, y1, 0.0, bh - SEAT_T))      # apron
        bench.append((x0, x0 + APRON_T, y0, y1, 0.0, bh - SEAT_T))      # leg

    sx0, sx1, sy0, sy1 = g["stove"]
    stove = [(sx0, sx1, sy0, sy1, 0.0, STOVE_H)]
    scx, scy = (sx0 + sx1) / 2, (sy0 + sy1) / 2

    # stones round the stove's top rim, then glowing rocks heaped on top
    stones, rocks = [], []
    rim = STOVE_W / 2 - 1.5
    for k in range(8):
        a = 2 * math.pi * k / 8
        stones.append((scx + rim * math.cos(a), scy + rim * math.sin(a),
                       STOVE_H + 1.0, 2.0))
    heap = [(0.0, 0.0), (-3.0, 1.5), (3.0, -1.0), (0.5, -3.0), (-1.5, -2.0)]
    for j, (ox, oy) in enumerate(heap):
        rocks.append((scx + ox, scy + oy, STOVE_H + 2.0 + (j % 2) * 1.2, 2.4))

    return {
        "walls": walls, "boards": boards, "bench": bench,
        "stove": stove, "stones": stones, "rocks": rocks,
        "glow": (scx, scy, STOVE_H + 6.0),
    }


def plan_prims(state):
    """Plan-symbol primitives in the item frame (x across, f DOWN from the top
    edge; `f = y + D/2`), matching `FurnishingItem._paint_plan_symbol`. Shows
    the box outline with the DOOR left as a plain OPENING (a gap in the front
    edge -- no leaf or swing, the sauna is assumed enclosed by the room walls),
    the L-bench (solid), and the stove with its rocks (dots)."""
    g = layout(state)
    w, d = g["w"], g["d"]
    dx0, dx1 = g["door"]

    def f(y):
        return y + d / 2

    hw = w / 2
    # outline: back + two sides solid; the front edge broken at the door gap
    prims = [
        ("line", -hw, f(d / 2), hw, f(d / 2)),        # back edge
        ("line", -hw, f(-d / 2), -hw, f(d / 2)),      # left edge
        ("line", hw, f(-d / 2), hw, f(d / 2)),        # right edge
        ("line", -hw, f(-d / 2), dx0, f(-d / 2)),     # front, left of door
        ("line", dx1, f(-d / 2), hw, f(-d / 2)),      # front, right of door
    ]

    # the L-bench, solid
    for (x0, x1, y0, y1) in (g["back_bench"], g["side_bench"]):
        prims.append(("poly", "solid",
                      [(x0, f(y0)), (x1, f(y0)), (x1, f(y1)), (x0, f(y1))]))

    # the stove + its rocks
    sx0, sx1, sy0, sy1 = g["stove"]
    prims.append(("poly", "solid",
                  [(sx0, f(sy0)), (sx1, f(sy0)), (sx1, f(sy1)), (sx0, f(sy1))]))
    scx, scy = (sx0 + sx1) / 2, (sy0 + sy1) / 2
    prims.append(("dot", scx, f(scy), STOVE_W * 0.32))
    prims.append(("dot", scx, f(scy), STOVE_W * 0.14))
    return prims
