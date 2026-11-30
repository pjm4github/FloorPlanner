# 0393 — E1 second-cheek advisory: measure the DRAWN wall, not the guide (0390 §4). AMBER.

2026-11-30, Code (Opus). Fixes the E1 bug the reviewer named in
[`0390-ruling.md`](0390-ruling.md) §4. Branch `dormer-second-cheek-0390`. Tier
**AMBER** (0390 §4 "AMBER, small"): the reviewer's §6.2 check is f172's dialog.

## 1. The bug

The `dormer.second_cheek.{side}` advisory fired on `span − guide_pos`. With the
guide on the eaves line (`guide == span`) that is **zero whatever is drawn**, so
the advisory was silent exactly when it should fire. On Patrick's f172 (half-width
96, both guides 96, drawn L2 side walls 80.0 / 75.83 from the ridge — 16.0 / 20.17
in inside the eaves lines), the app builds a cheek on each eaves line and the
advisory said nothing.

## 2. The fix

Measure the **drawn wall**, wherever the guide sits.

- **`dormer_geometry.side_wall_across(pos, rot, p1, p2, side, span, depth)`** (new)
  — the across-distance from the ridge of a wall parallel to the ridge standing
  INSIDE the eaves line (`tol < across < span − tol`) and overlapping the dormer's
  depth; else None. Unlike `project_side_wall` it does not require the wall to sit
  on the guide.
- **`DormerItem._face_and_sides`** now builds `context["side_wall_half"]` =
  `{side: nearest-inside across | None}` (nearest inside = the largest across), by
  scanning the live walls.
- **`DormerKind.evaluate`** reads `side_wall_half`: fires when `span − half > tol`,
  names `span − half` and the curing half-width `half`. No more reference to the
  guide.

The advisory is still ADVISORY (blue, never blocks OK). No geometry change.

## 3. Tests

- `tests/test_dormer_geometry.py`:
  - `test_the_guide_on_the_eaves_line_still_notes_a_wall_drawn_inside` — the bug
    shape (guides on the eaves, walls 80.0 / 75.83 inside) now fires 16 / 20.17 in.
  - the inside-the-eaves and on-the-eaves / no-wall tests rewritten onto
    `side_wall_half`.
- **Committed-plan regression:** `docs/evidence/0372-dialog-e-b2/e1-e2-demo.json`
  is re-cut to the bug shape — the guides moved to the eaves line (96) while the
  side walls stay 75.25 from the ridge — so `test_the_committed_demo_shows_both_item_E_advisories`
  now exercises the full live path (`param_context → side_wall_half → evaluate`)
  through a committed plan where the old code was silent. It still reads E1 20.75
  in each side + E2 +6 in.

## 4. Your check (0390 §6.2)

Open f172's dialog on `wiscaway2026-11-29r1.json`: a second-cheek advisory each
side, **16 and 20.17 in** (the ruling's 16 / 20.2). Or open the demo for the same
shape headless.

## 5. Scope

`dormers.py` + `dormer_geometry.py` + `items.py` (the context) and their tests;
the demo re-cut. Still owed on the 0390 track (not here): MEET_Y derivation (§5.3),
the D91 dump + safety net (§2), D89 (§3).
