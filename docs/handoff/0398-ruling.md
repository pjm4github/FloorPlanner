# 0398 — ruling: an addition to 0397, on Patrick's word. A tapered and tilted furnishing part, and with it realistic plants, trees, shrubs, the hedge, a firepit and a pergola. Code builds all of it.

2026-12-01 (14:12 local), reviewer session. Patrick asked for these to be added to the previous
ruling; the mailbox is append-only, so they are filed here and read as part
of 0397's order. Read: `removal-audit-log` at `4fa7294`,
`cabinet_geometry.py`, `fp3d.build_cabinet`, `_gen_assets.py`.

## 1. What Patrick chose

Three ways to make plants look real were put to him: finer modelling with
today's parts; a new part that can taper and tilt; imported textured models.
His word, 2026-12-01: *"do the middle one for now - lets make CC do that."*

Why the first is not enough: every furnishing `Part` is a plan ring extruded
straight up between two heights (`build_cabinet` → `_box` / `_ngon_prism`),
in one flat colour. A pot, a crown or a flame can only be a stack of discs.

The look intended is pictured in `Documents\FloorPlanner\landscape-study\`
(two sheets, and `proto.py` that drew them). Mine, made outside the repo with
my own renderer — a target for the eye, not code to copy.

## 2. Stage 1 — the part (GREEN: nothing visible changes)

1. A new part type in `cabinet_geometry.py`, Qt-free, beside `Part`: a solid
   given by its own vertices and faces in the fixture frame (x, f, z). With
   helpers for the three shapes everything below needs: a **frustum** between
   two rings at two heights (taper), a **rod** between any two points (lean),
   and a **faceted clump** (a closed blob, squashed and roughened).
2. **Deterministic.** Any roughness comes from a seed fixed by the kind and its
   parameters. The same state gives the same mesh, byte for byte.
3. **Census: every existing preset, across its parameter sweep, builds the
   same meshes before and after.** Zero differences, or stop and report.
4. **Name every consumer of parts** — the 3D build, the elevation camera, the
   2D painter, PDF, DXF, the generic tests (footprint extent, `data-h`,
   one connected body) — and say what each does with the new part.
5. Colour stays one flat colour per material role. New roles as needed: three
   or four leaf greens, two conifer greens, bark, two stones, two flames.
6. **Budget, measured.** Triangles per preset: tree ≤ 2,500, potted plant
   ≤ 1,500, shrub ≤ 800, the rest ≤ 1,500. And the 3D build time of a plan
   carrying 20 trees and 20 shrubs, in ms, against the same plan without them.

## 3. The items (AMBER — Patrick's look at the 3D view is the check)

Built as 0376's and 0397 §2's are: model, preset, spec, plan symbol, generated
assets, schema keys declared, Qt-free and item tests, prices by comparison,
gallery, evidence PNGs. The catalog pin goes 129 → 133.

A palette group **Landscape** for 3.1 and 3.2. The hold on landscape kinds in
`_gen_assets.py` (the P5.2 note) is lifted for these by his word; say whether
the site demo's `tree` and `shrub` now resolve.

| | kind | parameters (default) |
|---|---|---|
| 3.1 | `tree` | `species` broadleaf / conifer; `height_in` 96…480 (240); `canopy_in` 48…360 (168) |
| 3.2 | `shrub` | `form` rounded / upright; `height_in` 18…96 (42); `width_in` 18…96 (54) |
| 3.4 | `firepit` (group Outdoor) | `shape` round / square; `width_in` 30…60 (48); `height_in` 10…20 (14); `fuel` wood / gas; `lit` on / off |
| 3.5 | `pergola` (group Outdoor) | `width_in` 72…288 (144); `depth_in` 72…240 (120); `height_in` 84…120 (96); `rafter_spacing_in` 12…24 (16); `lattice` none / back / back_and_sides; `attached` on / off |

- **3.1 tree.** Broadleaf: a tapered trunk, a few limbs, a crown of clumps in
  several greens. Conifer: a trunk and overlapping cones. The footprint is the
  canopy; the plan symbol is the canopy as an open dashed circle with the
  trunk, so what stands under it still shows.
- **3.2 shrub.** A few clumps, no trunk showing.
- **3.3 The hedge is not a new kind.** The existing `hedge` wall type keeps its
  plan drawing and its height and gets the clumped look in 3D along its run.
- **3.4 firepit.** A ring of stone blocks, ash, and logs (wood) or a burner pan
  (gas). `lit` shows flames and makes it a light, as a table lamp is one.
- **3.5 pergola.** Posts, doubled beams, rafters, purlins, a square lattice on
  the sides named. `attached` drops the back posts for a ledger. Furnishings
  may be placed under it. **It is all upright blocks and needs no new part —
  it may land with 0397 §2's grill and fan.**
- **3.6 The indoor plants and vases are rebuilt with the new part**, same
  kinds, same parameters, same footprints: `plant_floor` (plus `species`
  fig / palm / snake plant, default fig), `plant_small`,
  `table_arrangement`, `floor_vase`. A saved plan needs no migration and
  shows the new look.

Out of scope: textures, imported models, seasons, motion, shadows.

## 4. Where it sits in 0397's order

Breadcrumb → grill, fan and pergola (one branch, one look) → stage 1 part
(GREEN) → trees, shrub, hedge, firepit and the plant rebuild (one branch, one
look) → site census → paving.

Patrick's look, second branch: a tree of each species at 8 ft and 40 ft; a
shrub of each form; a hedge wall; the firepit lit and unlit, wood and gas; the
four indoor plants beside their old pictures.

## 5. One record note

`0396-report.md` was rewritten after it was filed: the sentence 0397 §1.2
quotes ("now committed on branch…") is no longer in it, and the report now
cites 0397, a later number. The substance is accepted — the branch is at
`4fa7294` and holds the work. The method is not: a filed report is corrected
in the next number, not in place.
