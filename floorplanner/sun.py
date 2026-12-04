"""The sun's position, and where to point the 3D key light for it (phase 3a).

Pure and Qt-free, so it tests without a display. Two jobs:

* `solar_position(lat, lon, when_utc)` -> (altitude, azimuth) of the sun, by the
  NOAA solar-position algorithm (the same arithmetic as NOAA's spreadsheet
  calculator). Altitude is degrees above the horizon (negative = below, i.e.
  night); azimuth is the compass bearing of the sun, degrees clockwise from
  true north.

* `key_light_euler(altitude, azimuth, north_deg)` -> (euler_x, euler_y), the Qt
  Quick 3D `DirectionalLight.eulerRotation` x and y that make the key light
  shine FROM the sun. Derived against `fp3dq.plan_to_qml_pose`'s frame (plan
  (px, py-down) -> world (px, -py, z-up); `_to_qt3d` (x,y,z)->(x,z,-y); a node
  at euler (x=p, y=yaw) has forward (-cos p sin yaw, sin p, -cos p cos yaw)).
  The north arrow (`site_marker.py`) is a glyph that points at NORTH and is
  rotated CLOCKWISE by `north_deg`, so on the plan north sits `north_deg`
  clockwise from plan-up -- i.e. plan-up's own compass bearing is `-north_deg`.
  The sun's downward travel vector, mapped into that frame, solves to a
  remarkably plain pair: pitch = -altitude, yaw = 180 - azimuth - north_deg.
  (The `+north_deg` of 0417 was the wrong sign: correct at north_deg 0, but it
  rotated the sky the wrong way on a plan whose north is turned, flipping the
  sun to the opposite side -- a full 180 at north_deg 90. Verified in-engine by
  the cardinal shadow directions.) See the module tests for the cases that pin
  the signs.

`local_to_utc` turns a civil clock reading (a naive local datetime + a UTC
offset in hours) into the UTC instant the position is computed for. The offset
is the plan's, defaulting from longitude (`utc_offset_for_longitude`) and
overridable by hand -- no timezone database, no DST guess (3a; the scenario
stores the offset the user settled on).
"""
from __future__ import annotations

import datetime as _dt
import math

__all__ = [
    "solar_position",
    "key_light_euler",
    "local_to_utc",
    "utc_offset_for_longitude",
    "is_daytime",
    "studio_sun",
    "DAY_BRIGHTNESS",
]

#: the key light's brightness in full day (matches the old fixed key light).
DAY_BRIGHTNESS = 1.15


def utc_offset_for_longitude(lon_deg: float) -> float:
    """A whole-hour UTC offset from longitude (15 deg per hour), the default the
    user can override. East is positive, matching `local_to_utc`."""
    return float(round(float(lon_deg) / 15.0))


def local_to_utc(local: _dt.datetime, utc_offset_hours: float) -> _dt.datetime:
    """A naive LOCAL civil datetime + its UTC offset (hours, east positive) ->
    the naive UTC datetime. `utc = local - offset`."""
    return local - _dt.timedelta(hours=float(utc_offset_hours))


def _julian_day(when_utc: _dt.datetime) -> float:
    """Julian Day (with the fractional day) for a naive UTC datetime."""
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


def _refraction(altitude_deg: float) -> float:
    """Atmospheric refraction correction (degrees) to add to the true altitude,
    by NOAA's piecewise fit. It lifts a low sun; near the horizon it is ~0.5 deg
    (why the sun is still seen just after it has geometrically set)."""
    a = altitude_deg
    if a > 85.0:
        return 0.0
    ar = math.radians(a)
    if a > 5.0:
        corr = (58.1 / math.tan(ar) - 0.07 / math.tan(ar) ** 3
                + 0.000086 / math.tan(ar) ** 5)
    elif a > -0.575:
        corr = 1735.0 + a * (-518.2 + a * (103.4 + a * (-12.79 + a * 0.711)))
    else:
        corr = -20.772 / math.tan(ar)
    return corr / 3600.0


def solar_position(lat_deg: float, lon_deg: float,
                   when_utc: _dt.datetime) -> tuple[float, float]:
    """(altitude, azimuth) of the sun, degrees, for a latitude/longitude (east
    positive) at a naive UTC instant. Altitude includes refraction (so it is the
    apparent altitude); azimuth is clockwise from true north, 0 <= az < 360."""
    jc = (_julian_day(when_utc) - 2451545.0) / 36525.0        # Julian century

    geom_mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360.0
    geom_mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    eccent = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    m = math.radians(geom_mean_anom)
    sun_eq_ctr = (math.sin(m) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
                  + math.sin(2 * m) * (0.019993 - 0.000101 * jc)
                  + math.sin(3 * m) * 0.000289)
    true_long = geom_mean_long + sun_eq_ctr
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(125.04 - 1934.136 * jc))

    mean_obliq = (23.0 + (26.0 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813)))
                          / 60.0) / 60.0)
    obliq_corr = mean_obliq + 0.00256 * math.cos(math.radians(125.04 - 1934.136 * jc))

    oc = math.radians(obliq_corr)
    al = math.radians(app_long)
    declin = math.degrees(math.asin(math.sin(oc) * math.sin(al)))

    var_y = math.tan(oc / 2.0) ** 2
    gml = math.radians(geom_mean_long)
    eq_time = 4.0 * math.degrees(
        var_y * math.sin(2 * gml) - 2 * eccent * math.sin(m)
        + 4 * eccent * var_y * math.sin(m) * math.cos(2 * gml)
        - 0.5 * var_y * var_y * math.sin(4 * gml)
        - 1.25 * eccent * eccent * math.sin(2 * m))               # minutes

    # True solar time from the UTC clock: minutes past UTC midnight, carried to
    # the local meridian by the equation of time and the longitude (4 min/deg).
    utc_minutes = (when_utc.hour * 60.0 + when_utc.minute
                   + when_utc.second / 60.0)
    true_solar_min = (utc_minutes + eq_time + 4.0 * lon_deg) % 1440.0
    hour_angle = true_solar_min / 4.0 - 180.0                     # degrees, 0 at local solar noon

    lat = math.radians(lat_deg)
    dec = math.radians(declin)
    ha = math.radians(hour_angle)
    cos_zen = (math.sin(lat) * math.sin(dec)
               + math.cos(lat) * math.cos(dec) * math.cos(ha))
    cos_zen = max(-1.0, min(1.0, cos_zen))
    zenith = math.degrees(math.acos(cos_zen))
    altitude = 90.0 - zenith

    az_denom = math.cos(lat) * math.sin(math.radians(zenith))
    if abs(az_denom) > 1e-9:
        az_rad = ((math.sin(lat) * cos_zen - math.sin(dec)) / az_denom)
        az_rad = max(-1.0, min(1.0, az_rad))
        az = math.degrees(math.acos(az_rad))
        azimuth = (az + 180.0) % 360.0 if hour_angle > 0.0 else (540.0 - az) % 360.0
    else:
        azimuth = 180.0 if lat_deg > declin else 0.0             # sun at the pole of the sky

    return altitude + _refraction(altitude), azimuth % 360.0


def is_daytime(altitude_deg: float) -> bool:
    """The sun is up when its (apparent) centre is above the horizon."""
    return altitude_deg > 0.0


def key_light_euler(altitude_deg: float, azimuth_deg: float,
                    north_deg: float) -> tuple[float, float]:
    """(euler_x, euler_y) for the key `DirectionalLight` so it shines from a sun
    at (`altitude_deg`, `azimuth_deg`) over a plan whose north arrow is turned
    `north_deg` clockwise from up. pitch = -altitude, yaw = 180 - azimuth -
    north_deg (see the module docstring for the derivation, the tests for the
    signs)."""
    euler_x = -float(altitude_deg)
    euler_y = (180.0 - float(azimuth_deg) - float(north_deg)) % 360.0
    return euler_x, euler_y


def studio_sun(lat_deg: float, lon_deg: float, north_deg: float,
               local: _dt.datetime, utc_offset_hours: float) -> tuple:
    """Everything the 3D key light needs for one moment of a sun study, from the
    plan's site and the scenario's clock:
    (euler_x, euler_y, brightness, altitude, azimuth). The light goes dark
    (brightness 0) when the sun is below the horizon -- 3a leaves the scene to
    the fill light then; the moon and stars are 3b."""
    alt, az = solar_position(lat_deg, lon_deg,
                             local_to_utc(local, utc_offset_hours))
    euler_x, euler_y = key_light_euler(alt, az, north_deg)
    brightness = DAY_BRIGHTNESS if alt > 0.0 else 0.0
    return euler_x, euler_y, brightness, alt, az
