"""0417 (phase 3a) -- the solar-position math and the key-light mapping.

The position is checked against physics that hold regardless of the algorithm's
internals: at solar noon the sun's altitude is 90 - |lat - declination|, and it
stands due south (northern hemisphere) or due north (southern). The light
mapping is pinned by the cardinal cases, and by reconstructing the light's
forward vector and checking which way it travels (the 0411-class trap).
"""
import datetime as dt
import math

import pytest

from floorplanner import sun

pytestmark = pytest.mark.geometry


def _max_altitude_over_day(lat, lon, date):
    """Sweep a full UTC day at one-minute steps; return (max_alt, az_there)."""
    best = (-99.0, 0.0)
    base = dt.datetime(date.year, date.month, date.day, 0, 0)
    for m in range(0, 24 * 60):
        alt, az = sun.solar_position(lat, lon, base + dt.timedelta(minutes=m))
        if alt > best[0]:
            best = (alt, az)
    return best


# -- solar position, by physics ---------------------------------------------
@pytest.mark.parametrize("date,expected_decl", [
    (dt.date(2026, 6, 21), 23.44),     # summer solstice
    (dt.date(2026, 12, 21), -23.44),   # winter solstice
    (dt.date(2026, 3, 20), 0.0),       # vernal equinox
])
def test_noon_altitude_matches_latitude_and_declination(date, expected_decl):
    lat = 40.0
    alt, _az = _max_altitude_over_day(lat, -105.0, date)
    expected = 90.0 - abs(lat - expected_decl)
    assert abs(alt - expected) < 0.6, f"{date}: noon alt {alt:.2f} vs {expected:.2f}"


def test_sun_is_due_south_at_noon_in_the_north():
    _alt, az = _max_altitude_over_day(40.0, -105.0, dt.date(2026, 9, 23))
    assert abs(az - 180.0) < 1.0


def test_sun_is_due_north_at_noon_in_the_south():
    _alt, az = _max_altitude_over_day(-33.0, 151.0, dt.date(2026, 12, 21))
    assert min(az, 360.0 - az) < 1.5          # az near 0/360 == due north


def test_morning_sun_is_in_the_east():
    # a few hours after midnight UTC near this longitude is local morning
    lat, lon = 40.0, -105.0
    base = dt.datetime(2026, 6, 21, 13, 0)    # ~07:00 local (UTC-6)
    alt, az = sun.solar_position(lat, lon, base)
    assert alt > 0.0                           # sun is up
    assert 45.0 < az < 180.0                   # eastern half of the sky


def test_midnight_is_night():
    alt, _az = sun.solar_position(40.0, -105.0, dt.datetime(2026, 6, 21, 7, 0))  # ~01:00 local
    assert alt < 0.0
    assert not sun.is_daytime(alt)


# -- offset + conversion helpers --------------------------------------------
def test_utc_offset_from_longitude():
    assert sun.utc_offset_for_longitude(-89.4) == -6.0
    assert sun.utc_offset_for_longitude(0.0) == 0.0
    assert sun.utc_offset_for_longitude(151.0) == 10.0


def test_local_to_utc_subtracts_the_offset():
    local = dt.datetime(2026, 6, 21, 12, 0)
    assert sun.local_to_utc(local, -6.0) == dt.datetime(2026, 6, 21, 18, 0)
    assert sun.local_to_utc(local, 5.5) == dt.datetime(2026, 6, 21, 6, 30)


# -- the key-light mapping --------------------------------------------------
def _forward(euler_x, euler_y):
    """The QML forward (light-travel) vector for a node at (x=p, y=yaw):
    (-cos p sin yaw, sin p, -cos p cos yaw). Matches plan_to_qml_pose's frame."""
    p, y = math.radians(euler_x), math.radians(euler_y)
    return (-math.cos(p) * math.sin(y), math.sin(p), -math.cos(p) * math.cos(y))


def test_key_light_euler_cardinals():
    assert sun.key_light_euler(45.0, 180.0, 0.0) == (-45.0, 0.0)      # south
    assert sun.key_light_euler(10.0, 90.0, 0.0) == (-10.0, 90.0)      # east
    assert sun.key_light_euler(30.0, 270.0, 0.0) == (-30.0, 270.0)    # west
    # A turned north arrow rotates the whole sky with the plan. north_deg is the
    # CLOCKWISE turn of the (north-pointing) glyph from plan-up, so the sky turns
    # by -north_deg: yaw = 180 - azimuth - north_deg (0418 sign fix -- +north_deg
    # put the sun on the wrong side of a turned plan, a full 180 at north 90).
    assert sun.key_light_euler(45.0, 180.0, 90.0) == (-45.0, (180.0 - 180.0 - 90.0) % 360.0)
    assert sun.key_light_euler(45.0, 180.0, 90.0) == (-45.0, 270.0)


def test_south_sun_casts_shadows_north():
    # north_deg 0: world +y is plan-up = true north; world (x,y,z) -> QML (x,z,-y)
    ex, ey = sun.key_light_euler(45.0, 180.0, 0.0)
    fx, fy, fz = _forward(ex, ey)
    assert fy < -0.5                      # light travels downward
    world_y = -fz                         # invert (x,y,z)->(x,z,-y): world_y = -qml_z
    assert world_y > 0.5                  # ...and toward +world_y = north (shadow points north)
    assert abs(fx) < 1e-6                 # no east/west component for a due-south sun


def test_east_sun_casts_shadows_west():
    ex, ey = sun.key_light_euler(10.0, 90.0, 0.0)
    fx, _fy, fz = _forward(ex, ey)
    assert fx < -0.5                      # world_x < 0 == west (plan-right is east)
    assert abs(-fz) < 1e-6                # no north/south component for a due-east sun


def test_turned_north_puts_the_sun_on_the_right_side():
    # 0418 regression: a plan whose north arrow is turned 90 deg clockwise points
    # north to plan-RIGHT (world +x). A due-SOUTH sun is then on the plan-LEFT
    # (world -x), so its light must TRAVEL toward +x and cast shadows to the
    # right. The 0417 +north_deg sign put the sun on the wrong (right) side -- the
    # 180-degree flip Patrick saw (sun into the dining room, backwards).
    ex, ey = sun.key_light_euler(45.0, 180.0, 90.0)
    fx, fy, _fz = _forward(ex, ey)
    assert fy < 0.0                       # still shines downward
    assert fx > 0.5                       # light travels toward +world_x (shadow to the right)


# -- studio_sun: the one-moment bundle the 3D view consumes -----------------
def test_studio_sun_is_bright_and_aimed_by_day():
    # a known daytime moment: lat 40, noon-ish local, UTC-6
    local = dt.datetime(2026, 6, 21, 12, 0)
    ex, ey, b, alt, az = sun.studio_sun(40.0, -105.0, 0.0, local, -6.0)
    assert alt > 0.0 and b == sun.DAY_BRIGHTNESS
    assert ex == pytest.approx(-alt)           # pitch = -altitude
    assert ey == pytest.approx((180.0 - az) % 360.0)
    assert 120.0 < az < 240.0                  # a southern midday sun


def test_studio_sun_is_dark_at_night():
    local = dt.datetime(2026, 6, 21, 1, 0)     # ~01:00 local
    _ex, _ey, b, alt, _az = sun.studio_sun(40.0, -105.0, 0.0, local, -6.0)
    assert alt < 0.0 and b == 0.0
