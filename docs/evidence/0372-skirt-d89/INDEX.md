# 0372 item D — D89: does the W09 roof-skirt reach the live scene? (absent vs hidden)

Evidence for [D89](../../defects/0089-the-0360-roof-skirt-does-not-render-in-the-app.md)
and [`handoff/0386-report.md`](../../handoff/0386-report.md). 0372 §4 D ordered:
*"For W09 through the live path (`fp3dq`), report whether the skirt mesh reaches
the scene (entry count, its box) and a capture from under the eave. Then say
absent or hidden."*

## Verdict: HIDDEN, not absent

The S° roof-skirt mesh **is built and reaches the live viewer.** It is occluded
at ordinary cameras — it sits in the eave pocket under the dormer, beneath the
host-roof overhang.

## Does it reach the live `fp3dq` scene? Yes

W09 (`docs/evidence/0360-dormer-orderings/W09.json`, `skirt_mode=auto`) builds
**3 meshes**, and `fp3dq` turns a mesh into a scene entry with exactly one rule —
`len(faces) > 0` (`Plan3DQuickWidget`, fp3dq.py:591). All three pass:

| # | mesh | verts | faces | z-range | reaches live scene |
|---|---|---|---|---|---|
| 0 | `walls:exterior` | 400 | 600 | 0 → 247 | yes |
| 1 | `roofs` (host) | 156 | 232 | 80 → 252 | yes |
| 2 | `roofs` (**SKIRT**) | 8 | **12** | **80 → 108** | **yes** |

**Live scene entries: 3 of 3.** The skirt is mesh #2: box x[108, 252]
y[−216, −168] z[80, 108] — present, non-empty, included. With `skirt_mode=off` it
is correctly replaced by a flat `dormer_floor` (z 107 → 108). So the break is
NOT in the build → viewer handoff.

`fp3dq --check` reports the full Qt Quick 3D stack resolves on this machine, and
`fp3dq … --shot` builds all 844 triangles and loads the QML scene without error
(the offscreen grab itself is blank — D77 — which is why the captures below use
the Qt-2D painter, `render3d.py`, not a live grab).

## Why it is hidden

The host roof overhangs the skirt. Over the skirt's footprint the host-roof
surface runs z 80 → 156 (measured), so it caps the eave pocket the skirt sits in.
From the standard catalog oblique and from outside the house the skirt is
occluded by the host-roof overhang and the dormer body; it reads only when you
look down into the dormer well or up from under the eave.

## The captures

- **`A-auto-standard-oblique.png`** — the standard camera (azim −60, elev 25).
  The dormer shows; the skirt is not separately visible (tucked in the pocket).
- **`B-auto-under-eave.png`** — from under the eave (azim 120, elev −22): the
  skirt surface shows in the pocket.
- **`D-auto-skirt-sideon.png`** — side elevation (azim 90): the dormer projects;
  the skirt sits under it.
- **`F-skirt-highlighted.png`** — the skirt mesh alone, in RED, looking down into
  the dormer well (azim −25, elev 48): a sloped quad ramping host-fascia → attic
  floor, correct shape and orientation.
- **`highlight_skirt.py`** — the painter for F (builds W09, finds the low `roofs`
  mesh, draws it bright over the faint host roof + walls).

## For the fix (AMBER, not done here)

The geometry is right and in the scene, so a fix is about VISIBILITY, not the
build. Two open threads, for the reviewer: (1) whether Patrick's *real* dormers
meet the A < C + host-eave-below condition that builds a skirt at all (the
evidence case does); (2) if they do, the skirt still being tucked under the
host-roof overhang at his camera — a draw-order / camera / trim question.
