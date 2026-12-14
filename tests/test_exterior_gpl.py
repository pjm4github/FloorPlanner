from pathlib import Path

import pytest

from floorplanner.exterior.gpl import GplError, read_gpl, write_gpl

FIX = Path(__file__).parent / "fixtures" / "exterior" / "farmhouse_exterior.gpl"


def test_fixture_lone_cr_tail():
    raw = FIX.read_bytes()
    assert raw.endswith(b"\n\r\n")
    d = read_gpl(raw)
    assert d["name"] == "Farmhouse Exterior"
    assert d["columns"] == 4
    assert d["swatches"] == [
        (242, 239, 230, "Warm White"), (52, 56, 58, "Charcoal"),
        (135, 149, 128, "Sage Green"), (181, 139, 94, "Natural Oak")]


def test_write_read_roundtrip():
    sw = [(1, 2, 3, "A b"), (255, 0, 9, "A b"), (0, 0, 0, "Z")]
    text = write_gpl(sw, name="N", columns=3)
    assert text.startswith("GIMP Palette\nName: N\nColumns: 3\n#\n")
    d = read_gpl(text)
    assert d["swatches"] == sw and d["name"] == "N" and d["columns"] == 3
    assert read_gpl(write_gpl(d["swatches"])) ["swatches"] == sw
    assert read_gpl(text.encode("utf-8")) == d


def test_comments_blank_crlf_bom():
    t = "﻿GIMP Palette\r\n\r\n# c\r\nName: X\r\n1 2 3 One\r\n\r\n4 5 6 Two\r\n"
    d = read_gpl(t.encode("utf-8"))
    assert d["swatches"] == [(1, 2, 3, "One"), (4, 5, 6, "Two")]
    assert d["name"] == "X" and d["columns"] is None


def test_absent_name_label():
    d = read_gpl("GIMP Palette\n1 2 3\n4 5 6 \n7 8 9 Named\n")
    assert [s[3] for s in d["swatches"]] == ["Untitled 1", "Untitled 2", "Named"]


@pytest.mark.parametrize("body,line", [
    ("1 2\n", 2), ("1 2 x A\n", 2), ("1 2 256 A\n", 2), ("0 0 -1 A\n", 2),
    ("1 2 3 ok\n9 9 9.5 bad\n", 3)])
def test_bad_row_line_number(body, line):
    with pytest.raises(GplError) as ei:
        read_gpl("GIMP Palette\n" + body)
    assert ei.value.line == line
    assert f"line {line}:" in str(ei.value)


def test_bad_header_and_columns():
    with pytest.raises(GplError) as ei:
        read_gpl("\nNope\n1 2 3 A\n")
    assert ei.value.line == 2
    with pytest.raises(GplError):
        read_gpl("GIMP Palette\nColumns: -1\n")


def test_newline_in_name_rejected():
    with pytest.raises(ValueError):
        write_gpl([(1, 2, 3, "a\nb")])
    with pytest.raises(ValueError):
        write_gpl([(1, 2, 3, "a\rb")])
    with pytest.raises(ValueError):
        write_gpl([], name="x\ny")
