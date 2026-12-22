"""The 3D walls are CLIPPED TO THE ROOF -- Patrick's own instruction on
R5a's check, 2026-09-13, the authority for this change (0065-ruling.md
sec2, quoted as that ruling requires): *"The only minor change we need is
to clip the walls to the roof when viewing in 3D. At the moment the walls
stick up through the roof."*

`fp3d._wall_under_roofs` caps every solid piece of a wall at the surface
of the roof whose TERRITORY (R4d/R4g's visible region, or the whole
footprint of a lone roof) it lies under, exactly -- the wall quad is split
by the territory's cell edges and the roof's own plane-change lines, so
each piece's cap is one plane and the level sets at the piece's top and
base are found by exact interpolation, never sampled. A wall the roof does
not reach keeps its height; a plan whose roofs all clear their wall tops
builds byte-identically to a plan with no roofs at all.

Qt-free, like every fp3d test: the module is loaded by path.
"""
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.viewer

ROOT = Path(__file__).resolve().parents[1]


def _load_fp3d():
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_wall_clip_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def fp3d():
    return _load_fp3d()


# A 300x200 shell (tests/test_viewer_model.py's own), the ridge running the
# FULL length at plan y=100 so both gable walls stand under the ridge ends;
# eaves 80 / ridge 132 over 96in walls, span 100 either side -- the roof
# crosses the wall top at |perp| = (132 - 96) / 0.52 = 69.23in, the same
# closed form tests/test_roof_clip.py and test_roof_clip_trace.py use.
EAVES_H, RIDGE_H, SPAN, WALL_H = 80.0, 132.0, 100.0, 96.0
SLOPE = (RIDGE_H - EAVES_H) / SPAN
# the cap sits CAP_DROP under the roof's top surface (its underside plus a
# half-inch of clearance -- Patrick's second look: capped exactly at the
# surface, "the wall pokes through the roof in 3D view at some angles")
CAP_DROP = 4.5
PERP_THRESH = (RIDGE_H - CAP_DROP - WALL_H) / SLOPE     # 60.576923...
EXT_T = 6.0                                     # fp3d's exterior wall thickness


def _roof(eaves_h=EAVES_H, ridge_h=RIDGE_H, ridge=((0, 100), (300, 100)),
          span=(SPAN, SPAN), rid="rf1", overhang=0.0):
    return {"id": rid, "level": "L1", "ridge": [list(ridge[0]), list(ridge[1])],
            "eaves_h_in": eaves_h, "ridge_h_in": ridge_h, "overhang_in": overhang,
            "span_in": list(span), "gable": [True, True]}


def _doc(roofs, extra_walls=(), openings=None):
    d = {"levels": [{"id": "L1", "elevation_in": 0.0, "height_in": WALL_H}],
         "vertices": [
             {"id": "v1", "x": 0, "y": 0}, {"id": "v2", "x": 300, "y": 0},
             {"id": "v3", "x": 300, "y": 200}, {"id": "v4", "x": 0, "y": 200},
             {"id": "v5", "x": 500, "y": 0}, {"id": "v6", "x": 600, "y": 0}],
         "walls": [
             {"id": "w1", "level": "L1", "v1": "v1", "v2": "v2", "type": "exterior"},
             {"id": "w2", "level": "L1", "v1": "v2", "v2": "v3", "type": "exterior"},
             {"id": "w3", "level": "L1", "v1": "v3", "v2": "v4", "type": "exterior"},
             {"id": "w4", "level": "L1", "v1": "v4", "v2": "v1", "type": "exterior"},
         ] + list(extra_walls),
         "rooms": [], "furnishings": [], "roofs": list(roofs)}
    if openings:
        d["walls"][0]["openings"] = openings
    return d


def _wall_verts(model):
    parts = [m.verts for m in model.meshes if m.name.startswith("walls:")]
    assert parts, "no wall mesh built -- the check would be vacuous"
    return np.vstack(parts)


def _build(fp3d, doc, **kw):
    model = fp3d.build_model(doc, furnishings=False, floors=False, **kw)
    assert not model.notes, model.notes
    return model


def _not_a_gable_face(doc, verts, t=EXT_T, tol=3.0):
    """0487: a KEEP mask over `verts`, False where a vertex lies on a PLAIN
    (non-dormer, non-shed) roof's own gable-end face -- the wall the roof now
    builds at an open or interior end. The wall-clip invariants below are about
    the HOUSE walls, so that roof-owned material is masked out."""
    keep = np.ones(len(verts), dtype=bool)
    px, py = verts[:, 0], -verts[:, 1]                 # world -> plan
    for rf in doc.get("roofs", []):
        if rf.get("host") or rf.get("form") == "shed":
            continue
        (x1, y1), (x2, y2) = rf["ridge"]
        ln = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        nx, ny = -uy, ux
        sl, sr = rf.get("span_in", [0.0, 0.0])
        gable = rf.get("gable", [True, True])
        for e, (ex, ey) in ((0, (x1, y1)), (1, (x2, y2))):
            if not gable[e]:
                continue
            along = (px - ex) * ux + (py - ey) * uy
            across = (px - ex) * nx + (py - ey) * ny
            keep &= ~((np.abs(along) <= t + tol)
                      & (across >= -sr - tol) & (across <= sl + tol))
    return keep


def _surface_z(x_w, y_w):
    """The wall cap under the fixture roof at a world point (plan y = -y_w),
    written out independently of roofclip: ridge at plan y=100, minus the
    drop to the underside."""
    return RIDGE_H - SLOPE * abs(-y_w - 100.0) - CAP_DROP


# --------------------------------------------------------------------------
# the instruction itself: nothing sticks up through the roof
# --------------------------------------------------------------------------
def test_no_wall_vertex_rises_above_the_roof_surface(fp3d):
    assert fp3d.WALL_CAP_BELOW_ROOF_IN == CAP_DROP == fp3d.ROOF_T + 0.5
    v = _wall_verts(_build(fp3d, _doc([_roof()])))
    over = [(x, y, z) for x, y, z in v if z > _surface_z(x, y) + 1e-6]
    assert not over, f"{len(over)} wall vertices above the roof, e.g. {over[:3]}"
    # positive control: without the roof the same walls reach their full height
    v0 = _wall_verts(_build(fp3d, _doc([]), roofs=False))
    assert v0[:, 2].max() == pytest.approx(WALL_H)


def test_the_gable_wall_top_follows_the_slope_all_the_way_to_the_ridge(fp3d):
    """The x=0 wall runs across the roof, perpendicular to the ridge: it is
    the GABLE WALL, and it CLIMBS (Patrick, 2026-10-06, 0223-report.md
    sec3: *"the wall which is covered by the roof to extend up to meet the
    roof"*). Capped at the eaves underside at its two corners (plan
    y=0/200), its top follows the slope the whole way and peaks under the
    ridge at the ridge's underside -- ABOVE the 96in storey. Before this
    the wall flattened at its own top at |perp| = PERP_THRESH and a roof
    triangle hid the gable above it; that version of this test is in the
    history."""
    v = _wall_verts(_build(fp3d, _doc([_roof()])))
    g = v[np.abs(v[:, 0]) <= EXT_T / 2 + 1e-6]          # the x=0 wall's own verts
    assert len(g) >= 8

    def has(y_w, z):
        return bool(np.any(np.isclose(g[:, 1], y_w, atol=1e-6)
                           & np.isclose(g[:, 2], z, atol=1e-6)))

    assert has(0.0, EAVES_H - CAP_DROP) and has(-200.0, EAVES_H - CAP_DROP), \
        "corners not at the eaves underside"
    assert has(-100.0, RIDGE_H - CAP_DROP), "the gable wall must peak under the ridge"
    assert g[:, 2].max() == pytest.approx(RIDGE_H - CAP_DROP)
    assert not has(-(100.0 - PERP_THRESH), WALL_H), \
        "the wall still flattens at its own top: it did not climb"
    # every vertex of the wall's top sits on the roof's underside: the top
    # IS the slope, not a flat at any height
    top = g[g[:, 2] > 1e-6]
    assert np.allclose(top[:, 2], [_surface_z(x, y) for x, y, _ in top], atol=1e-6)


def test_the_eaves_wall_with_no_overhang_is_capped_by_the_continued_plane(fp3d):
    """With overhang 0 the eave line lies ON the eaves wall's centreline, so
    its outer half is outside the footprint. It is still capped -- by the
    plane continued past the eave -- so no fin of wall stands beside the
    eave: every vertex of the plan y=0 wall sits on or under the plane."""
    v = _wall_verts(_build(fp3d, _doc([_roof()])))
    e = v[np.abs(v[:, 1]) <= EXT_T / 2 + 1e-6]           # the plan y=0 wall
    assert len(e) >= 8
    assert e[:, 2].max() <= EAVES_H - CAP_DROP + SLOPE * EXT_T / 2 + 1e-6
    assert e[:, 2].max() > EAVES_H - CAP_DROP - SLOPE * EXT_T / 2 - 1e-6, \
        "capped far below the eave -- the plane was not what did the capping"


# --------------------------------------------------------------------------
# what must NOT change
# --------------------------------------------------------------------------
def test_a_roof_that_clears_every_wall_top_leaves_the_eaves_walls_byte_identical(fp3d):
    """A roof whose underside clears every wall top cuts nothing -- the
    walls PARALLEL to its ridge (the eaves walls, plan y=0 and y=200)
    build byte-identically to a plan with no roof. The two GABLE walls
    (x=0, x=300) are the exception since 2026-10-06: they climb to the
    roof even when it clears them, which is the whole point of the climb.
    0487: with the gable walls removed the roof builds its OWN gable-end
    faces in their place, so the eaves walls are byte-identical as the
    mesh's leading rows, with those gable faces following."""
    hi = _roof(eaves_h=WALL_H + CAP_DROP + 2.0, ridge_h=142.0)   # underside clears 96

    def eaves_only(doc):
        doc["walls"] = [w for w in doc["walls"] if w["id"] in ("w1", "w3")]
        return doc

    with_roof = _wall_verts(_build(fp3d, eaves_only(_doc([hi]))))
    without = _wall_verts(_build(fp3d, eaves_only(_doc([])), roofs=False))
    # the eaves walls build byte-identically -- they come first in the mesh.
    # 0487: with the gable walls removed, the roof now builds its OWN gable-end
    # faces where they stood; those follow the eaves walls and are the only
    # difference from the no-roof plan.
    n = len(without)
    assert with_roof.shape[0] > n, "the roof's own gable faces are built too"
    assert np.array_equal(with_roof[:n], without)
    # and the gable walls, with the same roof, do climb
    v = _wall_verts(_build(fp3d, _doc([hi])))
    gable = v[np.abs(v[:, 0]) <= EXT_T / 2 + 1e-6]
    assert gable[:, 2].max() == pytest.approx(142.0 - CAP_DROP), "the gable wall climbed"
    v0 = _wall_verts(_build(fp3d, _doc([]), roofs=False))
    assert v0[:, 2].max() == pytest.approx(WALL_H)


def test_a_wall_the_roof_does_not_reach_keeps_its_height(fp3d):
    far = {"id": "w9", "level": "L1", "v1": "v5", "v2": "v6", "type": "exterior"}
    v = _wall_verts(_build(fp3d, _doc([_roof()], [far])))
    far_v = v[v[:, 0] > 400.0]
    assert len(far_v) == 8, "the far wall should be one plain box"
    assert far_v[:, 2].max() == pytest.approx(WALL_H)


def test_a_window_header_wholly_above_the_roof_is_gone_and_the_sill_wall_stays(fp3d):
    """On the eaves wall (roof at ~80in) a window with its head at 90in has
    a header piece 90..96 that lies entirely above the roof: dropped. Its
    under-sill piece (0..30) and the piers stay, all under the plane."""
    op = [{"id": "o1", "kind": "window", "code": "3050",
           "anchor": {"from": "start", "offset_in": 100}, "sill_in": 30.0,
           "head_in": 90.0}]
    model = _build(fp3d, _doc([_roof()], openings=op))
    assert model.stats["openings"] == 1
    v = _wall_verts(model)
    e = v[np.abs(v[:, 1]) <= EXT_T / 2 + 1e-6]
    assert e[:, 2].max() <= EAVES_H - CAP_DROP + SLOPE * EXT_T / 2 + 1e-6
    # the under-sill piece survives: a flat top at z=30, the opening's width
    sill = e[np.isclose(e[:, 2], 30.0)]
    assert len(sill) >= 4 and sill[:, 0].max() - sill[:, 0].min() == pytest.approx(30.0)
    # and nothing of the header: no vertex between the head and the wall top
    assert not np.any((e[:, 2] > 90.0 - 1e-6) & (e[:, 2] <= WALL_H + 1e-6))


def test_a_roof_on_another_level_does_not_cap_this_levels_walls(fp3d):
    doc = _doc([dict(_roof(), level="L2")])
    doc["levels"].append({"id": "L2", "elevation_in": 120.0, "height_in": 96.0})
    v = _wall_verts(_build(fp3d, doc, levels=["L1"]))
    assert v[:, 2].max() == pytest.approx(WALL_H)


# --------------------------------------------------------------------------
# two roofs: each caps its OWN territory
# --------------------------------------------------------------------------
def test_under_a_cross_gable_the_wing_caps_the_wall_not_the_mains_phantom(fp3d):
    """tests/test_roof_intersection.py's L (eaves lowered to 80): a wall
    at plan y=350 runs across the wing's body (x 140..260), outside the
    main's footprint (y 100..300). Under the wing it is capped by the
    WING's surface -- 130 at the ridge x=200, 80 at its eaves x=140/260 --
    and beyond the wing, where no roof is, it stands full height."""
    main = _roof(eaves_h=80.0, ridge_h=150.0, ridge=((0, 200), (400, 200)),
                 span=(100, 100), rid="main")
    wing = _roof(eaves_h=80.0, ridge_h=130.0, ridge=((200, 250), (200, 500)),
                 span=(60, 60), rid="wing")
    doc = {"levels": [{"id": "L1", "elevation_in": 0.0, "height_in": WALL_H}],
           "vertices": [{"id": "a", "x": 100, "y": 350}, {"id": "b", "x": 300, "y": 350}],
           "walls": [{"id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "interior"}],
           "rooms": [], "furnishings": [], "roofs": [main, wing]}
    # the subject is how w1 is capped; both roofs are plain gables and now
    # build their own gable-end faces (0487) at the main's x=0/400 and the
    # wing's y=250/500 -- roof-owned material, masked out of this wall check
    v = _wall_verts(_build(fp3d, doc))
    v = v[_not_a_gable_face(doc, v)]
    wing_slope = (130.0 - 80.0) / 60.0
    for x, y, z in v:
        if 140.0 + 1e-6 < x < 260.0 - 1e-6:
            assert z <= 130.0 - wing_slope * abs(x - 200.0) - CAP_DROP + 1e-6, (x, y, z)
    # at the wing's eave line the capped piece ends at the eaves height and
    # the uncovered piece beyond it stands at the wall top: a real step,
    # because nothing roofs the wall there
    at_eave = v[np.isclose(v[:, 0], 140.0)]
    assert np.any(np.isclose(at_eave[:, 2], 80.0 - CAP_DROP)), "no capped vertex at the eave"
    assert np.any(np.isclose(at_eave[:, 2], WALL_H)), "no full-height vertex beyond it"
    outside = v[v[:, 0] < 140.0 - 4.0]
    assert outside[:, 2].max() == pytest.approx(WALL_H)


def test_the_capped_wall_is_a_closed_solid_with_outward_tops(fp3d):
    """Every capped piece is a `_prism_slab` on a flat base: its top ring is
    on the surface, its bottom ring at the piece's base, and the top cap's
    normal points up -- so the walls still light like walls."""
    model = _build(fp3d, _doc([_roof()]))
    mesh = next(m for m in model.meshes if m.name == "walls:exterior")
    v, f = mesh.verts, mesh.faces
    ups = 0
    for a, b, c in f:
        n = np.cross(v[b] - v[a], v[c] - v[a])
        if abs(n[2]) > 1e-9 and v[a][2] > 1.0 and v[b][2] > 1.0 and v[c][2] > 1.0:
            assert n[2] > 0, "a top face wound downward"
            ups += 1
    assert ups >= 4, "no top faces found -- vacuous"
    assert math.isfinite(v[:, 2].max())


# --------------------------------------------------------------------------
# his own fixture: the three-ridge plan
# --------------------------------------------------------------------------
def test_on_the_three_ridge_fixture_no_wall_rises_above_the_roof_owning_its_ground(fp3d):
    """Every wall vertex under some roof's territory sits on or under THAT
    roof's surface -- the territories being the same `compute_roof_clips`
    result the roofs themselves are built from. Positive control first:
    built without roofs, the same walls do stand above the roof surfaces.

    0487: this fixture has NO exterior walls, so every roof now builds its own
    gable-end faces. Those are the gable exception (like a climbing gable wall,
    2026-10-06) -- a roof's gable can stand above a LOWER roof it abuts -- so
    they are masked out (`_not_a_gable_face`); this check is about the house
    walls, which still sit under the roof capping their ground. The 120in reach
    is read off the house (interior) walls, the gable faces being roof-owned."""
    import json
    RC = fp3d.ROOFCLIP
    assert RC is not None
    doc = json.loads((ROOT / "fixtures" / "threeRidgeFloorplan.json").read_text())
    geoms = [RC.RoofGeom.from_record(rf) for rf in doc["roofs"]]
    per = RC.compute_roof_clips(geoms)
    terr = [(g, list(per[id(g)].region.cells) if per[id(g)].region is not None
             else [RC.footprint_polygon(g)]) for g in geoms]

    def owner_surface(x_w, y_w):
        pt = RC.Pt(x_w, -y_w)
        for g, cells in terr:
            if any(RC._contains(c, pt) for c in cells):
                return RC.surface_height(g, pt) - CAP_DROP
        return None

    def above(model):
        n = 0
        v = _wall_verts(model)
        v = v[_not_a_gable_face(doc, v)]
        for x, y, z in v:
            h = owner_surface(x, y)
            if h is not None and z > h + 1e-6:
                n += 1
        return n

    # the fixture's own walls (96in) never top its 96in eaves, so the
    # viewer's wall-height override (its own --wall-height) raises them to
    # 120in: through every slope, under all three territories at once
    control = fp3d.build_model(doc, furnishings=False, floors=False, roofs=False,
                               wall_height=120.0)
    assert above(control) > 0, "control: the unclipped walls never reach the roofs"
    clipped = fp3d.build_model(doc, furnishings=False, floors=False,
                               wall_height=120.0)
    assert above(clipped) == 0
    interior = next(m for m in clipped.meshes if m.name == "walls:interior").verts
    assert interior[:, 2].max() == pytest.approx(120.0),         "some wall must still reach 120in where a ridge clears it"
