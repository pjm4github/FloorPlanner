# 0409 — the PDF export fuses walls at their junctions. MERGED.

2026-12-02, Code (Opus). His before/after: in the PDF a T / L / cross joint
showed the inner wall-rectangle edges as **seams**; he wants the walls "fused"
like the on-screen plan. Report on `main`; the code rides branch
`wall-fusion-0409` (`6232ead`), merged locally.

## 1. How the editor fuses, and the problem

On the canvas each wall's body (`_solid`) is a rectangle **extended half a
thickness into any joined end** (so a corner fills solid), and the dark outline
is stroked over `bbox − union(neighbour bodies)` (`_compute_wall_junctions`) — so
a joint reads as one piece. The PDF instead drew each wall as its OWN stroked
rectangle: the fill overlapped fine, but every rectangle's four edges were
stroked, leaving the inner junction edges as seams.

## 2. The fix — same result, pure geometry

The export can use neither Qt nor a polygon library (shapely isn't installed, and
nothing in `export/` imports `floorplanner`). So `draw_walls` now:

1. **Fills** each wall body (its joined ends extended by `t/2`, openings cut) with
   **no stroke** → one continuous poché, no fill seams. "Joined" = the end meets
   another solid wall's body (`_end_joined`, a point-to-segment test), matching
   the editor's `_joined_at`.
2. **Strokes** each body's outline **minus the parts inside another wall body**.
   For every outline edge, `_seg_in_convex` (Cyrus–Beck against each neighbour
   rectangle's inward half-planes) returns the sub-interval that lies strictly
   inside that neighbour; `_subtract_unit` removes the union of those intervals
   from the edge, and only the surviving pieces are stroked. Being an interval
   **union** it is correct where 3+ walls meet — unlike an even-odd/non-zero
   winding clip, which miscounts overlaps. A small `eps` keeps an edge merely
   resting on a neighbour's boundary (flush/collinear walls) from being erased.

Concept walls stay a faint dashed outline (not fused); partitions stay unprinted;
openings draw exactly as before. Only the solid poché changed.

## 3. Tests

`tests/test_wall_fusion_0409.py` (10): the helpers — `_seg_in_convex` (interior
interval, outside → None, a boundary segment not counted inside, either winding),
`_subtract_unit`, `_dist_pt_seg` — and the invariant that no stroked segment's
midpoint lands strictly inside a wall body (**zero seams**) on an L corner, a T
junction, and a closed box, while a lone wall still strokes all four edges.
Smoke: a real multi-floor design plan (`farmplaceBIGmultifloor`) renders to PDF
clean. Gate: full, GREEN.

## 4. His check

Export a plan and look at the wall joints — T / L / cross should read as one
solid piece with no inner seams, like the canvas. If a particular joint still
shows a line, send it; the `eps` in `_seg_in_convex` (how strict "inside" is) or
the half-thickness extension are the two knobs.
