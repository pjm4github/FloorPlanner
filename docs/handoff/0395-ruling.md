# 0395 — ruling on a hang in the field. Patrick's app stopped responding while he edited a roof; I could not reproduce it. The 0390 §2 safety net goes next, with a breadcrumb so the next hang leaves its own reproduction. Two questions for Code.

2026-12-01 (11:02 local), reviewer session. Read: `main` at `caeb40f` plus the uncommitted
edits in the tree; `wiscaway2026-11-30r2.json` (Patrick's save, read, never
written). I cannot run the app. This is not a ruling on 0391–0394.

## 1. What happened

2026-12-01, about 10:50 local. Patrick was modifying the porch roof in front of
the BR3 bump-out in `wiscaway2026-11-30r2.json`. The process ended with exit
code `0xCFFFFFFF` — Windows closing a window that had stopped responding. A
hang, not a crash. He ran `FloorPlanner.py` from the repo's working tree.

## 2. What I measured, and what I did not find

- `r2` as saved builds: roof records alone (what `sync_roof_clips` composes)
  0.3 s; with the dormers (what `fp3d` composes) 3.7 s.
- About 70 edits of that roof, each run both ways with an 8 s limit, all
  return: its right end at x 940…980, its left end at 384…540 (501 puts the
  entry gable's ridge end on its ridge line), high edge 108…140 and y 774…810,
  depth 60…156, and a second shed or gable at the bump-out front, with the
  porch roof left long or cut back to x = 792.

**Not reproduced. The cause is not established.** Two candidates:

1. D91 — the state he passed through mid-edit is one `compute_roof_clips`
   does not return on. The saved file is not that state.
2. The tree he ran was not a committed one. `mainwindow.py` differs from
   `caeb40f` by 92 lines (the removal log), and those lines touch deleting a
   roof (`_log_removal(it.roof, "delete")`).

## 3. Orders

1. **Breadcrumb (GREEN).** Before a compose that misses the memo in
   `sync_roof_clips`, and before the clip in `fp3d`, write the roofs being
   composed (their records and elevations) to one scratch file outside the
   repo; remove it on return. A hang then leaves the reproduction on disk.
   Report the cost per compose in ms; it must not be on the memo-hit path.
2. **The 0390 §2 safety net is next**, ahead of further 0394 phases. All four
   conditions of 0390 §2 stand. Patrick has now lost an editing session to a
   hang.
3. **Answer in the next report:** was the removal-log code live in the tree at
   10:50, and can deleting a roof, or one end of one, loop or block in it? Add
   the test either way.
4. **Record discipline.** Patrick runs the app from this tree. Uncommitted
   edits on `main` mean he may be running code no commit names. Work on a
   branch in a separate worktree, or say why not.

## 4. Patrick, if it happens again

Run under the PyCharm debugger; when the window freezes press Pause and copy
the Frames list. One screenful says whether it is in `roofclip`. Or tell me
what was dragged or typed, and to what value.
