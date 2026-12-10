"""0431 A1 receipts for the exterior-art DATA layer: the schema example (1),
the semantic rejections with their JSON paths (3), the R3 precedence and the
outdoor-side answer (4), and the model round-trip (6). The colour/GPL codecs
(receipt 5) are in test_exterior_color.py / test_exterior_gpl.py; R7's
byte-identical save is in test_exterior_roundtrip.py.
"""
import copy
import json
from pathlib import Path

import jsonschema
import pytest

from floorplanner.design.model import Design
from floorplanner.design.validate import (
    exterior_colour_users,
    exterior_errors,
    load_schema,
)
from floorplanner.exterior import resolve

FIX = Path(__file__).parent / "fixtures" / "exterior" / "farmhouse.exterior.json"


@pytest.fixture
def ext():
    return json.loads(FIX.read_text(encoding="utf-8"))


def _doc(ext, walls=None, roofs=None):
    return {
        "format": "floorplanner-design", "version": 6, "units": "inches",
        "levels": [{"id": "L1", "name": "1", "elevation_in": 0,
                    "height_in": 108, "kind": "storey"}],
        "vertices": [], "walls": walls or [], "rooms": [],
        "roofs": roofs or [], "exterior": ext,
    }


# -- receipt 1: the schema example validates ------------------------------

def test_schema_example_validates(ext):
    schema = load_schema()
    sub = {"$ref": "#/$defs/exterior", "$defs": schema["$defs"]}
    errs = list(jsonschema.Draft202012Validator(sub).iter_errors(ext))
    assert errs == [], [e.message for e in errs]


def test_material_oneof_rejects_both_and_neither():
    schema = load_schema()
    sub = {"$ref": "#/$defs/exterior_material", "$defs": schema["$defs"]}
    v = jsonschema.Draft202012Validator(sub)
    assert not v.is_valid({"id": "m", "name": "x",
                           "base_color_role": "body", "base_color_ref": "c1"})
    assert not v.is_valid({"id": "m", "name": "x"})
    assert v.is_valid({"id": "m", "name": "x", "base_color_role": "body"})


# -- receipt 6: the model round-trips the block and item overrides --------

def test_model_roundtrip_preserves_block_and_override(ext):
    doc = _doc(ext, walls=[{
        "id": "w1", "level": "L1", "v1": "a", "v2": "b", "type": "exterior",
        "exterior": {"material": "exterior_siding", "finish": "stained"}}])
    assert Design.from_dict(doc).to_dict() == doc


def test_model_absent_block_stays_absent():
    doc = {"format": "floorplanner-design", "version": 6, "units": "inches",
           "levels": [{"id": "L1", "name": "1", "elevation_in": 0,
                       "height_in": 108, "kind": "storey"}],
           "vertices": [],
           "walls": [{"id": "w1", "level": "L1", "v1": "a", "v2": "b",
                      "type": "exterior"}],
           "rooms": []}
    rt = Design.from_dict(doc).to_dict()
    assert "exterior" not in rt
    assert "exterior" not in rt["walls"][0]
    assert rt == doc


# -- receipt 3: semantic rejections, each naming its path -----------------

def test_errors_clean_on_the_example(ext):
    assert exterior_errors(_doc(ext)) == []


def test_errors_none_without_a_block():
    assert exterior_errors({"walls": [], "roofs": []}) == []


def test_duplicate_palette_id(ext):
    ext["palettes"].append(copy.deepcopy(ext["palettes"][0]))
    errs = exterior_errors(_doc(ext))
    assert any("palettes[1].id" in e and "duplicate" in e for e in errs), errs


def test_duplicate_colour_id(ext):
    ext["palettes"][0]["colors"].append(
        {"id": "siding_white", "name": "dup", "hex": "#000000"})
    errs = exterior_errors(_doc(ext))
    assert any("colors[" in e and "duplicate colour id 'siding_white'" in e
               for e in errs), errs


def test_role_points_at_unknown_colour(ext):
    ext["palettes"][0]["roles"]["body"] = "nope"
    errs = exterior_errors(_doc(ext))
    assert any("roles.body" in e and "nope" in e for e in errs), errs


def test_active_palette_unknown(ext):
    ext["active_palette"] = "ghost"
    errs = exterior_errors(_doc(ext))
    assert any("active_palette" in e and "ghost" in e for e in errs), errs


def test_material_base_color_ref_unknown(ext):
    ext["materials"][0] = {"id": "m", "name": "x", "base_color_ref": "ghost"}
    errs = exterior_errors(_doc(ext))
    assert any("materials[0].base_color_ref" in e and "ghost" in e
               for e in errs), errs


def test_material_role_not_in_active_palette(ext):
    ext["materials"][0]["base_color_role"] = "no_such_role"
    errs = exterior_errors(_doc(ext))
    assert any("materials[0].base_color_role" in e and "no_such_role" in e
               for e in errs), errs


def test_kind_material_unknown(ext):
    ext["kinds"]["roof"]["material"] = "ghost"
    errs = exterior_errors(_doc(ext))
    assert any("kinds.roof.material" in e and "ghost" in e for e in errs), errs


def test_item_override_material_unknown(ext):
    doc = _doc(ext, walls=[{"id": "w1", "level": "L1", "v1": "a", "v2": "b",
                            "type": "exterior",
                            "exterior": {"material": "ghost"}}])
    errs = exterior_errors(doc)
    assert any("walls[0].exterior.material" in e and "ghost" in e
               for e in errs), errs


# -- receipt 6 / R6: deleting a colour in use is refused ------------------

def test_colour_users_lists_a_role(ext):
    # siding_white is bound only through the 'body' ROLE (the materials bind by
    # role, not a pinned ref), so the colour's direct user is that role.
    users = exterior_colour_users(ext, "siding_white")
    assert any("role 'body'" in u for u in users), users
    assert not any("material" in u for u in users), users


def test_colour_users_lists_a_ref_pinned_material(ext):
    # a material that PINS a colour (base_color_ref) is a direct user of it
    ext["materials"].append(
        {"id": "pinned_oak", "name": "Oak", "base_color_ref": "natural_wood"})
    users = exterior_colour_users(ext, "natural_wood")
    assert any("role 'accent'" in u for u in users), users      # accent -> natural_wood
    assert any("material 'pinned_oak'" in u for u in users), users


def test_unused_colour_has_no_users(ext):
    ext["palettes"][0]["colors"].append(
        {"id": "spare", "name": "Spare", "hex": "#123456"})
    assert exterior_colour_users(ext, "spare") == []


# -- receipt 4: R3 precedence, role resolution, outdoor side --------------

def test_precedence_item_over_kind_over_default(ext):
    # kind body_siding has finish 'painted'; an item override wins
    assert resolve.resolve_treatment_key(ext, "body_siding", "finish") == "painted"
    assert resolve.resolve_treatment_key(
        ext, "body_siding", "finish", {"finish": "stained"}) == "stained"
    # a key set by neither item nor kind falls back to None (the app default)
    assert resolve.resolve_treatment_key(ext, "trim", "pattern") is None


def test_resolve_base_color_role_through_active_palette(ext):
    mat = resolve.resolve_material(ext, "exterior_siding")   # base_color_role 'body'
    assert resolve.resolve_base_color_hex(ext, mat) == "#F2EFE6"   # body -> siding_white


def test_switching_active_palette_recolours_by_role(ext):
    # a second palette with the same role names but different body colour
    ext["palettes"].append({
        "id": "night", "name": "Night", "color_space": "srgb",
        "colors": [{"id": "ink", "name": "Ink", "hex": "#101418"}],
        "roles": {"body": "ink", "roof": "ink"}})
    ext["active_palette"] = "night"
    mat = resolve.resolve_material(ext, "exterior_siding")
    assert resolve.resolve_base_color_hex(ext, mat) == "#101418"


def test_pinned_ref_overrides_the_palette(ext):
    mat = {"id": "m", "name": "x", "base_color_ref": "natural_wood"}
    assert resolve.resolve_base_color_hex(ext, mat) == "#B58B5E"


def test_outdoor_side():
    assert resolve.outdoor_side({"left": "R1", "right": None}) == "right"
    assert resolve.outdoor_side({"left": None, "right": "R1"}) == "left"
    assert resolve.outdoor_side({"left": None, "right": None}) == "both"
    assert resolve.outdoor_side({"left": "R1", "right": "R2"}) is None
