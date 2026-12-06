"""Generate the ground-surface texture (environment phase -- the terrain).

Pure and Qt-free (numpy only), like `sky_texture`. A SEAMLESS (tileable) square
image of prairie grass, tiled many times across the ground plane so the plan
sits on real-looking terrain in every 3D view. `season` picks the look:

* ``"summer"`` -- prairie green, a little variation in hue and lightness, fine
  blade streaks, a few dry/pale patches;
* ``"winter"`` -- smooth white snow, very low contrast, a faint cool shadowing.

The image wraps on both axes (value noise on a torus), so tiling shows no seam.
`write_png` is reused from `sky_texture`. The asset generator writes the two
committed textures with `build_default`.
"""
from __future__ import annotations

import numpy as np

from .sky_texture import write_png

__all__ = ["generate_ground", "generate_clouds", "generate_glitter",
           "build_default", "SIZE", "SUMMER_NAME", "WINTER_NAME", "CLOUDS_NAME",
           "GLITTER_NAME"]

SIZE = 512
SUMMER_NAME = "grass_summer.png"
WINTER_NAME = "grass_winter.png"
CLOUDS_NAME = "clouds.png"
GLITTER_NAME = "glitter.png"


def _tileable_noise(size: int, cells: int, rng) -> np.ndarray:
    """Value noise in [0,1] that WRAPS on both axes (a `cells`x`cells` random
    grid, smoothstep-interpolated with modulo indices), so the texture tiles."""
    g = rng.random((cells, cells)).astype(np.float32)
    t = (np.arange(size) + 0.5) / size * cells
    i0 = np.floor(t).astype(int) % cells
    i1 = (i0 + 1) % cells
    f = t - np.floor(t)
    f = f * f * (3.0 - 2.0 * f)                       # smoothstep
    # rows then columns
    top = g[i0][:, i0] * (1 - f)[None, :] + g[i0][:, i1] * f[None, :]
    bot = g[i1][:, i0] * (1 - f)[None, :] + g[i1][:, i1] * f[None, :]
    return top * (1 - f)[:, None] + bot * f[:, None]


def _fbm(size, rng, cells0=4, octaves=5):
    out = np.zeros((size, size), np.float32)
    amp, total, cells = 1.0, 0.0, cells0
    for _ in range(octaves):
        out += amp * _tileable_noise(size, cells, rng)
        total += amp
        amp *= 0.5
        cells *= 2
    return out / total


def generate_ground(season: str = "summer", size: int = SIZE,
                    seed: int = 1771) -> np.ndarray:
    """A seamless (size, size, 4) uint8 ground texture for `season`."""
    rng = np.random.default_rng(seed)
    base = _fbm(size, rng)                            # 0..1, wraps
    fine = _fbm(size, np.random.default_rng(seed + 1), cells0=24, octaves=3)
    img = np.zeros((size, size, 3), np.float32)

    if season == "winter":
        # smooth white snow: near-white, a whisper of cool shading, low contrast
        v = 0.90 + 0.08 * (base - 0.5) + 0.03 * (fine - 0.5)
        img[..., 0] = v * 0.99
        img[..., 1] = v * 0.995
        img[..., 2] = np.clip(v * 1.0 + 0.02, 0, 1)
    else:
        # prairie green: mix a deep and a pale grass green by the noise, a touch
        # of dry/yellow in the pale patches, fine blade streaks darkening it.
        deep = np.array([0.16, 0.34, 0.12])
        pale = np.array([0.42, 0.52, 0.24])
        t = np.clip(base * 1.1, 0.0, 1.0)[..., None]
        col = deep * (1 - t) + pale * t
        streak = 0.85 + 0.15 * fine[..., None]        # fine darkening
        dry = np.clip((base - 0.72) / 0.28, 0, 1)[..., None]   # a few dry patches
        col = col * streak + dry * np.array([0.10, 0.06, -0.04])
        img = col

    out = np.clip(img, 0.0, 1.0)
    rgba = np.empty((size, size, 4), np.uint8)
    rgba[..., :3] = (out * 255.0 + 0.5).astype(np.uint8)
    rgba[..., 3] = 255
    return rgba


def generate_clouds(size: int = SIZE, seed: int = 909) -> np.ndarray:
    """A single soft CUMULUS PUFF on a transparent background (RGB white, ALPHA =
    the puff). One of these on each of a handful of camera-facing billboards
    makes a field of scattered fair-weather cumulus -- no tiled-plane grid. The
    alpha is a fluffy blob: a radial falloff lumpied up by noise, flat-ish on the
    bottom (a cumulus base) and billowy on top."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    cx = cy = (size - 1) / 2.0
    nx = (xx - cx) / (size * 0.42)                        # -1..1-ish
    ny = (yy - cy) / (size * 0.42)
    lump = _fbm(size, rng, cells0=5, octaves=4)           # billows
    # base radius pushed out by the lumps, squashed vertically a touch
    r = np.sqrt(nx * nx + (ny * 1.25) ** 2) - 0.45 * lump
    cover = np.clip(1.0 - (r - 0.30) / 0.45, 0.0, 1.0)
    cover = cover * cover * (3.0 - 2.0 * cover)           # smoothstep edges
    cover[ny > 0.35] *= np.clip(1.0 - (ny[ny > 0.35] - 0.35) / 0.4, 0, 1)  # flat base
    rgba = np.empty((size, size, 4), np.uint8)
    white = 1.0 - 0.12 * np.clip(ny, 0, 1)               # a little shading low
    rgba[..., 0] = (white * 255).astype(np.uint8)
    rgba[..., 1] = (white * 255).astype(np.uint8)
    rgba[..., 2] = (np.clip(white + 0.02, 0, 1) * 255).astype(np.uint8)
    rgba[..., 3] = (cover * 240).astype(np.uint8)
    return rgba


def generate_glitter(size: int = SIZE, seed: int = 4242,
                     n: int = 1400) -> np.ndarray:
    """A seamless sparkle texture: a sparse SCATTER of tiny cool-white specks on
    a transparent field (RGB near-white with a blue cast, ALPHA = the speck).
    Tiled on a layer over the ground and shown only at night when the moon is up,
    it reads as moonlight glittering off dew/frost -- the moon's scatter on the
    surface."""
    rng = np.random.default_rng(seed)
    rgba = np.zeros((size, size, 4), np.uint8)
    rgba[..., 0] = 220                                   # cool white
    rgba[..., 1] = 235
    rgba[..., 2] = 255
    ys = rng.integers(0, size, n)
    xs = rng.integers(0, size, n)
    a = (120 + rng.random(n) * 135).astype(np.uint8)     # per-speck brightness
    rgba[ys, xs, 3] = a                                  # 1px specks
    # a few brighter 2px sparkles
    for yy, xx, aa in zip(ys[::7], xs[::7], a[::7], strict=False):
        rgba[yy, (xx + 1) % size, 3] = max(int(rgba[yy, (xx + 1) % size, 3]), int(aa) // 2)
        rgba[(yy + 1) % size, xx, 3] = max(int(rgba[(yy + 1) % size, xx, 3]), int(aa) // 2)
    return rgba


def build_default(dir_path: str) -> None:
    """Write all committed environment textures into `dir_path`."""
    import os
    write_png(os.path.join(dir_path, SUMMER_NAME), generate_ground("summer"))
    write_png(os.path.join(dir_path, WINTER_NAME), generate_ground("winter"))
    write_png(os.path.join(dir_path, CLOUDS_NAME), generate_clouds())
    write_png(os.path.join(dir_path, GLITTER_NAME), generate_glitter())
