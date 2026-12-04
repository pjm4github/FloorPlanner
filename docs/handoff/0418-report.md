# 0418 — the night on the plan (phase 3b): the moon, moonlit shadows, a phased moon disc and a real bright-star sky — plus a sun-azimuth fix for a turned north arrow. MERGED.

2026-12-04, Code (Opus). His word: "start 3b", with two scope calls — a
**visible phased moon disc** and a **real bright-star catalog** (named stars in
true positions) — then, on seeing the morning sun land in the wrong rooms,
"the sun seems to be coming from 180 degrees in the wrong direction … fix that",
and finally "land it as 0418". Phase 3b of the sun / time-of-day study (3a was
the daytime sun, 0417; 3c = play-through-the-day). Report on `main`; the code
rides branch `sun-study-0418` (`2d10863`), merged locally. Builds on 0417.

## 0. The sun-direction fix (the 3a sun too, shared mapping)

His 09:30 shot showed the sun entering the dining room from the wrong side. The
cause was the `north_deg` term in `key_light_euler` (and the twin inline term in
`sky.star_scene`): it used **`180 − azimuth + north_deg`**, but the on-plan north
arrow is a glyph that **points NORTH and is turned CLOCKWISE by `north_deg`**, so
north sits `north_deg` clockwise from plan-up and the sky must rotate by
**`−north_deg`**. The `+` sign was correct at `north_deg 0` (why the 3a cardinals
and tests, which only check north 0 or the formula against its own assumed
forward vector, never caught it) but rotated the sky the wrong way on a turned
plan — a full **180°** at `north_deg 90`, which his plan has (Monticello, north
arrow turned 90°). Fixed to `180 − azimuth − north_deg`. Verified **in the real
engine**: a box-and-shadow probe confirmed south sun → shadow north and east sun
→ shadow west (so the engine convention and the north-0 case were already right),
and a before/after render of his own plan at 09:30 showed the sun move from
behind the house (yaw 123.5°) to the SE where it belongs (yaw 303.5°, az 146°).
A geometric regression test (`test_turned_north_puts_the_sun_on_the_right_side`)
now pins it. The moon disc and moonlight route through the same
`key_light_euler`, so the one change fixes them too.

## 1. The night sky, computed (pure, Qt-free)

Four new modules, all tested without a display:

* `celestial.py` — sidereal time (`gmst_deg`/`lst_deg`), obliquity, and the
  ecliptic→equatorial→horizontal transforms. Its altitude/azimuth path
  reproduces the 0417 NOAA sun to **0.06°**.
* `moon.py` — a truncated Meeus lunar ephemeris (~27 longitude + ~30 latitude
  terms, arc-minute accuracy) for the moon's position, plus `moon_illumination`
  → illuminated fraction `(1−cos elongation)/2`, phase angle, waxing flag and the
  bright-limb angle (Meeus 48.5). Verified against the Jan-2026 full (Jan 3) and
  new (Jan 18) moons.
* `stars.py` — a ~60-star J2000 catalog (name, RA, Dec, magnitude: Sirius, Vega,
  the Big Dipper, Orion, Cassiopeia, the Southern Cross…) and `star_positions`.
* `sky.py` — the INTEGRATOR. `sky_state(lat, lon, north, local, utc_offset)`
  returns a `SkyState`: the key light (the sun by day, the moon by night — dim,
  cool, `MOON_BRIGHTNESS × fraction × smoothstep(alt)`), the sky colour (near-white
  day → warm horizon band through twilight → deep blue-black night), the fill
  floor, the star brightness (0 by day, full in astronomical night, held back
  under a bright moon), and the moon disc (visible, aim, phase). `star_scene`
  turns the catalog into dome positions in the `fp3dq` QML frame — the one place
  the plan→QML axis mapping is applied to a star, kept here so it is tested
  headless. `as_sun()` hands the 3a `set_sun` live-push its `(pitch, yaw,
  brightness)` so the night key light reuses the 0417 rig unchanged.

## 2. The night in the 3D scene

`scene.qml` gains, all bound to a new live `Sky` context object (`fp3dq.py`,
pushed by `set_sky`/`set_stars` with NO mesh rebuild, exactly like the 3a `Sun`):
`clearColor` = `sky.skyColor`; the key light's `color` = `sky.keyColor` (warm low
sun / white noon / cool moonlight) with shadows gated on `sun.brightness > 0.01`;
the two fill lights scaled by `sky.fillBrightness` (their green sky-bounce
neutralised toward night so a moonlit scene reads cool, not olive); a star-dome
`Repeater3D` of tiny unlit emissive dots that fade in with `sky.starBrightness`;
and a moon billboard at the moon's sky position drawn at the current phase by
`moon_phase.frag` (a `CustomMaterial` Unlit quad; the terminator is the
half-ellipse `x = (1 − 2·fraction)·√(1−y²)`, lit where `x ≥` that, the dark side
a whisper of earthshine so the phase reads crisply). The 3a `Sun` bridge,
`set_sun` and the `sun=` kwarg are **untouched**, so 0417 and every other caller
look exactly as before.

`mainwindow` computes the `SkyState` for the plan's site at the scenario's moment
and pushes it live; the readout now reads "Sun: NN° alt, NN° az" by day,
"Night · Moon NN° alt, NN% lit" when the moon is up, or "Night (sun NN°, moon
down)". No scenario-schema change — the date + time already fix the moon and
stars.

## 3. Honest limits

The moonlit scene, the sky ramp, the stars and the moon-disc **phase shape**
(full/gibbous/quarter/crescent) are all confirmed by headless render. The moon
disc's **limb orientation** (which way the crescent tips) uses a horizon-frame
angle, not a camera-exact one — the illuminated *fraction* is always right, the
tilt is cosmetic. The sky dome reads best when the view is orbited upward (the
default framing looks down at the model for the shadows).

## 4. Tests

`tests/test_night_0418.py` (15, pure): the sun cross-check (<0.2° az, <0.15°
alt), a meridian star, Polaris at alt≈lat, the Jan-2026 phases, moon-position
ranges, a full moon up at midnight, the catalog well-formed, the `min_altitude`
filter, a southern star that never rises, noon day/starless, `as_sun` matching
`studio_sun` in full day, a dark-and-starry new-moon night, a moonlit full-moon
night, the star dome, valid hex colours. `tests/test_night_window_0418.py` (2,
gui): a night moment drives the sky/stars/moon and the readout; day hides them.
`tests/test_sun_0417.py` (15): the 3a suite, its turned-north case corrected to
the `−north` convention and the new geometric regression test added.
Gate: full, GREEN (3038 passed, 7 deselected; 3045 collected).

## 5. His check

Open his sited plan (north arrow turned), open the 3D / Dollhouse view: the
morning sun now comes from the correct side. Drag the time slider past sunset —
the sky deepens to night, the moon lights the scene and throws moonlit shadows,
the bright stars come out, and the phased moon disc hangs where its light comes
from; the date picker moves the lunation and the season. 3c (play-through-the-day)
is next.
