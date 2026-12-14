"""0431 A1: the exterior-art precedence resolver -- pure, Qt-free.

Resolution is stated once here and tested (ruling 0431 R3): a part's treatment
key is its own OVERRIDE, else its KIND's treatment, else None (the application
default). A material's base colour resolves through the ACTIVE palette by role
(the normal path -- change the palette and the house recolours), unless the
material pins a colour with `base_color_ref` (the override that ignores the
palette). The outdoor side of a wall is read from its room refs.

This module imports only the standard library (and `color_space`, itself
Qt-free). It operates on the plain `exterior` dict (as it sits in the plan
file), never on live Qt items, so it is testable on fixtures alone.
"""
from __future__ import annotations

# role names a scheme carries, in the 60-30-10 reading order (SURVEY §3/§4).
DEFAULT_ROLES = ("body", "trim", "sash", "accent", "roof", "masonry")

# the default kind -> role binding (SURVEY §4 item 2): where a kind's colour
# comes from when its treatment names a material whose role is unset.
KIND_ROLE = {
    "body_siding": "body",
    "gable_siding": "body",
    "trim": "trim",
    "window": "sash",
    "shutter": "accent",
    "front_door": "accent",
    "roof": "roof",
    "foundation": "masonry",
}


def resolve_treatment_key(ext: dict, kind: str, key: str, item_override=None):
    """R3 precedence for one treatment key: the item OVERRIDE, else the KIND's
    treatment, else None (the application default). `item_override` is the
    optional `exterior` object stored on the item (wall / opening / roof)."""
    if item_override and key in item_override:
        return item_override[key]
    treatment = (ext.get("kinds") or {}).get(kind) or {}
    if key in treatment:
        return treatment[key]
    return None


def resolve_treatment(ext: dict, kind: str, item_override=None) -> dict:
    """The fully resolved treatment for a part: the kind's treatment overlaid
    by the item's override (item wins key by key). Keys absent from both are
    simply absent (the reader falls back to its own default -- the 0329 rule)."""
    out = dict((ext.get("kinds") or {}).get(kind) or {})
    if item_override:
        out.update(item_override)
    return out


def resolve_material(ext: dict, material_id):
    """The material object with `material_id`, or None."""
    for m in (ext.get("materials") or []):
        if m.get("id") == material_id:
            return m
    return None


def _colour_hex(ext: dict, colour_id):
    """The hex of `colour_id`. Colour ids are project-unique, so every palette
    is searched (the active one first)."""
    ap = ext.get("active_palette")
    palettes = sorted((ext.get("palettes") or []),
                      key=lambda p: 0 if p.get("id") == ap else 1)
    for pal in palettes:
        for col in (pal.get("colors") or []):
            if col.get("id") == colour_id:
                return col.get("hex")
    return None


def resolve_base_color_hex(ext: dict, material: dict):
    """A material's base colour as an sRGB hex string, or None if it does not
    resolve. `base_color_ref` is a pinned colour (the override); otherwise
    `base_color_role` is looked up in the ACTIVE palette's role map and that
    colour returned -- so switching the active palette recolours every material
    bound by role, which is the whole point of a role (0431 §2)."""
    if "base_color_ref" in material:
        return _colour_hex(ext, material["base_color_ref"])
    role = material.get("base_color_role")
    if role is None:
        return None
    active = next((p for p in (ext.get("palettes") or [])
                   if p.get("id") == ext.get("active_palette")), None)
    if active is None:
        return None
    cid = (active.get("roles") or {}).get(role)
    return _colour_hex(ext, cid) if cid else None


def outdoor_side(wall: dict):
    """0431 R3: which side of a wall faces outdoors, read from its room refs
    (`left`/`right`, a room id or null). Returns:
      'left' / 'right' -- that side has no room, so it is the outdoor face;
      'both'           -- neither side has a room (a free-standing wall: both
                          faces are outdoor);
      None             -- rooms on both sides (an interior wall: no outdoor
                          face, so an exterior treatment does not apply).
    Walls are split per outline edge, so left/right are single-valued (the
    schema's own note); a wall with rooms on both sides is the both-sides case
    this returns None for."""
    left = wall.get("left")
    right = wall.get("right")
    if left is None and right is None:
        return "both"
    if left is None:
        return "left"
    if right is None:
        return "right"
    return None
