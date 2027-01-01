"""0492: the POST is a parametric furnishing -- a double-click chooses its
STYLE (square timber / newel / fluted / round) and SIZE; the plan symbol and
the 3D are drawn from that; and it still rises to the roof over it (a column).

The pure kind/geometry tests need no Qt; the 3D build loads `fp3d.py` by path."""
import importlib.util
import sys
from pathlib import Path

import pytest

from floorplanner.parametric import post_geometry as pog
from floorplanner.parametric import registry

pytestmark = pytest.mark.furnishings

ROOT = Path(__file__).resolve().parents[1]


# -- the kind ----------------------------------------------------------------
def test_the_post_is_registered_with_a_style_and_size():
    k = registry.get("post")
    assert k is not None and k.title == "Post Properties"
    keys = {s.key for s in k.specs()}
    assert {"style", "size_in", "height_in"} <= keys
    style_spec = next(s for s in k.specs() if s.key == "style")
    assert dict(style_spec.choices) == dict(pog.STYLES)


def test_the_footprint_is_a_square_of_the_size():
    assert registry.get("post").footprint({"size_in": 8}) == (8.0, 8.0)
    # the default equals the catalog 6x6, so an unedited post does not jump
    assert registry.get("post").footprint({}) == (6.0, 6.0)


def test_normalize_clamps_and_keeps_the_style():
    st = pog.normalize_state({"style": "bogus", "size_in": 999, "height_in": -5})
    assert st["style"] == "square_timber"              # unknown -> default
    assert st["size_in"] == pog.MAX_SIZE_IN
    assert st["height_in"] == pog.MIN_HEIGHT_IN


@pytest.mark.parametrize("style", [k for k, _ in pog.STYLES])
def test_the_plan_symbol_is_drawn_from_the_style(style):
    sym = registry.get("post").plan_symbol({"style": style, "size_in": 6})
    prims = sym["prims"]
    if pog.is_round(style):
        assert any(p[0] == "dot" for p in prims)        # a round section
        assert not any(p[0] == "line" for p in prims)   # no timber diagonals
    else:
        assert sum(p[0] == "line" for p in prims) == 2  # the timber X
    # every point sits within the footprint half-size
    half = 3.0
    for p in prims:
        if p[0] == "poly":
            for x, _f in p[2]:
                assert -half - 1e-6 <= x <= half + 1e-6


@pytest.mark.parametrize("style", [k for k, _ in pog.STYLES])
def test_the_profile_stacks_to_the_full_height(style):
    segs = pog.profile({"style": style, "size_in": 6}, 108.0)
    assert segs and min(s["z0"] for s in segs) == pytest.approx(0.0)
    assert max(s["z1"] for s in segs) == pytest.approx(108.0)
    if style == "square_timber":
        assert len(segs) == 1 and segs[0]["shape"] == "box"
    else:
        assert len(segs) >= 3                           # base, shaft, cap


# -- the 3D build ------------------------------------------------------------
@pytest.fixture(scope="module")
def fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_post_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _doc(style, roof=False, height=108.0):
    roofs = []
    if roof:
        roofs = [{"id": "h", "level": "L1", "ridge": [[0.0, 0.0], [200.0, 0.0]],
                  "eaves_h_in": 120.0, "ridge_h_in": 180.0,
                  "overhang_in": [0.0, 0.0], "span_in": [200.0, 200.0],
                  "gable": [True, True], "marker_end": 1}]
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "d", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": [], "walls": [], "rooms": [], "groups": [], "roofs": roofs,
            "furnishings": [{"id": "f1", "kind": "post", "level": "L1",
                             "pos": [100.0, 20.0], "rotation": 0.0,
                             "state": {"style": style, "size_in": 6,
                                       "height_in": height}}]}


@pytest.mark.parametrize("style,least", [("square_timber", 8), ("newel", 24),
                                         ("fluted", 24), ("round", 40)])
def test_a_post_builds_in_its_style(fp3d, style, least):
    model = fp3d.build_model(_doc(style), furnishings=True, floors=False)
    fm = [m for m in model.meshes if m.name.startswith("furnishings:")]
    verts = sum(len(m.verts) for m in fm)
    assert verts >= least, "the style built too little geometry"
    zmax = max(v[2] for m in fm for v in m.verts)
    # no roof: it stands at its own height_in (108), not the catalog 96
    assert zmax == pytest.approx(108.0, abs=0.5)


def test_a_post_still_rises_to_the_roof_over_it(fp3d):
    model = fp3d.build_model(_doc("square_timber", roof=True), furnishings=True,
                             floors=False)
    fm = [m for m in model.meshes if m.name.startswith("furnishings:")]
    zmax = max(v[2] for m in fm for v in m.verts)
    # the roof eaves are at 120, so the column runs past its own 108 to meet it
    assert zmax > 110.0, "a post must rise to the roof underside above it"
