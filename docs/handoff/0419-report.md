# 0419 — the planetarium night sky (phase 3c): a skybox of the Milky Way and stars that comes out as the sky darkens. MERGED.

2026-12-05, Code (Opus). His words across the session: he couldn't see the 3b
stars, asked for a "real planetarium view … where the Milky Way, Sirius, Vega,
Big Dipper etc are visible … they should come out as the sky darkens," in the
existing walk/3D view, generated (no external image). Then: "Calibrate the
orientation then land it as 0419," and when offered true-position dots vs the
prettier skybox, chose **the skybox**. Phase 3c of the sun / time-of-day study
(3a = day sun 0417, 3b = night moon/stars 0418). Report on `main`; the code
rides branch `sun-study-0419` (`213c3e1`), merged locally. Builds on 0418.

## 1. The sky is a native skybox light probe

`floorplanner/sky_texture.py` (NEW, pure / numpy) generates an equirectangular
sky image (`floorplanner/viewer/sky_equirect.png`, 2048×1024, a generated asset):
a soft **Milky Way band on the REAL galactic plane** (`galactic_latitude` via the
J2000 galactic pole, broken up by procedural clumps and brightened toward the
galactic centre), a **real-catalog star field** (`stars.CATALOG` at true RA/Dec,
sized/whitened by magnitude), and a **faint procedural fill**. `scene.qml` maps
it as a **`SceneEnvironment` SkyBox light probe** (not a mesh): `backgroundMode`
switches to `SkyBox` when `sky.starBrightness > 0.01`, `probeExposure` rides the
star brightness (the dusk fade), and `probeOrientation` wheels the sky with the
site's sidereal time. The probe's `source` is empty by day, so the plain 3D view
never loads the texture; there is no geometry, so nothing heavy runs on the
render thread.

`sky.py` gains `dome_quaternion(lat, lon, north, when)` — the sky's true
orientation, solved to match `star_scene`'s own placement — and `SkyState.dome_
quat`; `fp3dq`'s `Sky` bridge exposes `domeQuat`/`domeEuler` (the probe is
oriented by euler angles). `mainwindow` carries the quaternion in the sky tuple
and no longer places discrete star dots (`_star_dots` → `[]`).

## 2. The crash that ate the session — a 9-vs-10 arity bug, not the GPU

Wiring any night sky (a textured sphere, a plain sphere, the skybox, even
discrete dots) crashed his real app on opening the night view: `exit 0xC0000409`.
It reproduced on none of my headless renders — which run on **his** machine, same
GPU/Qt. The cause was not the GPU or the sky: the widget-level live `set_sky` had
**9** parameters, but `mainwindow._sky_tuple` now sends **10** (the orientation).
`_apply_sun_live` → `set_sky(*10-tuple)` raised a `TypeError` inside a Qt slot,
and **PyQt turns an unhandled slot exception into a HARD ABORT with exit
`0xC0000409`** — the same code as the render-thread "freed geometry" crash the
codebase already knew, which is what misdirected the whole hunt. Headless never
hit it because it sets the sky at CONSTRUCTION, never through the live `set_sky`.
Fixed: `set_sky` takes the full tuple. Regression test (§4) builds the REAL
widget — the window tests stub it, which is exactly why this slipped.

## 3. An honest limit on the orientation

The sky fades in as it darkens and wheels with the clock, and the astronomy
(sidereal time, the galactic plane) is correct. But the light-probe's own
orientation convention resists calibration, so the Milky Way and constellations
are **not arcminute-aligned to true star positions** — they move correctly and
read as a real sky, but Sirius/Vega/the Dipper are not guaranteed to be exactly
where they truly are. He chose the skybox knowing this (the alternative, offered
and declined, was a discrete-dot sky that IS in true positions but draws the
Milky Way as a dot-band). Exact alignment is a later refinement.

## 4. Tests

`tests/test_night_window_0418.py` gains `test_live_set_sky_accepts_the_full_sky_
tuple`: it builds the REAL `Plan3DQuickWidget` (not the stub) and pushes the full
10-field tuple + a star list through the live `set_sky`/`set_stars`, so the arity
bug cannot recur. The 0417/0418 suites stay green. Gate: full, GREEN (3039
passed).

## 5. His check

Open a sited plan's 3D / Dollhouse view, set a night time, and orbit up: the
Milky Way and a full star field come out as the sun sets and wheel as the time
slider moves; by day the sky is the plain blue-white and the texture never loads.
The plain "3D View…" is unaffected. 3c's remaining asks — a rendered ground /
horizon with seasonal prairie grass, moon glitter, a daytime blue sky with
cumulus, a sun orb and an orange dusk — are a separate environment phase, not in
0419.

---

**Mailbox picked up with this landing (not 0419's work):** the reviewer's
soundscape rulings [`0420`](0420-ruling.md)–[`0423`](0423-ruling.md), written in
a parallel session on 2026-12-05, were sitting untracked in `docs/handoff/`; they
are committed here (on his word) so the board matches. They are AMBER tasks for
Code and are unrelated to the night sky.
