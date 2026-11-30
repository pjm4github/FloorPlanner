# 0372 items E + B2 — the two dormer-dialog advisories, and the hipped-case floor tabs

Evidence for [`handoff/0387-report.md`](../../handoff/0387-report.md): item **E**
(two ADVISORY findings in the dormer dialog, [`0372-ruling.md`](../../handoff/0372-ruling.md)
§4 E, from [`0371-ruling.md`](../../handoff/0371-ruling.md) §5) and item **B2**
(the two §8.4 floor tabs that hang past the hips, [`0382-ruling.md`](../../handoff/0382-ruling.md)
§4 — reserved for the reviewer to rule, not closed here).

## E — the two advisories (no auto-fix)

`e_advisories.py` prints both on representative states (run it to reproduce):

- **E1 `dormer.second_cheek.{side}`** — a side wall is drawn INSIDE the eaves
  line, so the app builds its own cheek out on the eaves line, N in outside the
  wall (the L1 wall under the eave overhang then rises there as a front-corner
  fin, 0371 §2). On Patrick's BR3 (half-width 96, side walls 75.25 from the
  ridge) it reads **20.75 in** each side, and names the curing half-width
  (75.25). Fires only when a side wall is drawn there AND the eaves line is
  outside it.
- **E2 `dormer.anchor_off_host`** — an ANCHORED dormer whose ridge (the anchor)
  does not sit on the host's surface at the anchor point; names the offset and
  the ridge height that lands it on the host. (Ruling's live cases: the entry
  gable +5.7 in, the west shed +6.9 in.)

Both are `ADVISORY`: shown in the dialog (blue), never block OK, no
acknowledgement box. Regression tests in
`tests/test_dormer_geometry.py` (`test_a_side_wall_inside_the_eaves_line_...`,
`test_an_anchored_ridge_off_the_host_surface_...`, and their two control tests).

### Where each advisory can be read in the app (the §6.2 check)

Verified by running each dormer's live dialog context (`DormerItem.param_context`)
through `DORMER.evaluate`:

- **E2** reads straight off Patrick's frozen plan
  `…\wiscaway-roof-build\readback-BR3-dormer-rake12.json`: open **F129** (entry
  gable) → "stands **5.65 in** above…" and **F131** (west shed) → "**6.89 in**
  above…" — the ruling's +5.7 / +6.9.
- **E1** does NOT fire on any current save: the BR3 dormer **F135 is already
  corrected** (half-width 75.25, no gap — the 0383 fix), and F129/F131 carry the
  setting gap but no side wall is drawn at their guide. The 20.75 case was the
  earlier *13:30* state, since overwritten.

### `e1-e2-demo.json` — the one-click reproduction for the check

A small, self-contained plan (not Patrick's design): one host gable + one
ANCHORED dormer (half-width 96, the **guides ON the eaves line (96)** but a side
wall drawn **75.25 from the ridge** on each side — 0390 §4's f172 bug shape, where
the old check measured `span − guide` = 0 and stayed silent — and a ridge 6 in
above the host at the anchor). Opening its dormer's dialog shows all three
advisories at once — **E1 20.75 in each side** (now measured from the drawn wall)
and **E2 +6 in** — so the dialog rendering can be checked without reconstructing
the 13:30 plan. Built and
re-verified on reload by `tests/test_dormer_item.py::test_the_committed_demo_shows_both_item_E_advisories`.
(It also shows the usual "no wall/room below" warnings — it is a minimal
single-floor plan; the three blue ADVISORY lines are the ones under test.)

## B2 — the floor tabs that hang past the hips (RESERVED, not closed)

`highlight_tabs.py` builds the committed lean-to fixture
`tests/data/dormer_lean_to_face_base_0383.json` with `rf4` given the 0382 hipped
ends (ridge x 833–911.5, `hip_run` 36, `gable [False, False]`) and paints the
`dormer_floor` mesh red. **Measured** (same build, `furnishings=True, floors=True`):

| | floor tab | hip surface beneath |
|---|---|---|
| S front corner | x 784.8–791.0, y 810–816, **z 133–134** | falls to ~120 |
| N front corner | x 953.5–959.2, y 810–816, **z 133–134** | falls to ~120 |

The full `dormer_floor` mesh spans x[784.8, 959.2] y[810, 816] z[133, 134] —
exactly 0382 §4's box. The two tabs are the §8.4 overhang floor standing in the
air past the hips, where there is no attic to close; the hip beneath them falls
to ~120, a ~13–14 in gap.

- **`A-tabs-front-oblique.png`** — front 3/4 (azim −35, elev 22): the hipped
  skirt in front of the dormer, the two red tabs at its front corners.
- **`B-tabs-from-below.png`** — from below (azim −35, elev −14): the tabs over
  the hip, nothing under them.
- **`C-tabs-front-on.png`** — near front-on (azim 0, elev 6).

**Not closed** (0372 §4 B / 0382 §4): the reviewer rules the corner — leave the
tabs, drop the face wall to the hip, a triangular infill, or something else.
