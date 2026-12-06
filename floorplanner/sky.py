"""From the sky's state to the 3D scene's lighting (phase 3b -- the night).

Pure and Qt-free. `sky.py` is the INTEGRATOR: it asks `sun`, `moon` and
`stars` where everything is for a site and a civil clock reading, and returns a
`SkyState` -- the handful of numbers and colours the renderer binds. One
`DirectionalLight` is the KEY light: the sun by day, the moon by night; its
aim (`key_pitch`/`key_yaw`, from `sun.key_light_euler`) and `key_brightness`
move live with the time slider, exactly as 3a already drives the sun. Night
adds the rest:

* `sky_color`   -- the background: near-white day, warm at the horizon through
  twilight, deep blue-black at night.
* `fill_brightness` -- the ambient/fill lights, bright by day, a dim floor at
  night (lifted a little by a bright moon) so a dark scene is not pitch black.
* `star_brightness` -- 0 by day, fading in through twilight to full in
  astronomical night, held back under a bright moon.
* the MOON disc -- `moon_visible`, its orientation (`moon_pitch`/`moon_yaw`,
  the same `key_light_euler` aim so it sits where its light comes from), and
  the phase the disc is drawn at (`moon_fraction`, `moon_limb_angle`).

`star_scene` turns the catalog into dome positions (QML world coordinates, the
`fp3dq` frame) for the stars that are up -- the one place the plan->QML axis
mapping is applied to a star, kept here so it is tested without a display.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass

from . import celestial as _cel
from . import moon as _moon
from . import stars as _stars
from . import sun as _sun

__all__ = ["SkyState", "sky_state", "star_scene", "dome_quaternion",
           "MOON_BRIGHTNESS", "STAR_DOME_RADIUS_FACTOR"]

#: the key light's brightness at a full moon, high in the sky -- a gentle wash
#: that still throws a readable moonlit shadow (not to scale with real
#: moonlight, which would be invisible).
MOON_BRIGHTNESS = 0.28

#: stars sit on a dome this many times the scene's camera distance out -- far
#: enough to read as "infinitely" far, inside the far clip plane (distance*20).
STAR_DOME_RADIUS_FACTOR = 12.0

_DAY_SKY = (0.38, 0.60, 0.88)        # sky blue (env: a real daytime sky)
_TWILIGHT = (0.98, 0.50, 0.26)       # the warm orange band at the horizon
_NIGHT_SKY = (0.015, 0.02, 0.05)     # deep blue-black
_SUN_WARM = (1.0, 0.76, 0.52)        # the key light low in the sky
_SUN_WHITE = (1.0, 1.0, 1.0)         # the key light high up (3a default)
_MOONLIGHT = (0.80, 0.86, 1.0)       # cool moonlight
_SUN_DISC_LOW = (1.0, 0.38, 0.10)    # the sun ORB near the horizon (deep orange)
_SUN_DISC_HIGH = (1.0, 0.95, 0.80)   # the sun ORB high up (bright warm white)


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = _clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def _lerp(c0: tuple, c1: tuple, t: float) -> tuple:
    return tuple(a + (b - a) * t for a, b in zip(c0, c1, strict=True))


def _hex(rgb: tuple) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        *(int(round(_clamp(c) * 255.0)) for c in rgb))


@dataclass(frozen=True)
class SkyState:
    """What the 3D scene binds for one moment of a sun/moon study. Angles are
    degrees; colours are ``#rrggbb``; brightnesses are the renderer's own
    (the key light's day value is `sun.DAY_BRIGHTNESS`)."""
    key_pitch: float
    key_yaw: float
    key_brightness: float
    key_color: str
    sky_color: str
    fill_brightness: float
    star_brightness: float
    moon_visible: bool
    moon_pitch: float
    moon_yaw: float
    moon_fraction: float
    moon_limb_angle: float
    # readout / state (not bound to the renderer):
    sun_alt: float
    sun_az: float
    moon_alt: float
    moon_az: float
    is_day: bool
    # 3c: the sky-dome orientation quaternion (w, x, y, z) for the textured
    # planetarium sphere -- the real sky rotated into the site's horizon frame.
    dome_quat: tuple = (1.0, 0.0, 0.0, 0.0)
    # env: the SUN ORB in the day sky -- its aim (always the sun, not the key
    # light, which is the moon at night), whether it is up, and its disc colour
    # (orange low, bright warm-white high).
    sun_pitch: float = 0.0
    sun_yaw: float = 0.0
    sun_visible: bool = False
    sun_disc_color: str = "#ffffff"
    # env: the ground is snow-white in the winter months, prairie green the rest
    # of the year (northern hemisphere).
    snow: bool = False

    def as_sun(self) -> tuple[float, float, float]:
        """The `(pitch, yaw, brightness)` the 3a `set_sun` live push wants --
        the key light, be it the sun or the moon."""
        return self.key_pitch, self.key_yaw, self.key_brightness


def sky_state(lat_deg: float, lon_deg: float, north_deg: float,
              local: _dt.datetime, utc_offset_hours: float) -> SkyState:
    """The full `SkyState` for a site and a naive LOCAL civil datetime."""
    when = _sun.local_to_utc(local, utc_offset_hours)
    sun_alt, sun_az = _sun.solar_position(lat_deg, lon_deg, when)
    moon_alt, moon_az = _moon.moon_position(lat_deg, lon_deg, when)
    phase = _moon.moon_illumination(when)

    day_factor = _smoothstep(-6.0, 2.0, sun_alt)
    # a warm band that peaks as the sun sits on the horizon and fades by +-7 deg
    twilight = _clamp(1.0 - abs(sun_alt + 1.0) / 7.0)
    base = _lerp(_NIGHT_SKY, _DAY_SKY, day_factor)
    sky = _lerp(base, _TWILIGHT, twilight * 0.6)

    sun_up = sun_alt > -0.833                      # the disc's upper limb at the horizon
    moon_lit = phase.fraction if moon_alt > 0.0 else 0.0

    if sun_up:
        kp, ky = _sun.key_light_euler(sun_alt, sun_az, north_deg)
        kb = _sun.DAY_BRIGHTNESS * _smoothstep(-0.833, 5.0, sun_alt)
        kcol = _hex(_lerp(_SUN_WARM, _SUN_WHITE, _smoothstep(0.0, 12.0, sun_alt)))
    elif moon_lit > 0.03:
        kp, ky = _sun.key_light_euler(moon_alt, moon_az, north_deg)
        kb = MOON_BRIGHTNESS * moon_lit * _smoothstep(0.0, 8.0, moon_alt)
        kcol = _hex(_MOONLIGHT)
    else:                                          # moonless / moon-down night
        kp, ky = _sun.key_light_euler(max(sun_alt, -5.0), sun_az, north_deg)
        kb = 0.0
        kcol = _hex(_MOONLIGHT)

    fill = _clamp(0.16 + 0.84 * day_factor + 0.15 * moon_lit, 0.0, 1.2)
    star = (1.0 - _smoothstep(-16.0, -6.0, sun_alt)) * (1.0 - 0.45 * moon_lit)

    moon_pitch, moon_yaw = _sun.key_light_euler(moon_alt, moon_az, north_deg)
    moon_visible = moon_alt > -1.0 and day_factor < 0.9

    # env: the SUN ORB -- always the sun's own aim (not the key light), up from
    # just below the horizon through the day, orange when low and bright when high.
    sun_pitch, sun_yaw = _sun.key_light_euler(sun_alt, sun_az, north_deg)
    sun_visible = sun_alt > -3.0
    sun_disc = _hex(_lerp(_SUN_DISC_LOW, _SUN_DISC_HIGH,
                          _smoothstep(2.0, 18.0, sun_alt)))
    # which way the lit side faces, in an up(+)/right(+) sky frame: toward the
    # sun. (The disc is drawn screen-ish-upright on the sky dome; the shader
    # rotates the terminator to this angle.)
    d_az = ((sun_az - moon_az + 180.0) % 360.0) - 180.0
    limb = math.degrees(math.atan2(
        sun_alt - moon_alt, d_az * math.cos(math.radians(moon_alt))))

    return SkyState(
        key_pitch=kp, key_yaw=ky, key_brightness=kb, key_color=kcol,
        sky_color=_hex(sky), fill_brightness=fill,
        star_brightness=_clamp(star),
        moon_visible=moon_visible, moon_pitch=moon_pitch, moon_yaw=moon_yaw,
        moon_fraction=phase.fraction, moon_limb_angle=limb,
        sun_alt=sun_alt, sun_az=sun_az, moon_alt=moon_alt, moon_az=moon_az,
        is_day=sun_up,
        dome_quat=dome_quaternion(lat_deg, lon_deg, north_deg, when),
        sun_pitch=sun_pitch, sun_yaw=sun_yaw, sun_visible=sun_visible,
        sun_disc_color=sun_disc,
        snow=local.month in (12, 1, 2))     # meteorological winter -> snow


def _horizon_dir(ra_deg, dec_deg, lat_deg, lst, north_deg):
    """QML-frame unit vector (y up) toward a star at (ra, dec) -- the SAME
    mapping `star_scene` uses for a dot, so the textured dome and the dots
    agree."""
    alt, az = _cel.equatorial_to_horizontal(ra_deg, dec_deg, lat_deg, lst)
    yaw = math.radians((180.0 - az - north_deg) % 360.0)
    a = math.radians(alt)
    return (math.cos(a) * math.sin(yaw), math.sin(a), math.cos(a) * math.cos(yaw))


def _eq_sphere_dir(ra_deg, dec_deg):
    """The point for (ra, dec) on the UN-rotated equirectangular texture sphere:
    declination is latitude about +y (north celestial pole at +y), right
    ascension is longitude about +y from +z toward +x. This is the convention
    `sky_texture` lays the image in and the Qt `#Sphere` is assumed to sample;
    any residual flip is corrected once, in the generator, not here."""
    ra = math.radians(ra_deg)
    dec = math.radians(dec_deg)
    return (math.cos(dec) * math.sin(ra), math.sin(dec), math.cos(dec) * math.cos(ra))


def _quat_from_matrix(m):
    """(w, x, y, z) from a 3x3 proper-rotation matrix (list of rows)."""
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0.0:
        s = math.sqrt(t + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2][1] - m[1][2]) / s
        y = (m[0][2] - m[2][0]) / s
        z = (m[1][0] - m[0][1]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        w = (m[2][1] - m[1][2]) / s
        x = 0.25 * s
        y = (m[0][1] + m[1][0]) / s
        z = (m[0][2] + m[2][0]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        w = (m[0][2] - m[2][0]) / s
        x = (m[0][1] + m[1][0]) / s
        y = 0.25 * s
        z = (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
        w = (m[1][0] - m[0][1]) / s
        x = (m[0][2] + m[2][0]) / s
        y = (m[1][2] + m[2][1]) / s
        z = 0.25 * s
    n = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    return (w / n, x / n, y / n, z / n)


def dome_quaternion(lat_deg: float, lon_deg: float, north_deg: float,
                    when_utc: _dt.datetime) -> tuple[float, float, float, float]:
    """The `(w, x, y, z)` quaternion that rotates the equirectangular sky-texture
    sphere into the site's horizon frame at `when_utc`, so the real sky (Milky
    Way, Sirius, Vega, the Dipper) sits where it truly is and wheels with the
    clock. Solved to match `star_scene`'s own placement exactly."""
    import numpy as np
    lst = _cel.lst_deg(when_utc, lon_deg)
    pts = [(0.0, 0.0), (90.0, 0.0), (10.0, 80.0)]          # non-degenerate ra/dec
    e = np.array([_eq_sphere_dir(ra, dec) for ra, dec in pts]).T
    d = np.array([_horizon_dir(ra, dec, lat_deg, lst, north_deg)
                  for ra, dec in pts]).T
    r = d @ np.linalg.inv(e)
    u, _s, vt = np.linalg.svd(r)                            # nearest rotation
    r = u @ vt
    if np.linalg.det(r) < 0.0:                              # keep it proper
        u[:, -1] *= -1.0
        r = u @ vt
    return _quat_from_matrix(r.tolist())


def star_scene(lat_deg: float, lon_deg: float, north_deg: float,
               when_utc: _dt.datetime, radius: float,
               min_altitude: float = -1.0
               ) -> list[tuple[float, float, float, float, float]]:
    """Every catalog star that is up, as `(x, y, z, size, brightness)` in QML
    world coordinates on a dome of the given `radius`. The plan->QML axis
    mapping (a body at altitude/azimuth over a plan whose up points at
    `north_deg`) is applied here so the renderer just places a dot.

    `size` and `brightness` come from the star's magnitude (brighter stars are
    bigger and whiter); `radius` is the dome radius in scene units."""
    out = []
    for _name, alt, az, mag in _stars.star_positions(
            lat_deg, lon_deg, when_utc, min_altitude=min_altitude):
        yaw = math.radians((180.0 - az - north_deg) % 360.0)
        ar = math.radians(alt)
        # direction to the body in the fp3dq QML frame (y up); see module notes.
        x = math.cos(ar) * math.sin(yaw)
        y = math.sin(ar)
        z = math.cos(ar) * math.cos(yaw)
        size = _clamp(1.35 - 0.22 * mag, 0.35, 1.5)
        bright = _clamp(1.25 - 0.28 * mag, 0.25, 1.2)
        out.append((x * radius, y * radius, z * radius, size, bright))
    return out
