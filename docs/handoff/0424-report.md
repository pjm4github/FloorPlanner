# 0424 — the 3D outdoor environment: ground, day sky, sun, clouds, seasons and moon glitter, with a per-feature switch and the full sun/Show control bar in all three 3D views. LANDED.

2026-12-05, Code (Opus). His words: after the planetarium ([`0419`](0419-report.md)),
"start the environment phase" — a rendered ENVIRONMENT in ALL 3D views: PRAIRIE-
GRASS ground (green summer / white-snow winter), MOON GLITTER at night when the
moon is up, a DAYTIME blue sky with CUMULUS, a SUN ORB, an ORANGE dusk. Mid-way
he added, verbatim: **"make sure to include a switch to shut off each feature in
the 3D view. Also add the full control set to the ordinary 3D view and to the
Camera 3D view."** Then: "land it as 0424." Phase after 3a/3b/3c of the sun study.
On `main`, single commit; builds on 0419. **AMBER — his check below.**

## 1. The environment

`floorplanner/ground_texture.py` (NEW, pure / numpy, a sibling of `sky_texture`)
generates four committed viewer textures — `grass_summer.png`, `grass_winter.png`
(512² SEAMLESS value-noise terrain), `clouds.png` (a soft cumulus puff on
transparent), `glitter.png` (a sparse cool-white speck field). `build_default`
writes all four; they are generated assets, never hand-edited.

`scene.qml` adds, under the one `View3D`:
- **Ground** — a large `#Rectangle` at `cfg.groundY` (= `-ctr[2] − 8`, so the L1
  floor stands 8″ proud of the terrain; self-adjusts per model/view), grass
  `baseColorMap` tiled, lit, `receivesShadows`. Reaches a horizon, day and night.
- **Day sky + SUN ORB** — blue `_DAY_SKY`; the orb an emissive `#Sphere` (NOT a
  CustomMaterial quad — that had a dark-centre bug) at the sun's true aim,
  warm-white high → deep-orange low, setting at the horizon (the dusk).
- **CUMULUS clouds** — 16 camera-facing `clouds.png` billboards at pseudo-random
  sky spots; they darken to night by a baseColor fade (see §2).
- **Seasons** — `SkyState.snow` (`sky.py`, true for Dec–Feb) switches grass to
  the snow texture and the glitter to its snow off-colour.
- **MOON GLITTER** — a `glitter.png` plane just above the grass, shown as a fine
  moonlight sparkle at night (see §2).

## 2. The teardown trap that shaped every env layer

Wiring the glitter crashed the gate: a silent native `0xC0000409` that aborted
the NEXT widget to build (so it surfaced cross-test, and the gate runs the whole
suite in one process). Root cause, isolated by bisection: **a large textured
ground-overlay plane / billboard that is NON-DRAWING at build time corrupts Qt
Quick 3D teardown.** "Non-drawing" = `visible:false`, `opacity<1`, `alphaMode:
Blend`, an empty/all-discarded texture, OR a `Repeater3D` count thrashed by a
fast-varying binding. The small sun/moon DISCS hide via `Node.visible` safely —
they are tiny spheres; a big ground plane cannot.

So every env layer is built **always-drawing**, and its switch is never a
visibility/opacity binding:
- **Glitter** — alpha-tested (`Mask`, an opaque-pass cut-out) so it always draws;
  on/off is a `Repeater3D` COUNT (`env.showGlitter ? 1 : 0`); **night-only is a
  baseColor swap** — cool-white when `sky.moonVisible`, grass/snow-toned
  otherwise, so by day the specks sink into the lawn and read as nothing.
- **Clouds** — count gated by the switch ALONE, never by the fast-varying fill
  (count thrashing crashes too); the day→night fade rides the baseColor luminance
  so the billboards always draw. (This also closes a latent crash: a view BUILT
  at night would have had the old opacity-faded clouds hidden at build.)
- **Ground** — a `Repeater3D` count (`env.showGround ? 1 : 0`) in place of a
  `visible` binding, so toggling it off and rebuilding the dollhouse cannot crash.

Runtime toggles (the count changing live via `set_env`) ARE safe — proven by a
regression test (§4).

## 3. The switches and the controls, in all three views

A per-feature switch for **Ground / Stars / Clouds / Sun / Moon / Glitter** (all
on by default). `fp3dq` gains an `Env(QObject)` bridge — six `pyqtProperty(bool)`
+ `set_env(*args)` — registered as the QML context property `env`; `ENV_DEFAULT`
is all-on; the widget-level `set_env` forwards `*args` (arity-crash-proof, like
`set_sky`).

A NEW `SunEnvControls(QWidget)` in `mainwindow.py` is the shared control bar: the
sun date / time / UTC row (from 3a) PLUS a six-checkbox Show row. `build_kwargs()`
feeds a fresh widget the env/sun/sky/stars; `set_body()` wires it; a toggle calls
`body.set_env(*bools)` live. It is placed in **all three** 3D views —
`Plan3DWindow` (Dollhouse, with back-compat aliases so the 0417 sun tests still
read `sun_date`/`sun_time`/`sun_time_lbl`/`sun_tz`/`sun_readout`/
`sync_sun_controls`), `_open_plan_3d` ("3D View…"), and `show_camera_3d_view`
(Camera) — his explicit ask.

## 4. Tests

The sky tuple is now **15 fields** (added `snow`); `set_sky`/`set_env` take
`*args`. The two length asserts in `test_night_window_0418` are updated 14 → 15.
NEW `tests/test_env_0424.py` guards: `ENV_DEFAULT` is all-on; the build carries a
six-bool env tuple; **runtime env toggles do not crash teardown** (flip every
feature off then on on a REAL widget, then build another window — the exact
cross-test sequence the crash needed); and a night moment (moon up, low fill)
tears down cleanly. The stubbed 0418 window test cannot catch a teardown crash —
these build the real `Plan3DQuickWidget`. Gate: full, **GREEN (3043 passed)**.

## 5. His check

Open a sited plan's Dollhouse, "3D View…", and Camera views: each now carries the
sun date/time/UTC controls AND a Show row of six switches. By day the ground is
prairie grass under a blue sky with a sun orb and drifting cumulus; drag to dusk
and the sun reddens at the horizon; past sunset the planetarium sky comes out and
a fine moonlight glitter scatters over the ground when the moon is up. Set the
date to winter and the grass becomes snow. Toggle any switch and that feature
goes on/off live. (The standalone `fp3dq --shot` sky is the neutral `SKY_DEFAULT`,
not the app's computed blue — the colour comes from the scenario in the app.)
