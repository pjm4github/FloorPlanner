# 0492 — furnishing fixes: corner-base cabinet plan, a parametric post, gate opening-types, fence/railing 3D. Four independent slices, ONE branch `furnishing-fixes`. AMBER — awaiting Patrick's check before any `main` merge.

2026-12-31, Code (Opus 4.8). Four furnishing fixes Patrick asked for in one
message. On branch `furnishing-fixes` off `main` `5e6ed9f`. **This report and
the snapshot re-cut land on `main` first (mailbox rule); the code is the one
commit on `furnishing-fixes`.** Gate GREEN (full). AMBER: Patrick runs the app
from the branch and checks before the merge.

> **Numbering note.** The mailbox report *files* lapsed at `0433` while the
> narrative number (in commit subjects + the snapshot) ran ahead to `0491`
> (`6f64318`). This report continues the narrative — `0492` — so the file
> number and the commit subject agree; there is no `0434`–`0491` file gap to
> chase.

## (a) Corner BASE cabinet — proper plan footprint + door

`corner_base` had **no** `plan_symbol` branch, so the plan drew the catalog SVG
stretched to the bounding box (wrong footprint, no door) — you couldn't align
it to neighbouring base units or rotate it to the wall. The 3D (`_corner`) and
`footprint()` already handled all three corner forms; only a plan symbol was
missing.

- **`floorplanner/parametric/cabinet_geometry.py`** — new `corner_base_plan(st)`
  (the twin of `corner_wall_plan`, but a **SOLID** outline since the unit is
  floor-standing): draws the blind / diagonal / L-shape outline + door leaf(s) +
  knob(s), honouring `hand` (left/right mirror). `CORNER_LEG=24"`,
  `leg=min(CORNER_LEG, w-6)`; rings are 4 pts (blind), 5 (diagonal), 6 (L).
- **`floorplanner/parametric/cabinets.py`** — `CabinetKind.plan_symbol` gains the
  `corner_base` branch returning `{"prims": cg.corner_base_plan(st)}`.
- So **the footprint drawn == the footprint occupied** → it aligns to its
  neighbours and rotates to the wall correctly.

## (b) Post — dialog with size + style

`post` is now a **parametric** furnishing (like tub / shower / dormer), so
double-click opens a Properties dialog; the catalog spec / price / SVG are kept
so existing saved posts still load and the rise-to-roof behaviour survives.

- **`floorplanner/parametric/post_geometry.py`** (new, pure — no imports) —
  `STYLES` = square timber / newel post / fluted column / round column;
  `normalize_state` (clamps size 1.5–36", height 12–240"), `footprint` (square),
  `profile(state, height)` (stacked segments: box for square/newel tiers,
  n-gon for fluted/round), `plan_prims(state)` (per-style plan symbol).
- **`floorplanner/parametric/posts.py`** (new) — `PostKind(ParametricKind)`,
  `kind="post"`, specs `[style ENUM, size_in, height_in]`, delegating
  normalize / evaluate / footprint / plan_symbol to `post_geometry`;
  `POST = register(PostKind())`.
- **`floorplanner/parametric/__init__.py`** — imports `post_geometry`, `posts`.
- **`floorplanner/viewer/fp3d.py`** — `build_post(state, place, w, height, z0)`
  builds the styled profile (`_box` for square tiers, `_extrude` of an n-gon
  ring for round/fluted tiers; plain-box fallback if the geometry module is
  absent). The furnishing loop's `post` branch still rises to the roof
  underside when a `column`-form roof is over it, else uses the state height.

## (c) Gate — selectable opening types

A gate is still **derived** from a landscape (fence/railing) wall — that rule
is unchanged. The opening now carries a chosen TYPE, painted by reusing the
door machinery (no new serialized field):

- **`floorplanner/config.py`** — `GATE_TYPES` (single / double / opening),
  `GATE_TO_DOOR` (single→`LH`, double→`FRENCH`, opening→`DOORWAY`),
  `gate_type_of(door_type)` (the inverse); all added to `__all__`.
- **`floorplanner/dialogs.py`** — `OpeningPropertiesDialog` shows a gate-type
  combo **only** when `kind=="gate"`, seeded from the current `door_type`;
  `gate_door_type()` returns the chosen door type (or `None` when unchanged, so
  a single gate keeps its swing hand).
- **`floorplanner/walls.py`** — `_prompt_size` applies the chosen type;
  `contextMenuEvent` grows a "Gate" submenu from `GATE_TYPES` ("Flip swing
  side" hidden when the type is "opening"). Single = one swung leaf, double =
  two meeting leaves, opening = a plain gap in the fence line.

## (d) Fence & railing 3D — look like a fence/railing

Fence and railing built as a solid slab (only `hedge` was special). They now
build real structure, seeded-deterministic like the hedge, in the existing
per-type colours, honouring gate openings as gaps:

- **`floorplanner/viewer/fp3d.py`** — `_free_segments(length, gaps)` (the
  complement intervals) and `_fence_mesh(...)` (posts at segment boundaries and
  ~every 72", top + bottom rails broken across the gaps, **pickets** for a
  fence / **balusters** for a railing). The wall loop resolves gate openings to
  gaps and calls it for `wtype in ("fence","railing")`. Posts stand **flush**
  with the wall-type height (`post_h = height`) so a balcony railing still caps
  at `WALL_H["railing"]` (DORMER_CONTROL_SPEC §8.3; caught by
  `test_viewer_dormer.py::test_a_balcony_railing_stands_at_railing_height`).

## Defaults I chose (flagged for your call)

- **(b) post styles:** square timber, newel post, fluted column, round column.
- **(c) default / new gate:** a **single** gate (keeps the swing it already had).

Both are one-line changes if you want them different.

## Tests and verification

`python -m ruff check .` clean. New: `tests/test_post_parametric.py`,
`tests/test_fence_railing_3d.py`; added cases in `tests/test_cabinet_geometry.py`
(`test_the_corner_base_plan_symbol_matches_the_footprint`, parametrized over the
three corner forms) and `tests/test_openings.py`
(`test_a_gate_opens_single_double_or_opening`). Full `python tools/gate.py`
GREEN — **3439 passed** (Gate-OFF and Gate-ON each), 7 deselected (the perf
lane), collected 3446, vacuous 0, ruff clean. (My code added 24 tests; the only
red in the first run was `test_status_index.py`, until the pair table was
regenerated for this report — the expected mailbox step.)

Evidence renders sent to Patrick earlier this session: `demo_3d.png` (fence
with a double-gate gap + a railing with balusters), `posts_3d.png` (the four
post styles), `corner_base_left.png` (the three corner-base plan symbols with
doors), `gate_types.png` (single / double / opening gates in a fence).

## Not in this phase

A fifth furnishing change Patrick raised mid-session — the SAUNA (wooden-slat
box, raised corner bench, glowing-rock stove, a door cutout + plan door swing,
and left/right layout + door-side swaps) — is a separate slice, planned for his
review, not built here.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzZW9GTtaBdmfBJXC32
