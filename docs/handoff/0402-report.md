# 0402 — the PAVING tool: a driveway / sidewalk / apron as an editable site room (0397 §3, R1–R7). AMBER.

2026-12-01, Code (Opus). Builds 0397 §3's paving on the site-room census
([`0401`](0401-report.md)) and his ruling on it: **exempt within-`site` overlap
from I11, and the schema stays at version 6.** He also asked, drawing it, that
the paved item **show its vertices when selected and let the user add / remove /
move them, and that clicking off the pavement deselect it.** AMBER: his in-app /
3D look is the merge condition.

Report on `main`; the code rides branch `site-paving-0397` (`150fd33`). Fixture
`fixtures/site-paving.json`.

## 1. R1 — the tool

**Draw ▸ Paving…** (shortcut **P**) opens `PavingDialog`: **Driveway** (144″,
asphalt) / **Sidewalk** (48″, concrete) / **Free polygon (apron)**, width and
surface editable. Then click the centreline point by point and **double-click**
(or **Enter**) to finish; **Esc** clears. `TOOL_PAVING` (a 14th tool) joins the
exclusive group; `view.arm_paving` / `paving_add_point` / `paving_finish` gather
the run with a dashed live preview.

- **Geometry** (`rooms.paving_outline`, pure, tested): a centreline offset
  `width/2` to each side, **mitred** at interior corners, butt-capped at the
  ends; a near-collinear joint falls back to the averaged normal; an apron skips
  the offset and closes the clicks into a free polygon.
- **The room** (`make_paving_room` / `make_paving_polygon`): a **placed** `site`
  room, every outline edge OPEN (no wall), `properties.surface` set, named
  DRIVEWAY / SIDEWALK — reusing `RoomItem`, nothing new in the record.

## 2. His addition — vertex editing on the paved item

A selected paving room (only a `site` room) is an editable polygon:

- **Shows its vertices** — the existing corner handles, plus `shape()` now
  carries a grab circle at each corner when a site room is selected, so a handle
  is grabbable even just outside the fill.
- **Move** — drag a corner handle (`_drag_corner`, snapped like a wall).
- **Add** — double-click an edge inserts a vertex there.
- **Remove** — right-click a vertex ▸ **Delete vertex** (≥ 3 kept).
- **Deselect** — clicking off the pavement clears the selection (the view's
  existing `blank(pos) → clearSelection`, now reached because a paving room's
  `shape()` is its real outline, not a hole).

Each is a re-list of `self.outline`; `RoomItem.path` re-derives, so there is no
second geometry to keep in step. Gated to `category == "site"`, so wall-bound
rooms are untouched (147 room-interaction tests still pass).

## 3. R2–R7

- **R2 surface** colours the slab: `SURFACE_C` (asphalt / concrete / gravel /
  pavers) in BOTH `config.py` (QColor, the 2D fill in `RoomItem.paint`) AND
  `fp3d.py` (RGB floats, the 3D slab), **pinned equal** by a test; no-surface
  site falls back to the site green. `config.__all__` exports it (a missing
  export NameErrored the 2D fill the first time a paving room painted — fixed,
  with a paint regression test).
- **R3 slab**: a site room builds a **4″** floor slab (`SITE_SLAB_T`), top at
  the level elevation; every other room keeps 1″.
- **R4 totals**: a `site` room is excluded from the finished-sq-ft / cost totals
  (`_update_totals`), rolling into the site area only (the existing
  category→site document rollup).
- **R5 I11**: within-`site` overlap is exempt (a driveway and a sidewalk may
  share an apron); two building rooms overlapping still flag.
- **R6 exports**: `fp2dxf.convert` and `fp2pdf.convert` run on a site-room plan
  without error (tested).
- **R7 fixture**: `fixtures/site-paving.json` — a house room, a DRIVEWAY
  (asphalt) and a SIDEWALK (concrete), schema-valid, I11-clean.

**Schema stays at 6** — `surface` is a free string; no key added.

## 4. Tests

`tests/test_site_paving_0397.py` (25): the I11 exemption + its control; the 4″
slab; the surface colours in 3D + the 2D/3D palette pinning + a paint-without-
crash pass; the mitred outline + the site room it makes + round-trip; the tool
end to end (strip, apron, too-short); the vertex hit-tests, move/add/remove, the
grab-handle shape, an edited room's round-trip; the totals exclusion; the
exporters; the fixture. Gate: full, GREEN (2891 collected).

## 5. Your check (the merge condition)

0397 §4.2: on your own plan, a driveway to the garage doors and a walk to the
porch gate — both in the plan, the 3D view and the area totals. Draw them, drag a
few vertices, and confirm the surfaces and the 4″ slab read right in 3D. Out of
scope (0397): curves, slopes / grading, curbs.
