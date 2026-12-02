# 0403 — 0398 §3.6: the four indoor plants/vases rebuilt on the Mesh part; plant_floor gains a species. AMBER.

2026-12-01, Code (Opus). Finishes 0398 §3's planting: the four EXISTING indoor
plant/vase kinds, rebuilt on the stage-1 `Mesh` part (0398 §2) the landscape
kinds already use — same footprints, a new faceted look, no migration. His word:
"finish §3.6 and land it." AMBER: his 3D look is the merge condition (0398 §4),
and he saw the evidence render before landing.

Report on `main`; the code rode branch `plant-rebuild-0398` (`639b66b`, rebased
onto current `main` after the landscape kinds + paving landed). Evidence
`docs/evidence/plant-rebuild-3d.png` (all six: fig / palm / snake floor plants,
the small plant, the table arrangement, the floor vase).

## 1. What it does

`plant_floor`, `plant_small`, `table_arrangement` and `floor_vase` now emit a
`Mesh` (frustum / rod / clump) instead of plain `Part` boxes — a potted, leafy
form in place of the old block. **Footprints and heights are unchanged** (the
census test pins each kind's extent exactly), so nothing in a saved plan moves;
only the 3D look changes.

- **`plant_floor` gains a `species`** — **fig** (a trunk and a clumped crown),
  **palm** (radiating fronds), **snake** (upright splayed blades, no trunk).
  `PLANT_SPECIES` = fig / palm / snake; a **Plant** dropdown and summary row in
  the properties dialog (`cabinets.py`).
- **Deterministic** — a plant's clumps are seeded from its state
  (`_plant_seed`), so the same state is the same mesh byte for byte.

## 2. The merge with the landscape kinds

§3.6 was built before the landscape kinds (tree/shrub/firepit) landed, and both
introduce a `species` parameter. Rebased onto the merged `main`, the two reconcile
to **one `species` enum, the union**: `PLANT_SPECIES + ("broadleaf", "conifer")`,
with one default; the schema's `species` enum lists all five. **Schema stays at
version 6** — `species` is an additive property, no bump. The gate caught the
raw auto-merge leaving a duplicate `"species"` key (plants collapsed to the
invalid `broadleaf`); the union is the fix, which the §3.6 code's own comment had
anticipated.

`tests/test_mesh_part_0398.py`'s census is now one test over the UNION set
(`test_only_the_mesh_kinds_emit_a_mesh`): the landscape kinds AND the four
rebuilt plants emit a Mesh; every other preset is still plain `Part`s — so the
furnishings tests remain the before/after check for the unchanged kinds.

## 3. Tests

`tests/test_plant_rebuild_0398.py`: each plant carries a Mesh; the footprint is
unchanged (exactly the width); a wall-mounted plant keeps its clumps after the
lift; the three floor species differ (only the trunked ones carry a log); the
mesh is deterministic per state; `species` is a clean fig/palm/snake enum that
round-trips. Plus the updated `test_furnishings_0376` and the unioned mesh census.
Gate: full, GREEN (2906 collected, 2899 passed; ruff clean).

## 4. What remains of 0398

**§3.3** — give the existing `hedge` wall type the clumped look along its run in
3D (a wall-render change in `fp3d`, not a furnishing). Then 0397 §3's site-paving
is already LANDED (0402); 0398 planting is complete bar §3.3.
