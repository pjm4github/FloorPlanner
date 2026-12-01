"""0398 §3: the landscape kinds -- tree, shrub, firepit -- built from the
stage-1 Mesh part (frustum/rod/clump). Footprints are the canopy / the width,
the kinds stand on the ground, the firepit lights when lit, and the meshes are
deterministic and within the triangle budget. The generic census
(test_cabinet_geometry, test_extrudability, test_viewer_model) is the
before/after check for the unchanged kinds.
"""
import pytest
from PyQt6.QtCore import QPointF

from floorplanner.parametric import cabinet_geometry as cg
from floorplanner.parametric import findings as F
from floorplanner.parametric import registry

pytestmark = pytest.mark.furnishings

KINDS = ("tree", "shrub", "firepit")
BUDGET = {"tree": 2500, "shrub": 800, "firepit": 1500}


def _st(kind, **over):
    return cg.normalize_state(over, cg.PRESETS[kind])


def _parts(kind, **over):
    return cg.cabinet_parts(_st(kind, **over))


def _tris(parts):
    return sum(p.tri_count() if hasattr(p, "faces") else 2 for p in parts)


def test_the_landscape_kinds_register_and_evaluate_clean():
    for kind in KINDS:
        assert kind in cg.PRESETS
        k = registry.get(kind)
        assert k is not None and registry.is_parametric(kind)
        d, fs = k.evaluate(k.normalize({}), {"room_style": None})
        assert d["parts"] and not F.blocks(fs) and not F.needs_ack(fs), kind
        assert k.summary(k.normalize({}), d, {})[0][0] == "Fixture"
        assert k.to_state(k.normalize({})) == {}, kind


def test_no_landscape_part_lacks_a_material():
    for kind in KINDS:
        st = _st(kind)
        mats = cg.resolve_materials(st)
        for p in cg.cabinet_parts(st):
            assert p.role in mats, (kind, p.name, p.role)


@pytest.mark.parametrize("kind", KINDS)
def test_footprint_is_exact_and_on_the_ground(kind):
    parts = _parts(kind)
    xs = [q[0] for p in parts for q in p.quad]
    fs = [q[1] for p in parts for q in p.quad]
    assert abs((max(xs) - min(xs)) - cg.footprint(_st(kind))[0]) < 1e-6
    assert abs(min(fs)) < 1e-6
    assert abs(min(p.z0 for p in parts)) < 1e-6          # stands on the floor


@pytest.mark.parametrize("kind", KINDS)
def test_within_the_triangle_budget(kind):
    assert _tris(_parts(kind)) <= BUDGET[kind], kind


def test_a_tree_footprint_is_the_canopy():
    assert cg.footprint(_st("tree", canopy_in=240.0)) == (240.0, 240.0)


def test_broadleaf_and_conifer_build_differently():
    broad = {p.name for p in _parts("tree", species="broadleaf")}
    con = {p.name for p in _parts("tree", species="conifer")}
    assert any(n.startswith("leaf-") for n in broad)      # a leafy crown
    assert any(n.startswith("cone-") for n in con) and not any(
        n.startswith("cone-") for n in broad)


def test_the_shrub_has_no_trunk():
    names = {p.name for p in _parts("shrub")}
    assert not any("trunk" in n for n in names)
    assert sum(1 for n in names if n.startswith("clump-")) >= 8


def test_the_firepit_lights_only_when_lit():
    assert cg.light_source(_st("firepit", lit=True), 96.0) is not None
    assert cg.light_source(_st("firepit", lit=False), 96.0) is None
    assert any(p.role == "flame" for p in _parts("firepit", lit=True))
    assert not any(p.role == "flame" for p in _parts("firepit", lit=False))


def test_wood_firepit_has_logs_gas_has_a_pan():
    wood = {p.name for p in _parts("firepit", fuel="wood")}
    gas = {p.name for p in _parts("firepit", fuel="gas")}
    assert any(n.startswith("log-") for n in wood) and "pan" not in wood
    assert "pan" in gas and not any(n.startswith("log-") for n in gas)


def test_a_square_firepit_has_four_walls():
    sq = {p.name for p in _parts("firepit", firepit_shape="square")}
    assert sum(1 for n in sq if n.startswith("stone-")) == 4


def test_the_meshes_are_deterministic():
    a = _parts("tree")
    b = _parts("tree")
    av = [v for p in a if hasattr(p, "faces") for v in p.verts]
    bv = [v for p in b if hasattr(p, "faces") for v in p.verts]
    assert av == bv and av                                # same state -> same mesh


@pytest.mark.parametrize("kind", KINDS)
def test_kind_places_and_round_trips(fp, qapp, scene, kind):
    it = fp.make_furnishing(kind, QPointF(0, 0))
    scene.addItem(it)
    assert it.is_parametric() and it.extra_state() == {}
    dlg = it.make_properties_dialog()
    assert dlg is not None and dlg._derived["parts"] and dlg._widgets
    assert dlg.try_accept()                               # advisories never block
    dlg.deleteLater()
