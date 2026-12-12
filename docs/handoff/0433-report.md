# 0433 — exterior art A1: the palette/material data layer. The plan file can carry an `exterior` block (palettes → roles → materials, per-kind defaults, per-item overrides); nothing draws it yet. AMBER — landing via a PR from branch `exterior-a1`.

2026-12-08, Code (Opus); report reconstructed and filed 2026-12-12. Builds
ruling [`0431`](0431-ruling.md) phase A1. On branch `exterior-a1` off `main`
`81a4e98`. Gate GREEN. **This report and `0431-ruling.md` land on `main` first
(mailbox rule); the code follows in the PR from `exterior-a1`.** Patrick's word
2026-12-12: "Land A1 as-is now."

## What A1 does

The design document can now carry exterior "art mode" DATA — a palette of
colour roles, materials that bind to a role or a direct colour, per-kind
defaults, and optional per-item overrides on walls, openings and roofs. **No
part of the app draws any of this yet** — A2 (the art-mode view, AMBER, next)
is the first consumer. A1 is schema + a pure colour/material model + the
validator + the round-trip, nothing more. A plan with no `exterior` block
validates and renders exactly as before (schema stays at **version 6**; every
addition is additive and optional).

## Files

- **`floorplanner/design/design-schema.v6.json`** — a top-level `exterior`
  block (`palettes` → `roles` → colours; `materials` as
  `oneOf base_color_role | base_color_ref`; per-`kind` defaults) and an optional
  `exterior` override on wall / opening / roof. All additive; version unchanged.
- **`floorplanner/exterior/color_space.py`** (new, Qt-free) — colour parsing /
  conversion. Sonnet, with `gpl.py`, under 24 tests.
- **`floorplanner/exterior/gpl.py`** (new, Qt-free) — GIMP `.gpl` palette read.
- **`floorplanner/exterior/resolve.py`** (new, Qt-free) — resolution: precedence
  **item → kind → default**; a role resolves through the **active palette**;
  `outdoor_side` picks the outward face (null-sided wall = outdoor; a wall
  between two rooms has no outdoor side; a free-standing wall = both).
- **`floorplanner/design/validate.py`** — `exterior_errors(doc)` (duplicate ids
  + unresolvable refs, each named by path+id, **never raises**) and
  `exterior_colour_users(ext, id)` (so a delete can be refused; R6). Kept Qt-free
  — the source guard still passes.
- **`floorplanner/design/model.py`** — `exterior` is a RAW field on
  Wall / Opening / Roof / Design that round-trips and preserves absence.
- **`floorplanner/mainwindow.py`**, **`floorplanner/planio.py`** — the top-level
  block is carried as `win._exterior` document side-state, exactly the
  `site` / `removals` pattern: wired at `__init__`, `_restore_state` (undo), both
  load paths, and the new / legacy resets.
- **`floorplanner/design/bridge.py`** — `design_from_scene` emits the block
  (deepcopy, omitted when empty); it rides `snapshot()` and `design_document()`.
- **`tests/fixtures/exterior/farmhouse.exterior.json`**,
  **`farmhouse_exterior.gpl`** — a hand-authored plan with palettes, materials,
  per-kind defaults and per-item overrides, plus a `.gpl`.
- **`tests/test_exterior_{color,gpl,data,roundtrip}.py`** — 51 tests.

## Receipts (0431 §4)

1. **Hand-authored file validates, resolves, round-trips** —
   `test_exterior_data` / `test_exterior_roundtrip` on `farmhouse.exterior.json`.
2. **Scene-invariance stands in for the pixel compare** — A1 has no consumer
   that draws the block, so round-trip is proven by a plan carrying the block
   walking to the **byte-identical canonical scene**. The pixel render-compare
   is **scoped to A2**, the first phase that draws it (judgment call below).
3. **Precedence + role-through-active-palette** — `test_exterior_data` pins
   item → kind → default and role resolution through the active palette.
4. **Validator** — a duplicate id and an unresolvable ref are each flagged by
   path+id, and `exterior_errors` never raises.
5. **Clean `git status`** after load+save of a plan with the block.

## The judgment call, ruled

A1 supports item-level overrides at the schema / model / validator / resolver
layers — a hand-authored file **validates, resolves and round-trips** at the
model layer. The **live** leg (a `WallItem` carrying its override through the
identity-critical `design_from_scene` walk) and receipt 2's **pixel
render-compare** were scoped to A2, since A1 has no consumer that draws the
block. **Patrick ruled 2026-12-12: "Land A1 as-is now"** — the live-scene leg
and the pixel compare stay with A2. Flagged here so A2 picks them up.

## Tests and verification

`python -m ruff check .` clean. The four exterior suites → **51 passed**. A
regression sweep (bridge / model / undo ×3 / site / removals / verify) → **172
passed**. Full `python tools/gate.py` GREEN.

## Traps found

- `new_plan()` calls `_confirm_discard_changes` → a modal that HANGS headless
  after a dirtying load; in tests clear the scheme via a schemeless `load_data`
  instead.
- The three `wiscaway*` fixtures that fail v6 validation fail on a
  **pre-existing** dormer `bound_to` requirement, not on anything A1 changed.

## Not in this phase

A2 (the art-mode view on the orbit camera, AMBER — the first consumer, which
also carries the item-override live leg and the pixel compare), A3 (siding
patterns, grilles, shutters, glass reflection) and A4 (Blender / glTF export)
stay as 0431 sets them (A2 AMBER next; A3/A4 RED until ruled).

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYHoaxwNqyD3uboAXY
