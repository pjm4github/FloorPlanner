# 0367 pyramid-roof — evidence INDEX

The pyramid-roof furnishing ordered in `docs/handoff/0367-ruling.md`. `Patrick's
check` is left empty for him.

## Stage 2 (the item, plan symbol, 3D faces, §3 walls/posts)

| ID | Case | sides | Plan | Image (3D) | Patrick's check |
| -- | ---- | ----- | ----- | ---------- | --------------- |
| E1 | free-standing hexagon gazebo — an exterior room 12 ft across the flats, a 6×6 post at each corner, a six-sided pyramid roof (eaves 96, apex 156) | 6 | [json](E1-free-standing-hexagon.json) | [png](E1-free-standing-hexagon.png) | |

## Stage 3 (the weld)

Where a pyramid and a roof overlap in plan, each is drawn only where it is the
**higher** surface; the boundary is the equal-height line, exact; the lower is
**cut**, in plan and 3D. `weld: off` draws both whole.

| ID | Case | sides | Plan | Image (3D) | Patrick's check |
| -- | ---- | ----- | ----- | ---------- | --------------- |
| E2 | an octagon bay on an eave, mid-wall, under a plain gable — the bay welds into the gable eave | 8 | [json](E2-octagon-bay-on-eave.json) | [png](E2-octagon-bay-on-eave.png) | |
| E4 | a square pyramid astride a ridge — it pokes up at the centre and dies into both slopes | 4 | [json](E4-square-astride-ridge.json) | [png](E4-square-astride-ridge.png) | |
| E5 | E4 with `weld: off` — both drawn whole (the contrast) | 4 | [json](E5-weld-off-both-whole.json) | [png](E5-weld-off-both-whole.png) | |
| E3 | the NOOK — a bay bump-out with an eight-sided pyramid: three window walls under three facets (x=132, the x+y=462 diagonal, y=288), the house-side facets welded into the main roof | 8 | [json](E3-nook.json) | [png](E3-nook.png) | |

**E3 is a committable demonstration ([0392](../../handoff/0392-report.md)).** The ruling asked for a copy of
`wiscaway-c03-roofA-garage.json` with the nook reshaped; that plan is gitignored
(kept out of the repo by policy, as the 0383 reduced fixture was), so `make_e3.py`
builds the ruling's EXACT bay polygon `(144,402)(132,390)(132,330)(174,288)(234,288)(246,300)`
and pyramid — centre `(204,360)`, `sides 8`, `inradius 72`, `eaves 128`, `pitch 12`,
`rotation 0`, which lands three facet wall-lines on `x=132`, the diagonal `x+y=462`
and `y=288` — with a plain main gable standing in for the house. The three
facet-aligned bay walls carry windows and stand open under three facets; the
house-side facets weld into the main roof. E5 stands in for E3-with-`weld:off`.

## Arc (a partial gazebo — a pie wedge left open)

`arc_deg` is the angular sweep and `sides` the number of facets in it, so each
facet spans `arc_deg / sides` degrees. At 360 (the default) the facets close
into the regular polygon above, **byte-identical** to before. Below 360 the
facets fan **symmetrically about up** (face 0's direction at rotation 0) and the
rest is an **open** pie wedge — no vertical cut face, no gable wall. Everything
downstream (plan symbol, 3D faces, walls, posts, weld) reads the present facets
only, so a `sides`-facet arc builds `sides` faces.

| ID | Case | sides | arc | Plan | Image (3D) | Patrick's check |
| -- | ---- | ----- | --- | ----- | ---------- | --------------- |
| E6 | a half-gazebo — 180° in 3 sections (60° each), the back half open to the peak, a post under each present eave corner | 3 | 180 | [json](E6-half-gazebo-arc.json) | [png](E6-half-gazebo-arc.png) | |

Patrick's check: open `E6-half-gazebo-arc.json`, 3D view — three facets rise to
the central peak, the back half is open (no roof, no wall), the posts rise to
the eave; in plan the symbol is the fan (the open wedge is not drawn). A whole
gazebo (E1) is unchanged.

## Conditions

- **C1 — one geometry.** The plan symbol, the dialog, the 3D faces, the
  walls/posts and the weld all read `pyramid_geometry.py` (`plane_height` /
  `surface_height`); no second height formula in `items.py` or `fp3d.py`.
- **C2 — read-back.** `C2-weld-readback.md` (ruled on by Patrick): where the
  weld is computed and why, the cost, and the termination proof —
  `C2-weld-timing.json` from `c2_weld_probe.py` (the 0350 §1 three-roof junction
  + a pyramid welds in 0.94 ms; no `compute_roof_clips`).
- **C3 — differential receipt.** `C3-differential.json` (from
  `c3_differential.py`): every no-pyramid document builds **identically** before
  (branch base `24601ac`) and after — the weld is gated on a pyramid being
  present; `weld: off` draws the stage-2 whole.
- **C4 — fail-first.** `tests/test_pyramid_3d.py`: over the apex the weld leaves
  ONE surface (the roof is cut); with `weld: off` it leaves TWO. Remove the cut
  and the test goes red.
- **C5 — never abort.** A flat-pitch pyramid still loads, draws RED, is noted in
  `model.notes`, holds up no wall or post, and takes part in no weld.

## Reproduce

- `make_e1.py` — E1.  `make_e3.py` — E3.  `make_weld_evidence.py` — E2 / E4 / E5.
- `c2_weld_probe.py` — the C2 timing.  `c3_differential.py` — the C3 receipt.
