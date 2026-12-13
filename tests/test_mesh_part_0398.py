"""0398 §2 (stage 1): the tapered/tilted furnishing part. A `Mesh` solid beside
`Part`, with three shape helpers -- frustum (taper), rod (lean) and clump (a
seeded, faceted blob) -- all Qt-free. Stage 1 is INVISIBLE: no kind emits a Mesh
yet, so every existing preset builds exactly as before (the census). These pin
the helpers, the Part-drop-in bounding box, determinism, the triangle budget,
and that `fp3d.build_cabinet` emits a Mesh's real triangles.
"""
import pytest

from floorplanner.parametric import cabinet_geometry as cg

pytestmark = pytest.mark.furnishings

SQUARE = [(-3.0, -3.0), (3.0, -3.0), (3.0, 3.0), (-3.0, 3.0)]


def test_a_frustum_tapers_between_two_rings():
    small = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
    m = cg.frustum("trunk", "bark", SQUARE, 0.0, small, 40.0)
    assert isinstance(m, cg.Mesh)
    assert m.z0 == 0.0 and m.z1 == 40.0
    assert m.quad == ((-3.0, -3.0), (3.0, -3.0), (3.0, 3.0), (-3.0, 3.0))  # the base
    # every vertex index a face names exists
    assert all(0 <= i < len(m.verts) for tri in m.faces for i in tri)
    # a straight prism (equal rings) and a taper differ
    straight = cg.frustum("x", "bark", SQUARE, 0.0, SQUARE, 40.0)
    assert m.verts != straight.verts


def test_a_rod_leans_between_two_points():
    m = cg.rod("limb", "bark", (0.0, 0.0, 30.0), (10.0, 5.0, 45.0), 1.2, sides=8)
    assert isinstance(m, cg.Mesh)
    assert m.z0 < m.z1 and m.z1 > 44.0          # it rises to the far point
    # the rod spans both ends in x
    xs = [v[0] for v in m.verts]
    assert min(xs) < 2.0 and max(xs) > 8.0


def test_a_clump_is_a_closed_faceted_blob_bounded_by_its_size():
    m = cg.clump("leaf", "foliage", (0.0, 0.0, 50.0), 12.0, seed=1)
    assert m.tri_count() == 20                  # an icosahedron
    # bounded roughly by the size about the centre
    assert all(44.0 < v[2] < 56.0 for v in m.verts)
    # squash per axis
    flat = cg.clump("bush", "foliage", (0.0, 0.0, 20.0), (30.0, 30.0, 12.0), seed=1)
    h = flat.z1 - flat.z0
    w = flat.quad[2][0] - flat.quad[0][0]
    assert h < w                                # squashed: wider than tall


def test_the_clump_is_deterministic_from_its_seed():
    a = cg.clump("c", "foliage", (0.0, 0.0, 0.0), 10.0, seed=4242)
    b = cg.clump("c", "foliage", (0.0, 0.0, 0.0), 10.0, seed=4242)
    c = cg.clump("c", "foliage", (0.0, 0.0, 0.0), 10.0, seed=4243)
    assert a.verts == b.verts                   # same seed -> byte-for-byte
    assert a.verts != c.verts                   # a different seed moves the facets


def test_a_mesh_is_a_bounding_box_drop_in_for_a_part():
    # the elevation view and the catalog-size census read quad/z0/z1; a Mesh
    # answers with its bounding box, so they treat it as a box unchanged.
    m = cg.rod("x", "metal", (-5.0, 1.0, 2.0), (5.0, 7.0, 20.0), 1.0)
    (x0, f0), _, (x1, f1), _ = m.quad
    assert x0 == pytest.approx(min(v[0] for v in m.verts))
    assert x1 == pytest.approx(max(v[0] for v in m.verts))
    assert f1 == pytest.approx(max(v[1] for v in m.verts))
    assert m.z0 == pytest.approx(min(v[2] for v in m.verts))


def test_the_helpers_stay_within_a_sane_triangle_budget():
    # a modest tree is a trunk + a few limbs + a crown of clumps; stage 1 keeps
    # the primitives cheap so stage 2 can stay under 2,500 tris a tree.
    trunk = cg.frustum("t", "bark", SQUARE, 0.0, SQUARE, 100.0)
    limbs = [cg.rod(f"l{i}", "bark", (0, 0, 60), (i * 5, 0, 90), 1.0) for i in range(5)]
    crown = [cg.clump(f"c{i}", "foliage", (0, 0, 100), 20.0, seed=i) for i in range(40)]
    total = trunk.tri_count() + sum(x.tri_count() for x in limbs + crown)
    assert total <= 2500, total


# 0398 §3 + §3.6: the landscape KINDS (tree/shrub/firepit) and the rebuilt
# indoor plants are the ONLY kinds that emit a Mesh; every OTHER preset is
# still plain `Part`s, so the furnishings tests stay the before/after check.
MESH_KINDS = {"tree", "shrub", "firepit",
              "plant_floor", "plant_small", "table_arrangement", "floor_vase",
              # 0440: the wet room's shower trim is round rod/frustum solids
              "wet_room"}


def test_only_the_mesh_kinds_emit_a_mesh():
    # the census: every OTHER preset is still built from plain `Part`s
    for kind, preset in cg.PRESETS.items():
        st = cg.normalize_state({}, preset)
        parts = cg.cabinet_parts(st, None, 96.0)
        has_mesh = any(isinstance(p, cg.Mesh) for p in parts)
        if kind in MESH_KINDS:
            assert has_mesh, f"{kind} should emit a Mesh"
        else:
            assert all(isinstance(p, cg.Part) for p in parts), kind
            assert not has_mesh, kind


def test_build_cabinet_emits_a_mesh_as_its_own_triangles(fp, qapp, monkeypatch):
    # fp3d.build_cabinet extrudes a Part into a prism, but passes a Mesh's own
    # verts (mapped to world) and faces straight through.
    import numpy as np
    import floorplanner.viewer.fp3d as fp3d

    # fp3d loads cabinet_geometry BY PATH as CABGEO -- a separate module
    # instance -- so build its Mesh and patch its cabinet_parts (build_cabinet
    # duck-types a part by `.faces`, so a cross-instance Mesh is fine).
    cgq = fp3d.CABGEO
    mesh = cgq.frustum("blob", "foliage", SQUARE, 0.0,
                       [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)], 30.0)
    preset = {"type": "fixture", "model": "plant_floor", "width_in": 10,
              "depth_in": 10, "height_in": 30}
    monkeypatch.setattr(cgq, "cabinet_parts", lambda *a, **k: [mesh])
    out, _light = fp3d.build_cabinet(preset, {}, None,
                                     lambda x, y: (float(x), float(y)), 0.0, 96.0)
    solids = next(iter(out.values()))
    verts, faces = solids[0]
    assert isinstance(verts, np.ndarray) and isinstance(faces, np.ndarray)
    assert len(verts) == len(mesh.verts)
    assert faces.shape[0] == mesh.tri_count()   # not re-extruded into a prism


def test_the_wet_room_3d_is_not_a_front_back_mirror_of_the_plan(fp, qapp):
    # 0439: the wet room authors its plan with f = 0 at the FRONT and draws it
    # back-on-top; build_cabinet must map its depth as `f - d/2` so the 3D is
    # NOT a front/back mirror of the plan. With the fixtures on the BACK wall,
    # every chrome trim vertex must land on the FAR (+y) half, not the near one.
    import floorplanner.viewer.fp3d as fp3d
    cgq = fp3d.CABGEO
    preset = cgq.PRESETS["wet_room"]
    state = {"model": "wet_room", "fixed_side": "back", "control_side": "back",
             "head_wall": True, "head_rain": False, "head_rinse": False,
             "fixture_finish": "gold"}
    out, _light = fp3d.build_cabinet(preset, state, None,
                                     lambda x, y: (float(x), float(y)), 0.0, 96.0)
    trim = out.get("fx_gold")       # the chosen fixture finish (0441)
    assert trim, "the shower trim should be built"
    ys = [float(v[1]) for verts, _f in trim for v in verts]
    assert min(ys) > 0.0            # the back-wall trim is on the FAR half
    # the FRONT (door) wall glass is on the near half -- the two ends are apart
    glass = out.get("cabinet_glass")
    if glass:
        gy = [float(v[1]) for verts, _f in glass for v in verts]
        assert min(gy) < 0.0
