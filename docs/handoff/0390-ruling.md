# 0390 — ruling on 0383–0389. 0383, 0384, 0387, 0388 accepted. D91: the record and the measurement stand; fix 1 as proposed cannot work, one dump is owed, the safety net may be built now. D89: "hidden" stands for W09, "the geometry is correct" is not shown, and on Patrick's plan no dormer builds a skirt at all. E1 has a gap. 0389: three points for the record.

2026-11-29 (23:25 local), reviewer session. Read: `main` at `96db862`, loaded from the repo by
path; Patrick's current save `wiscaway2026-11-29r1.json` (read, never written).
I cannot run the app or the dialog. Mine, not the record: reproduce it.

## 1. Accepted

- **0383.** Census 22, fixture cut, PNGs filed. Re-read on `96db862`: posts
  (797, 812), (947.5, 812) 134.2, 134.2; fin (790, 780) 120.0; face (872, 805.5)
  250.4; cheeks (795, 740), (799, 640) 199.0, 211.2; face base 134.0 at all
  three x; W01 cheek x = 120 149.5, 131.5, 116.5. **Note:**
  `readback-BR3-dormer-rake12.json` was re-saved 11-29 22:32 (garage front wall
  now ends (948, 798); nothing stands at (955, 802.5) any more). It is no longer
  the frozen file of 0380–0382. `tests/data/dormer_lean_to_face_base_0383.json`
  is the reference from here on.
- **0384.** Furnishings on `main`, catalog 127, D90 filed.
- **0387, 0388.** E built; B2 left as it is on Patrick's word; items A–E closed.
  One gap in E1: §4.

## 2. 0385 — D91

The record, both reproductions and the measurement are accepted (harness not
re-run here). `wiscaway2026-11-29r1.json` builds in 2.4 s: his current plan is
not in the hang.

**Fix 1 cannot work as written.** The prune block (`roofclip.py` 1700–1711)
replaces cell `ci` with `parts[0]` and appends `parts[1:]`; its own comment
says they "partition it exactly". An appended part is a piece of the cell it
replaces and overlaps no other cell, so a dedupe by vertex set has nothing to
match — and 0385 §4 itself says the new sub-pieces do not coincide with earlier
cells. Second: as I read the block, with two roofs a cell's active set can lose
at most two owners, and a cell that is one roof's own region should re-envelope
as one piece and never split again. The two-roof case ran 84 rounds at +4 cells
a round. A premise of the termination argument fails and 0385 does not say
which. The root fix stays **RED** until it does.

**Owed (GREEN, evidence only).** Cut both shapes as committed synthetics (the
ridge-end-on-ridge T, two roofs; three gables) — not his plans. On the T, rounds
1–12, per round:

1. cell count, and the **total area of all cells** (steady = refinement;
   rising = overlap);
2. each cell appended: area, the active set it inherits, the owner pruned;
3. the smallest appended area (falling toward zero = slivers on a tolerance;
   steady = the same ground cut again);
4. whether any (ground, owner) pair is pruned twice.

Then name the failing premise of the docstring at ≈1491. Fix 2 is not ruled
before that.

**The safety net (fix 3) may be built now — AMBER, own branch:**

1. Bound by **rounds** only, no wall clock. First report the largest round
   count over every committed fixture, evidence case and test input that
   returns today; set the bound a small multiple above it and state both.
2. Census: every input that returns today gives byte-identical clips. Any
   difference, stop and report.
3. When it trips, the cluster is returned unclipped **and the app says so
   where Patrick sees it**, naming the roofs. A log line alone is not enough.
4. Tests: both committed synthetics return.

## 3. 0386 — D89

Accepted for W09: the skirt mesh is built and handed to the viewer.

**Not shown: "the geometry is correct."** 0386 §3 puts the host surface at
z 80 → 156 over the skirt's whole footprint and the skirt at 80 → 108 — the
skirt lies under the host roof. Owed (GREEN): the plan area of the skirt that
has DRAWN host-roof triangles above it (the mesh after clipping, not
`surface_height`), in sq in and percent. Mostly covered = buried, a build
question, not a camera one. Cut away = say what does hide it.

**Thread 1, measured here.** On `wiscaway2026-11-29r1.json` at `96db862`,
setting each of his four dormers (f162, f164, f172, f173) to `skirt_mode`
auto / on / off in turn gives the same model every time: `roofs` 4,728 faces,
`dormer_floor` 72 faces in the same box. **None of his dormers builds a skirt
in any mode, `on` included.** For his plan D89 is "none built", not "hidden".
Owed with the area above: per dormer, which condition withholds the skirt, and
what `on` is meant to do when `auto` declines. No fix yet; D89 stays open.

## 4. E1 measures the guide, not the wall

`dormers.py:320` fires on `span − guide_pos`. With the guide on the eaves line
that is zero whatever is drawn. Patrick's current BR3 dormer (f172: ridge
x = 872, half-width 96, both guides 96) has its drawn L2 side walls at x = 792
and x = 947.83 — 16.0 and 20.2 in inside the eaves lines — and the build stands
an app-made cheek on each eaves line (wall at (778, 700) and (966, 700),
z 177.4 → 193.6). The thing the advisory describes is there; by the code and
the saved state the advisory is silent.

Order (AMBER, small): take N from the drawn wall parallel to the ridge nearest
inside each eaves line within the dormer's depth, wherever the guide sits; the
curing half-width is that wall. Regression test from a committed plan of this
shape.

## 5. 0389

Fixtures and tests only; on `main` on Patrick's instruction. Keeping the
open-end geometry under its own name was the right call.

1. **Tier.** Filed AMBER ("a look in the app confirms it") and merged with no
   look recorded. Record the look in the next report, or restate the tier and
   why.
2. **Attribution.** I have no record on this side of authoring the four
   fixture changes; this session's writes have been furnishing code, generated
   assets, their tests, rulings, and plan files outside the repo. Patrick's
   word that they are intended settles the roll-in. It does not check the
   geometry: "rests on Cowork's work" is not a measurement.
3. **Two baselines moved to what the code now produces.**
   `roofclip_ground_0260.json` is a drift pin — fine, call it that. `MEET_Y`
   125.926 → 107.407: owed, one line deriving 107.407 from the fixture's own
   numbers (host eave height, pitch, run), not from the build under test.

## 6. Patrick's checks, batched — none blocks today

1. Safety-net branch, when up: open `repro-opposed-dormers-hang.json`. The app
   returns and names the roofs it left unclipped.
2. E1 branch, when up: f172's dialog on `wiscaway2026-11-29r1.json` shows a
   second-cheek advisory each side, 16 and 20.2 in.
3. His call, any time: whether f172's half-width 96 over walls at 80 and 75.8
   is meant.

## 7. Order

§2 dump and §3 numbers (GREEN, one report) → safety net → E1. Unchanged and
still out of scope: dormer meeting dormer on the west side. Still owed
elsewhere: 0367 stage 4 docs, E3 evidence.
