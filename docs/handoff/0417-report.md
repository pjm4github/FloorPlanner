# 0417 — the sun on the plan (phase 3a): a time-of-day slider drives the 3D sun and its shadows, saved in a scenario file. MERGED.

2026-12-03, Code (Opus). His words: "Put a time slider in the 3D rendering
interface ... calculate the sun position based on the lat and lon using the real
local clock. Save the time of day in the scenario file. First phase should show
sun and moving shadows ... The month of the year should also be settable."
Phase 3a of the sun / time-of-day study (3b = night moon/stars; 3c =
play-through-the-day). Report on `main`; the code rides branch `sun-study-0417`
(`17f7a2c`), merged locally. Builds on the 0412/0414 site datum.

## 1. The sun, from the plan's lat/lon and a real clock

`floorplanner/sun.py` (pure, Qt-free): the NOAA solar-position algorithm gives
the sun's altitude + azimuth for a latitude/longitude at a UTC instant;
`local_to_utc` turns a civil clock reading + a UTC offset (defaulted from
longitude, overridable) into that instant. `key_light_euler` maps (altitude,
azimuth, north_deg) to the key `DirectionalLight`'s `eulerRotation` — derived
against `plan_to_qml_pose`'s frame to **pitch = −altitude, yaw = 180 − azimuth +
north_deg**. `studio_sun` bundles the moment: euler + brightness (1.15 by day, 0
below the horizon) + alt/az.

## 2. One key light, driven live

The key light in `scene.qml` was a fixed SW aim; it now binds `eulerRotation.x`,
`.y` and `brightness` to a new live `Sun` context object (`fp3dq.py`), pushed by
`set_sun` with NO mesh rebuild (like the first-person `Pose`). Its default is the
old fixed aim, so a view with no sun study — and every other caller — looks
exactly as before. Shadows already key off `cfg.shadows`; they now follow the sun
and vanish at night.

## 3. The controls, and when they light up

`Plan3DWindow` gains a sun row: a date (`QDateEdit`), a time-of-day slider
(0–1439 min) with an HH:MM label, a UTC-offset spin, and a live "Sun: NN° alt,
NN° az" readout. Any change writes the scenario, dirties it, and pushes the new
sun live. The row is enabled only when the site carries real coordinates
(both-zero treated as unset); otherwise it shows a hint to set the site first.

## 4. The scenario file — minimal now, OGC-shaped

`floorplanner/scenario.py`: the day + time + UTC offset live in a small JSON
sidecar to the plan (`File ▸ Scenario ▸ New / Open… / Save / Save As…`), with its
OWN unsaved flag — nothing enters the plan or the v6 schema. The on-disk shape is
already an OGC Moving Features skeleton (`MovingFeatureCollection`, an empty
`features` list, a `floorplanner` foreign member with a `sun` block + a
plan-match) so the 0415 avatar drops its MovingPoint features and walking speed
into the SAME file. Open warns (never aborts) when the plan-match differs — the
full OGC format, the packaged schema and the warn-what-no-longer-fits open
semantics are 0415's R2/R6/R7, not built here.

## 5. Tests

`tests/test_sun_0417.py` (14): the position by physics (noon altitude =
90 − |lat − declination| at both solstices and the equinox; due south/north at
noon; morning in the east; midnight is night), the offset/conversion helpers, and
the light mapping by cardinal case and by the reconstructed forward vector (south
sun → shadows north, east → west). `tests/test_scenario_0417.py` (6): the OGC
skeleton, a byte-identical re-save (R8), the plan-match. `tests/test_sun_window_0417.py`
(6): the controls drive the light with a site and are disabled without one, and
the scenario commands round-trip. Gate: full, GREEN.

## 6. His check

Open a plan whose site has a lat/lon, open the 3D / Dollhouse view, and drag the
time slider: the sun and its shadows sweep across the day; the date picker moves
the season; past sunset the scene goes dark (the moon and stars are 3b). Save
Scenario, reopen it: the day and time come back. Still phase 3a — the night sky
(3b) and the play-through-the-day animation (3c) are next.
