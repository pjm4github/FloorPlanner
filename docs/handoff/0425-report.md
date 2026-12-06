# 0425 — sun-orb fixes (quarter size + no more vanishing on zoom) and the gate now NAMES the failing tests on RED. LANDED.

2026-12-05, Code (Opus). Follow-up to [`0424`](0424-report.md) (the 3D outdoor
environment). His two bug reports on the sun orb, with app screenshots:
**(1)** "The SUN is too large. The radius needs to be 1/4 the radius currently
being used." **(2)** "As soon as I move the viewing angle or zoom, the sun
dissappears. The sky still changes colours correctly … but the sun is gone."
Plus, from the earlier CI thread: the Linux CI runner shows **2 false failures**
the gate's census hides the names of — he asked me to "shut off the failing test
on Github." On `main`, single commit; builds on 0424. **AMBER — his check below.**

## 1. The sun orb — a quarter the size

`scene.qml` — the orb's screen size was `ss = sunR * 0.0028`; now `sunR * 0.0007`
(exactly a quarter). It reads as a sun disc among the clouds, not a bauble.
(The moon disc, `ms = moonR * 0.0009`, is left as-is — he only flagged the sun,
and at the new sun size the two now read about the same angular size, which is
right.) Verified by render at normal zoom.

## 2. The sun vanished on zoom — a far-plane clip

Reproduced headlessly at a build-time `zoom=10`: the sun (a sphere at
`cfg.distance * 12` from the scene centre) disappeared while the clouds
(`distance * 9`) barely survived. Cause: **`clipFar` was a FIXED
`cfg.distance * 20`.** The wheel-zoom `OrbitCameraController` drives the camera
OUT along its view axis; once the camera-to-sun distance (camera distance +
`distance*12`) passes `distance*20`, the sun falls BEHIND the far plane and is
clipped — while the sky (a depth-less background) stays, which is exactly the
"sky still changes, sun gone" he saw. The moon (`distance*12`) and clouds
(`distance*9`) had the same latent bug.

Fix: **`clipFar` now follows the live camera distance** —
`Math.hypot(orbitCamera.y, orbitCamera.z) + cfg.distance * 14`. Reading the
camera's own `y`/`z` tracks whatever the controller sets for zoom, so the far
plane always sits well beyond the sky bodies (`+14` clears the `distance*12`
sun at any camera distance). Verified: the same `zoom=10` render now shows the
sun. The first-person camera's `clipFar` was bumped `distance*20 → distance*26`
so a sky body stays in frame from the far edge of the ground plane too. No
change to the scene's near-depth precision (the building sits near the origin;
only the far plane moved).

## 3. The gate now NAMES the failing tests on RED

`tools/gate.py` captured pytest's output and printed only its census line
(`N passed, M failed`), so a RED run never said WHICH tests fell — the two
Linux-only CI failures were invisible in the CI log to BOTH of us, and they pass
here on Windows (even under offscreen), so they can't be reproduced locally to
find the names. The gate now runs pytest with `-rfE` (its one-line
`FAILED file::test - …` / `ERROR …` summary) and, on any RED mode, echoes those
lines under that mode's census. It changes NOTHING about the GREEN/RED verdict
or the census reconciliation (the summary-line scan ignores the `FAILED`/`ERROR`
lines — they carry no `\d+ failed` count); it only makes a failure diagnosable.
This is the enabling step for shutting the two false failures off: the next CI
run on this commit will print their names, and a follow-up will `skipif`-guard
exactly those two for the CI environment. Full gate GREEN here (3043 passed).

## 4. His check

Open a sited plan's "3D View…", drag to a time the sun is up, and spin the wheel
to zoom right out — the sun stays put (it used to vanish), and it is a quarter
its old size. Everything else of 0424 is unchanged. (The CI names land in the
log of this push; the actual skip is the next, separate change.)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
