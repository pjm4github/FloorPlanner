"""A bright-star catalog and where each star stands in the local sky (3b).

Pure and Qt-free, built on `celestial.py`. `CATALOG` is a curated list of the
brightest stars plus the ones that draw the shapes people recognise (Orion,
the Big Dipper, Cassiopeia, the Southern Cross, Pegasus, Scorpius), each as
`(name, right_ascension_hours, declination_degrees, visual_magnitude)` at the
J2000 epoch. `star_positions(lat, lon, when_utc)` turns the catalog into
`(name, altitude, azimuth, magnitude)` for the site and instant, azimuth
clockwise from true north -- the same convention the sun and moon use, so the
3D sky places a star with the same arithmetic.

Catalogue positions are J2000 and uncorrected for precession/aberration -- a
fraction of a degree over a human lifetime, invisible at a star dot's size.
Brighter stars have SMALLER magnitudes (Sirius -1.46); the renderer maps
magnitude to size and brightness.
"""
from __future__ import annotations

import datetime as _dt

from . import celestial

__all__ = ["CATALOG", "star_positions"]

#: (name, RA hours, Dec degrees, visual magnitude), J2000.
CATALOG: list[tuple[str, float, float, float]] = [
    ("Sirius", 6.7525, -16.716, -1.46),
    ("Canopus", 6.3992, -52.696, -0.74),
    ("Arcturus", 14.2610, 19.182, -0.05),
    ("Vega", 18.6156, 38.784, 0.03),
    ("Capella", 5.2782, 45.998, 0.08),
    ("Rigel", 5.2423, -8.202, 0.13),
    ("Procyon", 7.6550, 5.225, 0.34),
    ("Betelgeuse", 5.9195, 7.407, 0.50),
    ("Achernar", 1.6286, -57.237, 0.46),
    ("Hadar", 14.0637, -60.373, 0.61),
    ("Altair", 19.8464, 8.868, 0.76),
    ("Acrux", 12.4433, -63.099, 0.76),
    ("Aldebaran", 4.5987, 16.509, 0.85),
    ("Antares", 16.4901, -26.432, 1.09),
    ("Spica", 13.4199, -11.161, 1.04),
    ("Pollux", 7.7553, 28.026, 1.14),
    ("Fomalhaut", 22.9608, -29.622, 1.16),
    ("Deneb", 20.6905, 45.280, 1.25),
    ("Mimosa", 12.7953, -59.689, 1.25),
    ("Regulus", 10.1395, 11.967, 1.35),
    ("Adhara", 6.9770, -28.972, 1.50),
    ("Castor", 7.5767, 31.888, 1.57),
    ("Gacrux", 12.5194, -57.113, 1.63),
    ("Shaula", 17.5601, -37.104, 1.62),
    ("Bellatrix", 5.4188, 6.350, 1.64),
    ("Elnath", 5.4382, 28.608, 1.65),
    ("Miaplacidus", 9.2200, -69.717, 1.67),
    ("Alnilam", 5.6036, -1.202, 1.69),
    ("Alnitak", 5.6793, -1.943, 1.74),
    ("Mintaka", 5.5334, -0.299, 2.23),
    ("Saiph", 5.7958, -9.670, 2.09),
    ("Alioth", 12.9004, 55.960, 1.76),
    ("Dubhe", 11.0621, 61.751, 1.79),
    ("Alkaid", 13.7923, 49.313, 1.85),
    ("Mizar", 13.3987, 54.925, 2.04),
    ("Merak", 11.0307, 56.382, 2.37),
    ("Phecda", 11.8972, 53.695, 2.44),
    ("Megrez", 12.2570, 57.033, 3.31),
    ("Polaris", 2.5302, 89.264, 1.98),
    ("Schedar", 0.6751, 56.537, 2.24),
    ("Caph", 0.1530, 59.150, 2.28),
    ("Cih", 0.9451, 60.717, 2.47),
    ("Ruchbah", 1.4303, 60.235, 2.68),
    ("Segin", 1.9066, 63.670, 3.38),
    ("Hamal", 2.1195, 23.462, 2.00),
    ("Algol", 3.1361, 40.956, 2.12),
    ("Mirfak", 3.4054, 49.861, 1.79),
    ("Alnair", 22.1372, -46.961, 1.74),
    ("Alhena", 6.6285, 16.399, 1.93),
    ("Denebola", 11.8177, 14.572, 2.11),
    ("Alphard", 9.4597, -8.659, 1.98),
    ("Markab", 23.0793, 15.205, 2.49),
    ("Scheat", 23.0629, 28.083, 2.42),
    ("Algenib", 0.2206, 15.184, 2.83),
    ("Alpheratz", 0.1398, 29.091, 2.06),
    ("Mirach", 1.1622, 35.621, 2.05),
    ("Almach", 2.0650, 42.330, 2.10),
    ("Rasalhague", 17.5822, 12.560, 2.08),
    ("Kaus Australis", 18.4029, -34.385, 1.85),
    ("Nunki", 18.9211, -26.297, 2.05),
    ("Enif", 21.7364, 9.875, 2.39),
]


def star_positions(lat_deg: float, lon_deg: float, when_utc: _dt.datetime,
                   min_altitude: float | None = None
                   ) -> list[tuple[str, float, float, float]]:
    """`(name, altitude, azimuth, magnitude)` for every catalog star at the
    site (east longitude positive) and instant. With `min_altitude` set, only
    stars at least that many degrees above the horizon are returned (pass 0.0
    for those currently up)."""
    lst = celestial.lst_deg(when_utc, lon_deg)
    out = []
    for name, ra_h, dec, mag in CATALOG:
        alt, az = celestial.equatorial_to_horizontal(ra_h * 15.0, dec,
                                                      lat_deg, lst)
        if min_altitude is not None and alt < min_altitude:
            continue
        out.append((name, alt, az, mag))
    return out
