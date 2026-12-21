"""Qt-free dataclasses for the v5 design document (P1.1).

The single Python definition of the v5 schema's shape. `Design.from_dict` /
`to_dict` round-trip a `floorplanner-design` document BYTE-IDENTICALLY: a field
that is present-with-null (e.g. a free wall's `left: null`) is kept as null, and
a field that is absent (e.g. a room with no `area_accounting`) stays absent --
the `_MISSING` sentinel distinguishes the two. Sub-structures the schema does not
give their own object type (`settings`, `anchor`, `placement`, `label`,
`properties`, `pos`, provenance fields) are carried as raw values, so they
round-trip verbatim.

This module imports ONLY the standard library -- no Qt, no other floorplanner
module. `tests/test_design_model.py` asserts that in isolation. No behaviour and
no callers yet; the scene<->design bridge arrives at P1.4/P1.5.
"""
from dataclasses import dataclass
from typing import Any, ClassVar

# sentinel for "key absent from the source" -- distinct from JSON null (None),
# which is a present value we must preserve
_MISSING = object()

# field spec markers used in each dataclass's FIELDS table
RAW = "raw"                      # scalar / raw dict / raw list, stored as-is


def _list(child):
    return ("list", child)      # a JSON array of `child` dataclasses


@dataclass
class _Node:
    """Shared from_dict/to_dict driven by the subclass's FIELDS table.
    FIELDS is an ordered list of (name, spec); spec is RAW, a _Node subclass
    (nested object), or _list(subclass) (array of objects). Emit order follows
    FIELDS; absent (_MISSING) fields are omitted, so presence round-trips."""
    FIELDS: ClassVar = []

    @classmethod
    def from_dict(cls, d: dict):
        obj = cls()
        for name, spec in cls.FIELDS:
            if name not in d:
                continue                        # leave the _MISSING default
            v = d[name]
            if spec is RAW or v is None:
                setattr(obj, name, v)
            elif isinstance(spec, tuple):       # ("list", child)
                setattr(obj, name, [spec[1].from_dict(x) for x in v])
            else:                               # nested object
                setattr(obj, name, spec.from_dict(v))
        return obj

    def to_dict(self) -> dict:
        out = {}
        for name, spec in self.FIELDS:
            v = getattr(self, name)
            if v is _MISSING:
                continue                        # absent in source -> absent here
            if spec is RAW or v is None:
                out[name] = v
            elif isinstance(spec, tuple):
                out[name] = [c.to_dict() for c in v]
            else:
                out[name] = v.to_dict()
        return out


@dataclass
class Level(_Node):
    FIELDS: ClassVar = [("id", RAW), ("name", RAW), ("elevation_in", RAW),
                        ("height_in", RAW), ("kind", RAW), ("reference", RAW)]
    id: Any = _MISSING
    name: Any = _MISSING
    elevation_in: Any = _MISSING
    height_in: Any = _MISSING
    kind: Any = _MISSING
    reference: Any = _MISSING


@dataclass
class Vertex(_Node):
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("x", RAW), ("y", RAW),
                        ("locked", RAW), ("name", RAW), ("uid", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    x: Any = _MISSING
    y: Any = _MISSING
    locked: Any = _MISSING
    name: Any = _MISSING
    uid: Any = _MISSING                  # 0316: the persisted session label (V<n>)


@dataclass
class Opening(_Node):
    # data order: required (id,kind,code,anchor) then the door-only optionals;
    # sill_in/head_in are appended (absent in the corpus) so present fields keep
    # their source order
    FIELDS: ClassVar = [("id", RAW), ("kind", RAW), ("code", RAW),
                        ("anchor", RAW), ("door_type", RAW), ("hinge", RAW),
                        ("swings_toward", RAW), ("sill_in", RAW),
                        ("head_in", RAW), ("exterior", RAW), ("uid", RAW)]
    id: Any = _MISSING
    kind: Any = _MISSING
    code: Any = _MISSING
    anchor: Any = _MISSING
    door_type: Any = _MISSING
    hinge: Any = _MISSING
    swings_toward: Any = _MISSING
    sill_in: Any = _MISSING
    head_in: Any = _MISSING
    exterior: Any = _MISSING             # 0431 A1 R3: per-item exterior-art override (raw)
    uid: Any = _MISSING                  # 0316: the persisted session label (O<n>)


@dataclass
class Wall(_Node):
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("v1", RAW), ("v2", RAW),
                        ("type", RAW), ("left", RAW), ("right", RAW),
                        ("openings", _list(Opening)), ("thickness_in", RAW),
                        ("finish_left", RAW), ("finish_right", RAW),
                        ("name", RAW), ("bound_to", RAW),
                        ("exterior", RAW), ("uid", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    v1: Any = _MISSING
    v2: Any = _MISSING
    type: Any = _MISSING
    left: Any = _MISSING
    right: Any = _MISSING
    openings: Any = _MISSING
    thickness_in: Any = _MISSING
    finish_left: Any = _MISSING
    finish_right: Any = _MISSING
    name: Any = _MISSING
    bound_to: Any = _MISSING    # 0296: {roof, part} for a `dormer` wall
    exterior: Any = _MISSING    # 0431 A1 R3: per-item exterior-art override (raw)
    uid: Any = _MISSING         # 0316: the persisted session label (W<n>)


@dataclass
class OutlineEdge(_Node):
    FIELDS: ClassVar = [("v", RAW), ("wall", RAW)]
    v: Any = _MISSING
    wall: Any = _MISSING


@dataclass
class Room(_Node):
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("name", RAW),
                        ("category", RAW), ("outline", _list(OutlineEdge)),
                        ("placement", RAW), ("label", RAW), ("properties", RAW),
                        ("area_accounting", RAW), ("holes", RAW),
                        ("nominal_size", RAW), ("uid", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    name: Any = _MISSING
    category: Any = _MISSING
    outline: Any = _MISSING
    placement: Any = _MISSING
    label: Any = _MISSING
    properties: Any = _MISSING
    area_accounting: Any = _MISSING
    holes: Any = _MISSING
    nominal_size: Any = _MISSING
    uid: Any = _MISSING                  # 0316: the persisted session label (R<n>)


@dataclass
class Furnishing(_Node):
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("kind", RAW),
                        ("room", RAW), ("pos", RAW), ("rotation", RAW),
                        ("name", RAW), ("state", RAW), ("uid", RAW),
                        ("print_pdf", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    kind: Any = _MISSING
    room: Any = _MISSING
    pos: Any = _MISSING
    rotation: Any = _MISSING
    name: Any = _MISSING                 # 0394 Phase B: the user-given name
    state: Any = _MISSING
    uid: Any = _MISSING                  # 0316: the persisted session label (F<n>)
    print_pdf: Any = _MISSING            # 0406: PDF opt-out (absent = True = print)


@dataclass
class Camera(_Node):
    """0313: a plan VIEWPOINT -- a camera the user drops, aims (`rotation`, the
    aim in degrees, 0 = +x), and opens an elevation from. OPTIONAL block,
    additive (no version bump), the same RAW-passthrough shape furnishings use."""
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("pos", RAW),
                        ("rotation", RAW), ("name", RAW),
                        ("show_furnishings", RAW), ("show_cabinetry", RAW),
                        ("show_house_side", RAW), ("uid", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    pos: Any = _MISSING
    rotation: Any = _MISSING
    name: Any = _MISSING
    show_furnishings: Any = _MISSING
    show_cabinetry: Any = _MISSING
    show_house_side: Any = _MISSING      # 0317: whole-house-side elevation mode
    uid: Any = _MISSING                  # 0316: the persisted session label (C<n>)


@dataclass
class Group(_Node):
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("name", RAW),
                        ("members", RAW), ("rotation", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    name: Any = _MISSING
    members: Any = _MISSING
    rotation: Any = _MISSING


@dataclass
class Roof(_Node):
    """P1.1's own additive shape, added at 0139-ruling.md ("the roofline
    plan") R1: a ridge line, two heights, an overhang, and a per-end
    gable/hip flag. `ridge`/`gable` are raw 2-element arrays -- points
    and booleans respectively -- not their own dataclasses, the same
    RAW-passthrough convention `Furnishing.pos`/`Room.placement` already
    use for a schema shape with no sub-object identity of its own.
    Pitch is DERIVED (rise over the ridge-to-eaves horizontal run), never
    stored -- the two heights are the source of truth, so a UI showing a
    live pitch and one accepting a typed pitch are the same dialog
    recomputing whichever height is unlocked, not two representations
    that can disagree.

    `marker_end` -- 0 (`ridge[0]`) or 1 (`ridge[1]`) -- added at R2b
    (0140-ruling.md's End-On marker): which ridge end the marker sits at,
    document state so it survives reload, same as a room label's offset.
    OPTIONAL (schema default 1) so R1/R2's own roof records, written before
    this field existed, stay valid without a migration.

    `span_in` -- added at R4a (0154-ruling.md): `[left, right]`, the
    perpendicular ridge-to-eaves-start distance per side (a ridge-relative
    side, not the `ridge`-endpoint index `gable`/`marker_end` use).
    OPTIONAL: a roof written before R4a has none, and `apply_design_to_scene`
    materialises it (both sides identical) from the same nearest-wall
    search that used to compute it live on every load -- once materialised
    and saved, a reload never re-derives it again. `overhang_in` stays the
    same field name but changes shape at R4a, `[left, right]` instead of
    one number -- also migrated on load, also RAW (a plain number or a
    2-list are both valid raw values, so no dataclass change was needed
    for it, only for the reader/writer either side of this class).

    `eaves_bind` -- added at R4a: `"manual"` (default) or `"room_top"`
    (R4b's own dialog toggle; this tranche only gives it a field to
    round-trip). OPTIONAL, same reasoning as `marker_end`."""
    FIELDS: ClassVar = [("id", RAW), ("level", RAW), ("ridge", RAW),
                        ("eaves_h_in", RAW), ("ridge_h_in", RAW),
                        ("overhang_in", RAW), ("span_in", RAW),
                        ("eaves_bind", RAW), ("gable", RAW),
                        ("marker_end", RAW), ("host", RAW), ("form", RAW),
                        ("openings", RAW), ("hip_run_in", RAW),
                        ("end_overhang_in", RAW), ("wall_span_in", RAW),
                        ("box_half_in", RAW), ("dormer_walls", RAW),
                        ("dormer_params", RAW), ("dormer_anchor", RAW),
                        ("dormer_rotation", RAW),
                        ("end_clip", RAW), ("end_clip_at", RAW),
                        ("end_clip_into", RAW),
                        ("exterior", RAW), ("uid", RAW)]
    id: Any = _MISSING
    level: Any = _MISSING
    ridge: Any = _MISSING
    eaves_h_in: Any = _MISSING
    ridge_h_in: Any = _MISSING
    overhang_in: Any = _MISSING
    span_in: Any = _MISSING
    eaves_bind: Any = _MISSING
    gable: Any = _MISSING
    marker_end: Any = _MISSING
    # R5b (0191-ruling.md sec1): a DORMER is a roof with a `host` -- the id
    # of the roof it stands on. OPTIONAL; presence is what makes it a
    # dormer. Additive (ROADMAP R-B), no version bump.
    host: Any = _MISSING
    # 0248-report.md sec3 plan A: `"gable"` (default) or `"shed"` -- one plane
    # off the ridge, down the left side only. OPTIONAL, omitted when gable.
    form: Any = _MISSING
    # 0248-report.md sec3 plan B: a DORMER's openings, cut into its generated
    # face -- the same records a wall carries. OPTIONAL, dormer only.
    openings: Any = _MISSING
    # 0258-report.md (0248 sec2 item 6): the hip run per end, `[end0, end1]`,
    # a length or null (= derived, the mean of the spans). OPTIONAL, omitted
    # while both ends are derived.
    hip_run_in: Any = _MISSING
    # The per-END overhang `[end0, end1]` along the ridge axis -- the rake
    # (gable overhang) at a gable end, and a dormer's FACE eave at `end0`.
    # OPTIONAL, additive, omitted when both are 0 (so a roof written before
    # this field round-trips unchanged).
    end_overhang_in: Any = _MISSING
    # DORMER_CONROLS.md control C: the dormer's vertical WALL offsets
    # `[left, right]`, decoupled from `span_in` (the eaves line / pitch).
    # OPTIONAL, dormer only, omitted while the walls sit on the eaves line.
    wall_span_in: Any = _MISSING
    # DORMER_CONROLS.md control B: the frame half-width `[left, right]` that
    # clips the roof lines. OPTIONAL, dormer only, omitted while unclipped.
    box_half_in: Any = _MISSING
    # 0296: which of a dormer's minted walls are on. OPTIONAL, omitted = all.
    dormer_walls: Any = _MISSING
    # 0445 (dormer unification): a PARAMETRIC dormer's `dormer_geometry` STATE --
    # the furnishing dormer's full control surface, now driving a persistent
    # RoofItem dormer. OPTIONAL, dormer only, omitted on an ordinary roof.
    dormer_params: Any = _MISSING
    # 0445: a parametric dormer's ANCHOR `[x, y]` (the furnishing `pos`: the
    # face frame origin shifted up the ridge) and the ridge ROTATION (degrees),
    # the source of truth p1/p2 are derived from. OPTIONAL, parametric dormer only.
    dormer_anchor: Any = _MISSING
    dormer_rotation: Any = _MISSING
    # 0483: the per-end CLIP -- `end_clip` [end0, end1] toggles cutting that gable
    # end at the first other roof the ridge runs into (an X-crossing reads as a
    # T); `end_clip_at` is the DERIVED cut point per end (the eaves_bind
    # discipline: written so load/3D need not recompute), `end_clip_into` the
    # session label each clipped end merges into. OPTIONAL, plain roof only,
    # omitted while both ends are unclipped.
    end_clip: Any = _MISSING
    end_clip_at: Any = _MISSING
    end_clip_into: Any = _MISSING
    # 0431 A1 R3: per-item exterior-art override (raw dict of overridden keys).
    exterior: Any = _MISSING
    # 0316: the persisted session label (RF<n>), so a Find by number survives
    # save/open. OPTIONAL, omitted when the canonical id already recovers it.
    uid: Any = _MISSING


@dataclass
class Provenance(_Node):
    FIELDS: ClassVar = [("migrated_from", RAW), ("tool", RAW), ("mode", RAW),
                        ("endpoints_welded", RAW), ("openings_deduped", RAW),
                        ("notes", RAW)]
    migrated_from: Any = _MISSING
    tool: Any = _MISSING
    mode: Any = _MISSING
    endpoints_welded: Any = _MISSING
    openings_deduped: Any = _MISSING
    notes: Any = _MISSING


@dataclass
class Design(_Node):
    FIELDS: ClassVar = [("format", RAW), ("version", RAW), ("units", RAW),
                        ("settings", RAW), ("levels", _list(Level)),
                        ("vertices", _list(Vertex)), ("walls", _list(Wall)),
                        ("rooms", _list(Room)),
                        ("furnishings", _list(Furnishing)),
                        ("groups", _list(Group)), ("reference_images", RAW),
                        ("annotations", RAW), ("roofs", _list(Roof)),
                        ("cameras", _list(Camera)), ("removals", RAW),
                        ("site", RAW), ("provenance", Provenance),
                        ("exterior", RAW)]
    format: Any = _MISSING
    version: Any = _MISSING
    units: Any = _MISSING
    settings: Any = _MISSING
    levels: Any = _MISSING
    vertices: Any = _MISSING
    walls: Any = _MISSING
    rooms: Any = _MISSING
    furnishings: Any = _MISSING
    groups: Any = _MISSING
    reference_images: Any = _MISSING
    annotations: Any = _MISSING
    roofs: Any = _MISSING
    cameras: Any = _MISSING
    removals: Any = _MISSING          # 0394 Phase C: the removal audit log
    site: Any = _MISSING              # 0412: the geographic site (lat/lon + North)
    provenance: Any = _MISSING
    exterior: Any = _MISSING          # 0431 A1: the exterior-art block (raw)
