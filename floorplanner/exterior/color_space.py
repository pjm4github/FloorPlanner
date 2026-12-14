"""sRGB <-> linear-light conversion and '#RRGGBB' hex codec.

RGB only: alpha is never gamma-corrected and is not handled here.
Conversions are per-channel on floats in [0, 1]; exports clamp to [0, 1]
before rounding to a byte.
"""
from __future__ import annotations

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def srgb_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * c ** (1 / 2.4) - 0.055


def hex_to_rgb8(s: str) -> tuple[int, int, int]:
    if (not isinstance(s, str) or len(s) != 7 or s[0] != "#"
            or not all(ch in _HEX_DIGITS for ch in s[1:])):
        raise ValueError(f"malformed hex colour: {s!r}")
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def rgb8_to_hex(r: int, g: int, b: int) -> str:
    for v in (r, g, b):
        if not 0 <= v <= 255:
            raise ValueError(f"channel out of range 0..255: {v}")
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_linear(s: str) -> tuple[float, float, float]:
    r, g, b = hex_to_rgb8(s)
    return (srgb_to_linear(r / 255.0), srgb_to_linear(g / 255.0),
            srgb_to_linear(b / 255.0))


def _to_byte(lin: float) -> int:
    v = min(1.0, max(0.0, linear_to_srgb(min(1.0, max(0.0, lin)))))
    return int(round(v * 255.0))


def linear_to_hex(lr: float, lg: float, lb: float) -> str:
    return rgb8_to_hex(_to_byte(lr), _to_byte(lg), _to_byte(lb))
