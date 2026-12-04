"""0418 (phase 3b) -- the night: moon, stars, and the sky's lighting.

All pure (no display): the lunar ephemeris, the star catalog and the sky
integrator are Qt-free, so this is plain arithmetic against references and
physics invariants. The strongest check is that the sun computed through the
new `celestial` path reproduces the trusted `sun.solar_position`.
"""
import datetime as dt
import math

import pytest

from floorplanner import celestial, moon, sky, stars, sun

pytestmark = pytest.mark.geometry

# ~Madison, WI -- the site the 0417 window tests use.
LAT, LON, NORTH = 43.07447, -89.38421, 10.0


def _sun_via_celestial(when_utc):
    """The sun's apparent longitude -> RA/Dec -> alt/az, the moon/star path."""
    t = celestial.julian_century(when_utc)
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    c = (math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t))
         + math.sin(2 * m) * (0.019993 - 0.000101 * t)
         + math.sin(3 * m) * 0.000289)
    lam = (l0 + c - 0.00569 - 0.00478
           * math.sin(math.radians(125.04 - 1934.136 * t))) % 360.0
    ra, dec = celestial.ecliptic_to_equatorial(
        lam, 0.0, celestial.obliquity_deg(when_utc))
    return celestial.equatorial_to_horizontal(
        ra, dec, LAT, celestial.lst_deg(when_utc, LON))


# -- celestial --------------------------------------------------------------
def test_celestial_sun_matches_noaa_azimuth_and_altitude():
    """The equatorial->horizontal path agrees with NOAA (sun.solar_position).
    Altitude is compared only well up, where refraction (which solar_position
    adds and this path omits) is under a tenth of a degree."""
    for h in range(0, 24, 2):
        when = dt.datetime(2026, 6, 21, h)
        a1, z1 = sun.solar_position(LAT, LON, when)
        a2, z2 = _sun_via_celestial(when)
        if a1 > 1.0:                               # only compare azimuth when up
            dz = min(abs(z1 - z2), 360.0 - abs(z1 - z2))
            assert dz < 0.2, (h, z1, z2)
        if a1 > 10.0:                              # refraction negligible here
            assert abs(a1 - a2) < 0.15, (h, a1, a2)


def test_equatorial_to_horizontal_on_the_meridian():
    """A star with RA = local sidereal time is on the meridian: hour angle 0,
    due south (az 180) for a northern site, altitude 90 - (lat - dec)."""
    when = dt.datetime(2026, 3, 20, 3, 14)
    lst = celestial.lst_deg(when, LON)
    alt, az = celestial.equatorial_to_horizontal(lst, 0.0, LAT, lst)
    assert abs(alt - (90.0 - LAT)) < 1e-6
    assert abs(az - 180.0) < 1e-6


def test_polaris_sits_near_the_pole():
    when = dt.datetime(2026, 1, 1, 6)
    (name, alt, az, mag), = [s for s in stars.star_positions(LAT, LON, when)
                             if s[0] == "Polaris"]
    assert abs(alt - LAT) < 1.0                    # ~0.7 deg off the true pole
    assert min(az, 360.0 - az) < 2.0               # ~due north


# -- moon -------------------------------------------------------------------
def test_moon_phase_tracks_the_january_2026_lunation():
    """Full moon ~Jan 3 2026, new moon ~Jan 18 2026."""
    full = moon.moon_illumination(dt.datetime(2026, 1, 3, 12))
    new = moon.moon_illumination(dt.datetime(2026, 1, 18, 12))
    assert full.fraction > 0.95
    assert new.fraction < 0.05
    # between the two, waning and partly lit
    mid = moon.moon_illumination(dt.datetime(2026, 1, 10, 12))
    assert 0.3 < mid.fraction < 0.8
    assert not mid.waxing


def test_moon_position_and_limb_in_range():
    when = dt.datetime(2026, 1, 3, 12)
    alt, az = moon.moon_position(LAT, LON, when)
    assert -90.0 <= alt <= 90.0
    assert 0.0 <= az < 360.0
    ph = moon.moon_illumination(when)
    assert 0.0 <= ph.bright_limb_angle < 360.0
    assert 0.0 <= ph.fraction <= 1.0


def test_full_moon_rises_opposite_the_sun():
    """A full moon is up when the sun is down: near local midnight it should be
    above the horizon."""
    local_midnight_utc = dt.datetime(2026, 1, 4, 6)   # 00:00 local (UTC-6)
    malt, _ = moon.moon_position(LAT, LON, local_midnight_utc)
    salt, _ = sun.solar_position(LAT, LON, local_midnight_utc)
    assert salt < 0.0                                 # sun down at midnight
    assert malt > 0.0                                 # full moon up


# -- stars ------------------------------------------------------------------
def test_catalog_is_well_formed():
    assert len(stars.CATALOG) > 50
    names = [c[0] for c in stars.CATALOG]
    assert len(names) == len(set(names))              # no duplicate names
    for _name, ra_h, dec, mag in stars.CATALOG:
        assert 0.0 <= ra_h < 24.0
        assert -90.0 <= dec <= 90.0
        assert -2.0 < mag < 4.0


def test_min_altitude_filters_to_stars_that_are_up():
    when = dt.datetime(2026, 6, 21, 4)
    everything = stars.star_positions(LAT, LON, when)
    up = stars.star_positions(LAT, LON, when, min_altitude=0.0)
    assert len(everything) == len(stars.CATALOG)
    assert 0 < len(up) < len(everything)
    assert all(alt >= 0.0 for _, alt, _, _ in up)


def test_southern_star_never_rises_up_north():
    """Canopus (dec -52.7) cannot clear the horizon at latitude 43 N."""
    for h in range(0, 24, 2):
        when = dt.datetime(2026, 7, 1, h)
        (c,) = [s for s in stars.star_positions(LAT, LON, when)
                if s[0] == "Canopus"]
        assert c[1] < 0.0


# -- sky integrator ---------------------------------------------------------
def _local(h, m=0, mo=6, d=21):
    return dt.datetime(2026, mo, d, h, m)


def test_sky_noon_is_day_bright_and_starless():
    st = sky.sky_state(LAT, LON, NORTH, _local(12), -6.0)
    assert st.is_day
    assert st.key_brightness > 1.0                    # ~DAY_BRIGHTNESS
    assert st.star_brightness < 0.01
    assert st.fill_brightness > 0.95
    assert not st.moon_visible
    assert st.sky_color.startswith("#")


def test_sky_as_sun_matches_studio_sun_in_full_day():
    """High in the day the key light is exactly the 3a sun rig."""
    st = sky.sky_state(LAT, LON, NORTH, _local(12), -6.0)
    ex, ey, eb, *_ = sun.studio_sun(LAT, LON, NORTH, _local(12), -6.0)
    kp, ky, kb = st.as_sun()
    assert abs(kp - ex) < 1e-6 and abs(ky - ey) < 1e-6
    assert abs(kb - eb) < 1e-6


def test_sky_new_moon_night_is_dark_and_starry():
    st = sky.sky_state(LAT, LON, NORTH, _local(1, 0, mo=1, d=18), -6.0)
    assert not st.is_day
    assert st.key_brightness < 0.02                   # new moon: no moonlight
    assert st.star_brightness > 0.8                   # deep night, stars out
    assert st.fill_brightness < 0.3


def test_sky_full_moon_night_casts_moonlight():
    st = sky.sky_state(LAT, LON, NORTH, _local(0, 0, mo=1, d=4), -6.0)
    assert not st.is_day
    assert st.key_brightness > 0.05                   # the moon lights the scene
    assert st.moon_visible
    assert 0.0 <= st.moon_fraction <= 1.0


def test_star_scene_places_dots_on_the_dome():
    when = sun.local_to_utc(_local(1, 0, mo=1, d=18), -6.0)
    r = 1000.0
    dots = sky.star_scene(LAT, LON, NORTH, when, r, min_altitude=0.0)
    assert dots
    for x, y, z, size, bright in dots:
        assert abs(math.sqrt(x * x + y * y + z * z) - r) < 1e-3   # on the dome
        assert y >= -1e-6                              # up-stars have y >= 0
        assert 0.3 < size < 1.6
        assert 0.2 < bright < 1.3


def test_sky_colors_are_valid_hex():
    for h in range(0, 24, 3):
        st = sky.sky_state(LAT, LON, NORTH, _local(h), -6.0)
        for col in (st.sky_color, st.key_color):
            assert len(col) == 7 and col[0] == "#"
            int(col[1:], 16)                           # parses as hex
