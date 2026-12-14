"""GIMP Palette (.gpl) reader and writer (plain text, RGB only)."""
from __future__ import annotations


class GplError(ValueError):
    """Malformed GPL input; ``line`` is the 1-based line number."""

    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")
        self.line = line


def read_gpl(data: str | bytes) -> dict:
    if isinstance(data, (bytes, bytearray)):
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError as e:
            raise GplError(1, f"not valid UTF-8 ({e.reason})") from None
    else:
        text = data
    if text.startswith("﻿"):
        text = text[1:]
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    name: str | None = None
    columns: int | None = None
    swatches: list[tuple[int, int, int, str]] = []
    seen_header = False
    for no, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        if not seen_header:
            if line != "GIMP Palette":
                raise GplError(no, "missing 'GIMP Palette' header")
            seen_header = True
            continue
        if line.startswith("#"):
            continue
        key, sep, val = line.partition(":")
        if sep and key.strip().lower() == "name":
            name = val.strip()
            continue
        if sep and key.strip().lower() == "columns":
            try:
                columns = int(val.strip())
            except ValueError:
                raise GplError(no, f"bad Columns value {val.strip()!r}") from None
            if columns < 0:
                raise GplError(no, "Columns must be non-negative")
            continue
        parts = line.split(None, 3)
        if len(parts) < 3:
            raise GplError(no, "swatch needs three RGB values")
        try:
            rgb = [int(p) for p in parts[:3]]
        except ValueError:
            raise GplError(no, "non-integer RGB value") from None
        if any(not 0 <= v <= 255 for v in rgb):
            raise GplError(no, "RGB value out of range 0..255")
        label = parts[3].strip() if len(parts) > 3 else ""
        if not label:
            label = f"Untitled {len(swatches) + 1}"
        swatches.append((rgb[0], rgb[1], rgb[2], label))
    if not seen_header:
        raise GplError(1, "missing 'GIMP Palette' header")
    return {"name": name, "columns": columns, "swatches": swatches}


def write_gpl(swatches: list[tuple[int, int, int, str]],
              name: str | None = None, columns: int | None = None) -> str:
    def check(label: str, what: str) -> None:
        if "\n" in label or "\r" in label:
            raise ValueError(f"{what} must not contain a line break: {label!r}")

    if name is not None:
        check(name, "palette name")
    out = ["GIMP Palette\n"]
    if name is not None:
        out.append(f"Name: {name}\n")
    if columns is not None:
        out.append(f"Columns: {columns}\n")
    out.append("#\n")
    for r, g, b, label in swatches:
        check(label, "swatch name")
        for v in (r, g, b):
            if not 0 <= v <= 255:
                raise ValueError(f"RGB value out of range 0..255: {v}")
        out.append(f"{r} {g} {b} {label}\n")
    return "".join(out)
