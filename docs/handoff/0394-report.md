# 0394 — Item identity & references: harden the session label, log removals. Plan for a ruling. AMBER.

2026-11-30, Code (Opus). Patrick's request: *"The items I reference should stay
consistent across saves… can we make a short id that never changes once
produced, reference it, and print the current name to search in Find? And a way
to add it to plans that don't have one."* This report states the direction, the
approach, and the measured blast radius, and asks the reviewer to rule on the
one contract it touches before I rewrite the serialization. **Phases A and B
will be built on a branch after (or alongside) this; phase C is deferred.**

## 1. The finding — the stable handle already exists

A plan carries **two numbers per item**, and they behave oppositely across a
save:

- the **raw document id** (`f172`, `w7`, lowercase) is **renumbered by geometry
  at every save** — `design/canonical.py` sorts by position and re-mints
  `f1, f2, …`, so `f172` names a *different* item after any edit that shifts the
  layout. It reads most naturally out of the JSON and is the worst handle to
  quote.
- the **session label** (`F172`, uppercase — the red callout, Edit ▸ Find item,
  the properties "Id" row) is **minted once and persisted across save/open**
  (0316, `floorplanner/labels.py`), exactly the *"persistent uids, minted once,
  stable across edits, macro-addressable"* the V5 plan specced at §P3.1
  (`V5_MIGRATION_PLAN.md`). I confirmed it empirically: moving a furnishing clear
  across a plan and re-saving took its raw id `f1 → f108` while its label stayed
  `F1` (the save grew a `"uid": "F1"` field to carry it); across a no-edit
  round-trip 0 of 111 labels moved.

So the mechanism is not missing. The reviewer's `f172` reference that started
this was the lowercase **raw id**, read from one save of a plan — the one number
guaranteed to drift.

### Already landed (GREEN, on main with this report)

- **Convention** in [`README.md`](README.md): cite the session label, never the
  raw id; with the why and the decode command.
- **`tools/whichitem.py`**: `python tools/whichitem.py <plan>.json f172` → the
  session label to type into Find; `--list` a census; `--json` for the test
  system. Reads the file only; no app, no Qt. It already looks for a stable-key
  field so it keeps working after phase A.

## 2. The gap, and the direction Patrick chose

Two real weaknesses remain:

1. For an item whose raw id already matches its label (`f1`→`F1`), the `uid` is
   **pruned from the file** (`bridge.py::_prune_uids`, to keep fixtures
   byte-identical). Those records carry no stored key — the stable label is only
   *recoverable* (id uppercased), not *present*. Anyone reading the JSON (the
   reviewer, the test system) sees only the volatile `f172`.
2. A furnishing has **no renameable user name** — only a catalog `kind`. Rooms
   and walls have an optional user name; furnishings do not.

**Patrick's decisions** (asked explicitly):

- **Harden the F-label** — keep the session label as the key and *always*
  persist it, so every saved record shows its stable `F172`; add a renameable
  user name.
- **Removal audit log** — when an item is deleted or absorbed by a coalesce,
  record what vanished so a reference that stops resolving has a trail.

## 3. Phase A — persist the label. The contract question.

**The change:** stop pruning, so every record always carries `uid`.

**The contract it touches:** `canonicalize()` (`design/canonical.py`) makes no
mention of `uid`, so under a no-prune serializer the dirty check and the undo
comparison — which canonicalize both sides and compare — would see the added
`uid`s as a difference, and *"opening a v5 file must not dirty it"* (§P1.1,
§P2.3) would break.

**The fix the V5 plan already pointed at.** §P2.3 (line 295): *"define equality
on canonical form … including whichever way P3.1's uid decision goes."* So
**`canonicalize()` strips `uid`** (it is identity metadata, not geometry).
Persisting it then becomes invisible to every canonical comparison: the dirty
check, the undo compare, and `test_round_trip_is_identical_at_the_second_design`
(which compares two in-memory walks of one scene — both carry the same `uid`s
anyway) all stay green.

**Blast radius, measured.** 39 tracked plan fixtures; **4 984 of 5 073 item
records (98 %) would gain a `uid` on save** — effectively the whole corpus. But
that is a *save-format* change, not a test break: with equality defined on the
uid-stripped canonical form, the committed fixtures need **not** be rewritten
(they stay valid uid-less inputs), and only a test that compares *raw serialized
bytes* to a fixture would need moving to a canonical compare. Phase-0 of the
build measures that set exactly and lists each one here before touching it.

**Backfill is then automatic:** any old plan gains `uid`s on every item the next
time it is saved; a one-shot batch tool can pre-stamp a folder of plans.

### The ruling I'm asking for

1. Is **`canonicalize()` strips `uid`** the sanctioned reading of §P2.3's
   "equality on canonical form", or do you want the prune kept and the citation
   problem solved by convention + `whichitem.py` alone (phase A dropped)?
2. OK to **leave the 39 fixtures uid-less** (equality is canonical, so they stay
   valid), rewriting only raw-byte-compare tests — rather than re-baselining the
   whole corpus?

## 4. Phase B — a renameable user name on furnishings

Add a persistent, user-editable `name` to a furnishing (model + v6 schema + the
properties dialog). Rooms and walls already have one; **Find already searches
`name`** (`find.py`), so it is searchable the moment it is stored. No contract
question here — a new optional field, absent on old plans, defaulted empty.

## 5. Phase C — removal audit log (DEFERRED, not in this branch)

Hook the delete and coalesce/weld paths to append what vanished (label, kind,
level, position, cause) to a per-document audit list, with a reader to report
it. Deferred by Patrick's word until A and B land.

## 6. Plan of work

- **Now (this report):** A+B/C direction on the record; convention + reader
  already on main.
- **After the ruling (or alongside):** branch, phase A (canonicalize strips
  `uid`; stop pruning; the raw-byte-compare test set listed and moved), then
  phase B (furnishing name). AMBER — your check before merge.
- **Later:** phase C.
