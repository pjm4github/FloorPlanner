import pytest

from floorplanner.exterior.color_space import (
    hex_to_linear, hex_to_rgb8, linear_to_hex, rgb8_to_hex,
)


def test_black_white():
    assert hex_to_linear("#000000") == (0.0, 0.0, 0.0)
    assert hex_to_linear("#FFFFFF") == pytest.approx((1.0, 1.0, 1.0))
    assert linear_to_hex(0.0, 0.0, 0.0) == "#000000"
    assert linear_to_hex(1.0, 1.0, 1.0) == "#FFFFFF"


def test_mid_gray_regression():
    for c in hex_to_linear("#808080"):
        assert c == pytest.approx(0.2158605, abs=1e-6)


def test_primaries():
    assert hex_to_linear("#FF0000") == pytest.approx((1.0, 0.0, 0.0))
    assert hex_to_linear("#00FF00") == pytest.approx((0.0, 1.0, 0.0))
    assert hex_to_linear("#0000FF") == pytest.approx((0.0, 0.0, 1.0))


def test_all_256_roundtrip():
    for v in range(256):
        h = rgb8_to_hex(v, v, v)
        assert linear_to_hex(*hex_to_linear(h)) == h
        h2 = rgb8_to_hex(v, 255 - v, (v * 7) % 256)
        assert linear_to_hex(*hex_to_linear(h2)) == h2


def test_clamp():
    assert linear_to_hex(-0.5, 2.0, 1.0) == "#00FFFF"


def test_lowercase_accepted_uppercase_out():
    assert hex_to_rgb8("#aabbcc") == (170, 187, 204)
    assert rgb8_to_hex(170, 187, 204) == "#AABBCC"


@pytest.mark.parametrize("bad", ["", "#FFF", "FFFFFF", "#GGGGGG", "#FFFFFFF",
                                 " #FFFFFF", "#FFFFF+"])
def test_malformed_rejected(bad):
    with pytest.raises(ValueError):
        hex_to_rgb8(bad)
