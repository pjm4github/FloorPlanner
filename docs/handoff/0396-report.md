# 0396 — Item identity Phase C: the removal audit log. AMBER.

2026-12-01, Code (Opus). Closes the item-identity workstream begun in
[`0394`](0394-report.md): Phase A persisted the stable session label on every
record; Phase B gave furnishings a renameable name; Phase C — this — records
what *leaves* the plan, so a reference that stops resolving has a trail. Built
on your ruling; AMBER for your check before it lands on `main`.

## 1. What it does

When a **referenceable item** (furnishing, wall, opening, room, roof, camera)
is deleted, its **stable session label** (`F172`, `W7`, …) is appended to a
per-document **removal log**, with its kind, floor, last position, and cause.
The log is written to the saved file, read back on open, and reported two ways:

- **In the app:** Edit ▸ **Removed-item log…** lists what has left the plan.
- **From a file:** `python tools/whichitem.py PLAN.json F172` now answers
  *"F172 was REMOVED (delete) — no longer on the plan"* when a quoted label is
  gone, instead of "no match". `--list` prints the log after the live census.

So the two halves of the identity problem now both have an answer: *which item
is this across saves* (the label, Phase A) and *what became of it* (this log).

**An on/off switch** (Patrick's ask): **File ▸ Settings ▸ "Log removals"**, a
plan setting `log_removals` (default ON), saved with the file. Off stops new
entries; the ones already recorded are kept. (`DEFAULT_SETTINGS`, bumped to
`SETTINGS_VERSION` 4 with the `_migrate_v3_to_v4` row and the fingerprint pin;
schema `settings.log_removals`.)

## 2. The design decision you ruled

The log lives in **`snapshot()`** — the payload undo and the dirty flag are
defined on — so **undo rewinds it**: delete `F5` and the log gains an entry;
Undo brings `F5` back and the entry is gone; Redo restores it. The trail names
only what is **NET gone**, and never an item currently on the plan. (You chose
this over an append-only file-only log that would survive undo.)

Mechanically the log is side-state on the window (its items are gone from the
scene), emitted by the scene-walk into `snapshot()`/`design_document()` and
re-asserted from the restored snapshot on every undo/redo. It rides through
`canonicalize()` and `strip_labels()` untouched (both operate only on the known
record lists), and it references the **stable label**, which canonicalize never
renumbers — so the trail stays legible across saves.

## 3. Blast radius

A new **optional** top-level `removals` block (schema `$defs/removal`; the
`Design` model gained a RAW `removals` field). Absent on any plan nothing was
removed from, so **no fixture changes** and no existing plan gains the block or
dirties. New tests: `tests/test_removal_log_0394.py` (7) — the log on delete,
undo rewinds / redo restores, the save/open round trip, a wall logging itself
and each of its openings, the clean no-removals case, `whichitem` resolving a
removed label, and the reader. Gate GREEN.

## 4. The one scope question for your ruling

I hooked the **delete path** (`delete_selected`) — the clear, high-value case
where a labelled item vanishes by a user's action. I did **not** hook the
**coalesce/weld** path, and want your call before I do:

- `coalesce_outline_corners` (Edit ▸ Coalesce all walls now, and auto-coalesce)
  removes **corners** — vertices. Phase A deliberately treated a corner as *not*
  the handle a reference quotes (vertices were excluded from label persistence
  for exactly this reason), so logging corner removals would fill the trail with
  `V`-labels nobody cites.
- The same action also **merges collinear walls**, and a merged-away wall *did*
  carry a `W`-label. Logging that is worth doing, but the merge happens deep in
  the geometry and identifies walls by position, not label — a separate, more
  invasive hook than the delete path.

**My recommendation:** log the auto-merge's absorbed **walls** (cause
`coalesce`) in a follow-up, and leave **corners** out (they are not
referenceable handles). If you want corners logged too, say so and I will widen
the kinds the log accepts.

## 5. Answer to [0395-ruling](0395-ruling.md) order 3 — the roof-delete hang question

**Was the removal-log code live in the tree at 10:50?** Yes — it was uncommitted
in the working tree you run `FloorPlanner.py` from while I built Phase C. This
landing fixes that (0395 §3.4 / 0397 §1.3): this report and the rulings on
`main`, the Phase C code committed on branch `removal-audit-log` (0084-ruling
§4). Until this commit the branch tip equalled `main` and the files were still
modified in your tree — exactly what 0397 §1.3 flagged.

**Can deleting a roof loop or block in the removal-log code?** No, measured.
`_log_removal(roof)` reads only a roof's **cached** bounds (`sceneBoundingRect`
→ `boundingRect` → `self._bounds`, united with the cheap ridge-callout rect) and
a minted label; it never calls `roofclip.compute_roof_clips` (the D91
non-convergent path) or any clip compose. A timed delete of a roof: **1.17 ms,
zero `compute_roof_clips` calls.** Pinned by
`test_removal_log_0394.py::test_deleting_a_roof_logs_it_without_composing_clips`.

**And it was not even on your path:** the log hooks `delete_selected` only, and
you were **modifying** the porch roof, not deleting it — so the hook never ran.
The hang points at the ruling's candidate 1 (D91: a mid-edit state
`compute_roof_clips` does not return on), not the removal log. The breadcrumb
(order 1) and the 0390 §2 safety net (order 2) are the right next step; they go
ahead of any further 0394 phase, as ordered.

## 6. Your AMBER check

In the running app: place a few items, note a label (the red callout, e.g.
`F3`), delete it, and open Edit ▸ **Removed-item log…** — it should list `F3`
with its kind and position. Save, reopen, open the log again — the entry is
still there. Press Undo after a delete — the item returns and the log entry
goes with it.
