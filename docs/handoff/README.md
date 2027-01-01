# The handoff mailbox — protocol

**Two agents work on this repository: one writes code, one rules on it. This
directory is where they hand things to each other.** The rule that makes it
worth having is short:

> **Chat is not the record. A report is complete when it is on disk; a ruling is
> authoritative only from its file.**

That is not a new rule. It is the Working agreement's *"a checkpoint is not
complete until its handoff spec is committed"*, given a place to live.

---

## The protocol

1. **Code writes `NNNN-report.md` and commits it.** A read-back, a census, a
   measurement, a question — anything that needs an answer before work can
   continue. Reporting it in a terminal is not reporting it.
2. **The reviewer writes `NNNN-ruling.md` and commits it.** Decisions, with
   their reasons. A ruling that exists only in a conversation cannot be quoted
   later, cannot be found by the next session, and cannot be disagreed with on
   the record.
3. **The numbering is sequential and shared.** A report and its ruling take the
   same number. Next free number = highest here plus one, archive included.
4. **A closed pair moves to [`archive/`](archive/) when its task ticks.** The
   mailbox shows what is live; the archive keeps what was decided.

## THE CHANNEL CONTRACT — Patrick's standing change, 2026‑08‑14

**The diagram: [`channel-commands.svg`](channel-commands.svg)** — the five
phrases (four to an agent, one to your own terminal), the AMBER stop, and both
recovery paths: Code's `checkpoint` before a `/clear` and `resume from NNNN —
and MMMM is up`, Cowork's context-free `where do things stand?` reboot (it
holds nothing that needs recovering, since every decision was written to disk
in the turn it was made).

**This directory is the channel, not a record kept alongside one.** Patrick's
Cowork session reads this repository directly; he no longer relays reports by
hand. So a report written *for a terminal to carry to him* is written for a
reader who no longer exists, and the protocol above is now stricter than its
first sentence suggested — this is what it means in full:

* **The terminal gets one short paragraph**: what was done, what is needed, and
  the file number. **Nothing else.** The report, census, read-back or receipt
  itself goes to `docs/handoff/NNNN-<kind>.md`, committed, in full.
* **Code does not write `-ruling.md` files, ever.** The reviewer writes
  `docs/handoff/NNNN-ruling.md` directly, on disk. Code's job is to **read it,
  act on it, and cite it** — not to transcribe it into a file of its own.
  "Record this ruling" means *cite the file the reviewer wrote*, not *author a
  copy of it*.
* **Never edit a file the other side wrote. Never expect the other side to edit
  one of yours.** Each side only *creates new numbered files*. A correction is
  the **next number**, in the open — not a silent edit to an earlier one.

**THE SUFFIX SPLIT (`-report.md` vs. `-ruling.md`) IS NOT A NAMING CONVENTION —
IT IS THE MECHANISM THAT MAKES THE COLLISION IMPOSSIBLE.** Two writers touching
the same file, even at different times, is exactly the shape that has already
cost sessions here: the append-only `side-tasks.md` conflict this project
measured and fixed by moving to per-file logs, and the case where a reviewer's
correction very nearly got written into the wrong party's words on the strength
of a premise the implementer had already disproved. **If each side owns its
suffix absolutely, there is no file either side is ever tempted to open in
place of the other's** — the split removes the failure mode rather than asking
either party to remember not to trigger it.

**Auto-commit is permitted for GREEN-tier work** — Code commits, pushes and
merges without asking, per the autonomy policy. **The pre-commit hook (a fresh
green gate, newer than every tracked file) is the only bar**, unchanged by this
rule. **AMBER still stops for Patrick's manual check before merge**; nothing
merges on a red gate or a failed check. This rule changes *reporting*, not
*authority*.

## How the rest of the record refers to a pair

**A progress entry CITES its handoff — one line, `handoff: 0042` — and does not
restate it.** Ruled 2026-08-06, and the reasoning is worth keeping: the progress
log is *curated* (what happened, why, what proved it) and a handoff file is *raw*
(the exchange itself). Different genres, different readers. Collapsing them would
make the log inherit the exchange's verbosity, and the log is already 4,351
lines. Same relationship the log already has with `docs/evidence/`: cite the
artifact, do not inline it.

## Cite a plan item by its SESSION LABEL, never its raw id

**A reference to an item in a plan — a dormer, a wall, a furnishing — names its
SESSION LABEL (`F172`, `W7`, `R2`, the uppercase form), never the raw document
id (`f172`, `w7`, the lowercase form read out of the JSON).** The two are not
interchangeable and they behave oppositely across a save:

* the **raw id is renumbered by geometry at every save** (`design/canonical.py`
  sorts by position and re-mints `f1, f2, …`), so `f172` names a *different*
  item after any edit that shifts the layout. It is the one number guaranteed
  to drift, and the one that reads most naturally out of the file.
* the **session label is minted once and persisted across save/open** (0316 —
  `floorplanner/labels.py`). It is what the red callouts show, what **Edit ▸
  Find item… (`Ctrl+F`)** searches, and what the properties "Id" row says. It is
  the stable handle, and the only one safe to quote in a ruling that will be
  read against a later save.

**To act on a label**, type it into Find. **To decode a raw id someone already
quoted** (or to recover what a lowercase `f172` from an old save points at
*now*), run the reader — it reads the file only, no app:

```
python tools/whichitem.py <plan>.json f172     # -> the session label to Find
python tools/whichitem.py <plan>.json --list    # every item, as a census
```

From any saved file the label is recoverable by hand too: it is the record's
`uid` when it has one, else the raw `id` uppercased.

## Every handoff lists `fixtures/incoming/`, with the age of each file

**Ruled 2026‑08‑09.** The intake directory
([`../../fixtures/incoming/README.md`](../../fixtures/incoming/README.md)) is
where Patrick drops plans that break or look wrong, uncharacterised and
unreferenced by any test. It is invisible to the gate **by design**, which means
nothing else will ever mention it.

So a report **names every file in it and how old each one is**. And **a file
that has sat there across two handoffs without triage is itself a finding** —
evidence arriving faster than it is being read — and it is stated out loud
rather than left to accumulate. The three exits (promote with a fail-first test,
delete as a duplicate naming its cover, delete as no-defect-found naming what
was checked) are in that README.

## What belongs here, and what does not

| | |
|---|---|
| **here** | read-backs, pre-work censuses, rulings, findings that need a decision, disagreements and how they resolved |
| **`../progress/`** | what was done, in the order it was done, with its gate |
| **`../defects/`** | a fault, gap, limit or task that outlives the exchange |
| **`../evidence/`** | the measurement itself, and the probe that produced it |

A report that turns out to describe a defect gets a record in `../defects/`; the
report is not the register, and the register is not a conversation.

## Two conventions that keep the pair readable

**Quote the ruling, do not summarise it.** A ruling file carries the reviewer's
words. A summary of a decision is a second version of it, and this project has
measured what second versions do.

**A report states what it measured and what it could not.** The instrument's
boundary belongs in the report, because the ruling depends on it — several
rulings in `0001` turned on exactly that.

---

**ONE LINE PER PAIR, per [`0028-ruling.md`](0028-ruling.md) §5** — the number
and a single clause naming the subject. The reasoning is in the file linked;
this table is not a second copy of it.

<!-- PAIRS:BEGIN -- generated by tools/status_index.py; do not hand-edit -->

| pair | subject |
|---|---|
| [`0000-landings.md`](./0000-landings.md) | landings no report records: every merge before the mailbox, and the green-CI merges after it |
| [`0001-report.md`](./0001-report.md) | report: docs refactor, read-back |
| [`0001-ruling.md`](./0001-ruling.md) | ruling: docs refactor |
| [`0002-report.md`](./0002-report.md) | report: repository state at 2026‑08‑09, for a fresh session |
| [`0003-report.md`](./0003-report.md) | report: D61's three owed items, measured |
| [`0004-report.md`](./0004-report.md) | report: the four ordered measurements, and what they decide |
| [`0005-report.md`](./0005-report.md) | report: reboot state, 2026‑08‑10 |
| [`0005-ruling.md`](./0005-ruling.md) | ruling: the plan-file placement conflict |
| [`0006-readback-outline-invariants.md`](./0006-readback-outline-invariants.md) | read-back: the two outline invariants |
| [`0007-readback-phase-6.md`](./0007-readback-phase-6.md) | read-back: Phase 6, command undo |
| [`0008-readback-phase-6-deep.md`](./0008-readback-phase-6-deep.md) | read-back: Phase 6, the four questions |
| [`0009-readback-p6d-cutover.md`](./0009-readback-p6d-cutover.md) | read-back: P6.d, the cutover |
| [`0010-census-furnishings.md`](./0010-census-furnishings.md) | census: furnishings |
| [`0010-ruling.md`](./0010-ruling.md) | ruling: furnishings |
| [`0011-census-wall-types-and-railings.md`](./0011-census-wall-types-and-railings.md) | census: settable wall types and porch railings |
| [`0012-readback-prism-outlines.md`](./0012-readback-prism-outlines.md) | read-back: how many fallback symbols have an outline `prism` can use? |
| [`0012-ruling.md`](./0012-ruling.md) | ruling: prism order, and two rules the read-back earned |
| [`0013-report-prism-receipt.md`](./0013-report-prism-receipt.md) | report: prism is built, and here is its receipt |
| [`0013-ruling.md`](./0013-ruling.md) | ruling: prism's tier, and the two small calls |
| [`0014-report-furniture-regions.md`](./0014-report-furniture-regions.md) | report: the furniture half, and the one fact the decision turns on |
| [`0014-ruling.md`](./0014-ruling.md) | ruling: build the region extrusion; the three seats are artwork |
| [`0015-ruling.md`](./0015-ruling.md) | ruling: the four furniture generators are RETIRED |
| [`0016-ruling.md`](./0016-ruling.md) | ruling: the enclosure check, and three boxes wearing three names |
| [`0017-report.md`](./0017-report.md) | report: the owed measurement from 0016 §5 |
| [`0018-ruling.md`](./0018-ruling.md) | ruling: the form splits, and 0017's control was pointed the wrong way |
| [`0019-ruling.md`](./0019-ruling.md) | ruling: the status table is generated, or it lies |
| [`0020-ruling.md`](./0020-ruling.md) | ruling: the three things Patrick ever says |
| [`0021-report.md`](./0021-report.md) | report: the vessel/enclosure split, built — and one thing the render cannot show |
| [`0022-ruling.md`](./0022-ruling.md) | ruling: the control is accepted, and row 1 is not discharged by a number |
| [`0023-ruling.md`](./0023-ruling.md) | ruling: session continuity, and the reviewer's checkpoint is a QUESTION |
| [`0024-report.md`](./0024-report.md) | report: 0022's four remedies, built |
| [`0025-ruling.md`](./0025-ruling.md) | ruling: the check PASSES, the merge needs a PR, and what follows |
| [`0026-report.md`](./0026-report.md) | report: pushed, PR #31 open, CI is red — and it is a finding, not a re-run |
| [`0027-ruling.md`](./0027-ruling.md) | ruling: my own §2 was never measured, and D78's remedy |
| [`0028-ruling.md`](./0028-ruling.md) | ruling: do NOT fragment the snapshot. Enforce its own contract instead. |
| [`0029-ruling.md`](./0029-ruling.md) | ruling: the next tranche — the predicate FIRST, and it re-decides the redraw list |
| [`0030-ruling.md`](./0030-ruling.md) | ruling: the glance test FAILS today, and one thing in the render contradicts D76 |
| [`0031-ruling.md`](./0031-ruling.md) | ruling: the glance fixture is placed, and one gap named for later |
| [`0032-report.md`](./0032-report.md) | report: the predicate built, the census run, D76 reconciled — the redraw brief changes |
| [`0033-report.md`](./0033-report.md) | report: the three redraws, built — AMBER, and one honest limit |
| [`0034-ruling.md`](./0034-ruling.md) | ruling: the check is ready, the camera is the open question, and I withdraw 0030 §4 |
| [`0035-ruling.md`](./0035-ruling.md) | ruling: cross-floor snapping, and per-floor totals that must not inherit D55 |
| [`0036-report.md`](./0036-report.md) | report: 0034's four action items, built |
| [`0036-ruling.md`](./0036-ruling.md) | ruling: two faults in one sentence, and the one test that separates them |
| [`0037-ruling.md`](./0037-ruling.md) | ruling: a hidden floor that paints is a measurement, and it names a suspect |
| [`0038-report.md`](./0038-report.md) | report: §2's diagnosis does not hold — `_sync_floor_state()` already runs on load |
| [`0038-ruling.md`](./0038-ruling.md) | ruling: the DXF export is ACCEPTED, and its thickness table is D73 arriving again |
| [`0039-report.md`](./0039-report.md) | report: `fp2dxf` is not in this repository — blocked before it can start |
| [`0040-ruling.md`](./0040-ruling.md) | ruling: the package is placed, my 0037 suspect was wrong, and the numbering convention is retired |
| [`0041-ruling.md`](./0041-ruling.md) | ruling: the recovery, and what actually survived |
| [`0042-ruling.md`](./0042-ruling.md) | ruling: the CI is not overkill; ONE check in it is in the wrong lane |
| [`0043-report.md`](./0043-report.md) | report: recovery closed out, measured against 0041 §3 and 0038's owed list |
| [`0043-ruling.md`](./0043-ruling.md) | ruling: the gate is not too rigorous; the BAR IS ON THE WRONG EVENT |
| [`0044-ruling.md`](./0044-ruling.md) | ruling: 0040 §4 was half right, and the order of work |
| [`0045-ruling.md`](./0045-ruling.md) | ruling: the check was run against the wrong tree, and a check request must name its BRANCH |
| [`0046-report.md`](./0046-report.md) | report: 0044 §3 items 2 and 3 done; items 1/4/5 held for Patrick's say-so |
| [`0047-ruling.md`](./0047-ruling.md) | ruling: all three authorised, and the hook split needs FOUR controls, not one |
| [`0048-report.md`](./0048-report.md) | report: `Docs-Snapshot` out of the `pull_request` lane, item 4 done |
| [`0049-report.md`](./0049-report.md) | report: the commit hook split, four controls, item 5 done |
| [`0050-report.md`](./0050-report.md) | report: `fp2dxf` integration built end to end, PR #33 open, AMBER |
| [`0050-ruling.md`](./0050-ruling.md) | ruling: the redraw check PASSES; the branch is 9 behind and must not merge as-is |
| [`0051-ruling.md`](./0051-ruling.md) | ruling: the worktree agent is the right call, and it will reproduce two problems we fixed today |
| [`0052-ruling.md`](./0052-ruling.md) | ruling: the export README lands at `docs/guides/`, the first user-facing doc in this project |
| [`0053-ruling.md`](./0053-ruling.md) | ruling: what the git widget is showing, and the order to clear it |
| [`0054-report.md`](./0054-report.md) | report: Patrick's Chief Architect check passed, PR #33 merging |
| [`0055-ruling.md`](./0055-ruling.md) | ruling: grid snap will NOT fix the off-axis walls, and the measurement says why |
| [`0056-report.md`](./0056-report.md) | report: the orthogonality report (item B), built — item C untouched |
| [`0057-ruling.md`](./0057-ruling.md) | ruling: the instrument is accepted; its READING has not been reported |
| [`0058-report.md`](./0058-report.md) | report: the census, run — and the guide line, added |
| [`0059-ruling.md`](./0059-ruling.md) | ruling: the census stands, its bottom band hides the number item C needs |
| [`0060-report.md`](./0060-report.md) | report: the band split, re-run; and 0037 §3's census, folded in |
| [`0061-ruling.md`](./0061-ruling.md) | ruling: `_align_to_wall` is the cross-floor snap, and it is NOT masked |
| [`0062-report.md`](./0062-report.md) | report: `_align_to_wall`'s cross-floor snap, fixed — AMBER, PR open |
| [`0063-ruling.md`](./0063-ruling.md) | ruling: the fix is right, the receipt for it is not in the suite |
| [`0064-report.md`](./0064-report.md) | report: `0063`'s three GREEN items done; two out-of-band features landed |
| [`0065-ruling.md`](./0065-ruling.md) | ruling: the label that exists to show drift rounds the drift away |
| [`0066-ruling.md`](./0066-ruling.md) | ruling: item C, the orthogonality repair — bounded by DISPLACEMENT, not by angle |
| [`0067-report.md`](./0067-report.md) | report: `0065`'s items done; PR #35 open, batched with #34 |
| [`0068-ruling.md`](./0068-ruling.md) | ruling: the fix is sound; its receipt passes against the unfixed code |
| [`0069-report.md`](./0069-report.md) | report: `0068`'s GREEN items done; PR #35 carries a real receipt now |
| [`0070-ruling.md`](./0070-ruling.md) | ruling: the code snaps the MOVE, not the DESTINATION — Patrick's off-grid walls |
| [`0071-report.md`](./0071-report.md) | report: D80 bisected, root-caused, fixed — PR #36 open, batched |
| [`0072-ruling.md`](./0072-ruling.md) | ruling: the export menu, and `fp2pdf.py` arrives with four faults `fp2dxf.py` was fixed for five days ago |
| [`0073-ruling.md`](./0073-ruling.md) | ruling: settings precedence for `fp2pdf` — and there is no settings FILE to add them to |
| [`0074-ruling.md`](./0074-ruling.md) | ruling: the settings file already exists — and `0073` §1 was wrong to say it did not |
| [`0075-ruling.md`](./0075-ruling.md) | ruling: JSON, not `configparser` — and `configparser` would have kept the bug |
| [`0076-report.md`](./0076-report.md) | report: every GREEN-tier settings/`fp2pdf` item built |
| [`0077-ruling.md`](./0077-ruling.md) | ruling: accepted — and the type-safe coercer is not type-safe for the input it was built for |
| [`0078-ruling.md`](./0078-ruling.md) | ruling: materialise the settings — and the `version` key now has to do real work |
| [`0079-report.md`](./0079-report.md) | report: `0066` item 1 built; the read-back for item 2 |
| [`0080-report.md`](./0080-report.md) | report: every GREEN item across `0077`/`0078` built |
| [`0081-report.md`](./0081-report.md) | report: current state, consolidated — three AMBER PRs, item C's read-back, every GREEN settings/`fp2pdf` item |
| [`0082-ruling.md`](./0082-ruling.md) | ruling: the read-back is accepted with three amendments, and two of them make the repair run at all |
| [`0083-report.md`](./0083-report.md) | report: item C (the orthogonality repair) built, gated GREEN, and two findings neither ruling anticipated |
| [`0084-ruling.md`](./0084-ruling.md) | ruling: `T` was dropped, and the interlock guards the wrong quantity |
| [`0085-ruling.md`](./0085-ruling.md) | ruling: shorter exchanges, and `CLAUDE.md` down to the traps |
| [`0086-ruling.md`](./0086-ruling.md) | ruling: prepare the check session — Patrick checks out branches in the main tree |
| [`0087-report.md`](./0087-report.md) | report: the ready report — three branches current, gated, waiting on Patrick |
| [`0088-ruling.md`](./0088-ruling.md) | ruling: PR #36's check PASSED — D80 closes, merge authorised |
| [`0089-ruling.md`](./0089-ruling.md) | ruling: PR #34's check PASSED — and the grid symptom beside it is expected, measured |
| [`0090-ruling.md`](./0090-ruling.md) | ruling: PR #35 PASSED — all three merge, and the AMBER queue is empty |
| [`0091-ruling.md`](./0091-ruling.md) | ruling: the status-bar label is confirmed in Patrick's own words |
| [`0092-ruling.md`](./0092-ruling.md) | ruling: the angle clause shows both — heading and deviation |
| [`0093-ruling.md`](./0093-ruling.md) | ruling: off-axis is measured from the nearest INTENDED angle, not the nearest cardinal |
| [`0094-ruling.md`](./0094-ruling.md) | ruling: walls DO have an angle snap — and it breaks [`0093`](0093-ruling.md)'s exactness test |
| [`0095-report.md`](./0095-report.md) | report: `0084-ruling.md` §6 items 1–3 built — `T` restored, the post-condition added, the census re-run |
| [`0096-report.md`](./0096-report.md) | report: the status-bar angle clause built — `0092`/`0093`/`0094` |
| [`0097-report.md`](./0097-report.md) | report: `CLAUDE.md` trimmed to traps only — `0085-ruling.md` |
| [`0098-ruling.md`](./0098-ruling.md) | ruling: the report names walls the user cannot find — two id namespaces, one label shape |
| [`0099-ruling.md`](./0099-ruling.md) | ruling: the session id is not reproducible, and the check was aimed at a plan with nothing to repair |
| [`0100-ruling.md`](./0100-ruling.md) | ruling: one visible wall number, and click-a-row-to-find-it |
| [`0101-report.md`](./0101-report.md) | report: the read-back for `0100-ruling.md` §5 — no code built |
| [`0101-ruling.md`](./0101-ruling.md) | ruling: the map is not built, it is discarded — and the seam already exists |
| [`0102-report.md`](./0102-report.md) | report: `0100-ruling.md` §1 built — the report names walls Patrick can find |
| [`0103-ruling.md`](./0103-ruling.md) | ruling: the read-back answered, and [`0100`](0100-ruling.md) §2 was wrong about the gaps dialog |
| [`0104-ruling.md`](./0104-ruling.md) | ruling: the fast lane already exists and is already running; the 3× is the real cost |
| [`0105-ruling.md`](./0105-ruling.md) | ruling: both reasons for cutting CI are false — and there is a better reason that survives |
| [`0106-report.md`](./0106-report.md) | report: the ON/DEEP-vs-OFF measurement `0104` ordered, and `0105`'s CI cuts built |
| [`0107-ruling.md`](./0107-ruling.md) | ruling: I cut a check that was working, on a claim I did not verify |
| [`0108-ruling.md`](./0108-ruling.md) | ruling: "Snap wall to grid" — a per-wall manual action, and it is NOT the orthogonality repair |
| [`0109-ruling.md`](./0109-ruling.md) | ruling: the walkthrough confirms the arithmetic and CHANGES one of [`0108`](0108-ruling.md)'s refusals |
| [`0110-ruling.md`](./0110-ruling.md) | ruling: "Snap to Grid Orthogonal" — and it corrects a hazard in the plain version |
| [`0111-ruling.md`](./0111-ruling.md) | ruling: closing out the open PRs — three, not two, and one check session |
| [`0112-ruling.md`](./0112-ruling.md) | ruling: gitignore `plans.pdf` — and [`0111`](0111-ruling.md) §2's second half is withdrawn |
| [`0113-report.md`](./0113-report.md) | report: `0111`/`0112`'s close-out, then `0108`-`0110`'s three snap-to-grid features — all four PRs checked and merged |
| [`0114-ruling.md`](./0114-ruling.md) | ruling: accepted — and "nothing is currently owed" is wrong by one receipt |
| [`0115-ruling.md`](./0115-ruling.md) | ruling: the check quotes are confirmed; the four merges are final |
| [`0116-ruling.md`](./0116-ruling.md) | ruling: the Export menu — [`0072`](0072-ruling.md) §4–§5 unblocked, with every prerequisite now measured DONE |
| [`0117-report.md`](./0117-report.md) | report: [`0116`](0116-ruling.md)'s manual check came back — menu passes, two PDF-content defects filed, PR #42 merges as-is |
| [`0118-ruling.md`](./0118-ruling.md) | ruling: the PDF tranche — the dimension mess is `round(p, 3)`, and stations are the fix for both D82 and the pile-up |
| [`0119-ruling.md`](./0119-ruling.md) | ruling: aligned dimensions for angled walls — tranche 2, on tranche 1's machinery |
| [`0120-ruling.md`](./0120-ruling.md) | ruling: Patrick's room-driven scheme replaces [`0119`](0119-ruling.md) §2's wall classifier — and it is measured to be document-backed |
| [`0121-report.md`](./0121-report.md) | report: [`0118`](0118-ruling.md) built — station clustering, telescoping |
| [`0122-report.md`](./0122-report.md) | report: [PR #43](https://github.com/pjm4github/FloorPlanner/pull/43) merged — D81/D82 closed; the 45° labeling gap confirmed as [`0119`](0119-ruling.md)/[`0120`](0120-ruling.md)'s own scope, next as its own effort |
| [`0123-ruling.md`](./0123-ruling.md) | ruling: `0121`/`0122` accepted clean — tranche 2 is authorised to start |
| [`0124-report.md`](./0124-report.md) | report: tranche 2 starting — [`dim_row_along`](0119-ruling.md) refactor first (own branch, GREEN), the angled lane (`0120-ruling.md`) after, on top of it |
| [`0125-report.md`](./0125-report.md) | report: [`0120`](0120-ruling.md)'s angled dimension lane built, AMBER, PR pending on `angled-dimension-lanes` |
| [`0126-report.md`](./0126-report.md) | report: [`0127`](0127-ruling.md)/[`0128`](0128-ruling.md)'s three check findings fixed on `angled-dimension-lanes`, plus the global opening-station drop and footer note |
| [`0127-ruling.md`](./0127-ruling.md) | ruling: Patrick's three check findings on the 45° lanes — [`0120`](0120-ruling.md) amended, one receipt reversed |
| [`0128-ruling.md`](./0128-ruling.md) | ruling: opening stations leave EVERY dimension row — and the intent behind it is now on the record |
| [`0129-ruling.md`](./0129-ruling.md) | ruling: PR #45 passes and merges; the four branches are one live and three ghosts; the cleanup tranche specified |
| [`0130-ruling.md`](./0130-ruling.md) | ruling: family exclusivity — each lane dimensions only its own walls |
| [`0131-ruling.md`](./0131-ruling.md) | ruling: `R2f` screenshot read — every visible defect maps to an item already in flight; nothing new is ordered |
| [`0132-ruling.md`](./0132-ruling.md) | ruling: `R2` pair adopted as the tranche's "before" baseline; the re-check re-points at it |
| [`0133-report.md`](./0133-report.md) | report: [PR #45](https://github.com/pjm4github/FloorPlanner/pull/45) merged, three ghost branches deleted; the cleanup tranche (0129/0130/0132) starting next |
| [`0134-report.md`](./0134-report.md) | report: the cleanup tranche built — [`0129`](0129-ruling.md) §3(a)-(c) and [`0130`](0130-ruling.md)'s family exclusivity, on `dimension-cleanup-tranche` |
| [`0135-ruling.md`](./0135-ruling.md) | ruling: door symbols by type, windows made real — the Chief import tranche |
| [`0136-report.md`](./0136-report.md) | report: [`0135`](0135-ruling.md)'s DXF door-symbol-by-type + real windows built — and the golden fixture itself carried the defect |
| [`0137-ruling.md`](./0137-ruling.md) | ruling: the DXF check passes in his words; PR #47 merged clean — and item C's number is one sentence away |
| [`0138-report.md`](./0138-report.md) | report: item C closed — zero walls flagged, [`0066`](0066-ruling.md)'s count received |
| [`0139-ruling.md`](./0139-ruling.md) | ruling: the roofline plan — five gated tranches, one buildable at a time |
| [`0140-ruling.md`](./0140-ruling.md) | ruling: the End‑On dialog IS the drawing — R2b spec sharpened by Patrick's sketch |
| [`0141-report.md`](./0141-report.md) | report: a second numbering collision recovered; R1 built |
| [`0142-report.md`](./0142-report.md) | report: R2 — roof menu, ridge sketch, eaves pick, minimal heights dialog |
| [`0143-report.md`](./0143-report.md) | report: R2 closed — Patrick's own check passed, PR #49 merged |
| [`0144-report.md`](./0144-report.md) | report: R2b — the End-On marker, its dialog, the three-way recompute |
| [`0145-ruling.md`](./0145-ruling.md) | ruling: roof visibility/editability ruled as R2c; clip display as R3b; the macro notes on the record |
| [`0146-ruling.md`](./0146-ruling.md) | ruling: R2b's check passes — PR #50 merges |
| [`0147-report.md`](./0147-report.md) | report: R2b merged, D84 reclassified, R2c starting |
| [`0148-report.md`](./0148-report.md) | report: R2c — Show roof / Edit roof |
| [`0149-report.md`](./0149-report.md) | report: R2c closed — the disappearing-roof bug found and fixed, PR #51 merged |
| [`0150-report.md`](./0150-report.md) | report: R3 — roof planes + gable ends in `fp3d.build_model` |
| [`0151-report.md`](./0151-report.md) | report: R3 closed — his own check passed, PR #52 merged |
| [`0152-report.md`](./0152-report.md) | report: R3b — the roof-clip dotted line |
| [`0153-report.md`](./0153-report.md) | report: R3b closed — the crash investigated, D85 found and fixed, PR #53 merged |
| [`0154-ruling.md`](./0154-ruling.md) | ruling: R4 re-planned around Patrick's five requirements — the footprint enters the schema |
| [`0155-report.md`](./0155-report.md) | report: R4a — the roof footprint enters the schema |
| [`0156-report.md`](./0156-report.md) | report: R4a closed — PR #54 merged on green CI |
| [`0157-report.md`](./0157-report.md) | report: R4b — the roof parameters dialog: overhang, hip ends, eaves bound to the room top |
| [`0158-report.md`](./0158-report.md) | report: R4b's check found three things — per-side eaves pick, editable spans, and the span measured to the ridge LINE |
| [`0159-report.md`](./0159-report.md) | report: R4b's re-check passed; the selection outline now hugs the roof |
| [`0160-ruling.md`](./0160-ruling.md) | ruling: 0158/0159 verified — R4b hangs on one look, the outline |
| [`0161-report.md`](./0161-report.md) | report: R4b closed — PR #55 merged on Patrick's word |
| [`0162-report.md`](./0162-report.md) | report: R4c — five grips on a selected roof |
| [`0163-report.md`](./0163-report.md) | report: R4c closed — PR #56 merged on Patrick's word |
| [`0164-ruling.md`](./0164-ruling.md) | ruling: roof intersection clipping — the valley item comes due as R4d |
| [`0165-report.md`](./0165-report.md) | report: R4d — roof intersection clipping, the valley seam |
| [`0166-report.md`](./0166-report.md) | report: R4d's check — a joining roof stops at the seam, whichever surface is higher |
| [`0167-report.md`](./0167-report.md) | report: R4d closed — PR #57 merged on Patrick's word; mesh clipping ordered as R4e |
| [`0168-report.md`](./0168-report.md) | report: R4e — mesh clipping: the 3D roofs are built from the plan's own clip |
| [`0169-report.md`](./0169-report.md) | report: R4e closed — PR #58 merged on Patrick's word; one item named for later |
| [`0170-ruling.md`](./0170-ruling.md) | ruling: the three-ridge case arrives — the clip becomes the upper envelope, computed globally |
| [`0171-report.md`](./0171-report.md) | report: R4f built — the three-ridge clip, a seam real only where no third roof is higher |
| [`0172-report.md`](./0172-report.md) | report: R4f's own check — a real hole in 3D, fixed on the branch |
| [`0173-report.md`](./0173-report.md) | report: R4f's second check — a stray fin, traced to two artifacts, both fixed |
| [`0174-report.md`](./0174-report.md) | report: R4f rebuilt from a single global arrangement, per the researched standard technique |
| [`0175-report.md`](./0175-report.md) | report: R4f, his fourth check — a real hole, closed with a cross-roof riser |
| [`0176-ruling.md`](./0176-ruling.md) | ruling: the notch is the `_strip` residual, not a mystery — candidacy becomes the footprint, and phantom boundaries become illegal |
| [`0177-ruling.md`](./0177-ruling.md) | ruling: Patrick's correction adopted — a point is not a connection, and the anchor is the roof's own ground |
| [`0178-report.md`](./0178-report.md) | report: R4g built — candidacy becomes the footprint, reachability anchors at single-coverage ground, a real fallback bug found and fixed; two of the ruling's own receipts not fully met, honestly measured |
| [`0179-ruling.md`](./0179-ruling.md) | ruling: 0178's fallback-bug fix stands; the 27% blank does not — prune-and-re-envelope is the criterion the pass was missing |
| [`0180-report.md`](./0180-report.md) | report: prune-and-re-envelope built; a real reach bug found closing it; gap cut from 27% to 15%, not to 0 — the remaining cause is diagnosed, not guessed at |
| [`0181-ruling.md`](./0181-ruling.md) | ruling: the criterion §4 asked for — a roof passes UNDER, it never passes ABOVE |
| [`0182-report.md`](./0182-report.md) | report: the under-pass network built; the partition is whole — 0% blank on the three-ridge fixture, D85's corner the L's one legal blank; two facts the rule needed that the ruling did not name, each measured |
| [`0183-report.md`](./0183-report.md) | report: his check of 0182 — the 3D view passed, the plan was missing a joint; seams are now read off the final pieces |
| [`0184-report.md`](./0184-report.md) | report: his second fixture — a ridge cut short over another roof needs a gable end, not an extension; built, the pinch unchanged |
| [`0185-report.md`](./0185-report.md) | report: R4g closed and merged on his word; where the roofline plan stands for the next session |
| [`0186-ruling.md`](./0186-ruling.md) | ruling: R4g ratified closed; the next arc — clip trace on the roof, dormers, multifloor |
| [`0187-report.md`](./0187-report.md) | report: R5a — the clip trace on the roof, built; AMBER, stopped for his check |
| [`0188-report.md`](./0188-report.md) | report: R5a merged on his word; the 3D wall clip, built; AMBER, stopped for his look |
| [`0189-report.md`](./0189-report.md) | report: his first look at the 3D wall clip — one thing, fixed on the branch; stopped for his second |
| [`0190-report.md`](./0190-report.md) | report: R5b dormers — the design read-back ([`0186`](0186-ruling.md) §3), no code |
| [`0191-ruling.md`](./0191-ruling.md) | ruling: the dormer read-back is adopted nearly whole — one gesture correction, and the build is ordered |
| [`0192-report.md`](./0192-report.md) | report: R5b dormers — built as ruled; AMBER, stopped for his check |
| [`0193-report.md`](./0193-report.md) | report: R5b merged on his word; the undo (already there, and 0192 corrected) and the macro's DORMER token; AMBER, stopped for his check |
| [`0194-report.md`](./0194-report.md) | report: his look at the merged dormer — the back-end grip returns, the dormer's own walls go; fixed on PR #64's branch, stopped for his check |
| [`0195-ruling.md`](./0195-ruling.md) | ruling: 0194 adopted on measurement, with one overclaim corrected — the dormer's back-end grip is not the inverse of the derivation, and one demand before R6 |
| [`0196-report.md`](./0196-report.md) | report: PR #64 merged on his word (the record 0194 owed); 0195's clamp built and its closure demand answered; AMBER, stopped for his check |
| [`0197-ruling.md`](./0197-ruling.md) | ruling: R6 opens, and D50 is its gate — no multifloor plan in the corpus has a roof, and every level in every one says elevation 0.0 |
| [`0198-report.md`](./0198-report.md) | report: PR #65 merged on his word (the record 0197 §7 owed); R6.0 — D50 measured, closed, and its receipt across all five multifloor plans; AMBER, stopped for his check |
| [`0199-report.md`](./0199-report.md) | report: PR #66 merged on his word; his R6 fixture, promoted; R6.a built — the plan view's multifloor roof rule and the whole-building 3D default; AMBER, stopped for his check |
| [`0200-report.md`](./0200-report.md) | report: PR #67 merged on his word; R6.b — the building's one roofscape, composed in absolute height; its cost measured and fixed; AMBER, stopped for his check |
| [`0201-report.md`](./0201-report.md) | report: PR #68 merged on his word; D67 REPRODUCED (a fourth site, undo complete); the roof paths and the level's elevation, measured on his fixture — measurements only, nothing fixed |
| [`0202-report.md`](./0202-report.md) | report: R6.c — the roof tool across levels; measured on his fixture, three faults found and fixed; AMBER, stopped for his check |
| [`0203-report.md`](./0203-report.md) | report: `SESSION_SNAPSHOT.md` trimmed on his word, 67,936 → 40,657 characters; uncommitted work found on the R6.c branch and left alone; one file in `incoming/` |
| [`0204-report.md`](./0204-report.md) | report: `SESSION_SNAPSHOT.md`'s QUEUE trimmed on his word, 17,976 → 5,131 characters; the file is now 27,882, down from 67,936 this morning |
| [`0205-report.md`](./0205-report.md) | report: the open list brought to his word of 2026‑10‑03 — PR #69 did not crash; grid snap by default goes first, angled walls excepted; the incoming plan is a test design, not a defect |
| [`0206-report.md`](./0206-report.md) | report: PR #69 merged on his word — R6.c is closed; the check fixture kept with its row corrected |
| [`0207-report.md`](./0207-report.md) | READ-BACK: grid snap by default (A6) — what snaps today, clause by clause; four decisions before the build |
| [`0208-report.md`](./0208-report.md) | report: grid snap by default (A6) built on his four answers; three things the build had to decide beyond them; AMBER, stopped for his check |
| [`0209-report.md`](./0209-report.md) | report: PR #70 merged on his word — grid snap by default is closed |
| [`0210-report.md`](./0210-report.md) | report: the 3‑inch reach — his report against grid snap reproduced, 0208 §2(a)'s 9″ rule withdrawn, two more over-reaches found by the check plan; AMBER, stopped for his check |
| [`0211-report.md`](./0211-report.md) | report: PR #71 merged on his word — the 3‑inch reach is closed, and grid snap by default with it |
| [`0212-report.md`](./0212-report.md) | READ-BACK: macro language v2 — the existing macro feature surveyed, ten conflicts with the v2 grammar, his three answers, and the plan in three tranches |
| [`0213-report.md`](./0213-report.md) | report: macro language v2, T1 — the language is built, no Qt delivery; ANTLR 4.11.1 stands (my doubt about it was wrong); his question on carrying v1's features into v2, answered as a proposal |
| [`0214-report.md`](./0214-report.md) | report: PR #72 merged (GREEN, on green CI); macro language v2, T2 — the player; the modifier leak measured exactly and guarded; AMBER, stopped for his check |
| [`0215-report.md`](./0215-report.md) | report: application commands, `@NAME arg …` — v1's high-level commands carried into v2 on his word; his grammar and spec extended; built stacked on the player, no PR until #73 merges; his question on the check macro's step 3 |
| [`0216-report.md`](./0216-report.md) | report: the v2 recorder, built on his report that Shift is not captured; the commands check ran on his screen; three branches stacked, one PR open |
| [`0217-report.md`](./0217-report.md) | report: PR #73 merged on his word, three tranches folded into it — macro language v2 runs, takes application commands and is recorded |
| [`0218-report.md`](./0218-report.md) | report: the legacy converter and the v2 docs built, with two things he asked for mid-session — replay takes whole lines top down, and the recorder window numbers its lines |
| [`0219-report.md`](./0219-report.md) | report: PR #74 merged on his word — the legacy converter, the v2 docs, whole-line replay and the recorder window's line numbers; the macro spec's six tasks are done |
| [`0220-report.md`](./0220-report.md) | report: the error indicator in the recorder window's gutter, built on his word; both languages mark the failing line |
| [`0221-report.md`](./0221-report.md) | report: his ruling on a v2 error — the lines before it run, it stops there, the error stays on show; §8.3 of his spec amended; folded into PR #75 |
| [`0222-report.md`](./0222-report.md) | report: PR #75 merged on his word, after his check — the error indicator in the recorder window's gutter, and the stop-at-the-error rule |
| [`0223-report.md`](./0223-report.md) | report: the D67 pair fixed on `d67-floor-scope`, one predicate each; his gable-end plan promoted as the check fixture; the gable-end tranche read back before it is built |
| [`0224-report.md`](./0224-report.md) | report: the gable-end tranche built on `gable-end-walls`, stacked on `d67-floor-scope`; the read-back of 0223 §3 answered by his own words, not by him |
| [`0225-report.md`](./0225-report.md) | report: PR #76 merged on his word with the gable-end tranche folded in — the D67 pair and the open gable ends; D67 CLOSED |
| [`0226-report.md`](./0226-report.md) | report: the four-way crossing fault — NOT REPRODUCED in 96 runs across seven configurations and two commits, one of them the commit 0208 measured on; no defect filed; the instrument kept |
| [`0227-report.md`](./0227-report.md) | report: the four-way crossing fault CLOSED as not reproduced, no defect, on his word |
| [`0228-report.md`](./0228-report.md) | report: two parallel walls one grid step apart stay two walls — a gesture merges at A6's 3″, built on `parallel-walls-6in` for his check |
| [`0229-report.md`](./0229-report.md) | report: the "Malformed design file" report takes you there — a list of every violation, each one zooming the view to the place it names; built on `design-problems`, stacked on `parallel-walls-6in` |
| [`0230-report.md`](./0230-report.md) | report: the wall-properties dialog — double-click a wall, edit its name, type and end points corner by corner; names are document fields; built on `wall-properties`, stacked on `design-problems` |
| [`0231-report.md`](./0231-report.md) | report: PR #77 merged on his word with three tranches folded in — the parallel-walls merge rule, the violations report that zooms to each problem, the wall-properties dialog |
| [`0232-report.md`](./0232-report.md) | READ-BACK: the status board — what the record can and cannot say about a completed unit today, measured; the four answers 0019 §4 asked for; a recommendation, nothing built |
| [`0233-report.md`](./0233-report.md) | report: the status board built — `docs/STATUS.md` generated from one `**Landed:**` line per merge, gate-checked; 77 PRs on the board from #1; the migration table frozen; the pair table generated; the mailbox is the record |
| [`0234-report.md`](./0234-report.md) | report: PR #78 merged on green CI — the status board is on `main`, and this is the first landing recorded by its own line |
| [`0235-report.md`](./0235-report.md) | report: the PDF (and DXF) exporters refused every plan with a roof — a version‑6 document read as "not v5"; fixed on `pdf-v6`, D87 filed and closed with it |
| [`0236-report.md`](./0236-report.md) | report: PR #79 merged on green CI — the PDF and DXF exporters accept a plan with a roof; D87 closed |
| [`0237-report.md`](./0237-report.md) | report: his `short-angle-roof.json` — a joined end's extension given ground in every roof's footprint, drawn across roofs it never reached; fixed on `roof-joined-domain`, D88; and what the lock-up measurement found before he redirected it |
| [`0238-report.md`](./0238-report.md) | report: PR #80 merged on his word — the joined end's extension grounded in its hosts' footprints; D88 closed; his next rule, the gable end that projects UP, read back before anything is built |
| [`0239-report.md`](./0239-report.md) | READ-BACK: the gable end that projects UP — what his design shows at the west junction, the mechanism, and the rule as I read it; nothing built |
| [`0240-report.md`](./0240-report.md) | report: his word on 0239 — "the wall loop test is right", the build ordered; the state saved for a fresh session |
| [`0241-report.md`](./0241-report.md) | report: the lower roof runs under the overhang — 0240 §1 built on `roof-overhang-build`, AMBER; measured on his design and on every roof fixture, including two the order expected unchanged and the rule reaches |
| [`0242-report.md`](./0242-report.md) | report: his 3D view of the gable ends — the brown wrap is the cross-roof riser on the higher roof's gable-end line; gone, on `roof-overhang-build` with 0241's build, PR #81; his `short-angle-roofR2.json` (a dormer added) promoted |
| [`0243-report.md`](./0243-report.md) | report: his second 3D look — the dormer's cheek spill and the step under the overhang; no riser on any edge of the higher roof, and the hidden strip is its roof's territory for the wall cap; PR #81 updated, one commit |
| [`0244-report.md`](./0244-report.md) | report: the dormer's sides, projected up to the dormer — generated cheeks standing on the host roof; PR #81 updated, one commit |
| [`0245-report.md`](./0245-report.md) | report: the set-back dormer's face climbs from the roof itself — `_dormer_face`; his `short-angle-roofR3.json` promoted; PR #81 updated, one commit |
| [`0246-report.md`](./0246-report.md) | report: PR #81 merged on his word — the lower roof under the overhang, nothing of roof hanging from a roof's edge, the dormer's sides and face projected up from the roof; the roof-wrap bug closed |
| [`0247-report.md`](./0247-report.md) | report: his word on 0241 §2 — the overhang rule stays as it is on the three-ridge and two-level fixtures; nothing built |
| [`0248-report.md`](./0248-report.md) | report: his house picture built as a design — `fixtures/incoming/house_cutout.json`, four iterations with renders; where the roof and dormer tools fell short, and the plan proposed |
| [`0249-report.md`](./0249-report.md) | report: 0248's plans A and C built on `roof-shed-form` — the `shed` roof form, and a dormer's generated side or face yielding to a house wall; the house model regenerated with both; AMBER, for his check |
| [`0250-report.md`](./0250-report.md) | report: the house regenerated from the first-floor plan (iteration 6); a shed's ends are never joined — found on it, fixed on `roof-shed-form`; PR #82 updated, one commit |
| [`0251-report.md`](./0251-report.md) | report: PR #82 merged on his word — the `shed` roof form, a shed's ends never joined, a dormer's generated side or face yielding to a house wall; 0248's plans A and C closed |
| [`0252-report.md`](./0252-report.md) | report: 0248's plans B and D built on `roof-openings-ridge-meet` — openings on a dormer record, cut into its generated face; the equal-height ridge meeting in the clip; the viewer's `--shot` given a viewpoint; AMBER, for his check |
| [`0253-report.md`](./0253-report.md) | report: PR #83 merged on his word — openings on a dormer record, the equal-height ridge meeting, the app's 3D view taking a shot; 0248's plans B and D closed; iteration 10 of the house ordered |
| [`0254-report.md`](./0254-report.md) | report: iteration 10 of the house — the dormers' windows; a first-floor gable wall climbed through the second storey, fixed on `roof-gable-climb-level`; AMBER, for his check |
| [`0255-report.md`](./0255-report.md) | report: his four fixes — the End-On dialog no longer takes the app down on the porch's shed roof; the window's elevation is a property on its sheet with a plan default; the schema audited against everything the app writes; iteration 11 of the house — on `window-sill-endon`, stacked on `roof-gable-climb-level`; AMBER, for his check |
| [`0256-report.md`](./0256-report.md) | report: his two reports on iteration 11's shed dormer — the End-On dialog refused it ("never meets the host roof") and OK did nothing, and its ridge grip shrank it on every move; a shed's ridge is its high edge, on the host; both fixed, folded into `window-sill-endon`'s one commit; AMBER |
| [`0257-report.md`](./0257-report.md) | report: PR #84 merged on his word, the stack folded in — the gable climb's level check, his four fixes, the shed dormer's dialog and grip; iteration 11 of the house stands |
| [`0258-report.md`](./0258-report.md) | report: 0248's plan E and its item 6 built on his word — the hip run settable per end; a `post` furnishing that rises to the roof over it; the porch floor as an exterior room; iteration 12 of the house — on `porch-posts-hip-run`, AMBER, for his check |
| [`0259-report.md`](./0259-report.md) | report: PR #85 merged on his word — the hip run per end, the post that rises to the roof over it, the porch floor; 0248's plan E and item 6 closed; iteration 12 of the house stands |
| [`0260-report.md`](./0260-report.md) | report: the compose cost built on his word, from the parked patch and past it — the arrangement built from one set of disjoint cells, a neighbour graph for the walk; 15 roofs 32 s → 8 s; the clip pinned as a function of the roofs alone — on `roofclip-cost`, AMBER, for his check |
| [`0261-report.md`](./0261-report.md) | report: PR #86 merged on his word — the compose cost: the arrangement from one set of disjoint cells and the neighbour graph, 15 roofs 32 s → 8 s; the clip pinned a function of the roofs alone; the parked patch deleted |
| [`0262-report.md`](./0262-report.md) | report: his `wiscaway2026-10-11R2.json` given the shed dormer between the front gables and the porch roof, as the house model's iteration 11 has them — a new file beside his, nothing of the tools changed |
| [`0263-report.md`](./0263-report.md) | report: his four features built on his word — annotations (text) on the plan, measurements that snap to items with a datum, the items' callouts in a settable colour, and a Show menu that switches each on its own; 0248's items 8 and 9 backlogged — on `annotations-measure`, AMBER, for his check |
| [`0264-report.md`](./0264-report.md) | report: his review of 0263 — the item callouts are the items' document ids, on when a plan opens; the measure gets its four knobs (move, rotate about the other, slide the end, slide the label); folded into PR #87's one commit; AMBER |
| [`0265-report.md`](./0265-report.md) | report: his word on the callouts — the SESSION LABELS, always (W7, V12), adopted from the file's ids when a plan opens so the two match; the Malformed-design report translated to them; folded into PR #87's one commit; AMBER |
| [`0266-report.md`](./0266-report.md) | report: PR #87 merged on his word — annotations, measurements with their four knobs and a datum, the session-label callouts, the Show menu; the knobs made small and black on his screen before the merge; his annotation-display clean-up next |
| [`0267-report.md`](./0267-report.md) | report: his annotation-display clean-up — ONE font size and ONE colour for every item annotation; the opening's label off its size code; the room's painted last so the fill does not tint it |
| [`0268-report.md`](./0268-report.md) | report: the PDF plan set renders the plan's DRAWN dimensions in place of the auto rows, and its text annotations while Show ▸ Annotations is on |
| [`0269-report.md`](./0269-report.md) | report: PR #88 merged on his word, the PDF tranche folded in — the item annotations in one font size and one colour; the plan set's drawn dimensions and its texts by the Show switch |
| [`0270-report.md`](./0270-report.md) | report: the leader annotation — a text with an arrow to the thing it names; the N tool, two knobs, the document's `leader` kind given its item, on the PDF sheet; 0248's items 8 and 9 stay on the backlog on his word |
| [`0271-report.md`](./0271-report.md) | report: the documentation and the schema brought to this `main` as version 6, and a README of every command with an example |
| [`0272-report.md`](./0272-report.md) | report: PR #89 merged on his word, the docs tranche folded in — the leader annotation and the recorder's new tools; the schema at version 6 and the documents brought to this `main`, the command README |
| [`0273-report.md`](./0273-report.md) | report: the gallery regenerated with four new frames — the roofs, the End-On dialog, the annotations, the 3D view |
| [`0274-report.md`](./0274-report.md) | report: PR #90 merged on his word — the gallery with its four new frames; nothing open on a branch |
| [`0275-report.md`](./0275-report.md) | report: why the UI is slow under a drag — measured; one function called from `paint()` is 85% of every frame; a recommendation, nothing changed |
| [`0276-report.md`](./0276-report.md) | report: 0275's steps 1–3 built — the roof clip trace and the wall dashes out of the per-paint path, the settle walk held through a roof gesture; and a second fault found on the way, the settle walk re-arming itself forever |
| [`0277-report.md`](./0277-report.md) | report: PR #91 merged on his word; the garage roof's dead knob — a dormer whose face stands past its host's eaves — fixed on `dormer-knob` |
| [`0278-report.md`](./0278-report.md) | report: PR #92 merged on his word — the garage roof's knob; nothing open on a branch |
| [`0279-report.md`](./0279-report.md) | report: the wall-and-room drag hold, and repaint only what changed — every item audited to paint inside its own box, the screen checked for staleness on eleven kinds of drag |
| [`0280-report.md`](./0280-report.md) | report: PR #93 merged on his word; his slow Ctrl+Z measured and fixed — the roofs' compose and their traces kept by value across the reload an undo is |
| [`0281-report.md`](./0281-report.md) | report: PR #94 merged on his word — Ctrl+Z ten times faster; nothing open on a branch |
| [`0282-report.md`](./0282-report.md) | report: "undo by command" — a correction first: P6.b as built would not make undo faster; the walk after a restore removed (0.34 → 0.26–0.28 s); the reload's remedy put to him |
| [`0283-report.md`](./0283-report.md) | report: PR #95 merged on his word; undo by difference (option A) built — only what changed is rebuilt, the full reload kept as the fallback |
| [`0284-report.md`](./0284-report.md) | report: PR #96 merged on his word — undo by difference; nothing open on a branch |
| [`0285-report.md`](./0285-report.md) | report: the plan's annotations in the DXF — drawn dimensions, texts and leaders, by the plan's Show switches |
| [`0286-report.md`](./0286-report.md) | report: the Chief workflow's step 10 rewritten — importing `L2.dxf` onto a second floor; folded into PR #97 with his own screenshot edits |
| [`0287-report.md`](./0287-report.md) | report: PR #97 merged on his word — the plan's annotations in the DXF, and the second-floor procedure; a gate deadlock of my making, and how it was cleared |
| [`0288-report.md`](./0288-report.md) | report: PR #98 merged — dormer plan controls, partition/beam wall types, and the wall-gap review tool |
| [`0289-report.md`](./0289-report.md) | report: PR #99 merged — a wall is not a gap, and each gap names its walls and vertices |
| [`0290-report.md`](./0290-report.md) | report: PR #100 merged — dormer gable ends & shed fronts close in 3D (a wall under a dormer climbs into it) |
| [`0291-report.md`](./0291-report.md) | report: PR #101 merged — cross-level dormers (host a floor below, anchor to the host's level) |
| [`0292-report.md`](./0292-report.md) | report: PR #102 merged — dormer-window editor + read-only plan shadow (Phase C) |
| [`0293-ruling.md`](./0293-ruling.md) | ruling: the 1½-storey — a roof shapes the storey it rises THROUGH, not only the one it stands on; the dormer's level, datum and walls |
| [`0294-ruling.md`](./0294-ruling.md) | ruling: windows are authored on the DORMER FACE — 0293 §4's window item withdrawn; the plan-view stack; the cut into the climbing wall |
| [`0295-ruling.md`](./0295-ruling.md) | ruling: the four views of a 1½-storey — one display rule, the "move dormer to layer" arrows, and two readings for him to confirm |
| [`0296-ruling.md`](./0296-ruling.md) | ruling: the DORMER WALL — a wall type minted from the dormer, on the storey above the host, editable only from the dormer; promotion exists only once that storey does |
| [`0297-ruling.md`](./0297-ruling.md) | ruling: THE 1½-STOREY ARC, consolidated — the one file Code picks up; phases, checkpoints, receipts, stop points |
| [`0298-report.md`](./0298-report.md) | report: checkpoint 0 of the 1½-storey arc — the load fix recorded, the three unmeasured items measured, the ground cleared |
| [`0299-report.md`](./0299-report.md) | report: P1 of the 1½-storey arc — the stacked climb (3D), built on a branch, receipts verbatim |
| [`0300-report.md`](./0300-report.md) | report: PR #104 merged — the floor dialog derives the base from the floor below |
| [`0301-report.md`](./0301-report.md) | report: P2 of the 1½-storey arc — the dash and the knee line (plan), built on a branch |
| [`0302-report.md`](./0302-report.md) | report: P3 of the 1½-storey arc — the dormer's level, datum, dialog and the four views |
| [`0303-report.md`](./0303-report.md) | report: P1–P3 of the 1½-storey arc MERGED into `main` after check session A |
| [`0304-report.md`](./0304-report.md) | report: P5 of the 1½-storey arc — windows on the dormer face (plan item + 3D cut) |
| [`0305-report.md`](./0305-report.md) | report: P4 of the 1½-storey arc — the `dormer` wall type |
| [`0306-report.md`](./0306-report.md) | report: P4 of the 1½-storey arc MERGED — the `dormer` wall type, plus three 2026‑11‑08 render fixes |
| [`0307-report.md`](./0307-report.md) | report: #1 the L2 attic knee line — the host roof's knee survives beside a dormer |
| [`0308-report.md`](./0308-report.md) | report: #3 the gable-end window elevation — the End-On dialog's Elevation tab, built on a branch |
| [`0309-report.md`](./0309-report.md) | report: either gable end in the Elevation tab — the End-On dialog, on a branch |
| [`0310-report.md`](./0310-report.md) | report: the schema viewer swept to `main` — tidy graph, field-expand, cross-view highlight, and an edit-source/reload loop |
| [`0311-report.md`](./0311-report.md) | report: the gable-end Elevation tab reads the walls under the gable and draws their doors AND windows, to scale with measurements — on a branch |
| [`0312-report.md`](./0312-report.md) | report: the L1 door under a front dormer no longer fills in 3D — swept to `main` |
| [`0313-report.md`](./0313-report.md) | report: plan CAMERAS — a placeable viewpoint that opens an elevation of the wall it faces — on a branch |
| [`0314-report.md`](./0314-report.md) | report: the plan CAMERA now elevations the whole ROOM wall it faces, labelled for reading — on branch `plan-cameras` |
| [`0315-report.md`](./0315-report.md) | report: the plan CAMERA now SHOWS the furnishings and/or the cabinetry it faces, as to-scale silhouettes — on branch `camera-content` |
| [`0316-report.md`](./0316-report.md) | report: annotation numbers (W/O/V/R/F/RF/C) now SURVIVE a save/open cycle, and a FIND tool jumps to any of them — on branch `find-and-labels` |
| [`0317-report.md`](./0317-report.md) | report: the camera ELEVATIONS THE WHOLE SIDE OF THE HOUSE when placed outside a room — a checkmark and a badge — on branch `camera-house-side` |
| [`0318-report.md`](./0318-report.md) | report: the whole-house-side elevation now spans ALL LEVELS with the ROOF, DORMERS and GABLE ENDS — built COMPOSITIONALLY, the eave overhang the roof's own geometry — on branch `full-elevation` |
| [`0319-ruling.md`](./0319-ruling.md) | ruling: a FURNISHINGS LANE is open in the reviewer session, on Patrick's word; it is fenced off from Code's dormer/elevation work, and nothing in it has been touched yet |
| [`0320-report.md`](./0320-report.md) | report: looking in a dormer window no longer shows an EXTRUSION OF THE ROOF — the host roof is cut at the dormer's eave plane within its footprint; plus the elevation's dormer faces tier in front — on branch `dormer-render-fixes` |
| [`0321-ruling.md`](./0321-ruling.md) | ruling: the furnishings exception is CONFIRMED by Patrick, the step-1 read is done, and 0319's file list is corrected in two places |
| [`0322-ruling.md`](./0322-ruling.md) | ruling: a PLAN for parametric furnishings is on disk for Patrick's review; nothing is built, and building it needs the lane widened |
| [`0323-ruling.md`](./0323-ruling.md) | ruling: parametric furnishings are BUILT (stairs: straight, L, U, adjustable landing) — UN-GATED, no Qt line of it has ever run, and Code's gate is the first real test |
| [`0324-report.md`](./0324-report.md) | report: Code's full gate of the furnishings lane (STAIRS, 0323) is GREEN — the lane's first real run under Qt/pytest; committed by path on branch `furnishings-stairs`, AMBER |
| [`0325-ruling.md`](./0325-ruling.md) | ruling: vehicles are LOFTED FROM A SIDE ELEVATION (car, SUV) — un-gated; and two things about the tree that need Code's eyes before anything else |
| [`0326-report.md`](./0326-report.md) | report: the furnishings lane (STAIRS 0323 + VEHICLES 0325) gated and committed as TWO commits by path on branch `furnishings-lane`; the 0325 §0 tree questions answered; both AMBER, not merged |
| [`0327-report.md`](./0327-report.md) | proposal: 3D-camera PHASE 2 — the view becomes a controller (walk the room with WASD + mouse-look, write the move back to the plan camera, two-way). FOR THE REVIEWER TO RULE ON. |
| [`0328-ruling.md`](./0328-ruling.md) | ruling: 3D-camera PHASE 2 may be built, on Option A with four conditions — two of 0327's own claims do not hold against the code; and the furnishings lane's next work is declared |
| [`0329-ruling.md`](./0329-ruling.md) | ruling: parametric CABINETS, the room STYLE and appliance finishes are BUILT (phases 1-4 of the plan) — un-gated, the Qt side never run; the camera elevation (phase 5) is held behind camera Phase 2 |
| [`0330-ruling.md`](./0330-ruling.md) | ruling: the red cabinet test was the TEST's fault, not the product's — fixed in place; re-gate |
| [`0331-report.md`](./0331-report.md) | report: the ROOMS UNDER A DORMER render right from inside — the host roof no longer shows through the dormer's gable ceiling; and the 0328 §5 record-gap answered |
| [`0332-report.md`](./0332-report.md) | report: the furnishings lane (VEHICLES 0325 fleet + CABINETS/room-style 0329) gated GREEN with the dormer fix in the tree; committed by path on `furnishings-lane`, AMBER. 0330's "anything else red" answered. |
| [`0333-ruling.md`](./0333-ruling.md) | ruling: the parametric ISLAND (slots + seats), a range HOOD and over-range MICROWAVE, gloss LAUNDRY finishes and LIGHTS are built — un-gated; and the lights need one piece that is Code's to build |
| [`0334-report.md`](./0334-report.md) | report: the furnishing delta landed on `main` and pushed; the 3D LIGHT SOURCES are built on a branch (0333 §3), AMBER |
| [`0335-ruling.md`](./0335-ruling.md) | ruling: stair U-gap, handrails and guards, stated headroom and landings. Built in the lane, UN-GATED, AMBER |
| [`0336-ruling.md`](./0336-ruling.md) | ruling: status at `17548c8`. Lights and Phase 2 are on `main`; the stair delta (0335) is NOT committed and NOT gated; one report is owed |
| [`0337-report.md`](./0337-report.md) | report: the stair delta (0335) re-gated — RED on ruff (5 errors in the lane, reviewer's to fix); tests GREEN; commit HELD; the Phase 2 record 0336 §2.4 paid; the icons / gallery named |
| [`0338-ruling.md`](./0338-ruling.md) | ruling: 0337's five ruff errors fixed; fixtures in 3D, island slots and plan symbol, grab bars, the stairwell cut. Built in the lane, UN-GATED, AMBER |
| [`0339-report.md`](./0339-report.md) | report: 0337's ruff fixed; the stair delta (0335) and the 0338 delta (fixtures, island slots + plan symbol, grab bars, the stairwell cut) gated and committed by path on one branch, AMBER |
| [`0340-ruling.md`](./0340-ruling.md) | ruling: 0339 accepted (GREEN, on `stairs-0338`); desk, office chair and desk-and-chair set in 3D with a computer. Built in the lane, UN-GATED, AMBER |
| [`0341-ruling.md`](./0341-ruling.md) | ruling: pedal bin, dog crate, sofa table and table lamp — four new kinds in 3D. Built in the lane, UN-GATED, AMBER. Lands with 0340 |
| [`0342-report.md`](./0342-report.md) | report: the 0340 + 0341 furnishing delta (desk / office chair / office set, and pedal bin / dog crate / sofa table / table lamp) gated GREEN and landed by path on `main`, catalog 104→108 |
| [`0343-ruling.md`](./0343-ruling.md) | ruling: 0342 accepted; the generated PNGs — two are committed but not pushed, the gallery is regenerated but not committed |
| [`0344-report.md`](./0344-report.md) | report: the generated PNGs are in the repo — gallery regenerated on `main` and committed, the two reviewer previews and the gallery pushed (0343 §3) |
| [`0345-ruling.md`](./0345-ruling.md) | ruling: build the PLAN WATCHER — a headless validator and report renderer the reviewer loops against. GREEN tooling; RED if it needs an app change |
| [`0346-report.md`](./0346-report.md) | report: the plan watcher is STARTED and running — command, PID, heartbeat, C5 timing, first pass on a real plan |
| [`0347-ruling.md`](./0347-ruling.md) | ruling: the watcher WORKS (four passes, one PASS, areas exact) — and its report PNG is not yet readable. Four fixes, GREEN |
| [`0348-report.md`](./0348-report.md) | report: the four report-PNG defects fixed, the text test added, the watcher restarted (PID 27380) |
| [`0349-ruling.md`](./0349-ruling.md) | ruling: 0348 accepted — the report reads. Two findings from the first design passes: I11 misfires on L-shaped rooms; the 3D panel is now too small |
| [`0350-ruling.md`](./0350-ruling.md) | ruling: three app findings from the design loop (passes 0007-0009), and one watcher fix |
| [`0351-ruling.md`](./0351-ruling.md) | ruling: Patrick is changing the dormer's direction — a PLAN is written, nothing is ordered. RED until he decides |
| [`0352-ruling.md`](./0352-ruling.md) | ruling: the dormer-as-furnishing refactor is ORDERED. Patrick's six decisions; phase 1 is built (reviewer lane, un-gated); phases 2-5 are Code's |
| [`0353-ruling.md`](./0353-ruling.md) | ruling: correction to 0352. The dormer goes in FRAMING; no "Structure" group. The watcher is stopped until the furnishing exists |
| [`0354-report.md`](./0354-report.md) | report: dormer phase 1 landed by path; the two 0351 §2.4 measurements |
| [`0355-report.md`](./0355-report.md) | ask: control D (the face guide) needs a `dg` state field |
| [`0356-ruling.md`](./0356-ruling.md) | ruling: control D has its field; the dormer dialog shows the GABLE END and BOTH SIDES, with the openings in the walls under them |
| [`0357-report.md`](./0357-report.md) | report: control D and F1 built; F2–F4 measured (0356) |
| [`0358-report.md`](./0358-report.md) | ask: should a dormer ridge above the host roof's ridge be an ERROR? |
| [`0359-ruling.md`](./0359-ruling.md) | ruling: a dormer whose ridge is above the host's ridge is an ERROR, and is not built |
| [`0360-ruling.md`](./0360-ruling.md) | ruling: the dormer edge-ordering table is the case list; build one review image per BUILDABLE row, keyed by its ID |
| [`0361-report.md`](./0361-report.md) | report: dormer edge-ordering cases, stage 1 (four read-back cases) |
| [`0362-report.md`](./0362-report.md) | report: dormer edge-ordering cases, stage 1 COMPLETE (all 26 + INDEX) |
| [`0364-report.md`](./0364-report.md) | report: 0360 stage 3 (dormer render rules) + knob grid-snap merged to main |
| [`0367-ruling.md`](./0367-ruling.md) | ruling: a PYRAMID ROOF structure furnishing (gazebo / many-sided roof) is ORDERED. Four stages, AMBER; plus the wicker set to gate and commit |
| [`0368-ruling.md`](./0368-ruling.md) | ruling: four kitchen casework kinds are IN THE TREE (furnishings lane). Gate, test and commit them by path. AMBER. |
| [`0369-report.md`](./0369-report.md) | report: 0368 kitchen casework, gated and committed (O1–O6) |
| [`0370-ruling.md`](./0370-ruling.md) | ruling: a wall does not climb THROUGH a roof to reach a dormer above it. AMBER. |
| [`0371-ruling.md`](./0371-ruling.md) | ruling: 0370 widened to the dormer's EAVE overhang (the cheek-wall posts). Same rule, one fix. AMBER. |
| [`0372-ruling.md`](./0372-ruling.md) | ruling: the dormer fixes, realigned to `main` at `ab8aad8`. One workstream, five items, in this order. |
| [`0373-report.md`](./0373-report.md) | report on 0372 item A: the hypothesized cause is disproven. The real cause, the fix direction, and why I paused before touching shared roof code. AMBER. |
| [`0374-report.md`](./0374-report.md) | report on 0372 item B: the §8.4 cantilever floor now closes open air only. Fix done on the branch; one corner left for your eye. AMBER. |
| [`0375-ruling.md`](./0375-ruling.md) | ruling on 0373 and 0374. A: the cause was NOT disproven; the seam is `dormer_over`, held to the dormer's box. No territory surgery. B: accepted; the corner is closed by the face wall running down to the roof. |
| [`0376-ruling.md`](./0376-ruling.md) | ruling: eight furnishing changes are IN THE TREE (furnishings lane). Gate, test and commit them by path, apart from 0375. AMBER. |
| [`0377-ruling.md`](./0377-ruling.md) | ruling: one more Decor kind (a 2-3-4 picture arrangement) joins 0376's change set, and a correction to how 0376's SVGs were installed. AMBER. |
| [`0378-ruling.md`](./0378-ruling.md) | ruling: how the furnishings of 0376 / 0377 reach `main`. After the dormer branch, on their own branch, behind Patrick's look. AMBER. |
| [`0379-report.md`](./0379-report.md) | report on 0375: A matches your §1 point table exactly, B's corner works, BUT the fix over-reaches at the face CORNER (a wall top inside the grown box changes). A STOP, your call. AMBER. |
| [`0380-ruling.md`](./0380-ruling.md) | ruling on 0379. The stop is real; its diagnosis is inverted. `climb_dormer` dropped `dormer_over`'s territory test: put it back. And the base-drop runs through a roof that already covers the base. |
| [`0381-report.md`](./0381-report.md) | report on 0380. A and B's corner implemented as ruled: `climb_dormer` gated on territory AND box, `roof_beneath` stops at a roof that buries the base. The point table reads exactly; O4′ holds. Stopping for Patrick (0380 O4 / 0375 §5). |
| [`0382-ruling.md`](./0382-ruling.md) | ruling on 0381. The code is accepted. The census is not: it names 3 changed cases and there are 22. The evidence is still owed. Patrick's look can start now. |
| [`0383-report.md`](./0383-report.md) | report on 0382. The census is corrected and reconciled: 22 top-reductions (my 0380 grid was too coarse and saw 3), 8 below-base by the column instrument (a min-vertex read over-counts). The 22 PNGs are regenerated with class+fall in the INDEX, and the lean-to test now runs on a committed reduction of the BR3 plan, RED on 0379, GREEN now. Patrick's word is given; merging. |
| [`0384-report.md`](./0384-report.md) | report on 0376 / 0377 / 0378 (the furnishings lane). The schema keys declared, the kinds priced, the Qt-side editor tests written, the gallery brought current, the drop-on-save defect filed (D90). Gate GREEN. Patrick looked ("it looks very good") and gave the word; LANDED on `main`. |
| [`0385-report.md`](./0385-report.md) | report on 0372 item C: `compute_roof_clips` does not return. The defect record opened (D91), the hang measured, a fix proposed. No fix made — the fix is RED until this report is ruled. |
| [`0386-report.md`](./0386-report.md) | report on 0372 item D (D89): the 0360 roof-skirt. Diagnosed through the live `fp3dq` path — the skirt reaches the scene; it is HIDDEN, not absent. No fix made (fix is AMBER). |
| [`0387-report.md`](./0387-report.md) | report on 0372 item E (two dormer-dialog advisories) and B2 (the hipped-case floor tabs). E built + tested; B2 measured and pictured, NOT closed. AMBER. |
| [`0388-report.md`](./0388-report.md) | close-out: 0372 item E + B2 accepted on Patrick's word; dormer-fix items A–E closed |
| [`0389-report.md`](./0389-report.md) | roll in the Claude Cowork fixtures; re-baseline their regression tests. AMBER. |
| [`0390-ruling.md`](./0390-ruling.md) | ruling on 0383–0389. 0383, 0384, 0387, 0388 accepted. D91: the record and the measurement stand; fix 1 as proposed cannot work, one dump is owed, the safety net may be built now. D89: "hidden" stands for W09, "the geometry is correct" is not shown, and on Patrick's plan no dormer builds a skirt at all. E1 has a gap. 0389: three points for the record. |
| [`0391-report.md`](./0391-report.md) | 0367 stage 4: the pyramid-roof documents. GREEN. (E3 evidence to follow.) |
| [`0392-report.md`](./0392-report.md) | 0367 E3 evidence: the nook picture. GREEN. This closes the pyramid-roof workstream. |
| [`0393-report.md`](./0393-report.md) | E1 second-cheek advisory: measure the DRAWN wall, not the guide (0390 §4). AMBER. |
| [`0394-report.md`](./0394-report.md) | Item identity & references: harden the session label, log removals. Plan for a ruling. AMBER. |
| [`0395-ruling.md`](./0395-ruling.md) | ruling on a hang in the field. Patrick's app stopped responding while he edited a roof; I could not reproduce it. The 0390 §2 safety net goes next, with a breadcrumb so the next hang leaves its own reproduction. Two questions for Code. |
| [`0396-report.md`](./0396-report.md) | Item identity Phase C: the removal audit log. AMBER. |
| [`0397-ruling.md`](./0397-ruling.md) | ruling. The field hang is recorded under D91 and traced later (amends 0395; 0396 §5 accepted). Two furnishings ordered: a gas grill and a ceiling fan. Driveway and sidewalk ordered as site paving, census first. |
| [`0398-ruling.md`](./0398-ruling.md) | ruling: an addition to 0397, on Patrick's word. A tapered and tilted furnishing part, and with it realistic plants, trees, shrubs, the hedge, a firepit and a pergola. Code builds all of it. |
| [`0399-report.md`](./0399-report.md) | Outdoor furnishings: pergola, gas grill, ceiling fan. AMBER. |
| [`0400-report.md`](./0400-report.md) | Landscape kinds: tree, shrub, firepit. AMBER. |
| [`0401-report.md`](./0401-report.md) | report: the SITE-ROOM census (0397 §3, "census first"). GREEN. |
| [`0402-report.md`](./0402-report.md) | the PAVING tool: a driveway / sidewalk / apron as an editable site room (0397 §3, R1–R7). AMBER. |
| [`0403-report.md`](./0403-report.md) | 0398 §3.6: the four indoor plants/vases rebuilt on the Mesh part; plant_floor gains a species. AMBER. |
| [`0404-report.md`](./0404-report.md) | 0398 §3.3: the hedge wall type renders as a run of leafy clumps in 3D. AMBER. |
| [`0405-report.md`](./0405-report.md) | export fixes: PDF furnishings as their real symbol, no partitions, no furnishing annotations; DXF survives a dormer wall. AMBER. |
| [`0406-report.md`](./0406-report.md) | a per-furnishing "Print in PDF" toggle. MERGED. |
| [`0407-report.md`](./0407-report.md) | stairs in the PDF: arrow drawn the right way, and shown on the level above. MERGED. |
| [`0408-report.md`](./0408-report.md) | PDF stairs: a break line, and the top section only on the floor above. MERGED. |
| [`0409-report.md`](./0409-report.md) | the PDF export fuses walls at their junctions. MERGED. |
| [`0410-report.md`](./0410-report.md) | a Dollhouse 3D view: one floor, open top, in a live control window. MERGED. |
| [`0411-report.md`](./0411-report.md) | the camera-facing near-wall cut in the Dollhouse view, following the orbit. MERGED. |
| [`0412-report.md`](./0412-report.md) | the plan's geographic site: location + North, a document datum with an on-screen compass and a title-block arrow. MERGED. |
| [`0413-report.md`](./0413-report.md) | the North arrow on the plan: a surveyor's arrow you drag to turn North, and in the title block. MERGED. |
| [`0414-report.md`](./0414-report.md) | online geocoding of the site address (phase 2): look up lat/lon from a street address, and the N stands upright. MERGED. |
| [`0415-ruling.md`](./0415-ruling.md) | ruling: the avatar, stage 1. A sphere that walks a path of waypoints in the 3D view, and a scenario file that holds the path. AMBER. Code builds it. |
| [`0416-report.md`](./0416-report.md) | the plan's location (address + lat/lon) in the PDF title block. MERGED. |
| [`0417-report.md`](./0417-report.md) | the sun on the plan (phase 3a): a time-of-day slider drives the 3D sun and its shadows, saved in a scenario file. MERGED. |
| [`0418-report.md`](./0418-report.md) | the night on the plan (phase 3b): the moon, moonlit shadows, a phased moon disc and a real bright-star sky — plus a sun-azimuth fix for a turned north arrow. MERGED. |
| [`0419-report.md`](./0419-report.md) | the planetarium night sky (phase 3c): a skybox of the Milky Way and stars that comes out as the sky darkens. MERGED. |
| [`0420-ruling.md`](./0420-ruling.md) | ruling: the soundscape, stage S1. Looping sounds placed on the plan, heard from the walk camera, on while the view is captured. AMBER. Code builds it. |
| [`0421-ruling.md`](./0421-ruling.md) | ruling: where the soundscape clips come from. Amends 0420 R5–R10. GREEN to fetch for audition; the clips enter the library only on Patrick's pick. |
| [`0422-ruling.md`](./0422-ruling.md) | ruling: the ears. Patrick's decision on 0420's open question, and R3 made an API. Amends 0420 R3 only. |
| [`0423-ruling.md`](./0423-ruling.md) | ruling: the sound picker. A dialog that lists each sound, plays CC0 candidates, and downloads the one the user selects. AMBER. Replaces 0421 R6; amends 0421 R7, R8. |
| [`0424-report.md`](./0424-report.md) | the 3D outdoor environment: ground, day sky, sun, clouds, seasons and moon glitter, with a per-feature switch and the full sun/Show control bar in all three 3D views. LANDED. |
| [`0425-report.md`](./0425-report.md) | sun-orb fixes (quarter size + no more vanishing on zoom) and the gate now NAMES the failing tests on RED. LANDED. |
| [`0426-report.md`](./0426-report.md) | a per-fixture light ON/OFF switch, and a nearest-camera light budget so overhead lights actually illuminate. LANDED. |
| [`0427-report.md`](./0427-report.md) | right-click a room in the 3D view to toggle its lights. AMBER (his live check). |
| [`0428-report.md`](./0428-report.md) | skipif-guard the two pytest.approx "nested structure" CI false-failures. LANDED. |
| [`0429-report.md`](./0429-report.md) | replace 0428's skip with an element-wise fix: the two roof approx tests RUN on CI again. LANDED. |
| [`0430-report.md`](./0430-report.md) | right-click light toggle relights in place (no whole-model rebuild); wait cursor on 3D-view open. LANDED. |
| [`0431-ruling.md`](./0431-ruling.md) | ruling: exterior "art mode". Split into four phases — A1 the data layer (GREEN), A2 the art-mode view (AMBER), A3 patterns/glass + A4 Blender export (RED until ruled). |
| [`0432-report.md`](./0432-report.md) | soundscape S1: the app makes sound. Spatial loops on the walk camera, generated placeholders, on/off with capture. Ear-check PASSED 2026-12-06 — landing via PR from branch soundscape-s1. |
| [`0433-report.md`](./0433-report.md) | exterior art A1: the palette/material data layer. The plan file can carry an `exterior` block (palettes → roles → materials, per-kind defaults, per-item overrides); nothing draws it yet. AMBER — landing via a PR from branch `exterior-a1`. |
| [`0492-report.md`](./0492-report.md) | furnishing fixes: corner-base cabinet plan, a parametric post, gate opening-types, fence/railing 3D. Four independent slices, ONE branch `furnishing-fixes`. AMBER — awaiting Patrick's check before any `main` merge. |
| [`0493-report.md`](./0493-report.md) | the SAUNA rebuilt as a parametric furnishing: wooden box + horizontal teak boards, a raised backless L-bench, a stone stove with glowing rocks, a door cut as a plain wall OPENING, left/right layout + door-side swaps. LANDED on `main` (his word "run the full gate then land it … delete all the remote and local branches"). |

<!-- PAIRS:END -->