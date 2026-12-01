# 0400 — Landscape kinds: tree, shrub, firepit. AMBER.

2026-12-01, Code (Opus). Builds 0398 §3's planting KINDS on the stage-1 Mesh
part (0398 §2, landed `19e285d`). AMBER: Patrick's look at the 3D view is the
merge condition (0397 §4 / 0398 §4).

Report + plan on `main`; the code rides branch `landscape-kinds-0398` (`37b4297`).
Evidence: `docs/evidence/landscape-kinds-3d.png`.

## 1. What landed

Three parametric **fixture** kinds — the FIRST to use the stage-1 `Mesh` part
(`frustum`/`rod`/`clump`). A new **Landscape** palette group (tree, shrub, and
the existing indoor plants); the firepit joins **Outdoor**. Catalog **130 → 133**;
new material roles — leaf greens, conifer greens, bark, two stones, ash.

- **`tree`** (Outdoor render group; Landscape palette). Broadleaf: a tapered
  trunk (`frustum`), a few leaning limbs (`rod`), a crown of clumps (`clump`) in
  several greens. Conifer: a short trunk and a stack of overlapping cones. The
  footprint is the canopy (`canopy_in` square); the plan symbol is the canopy as
  an open dashed circle with the trunk, so what stands under it shows. 96–480 in
  tall, 48–360 in canopy.
- **`shrub`**. A mound of clumps, no trunk; `shrub_form` rounded or upright.
  18–96 in each way.
- **`firepit`** (Outdoor). A ring of stone blocks, ash, and logs (`rod`, wood)
  or a burner pan (gas); `lit` adds flame clumps and makes it a **light** (a
  `light_source` branch, exactly as a lit ceiling fan is one). Round or square,
  30–60 in.

## 2. The two things worth knowing

1. **Exact footprints from organic parts.** A crown of clumps never bounds a
   clean square, so each kind pins its footprint with a ground/canopy ring whose
   vertex count is divisible by 4 — a vertex then lands on each axis, so the
   x-extent is exactly the footprint and the near edge is `f = 0`, and the kind
   stands on the floor (`z = 0`). The clumps are kept inside that ring.
2. **Winding under the plan flip.** `build_cabinet` maps a part's `f` to `d/2 - f`
   — a reflection, which reverses triangle winding. `Part` prisms are wound for
   the post-flip world; a `Mesh` is wound outward in its own frame, so
   `build_cabinet` now reverses a Mesh's triangles. Pinned by
   `test_cabinet_viewer`'s outward-winding check.

Triangle budgets held: tree ≤ 2,500, shrub ≤ 800, firepit ≤ 1,500. The new
materials are mirrored into the generator's catalog
(`test_every_cabinet_material_is_in_the_catalog`).

## 3. Your 3D check (the merge condition)

0398 §4: a tree of each species at 8 ft and 40 ft; a shrub of each form; the
firepit lit and unlit, wood and gas. The evidence PNG shows a broadleaf and a
conifer tree, two shrubs, and a wood/gas firepit pair. The conifer and shrubs
read well; the broadleaf's canopy reads a touch disc-like under the flat
evidence lighting (the canopy disc behind the leaf clumps) — a candidate tweak
if you want it softer. In a lit plan the greens are brighter than the shot.

## 4. What remains of 0398 §3

The planting KINDS are done. Two §3 items **enhance existing items** and are not
new kinds, left for a follow-up:

- **§3.6** — rebuild the four indoor plants/vases (`plant_floor` with a new
  `species`, `plant_small`, `table_arrangement`, `floor_vase`) with the Mesh
  part, same kinds and footprints, new look, no migration.
- **§3.3** — give the existing `hedge` wall type the clumped look along its run
  in 3D (a wall-render change, not a furnishing).

Census: `test_only_the_landscape_kinds_emit_a_mesh` confirms every other kind
still builds from `Part`s, unchanged. Tests: `tests/test_landscape_0398.py`;
492 furnishings tests pass, gate GREEN.
