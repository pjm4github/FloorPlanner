# 0397 — ruling. The field hang is recorded under D91 and traced later (amends 0395; 0396 §5 accepted). Two furnishings ordered: a gas grill and a ceiling fan. Driveway and sidewalk ordered as site paving, census first.

2026-12-01 (11:32 local), reviewer session. Read: `main` at `caeb40f`, the packaged v6 schema,
`_gen_assets.py`. Patrick's word throughout; he has Code build all of §2 and
§3 — the reviewer session builds none of it.

## 1. The hang of 0395 — record it, trace it later

Patrick, 2026-12-01: *"lets put that down as a bug that we can trace down
later. It IS related to a roof recalculation. This happened while I was editing
an ordinary roof that was hanging off another roof as a narrow roof with 2
panels."*

1. **Record (GREEN).** Add it to D91 as a field occurrence: the date, the file
   (`wiscaway2026-11-30r2.json`), his words above, exit `0xCFFFFFFF`, the tree
   (`caeb40f` plus uncommitted edits), and "not reproduced". No second defect
   unless a different mechanism is shown.
2. **0395 §2 candidate 2 (the removal log) is closed.** 0396 §5 answers 0395
   §3.3 and is accepted: the hook is on delete only, a timed roof delete is
   1.17 ms with no compose call, and a test pins it. **0395 §3.4 is not
   addressed.** 0396 §5 says the work is "now committed on branch
   `removal-audit-log`". At 11:33 local that branch's tip is `caeb40f`, the
   same commit as `main`; the checkout is `main`; and the same source files
   are still modified in the tree Patrick runs. Commit it where the report
   says it is, and correct the sentence in the next report.
3. **Priority.** 0395 §3.2's "ahead of further 0394 phases" is withdrawn on his
   word. The safety net keeps its 0390 §2 standing. **The breadcrumb (0395
   §3.1) stays and goes first** — it is what makes "later" possible. 0395 §3.4
   stays.
4. Mine, for the record: beyond 0395 §2's seventy, a sweep of narrow two-panel
   gables off the porch roof was cut off unfinished by my own time limit;
   nothing hung before the cut-off. Still not reproduced.

5. **0396 §1–4 (Phase C itself) is not ruled here.** I have not read 0394 or
   the change; Patrick's check in 0396 §6 is its merge condition. On 0396 §4's
   question, taking its account of Phase A as given: corners stay out of the
   log; a wall absorbed by a merge is logged with cause \`coalesce\`, as a
   follow-up, AMBER.

## 2. Two furnishings (AMBER — Patrick's look at the 3D view is the check)

Both parametric, built the way 0376's were: model and preset in
`cabinet_geometry.py`, spec and plan symbol in `cabinets.py`, rows in
`_gen_assets.py` (assets are generated, never hand-edited), state keys
declared in the schema, Qt-free tests after `tests/test_furnishings_0376.py`
and item tests after `tests/test_furnishings_item_0376.py`, the catalog pin
127 → 129, prices by comparison, gallery regenerated, evidence PNGs. One
branch, one look.

**2.1 `gas_grill` — "Gas Grill".** A new palette group **Outdoor**, holding it
and (also) `umbrella_table`.

| key | values | default |
|---|---|---|
| `burners` | 2 … 6; sets the firebox width | 4 |
| `shelves` | none / left / right / both | both |
| `side_burner` | on a shelf, when there is one | off |
| `base` | cart / built_in (no cart, wheels or shelves) | cart |
| `finish` | stainless / black | stainless |
| `lid` | closed / open | closed |

Depth about 24 in, cooking surface 36 in, lid top about 47 in closed. It reads
as a grill: firebox, domed lid with a handle, one knob per burner, a cart with
doors on two wheels and two legs. The plan symbol shows the lid and the
shelves and is one connected body.

**2.2 `ceiling_fan` — "Ceiling Fan".** Group Lighting. It hangs from the
ceiling of the room it is in, exactly as the ceiling lights do.

| key | values | default |
|---|---|---|
| `span_in` | 36 … 72, the blade sweep; the footprint is span × span | 52 |
| `blades` | 3 / 4 / 5 | 5 |
| `downrod_in` | 0 … 36 (0 = hugger) | short enough to pass the rule below on a 96 in ceiling |
| `light` | none / kit | kit |
| `finish` | white / black / nickel / bronze | white |
| `blade_finish` | same / wood | same |

- With `light: kit` it IS a light: the same light state keys as the other
  lights, and it answers the walk view's light switch. With `none` it is not
  counted as one.
- **One ADVISORY:** blade underside lower than 84 in above the floor — name
  the height and the downrod that cures it. Never blocks OK.
- The plan symbol is the sweep as a dashed circle with the blades and hub.
- Out of scope: a sloped ceiling (it hangs from the room's flat height), and
  any motion.

## 3. Driveway and sidewalk

**The schema already has the place.** `room.category: "site"` is described
there as a lawn, patio or gravel court with `properties.surface`; an outline
edge may be open (`wall: null`); a level may be `kind: "site"`. A driveway or
a sidewalk is a site room with a paving surface. No new record type, and the
schema stays at 6 unless the census finds a gap — say so before adding a key.

**Census first (GREEN, one report, before any build):**

1. Can a `site` room be made in the app today — which tool, and does it need
   walls drawn first?
2. Where is `properties.surface` read: 2D fill, 3D, PDF, DXF, the totals?
3. What does a site room build in 3D now — a slab, at what height; does it get
   a ceiling, do walls rise from it?
4. What happens where one site room overlaps another, or passes under a porch
   (invariant I11 makes `site` its own class)?

**Requirements for the build (AMBER, after that report is ruled):**

- **R1 Draw.** A paving tool: click a centreline, type a width, double-click to
  end; it makes a `site` room with every edge open, named DRIVEWAY or
  SIDEWALK. Default widths 144 in and 48 in. Corners mitred. A free polygon for
  an apron or a turnaround, reusing whatever polygon tool exists.
- **R2 Surface.** concrete / asphalt / gravel / pavers, told apart in the 2D
  fill and the 3D colour. Driveway defaults to asphalt, sidewalk to concrete.
- **R3 3D.** A 4 in slab, top at its level's elevation; on a `site` level when
  the plan has one. No ceiling, no walls, and it caps nothing above it.
- **R4 Totals.** It rolls into the site area only — never the finished square
  feet, never the cost per square foot.
- **R5 It blocks nothing.** Walls, rooms and furnishings may stand on it or
  cross it; a car parks on it.
- **R6 Exports.** Say what PDF and DXF do with it; neither may fail on it.
- **R7 Tests, evidence**, and a committed fixture with one of each.

Out of scope: curves, slopes and grading, curbs.

## 4. Order, and Patrick's checks (batched)

Breadcrumb (GREEN) → the two furnishings (AMBER) → the site census (GREEN) →
paving, after its ruling.

1. Furnishings branch: in the 3D view, the grill at 2 and 6 burners, cart and
   built-in, lid open; the fan at 36 and 72 in, with and without the light kit,
   and the advisory on a long downrod.
2. Paving, when built: on his own plan, a driveway to the garage doors and a
   walk to the porch gate; both in the plan, the 3D view and the area totals.
