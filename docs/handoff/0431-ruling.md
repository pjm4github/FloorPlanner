# 0431 — ruling: exterior "art mode". Split into four phases — A1 the data layer (GREEN), A2 the art-mode view (AMBER), A3 patterns/glass + A4 Blender export (RED until ruled).

2026-12-08, reviewer session. **Reconstructed 2026-12-12 from the session
summary at Patrick's instruction ("reconstruct the ruling from your summary").**
The original ruling draft was parked in job tmp and lost when that scratch area
was cleared; this restores its substance and its rulings faithfully from the
recorded summary. Where a later session's report (`0433`) is authoritative on a
detail, that report wins. Reads for this: `docs/exterior-art/SURVEY.md` (the
2026-12-05 survey and proposal this ruling acts on), `design/model.py`'s `site`
and `removals` side-state, `design/validate.py`.

## 1. What Patrick asked for

Exterior design features on top of the rendered 3D view (`SURVEY.md §1`):
standard item types with colour, material and patterns (siding type,
orientation, board size); definable windows (colour, panes, border colours,
frame type, shutters, glass with glare and reflection); a colour palette and a
way to tie building features to it; interactive "art" tools, stand-alone, over
the 3D view; everything saved back to the JSON design file and used only in art
mode (normal 3D may ignore it); possibly exported to Blender for better
rendering.

## 2. The split

The survey proposes building the DATA before the tools. This ruling adopts
that and names four phases, each its own tier:

- **A1 — the palette/material DATA layer. GREEN.** The `exterior` block in the
  plan file: palettes → roles → materials, plus per-kind defaults and optional
  per-item overrides. No view, no tool, no render — only the schema, the pure
  colour/material model, the validator and the round-trip. Nothing in the app
  yet draws it; A2 is the first consumer. Gate it, PR it, report it.
- **A2 — the art-mode VIEW on the orbit camera. AMBER.** The stand-alone art
  mode over the rendered 3D view that reads A1's block and paints materials and
  colours; the first live consumer of the data. A new mode/command, a new
  draw path — branch, gate, report, stop for Patrick's eye.
- **A3 — patterns and glass. RED until ruled.** Siding patterns (type,
  orientation, board size), grilles, shutters, and glass with glare and
  reflection. Designed only after A2 is in hand.
- **A4 — Blender / glTF export. RED until ruled.** The "possibly exported to
  Blender" line, taken up only once there is material data worth exporting.

## 3. A1 — the rules

- **R1 The schema stays at version 6.** Everything A1 adds is additive and
  optional — a v5/v6 file with no `exterior` block validates and renders exactly
  as today. No bump.
- **R2 One top-level `exterior` block.** `palettes` (each a named set of
  `roles`, a role → a colour) and `materials` (each a base colour given either
  by a `base_color_role` into the active palette or a direct `base_color_ref`,
  `oneOf`), plus per-`kind` defaults. Ids are unique within their collection.
- **R3 Per-item overrides.** A wall, an opening or a roof may carry an optional
  `exterior` override naming a material. Precedence is **item → kind → default**.
  A role resolves through the **active palette**. `outdoor_side` picks the
  outward face (a null-sided wall is outdoor; a wall between two rooms has no
  outdoor side; a free-standing wall shows both).
- **R4 The model carries it, never guesses it.** The per-item `exterior` is a
  RAW field that round-trips and preserves absence; the top-level block is
  document side-state exactly like `site`/`removals` — carried beside the scene,
  emitted by `design_from_scene`, riding `snapshot()` and `design_document()`.
  `canonicalize` must preserve the block (it mutates in place).
- **R5 The validator never raises and names its target.** `exterior_errors(doc)`
  reports duplicate ids and unresolvable refs, each by its path and id.
- **R6 A colour in use is not silently deleted.** `exterior_colour_users` lets
  the UI refuse (or warn on) deleting a role/material something still names.
- **R7 Pure where it can be.** The colour space and palette (`.gpl`) handling
  are Qt-free modules; the validator stays Qt-free so the source guard passes.

## 4. Receipts (A1)

1. A hand-authored file with palettes, materials, per-kind defaults and per-item
   overrides **validates, resolves and round-trips**.
2. **A plan carrying the block walks to a byte-identical canonical scene** — A1
   has no consumer that draws the block, so round-trip is proven by
   scene-invariance rather than a pixel compare. (A pixel render-compare belongs
   to A2, the first phase that draws it.)
3. Precedence item → kind → default, and role-through-active-palette, each
   pinned by a test.
4. The validator flags a duplicate id and an unresolvable ref, by path+id, and
   never raises.
5. `git status` after a load+save of a plan with the block: clean.

## 5. Tier and Patrick's checks

A1 is **GREEN** on the gate's terms — data only, no UI, additive schema — but
it is landed via a PR so Patrick sees the schema change before it merges.
A2 is **AMBER** and stops for his eye. A3/A4 are **RED** until he rules them.
