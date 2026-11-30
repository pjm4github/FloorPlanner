# The pyramid-roof furnishing — reference

**Status:** BUILT and landed on `main` (0367 stages 1–4, merge `ab8aad8`,
2026-11-25). This page documents the implemented feature; it is the "full
description" the schema's `$defs/pyramid_roof_state` points at. Ordered by
[`../handoff/0367-ruling.md`](../handoff/0367-ruling.md); the stage reports are
[`0369`](../handoff/0369-report.md)–[`0373`](../handoff/0373-report.md) and the
arc in the same stack.

## 1. What it is

A **pyramid roof** over a **regular polygon**, dropped on a ceiling to roof a
bump-out — a bay, a gazebo, a turret. It is a **furnishing** (catalog group
*Framing*, "Pyramid Roof"), dragged onto the plan like a stair, not a roof
drawn with the ridge tool. It owns no wall and stores no host; it welds into the
surrounding roof by height alone.

Why a furnishing and not a roof form: a roof form is a ridge between two eaves;
a pyramid is a single apex over N faces, with no ridge and no two-eaves frame.
Forcing it into `RoofItem` was measured as the larger change (0367 §1).

## 2. Placement, position, rotation

- Drag "Pyramid Roof" from the Inventory catalog onto a room. Its `pos` is the
  **centre** — the apex in plan. Its `rotation` turns it; at rotation 0 one
  face's outward normal points up the screen.
- One drag **radius knob** sets the inradius, snapping to the grid unless
  **Shift** is held (`PyramidRadiusGrip`).
- Double-click opens the generic parameter dialog (§4).
- Heights are measured above the furnishing's **own level**.

## 3. The room it sits on (R3)

- `eaves_bind = room_top` (default) keeps the eaves at the room's
  `ceiling_height_in`; `manual` sets `eaves_h_in` by hand.
- With no room under it the eaves cannot follow a ceiling — they read as manual
  and the dialog warns (`pyramid.no_room`).

## 4. The dialog (`PyramidRoofKind`, title "Pyramid Roof Properties")

| Field | Key | Notes |
|---|---|---|
| Sides / sections | `sides` | 3–12. At a 360° arc, the polygon's side count; below 360°, the number of facets filling the arc. |
| Arc | `arc_deg` | 15–360°. 360 = whole gazebo; below it the facets fan symmetrically about up and the rest is an open pie wedge (no cut face, no gable wall). Each section spans `arc_deg / sides`°. |
| Inradius | `inradius_in` | Centre → wall (eaves-start) line; the run the pitch climbs to the apex. Also set by the radius knob. |
| Eaves | `eaves_bind` | Follow the room ceiling / Set by hand. |
| Eaves height | `eaves_h_in` | The eaves-start line above this level's floor; editable only when `eaves_bind = manual`. |
| Pitch | `pitch_12` | Rise per 12 in of run (or degrees), on **every** face. The apex height is derived. |
| Eave overhang | `overhang_in` | How far the eave projects past the wall line, in plan. |
| Weld into roof | `weld` | Auto (where higher) / Off. |

**Derived, never stored editably (C1):** `apex_h_in = eaves + inradius × pitch/12`,
the eave height, circumradius, the plan/eaves/hip polygons, the face planes, the
footprint and the bbox — all from `pyramid_geometry.py`.

## 5. Geometry — one calculator (`floorplanner/parametric/pyramid_geometry.py`)

Pure, no Qt, loadable by path (as `dormer_geometry.py` and the stair calculator
are). The plan symbol, the dialog, the 3D faces and the weld **all** read it;
there is no second formula in `items.py` or `fp3d.py` (condition C1).

- `pos` is the apex in plan; face 0's normal is up at rotation 0; rotation is
  clockwise on screen.
- `apex_height = eaves + inradius·pitch/12`; `surface_height(p)` is the face
  plane continued (`plane_height`), `None` inside an open arc wedge.
- `convex_cells` returns per-facet triangles so a partial (reflex) fan stays
  convex for the clip/weld tools.

## 6. The weld (R4, stage 3)

`weld = auto`: the pyramid and any roof are each drawn only where that one is the
**higher** surface; the lower is cut at the equal-height line (interpolated,
exact), in plan and in 3D. This is **not** `roofclip.py`'s anchor rule and never
calls `compute_roof_clips` — it is an fp3d-only pairwise pass built from
roofclip's convex-leaf tools (`_weld_keep` / `_emit_welded` / `_pyr_competitors`).
`roofclip.surface_height` is ridge-specific and a pyramid cannot duck-type it, so
the wall-climb and weld are an fp3d-only pass. `weld = off` draws the pyramid
whole and ignores every roof.

## 7. Findings (shown in the dialog)

| id | severity | when |
|---|---|---|
| `pyramid.flat` | ERROR (overridable) | pitch ≤ 0. |
| `pyramid.no_room` | WARNING | sits on no room; eaves read as manual. |
| `pyramid.off_room` | ADVISORY | the wall line stands off the room's walls. |
| `pyramid.buried` | ADVISORY | lies wholly under a higher roof; nothing shows. |

**C5 — never abort:** a pyramid that cannot be built still loads, draws **red**
in plan, and says why in the dialog and in `model.notes`.

## 8. Files

- `floorplanner/parametric/pyramid_geometry.py` — the calculator.
- `floorplanner/parametric/pyramids.py` — `PyramidRoofKind` (`PYRAMID_ROOF`), registered.
- `floorplanner/items.py` — `PyramidRoofItem`, `PyramidRadiusGrip`; `poly` plan-prim op.
- `floorplanner/viewer/fp3d.py` — `_pyramid_surfaces` / `_pyramid_face_meshes`; the weld pass; posts rise to the underside.
- `floorplanner/design/design-schema.v6.json` — `$defs/pyramid_roof_state` (declared, schema stays 6).
- Catalog: "Pyramid Roof" (Framing), `_gen_assets.py`, manifest size 115.

## 9. Tests and evidence

- `tests/test_pyramid_geometry.py`, `tests/test_pyramid_3d.py` (C4 fail-first: remove the cut → the wall stays at its level).
- Evidence `docs/evidence/0367-pyramid-roof/` — E1 free-standing hexagon, E2 octagon bay on an eave, E3 the nook (a copy of the garage plan), E4 square astride a ridge, E5 E3 welded off, E6 half-gazebo arc; plus the C2 weld read-back and the C3 differential receipt.

## 10. Out of scope (0367 §7, not built)

A roof following an irregular room outline; truncated tops, lanterns, finials; a
dormer hosted on a pyramid; two pyramids welding to each other (would draw both
whole with an advisory `pyramid.overlap`); vaulting the room's ceiling into the
pyramid.
