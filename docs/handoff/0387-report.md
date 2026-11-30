# 0387 — report on 0372 item E (two dormer-dialog advisories) and B2 (the hipped-case floor tabs). E built + tested; B2 measured and pictured, NOT closed. AMBER.

2026-11-29, Code (Opus). Answers [`0372-ruling.md`](0372-ruling.md) §4 E (the
last dormer-fix item) and carries **B2** with it, as [`0382-ruling.md`](0382-ruling.md)
§4 directed ("ruled with C, D and E"). Branch `dormer-dialog-advisories-0372`.
Tier **AMBER**: E adds two advisories to the dialog (no geometry change, no
auto-fix); B2 is a picture + measurement for your ruling, not a fix.

## 1. Item E — two ADVISORY findings, each the offset and the value that cures it

Both are added to the dormer kind's `evaluate`
(`floorplanner/parametric/dormers.py`) as `ADVISORY` findings — the dialog
already renders that severity (blue "ADVISORY:" row, never blocks OK, no
acknowledgement box, per the 0365 rule). No `dormer_geometry.py` change, no
auto-fix; they only tell Patrick the number and what removes it.

**E1 — `dormer.second_cheek.{side}` (0371 §5).** A side wall is drawn INSIDE the
eaves line, so the app builds its own cheek out on the eaves line, N in outside
the drawn wall; the L1 wall under the eave overhang then rises there as the
front-corner fin 0370/0371 chased. `N = half-width − side guide` (where the wall
stands). On Patrick's BR3 as he had it — half-width 96, side walls 75.25 from the
ridge — it reads **20.75 in** each side, and the advisory names the curing
half-width (75.25):

> The left eaves line stands 20.75 in outside the side wall drawn under this
> dormer, so the app builds a second cheek out on the eaves line. Set the left
> half-width to 75.25 in (the wall) to remove it.

It fires only when a side wall is actually drawn there (`context["side_walls"]`)
AND the eaves line is outside it; with the guide on the eaves line, or no wall
drawn, it is silent.

**E2 — `dormer.anchor_off_host`.** An ANCHORED dormer whose ridge (the anchor)
does not sit on the host's surface at the anchor point —
`offset = ridge_height − (host_z_face + host_slope · depth)`. The advisory names
the offset and the ridge height that lands it on the host:

> This anchored dormer's ridge stands 10 in above the host roof's surface at its
> anchor. Set the ridge height to 136 in to meet it.

(Your live cases: the 13:30 entry gable +5.7 in, the west shed +6.9 in. The
formula uses `dg.ridge_height`, so a shed's stored-depth back edge is handled
the same way; the wording follows the sign, above or below.) It fires only when
`anchored` and there is a rising host.

**Tests** (`tests/test_dormer_geometry.py`): the two advisories fire with the
right number, severity and field (`test_a_side_wall_inside_the_eaves_line_...`
asserts 20.75 / 75.25; `test_an_anchored_ridge_off_the_host_surface_...` asserts
the offset and cure, gable and shed), plus two controls that they stay silent
when there is no gap / not anchored. Evidence script
[`evidence/0372-dialog-e-b2/e_advisories.py`](../evidence/0372-dialog-e-b2/e_advisories.py)
prints both without the GUI.

## 2. Item B2 — the two floor tabs that hang past the hips (NOT closed)

0382 §4 recorded B2 and sent it here: on the hipped file two §8.4 floor tabs
hang in the air at the front corners, outside the hips (x 784.8–791 and
953.5–959.2, y 810–816, z 133–134), the overhang floor where there is no attic
to close — "ruled with C, D and E." 0372 §4 B asked for a picture of the hipped
case and what shows at the two lower corners of the L2 face wall, and reserved
the corner to you.

**Reproduced from a committed source** (no user plan needed): the committed
fixture `tests/data/dormer_lean_to_face_base_0383.json` with `rf4` given the
0382 hipped ends (ridge x 833–911.5, `hip_run` 36, `gable [False, False]`),
built `furnishings=True, floors=True`:

| | floor tab | hip surface beneath |
|---|---|---|
| S front corner | x 784.8–791.0, y 810–816, **z 133–134** | falls to ~120 |
| N front corner | x 953.5–959.2, y 810–816, **z 133–134** | falls to ~120 |

The whole `dormer_floor` mesh spans x[784.8, 959.2] y[810, 816] z[133, 134] —
0382 §4's box exactly. At each lower corner of the L2 face wall the base sits at
**134** and the hipped skirt beneath falls to **~120**: the floor tab stands in
the air ~13–14 in above the hip, past its edge, closing nothing. Pictures and
the painter in [`evidence/0372-dialog-e-b2/`](../evidence/0372-dialog-e-b2/)
(front oblique, from below, front-on; the tabs in red).

**I have not closed it** (0372 §4 B: "I rule on that corner after I see it; do
not close it on your own"). The options, unchanged from 0374 §4: leave the tabs,
drop the face wall to the hip, a triangular infill at each corner, or trim the
§8.4 floor back to the hip edge. Your call.

## 3. Your check (0372 §6.2) — the exact files

Running each dormer's live dialog context (`DormerItem.param_context`) through
`evaluate` on your frozen plans pins down where each advisory shows:

- **E2 is live on `…\wiscaway-roof-build\readback-BR3-dormer-rake12.json`:** open
  **F129** (entry gable) → "stands **5.65 in** above…", and **F131** (west shed)
  → "**6.89 in** above…" — your +5.7 / +6.9 exactly. (Finding E2 reads the host's
  ACTUAL height at the anchor, `host_anchor_in`; the face-frame datum is derived
  to make the ridge meet the host, so it could never show this gap — that was a
  real bug in my first pass, now fixed, which is why the numbers now match.)
- **E1 fires on no current save:** your BR3 dormer **F135 is already corrected**
  (half-width 75.25, the 0383 fix), and F129/F131 carry the setting gap but no
  side wall is drawn at their guide. The 20.75 case was the 13:30 state, since
  overwritten.
- **One-click reproduction:** [`evidence/0372-dialog-e-b2/e1-e2-demo.json`](../evidence/0372-dialog-e-b2/e1-e2-demo.json)
  — a small plan (not your design) whose single dormer shows **all three**
  advisories at once (E1 20.75 each side, E2 +6 in). Open it to confirm the
  dialog renders them; guarded by a regression test.

Then rule the B2 corner from the picture.

## 4. Scope

E changes only `dormers.py` (two advisories) + its tests; B2 changes no code.
Out of scope still: dormer meeting dormer on the west side (0372 §5). This
closes the 0372 dormer-fix items A–E; owed elsewhere remains 0367 stage 4 docs +
E3 evidence.
