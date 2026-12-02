# 0408 — PDF stairs: a break line, and the top section only on the floor above. MERGED.

2026-12-02, Code (Opus). A follow-up to 0407, on his word: "add the break line
across the run. The stairs on the second level don't need to be the full length,
just the top section and down to the break level."

Report on `main`; the code rides branch `stairs-break-0408` (`1fd6e4b`), merged
locally. PDF-only, as 0407.

## 1. The break line

The first flight rises along +y from the origin, so one y value on it is where
the plan **cutting plane** (`_STAIR_CUT_IN`, 4'-0" above the lower floor) crosses
the run: `yb = CUT_IN * tread_depth / riser_height`, clamped to the middle
40–75 % of the flight so it always reads. The break is drawn there as **two
parallel diagonals** across the flight width (`_stair_break_y`), on both the
lower sheet and the floor-above view.

## 2. The floor above is just the top section

Before, the upper-level view dashed the whole run. Now it shows only the part
above the break — the top section a descent from the upper floor actually shows.
The plan primitives are clipped to `y >= yb` before drawing: `_clip_rect_y`
trims each flight/landing rect to its part above the break (drops one wholly
below), the tread lines below the break are dropped, and `_clip_line_y` keeps the
top of the travel polyline with the crossing point inserted — so the DOWN arrow
runs from the top down to the break. The stairwell cutout and the break line
still draw. The lower sheet is unchanged but for the added break line.

(For an L/U stair the break is on the first — lower — flight, so the floor-above
view keeps the whole upper flight and landing plus the top of the first flight,
which is the right "top section".)

## 3. Tests

Extended `tests/test_stairs_pdf_0407.py` (now 13): `_stair_break_y` lands inside
the first flight; `_clip_rect_y` keeps the part above the break and drops a rect
wholly below; `_clip_line_y` keeps the top with the crossing inserted; and a
straight stair's upper view draws fewer lines than its own full run (the top
section, not the whole thing). The 0407 behaviours still hold. Gate: full, GREEN.

## 4. His check

Same as 0407 — export a two-storey plan: the break line should sit across the
run on both sheets, and the upper sheet should show only the top of the stair
down to the break, over the dashed stairwell. If the break wants to sit higher or
lower, it's one constant (`_STAIR_CUT_IN`) or the clamp.
