# 0388 — close-out: 0372 item E + B2 accepted on Patrick's word; dormer-fix items A–E closed

2026-11-29, Code (Opus). Records Patrick's acceptance of the item E advisories
and the B2 corner carried in [`0387-report.md`](0387-report.md), closing the
0372 dormer-fix workstream ([`0372-ruling.md`](0372-ruling.md) §4). No code
change here — this is a record only.

## 1. What was checked

0387 landed item E as [PR #117](https://github.com/pjm4github/FloorPlanner/pull/117)
(merge commit `90a49f7`), AMBER, pending Patrick's two-part §6.2 check:

1. **The two dialog advisories.** E2 (`dormer.anchor_off_host`) read live on
   `readback-BR3-dormer-rake12.json` — F129 (entry gable) 5.65 in, F131 (west
   shed) 6.89 in above the host. E1 (`dormer.second_cheek`) read on the committed
   demo `docs/evidence/0372-dialog-e-b2/e1-e2-demo.json` (20.75 in each side,
   plus E2 +6 in).
2. **The B2 corner** — the two §8.4 floor tabs that hang past the hips on the
   hipped case (pictured in `docs/evidence/0372-dialog-e-b2/`).

## 2. Patrick's ruling

His word, 2026-11-29: **"Item 1 and 2 check out OK."**

- **Item E advisories — confirmed.** The two ADVISORY findings read correctly in
  the dialog; no change.
- **B2 — ruled: accept as-is (leave the tabs).** Of the 0374 §4 options (leave,
  drop the face wall to the hip, triangular infill, trim the §8.4 floor to the
  hip edge), the current behaviour stands. No code change.

## 3. Status

**0372 dormer-fix items A–E are CLOSED and accepted.** Item E is on `main`; B2 is
ruled with no fix required. The merged branch `dormer-dialog-advisories-0372` was
deleted (remote + local). Nothing of 0372's dormer-fix set remains open.

Out of scope, unchanged: dormer meeting dormer on the west side (0372 §5); item C's
`compute_roof_clips` fix stays RED pending a ruling on [`0385-report.md`](0385-report.md);
item D's skirt-occlusion fix stays AMBER ([`0386-report.md`](0386-report.md), D89
open). Owed elsewhere: 0367 stage 4 docs + E3 evidence.
