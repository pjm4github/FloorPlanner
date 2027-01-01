# 0493 — the SAUNA rebuilt as a parametric furnishing: wooden box + horizontal teak boards, a raised backless L-bench, a stone stove with glowing rocks, a door cut as a plain wall OPENING, left/right layout + door-side swaps. LANDED on `main` (his word "run the full gate then land it … delete all the remote and local branches").

2026-12-31, Code (Opus 4.8). The fifth furnishing change Patrick raised (0492
deferred it): *"The Sauna should render itself like a wooden box with large
horizontal wooden slats on the inside; the bench should be raised above the
floor on the 2 walls that it abutts; the heater/rock stove should look more
like a stove with stones and a glowing set of rocks inside. The room should
have a cutout where the door would be … allow the left/right swap of the
layout and the … door opening."* Refined by him: *"The slats are just wooden
boards (as a texture) horizontal teak pattern. L shaped bench is just a 24
inch high wooden backless bench — default door is 48 inches opposite the
bench."* And, after his check of the build: the plan view mirrored the 3D
(fixed), and *"the literal 'door' … is not needed … remove the … swinging
door and just make the door an 'opening'."*

Landed on `main` on his word; branches `furnishing-fixes` (0492) and
`sauna-fixture` (0493) deleted after the push.

## What it is

`sauna` was a catalog SVG extruded as a plain `enclosure` box. It is now a
**parametric** furnishing (the same machinery as `tub` / `shower` / `dormer` /
`post`): double-click opens a Properties dialog; double-clicking a saved sauna
still loads (the catalog spec / price / SVG icon are kept).

- **`floorplanner/parametric/sauna_geometry.py`** (new, pure — `math` only).
  `layout(state)` places everything in the item frame (front/door wall at
  `y = -D/2`); `STATE_DEFAULTS` W×D×H 72×72×84, bench 24" high × 18" deep,
  door 48". `normalize_state` clamps each field (door width to the inner
  span, bench depth to 40 % of the room). `parts_3d(state)` returns the 3D
  parts — 5 wall boxes (the front split around the door opening), the inner
  **teak board courses** (alternating light/dark boxes on the inner faces),
  the **backless L-bench** (seat + apron + leg per run, on the back wall and
  one side wall), the **stone stove**, 8 rim **stones** and 5 heap **rocks**,
  and the `glow` point. `plan_prims(state)` draws the box with the door as a
  plain **opening** (the front edge broken at the gap — no leaf, no swing),
  the L-bench (solid), the stove + its rocks (dots).
- **`floorplanner/parametric/sauna.py`** (new) — `SaunaKind(ParametricKind)`,
  `kind="sauna"`, 8 specs (W/D/H, bench height + depth, door width, and the
  two ENUM swaps `layout_hand` and `door_side`), delegating to the calculator;
  `SAUNA = register(SaunaKind())`.
- **`floorplanner/parametric/__init__.py`** — imports `sauna`, `sauna_geometry`.
- **`floorplanner/viewer/fp3d.py`** — `build_sauna(state, place, z0)` maps the
  parts to meshes via `_SAUNA_MATS` (walls plain wood; boards `wood#c89a6b` /
  `wood#8a5a2b`; bench `wood#b07d4a`; stove `metal#3a3a3e`; stones `stone`;
  rocks `lamp#ff6a2a`, a warm ember tint) and returns a warm **point light**
  at the rocks for `Model.lights`. A `sauna` branch in the furnishing loop
  builds it, adds the light with an id, and books it in its own
  `sauna_kinds` stats bucket. No material-manifest change — the `base#rrggbb`
  tint suffix `_colour` already supports carries the teak/ember tones.

## The plan↔3D mirror fix (his check #1)

His first look showed the **plan drawn as an exact mirror of the 3D**. Root
cause: a furnishing's 3D local y is the NEGATION of its plan-symbol `f` (the
plan symbol is drawn y-DOWN, the world is y-UP — the flip `build_prism` /
`build_cabinet` bake in as `depth/2 - f`). `build_sauna` placed its boxes at
`+y` directly, so the 3D came out mirrored in depth. Fixed by negating the
local y in `build_sauna` (walls, boards, bench, stove, stones, rocks, and the
glow light). The plan symbol (standard convention, like the post/cabinet
plans) is unchanged; the 3D now matches it. Verified by overlaying the plan
prims on the actual `build_sauna` footprint (they coincide).

## The door as a plain opening (his check #2)

The sauna is assumed enclosed by the room walls, so the plan no longer draws a
door leaf or a swing arc — just the **gap in the front wall**. Removed the
hinge/leaf/arc block from `plan_prims`; the front edge stays broken at the
door width. The 3D already cut the door as a wall opening, unchanged.

## Defaults I chose (flagged for your call)

- Bench on the **right**, door on the **left** (opposite the bench), 48" door,
  24" bench, 18" bench depth. All editable; the two swaps mirror bench+stove
  and the opening independently.

## Tests and verification

`python -m ruff check .` clean. New: **`tests/test_sauna_parametric.py`** (8
tests — registration/specs, footprint + normalize clamps, the plan opening
breaks the front wall with NO swing, the door defaults opposite the bench, the
two swaps mirror, the parts cover box/bench/stove/glow, and a `viewer`-marked
3D build asserting the teak/ember meshes + the warm light). Two
`tests/test_viewer_model.py` tests that had used `sauna` as their SVG-extrude
example were re-pointed (the enclosure furnishings are all parametric now):
`test_every_catalog_symbol_either_extrudes_or_is_reported` gains a
`sauna_kinds` partition bucket, and the "unannotated nested shape is DROPPED"
invariant moved to `swim_spa` (a non-parametric VESSEL). Full
`python tools/gate.py` GREEN — **3447 passed** (Gate-OFF and Gate-ON each),
7 deselected (the perf lane), collected 3454, ruff clean, snapshot current.

Evidence renders sent to Patrick this session: the 3D top-down + iso, and the
plan-on-3D-footprint overlay (blue plan on red footprint) before and after the
opening change.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzZW9GTtaBdmfBJXC32
