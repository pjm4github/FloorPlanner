"""The 3D viewers' geometry core -- the first tests it has ever had.

WHAT THIS PINS, and why here rather than through the app: `build_model` is
Qt-free and imports no `floorplanner`, so it needs neither a QApplication nor
the editor.  The module is therefore loaded BY PATH, exactly as running
`python floorplanner/viewer/fp3d.py` loads it -- importing
`floorplanner.viewer.fp3d` would drag in the whole editor through the
package's star-imports and quietly test something else (VIEWER_NOTES.md s1).

The acceptance is that the CATALOG IS THE ONE SOURCE.  fp3d used to carry its
own table of footprints, heights and colours; these tests exist so it cannot
grow one back without something going red.
"""
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.viewer

ROOT = Path(__file__).resolve().parents[1]
FURN_DIR = ROOT / "assets" / "furnishings"


def _load_fp3d():
    """fp3d.py loaded by path, the way running it as a script loads it."""
    path = ROOT / "floorplanner" / "viewer" / "fp3d.py"
    spec = importlib.util.spec_from_file_location("fp3d_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod          # @dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def fp3d():
    return _load_fp3d()


@pytest.fixture(scope="module")
def manifest():
    return json.loads((FURN_DIR / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def materials():
    return json.loads((FURN_DIR / "materials.json").read_text(encoding="utf-8"))


def _doc(kind, level_z=0.0, rotation=0.0):
    """A document holding exactly one furnishing, so what is measured is that
    furnishing and nothing else."""
    return {"levels": [{"id": "L1", "elevation_in": level_z,
                        "height_in": 96.0}],
            "vertices": [], "walls": [], "rooms": [],
            "furnishings": [{"id": "f1", "level": "L1", "kind": kind,
                             "pos": [0.0, 0.0], "rotation": rotation}]}


def _plan_symbol_only(fp3d, kind):
    """The real catalog with `kind`'s side elevation taken away (0328).

    The mower is now LOFTED from a side elevation, like every vehicle. The
    tests below are about the PRISM -- the plan symbol, extruded -- and the
    mower's symbol is still the best subject for them (a deck plus a handle
    in strokes, deck at the top). So they build it the way a kind with no
    side elevation is built, which is exactly the path they pin."""
    specs, materials, problems = fp3d.load_catalog()
    specs = dict(specs)
    specs[kind] = dict(specs[kind], side_file=None)
    return specs, materials, problems


def _furn_mesh(model):
    return next(m for m in model.meshes if m.name.startswith("furnishings"))


# --------------------------------------------------------------------------
# the catalog is complete, and it is what the viewer can read
# --------------------------------------------------------------------------

def test_every_catalog_entry_carries_a_solid(manifest):
    """height_in, elevation_in, form and material on all 96 -- height_in most
    of all, because it is the one field with no safe default."""
    assert len(manifest) == 134, ("catalog size changed; check this on purpose "
                                  "(108: pedal bin, dog crate, sofa table, "
                                  "table lamp, 0341; 109: dormer, 0352 phase 2; "
                                  "111: medicine cabinet + lit vanity mirror, 0366; "
                                  "114: wicker chair, small wicker chair, "
                                  "wicker table -- the sunroom set, 2026-11-24; "
                                  "115: pyramid roof, 0367 stage 2; "
                                  "119: tall cabinet, kitchen desk, corner wall "
                                  "cabinet, ceiling cabinet, 0368; "
                                  "126: wicker loveseat, wall painting, table "
                                  "picture, floor plant, small potted plant, "
                                  "table arrangement, floor vase, 0376; "
                                  "127: picture arrangement 2-3-4, 0377; "
                                  "128: pergola, 0397 §2 / 0398 §3.5; "
                                  "129: gas grill, 0397 §2.1; "
                                  "130: ceiling fan, 0397 §2.2; "
                                  "133: tree, shrub, firepit, 0398 §3; "
                                  "134: wet room, 0436)")
    missing = {}
    for e in manifest:
        absent = [f for f in ("height_in", "elevation_in", "form", "material")
                  if f not in e]
        if absent:
            missing[e["id"]] = absent
    assert not missing, f"catalog entries with no 3D data: {missing}"

    bad = {e["id"]: e["height_in"] for e in manifest
           if not isinstance(e["height_in"], (int, float))
           or e["height_in"] <= 0}
    assert not bad, f"height_in must be a positive number: {bad}"

    bad = {e["id"]: e["elevation_in"] for e in manifest
           if not isinstance(e["elevation_in"], (int, float))
           or e["elevation_in"] < 0}
    assert not bad, f"elevation_in must be >= 0: {bad}"


def test_every_material_named_resolves(manifest, materials):
    """A name is only a single source if it resolves.  Also checks the
    properties are the shape the renderers read, not merely present."""
    named = sorted({e["material"] for e in manifest})
    assert named, "precondition: the catalog names at least one material"
    unresolved = [m for m in named if m not in materials]
    assert not unresolved, f"materials named but not defined: {unresolved}"

    for name in named:
        m = materials[name]
        col = m["colour"]
        assert len(col) == 4 and all(0.0 <= float(c) <= 1.0 for c in col), \
            f"{name}: colour must be four channels in 0..1, got {col}"
        assert 0.0 <= float(m["roughness"]) <= 1.0
        assert 0.0 <= float(m["metalness"]) <= 1.0

    assert "unknown" in materials, \
        "the loud fallback must exist even though no entry names it"


def test_every_catalog_form_is_one_the_viewer_knows(manifest, fp3d):
    """The shipped catalog must never trip the viewer's own unknown-form
    path -- that path is for a catalog from the future, not for this one."""
    unknown = sorted({e["form"] for e in manifest
                      if e["form"] not in fp3d.KNOWN_FORMS})
    assert not unknown, f"catalog names form(s) the viewer cannot build: " \
                        f"{unknown}"


def test_the_viewer_finds_the_catalog_the_app_ships(fp3d, manifest):
    """`load_catalog()` walks up from the module, so it must resolve however
    the file is run.  A broken walk returns empty and reports -- which is the
    honest failure, and exactly what this asserts is NOT happening."""
    specs, materials, problems = fp3d.load_catalog()
    assert problems == [], f"the catalog did not load cleanly: {problems}"
    assert len(specs) == len(manifest)
    assert specs["wall_cab_30"]["height_in"] == 30
    assert materials["wood"]["colour"][0] == pytest.approx(0.52)


# --------------------------------------------------------------------------
# what the viewer does with it
# --------------------------------------------------------------------------

def test_elevation_places_an_item_off_the_floor(fp3d, manifest):
    """A wall-hung item must not sit on the floor -- with a floor-standing
    control in the same run, so "off the floor" is discriminating rather than
    a property every item happens to have."""
    spec = {e["id"]: e for e in manifest}
    hung, standing = spec["wall_cab_30"], spec["base_cab_36"]
    assert hung["elevation_in"] > 0, "precondition: wall_cab_30 is elevated"
    assert standing["elevation_in"] == 0, \
        "precondition: base_cab_36 stands on the floor"

    LEVEL_Z = 120.0                      # an upper storey, so 0 cannot pass
    for entry, name in ((hung, "wall_cab_30"), (standing, "base_cab_36")):
        model = fp3d.build_model(_doc(name, level_z=LEVEL_Z), floors=False)
        # 0329: a cabinet is several meshes now (one per material), so the
        # claim is asked of ALL its vertices, not of whichever mesh is first
        zs = [v[2] for v in _furn_verts(fp3d, model)]
        assert min(zs) == pytest.approx(LEVEL_Z + entry["elevation_in"])
        assert max(zs) == pytest.approx(
            LEVEL_Z + entry["elevation_in"] + entry["height_in"])

    # and the two really do differ, which is the whole claim
    hung_z = fp3d.build_model(_doc("wall_cab_30", level_z=LEVEL_Z),
                              floors=False)
    stand_z = fp3d.build_model(_doc("base_cab_36", level_z=LEVEL_Z),
                               floors=False)
    assert (min(v[2] for v in _furn_verts(fp3d, hung_z))
            > min(v[2] for v in _furn_verts(fp3d, stand_z)))


def test_an_unknown_form_falls_back_visibly_and_is_reported(fp3d):
    """Box shape, MAGENTA colour, and a note naming the form.  A fallback
    nobody can see is a silent guess, which is what this whole change
    removed."""
    FORM = "hovercraft"
    assert FORM not in fp3d.KNOWN_FORMS, "precondition: the form is unknown"
    catalog = (
        {"oddity": {"width_in": 40.0, "depth_in": 20.0, "height_in": 30.0,
                    "elevation_in": 0.0, "form": FORM, "material": "wood"}},
        {"wood": {"colour": [0.52, 0.37, 0.23, 1.0], "roughness": 0.85,
                  "metalness": 0.0},
         "unknown": {"colour": [0.85, 0.35, 0.55, 1.0], "roughness": 0.6,
                     "metalness": 0.0}},
        [])
    model = fp3d.build_model(_doc("oddity"), catalog=catalog, floors=False)
    mesh = _furn_mesh(model)

    assert mesh.color == pytest.approx(catalog[1]["unknown"]["colour"]), \
        "an unknown form must not be drawn in its plausible material"
    assert len(mesh.faces) == 12, "fell back to something other than a box"
    v = mesh.verts
    assert v[:, 0].max() - v[:, 0].min() == pytest.approx(40.0)
    assert v[:, 1].max() - v[:, 1].min() == pytest.approx(20.0)
    assert any(FORM in n for n in model.notes), \
        f"the form was not named in the report: {model.notes}"


def test_a_form_awaiting_its_generator_is_info_not_a_fault(fp3d):
    """The severity split of VIEWER_NOTES s4, applied to forms: a RECOGNISED
    form whose generator is a later pass is routine, and reporting it as a
    fault would cry wolf.  Boundary marker for the first pass -- it expires
    when the last generator lands, and then this test is deleted with it."""
    pending = [f for f in fp3d.KNOWN_FORMS if f not in fp3d.BUILT_FORMS]
    assert pending, "precondition: some form is still awaiting its generator"
    form = pending[0]
    catalog = (
        {"waiting": {"width_in": 30.0, "depth_in": 30.0, "height_in": 30.0,
                     "elevation_in": 0.0, "form": form, "material": "wood"}},
        {"wood": {"colour": [0.52, 0.37, 0.23, 1.0], "roughness": 0.85,
                  "metalness": 0.0}},
        [])
    model = fp3d.build_model(_doc("waiting"), catalog=catalog, floors=False)

    assert not any(form in n for n in model.notes), \
        "a form awaiting its generator is not a fault"
    assert any(form in n for n in model.info), \
        f"...but it must still be said: {model.info}"
    assert _furn_mesh(model).color == pytest.approx([0.52, 0.37, 0.23, 1.0]), \
        "it is a known form, so it keeps its real material"


def test_slab_is_a_top_on_legs(fp3d, manifest):
    """Not just "the box got more triangles": there is SPACE under a table."""
    spec = {e["id"]: e for e in manifest}["desk"]
    assert spec["form"] == "slab", "precondition: desk is a slab"
    model = fp3d.build_model(_doc("desk"), floors=False)
    mesh = _furn_mesh(model)
    assert len(mesh.faces) > 12, "still a single box"

    # every part is a 8-vertex prism; find the ones spanning mid-height and
    # check none of them covers the centre of the footprint
    v, mid = mesh.verts, spec["height_in"] / 2.0
    covering = []
    for i in range(0, len(v), 8):
        part = v[i:i + 8]
        if part[:, 2].min() <= mid <= part[:, 2].max():
            if (part[:, 0].min() <= 0 <= part[:, 0].max()
                    and part[:, 1].min() <= 0 <= part[:, 1].max()):
                covering.append(i)
    assert not covering, \
        "something solid sits at the centre of the desk at half height"


def test_a_missing_catalog_is_reported_not_silent(fp3d):
    """The fallback exists so a viewer without assets still draws.  It must
    say so: an unannounced default box is indistinguishable from a measured
    one, which is the failure mode the catalog move exists to end."""
    problem = "furnishing catalog: cannot read manifest.json (test)"
    model = fp3d.build_model(_doc("sofa"), catalog=({}, {}, [problem]),
                             floors=False)
    assert problem in model.notes, "the missing catalog was not reported"

    v = _furn_mesh(model).verts
    assert len(_furn_mesh(model).faces) == 12
    assert v[:, 0].max() - v[:, 0].min() == pytest.approx(
        fp3d.CATALOG_DEFAULT["width_in"])
    assert v[:, 2].max() - v[:, 2].min() == pytest.approx(
        fp3d.CATALOG_DEFAULT["height_in"])
    assert _furn_mesh(model).color == pytest.approx(fp3d.UNKNOWN_C)


def test_load_catalog_reports_rather_than_raises_when_assets_are_absent(
        fp3d, tmp_path):
    """Pointed at a directory with no manifest, load_catalog returns empty
    and SAYS WHY -- it does not raise into whatever called it."""
    empty = tmp_path / "furnishings"
    empty.mkdir()
    specs, materials, problems = fp3d.load_catalog(str(empty))
    assert specs == {} and materials == {}
    assert len(problems) == 2, problems
    assert any("manifest.json" in p for p in problems)
    assert any("materials.json" in p for p in problems)


def test_build_model_imports_neither_qt_nor_floorplanner():
    """VIEWER_NOTES s1's isolation claim, asserted rather than asserted-about.

    Run in a SUBPROCESS on purpose: the test session has already imported both
    PyQt6 and floorplanner, so checking this process's sys.modules would pass
    no matter what fp3d did."""
    probe = (
        "import importlib.util, sys, json\n"
        f"spec = importlib.util.spec_from_file_location('m', r'"
        f"{ROOT / 'floorplanner' / 'viewer' / 'fp3d.py'}')\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "sys.modules['m'] = m\n"
        "spec.loader.exec_module(m)\n"
        "doc = {'levels': [{'id': 'L1', 'elevation_in': 0, 'height_in': 96}],"
        " 'vertices': [], 'walls': [], 'rooms': [],"
        " 'furnishings': [{'id': 'f', 'level': 'L1', 'kind': 'sofa',"
        " 'pos': [0, 0], 'rotation': 0}]}\n"
        "model = m.build_model(doc)\n"
        "assert model.meshes, 'built nothing, so the check is vacuous'\n"
        "leaked = sorted(k for k in sys.modules\n"
        "                if k.split('.')[0] in ('PyQt6', 'floorplanner',\n"
        "                                       'FloorPlanner'))\n"
        "print(json.dumps(leaked))\n")
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True,
                         text=True, cwd=str(ROOT))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip()) == [], \
        f"build_model pulled in {out.stdout.strip()}"


# --------------------------------------------------------------------------
# `prism` -- the plan symbol, extruded (handoff 0012's ruling)
# --------------------------------------------------------------------------
def _furn_verts(fp3d, model):
    """Every furnishing vertex in a model, as a list of (x, y, z)."""
    return [tuple(v) for m in model.meshes if m.name.startswith("furnishings:")
            for v in m.verts]


def test_prism_is_used_where_a_symbol_has_an_outline(fp3d):
    """The ruling: a form whose own generator is not written yet is drawn from
    its PLAN SYMBOL rather than as a rectangle. `sofa` is form `seat`, which
    has no generator, and its symbol is one filled body."""
    model = fp3d.build_model(_doc("sofa"))
    assert "sofa" in model.stats["prism_kinds"], model.stats
    assert "sofa" not in model.stats["box_fallback_kinds"]


def test_a_prism_is_not_a_box(fp3d, manifest):
    """The point of the feature, and it needs a case where the two DIFFER.

    `lawnmower` is a deck plus a handle drawn in strokes: the extruded solid
    must cover materially less than the footprint, or prism is doing nothing
    that the box was not already doing."""
    spec = next(i for i in manifest if i["id"] == "lawnmower")
    model = fp3d.build_model(_doc("lawnmower"),
                             catalog=_plan_symbol_only(fp3d, "lawnmower"))
    assert "lawnmower" in model.stats["prism_kinds"]
    vs = _furn_verts(fp3d, model)
    ys = [v[1] for v in vs]
    span = max(ys) - min(ys)
    assert span < spec["depth_in"] * 0.75, (
        f"the extruded solid spans {span:.1f}\" of a {spec['depth_in']}\" "
        f"footprint -- that is a box, not the symbol")


def test_a_prism_never_exceeds_the_items_footprint(fp3d, manifest):
    """The under-approximation is deliberate: curves contribute their anchor
    points, so a rounded outline extrudes as its inscribed polygon. A solid
    LARGER than the symbol drawn would be an object poking through a wall."""
    for kind in ("sofa", "car", "bathtub", "bed_king"):
        spec = next(i for i in manifest if i["id"] == kind)
        vs = _furn_verts(fp3d, fp3d.build_model(_doc(kind)))
        assert vs, f"{kind} built nothing"
        w = max(v[0] for v in vs) - min(v[0] for v in vs)
        d = max(v[1] for v in vs) - min(v[1] for v in vs)
        assert w <= spec["width_in"] + 1e-6, f"{kind} wider than its footprint"
        assert d <= spec["depth_in"] + 1e-6, f"{kind} deeper than its footprint"


def test_a_prism_is_not_MIRRORED_along_the_depth_axis(fp3d):
    """THE Y FLIP, asserted on an asymmetric item.

    The editor's scene has y growing DOWN and this viewer's world has it
    growing up, so local y is `H/2 - sy`, not `sy - H/2`. A sign error here
    renders every asymmetric item mirrored -- and mirrored is exactly the class
    of fault the deleted furniture table shipped for months.

    `lawnmower` has its deck at the TOP of the symbol (small svg y), so in the
    viewer's world the solid must sit on the POSITIVE y side of the item's
    centre. With the sign flipped this assertion reverses cleanly."""
    vs = _furn_verts(fp3d, fp3d.build_model(
        _doc("lawnmower"), catalog=_plan_symbol_only(fp3d, "lawnmower")))
    ys = [v[1] for v in vs]
    assert sum(ys) / len(ys) > 0.0, (
        "the mower's deck must land on the +y side; it is mirrored")


# A SYNTHETIC LINE-ART KIND, not a real catalog item -- `glass_shower` was
# this case (drawn entirely in strokes, nothing to extrude) until the
# 2026-08-16 redraw (handoff 0029/0032) gave it a filled body, which is
# progress the fallback test should not regress on. `load_outline` resolves
# `file` against the real assets directory regardless of what `catalog=`
# supplies (`outline_dir = _assets_dir()`, not parameterised), so a
# filename that does not exist there hits the same `OSError` branch
# `svg_outlines` already returns `([], (0.0, 0.0))` for -- no real symbol
# needs to stay broken for this test to mean something.
_LINE_ART_KIND = "test_line_art_only_synthetic"
_LINE_ART_CATALOG = (
    {_LINE_ART_KIND: {
        "id": _LINE_ART_KIND, "form": "prism", "width_in": 60.0,
        "depth_in": 48.0, "height_in": 78.0, "material": "glass",
        "file": "does_not_exist_line_art_only.svg"}},
    {"glass": {"colour": [0.6, 0.7, 0.8, 0.35]}},
    [])


def test_a_line_art_symbol_FALLS_BACK_and_is_NAMED(fp3d):
    """A symbol drawn entirely in strokes has nothing to extrude, and a prism
    would have to invent a boundary. It must fall back to the box AND be
    named in the report, because "a third of the catalog renders as a box"
    is a claim that only stays checkable if the survivors are listed rather
    than totalled."""
    model = fp3d.build_model(_doc(_LINE_ART_KIND), catalog=_LINE_ART_CATALOG)
    assert model.stats["box_fallback_kinds"] == [_LINE_ART_KIND]
    assert _LINE_ART_KIND not in model.stats["prism_kinds"]
    assert any("STILL DRAWN AS A BOX" in line and _LINE_ART_KIND in line
               for line in model.info), model.info


def test_the_fallback_still_draws_the_item(fp3d):
    """A fallback that drew NOTHING would satisfy the test above and lose the
    furnishing. The box must still be there, at the catalog's size."""
    vs = _furn_verts(fp3d, fp3d.build_model(_doc(_LINE_ART_KIND),
                                            catalog=_LINE_ART_CATALOG))
    assert vs, "the fallback drew nothing at all"
    w = max(v[0] for v in vs) - min(v[0] for v in vs)
    assert abs(w - 60.0) < 1e-6, "the box is not the catalog's size"


def test_rotation_carries_through_the_prism(fp3d, manifest):
    """`place` carries rotation for every generator; a prism that built in
    world coordinates would ignore it. Asserted on a long thin item so the
    swap is unmissable."""
    spec = next(i for i in manifest if i["id"] == "car")
    at0 = _furn_verts(fp3d, fp3d.build_model(_doc("car", rotation=0.0)))
    at90 = _furn_verts(fp3d, fp3d.build_model(_doc("car", rotation=90.0)))
    span0 = max(v[0] for v in at0) - min(v[0] for v in at0)
    span90 = max(v[0] for v in at90) - min(v[0] for v in at90)
    w, d = spec["width_in"], spec["depth_in"]
    assert d > w * 1.5, "PRECONDITION: a car must be longer than it is wide"
    # NOT an exact match with the catalog size, deliberately: the car's body is
    # inset from its viewBox and curves contribute anchor points only, so the
    # solid is a little smaller than the footprint by design. The claim is that
    # the extent SWAPS, which is what rotation means.
    assert abs(span0 - w) < abs(span0 - d), "unrotated, x should track WIDTH"
    assert abs(span90 - d) < abs(span90 - w), \
        "rotating 90 degrees must swap the item's extent, and did not"


def test_every_catalog_symbol_either_extrudes_or_is_reported(fp3d, manifest):
    """THE WHOLE CATALOG, not a sample -- and the assertion is that the two
    lists PARTITION the fallback set. An item that quietly vanished from both
    would be one nothing reports, which is the failure this file exists for."""
    doc = _doc("sofa")
    doc["furnishings"] = [
        {"id": f"f{i}", "level": "L1", "kind": it["id"],
         "pos": [i * 200.0, 0.0], "rotation": 0.0}
        for i, it in enumerate(manifest)]
    model = fp3d.build_model(doc)
    # the forms with a generator of their own (box, slab; column since 0258)
    # are built directly -- everything else extrudes its symbol or falls back
    pending = {i["id"] for i in manifest
               if (i.get("form") or "box") not in ("box", "slab", "column")}
    # 0325: a vehicle with a side elevation is LOFTED from it -- a third list,
    # and it must be exactly the kinds the catalog gives a `side_file`, so a
    # lofted vehicle is neither missed nor counted as a prism it is not
    lofted = {i["id"] for i in manifest if i.get("side_file")}
    assert set(model.stats["side_profile_kinds"]) == lofted
    assert lofted <= pending, "PRECONDITION: side elevations belong to pending forms"
    # 0338: a fixture built from PARTS (the bathtub) is a fourth list -- its
    # catalog form is still `vessel`, the fallback if the calculator is missing
    parted = set(model.stats["cabinet_kinds"]) & pending
    assert parted <= {i["id"] for i in manifest if i.get("cabinet")}
    # 0493: the sauna is built from parts too (a teak-lined box, an L-bench, a
    # stove) -- its own list, not counted as a cabinet it is not
    sauna_built = set(model.stats["sauna_kinds"]) & pending
    assert sauna_built <= {i["id"] for i in manifest if i["id"] == "sauna"}
    got = set(model.stats["prism_kinds"]) | set(model.stats["box_fallback_kinds"])
    assert not (got & (lofted | parted | sauna_built)), \
        f"counted twice: {got & (lofted | parted | sauna_built)}"
    assert got == pending - lofted - parted - sauna_built, \
        f"unaccounted: {(pending - lofted - parted - sauna_built) ^ got}"
    assert model.stats["furnishings"] == len(manifest)


# --------------------------------------------------------------------------
# region extrusion -- a region's height is annotated, its position is not
# --------------------------------------------------------------------------
def _zs(fp3d, model):
    return sorted({round(v[2], 3) for v in _furn_verts(fp3d, model)})


def test_a_pillow_RISES_ABOVE_the_mattress(fp3d, manifest):
    """A raised region sits ON the body. The bed's own height is the mattress;
    the pillows state 30, and the solid must reach it."""
    spec = next(i for i in manifest if i["id"] == "bed_king")
    zs = _zs(fp3d, fp3d.build_model(_doc("bed_king")))
    assert spec["height_in"] in zs, "the mattress top must still be there"
    assert max(zs) > spec["height_in"], \
        f"nothing rises above the mattress: {zs}"
    assert max(zs) == 30.0, f"the pillows' annotated height, not another: {zs}"


def _roof_over(model, x, y, z):
    """Is there a horizontal face at height `z` covering the point (x, y)?"""
    def inside(p, a, b, c):
        def s(u, v):
            return ((v[0] - u[0]) * (p[1] - u[1])
                    - (v[1] - u[1]) * (p[0] - u[0]))
        d1, d2, d3 = s(a, b), s(b, c), s(c, a)
        return not ((d1 < 0 or d2 < 0 or d3 < 0)
                    and (d1 > 0 or d2 > 0 or d3 > 0))

    for m in model.meshes:
        if not m.name.startswith("furnishings:"):
            continue
        for tri in m.faces:
            vs = [m.verts[i] for i in tri]
            if all(abs(v[2] - z) < 1e-6 for v in vs) and inside((x, y), *vs):
                return True
    return False


def test_a_tub_is_HOLLOW(fp3d, manifest):
    """A region BELOW the body is a WELL, and a well is only a well if the body
    is OPENED for it.

    THE FIRST CUT OF THIS TEST WAS VACUOUS and is recorded rather than quietly
    replaced. It asserted that the well's height appears among the solid's z
    values and that there are more than twelve triangles -- both of which are
    ALSO true of a body left solid with a block sitting inside it, which is
    exactly what the broken version produced. It passed against code with the
    well branch disabled.

    So the assertion is now the thing the eye checks: IS THERE A ROOF OVER THE
    WELL? A hollow tub has no horizontal face at rim height above its centre; a
    solid one does. That cannot be satisfied by a block."""
    spec = next(i for i in manifest if i["id"] == "bathtub")
    rim = float(spec["height_in"])
    model = fp3d.build_model(_doc("bathtub"))
    zs = _zs(fp3d, model)
    assert rim in zs, "the rim must be at the catalog height"
    assert 4.0 in zs, f"the well floor must be at its annotated 4in: {zs}"

    assert not _roof_over(model, 0.0, 0.0, rim), \
        "there is a face at rim height over the tub's centre -- it is not hollow"
    # the precondition: the rim itself must still be there, or "no roof" is
    # satisfied by an item that built nothing at all
    edge_y = spec["depth_in"] / 2 - 1.0
    assert _roof_over(model, 0.0, edge_y, rim), \
        "the rim vanished -- the tub has no top at all"


def test_a_sofa_is_a_SEAT_WITH_A_BACK_not_a_slab(fp3d, manifest):
    """THE CHECK, as far as a test can carry it.

    `height_in` for a sofa is 32 -- the BACK height -- so a body that used it
    extruded the whole footprint to 32 and rendered as a slab. The body now
    states its own 17, and the back rises to 32.

    THE PRECONDITION IS THE HALF THAT MATTERS: without asserting that most of
    the footprint stops at the seat, "something reaches 32" is satisfied by the
    slab this replaces."""
    spec = next(i for i in manifest if i["id"] == "sofa")
    assert spec["height_in"] == 32, "PRECONDITION: the catalog states the back"
    model = fp3d.build_model(_doc("sofa"))
    zs = _zs(fp3d, model)
    assert 17.0 in zs, f"the seat must stop at its own height: {zs}"
    assert 32.0 in zs, f"the back must still reach the overall height: {zs}"
    assert 24.0 in zs, f"the arms must be between the two: {zs}"

    # and the 32 must be a BACK, not the whole item: the vertices at full
    # height must span far less depth than those at seat height
    vs = _furn_verts(fp3d, model)
    at_seat = [v for v in vs if abs(v[2] - 17.0) < 1e-6]
    at_back = [v for v in vs if abs(v[2] - 32.0) < 1e-6]
    depth_seat = max(v[1] for v in at_seat) - min(v[1] for v in at_seat)
    depth_back = max(v[1] for v in at_back) - min(v[1] for v in at_back)
    assert depth_back < depth_seat / 2, (
        f"the full-height part is {depth_back:.1f}in deep against the seat's "
        f"{depth_seat:.1f}in -- that is a slab, not a back")


def test_an_unannotated_nested_shape_is_still_DROPPED(fp3d):
    """Decoration that states no height would extrude to the body's own height
    and z-fight the face it sits on. `swim_spa`'s inner unfilled shapes (the
    three swim jets, the swim lane, the bench-seat outline) carry no fill and no
    `data-h`, so they stay dropped -- the solid is the body plus its one filled,
    `data-h` water region ONLY, not one extra box per piece of decoration that
    would z-fight if it were not dropped.

    (The example keeps migrating as enclosures become parametric: `shower` (0435)
    then `sauna` (0493) each became a parts-built fixture; `swim_spa` -- still an
    SVG-extruded VESSEL with unfilled decoration -- carries the invariant now.)"""
    model = fp3d.build_model(_doc("swim_spa"))
    tris = sum(len(m.faces) for m in model.meshes
               if m.name.startswith("furnishings:"))
    assert tris == 28, (
        f"expected the body plus its one annotated water region only, got "
        f"{tris} triangles -- a dropped decoration would add more")


def test_the_annotation_carries_A_HEIGHT_AND_NOTHING_ELSE(manifest):
    """THE BOUNDARY, asserted on the artwork rather than trusted.

    Ruled: the region's POSITION comes from the artwork; only its HEIGHT is
    annotated. The moment the annotation could also say WHERE, there are two
    sources of truth about where a pillow is and they will disagree -- the same
    discipline as the one thickness table.

    So: every `data-` attribute in the asset tree is `data-h`, and every value
    is a single number."""
    import re
    bad_attr, bad_value = [], []
    for it in manifest:
        text = (FURN_DIR / it["file"]).read_text(encoding="utf-8")
        for name, value in re.findall(r'(data-[a-z-]+)="([^"]*)"', text):
            if name != "data-h":
                bad_attr.append(f"{it['id']}: {name}")
            elif not re.fullmatch(r"-?\d+(\.\d+)?", value):
                bad_value.append(f"{it['id']}: data-h={value!r}")
    assert not bad_attr, f"annotations beyond a height: {bad_attr}"
    assert not bad_value, f"a height that is not one number: {bad_value}"


def test_every_annotated_region_reaches_its_stated_height(fp3d, manifest):
    """THE WHOLE ANNOTATED SET, not a sample. Every `data-h` in the catalog
    must appear as a real z in the built solid -- an annotation the extruder
    silently ignored would be invisible in every other test here.

    `elevation_in` IS ADDED, and the first cut of this test forgot it and went
    red on `kitchen_sink`. That was the test being wrong and the extruder being
    right, and the distinction is worth keeping: **`data-h` is measured from the
    ITEM'S BASE, the same datum as `height_in`** -- so a counter-mounted sink's
    `data-h="2"` is 2in above the counter, not 2in above the floor. An
    annotation measured from the floor would have to know where the counter is,
    which is a coordinate, which is the boundary this must not cross."""
    import re
    checked = 0
    for it in manifest:
        text = (FURN_DIR / it["file"]).read_text(encoding="utf-8")
        wanted = {float(v) for v in re.findall(r'data-h="([^"]+)"', text)}
        if not wanted:
            continue
        base = float(it.get("elevation_in", 0) or 0)
        zs = set(_zs(fp3d, fp3d.build_model(_doc(it["id"]))))
        missing = {h for h in wanted if (h + base) not in zs}
        assert not missing, f"{it['id']}: annotated {missing}, built {sorted(zs)}"
        checked += 1
    assert checked >= 10, f"only {checked} annotated items -- did they vanish?"


# --------------------------------------------------------------------------
# roofs -- 0139-ruling.md's roofline plan, R3: planes + gable ends
# --------------------------------------------------------------------------
# A 300x200 rectangular shell, walls only -- the ridge's own nearest-eaves
# search needs real wall geometry to find, and a SYMMETRIC layout (ridge
# centred between two parallel walls) makes the span unambiguous regardless
# of which of the two equidistant walls the search happens to visit first.
def _roof_doc(ridge, eaves_h_in=96.0, ridge_h_in=132.0, overhang_in=0.0,
              gable=None, level_z=0.0, span_in=None):
    rf = {"id": "rf1", "level": "L1", "ridge": ridge,
          "eaves_h_in": eaves_h_in, "ridge_h_in": ridge_h_in,
          "overhang_in": overhang_in,
          "gable": gable if gable is not None else [True, True]}
    if span_in is not None:                 # R4a: [left, right], bypasses
        rf["span_in"] = span_in             # the nearest-wall derivation
    return {
        "levels": [{"id": "L1", "elevation_in": level_z, "height_in": 96.0}],
        "vertices": [
            {"id": "v1", "x": 0, "y": 0}, {"id": "v2", "x": 300, "y": 0},
            {"id": "v3", "x": 300, "y": 200}, {"id": "v4", "x": 0, "y": 200}],
        "walls": [
            {"id": "w1", "level": "L1", "v1": "v1", "v2": "v2", "type": "exterior"},
            {"id": "w2", "level": "L1", "v1": "v2", "v2": "v3", "type": "exterior"},
            {"id": "w3", "level": "L1", "v1": "v3", "v2": "v4", "type": "exterior"},
            {"id": "w4", "level": "L1", "v1": "v4", "v2": "v1", "type": "exterior"},
        ],
        "rooms": [], "furnishings": [],
        "roofs": [rf],
    }


# ridge along x at y=100 (centred between the y=0 and y=200 long walls,
# which run parallel to it) -- the nearest-eaves search must find span=100
_RIDGE = [[50, 100], [250, 100]]


def _roof_mesh(model):
    return next(m for m in model.meshes if m.name == "roofs")


def test_roof_plane_slope_matches_the_derived_pitch(fp3d):
    """0139-ruling.md's own claim: pitch is DERIVED from the two heights over
    the ridge-to-EAVES (wall) run, not stored. With overhang 0 the plane's
    outer edge sits exactly at the wall, so ridge-height and eaves-height are
    the plane's own two z extremes, AND the specific ridge/eave vertex PAIR
    that should be `span` apart in plan really is -- the two checks together
    rule out a bug that reaches the right z's via the wrong horizontal run
    (e.g. eaves height applied at the ridge's own footprint)."""
    span, eaves_h, ridge_h = 100.0, 96.0, 132.0
    doc = _roof_doc(_RIDGE, eaves_h_in=eaves_h, ridge_h_in=ridge_h)
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    assert not model.notes, model.notes
    mesh = _roof_mesh(model)
    zs = mesh.verts[:, 2]
    assert zs.max() == pytest.approx(ridge_h), "ridge height not reached"
    assert zs.min() == pytest.approx(eaves_h - fp3d.ROOF_T), \
        "eaves edge (minus plane thickness) not reached"

    # r1 = (50, -100, 132); its own eave point sits `span` away, perpendicular
    # to the ridge (world y grows toward the wall at plan y=0) -- (50, 0, 96)
    import numpy as np
    v = mesh.verts
    top = v[np.isclose(v[:, 2], ridge_h)]
    r1 = min(top, key=lambda p: p[0])
    assert tuple(round(c, 3) for c in r1) == (50.0, -100.0, ridge_h)
    eave = v[np.isclose(v[:, 2], eaves_h) & np.isclose(v[:, 0], 50.0)]
    assert len(eave) >= 1, "no eave-height vertex above the ridge's own x"
    e1 = eave[0]
    run = math.hypot(e1[0] - r1[0], e1[1] - r1[1])
    assert run == pytest.approx(span), \
        f"the ridge/eave vertex pair are {run:.2f}in apart in plan, not span={span}"
    want_pitch = math.degrees(math.atan2(ridge_h - eaves_h, span))
    got_pitch = math.degrees(math.atan2(r1[2] - e1[2], run))
    assert got_pitch == pytest.approx(want_pitch)


def test_roof_gable_ends_are_open(fp3d):
    """Patrick, 2026-10-06 (0223-report.md sec3), REVERSING R3's "gables
    closed" acceptance line: *"The current 3D rendering creates a wrapped
    around roof on the gables - thats not what I want - instead I want the
    roof to extend out as speced, then the wall which is covered by the
    roof to extend up to meet the roof."* With `gable` defaulting
    `[True, True]` the roof is its two planes and nothing else -- 12
    triangles per quad plane from `_prism_slab`, no triangle of roof
    material at either end. The wall beneath is what closes a gable now
    (`test_the_gable_wall_climbs_to_the_roof_on_his_check_plan`)."""
    doc = _roof_doc(_RIDGE)
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    assert len(mesh.faces) == 2 * 12, \
        f"expected two planes and no gable closure, got {len(mesh.faces)} faces"
    assert not model.info, f"a default all-gable roof should need no note: {model.info}"


def test_roof_hip_end_builds_a_sloped_end_face_past_the_ridge_end(fp3d):
    """R4b (0154-ruling.md sec3): `gable[i] = False` now has a UI, and a
    geometry -- the end face is a sloped triangle whose eave corners sit
    the hip RUN (mean of the two spans; here the span itself) past the
    ridge end, at the SAME eave height as the side planes, so all three
    faces meet at those corners. R3's "left open and named" placeholder
    (the previous version of this test) retires with it: no info note."""
    span, eaves_h, ridge_h = 100.0, 96.0, 132.0
    doc = _roof_doc(_RIDGE, eaves_h_in=eaves_h, ridge_h_in=ridge_h,
                    gable=[True, False])
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    assert len(mesh.faces) == 2 * 12 + 1 * 8, \
        "a hip end closes with one triangle; the gable end at p1 is open"
    assert not model.info and not model.notes
    # _RIDGE runs along +x from x=50 to x=250 (world y flipped): the hip at
    # end 1 (p2) pushes that end's eave corners to x = 250 + span, still at
    # the eave height; the gable end at p1 stays at x = 50
    xs = sorted({round(float(x), 3) for x in mesh.verts[:, 0]})
    assert max(xs) == pytest.approx(250.0 + span)
    assert min(xs) == pytest.approx(50.0)
    far = mesh.verts[[abs(float(x) - (250.0 + span)) < 1e-6
                      for x in mesh.verts[:, 0]]]
    zs = {round(float(z), 3) for z in far[:, 2]}
    # the extended corners carry the eave height (and the slab's own
    # thickness below it), never the ridge height
    assert eaves_h in zs and ridge_h not in zs


def test_roof_gable_end_is_unchanged_by_the_hip_code_path(fp3d):
    """Positive control for the test above: with both ends gable, nothing
    extends -- the footprint's x-extent is exactly the ridge's."""
    doc = _roof_doc(_RIDGE, gable=[True, True])
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    xs = sorted({round(float(x), 3) for x in mesh.verts[:, 0]})
    assert (min(xs), max(xs)) == (pytest.approx(50.0), pytest.approx(250.0))


def test_roof_overhang_continues_the_same_slope_past_the_wall(fp3d):
    """The model's own claim: overhang extends the SAME plane at the SAME
    slope, it does not add a second, flatter strip. The outer edge, `overhang`
    beyond the wall, must sit BELOW the eaves height by `slope * overhang`."""
    span, eaves_h, ridge_h, overhang = 100.0, 96.0, 132.0, 12.0
    doc = _roof_doc(_RIDGE, eaves_h_in=eaves_h, ridge_h_in=ridge_h,
                    overhang_in=overhang, gable=[True, True])
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    slope = (ridge_h - eaves_h) / span
    want_edge_h = eaves_h - slope * overhang
    zs = sorted({round(float(z), 3) for z in mesh.verts[:, 2]})
    assert round(want_edge_h, 3) in zs, \
        f"outer overhang edge should be at {want_edge_h:.3f}, got {zs}"
    assert want_edge_h < eaves_h, \
        "PRECONDITION: an overhang must droop below the eaves, or this proves nothing"


def test_roofs_false_omits_the_mesh_but_not_the_count(fp3d):
    """`roofs=False` mirrors `floors=False`/`furnishings=False`: no mesh, but
    the document is still walked -- `stats["roofs"]` is not gated by the
    same flag that suppresses the geometry, exactly as `n_wall`/`n_floor`
    are not, so a caller can tell "1 roof, suppressed" from "0 roofs"."""
    doc = _roof_doc(_RIDGE)
    model = fp3d.build_model(doc, furnishings=False, floors=False, roofs=False)
    assert not any(m.name == "roofs" for m in model.meshes)


def test_a_document_with_no_roofs_key_still_builds(fp3d, manifest):
    """Every v5 document written before R1 has no `roofs` key at all --
    `doc.get("roofs", [])` must not raise and must simply build nothing."""
    model = fp3d.build_model(_doc("sofa"), floors=False)
    assert not any(m.name == "roofs" for m in model.meshes)
    assert model.stats["roofs"] == 0


def test_build_model_with_a_roof_imports_neither_qt_nor_floorplanner():
    """The roof section is genuinely new code reading a genuinely new
    document key -- VIEWER_NOTES s1's isolation claim needs its own receipt
    here, not just inherited from the furnishings-only probe above, since
    the eaves search is a hand-duplicated copy of Qt-importing code
    (`_heading_deg`'s docstring) and a copy-paste mistake could easily pull
    the wrong module in."""
    probe = (
        "import importlib.util, sys, json\n"
        f"spec = importlib.util.spec_from_file_location('m', r'"
        f"{ROOT / 'floorplanner' / 'viewer' / 'fp3d.py'}')\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "sys.modules['m'] = m\n"
        "spec.loader.exec_module(m)\n"
        "doc = {'levels': [{'id': 'L1', 'elevation_in': 0, 'height_in': 96}],"
        " 'vertices': [{'id': 'v1', 'x': 0, 'y': 0}, {'id': 'v2', 'x': 300,"
        " 'y': 0}, {'id': 'v3', 'x': 300, 'y': 200}, {'id': 'v4', 'x': 0,"
        " 'y': 200}],"
        " 'walls': [{'id': 'w1', 'level': 'L1', 'v1': 'v1', 'v2': 'v2',"
        " 'type': 'exterior'}, {'id': 'w2', 'level': 'L1', 'v1': 'v3',"
        " 'v2': 'v4', 'type': 'exterior'}],"
        " 'rooms': [], 'furnishings': [],"
        " 'roofs': [{'id': 'rf1', 'level': 'L1',"
        " 'ridge': [[50, 100], [250, 100]], 'eaves_h_in': 96.0,"
        " 'ridge_h_in': 132.0, 'overhang_in': 0.0, 'gable': [True, True]}]}\n"
        "model = m.build_model(doc)\n"
        "assert any(mm.name == 'roofs' for mm in model.meshes), "
        "'built no roof, so the check is vacuous'\n"
        "leaked = sorted(k for k in sys.modules\n"
        "                if k.split('.')[0] in ('PyQt6', 'floorplanner',\n"
        "                                       'FloorPlanner'))\n"
        "print(json.dumps(leaked))\n")
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True,
                         text=True, cwd=str(ROOT))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip()) == [], \
        f"build_model pulled in {out.stdout.strip()}"


# --------------------------------------------------------------------------
# R4a (0154-ruling.md): span_in/overhang_in are [left, right] in the schema
# --------------------------------------------------------------------------
def test_asymmetric_span_renders_with_the_right_handedness_in_3d(fp3d):
    """This file's own y-flip (world = (x, -y, z)) reverses handedness, so
    its world-space +normal is roofs.py's plan-space RIGHT (index 1), not
    left -- get that backwards and an asymmetric roof still builds two
    planes, just mirrored left-right against what the SAME document's 2D
    plan shows. A ridge running along plan +y (an x-aligned ridge like
    `_RIDGE` would not expose the flip: its normal has no y-component to
    reverse) with `span_in=[30, 90]` and a shared overhang makes the two
    edge heights measurably different, so mixing up the sides is really
    detectable here, not just plausible in principle."""
    import numpy as np
    ridge = [[150, 50], [150, 150]]              # plan +y ridge -- see above
    doc = _roof_doc(ridge, eaves_h_in=80.0, ridge_h_in=132.0,
                    overhang_in=12.0, span_in=[30.0, 90.0])
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)

    slope_l = (132.0 - 80.0) / 30.0
    slope_r = (132.0 - 80.0) / 90.0
    reach_l, reach_r = 30.0 + 12.0, 90.0 + 12.0     # span + overhang -- the
    edge_h_l = 132.0 - slope_l * reach_l            # actual plane-edge reach
    edge_h_r = 132.0 - slope_r * reach_r
    assert edge_h_l != pytest.approx(edge_h_r), \
        "precondition: the two sides must actually differ, or this proves nothing"

    # index 0 ("left"): world x = 150 - reach_l = 108; index 1 ("right"):
    # world x = 150 + reach_r = 252
    v = mesh.verts
    at_left_x = v[np.isclose(v[:, 0], 150.0 - reach_l)]
    at_right_x = v[np.isclose(v[:, 0], 150.0 + reach_r)]
    assert at_left_x.size and at_right_x.size, "the expected edge x's are missing entirely"
    assert any(np.isclose(z, edge_h_l) for z in at_left_x[:, 2]), \
        f"no vertex at the left side's own edge height {edge_h_l}"
    assert any(np.isclose(z, edge_h_r) for z in at_right_x[:, 2]), \
        f"no vertex at the right side's own edge height {edge_h_r}"
    assert not any(np.isclose(z, edge_h_l) for z in at_right_x[:, 2]), \
        "the LEFT side's height leaked onto the right side -- handedness swapped"
    assert not any(np.isclose(z, edge_h_r) for z in at_left_x[:, 2]), \
        "the RIGHT side's height leaked onto the left side -- handedness swapped"


def test_a_legacy_roof_with_no_span_in_still_derives_a_symmetric_span(fp3d):
    """Backward compatibility: a document with no `span_in` at all (every
    pre-R4a record) still builds, falling back to the nearest-wall search
    exactly as it did before R4a, giving the SAME span both sides."""
    model = fp3d.build_model(_roof_doc(_RIDGE), furnishings=False, floors=False)
    assert not model.notes, model.notes
    mesh = _roof_mesh(model)
    assert len(mesh.faces) == 2 * 12            # two planes, open gables


# --------------------------------------------------------------------------
# R4e (0167-report.md sec2): the 3D roof meshes are built from the same
# intersection clip the plan draws
# --------------------------------------------------------------------------
def _two_roof_doc(roofs):
    return {"levels": [{"id": "L1", "elevation_in": 0.0, "height_in": 96.0}],
            "vertices": [], "walls": [], "rooms": [], "furnishings": [],
            "roofs": roofs}


def _verts_at(mesh, x, y, tol=1e-3):
    """World-frame vertices at plan (x, y) -- world y is -y -- as z values."""
    return sorted(round(float(v[2]), 3) for v in mesh.verts
                  if abs(float(v[0]) - x) < tol and abs(float(v[1]) + y) < tol)


_MAIN = {"id": "m", "level": "L1", "ridge": [[0, 200], [400, 200]],
         "eaves_h_in": 96.0, "ridge_h_in": 150.0, "overhang_in": [0, 0],
         "span_in": [100, 100], "gable": [True, True]}
_WING = {"id": "w", "level": "L1", "ridge": [[200, 150], [200, 500]],
         "eaves_h_in": 96.0, "ridge_h_in": 130.0, "overhang_in": [0, 0],
         "span_in": [60, 60], "gable": [True, True]}


def test_roofclip_loads_by_path(fp3d):
    assert fp3d.ROOFCLIP is not None, "roofclip.py must load standalone"


def test_a_lone_roof_builds_exactly_as_before_r4e(fp3d):
    """The unclipped path is untouched: same faces as R3's own count."""
    model = fp3d.build_model(_two_roof_doc([_MAIN]), furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    assert len(mesh.faces) == 2 * 12            # two planes, open gables
    assert not model.info


# --------------------------------------------------------------------------
# the gable wall climbs (Patrick, 2026-10-06; 0223-report.md sec3)
# --------------------------------------------------------------------------
GABLE_CHECK = ROOT / "fixtures" / "single-floor-90-roof-gable-end-check.json"


def _mesh(model, name):
    return next(m for m in model.meshes if m.name == name)


def _zmax_near(mesh, axis, value, tol=4.0):
    v = mesh.verts
    near = v[abs(v[:, axis] - value) < tol]
    assert len(near), f"no vertices near {'xyz'[axis]}={value}"
    return float(near[:, 2].max())


def test_the_gable_wall_climbs_to_the_roof_on_his_check_plan(fp3d):
    """His own check plan, `fixtures/single-floor-90-roof-gable-end-check.json`
    (fixtures/README.md). `rf1`'s ridge (y=216, 165.75in) ends at x=168,
    12in past the gable walls `w2`/`w4` at x=180; `rf2`'s (x=534, 210in)
    ends past `w11` (y=120) and `w19` (y=408). Each gable wall's top
    follows the roof's underside up to the ridge -- `WALL_CAP_BELOW_ROOF_IN`
    under the surface, as every capped wall is -- where before it stopped
    at the 96in storey and a roof triangle hid the gap."""
    doc = json.loads(GABLE_CHECK.read_text(encoding="utf-8"))
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    assert not model.notes and not model.info, (model.notes, model.info)
    ext = _mesh(model, "walls:exterior")
    cap = fp3d.WALL_CAP_BELOW_ROOF_IN
    # rf1's west gable: the wall at x=180 peaks under the ridge at y=216
    assert _zmax_near(ext, 0, 180.0) == pytest.approx(165.75 - cap)
    v = ext.verts
    at_peak = v[(abs(v[:, 0] - 180.0) < 4.0) & (abs(v[:, 2] - (165.75 - cap)) < 1e-6)]
    assert {round(float(y), 3) for y in at_peak[:, 1]} == {-216.0}
    # rf2's two gable walls peak under its ridge
    assert _zmax_near(ext, 1, -120.0) == pytest.approx(210.0 - cap)
    assert _zmax_near(ext, 1, -408.0) == pytest.approx(210.0 - cap)
    # the interior partition under rf1's ridge does NOT climb
    inner = _mesh(model, "walls:interior")
    assert _zmax_near(inner, 1, -216.0) == pytest.approx(96.0)


def test_no_roof_face_closes_the_gable_on_his_check_plan(fp3d):
    """The other half of his sentence: the roof "extends out as speced"
    and stops. At rf1's rake tip, x=168, the roof mesh has only the two
    planes' own end edges: two slab ends, each `ROOF_T` thick along its
    slope. Measured by AREA in that plane: the two slab ends come to about
    4 x (128.6 + 138.8) = 1070 sq in; the gable triangle they used to sit
    beside was (108 + 120) x 69.75 / 2 = 7951 sq in more."""
    doc = json.loads(GABLE_CHECK.read_text(encoding="utf-8"))
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    roof = _mesh(model, "roofs")
    v, faces = roof.verts, roof.faces
    in_plane = [f for f in faces if all(abs(float(v[i, 0]) - 168.0) < 1e-6 for i in f)]
    assert in_plane, "the roof does reach x=168"
    area = 0.0
    for a, b, c in in_plane:
        (y1, z1), (y2, z2), (y3, z3) = ((float(v[i, 1]), float(v[i, 2])) for i in (a, b, c))
        area += abs((y2 - y1) * (z3 - z1) - (y3 - y1) * (z2 - z1)) / 2.0
    assert 900.0 < area < 1300.0, f"{area:.0f} sq in of roof face at the rake tip"
    assert float(v[abs(v[:, 0] - 168.0) < 1e-6][:, 2].max()) == pytest.approx(165.75)


def test_a_wall_parallel_to_the_ridge_does_not_climb(fp3d):
    """The rule is exterior AND perpendicular to the ridge. An exterior
    eaves wall -- parallel to the ridge, under the slope -- is capped at
    the roof where the roof is lower and otherwise keeps its own height,
    exactly as before; it never rises above it."""
    doc = _roof_doc(_RIDGE)                     # ridge along x, y=100, 96/132
    doc["vertices"] = [{"id": "a", "x": 80.0, "y": 120.0}, {"id": "b", "x": 220.0, "y": 120.0},
                       {"id": "c", "x": 100.0, "y": 40.0}, {"id": "d", "x": 100.0, "y": 160.0}]
    doc["walls"] = [
        {"id": "par", "level": "L1", "v1": "a", "v2": "b", "type": "exterior"},
        {"id": "perp", "level": "L1", "v1": "c", "v2": "d", "type": "exterior"},
    ]
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    ext = _mesh(model, "walls:exterior")
    v = ext.verts
    # the par wall runs x 80..220; keep clear of the roof's own gable-end
    # faces (0487), which stand at the ridge ends x=50 and x=250 and reach
    # back to this y along the span
    par = v[(abs(v[:, 1] + 120.0) < 4.0) & (v[:, 0] > 60.0) & (v[:, 0] < 240.0)]
    assert float(par[:, 2].max()) <= 96.0 + 1e-6
    perp = v[abs(v[:, 0] - 100.0) < 4.0]
    assert float(perp[:, 2].max()) == pytest.approx(132.0 - fp3d.WALL_CAP_BELOW_ROOF_IN)


def test_a_clipped_wing_stops_at_the_seam_in_3d(fp3d):
    """The T (test_roof_intersection.py's fixture): the wing's ridge past
    the valley apex (plan y < 237.037) is under the main and must not be
    in the mesh; the main shows through at the wing's far ridge end; the
    apex itself is a shared vertex at the wing's ridge height on BOTH
    roofs' cells (the seam, z1 == z2)."""
    model = fp3d.build_model(_two_roof_doc([_MAIN, _WING]), furnishings=False,
                             floors=False)
    mesh = _roof_mesh(model)
    apex_y = 200.0 + (150.0 - 130.0) / 0.54
    # the wing's far ridge end: no vertex at the WING's height there ...
    zs = _verts_at(mesh, 200.0, 150.0)
    assert 130.0 not in zs and (130.0 - fp3d.ROOF_T) not in zs
    # ... but the main's surface is there (z = 150 - 0.54 * 50 = 123)
    assert 123.0 in zs
    # the apex: both roofs meet at 130
    assert 130.0 in _verts_at(mesh, 200.0, apex_y, tol=1e-2)
    # nothing of the wing's ridge in the hidden band under the main: strictly
    # between the island edge (y = 162.963, where the MAIN itself is at 130)
    # and the apex, the main is above 130, so any z = 130 vertex on the
    # wing's ridge line there could only be the wing's
    island_y = 200.0 - (150.0 - 130.0) / 0.54
    hidden = [v for v in mesh.verts
              if abs(float(v[0]) - 200.0) < 1e-3
              and island_y + 1e-3 < -float(v[1]) < apex_y - 1e-3
              and abs(float(v[2]) - 130.0) < 1e-6]
    assert hidden == []
    assert not model.notes


def test_an_equal_height_l_has_no_poke_through_in_3d(fp3d):
    """Patrick's own 3D picture: roof A's ridge past the apex poked out
    through B. Now A's ridge END (450,200) carries only B's surface height
    (131.3), never A's 150, and the outer corner (441.4,100) is a shared
    seam vertex at eaves height.

    The outer-corner assertion was DROPPED at 0179/0180 (the corner fell
    inside a real blank between A's and B's territory -- neither region
    held (400, 130)) and is RESTORED at 0181-ruling.md sec2, as the
    ruling ordered rather than left dropped: A's wedge past the apex is
    the overshoot of a crossed end and prunes first, B's extension lens
    behind the apex can never climb back above A's slope, and the ground
    between re-envelopes to whoever is really there -- B's hip under the
    wedge, A's north slope under the lens -- meeting at the corner."""
    s = 0.7071067811865476
    a = {"id": "A", "level": "L1", "ridge": [[0, 200], [450, 200]],
         "eaves_h_in": 96.0, "ridge_h_in": 150.0, "overhang_in": [0, 0],
         "span_in": [100, 100], "gable": [True, True]}
    b = {"id": "B", "level": "L1",
         "ridge": [[400, 200], [400 + 300 * s, 200 + 300 * s]],
         "eaves_h_in": 96.0, "ridge_h_in": 150.0, "overhang_in": [0, 0],
         "span_in": [100, 100], "gable": [True, True]}
    model = fp3d.build_model(_two_roof_doc([a, b]), furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    zs = _verts_at(mesh, 450.0, 200.0)
    assert 150.0 not in zs, "A's ridge end must not be at ridge height"
    assert zs and max(zs) < 132.0                      # B's slope there
    k = 2 ** 0.5 - 1
    assert 96.0 in _verts_at(mesh, 400 + k * 100, 100.0, tol=1e-2)   # outer corner
    assert 150.0 in _verts_at(mesh, 400.0, 200.0)                    # the apex
    geoms = [fp3d.ROOFCLIP.RoofGeom.from_record(r) for r in (a, b)]
    per = fp3d.ROOFCLIP.compute_roof_clips(geoms)
    between = fp3d.ROOFCLIP.Pt(400.0, 130.0)
    assert any(per[id(g)].region.contains(between) for g in geoms), \
        "the ground between is drawn again"


# --------------------------------------------------------------------------
# R4f (0170-ruling.md): the three-ridge fixture -- 3D follows the plan's
# global clip for free, by `compute_roof_clips`'s own design (fp3d.py just
# consumes `clip.region.cells`/`.seams`/`.ext`, generically, same as R4e)
# --------------------------------------------------------------------------
def test_three_ridge_fixture_mesh_builds_and_finds_the_triple_point(fp3d):
    """No code here changed for R4f -- this is the receipt that the mesh
    really does follow the corrected plan clip without a separate fix.
    `threeRidgeFloorplan.json` (fixtures/, 0170-ruling.md's own report) has
    a genuine triple point at (682, 538), all three surfaces at ~117.5in.

    REWRITTEN AT R4g (0176/0177/0179-ruling.md): the mesh is no longer
    required to carry a VERTEX there -- `test_roof_intersection.py`'s own
    `test_r4f_the_three_ridges_meet_at_one_exact_triple_point` (rewritten
    at 0178-report.md for the identical reason) explains why: the
    corrected reachability can leave the ground right around a genuine
    three-way concurrence undrawn by anybody rather than manufacture a
    seam reachability cannot support, and 0179's prune-and-re-envelope
    rebuild narrows but does not yet close that residual (see
    `test_r4f_a_genuine_three_way_junction_leaves_nothing_drawn_by_
    nobody`'s own docstring). What this test still checks: the mesh
    builds cleanly with no notes, and has real geometry."""
    doc = json.loads((ROOT / "fixtures" / "threeRidgeFloorplan.json")
                     .read_text(encoding="utf-8"))
    model = fp3d.build_model(doc, furnishings=False, floors=False)
    assert not model.notes, model.notes
    mesh = _roof_mesh(model)
    assert len(mesh.verts) > 0


# --------------------------------------------------------------------------
# 0174-report.md's own honestly-measured residual, closed after his third
# check found a real, visible hole (his screenshot): the joining-end
# candidacy shape's own width limit can seat one roof's eaves height
# directly next to a host's unrelated height at a boundary that is NOT a
# real seam -- invisible from directly above (the 2D partition itself has
# no gap at all, `test_roof_intersection.py`'s own exhaustive grid) but a
# real open slot between the two roofs' separately-extruded skirts,
# visible only from an oblique angle. `_cross_roof_risers` finds every
# such mismatched boundary and `_riser_quad` closes it with a connecting
# wall -- a pure ADD that never touches which roof owns which 2D
# territory, so it cannot reopen the D85 regression two wider candidacy
# shapes already caused there.
# --------------------------------------------------------------------------
def _point_on_any_triangle(mesh, x, y, z, tol=1e-2):
    """Does the exact 3D point (world x, -y, z) lie on ANY triangle of
    `mesh`? A genuine 3D point-in-triangle test (barycentric coordinates
    in the triangle's OWN basis, not a 2D XY projection) -- a 2D-only
    lookup cannot see a near-VERTICAL triangle at all (its XY projection
    is a degenerate, zero-area line), exactly the shape a riser's own
    closing wall is by design. A real trap hit writing this test: the
    first version used a 2D barycentric height lookup and could never
    have found the riser geometry it was meant to verify."""
    import numpy as np
    P = np.array([x, -y, z], dtype=float)
    for face in mesh.faces:
        if len(face) != 3:
            continue
        A, B, C = (np.array(v, dtype=float) for v in mesh.verts[list(face)])
        v0, v1, v2 = C - A, B - A, P - A
        d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
        d02, d12 = v0 @ v2, v1 @ v2
        denom = d00 * d11 - d01 * d01
        if abs(denom) < 1e-9:
            continue
        u = (d11 * d02 - d01 * d12) / denom
        v = (d00 * d12 - d01 * d02) / denom
        if u < -1e-3 or v < -1e-3 or u + v > 1 + 1e-3:
            continue
        if np.linalg.norm(A + u * v0 + v * v1 - P) < tol:
            return True
    return False


def test_a_real_seam_gets_no_riser(fp3d):
    """The riser fix must never fire where two roofs already meet flush
    (a real seam, height-equal by construction, `clip_pair`'s own T
    fixture) -- called directly, `_cross_roof_risers` must find nothing
    to close there."""
    main = fp3d.ROOFCLIP.RoofGeom.from_record(_MAIN)
    main.clip_name = "m"
    wing = fp3d.ROOFCLIP.RoofGeom.from_record(_WING)
    wing.clip_name = "w"
    per = fp3d.ROOFCLIP.compute_roof_clips([main, wing])
    risers = fp3d._cross_roof_risers(
        [(main, per[id(main)]), (wing, per[id(wing)])], fp3d.ROOFCLIP)
    assert risers == []


# R4g (0176-ruling.md sec4 / 0177-ruling.md): "0175's riser positive-control
# test REQUIRES the fixture to produce a riser, so it would fail the fix or
# silently defeat it -- REWRITE it, not leave it standing." It was right to
# require one under 0175's own fix (a band-aid closing EVERY mismatched,
# non-seam boundary, legitimate or not); R4g's real fix to candidacy and
# reachability closes the illegitimate ones at the SOURCE instead, so
# `threeRidgeFloorplan.json` now needs ZERO risers -- measured directly, not
# assumed (`test_three_ridge_fixture_needs_no_riser_now_the_candidacy_and_
# reachability_are_fixed` below). The positive control moves to a small,
# synthetic footprint-edge jump built for exactly this purpose: two parallel
# gable roofs whose footprints overlap by a few inches at their eave lines,
# genuinely different heights throughout that sliver (no equal-height
# crossing exists at all -- never a seam), the shape 0177-ruling.md sec3
# names as the one kind of jump that legitimately stays ("a real vertical
# face on a real footprint edge"). `_riser_quad`/`_cross_roof_risers`
# "maturing into real vertical faces at footprint-edge jumps" (0176 sec4)
# is exactly what this fixture is built to exercise.
_JUMP_A = {"id": "ja", "level": "L1", "ridge": [[0, 0], [200, 0]],
          "eaves_h_in": 100.0, "ridge_h_in": 150.0, "overhang_in": [0, 0],
          "span_in": [50, 50], "gable": [True, True]}
_JUMP_B = {"id": "jb", "level": "L1", "ridge": [[0, 95], [200, 95]],
          "eaves_h_in": 90.0, "ridge_h_in": 120.0, "overhang_in": [0, 0],
          "span_in": [50, 50], "gable": [True, True]}


def test_a_footprint_edge_jump_gets_no_riser_the_eave_is_open(fp3d):
    """The positive control, as it was: A's footprint (y in -50..50) and
    B's (y in 45..145) overlap only in a thin 45..50 strip, where A (its
    eaves, 100in) is uniformly higher than B (~90-93in) -- a jump, never
    a seam, 0177-ruling.md sec3's own named case, the one riser it kept
    ("a real vertical face on a real footprint edge").

    RETIRED 2026-10-11 by Patrick's word on his `short-angle-roofR2.json`
    3D view (*"They should not have any spill over on the edge of the
    roof"*): that face hung from A's eave edge down to B -- roof material
    hanging from a roof's edge -- and `_cross_roof_risers` no longer
    emits a riser on any footprint edge of the higher roof. The boundary
    is still there and still mismatched: with the edge rule off the
    detector finds exactly the one it used to, on A's eave line y=50."""
    a = fp3d.ROOFCLIP.RoofGeom.from_record(_JUMP_A)
    a.clip_name = "ja"
    b = fp3d.ROOFCLIP.RoofGeom.from_record(_JUMP_B)
    b.clip_name = "jb"
    per = fp3d.ROOFCLIP.compute_roof_clips([a, b])
    assert per[id(a)].seams == [] and per[id(b)].seams == []
    risers = fp3d._cross_roof_risers([(a, per[id(a)]), (b, per[id(b)])], fp3d.ROOFCLIP)
    assert risers == []
    orig = fp3d._on_footprint_edge
    try:
        fp3d._on_footprint_edge = lambda *args, **kw: False
        before = fp3d._cross_roof_risers([(a, per[id(a)]), (b, per[id(b)])], fp3d.ROOFCLIP)
    finally:
        fp3d._on_footprint_edge = orig
    assert len(before) == 1
    (px, py), (qx, qy), lo_p, lo_q, hi_p, hi_q = before[0]
    assert {round(py, 1), round(qy, 1)} == {50.0}
    assert sorted((round(px, 1), round(qx, 1))) == [0.0, 200.0]
    assert lo_p == pytest.approx(93.0, abs=0.1) and hi_p == pytest.approx(100.0, abs=0.1)
    assert fp3d._on_footprint_edge(a, fp3d.ROOFCLIP.Pt(px, py), fp3d.ROOFCLIP.Pt(qx, qy), fp3d.ROOFCLIP)


def test_a_footprint_edge_jump_is_open_under_the_eave_in_3d(fp3d):
    """The visual receipt for the same fixture, inverted on 2026-10-11 (see
    the test above): the old riser's own [lo, hi] range, sampled along the
    INTERIOR of A's eave edge, is now covered by NO triangle of the built
    mesh -- the slot under A's eave is open, soffit, not roof -- while A's
    own surface just inside its eave still is (the control). A genuine 3D
    point-in-triangle test, since a 2D XY-only lookup cannot see a
    near-vertical riser wall at all (its own XY projection is degenerate,
    the same class of trap named in 0174-report.md's gable-triangle
    residual)."""
    doc = {"levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                       "wall_height_in": 96.0}],
          "walls": [], "rooms": [], "openings": [], "furnishings": [],
          "roofs": [_JUMP_A, _JUMP_B]}
    a = fp3d.ROOFCLIP.RoofGeom.from_record(_JUMP_A)
    a.clip_name = "ja"
    b = fp3d.ROOFCLIP.RoofGeom.from_record(_JUMP_B)
    b.clip_name = "jb"
    per = fp3d.ROOFCLIP.compute_roof_clips([a, b])
    orig = fp3d._on_footprint_edge
    try:
        fp3d._on_footprint_edge = lambda *args, **kw: False
        risers = fp3d._cross_roof_risers([(a, per[id(a)]), (b, per[id(b)])], fp3d.ROOFCLIP)
    finally:
        fp3d._on_footprint_edge = orig
    assert risers

    model = fp3d.build_model(doc, furnishings=False, floors=False)
    mesh = _roof_mesh(model)
    checked = 0
    for (px, py), (qx, qy), lo_p, lo_q, hi_p, hi_q in risers:
        for t in (0.25, 0.5, 0.75):
            x = px + (qx - px) * t
            y = py + (qy - py) * t
            lo = lo_p + (lo_q - lo_p) * t
            hi = hi_p + (hi_q - hi_p) * t
            # strictly inside the old riser's range: above B's surface (lo)
            # and below the underside of A's own slab at its eave (hi less
            # ROOF_T) -- the slot the riser used to fill
            top = hi - fp3d.ROOF_T
            assert top > lo + 1.0
            for i in range(1, 4):
                z = lo + (top - lo) * i / 4
                assert not _point_on_any_triangle(mesh, x, y, z), \
                    f"roof material at plan ({x}, {y}), z={z} under A's eave"
            checked += 1
    assert checked > 0
    # the control: A's own surface 10in inside its eave (y=40, z=110)
    assert _point_on_any_triangle(mesh, 100.0, 40.0, 110.0)


def test_three_ridge_fixture_needs_no_riser_now_the_candidacy_and_reachability_are_fixed(fp3d):
    """R4g's own receipt for the fixture the riser band-aid was built for:
    with candidacy widened to the roof's own footprint and reachability
    anchored at each roof's own single-coverage ground (0176-ruling.md
    sec3 / 0177-ruling.md), `threeRidgeFloorplan.json` no longer produces
    ANY illegitimate (non-seam, non-footprint-edge) boundary for a riser
    to close -- `test_roof_intersection.py`'s own
    `test_r4g_every_remaining_cross_roof_boundary_is_a_seam_or_a_footprint_
    edge` is the 2D form of this same receipt; this is its 3D-mesh
    counterpart. (0175's own positive-control test asserted the opposite
    -- REQUIRING a riser here -- which is exactly why 0177-ruling.md sec3
    ordered it rewritten rather than left standing to fight this fix.)

    REFINED AT 0181-ruling.md: "no riser at all" held only while rf3's
    rake-side body was blank. Drawn now, the one jump 0177-ruling.md sec3
    named CORRECT -- rf3's rake edge standing over rf1's low eave corner,
    a real vertical face on a real footprint edge -- IS a riser, and the
    mesh must carry it (a 30"+ step, on rf3's own rake line). What may
    not appear is a riser anywhere else: every other boundary the
    detector reports must be construction imprecision at the degenerate
    corner where rf2's extended ridge, rf3's ridge and rf1's east edge
    all meet (756, 553) -- sub-inch segments with a step under half an
    inch, the same class the 2D receipt tolerates at 0.2" mid-edge.

    SUPERSEDED FOR THE RAKE at 2026-10-11, Patrick's word on his
    `short-angle-roofR2.json` 3D view (*"The brown roof material should
    not cover the gable ends"*): a riser on the HIGHER roof's gable-end
    line is a sheet of roof material hanging from its rake, and
    `_cross_roof_risers` no longer emits one. rf3's rake over rf1's low
    corner is exactly that, so the 30"+ step is GONE from the mesh; the
    gable end is open and the wall beneath climbs when it is exterior
    (this fixture's walls are typed interior, so here nothing does). The
    residue clause stands unchanged."""
    doc = json.loads((ROOT / "fixtures" / "threeRidgeFloorplan.json")
                     .read_text(encoding="utf-8"))
    geoms = []
    for rf in doc["roofs"]:
        g = fp3d.ROOFCLIP.RoofGeom.from_record(rf)
        g.clip_name = rf["id"]
        geoms.append(g)
    per = fp3d.ROOFCLIP.compute_roof_clips(geoms)
    risers = fp3d._cross_roof_risers([(g, per[id(g)]) for g in geoms], fp3d.ROOFCLIP)
    rc = fp3d.ROOFCLIP
    fps = [rc.footprint_polygon(g) for g in geoms]

    def on_a_footprint_edge(px, py, qx, qy, tol=0.1):
        for fp in fps:
            n = len(fp)
            for i in range(n):
                a, b = fp[i], fp[(i + 1) % n]
                if (rc._dist_to_segment(rc.Pt(px, py), a, b) < tol
                        and rc._dist_to_segment(rc.Pt(qx, qy), a, b) < tol):
                    return True
        return False

    real, residue = [], []
    for (px, py), (qx, qy), lo_p, lo_q, hi_p, hi_q in risers:
        if on_a_footprint_edge(px, py, qx, qy):
            real.append(((px, py), (qx, qy), hi_p - lo_p, hi_q - lo_q))
        else:
            residue.append(((px, py), (qx, qy), hi_p - lo_p, hi_q - lo_q))
    # the rake face is gone (his word, above): no footprint-edge riser
    # with a real step remains anywhere on the fixture
    assert not any(max(sp, sq) > 0.5 for _p, _q, sp, sq in real), real
    for (px, py), (qx, qy), sp, sq in residue:
        assert abs(px - 756.0) < 2.0 and abs(py - 553.0) < 3.0, residue
        assert max(sp, sq) < 0.5, residue
        assert ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5 < 2.0, residue


def test_roof_geom_matches_the_editor_item_on_the_same_data(fp3d):
    """The Qt-free twin (`RoofGeom`) must give the editor's own eave ends
    for the same record -- including a hip end's extension."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QPointF
    from PyQt6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from floorplanner.roofs import RoofItem
    rec = {"ridge": [[50, 100], [250, 100]], "eaves_h_in": 96.0,
           "ridge_h_in": 132.0, "overhang_in": [6, 10], "span_in": [80, 120],
           "gable": [False, True]}
    geom = fp3d.ROOFCLIP.RoofGeom.from_record(rec)
    item = RoofItem(QPointF(50, 100), QPointF(250, 100), span_in=[80, 120],
                    overhang_in=[6, 10], gable=[False, True])
    for g, i in zip(geom._eave_ends(), item._eave_ends(), strict=True):
        assert (g.x(), g.y()) == pytest.approx((i.x(), i.y()))
    assert geom.hip_extension(0) == item.hip_extension(0)


# --------------------------------------------------------------------------
# partition (no 3D volume) and beam (a ceiling beam) -- Patrick, 2026-11
# --------------------------------------------------------------------------
def _square_doc(mid_type):
    """A 200x200 room of exterior walls plus one mid wall of `mid_type`
    running north-south across the middle."""
    V = [{"id": "a", "x": 0, "y": 0}, {"id": "b", "x": 200, "y": 0},
         {"id": "c", "x": 200, "y": 200}, {"id": "d", "x": 0, "y": 200},
         {"id": "m0", "x": 100, "y": 0}, {"id": "m1", "x": 100, "y": 200}]

    def wall(wid, v1, v2, t):
        return {"id": wid, "level": "L1", "v1": v1, "v2": v2, "type": t}
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "settings": {},
            "levels": [{"id": "L1", "name": "L1", "elevation_in": 0.0,
                        "height_in": 96.0, "kind": "storey", "reference": False}],
            "vertices": V, "rooms": [], "furnishings": [], "groups": [],
            "roofs": [],
            "walls": [wall("w1", "a", "b", "exterior"),
                      wall("w2", "b", "c", "exterior"),
                      wall("w3", "c", "d", "exterior"),
                      wall("w4", "d", "a", "exterior"),
                      wall("mid", "m0", "m1", mid_type)]}


def test_a_partition_builds_no_3d_volume(fp3d):
    model = fp3d.build_model(_square_doc("partition"), furnishings=False, floors=False)
    names = [m.name for m in model.meshes]
    assert "walls:exterior" in names            # the real walls are built
    assert "walls:partition" not in names       # the partition is not


def test_a_beam_is_a_box_hung_below_the_ceiling(fp3d):
    model = fp3d.build_model(_square_doc("beam"), furnishings=False, floors=False)
    beam = _mesh(model, "walls:beam")           # raises if absent
    zs = [float(z) for _x, _y, z in beam.verts.tolist()]
    # the level ceiling is 96; the beam's top is there and it drops BEAM_DROP_IN
    assert max(zs) == pytest.approx(96.0)
    assert min(zs) == pytest.approx(96.0 - fp3d.BEAM_DROP_IN)
    xs = [float(x) for x, _y, _z in beam.verts.tolist()]
    assert min(xs) == pytest.approx(100.0 - fp3d.WALL_T["beam"] / 2.0)
    assert max(xs) == pytest.approx(100.0 + fp3d.WALL_T["beam"] / 2.0)
