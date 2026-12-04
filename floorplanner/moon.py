"""The moon's position and phase (phase 3b -- the night).

Pure and Qt-free, like `sun.py`, and built on `celestial.py`. Two jobs that
parallel the sun's:

* `moon_position(lat, lon, when_utc)` -> (altitude, azimuth), degrees, same
  convention as `sun.solar_position` -- so `sun.key_light_euler` aims the key
  light at the moon at night exactly as it aims it at the sun by day.

* `moon_illumination(when_utc)` -> `MoonPhase`: the illuminated fraction
  (0 new .. 1 full), the phase angle, whether the moon is waxing, and the
  position angle of the bright limb (which way the lit crescent points, from
  celestial north toward east) -- everything the 3D disc needs to be drawn at
  the right phase and the right orientation.

The lunar longitude/latitude come from a TRUNCATED Meeus (Astronomical
Algorithms, ch. 47) series -- the largest couple-dozen periodic terms, good to
a few arc-minutes. That is finer than a light aim or a disc a few pixels wide
can show; the moon moves ~0.5 deg an hour, which the time slider makes plain.
Geocentric (no observer parallax, a ~1 deg effect on the moon alone); fine for
pointing and drawing, not for an occultation prediction.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass

from . import celestial

__all__ = ["MoonPhase", "moon_position", "moon_equatorial", "moon_illumination"]

# Meeus 47.A, longitude (and distance): (D, M, M', F), coeff_l (1e-6 deg sine),
# coeff_r (1e-3 km cosine). Truncated to the leading terms.
_LON_TERMS = [
    (0, 0, 1, 0, 6288774, -20905355),
    (2, 0, -1, 0, 1274027, -3699111),
    (2, 0, 0, 0, 658314, -2955968),
    (0, 0, 2, 0, 213618, -569925),
    (0, 1, 0, 0, -185116, 48888),
    (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158),
    (2, -1, -1, 0, 57066, -152138),
    (2, 0, 1, 0, 53322, -170733),
    (2, -1, 0, 0, 45758, -204586),
    (0, 1, -1, 0, -40923, -129620),
    (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755),
    (2, 0, 0, -2, 15327, 10321),
    (0, 0, 1, 2, -12528, 0),
    (0, 0, 1, -2, 10980, 79661),
    (4, 0, -1, 0, 10675, -34782),
    (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636),
    (2, 1, -1, 0, -7888, 24208),
    (2, 1, 0, 0, -6766, 30824),
    (1, 0, -1, 0, -5163, -8379),
    (1, 1, 0, 0, 4987, -16675),
    (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445),
    (4, 0, 0, 0, 3861, -11650),
    (2, 0, -3, 0, 3665, 14403),
]

# Meeus 47.B, latitude: (D, M, M', F), coeff_b (1e-6 deg sine).
_LAT_TERMS = [
    (0, 0, 0, 1, 5128122),
    (0, 0, 1, 1, 280602),
    (0, 0, 1, -1, 277693),
    (2, 0, 0, -1, 173237),
    (2, 0, -1, 1, 55413),
    (2, 0, -1, -1, 46271),
    (2, 0, 0, 1, 32573),
    (0, 0, 2, 1, 17198),
    (2, 0, 1, -1, 9266),
    (0, 0, 2, -1, 8822),
    (2, -1, 0, -1, 8216),
    (2, 0, -2, -1, 4324),
    (2, 0, 1, 1, 4200),
    (2, 1, 0, -1, -3359),
    (2, -1, -1, 1, 2463),
    (2, -1, 0, 1, 2211),
    (2, -1, -1, -1, 2065),
    (0, 1, -1, -1, -1870),
    (4, 0, -1, -1, 1828),
    (0, 1, 0, 1, -1794),
    (0, 0, 0, 3, -1749),
    (0, 1, -1, 1, -1565),
    (1, 0, 0, 1, -1491),
    (0, 1, 1, 1, -1475),
    (0, 1, 1, -1, -1410),
    (0, 1, 0, -1, -1344),
    (1, 0, 0, -1, -1335),
    (0, 0, 3, 1, 1107),
    (4, 0, 0, -1, 1021),
    (4, 0, -1, 1, 833),
]


def _fundamental(t: float) -> tuple[float, float, float, float, float, float]:
    """Mean elements (radians) at Julian century `t`: moon mean longitude L',
    mean elongation D, sun mean anomaly M, moon mean anomaly M', argument of
    latitude F, and the eccentricity factor E (dimensionless, not an angle)."""
    lp = (218.3164477 + 481267.88123421 * t - 0.0015786 * t * t
          + t ** 3 / 538841.0 - t ** 4 / 65194000.0)
    d = (297.8501921 + 445267.1114034 * t - 0.0018819 * t * t
         + t ** 3 / 545868.0 - t ** 4 / 113065000.0)
    m = (357.5291092 + 35999.0502909 * t - 0.0001536 * t * t
         + t ** 3 / 24490000.0)
    mp = (134.9633964 + 477198.8675055 * t + 0.0087414 * t * t
          + t ** 3 / 69699.0 - t ** 4 / 14712000.0)
    f = (93.2720950 + 483202.0175233 * t - 0.0036539 * t * t
         - t ** 3 / 3526000.0 + t ** 4 / 863310000.0)
    e = 1.0 - 0.002516 * t - 0.0000074 * t * t
    return (math.radians(lp % 360.0), math.radians(d), math.radians(m),
            math.radians(mp), math.radians(f), e)


def _moon_ecliptic(when_utc: _dt.datetime) -> tuple[float, float]:
    """(ecliptic longitude, ecliptic latitude) of the moon, degrees."""
    t = celestial.julian_century(when_utc)
    lp, d, m, mp, f, e = _fundamental(t)
    sum_l = 0.0
    for cd, cm, cmp, cf, coeff_l, _ in _LON_TERMS:
        arg = cd * d + cm * m + cmp * mp + cf * f
        ecorr = e ** abs(cm)
        sum_l += coeff_l * ecorr * math.sin(arg)
    sum_b = 0.0
    for cd, cm, cmp, cf, coeff_b in _LAT_TERMS:
        arg = cd * d + cm * m + cmp * mp + cf * f
        ecorr = e ** abs(cm)
        sum_b += coeff_b * ecorr * math.sin(arg)
    lon = (math.degrees(lp) + sum_l / 1.0e6) % 360.0
    lat = sum_b / 1.0e6
    return lon, lat


def moon_equatorial(when_utc: _dt.datetime) -> tuple[float, float]:
    """(right ascension, declination) of the moon, degrees."""
    lon, lat = _moon_ecliptic(when_utc)
    return celestial.ecliptic_to_equatorial(lon, lat,
                                            celestial.obliquity_deg(when_utc))


def moon_position(lat_deg: float, lon_deg: float,
                  when_utc: _dt.datetime) -> tuple[float, float]:
    """(altitude, azimuth) of the moon, degrees, for a latitude/longitude
    (east positive) at a naive UTC instant -- same convention as
    `sun.solar_position`."""
    ra, dec = moon_equatorial(when_utc)
    return celestial.equatorial_to_horizontal(
        ra, dec, lat_deg, celestial.lst_deg(when_utc, lon_deg))


def _sun_ecliptic_longitude(when_utc: _dt.datetime) -> float:
    """The sun's apparent geocentric ecliptic longitude, degrees (low
    precision) -- enough for the moon's elongation and phase."""
    t = celestial.julian_century(when_utc)
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    c = (math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t))
         + math.sin(2 * m) * (0.019993 - 0.000101 * t)
         + math.sin(3 * m) * 0.000289)
    return (l0 + c) % 360.0


@dataclass(frozen=True)
class MoonPhase:
    """The moon's phase at an instant.

    * `fraction`  -- illuminated fraction of the disc, 0 (new) .. 1 (full).
    * `phase_angle` -- Sun-Moon-Earth angle, degrees (0 full .. 180 new).
    * `waxing`    -- True from new to full (lit limb on the leading/eastern
      side), False from full to new.
    * `bright_limb_angle` -- position angle of the midpoint of the bright
      limb, degrees, from celestial north toward east (Meeus 48.5): which way
      the cusps of the crescent point.
    """
    fraction: float
    phase_angle: float
    waxing: bool
    bright_limb_angle: float


def moon_illumination(when_utc: _dt.datetime) -> MoonPhase:
    """The moon's `MoonPhase` at a naive UTC instant."""
    lon_m, lat_m = _moon_ecliptic(when_utc)
    lon_s = _sun_ecliptic_longitude(when_utc)
    # Geocentric elongation (Sun-Earth-Moon angle at the Earth).
    cos_elong = (math.cos(math.radians(lat_m))
                 * math.cos(math.radians(lon_m - lon_s)))
    cos_elong = max(-1.0, min(1.0, cos_elong))
    elong = math.degrees(math.acos(cos_elong))
    # Sun ~infinitely far: phase angle at the moon is 180 - elongation, so the
    # illuminated fraction is (1 - cos elongation) / 2.
    fraction = (1.0 - cos_elong) / 2.0
    phase_angle = 180.0 - elong
    # Moon east of the sun in ecliptic longitude -> waxing.
    waxing = (lon_m - lon_s) % 360.0 < 180.0

    eps = celestial.obliquity_deg(when_utc)
    ra_m, dec_m = celestial.ecliptic_to_equatorial(lon_m, lat_m, eps)
    ra_s, dec_s = celestial.ecliptic_to_equatorial(lon_s, 0.0, eps)
    dra = math.radians(ra_s - ra_m)
    dec_sr, dec_mr = math.radians(dec_s), math.radians(dec_m)
    chi = math.atan2(
        math.cos(dec_sr) * math.sin(dra),
        math.sin(dec_sr) * math.cos(dec_mr)
        - math.cos(dec_sr) * math.sin(dec_mr) * math.cos(dra))
    return MoonPhase(fraction=fraction, phase_angle=phase_angle,
                     waxing=waxing,
                     bright_limb_angle=math.degrees(chi) % 360.0)
