"""0397 §2 / 0398 §3.5 (Patrick, 2026-12-01): outdoor furnishings -- the pergola
(this file grows with the gas grill and the ceiling fan). Qt-free: the
calculator and the registered kinds only; the editor wiring is in
tests/test_furnishings_item_0397.py.
"""
import pytest

from floorplanner.parametric import cabinet_geometry as cg
from floorplanner.parametric import findings as F
from floorplanner.parametric import registry

pytestmark = pytest.mark.furnishings

OUTDOOR = ("pergola", "gas_grill", "ceiling_fan")


def _st(kind, **over):
    return cg.normalize_state(over, cg.PRESETS[kind])


def _parts(kind, **over):
    return cg.cabinet_parts(_st(kind, **over))


def _by(parts):
    return {p.name: p for p in parts}


def _ext(parts, i):
    vals = [q[i] for p in parts for q in p.quad]
    return min(vals), max(vals)


def _top(parts):
    return max(p.z1 for p in parts)


def test_the_outdoor_kinds_are_presets_registered_and_evaluate_clean():
    for name in OUTDOOR:
        assert name in cg.PRESETS, name
        kind = registry.get(name)
        assert kind is not None and registry.is_parametric(name)
        derived, fs = kind.evaluate(kind.normalize({}), {"room_style": None})
        assert derived["parts"] and not F.blocks(fs), name
        assert kind.summary(kind.normalize({}), derived, {})[0][0] == "Fixture"
        assert kind.to_state(kind.normalize({})) == {}, name


def test_no_outdoor_part_carries_a_role_without_a_material():
    for name in OUTDOOR:
        st = _st(name)
        mats = cg.resolve_materials(st)
        for p in cg.cabinet_parts(st):
            assert p.role in mats, (name, p.name, p.role)


# -- the pergola ---------------------------------------------------------------
def test_the_pergola_footprint_is_its_width_and_depth():
    parts = _parts("pergola", width_in=180.0, depth_in=140.0)
    x0, x1 = _ext(parts, 0)
    f0, f1 = _ext(parts, 1)
    assert abs((x1 - x0) - 180.0) < 1e-6
    assert f0 >= -1e-6 and abs(f1 - 140.0) < 1e-6
    assert abs(cg.footprint(_st("pergola", width_in=180.0, depth_in=140.0))[0]
               - 180.0) < 1e-6


def test_the_pergola_tops_out_at_its_height():
    assert abs(_top(_parts("pergola", height_in=108.0)) - 108.0) < 1e-6


def test_a_free_pergola_stands_on_four_posts():
    names = set(_by(_parts("pergola")))
    posts = {n for n in names if n.startswith("post-")}
    assert len(posts) == 4, posts
    assert "ledger" not in names


def test_attached_drops_the_back_posts_for_a_ledger():
    names = set(_by(_parts("pergola", attached=True)))
    assert "post-back-l" not in names and "post-back-r" not in names
    assert "post-front-l" in names and "post-front-r" in names
    assert "ledger" in names, "an attached pergola needs a wall ledger"


def test_the_lattice_appears_only_on_the_named_sides():
    none = {n for n in _by(_parts("pergola", lattice="none"))}
    assert not any(n.startswith("lat-") for n in none)
    back = {n for n in _by(_parts("pergola", lattice="back"))}
    assert any(n.startswith("lat-back") for n in back)
    assert not any(n.startswith("lat-left") or n.startswith("lat-right")
                   for n in back)
    both = {n for n in _by(_parts("pergola", lattice="back_and_sides"))}
    assert any(n.startswith("lat-left") for n in both)
    assert any(n.startswith("lat-right") for n in both)


def test_closer_rafter_spacing_makes_more_rafters():
    wide = [p for p in _parts("pergola", rafter_spacing_in=24.0)
            if p.name.startswith("rafter-")]
    tight = [p for p in _parts("pergola", rafter_spacing_in=12.0)
             if p.name.startswith("rafter-")]
    assert len(tight) > len(wide), (len(tight), len(wide))


def test_the_pergola_dimensions_clamp_to_range():
    st = _st("pergola", width_in=10.0, depth_in=400.0, height_in=200.0,
             rafter_spacing_in=2.0)
    assert st["width_in"] == 72.0 and st["depth_in"] == 240.0
    assert st["height_in"] == 120.0 and st["rafter_spacing_in"] == 12.0


def test_the_plan_symbol_is_drawn_from_the_parameters():
    k = registry.get("pergola")
    prims = k.plan_symbol({})["prims"]
    assert prims[0][0] == "outline"
    assert any(p[0] == "panel" for p in prims)          # the posts
    assert any(p[0] == "poly" and p[1] == "dashed" for p in prims)  # rafters


# -- the gas grill -------------------------------------------------------------
def test_more_burners_make_a_wider_grill():
    small = _st("gas_grill", burners=2)["width_in"]
    big = _st("gas_grill", burners=6)["width_in"]
    assert big > small
    # cooking width is about 9 in a burner
    assert abs((_st("gas_grill", burners=4)["width_in"]
                - _st("gas_grill", burners=2)["width_in"]) - 18.0) < 1e-6


def test_both_shelves_widen_the_footprint_over_one():
    none = _st("gas_grill", grill_shelves="none")["width_in"]
    one = _st("gas_grill", grill_shelves="left")["width_in"]
    both = _st("gas_grill", grill_shelves="both")["width_in"]
    assert none < one < both


def test_a_built_in_grill_has_no_cart_wheels_or_shelves():
    st = _st("gas_grill", grill_base="built_in", grill_shelves="both",
             side_burner=True)
    assert st["grill_shelves"] == "none" and st["side_burner"] is False
    names = set(_by(cg.cabinet_parts(st)))
    assert "cart" not in names and not any(n == "wheel" for n in names)
    assert not any(n.startswith("shelf-") for n in names)
    assert "base" in names


def test_a_cart_grill_rolls_on_wheels_with_a_knob_per_burner():
    parts = _parts("gas_grill", burners=5)
    names = [p.name for p in parts]
    assert names.count("wheel") == 2 and names.count("leg") == 2
    assert sum(1 for n in names if n.startswith("knob-")) == 5


def test_the_lid_stands_up_when_open():
    closed = _by(_parts("gas_grill", lid="closed"))
    opened = _by(_parts("gas_grill", lid="open"))
    assert any(n.startswith("lid-") for n in closed)
    assert "lid-open" in opened
    assert _top(_parts("gas_grill", lid="open")) >= _top(_parts("gas_grill",
                                                                lid="closed"))


def test_the_side_burner_needs_a_shelf():
    with_shelf = _by(_parts("gas_grill", grill_shelves="right", side_burner=True))
    assert "side-burner" in with_shelf
    no_shelf = _st("gas_grill", grill_shelves="none", side_burner=True)
    assert no_shelf["side_burner"] is False      # cannot sit on a missing shelf


def test_the_black_finish_changes_the_body_material():
    stainless = cg.resolve_materials(_st("gas_grill", grill_finish="stainless"))
    black = cg.resolve_materials(_st("gas_grill", grill_finish="black"))
    assert stainless["grill"] != black["grill"]


def test_the_grill_is_not_a_light():
    assert cg.light_source(_st("gas_grill"), 96.0) is None


# -- the ceiling fan -----------------------------------------------------------
def test_the_fan_footprint_is_the_span_square_for_any_blade_count():
    for blades in (3, 4, 5):
        parts = _parts("ceiling_fan", blades=blades, span_in=60.0)
        x0, x1 = _ext(parts, 0)
        f0, _f1 = _ext(parts, 1)
        assert abs((x1 - x0) - 60.0) < 1e-6, blades       # the sweep disc pins it
        assert abs(f0) < 1e-6, blades
        assert cg.footprint(_st("ceiling_fan", span_in=60.0)) == (60.0, 60.0)


def test_the_fan_has_a_blade_per_blade_count_and_hangs_from_the_ceiling():
    parts = _parts("ceiling_fan", blades=4)
    names = [p.name for p in parts]
    assert sum(1 for n in names if n.startswith("blade-")) == 4
    assert "motor" in names and "downrod" in names and "canopy" in names
    assert cg.is_mounted(_st("ceiling_fan"))                # nothing on the floor
    # the canopy sits at the ceiling
    canopy = next(p for p in cg.cabinet_parts(_st("ceiling_fan"), None, 108.0)
                  if p.name == "canopy")
    assert abs(canopy.z1 - 108.0) < 1e-6


def test_the_light_kit_makes_the_fan_a_light():
    assert cg.light_source(_st("ceiling_fan", light="kit"), 96.0) is not None
    assert cg.light_source(_st("ceiling_fan", light="none"), 96.0) is None
    assert any(p.role == "lens" for p in _parts("ceiling_fan", light="kit"))
    assert not any(p.role == "lens" for p in _parts("ceiling_fan", light="none"))


def test_a_long_downrod_trips_one_clearance_advisory_that_never_blocks():
    k = registry.get("ceiling_fan")
    _d, clean = k.evaluate(k.normalize({"downrod_in": 0}), {"ceiling_in": 96.0})
    assert not any(x.rule_id == "fan.clearance" for x in clean)
    _d, low = k.evaluate(k.normalize({"downrod_in": 24}), {"ceiling_in": 96.0})
    adv = [x for x in low if x.rule_id == "fan.clearance"]
    assert len(adv) == 1 and not F.blocks(low) and not F.needs_ack(low)
    assert "84 in" in adv[0].message


def test_blade_finish_wood_differs_from_the_fan_body():
    same = cg.resolve_materials(_st("ceiling_fan", blade_finish="same"))
    wood = cg.resolve_materials(_st("ceiling_fan", blade_finish="wood"))
    assert same["blade"] == same["fan"] and wood["blade"] != wood["fan"]
