"""Generate the planetarium sky texture (phase 3c -- the night sky in the walk
view). Pure and Qt-free (numpy only), so it is tested and generated without a
display.

An EQUIRECTANGULAR RGBA image of the whole celestial sphere in EQUATORIAL
coordinates: column x runs right ascension 0h..24h (0..360 deg) left to right,
row y runs declination +90 deg (top) .. -90 deg (bottom). The renderer maps it
onto the inside of a sky dome and rotates that dome by the site's sidereal time
and latitude (see `sky.dome_orientation`) so Sirius, Vega, Orion and the Dipper
sit where they truly are for the date and time.

Three layers, faint to bright:

* the MILKY WAY -- a soft luminous band along the galactic plane (placed on the
  REAL galactic equator via the J2000 galactic pole), brightest toward the
  galactic centre, broken up by procedural clumps so it is not a clean stripe;
* a FAINT STAR FIELD -- thousands of procedural dim stars (a stylized fill, so
  the sky reads full between the named stars); deterministic from a seed;
* the CATALOG STARS -- the real bright stars (`stars.CATALOG`) at their true
  right ascension / declination, sized and whitened by magnitude so Sirius and
  Vega stand out.

`generate_sky` returns the RGBA array; `write_png` saves it (no Qt). The asset
generator calls `build_default` to write the committed texture.
"""
from __future__ import annotations

import math
import struct
import zlib

import numpy as np

from . import stars as _stars

__all__ = ["generate_sky", "write_png", "build_default",
           "galactic_latitude", "DEFAULT_SIZE", "TEXTURE_NAME"]

#: the committed texture's pixel size (width, height); 2:1 for equirectangular.
#: 2048x1024 is plenty for a sky dome and keeps GPU memory modest (one map).
DEFAULT_SIZE = (2048, 1024)
TEXTURE_NAME = "sky_equirect.png"

# J2000 north galactic pole and the galactic centre's position angle (deg).
_RA_NGP = 192.859508
_DEC_NGP = 27.128336
_L_OMEGA = 32.932     # galactic longitude of the ascending node on the equator


def galactic_latitude(ra_deg: np.ndarray, dec_deg: np.ndarray) -> np.ndarray:
    """Galactic latitude b (degrees) for equatorial ra/dec (degrees). The Milky
    Way band is |b| small; b is measured from the north galactic pole."""
    ra = np.radians(ra_deg)
    dec = np.radians(dec_deg)
    ra_ngp = math.radians(_RA_NGP)
    dec_ngp = math.radians(_DEC_NGP)
    sin_b = (np.sin(dec) * math.sin(dec_ngp)
             + np.cos(dec) * math.cos(dec_ngp) * np.cos(ra - ra_ngp))
    return np.degrees(np.arcsin(np.clip(sin_b, -1.0, 1.0)))


def galactic_longitude(ra_deg: np.ndarray, dec_deg: np.ndarray) -> np.ndarray:
    """Galactic longitude l (degrees, 0..360) -- used to brighten the Milky Way
    toward the galactic centre (l=0)."""
    ra = np.radians(ra_deg)
    dec = np.radians(dec_deg)
    ra_ngp = math.radians(_RA_NGP)
    dec_ngp = math.radians(_DEC_NGP)
    y = np.cos(dec) * np.sin(ra - ra_ngp)
    x = (np.sin(dec) * math.cos(dec_ngp)
         - np.cos(dec) * math.sin(dec_ngp) * np.cos(ra - ra_ngp))
    return (np.degrees(np.arctan2(y, x)) + _L_OMEGA) % 360.0


def _smooth_noise(shape, scale, rng):
    """Cheap smooth noise in [0,1]: a few octaves of coarse random grids, bilinear
    upsampled. Keeps the Milky Way clumpy without a noise dependency."""
    h, w = shape
    out = np.zeros(shape, dtype=np.float32)
    amp = 1.0
    total = 0.0
    for octave in range(4):
        gh = max(2, int(h / (scale / (octave + 1))))
        gw = max(2, int(w / (scale / (octave + 1))))
        grid = rng.random((gh, gw)).astype(np.float32)
        ys = np.linspace(0, gh - 1, h)
        xs = np.linspace(0, gw - 1, w)
        y0 = np.floor(ys).astype(int)
        x0 = np.floor(xs).astype(int)
        y1 = np.minimum(y0 + 1, gh - 1)
        x1 = np.minimum(x0 + 1, gw - 1)
        fy = (ys - y0)[:, None]
        fx = (xs - x0)[None, :]
        top = grid[y0][:, x0] * (1 - fx) + grid[y0][:, x1] * fx
        bot = grid[y1][:, x0] * (1 - fx) + grid[y1][:, x1] * fx
        out += amp * (top * (1 - fy) + bot * fy)
        total += amp
        amp *= 0.5
    return out / total


def generate_sky(width: int = DEFAULT_SIZE[0], height: int = DEFAULT_SIZE[1],
                 seed: int = 20260101, n_faint: int = 9000) -> np.ndarray:
    """The equirectangular RGBA sky as a (height, width, 4) uint8 array."""
    rng = np.random.default_rng(seed)
    img = np.zeros((height, width, 3), dtype=np.float32)

    # ----- the Milky Way band, on the real galactic plane --------------------
    xs = (np.arange(width) + 0.5) / width * 360.0            # RA deg
    ys = 90.0 - (np.arange(height) + 0.5) / height * 180.0   # Dec deg
    ra_grid, dec_grid = np.meshgrid(xs, ys)
    b = galactic_latitude(ra_grid, dec_grid)
    gl = galactic_longitude(ra_grid, dec_grid)
    # a soft band in |b|, widened and dimmed away from the galactic centre
    centre = 0.55 + 0.45 * np.cos(np.radians(gl))            # bright toward l=0
    band = np.exp(-(b / 11.0) ** 2) * centre
    clump = 0.45 + 0.55 * _smooth_noise((height, width), 180.0, rng)
    mw = np.clip(band * clump, 0.0, 1.0) ** 1.3
    # a cool, faintly warm glow (brightened: the dome uses ONE baseColorMap, no
    # emissive boost, so the texture itself carries the whole look).
    img[..., 0] += mw * 0.46
    img[..., 1] += mw * 0.50
    img[..., 2] += mw * 0.62

    # ----- the faint procedural star field -----------------------------------
    # uniform on the sphere: ra uniform, dec via arcsin so poles aren't crowded
    fra = rng.random(n_faint) * 360.0
    fdec = np.degrees(np.arcsin(rng.random(n_faint) * 2.0 - 1.0))
    fx = (fra / 360.0 * width).astype(int) % width
    fy = ((90.0 - fdec) / 180.0 * height).astype(int).clip(0, height - 1)
    # magnitudes ~ exponential: many faint, few brighter (never as bright as the
    # catalog); intensity ~ 0.12..0.5
    fint = 0.22 + 0.55 * rng.random(n_faint) ** 2.0
    np.add.at(img, (fy, fx, 0), fint * 0.9)
    np.add.at(img, (fy, fx, 1), fint * 0.95)
    np.add.at(img, (fy, fx, 2), fint)

    # ----- the real catalog stars (true positions, bright) -------------------
    for _name, ra_h, dec_d, mag in _stars.CATALOG:
        cx = int(ra_h / 24.0 * width) % width
        cy = int((90.0 - dec_d) / 180.0 * height)
        if not (0 <= cy < height):
            continue
        inten = min(1.0, max(0.5, 1.35 - 0.15 * mag))       # brighter = whiter
        rad = 1 if mag > 2.2 else (2 if mag > 0.5 else 3)   # bright = bigger
        _stamp(img, cx, cy, rad, inten, width, height)

    out = np.clip(img, 0.0, 1.0)
    rgba = np.empty((height, width, 4), dtype=np.uint8)
    rgba[..., :3] = (out * 255.0 + 0.5).astype(np.uint8)
    rgba[..., 3] = 255
    return rgba


def _stamp(img, cx, cy, rad, inten, width, height):
    """A soft round star: a bright core with a 1px falloff, wrapping in RA."""
    for dy in range(-rad, rad + 1):
        yy = cy + dy
        if not (0 <= yy < height):
            continue
        for dx in range(-rad, rad + 1):
            d = math.hypot(dx, dy)
            if d > rad + 0.5:
                continue
            f = inten * max(0.0, 1.0 - d / (rad + 1.0))
            xx = (cx + dx) % width
            img[yy, xx, 0] = min(1.0, img[yy, xx, 0] + f)
            img[yy, xx, 1] = min(1.0, img[yy, xx, 1] + f)
            img[yy, xx, 2] = min(1.0, img[yy, xx, 2] + f * 1.02)


def write_png(path: str, rgba: np.ndarray) -> None:
    """Write an (h,w,4) uint8 array as a PNG, no Qt / PIL (zlib + struct)."""
    h, w = rgba.shape[:2]
    raw = bytearray()
    for y in range(h):
        raw.append(0)                       # filter type 0
        raw.extend(rgba[y].tobytes())
    comp = zlib.compress(bytes(raw), 6)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        fh.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)))
        fh.write(chunk(b"IDAT", comp))
        fh.write(chunk(b"IEND", b""))


def build_default(path: str) -> None:
    """Generate and write the committed sky texture at the default size."""
    write_png(path, generate_sky())
