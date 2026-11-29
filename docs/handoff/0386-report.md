# 0386 — report on 0372 item D (D89): the 0360 roof-skirt. Diagnosed through the live `fp3dq` path — the skirt reaches the scene; it is HIDDEN, not absent. No fix made (fix is AMBER).

2026-11-27, Code (Opus). Answers [`0372-ruling.md`](0372-ruling.md) §4 D. Item D
of the dormer-fix workstream. Tier: *diagnosis GREEN; fix AMBER* — this is the
diagnosis; no `fp3d.py`/`fp3dq.py` change.

## 1. What the ruling asked

> *"Take the first step D89 itself names. For W09 through the live path
> (`fp3dq`), report whether the skirt mesh reaches the scene (entry count, its
> box) and a capture from under the eave. Then say absent or hidden."*

D89's own first step: *"a first step is to confirm whether it is truly absent or
merely hidden at his camera."*

## 2. The skirt reaches the live scene — ENTRY COUNT and BOX

W09 (`docs/evidence/0360-dormer-orderings/W09.json`, `skirt_mode=auto`) through
the live build (`build_model`, furnishings on — a furnishing dormer builds as a
roof regardless of the flag) returns **3 meshes**. `fp3dq` turns a mesh into a
scene entry by exactly one rule — `len(faces) > 0` (`Plan3DQuickWidget`,
fp3dq.py:591, no name/kind filter). All three pass:

| # | mesh | verts | faces | z-range | box (x, y, z) |
|---|---|---|---|---|---|
| 0 | `walls:exterior` | 400 | 600 | 0 → 247 | — |
| 1 | `roofs` (host) | 156 | 232 | 80 → 252 | x 0–360, y −216–144 |
| 2 | `roofs` (**skirt**) | 8 | **12** | **80 → 108** | **x 108–252, y −216–−168** |

**Live scene entries: 3 of 3 meshes.** The skirt is mesh #2 — 12 faces, a real
surface, included. With `skirt_mode=off` the skirt is replaced by a flat
`dormer_floor` (z 107 → 108), confirming the swap. So the break is **not** in the
build → viewer handoff: the skirt mesh is produced and handed to the live viewer.

`fp3dq --check` confirms the full Qt Quick 3D stack resolves here; `fp3dq …
--shot` builds all 844 triangles and loads the QML scene with no error (the
offscreen grab is blank — D77 — so the captures use the Qt-2D painter
`render3d.py`, not a live grab).

## 3. Capture from under the eave, and WHY it is hidden

`docs/evidence/0372-skirt-d89/`: a capture from under the eave
(`B-auto-under-eave.png`), a side elevation (`D-…-sideon.png`), the standard
camera (`A-…-oblique.png`, where the skirt is NOT separately visible), and the
skirt mesh highlighted alone in red, looking down into the dormer well
(`F-skirt-highlighted.png`) — a sloped quad ramping host-fascia → attic floor,
the right shape and direction.

Over the skirt's xy footprint the host-roof surface runs **z 80 → 156**
(measured), so the host roof caps the eave pocket the skirt sits in. From the
standard catalog oblique and from outside the house the skirt is occluded by the
host-roof overhang and the dormer body; it reads only looking down into the well
or up from under the eave.

## 4. Verdict: HIDDEN, not absent

For W09, the skirt mesh is built, non-empty (12 faces), and reaches the live
`fp3dq` scene as one of 3 entries; it sits in the eave pocket under the dormer,
occluded at ordinary cameras. It is **hidden, not absent.** D89 updated with this
diagnosis.

## 5. For the fix (AMBER — not made here)

The geometry is correct and in the scene, so any fix is about VISIBILITY, not the
build. Two threads, left for the reviewer (the fix is AMBER, and §4 D scoped this
to the diagnosis):

1. **Whether Patrick's *real* dormers build a skirt at all.** The skirt is only
   laid for A < C (face past the fascia) with the host eave below the dormer
   floor; the evidence case meets it. If his dormers do not, he sees no skirt
   because none is built — a different question from "doesn't render", and the
   one D89 flagged as a candidate.
2. **If they do build one,** it is still tucked under the host-roof overhang at
   his camera — a draw-order / camera / eave-trim question, to rule before any
   code.

## 6. Scope held

No code changed. Item E (two dialog advisories) is next, B2 (hipped front-corner
floor tabs) riding with it; neither started. W09 is the committed evidence
fixture; no user plan was read for this item.
