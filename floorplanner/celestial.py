"""Shared spherical-astronomy helpers for the night sky (phase 3b).

Pure and Qt-free, like `sun.py`. The sun has its own self-contained NOAA
routine (`sun.solar_position`); this module carries the pieces the MOON
(`moon.py`) and the STAR catalog (`stars.py`) need and that the sun routine
keeps private:

* `julian_day` / `julian_century` -- time, as the ephemerides want it.
* `gmst_deg` / `lst_deg` -- Greenwich / local apparent-ish sidereal time, the
  rotation of the sky. Local sidereal time is the right ascension on the
  meridian right now.
* `obliquity_deg` / `ecliptic_to_equatorial` -- turn an ecliptic longitude and
  latitude (how the moon and sun are naturally computed) into right ascension
  and declination (how a star is catalogued and how the sky rotates).
* `equatorial_to_horizontal(ha, dec, lat)` -- the payoff: right ascension (via
  its hour angle) and declination to ALTITUDE and AZIMUTH, azimuth measured
  clockwise from true north, exactly the convention `sun.solar_position`
  returns and `sun.key_light_euler` expects. Point a light or place a star
  with the same arithmetic the sun already uses.

Accuracy is low-precision (arc-minutes), which is far finer than a light aim or
a star dot needs; geocentric (no topocentric parallax), which matters only for
the moon at the arc-minute level and never for stars.
"""
from __future__ import annotations

import datetime as _dt
import math

__all__ = [
    "julian_day",
    "julian_century",
    "gmst_deg",
    "lst_deg",
    "obliquity_deg",
    "ecliptic_to_equatorial",
    "equatorial_to_horizontal",
]


def julian_day(when_utc: _dt.datetime) -> float:
    """Julian Day (with the fractional day) for a naive UTC datetime -- the
    same reduction `sun.py` uses internally, exposed for the ephemerides."""
    y, m = when_utc.year, when_utc.month
    d = (when_utc.day
         + (when_utc.hour + (when_utc.minute + when_utc.second / 60.0) / 60.0) / 24.0)
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return (math.floor(365.25 * (y + 4716))
            + math.floor(30.6001 * (m + 1)) + d + b - 1524.5)


def julian_century(when_utc: _dt.datetime) -> float:
    """Julian centuries since J2000.0 (2000-01-01 12:00 UT)."""
    return (julian_day(when_utc) - 2451545.0) / 36525.0


def gmst_deg(when_utc: _dt.datetime) -> float:
    """Greenwich mean sidereal time in degrees, 0 <= gmst < 360. This is how
    far the sky has rotated: the right ascension (times 15) on the Greenwich
    meridian at `when_utc`."""
    jd = julian_day(when_utc)
    t = (jd - 2451545.0) / 36525.0
    theta = (280.46061837 + 360.98564736629 * (jd - 2451545.0)
             + 0.000387933 * t * t - t * t * t / 38710000.0)
    return theta % 360.0


def lst_deg(when_utc: _dt.datetime, lon_deg: float) -> float:
    """Local sidereal time in degrees (east longitude positive). The right
    ascension (times 15) crossing the local meridian now."""
    return (gmst_deg(when_utc) + float(lon_deg)) % 360.0


def obliquity_deg(when_utc: _dt.datetime) -> float:
    """Mean obliquity of the ecliptic (degrees) -- the tilt of the Earth's
    axis, which turns an ecliptic position into an equatorial one."""
    t = julian_century(when_utc)
    return (23.0 + (26.0 + (21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813)))
                    / 60.0) / 60.0)


def ecliptic_to_equatorial(lon_deg: float, lat_deg: float,
                           obliquity_deg: float) -> tuple[float, float]:
    """Ecliptic longitude/latitude (degrees) -> (right_ascension, declination)
    in degrees, right ascension 0 <= ra < 360. `obliquity_deg` is the tilt of
    the ecliptic (see `obliquity_deg`)."""
    lam = math.radians(lon_deg)
    bet = math.radians(lat_deg)
    eps = math.radians(obliquity_deg)
    sin_dec = (math.sin(bet) * math.cos(eps)
               + math.cos(bet) * math.sin(eps) * math.sin(lam))
    dec = math.asin(max(-1.0, min(1.0, sin_dec)))
    y = (math.sin(lam) * math.cos(eps)
         - math.tan(bet) * math.sin(eps))
    x = math.cos(lam)
    ra = math.atan2(y, x)
    return math.degrees(ra) % 360.0, math.degrees(dec)


def equatorial_to_horizontal(ra_deg: float, dec_deg: float,
                             lat_deg: float,
                             lst_deg_value: float) -> tuple[float, float]:
    """Right ascension/declination (degrees) at an observer's latitude and
    local sidereal time -> (altitude, azimuth), degrees. Altitude is above the
    horizon (negative = below); azimuth is clockwise from true north
    (0 = N, 90 = E, 180 = S, 270 = W) -- the SAME convention
    `sun.solar_position` returns, so `sun.key_light_euler` aims a light at a
    star or the moon with no change."""
    ha = math.radians((float(lst_deg_value) - float(ra_deg)) % 360.0)
    dec = math.radians(dec_deg)
    lat = math.radians(lat_deg)
    sin_alt = (math.sin(dec) * math.sin(lat)
               + math.cos(dec) * math.cos(lat) * math.cos(ha))
    sin_alt = max(-1.0, min(1.0, sin_alt))
    alt = math.asin(sin_alt)
    cos_alt = math.cos(alt)
    if abs(cos_alt) < 1e-9 or abs(math.cos(lat)) < 1e-9:
        az = 0.0                               # at the zenith / the pole: azimuth is moot
    else:
        cos_az = ((math.sin(dec) - math.sin(lat) * sin_alt)
                  / (math.cos(lat) * cos_alt))
        cos_az = max(-1.0, min(1.0, cos_az))
        az = math.degrees(math.acos(cos_az))   # 0..180, angle from NORTH
        if math.sin(ha) > 0.0:                 # object is west of the meridian
            az = 360.0 - az
    return math.degrees(alt), az % 360.0
