# 0422 — ruling: the ears. Patrick's decision on 0420's open question, and R3 made an API. Amends 0420 R3 only.

2026-12-05 (15:50 local), reviewer session. 0420 §1 left one question to
Patrick: ears on the walk camera now, or held for the avatar. His answer,
2026-12-05: *"The ears on the walk camera is perfect as long as we have a
path to make the Avatar hold the ears (through a calling API)."*

**Settled: the ears are on the walk camera in S1.** 0420 no longer waits on
him for this. 0415's *"the ears are on the avatar"* is not withdrawn; it is
what this API is for.

## The rules (replace 0420 R3)

- **R3a The soundscape does not know what a camera is.** Its public listener
  call takes a pose and nothing else: plan x, y (inches), ear height, heading,
  pitch, level. It imports nothing from the camera, the walk bridge or
  `mainwindow`.
- **R3b Who holds the ears is one setting on the soundscape**, a named
  holder. S1 has one holder, the walk camera, wired where the walk step is
  wired (`mainwindow.py:1511`). A second holder is added by calling the same
  API, with no change inside `soundscape.py`.
- **R3c On and off go through the same door.** `activate()` / `deactivate()`
  are public and are called by the holder (in S1, capture and release). The
  avatar's Play and Stop can call them later.
- **R3d Not built now:** the avatar as a holder, any UI to switch holders.
  Those wait for 0415 stage 1 and a ruling.

## Receipt (added to 0420 §4)

10. A named test that drives the listener from a **stand-in holder that is
    not the camera** — a scripted pose sequence, as the avatar will be — and
    shows the same engine poses as the camera path for the same plan points.
    And the import check: `soundscape.py` imports no camera or window module.

No new check for Patrick.
