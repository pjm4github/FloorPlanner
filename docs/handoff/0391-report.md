# 0391 — 0367 stage 4: the pyramid-roof documents. GREEN. (E3 evidence to follow.)

2026-11-29, Code (Opus). Closes the stage-4 (docs) item of
[`0367-ruling.md`](0367-ruling.md) §5.4 — the last owed piece of the pyramid-roof
workstream bar the E3 picture. GREEN: documents only, no code behaviour changed.
This commit also files the reviewer's [`0390-ruling.md`](0390-ruling.md) on `main`
(the reviewer writes rulings but does not commit).

## 1. The four stage-4 deliverables

- **`docs/furnishing-spec/PYRAMID_ROOF_SPECIFICATION.md`** — a reference for the
  built feature: what it is, placement/rotation, the room binding, the dialog
  fields, the one geometry calculator (`pyramid_geometry.py`, condition C1), the
  weld, the findings, the files, the tests and evidence, and the out-of-scope
  list.
- **`COMMANDS.md`** — a "Pyramid Roof" row in §6 (the dialogs): the fields, the
  plan symbol, and how it is placed (drag from Inventory ▸ Framing, the radius
  knob).
- **Schema text** — `$defs/pyramid_roof_state` already carried per-key
  descriptions (added in stage 1); this adds the "Full description:" pointer to
  the spec page, as `$defs/stair_state` points at its own.
- **Gallery** — a new 2D frame `docs/gallery/22-pyramid-gazebo.png` (an octagonal
  gazebo: the polygon wall line, the hips to the apex, the eave overhang, a post
  at each corner), its `build_gazebo()` in `make_gallery.py`, and an index entry
  in `docs/gallery/README.md`. The frame renders headless like the other 2D
  frames; the 3D frames (20, 21) still need Patrick's display to refresh, so the
  rest of the PNGs are unchanged here.

## 2. The 0390 ruling (filed with this commit)

The reviewer accepted item E (0387), the close-out (0388) and the roll-in (0389),
and closed 0372 items A–E. It also records owed follow-ups on a SEPARATE track
(reviewer §7 order), noted here so they are not lost — **not addressed in this
commit, on Patrick's instruction to land the docs first:**

- **E1 (ruling §4):** the advisory fires on `span − guide_pos`, which is zero
  when the guide is on the eaves line, so it is silent when it should fire
  (f172's drawn side walls are 16 / 20.2 in inside the eaves). Order: measure N
  from the drawn wall, not the guide. AMBER, small.
- **MEET_Y (§5.3):** derive 107.407 from the fixture's own numbers, not the
  build under test. One line.
- **0389 (§5.1):** filed AMBER, merged with no look recorded — record the look or
  restate the tier.
- **D91 (§2):** the dump is owed; the safety net (bounded by rounds) may be built.
  **D89 (§3):** on Patrick's plan no dormer builds a skirt in any mode.

## 3. Still owed

**E3 evidence** (the nook picture) — next. Built as a committable demonstration
of the bay-and-pyramid weld (Patrick's plans are gitignored; the 0383 reduced
fixture is the precedent), with the ruling's bay polygon and the pyramid at
rotation 0 (facets on x=132, the x+y=462 diagonal, and y=288).

## 4. Verification

`python -m ruff check .` clean; the schema file still parses; the gazebo frame
renders (looked at). Full gate GREEN.
