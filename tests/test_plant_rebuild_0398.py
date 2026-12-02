"""0398 §3.6: the four indoor plants/vases rebuilt with the Mesh part.

Same kinds, same parameters, same footprints -- a new (faceted, clump-based)
look, no migration. These guard what the rebuild must not break.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from floorplanner.parametric import cabinet_geometry as cg  # noqa: E402

pytestmark = pytest.mark.furnishings

PLANTS = ("plant_floor", "plant_small", "table_arrangement", "floor_vase")


def _parts(kind, **over):
    return cg.cabinet_parts(cg.normalize_state(over, cg.PRESETS[kind]))


@pytest.mark.parametrize("kind", PLANTS)
def test_each_plant_now_carries_a_mesh(kind):
    assert any(isinstance(p, cg.Mesh) for p in _parts(kind)), kind


@pytest.mark.parametrize("kind", PLANTS)
def test_footprint_is_unchanged_exactly_the_width(kind):
    st = cg.normalize_state({}, cg.PRESETS[kind])
    parts = _parts(kind)
    xs = [x for p in parts for x, _f in p.quad]
    fs = [f for p in parts for _x, f in p.quad]
    assert max(xs) - min(xs) == pytest.approx(st["width_in"]), kind
    # a wall-mounted plant is lifted; a floor plant stands on the floor
    lift = st["floor_to_bottom_in"] if st.get("wall_mounted") else 0.0
    assert min(fs) == pytest.approx(0.0), kind
    assert min(p.z0 for p in parts) == pytest.approx(lift), kind


def test_a_wall_mounted_plant_keeps_its_clumps_after_the_lift():
    # _moved must carry a Mesh (verts + faces), not flatten it to a prism
    parts = _parts("plant_small")                    # wall_mounted
    meshes = [p for p in parts if isinstance(p, cg.Mesh)]
    assert meshes, "the lifted plant lost its Mesh head"
    lift = cg.STATE_DEFAULTS["floor_to_bottom_in"]
    st = cg.normalize_state({}, cg.PRESETS["plant_small"])
    assert min(v[2] for p in meshes for v in p.verts) >= st["floor_to_bottom_in"] - 1.0
    assert lift  # sanity: the default lift is non-zero


def test_the_three_floor_plant_species_differ_and_only_trunked_ones_have_a_log():
    def sig(sp):
        return tuple(round(co, 3) for p in _parts("plant_floor", species=sp)
                     if isinstance(p, cg.Mesh) for v in p.verts for co in v)
    assert len({sig("fig"), sig("palm"), sig("snake")}) == 3
    assert any(p.role == "fp_log" for p in _parts("plant_floor", species="fig"))
    assert any(p.role == "fp_log" for p in _parts("plant_floor", species="palm"))
    assert not any(p.role == "fp_log" for p in _parts("plant_floor", species="snake"))


@pytest.mark.parametrize("kind", PLANTS)
def test_the_mesh_is_deterministic_for_a_state(kind):
    a = [v for p in _parts(kind) if isinstance(p, cg.Mesh) for v in p.verts]
    b = [v for p in _parts(kind) if isinstance(p, cg.Mesh) for v in p.verts]
    assert a == b and a, kind


def test_species_is_a_clean_enum_and_round_trips():
    assert cg.normalize_state({"species": "palm"},
                              cg.PRESETS["plant_floor"])["species"] == "palm"
    # nonsense falls back to the default, fig
    assert cg.normalize_state({"species": "triffid"},
                              cg.PRESETS["plant_floor"])["species"] == "fig"
    assert dict(cg.PLANT_SPECIES).keys() == {"fig", "palm", "snake"}
