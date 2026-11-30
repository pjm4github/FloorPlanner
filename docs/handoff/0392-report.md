# 0392 — 0367 E3 evidence: the nook picture. GREEN. This closes the pyramid-roof workstream.

2026-11-29, Code (Opus). Delivers the last owed piece of 0367 — the E3 nook
picture ([`0367-ruling.md`](0367-ruling.md) §7), the item [`0391`](0391-report.md)
§3 said was next. GREEN: evidence only.

## 1. What E3 is, and why a demonstration

The ruling asked for a copy of `wiscaway-c03-roofA-garage.json` with the nook
reshaped to the bay and an eight-sided pyramid over it, showing "three window
walls under three facets, the rest welded into the main roof." That plan is one
of Patrick's gitignored `fixtures/incoming/` plans — kept out of the repo by
policy, as the reduced `tests/data/dormer_lean_to_face_base_0383.json` fixture
was. So E3 is a **committable demonstration** that reproduces the ruling's exact
geometry with a plain main roof standing in for the house:

- **The bay**, the ruling's polygon exactly:
  `(144,402)(132,390)(132,330)(174,288)(234,288)(246,300)`.
- **The pyramid**: centre `(204,360)`, `sides 8`, `inradius 72`, `eaves 128`,
  `pitch 12`, `rotation 0`. Rotation 0 lands three facet wall-lines on `x=132`,
  on the diagonal `x+y=462`, and on `y=288` — the three outer bay walls (verified:
  each is inradius 72 from the centre, the diagonal within 1/8 in of x+y=462).
- The three facet-aligned bay walls carry **windows**; the house-side facets
  **weld** into a main gable roof placed east of the bay.

## 2. The picture

`docs/evidence/0367-pyramid-roof/E3-nook.png` (built by `make_e3.py`,
`E3-nook.json` beside it, schema-valid v6): the octagonal bay bump-out at the
front, its three outer walls windowed and standing open under three pyramid
facets, and the pyramid's house-side facets welded into the main roof behind.
This is the weld (R4 / stage 3) in the shape the ruling named.

## 3. Status

**The 0367 pyramid-roof workstream is complete** — stages 1–3 + the arc landed
on `main` (`ab8aad8`), the stage-4 documents in [`0391`](0391-report.md), and the
E3 evidence here. Nothing of 0367 remains owed. Out of scope, unchanged: an
irregular-outline roof, truncated tops / lanterns / finials, a dormer on a
pyramid, two pyramids welding, a vaulted ceiling (0367 §7).
