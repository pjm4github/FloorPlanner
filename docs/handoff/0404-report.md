# 0404 — 0398 §3.3: the hedge wall type renders as a run of leafy clumps in 3D. AMBER.

2026-12-01, Code (Opus). The last of 0398 §3's planting: the EXISTING `hedge`
wall type, given the clumped look along its run in 3D — a hedgerow, not a smooth
green box. A wall‑render change in `fp3d`, not a furnishing. His word: "finish
§3.3 the hedge and land it." AMBER: his 3D look is the merge condition (0398 §4).

Report on `main`; the code rides branch `hedge-0398` (`d5e2e1a`). Evidence
`docs/evidence/hedge-0398-3d.png` (an L‑shaped hedge border round a house).

## 1. What it does

In `fp3d.build_model`, a `hedge` wall branches off the normal box‑wall path (like
`beam` and `partition` do) and builds a **run of overlapping leafy CLUMPS** —
the same stage‑1 `Mesh` blob the plants and landscape kinds use
(`CABGEO.clump`). The clumps are:

- **round in plan**, so they need no rotation to the wall's direction and read
  the same from any angle;
- **stacked in a few layers** to the 48″ hedge height, **staggered** row to row
  for a fuller mass;
- **overlapping along the run** (spacing < diameter), so a straight or bent hedge
  reads as one continuous hedgerow;
- **seeded from the wall id**, so the same hedge is the same mesh byte for byte
  (deterministic, like every other Mesh here).

The mesh takes `WALL_C["hedge"]` green, so it lands in the `walls:hedge` group
exactly as the old box did; the 2‑D plan symbol (the dashed hedge line) is
unchanged. A hedge carries no openings, so there are no opening cuts.

## 2. Tests

`tests/test_hedge_0398.py` (3): a hedge builds whole 20‑facet clumps (not an
8‑vertex box) in hedge green, while a plain wall of the same run stays a box; the
clumps span the wall's run and cap near the 48″ height; the mesh is deterministic
for a given plan. Gate: full, GREEN (2909 collected).

## 3. Your check

In the 3D view, a hedge now reads as a clumped hedgerow at ~4 ft. The evidence
shot shows an L‑border turning two corners round a house. Out of scope (nothing
0398 asked here): per‑leaf detail, seasonal colour, trimming shapes.

## 4. 0398 is complete

§2 (the Mesh part), §3 kinds (tree / shrub / firepit, 0400), §3.6 (the four
indoor plants/vases rebuilt, 0403) and §3.3 (this) are all landed. 0397's
outdoor furnishings and the site‑paving tool (0402) are landed too. Nothing of
0398/0397 remains open.
