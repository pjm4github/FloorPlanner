"""Cabinets and appliances as PARTS -- pure Python, the ONE calculator.

NO Qt AND NO `floorplanner` IMPORT, on purpose: the 3D viewer and the asset
generator both load this file BY PATH (as they do `stair_geometry.py`), so
the 3D solid, the properties dialog's preview and -- later -- the camera
elevation all draw the same doors, drawers, toe kick and countertop.

A cabinet is a list of `Part`s. Each is an upright prism over a plan
quadrilateral, with a ROLE ("cabinet", "countertop", "hardware", ...) rather
than a colour: `resolve_materials` turns roles into materials from the
cabinet's own choices, else its ROOM'S STYLE, else the defaults. That order
is the whole style feature -- restyle the room and every cabinet in it that
was not overridden follows.

LOCAL COORDINATES (inches). `x` runs across the cabinet, 0 at its centre.
`f` is distance out from the WALL: 0 at the back, the cabinet's depth at its
front. `z` is height above the FLOOR of its level (so a wall cabinet's parts
start at its mounting height). The plan symbol is drawn back-up, so a viewer
maps `f` to its own local y as `depth / 2 - f`.

Dimensions are the trade's, not invented here: a 34.5 in base box on a 4.5 in
toe kick set 3 in back, under a 1.5 in top; 12 in deep wall cabinets hung
18 in above the counter; 21 in deep vanities; 3 in width modules
(docs/furnishing-spec/CABINETS_AND_ROOM_STYLE_PLAN.md sec 2, with sources).
"""
import math
import random
from dataclasses import dataclass

# --------------------------------------------------------------------------
# the style vocabulary -- one table per choice: (key, label, material)
# --------------------------------------------------------------------------
FINISHES = (
    ("modern_white", "Modern white", "cab_white"),
    ("maple", "Maple", "cab_maple"),
    ("cherry", "Cherry", "cab_cherry"),
    ("oak", "Oak", "cab_oak"),
    ("walnut", "Walnut", "cab_walnut"),
    ("espresso", "Espresso", "cab_espresso"),
    ("grey", "Painted grey", "cab_grey"),
    ("navy", "Painted navy", "cab_navy"),
    ("sage", "Painted sage", "cab_sage"),
)
COUNTERTOPS = (
    ("marble", "Marble", "ct_marble"),
    ("tile", "Tile", "ct_tile"),
    ("quartz", "Quartz", "ct_quartz"),
    ("granite", "Granite", "ct_granite"),
    ("soapstone", "Soapstone", "ct_soapstone"),
    ("laminate", "Laminate", "ct_laminate"),
    ("butcher_block", "Butcher block", "ct_butcher_block"),
    ("concrete", "Concrete", "ct_concrete"),
    ("stainless", "Stainless steel", "ct_stainless"),
)
HARDWARE = (
    ("brushed_nickel", "Brushed nickel", "hw_brushed_nickel"),
    ("chrome", "Chrome", "hw_chrome"),
    ("matte_black", "Matte black", "hw_matte_black"),
    ("brass", "Brass", "hw_brass"),
)
# 0441: the wet-room shower-trim finish. Its materials are tuned for THIS
# renderer (no reflection probe), so even "chrome" keeps a light metal colour
# instead of mirroring the dark scene to black (the 0439 trap). (key, label, mat)
FIXTURE_FINISHES = (
    ("chrome", "Chrome", "fx_chrome"),
    ("gold", "Gold", "fx_gold"),
    ("brushed_nickel", "Brushed nickel", "fx_nickel"),
    ("black_matte", "Black matte", "fx_black_matte"),
)
DOOR_STYLES = (("slab", "Slab"), ("shaker", "Shaker (recessed panel)"),
               ("raised", "Raised panel"), ("glass", "Glass front"))
SHEENS = (("matte", "Matte"), ("gloss", "Gloss"), ("gel_coat", "Gel coat"))
COLOURS = (
    ("white", "White", "#f2f2ee"), ("cream", "Cream", "#e9dfc6"),
    ("black", "Black", "#19191b"), ("slate", "Slate", "#4b5560"),
    ("red", "Red", "#a3211c"), ("navy", "Navy", "#1f2f52"),
    ("sage", "Sage", "#8a9a7b"), ("yellow", "Yellow", "#d9b53a"),
    ("copper", "Copper", "#a8623a"), ("sky", "Sky blue", "#7fa8c9"),
    ("silver", "Silver", "#c3c6ca"),
)
# A washer or a dryer comes in gloss white, silver or black (Patrick, 2026-11-15).
LAUNDRY_COLOURS = ("white", "silver", "black")
# What a light gives off: (key, label, colour).  The first four are white
# light by colour temperature; the rest are colours.
LIGHT_COLOURS = (
    ("warm_white", "Warm white (2700 K)", "#ffd9a8"),
    ("soft_white", "Soft white (3000 K)", "#ffe4bf"),
    ("neutral", "Neutral white (4000 K)", "#fff3e0"),
    ("daylight", "Daylight (5000 K)", "#f4f8ff"),
    ("amber", "Amber", "#ffb347"), ("red", "Red", "#ff4a3d"),
    ("green", "Green", "#5fe37a"), ("blue", "Blue", "#5a8cff"),
    ("purple", "Purple", "#b072ff"),
)
FIXTURES = (("recessed", "Recessed can"), ("flush", "Flush mount"),
            ("pendant", "Pendant"), ("linear", "Linear / strip"),
            ("sconce", "Wall sconce"), ("globe", "Globe"),
            ("table", "Table lamp"))
# What can stand under an island: (code, label, width, type, overrides).
ISLAND_SLOTS = (
    ("none", "\u2014 empty \u2014", 0.0, None, {}),
    ("B12", "Base 12 in", 12.0, "base", {"front": "doors"}),
    ("B15", "Base 15 in", 15.0, "base", {}),
    ("B18", "Base 18 in", 18.0, "base", {}),
    ("B24", "Base 24 in", 24.0, "base", {}),
    ("B30", "Base 30 in", 30.0, "base", {}),
    ("B36", "Base 36 in", 36.0, "base", {}),
    ("DB18", "Drawer base 18 in", 18.0, "base", {"front": "drawers"}),
    ("DB24", "Drawer base 24 in", 24.0, "base", {"front": "drawers"}),
    ("DB30", "Drawer base 30 in", 30.0, "base", {"front": "drawers"}),
    ("SB30", "Sink base 30 in", 30.0, "sink_base", {"sink": "single"}),
    ("SB36", "Sink base 36 in", 36.0, "sink_base", {"sink": "double"}),
    ("DW24", "Dishwasher 24 in", 24.0, "appliance", {"appliance": "dishwasher"}),
    # 0338
    ("BS18", "Bar sink base 18 in", 18.0, "sink_base", {"sink": "single"}),
    ("BS24", "Bar sink base 24 in", 24.0, "sink_base", {"sink": "single"}),
    ("CT30", "Cooktop over drawers 30 in", 30.0, "base",
     {"front": "drawers", "cooktop": True}),
    ("CT36", "Cooktop over drawers 36 in", 36.0, "base",
     {"front": "drawers", "cooktop": True}),
    ("RG30", "Range 30 in", 30.0, "appliance", {"appliance": "range"}),
    ("WC15", "Wine cooler 15 in", 15.0, "appliance", {"appliance": "wine_cooler"}),
    ("WC24", "Wine cooler 24 in", 24.0, "appliance", {"appliance": "wine_cooler"}),
    ("MW24", "Microwave drawer 24 in", 24.0, "appliance",
     {"appliance": "microwave_drawer"}),
)
# 0338: fixtures built from parts -- what each is, and what its dialog offers.
FIXTURE_MODELS = ("toilet", "bathtub", "shower", "wet_room", "bookshelf", "fireplace", "grab_bar",
                  "desk", "office_chair", "office_set",
                  "pedal_bin", "dog_crate", "sofa_table",
                  # 0376
                  "corner_desk", "armchair", "wicker_seat", "wicker_table",
                  "umbrella_table", "wall_tv", "wall_art", "table_picture",
                  "plant_floor", "plant_small", "table_arrangement", "floor_vase",
                  "picture_trio",
                  # 0397 §2 / 0398 §3.5: outdoor
                  "pergola", "gas_grill", "ceiling_fan",
                  # 0398 §3: landscape
                  "tree", "shrub", "firepit")
# 0376: a tub's style, what closes it in, and its shower; a picture's subject;
# what stands in a floor vase; how three pictures are hung as one arrangement
TRIO_ORDERS = (("ascending", "2 - 3 - 4, smallest on the left"),
               ("descending", "4 - 3 - 2, largest on the left"))
TRIO_SHAPES = (("row", "One height, widths 2 : 3 : 4"),
               ("stepped", "Stepped: widths and heights 2 : 3 : 4"))
TRIO_RATIO = (2.0, 3.0, 4.0)
TUB_STYLES = (("alcove", "Alcove tub"), ("insert", "Fiberglass wall insert"),
              ("walk_in", "Walk-in tub"), ("clawfoot", "Tub on feet"),
              ("soaker", "Freestanding soaker"))
ENCLOSURES = (("none", "Open"), ("glass", "Glass doors"), ("curtain", "Curtain"))
SHOWERS = (("none", "No shower"), ("single", "Showerhead"),
           ("multi", "Multiple showerheads"))
# 0435: the parametric shower enclosure (shared with the wet room)
SHOWER_WALLS = (("alcove", "Three tiled walls"), ("corner", "Two tiled walls"),
                ("glass", "Glass on three sides"))
SHOWER_HEADS = (("wall", "Wall head"), ("rain", "Rain head"),
                ("both", "Rain and hand"))
SHOWER_DOORS = (("none", "Open (no door)"), ("pivot", "Pivot glass door"),
                ("slider", "Sliding glass door"))
# 0436: the wet room -- a self-contained composite (the shower enclosure engine
# plus a freestanding tub). One wall is FIXED (the plumbing wall: it carries the
# shower head and is marked with a blue dot); the other three are tuneable. Every
# wall picks a TYPE -- tile, glass, or a fiberglass panel. The door is an opening
# cut in one of the three tuneable walls, drawn by the item, not a structural one.
WETROOM_SIDES = ("front", "back", "left", "right")
WALL_TYPES = (("tile", "Tile"), ("glass", "Glass"), ("panel", "Fiberglass panel"))
DOOR_TYPES = (("doorway", "Open doorway"), ("left_hand", "Left-hand"),
              ("right_hand", "Right-hand"), ("slider", "Sliding"))
WETROOM_SIDE_CHOICES = (("front", "Front"), ("back", "Back"),
                        ("left", "Left"), ("right", "Right"))
ART_STYLES = (("abstract", "Abstract"), ("landscape", "Landscape"),
              ("botanical", "Botanical"), ("mono", "Black and white"))
VASE_FILLS = (("branches", "Branches"), ("empty", "Empty"))
# 0398 §3.6: the floor plant's three looks
PLANT_SPECIES = (("fig", "Fiddle-leaf fig"), ("palm", "Palm"), ("snake", "Snake plant"))
COMPUTERS = (("desktop", "Monitor, keyboard and mouse"),
             ("dual", "Two monitors, keyboard and mouse"),
             ("laptop", "Laptop"), ("none", "None"))
PEDESTALS = (("right", "Drawers on the right"), ("left", "Drawers on the left"),
             ("both", "Drawers both sides"), ("none", "No drawers"))
DESK_TOP_T = 1.5
SET_DESK_D = 24.0              # the desk of a desk-and-chair set
CHAIR = 24.0                   # an office chair's footprint, square
CHAIR_SEAT_Z = 19.0
FIXTURE_COLOURS = ("white", "cream", "black", "slate")
SURROUNDS = (("stone", "Stone", "stone"), ("brick", "Brick", "fp_brick"),
             ("marble", "Marble", "ct_marble"), ("tile", "Tile", "ct_tile"),
             ("white", "Painted white", "cab_white"))
BAR_DIAMETER = 1.25            # a grab bar, and its clear space off the wall
BAR_CLEAR = 1.5
ISLAND_SLOT_KEYS = tuple(f"slot_{i}" for i in range(1, 7))
ISLAND_CABINET_D = 24.0        # the cabinets under an island
ISLAND_FRONT_SETBACK = 1.6     # the top overhangs the door side by this much
STOOL = 13.0                   # a counter stool's seat, square
STOOL_SEAT_Z = 24.0            # for a 36 in counter
ROOM = "room"                 # the choice "take it from the room's style"

DEFAULT_STYLE = {"cabinet_finish": "maple", "door_style": "shaker",
                 "countertop": "quartz", "hardware": "brushed_nickel",
                 "backsplash": "countertop"}
STYLE_KEYS = tuple(DEFAULT_STYLE)

# Colour, roughness, metalness -- ONCE, here; `_gen_assets.py` writes these
# into materials.json beside the others.
MATERIALS = {
    "cab_white":    {"colour": [0.93, 0.93, 0.91, 1.0], "roughness": 0.45, "metalness": 0.0},
    "cab_maple":    {"colour": [0.80, 0.64, 0.42, 1.0], "roughness": 0.55, "metalness": 0.0},
    "cab_cherry":   {"colour": [0.48, 0.21, 0.13, 1.0], "roughness": 0.50, "metalness": 0.0},
    "cab_oak":      {"colour": [0.66, 0.49, 0.29, 1.0], "roughness": 0.60, "metalness": 0.0},
    "cab_walnut":   {"colour": [0.33, 0.22, 0.15, 1.0], "roughness": 0.55, "metalness": 0.0},
    "cab_espresso": {"colour": [0.17, 0.12, 0.10, 1.0], "roughness": 0.50, "metalness": 0.0},
    "cab_grey":     {"colour": [0.55, 0.57, 0.58, 1.0], "roughness": 0.50, "metalness": 0.0},
    "cab_navy":     {"colour": [0.13, 0.19, 0.32, 1.0], "roughness": 0.50, "metalness": 0.0},
    "cab_sage":     {"colour": [0.54, 0.60, 0.49, 1.0], "roughness": 0.50, "metalness": 0.0},
    "cabinet_kick": {"colour": [0.10, 0.10, 0.10, 1.0], "roughness": 0.80, "metalness": 0.0},
    # 0436: enclosure glass -- semi-transparent (you see through it) with a sharp
    # reflective sheen (low roughness -> a bright specular highlight off the sun).
    # alpha < 1 makes the viewer's PrincipledMaterial render it in Blend mode.
    "cabinet_glass": {"colour": [0.70, 0.80, 0.84, 0.3], "roughness": 0.05, "metalness": 0.2},
    "mirror_glass":  {"colour": [0.78, 0.82, 0.85, 1.0], "roughness": 0.04, "metalness": 0.95},
    "ct_marble":    {"colour": [0.91, 0.91, 0.89, 1.0], "roughness": 0.20, "metalness": 0.0},
    "ct_tile":      {"colour": [0.80, 0.77, 0.70, 1.0], "roughness": 0.35, "metalness": 0.0},
    "ct_quartz":    {"colour": [0.84, 0.84, 0.82, 1.0], "roughness": 0.25, "metalness": 0.0},
    "ct_granite":   {"colour": [0.33, 0.31, 0.30, 1.0], "roughness": 0.30, "metalness": 0.0},
    "ct_soapstone": {"colour": [0.22, 0.25, 0.25, 1.0], "roughness": 0.60, "metalness": 0.0},
    "ct_laminate":  {"colour": [0.72, 0.68, 0.60, 1.0], "roughness": 0.55, "metalness": 0.0},
    "ct_butcher_block": {"colour": [0.70, 0.50, 0.29, 1.0], "roughness": 0.60, "metalness": 0.0},
    "ct_concrete":  {"colour": [0.56, 0.56, 0.54, 1.0], "roughness": 0.80, "metalness": 0.0},
    "ct_stainless": {"colour": [0.70, 0.72, 0.74, 1.0], "roughness": 0.30, "metalness": 0.90},
    "hw_brushed_nickel": {"colour": [0.68, 0.67, 0.64, 1.0], "roughness": 0.40, "metalness": 0.9},
    "hw_chrome":    {"colour": [0.82, 0.83, 0.85, 1.0], "roughness": 0.12, "metalness": 1.0},
    "hw_matte_black": {"colour": [0.07, 0.07, 0.08, 1.0], "roughness": 0.75, "metalness": 0.3},
    "hw_brass":     {"colour": [0.76, 0.60, 0.26, 1.0], "roughness": 0.30, "metalness": 0.9},
    # 0440: a warm SATIN brass for shower trim -- moderate metalness so it keeps
    # its own bright colour instead of mirroring a dark scene to black (this
    # renderer has no reflection probe, so chrome/metal 1.0 reads near-black).
    "hw_satin_brass": {"colour": [0.82, 0.67, 0.38, 1.0], "roughness": 0.34, "metalness": 0.45},
    # 0441: the four selectable shower-trim finishes. Metalness is kept MODERATE
    # (<= 0.55) for the same no-probe reason -- a bright chrome colour at low
    # metalness reads as polished metal without going black.
    "fx_chrome":    {"colour": [0.80, 0.82, 0.86, 1.0], "roughness": 0.18, "metalness": 0.55},
    "fx_gold":      {"colour": [0.85, 0.66, 0.28, 1.0], "roughness": 0.28, "metalness": 0.50},
    "fx_nickel":    {"colour": [0.73, 0.72, 0.69, 1.0], "roughness": 0.42, "metalness": 0.48},
    "fx_black_matte": {"colour": [0.09, 0.09, 0.10, 1.0], "roughness": 0.72, "metalness": 0.20},
    # An appliance's CUSTOM finish is a sheen plus a colour. The sheen is a
    # material here (its roughness and metalness); the colour rides on the
    # name as "#rrggbb" and replaces the white below.
    "sheen_matte":  {"colour": [1.0, 1.0, 1.0, 1.0], "roughness": 0.90, "metalness": 0.0},
    "sheen_gloss":  {"colour": [1.0, 1.0, 1.0, 1.0], "roughness": 0.12, "metalness": 0.1},
    "sheen_gel_coat": {"colour": [1.0, 1.0, 1.0, 1.0], "roughness": 0.22, "metalness": 0.05},
    # 0333: stools, and lights.  A light's LENS takes the light's own colour
    # the same way a custom appliance does: "light_emit#rrggbb".
    "stool_seat":    {"colour": [0.20, 0.15, 0.12, 1.0], "roughness": 0.70, "metalness": 0.0},
    "light_fixture": {"colour": [0.90, 0.90, 0.88, 1.0], "roughness": 0.45, "metalness": 0.2},
    "light_emit":    {"colour": [1.0, 1.0, 1.0, 1.0], "roughness": 0.30, "metalness": 0.0},
    "fp_brick":      {"colour": [0.58, 0.27, 0.20, 1.0], "roughness": 0.85, "metalness": 0.0},
    "fp_hearth":     {"colour": [0.22, 0.22, 0.23, 1.0], "roughness": 0.60, "metalness": 0.0},
    "fp_firebox":    {"colour": [0.07, 0.07, 0.07, 1.0], "roughness": 0.90, "metalness": 0.0},
    "fp_log":        {"colour": [0.30, 0.20, 0.13, 1.0], "roughness": 0.90, "metalness": 0.0},
    "screen_glass":  {"colour": [0.09, 0.13, 0.20, 1.0], "roughness": 0.10, "metalness": 0.1},
    "book_1":        {"colour": [0.55, 0.16, 0.14, 1.0], "roughness": 0.70, "metalness": 0.0},
    "book_2":        {"colour": [0.15, 0.27, 0.45, 1.0], "roughness": 0.70, "metalness": 0.0},
    "book_3":        {"colour": [0.20, 0.38, 0.26, 1.0], "roughness": 0.70, "metalness": 0.0},
    "book_4":        {"colour": [0.80, 0.72, 0.52, 1.0], "roughness": 0.70, "metalness": 0.0},
    "book_5":        {"colour": [0.28, 0.24, 0.24, 1.0], "roughness": 0.70, "metalness": 0.0},
    # 0376: the two tones a weave needs beside the generator's "wicker"; plants
    # and pots; a shower curtain; the colours a picture is painted in
    "wicker_dark":   {"colour": [0.50, 0.38, 0.23, 1.0], "roughness": 0.92, "metalness": 0.0},
    "wicker_light":  {"colour": [0.84, 0.72, 0.52, 1.0], "roughness": 0.88, "metalness": 0.0},
    "foliage":       {"colour": [0.25, 0.47, 0.22, 1.0], "roughness": 0.85, "metalness": 0.0},
    "foliage_dark":  {"colour": [0.14, 0.33, 0.16, 1.0], "roughness": 0.85, "metalness": 0.0},
    "terracotta":    {"colour": [0.72, 0.40, 0.26, 1.0], "roughness": 0.85, "metalness": 0.0},
    "soil":          {"colour": [0.20, 0.14, 0.10, 1.0], "roughness": 0.95, "metalness": 0.0},
    # 0398 §2.5 / §3: the landscape palette -- leaf greens, conifer greens,
    # bark, two stones (the firepit) and two flame emissives
    "leaf_light":    {"colour": [0.46, 0.63, 0.30, 1.0], "roughness": 0.82, "metalness": 0.0},
    "leaf_warm":     {"colour": [0.55, 0.60, 0.26, 1.0], "roughness": 0.82, "metalness": 0.0},
    "conifer":       {"colour": [0.18, 0.37, 0.29, 1.0], "roughness": 0.84, "metalness": 0.0},
    "conifer_dark":  {"colour": [0.11, 0.26, 0.21, 1.0], "roughness": 0.84, "metalness": 0.0},
    "bark":          {"colour": [0.38, 0.27, 0.18, 1.0], "roughness": 0.92, "metalness": 0.0},
    "stone_1":       {"colour": [0.56, 0.54, 0.51, 1.0], "roughness": 0.88, "metalness": 0.0},
    "stone_2":       {"colour": [0.42, 0.40, 0.38, 1.0], "roughness": 0.88, "metalness": 0.0},
    "ash":           {"colour": [0.33, 0.32, 0.31, 1.0], "roughness": 0.95, "metalness": 0.0},
    "curtain":       {"colour": [0.90, 0.92, 0.93, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_cream":     {"colour": [0.93, 0.90, 0.82, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_blue":      {"colour": [0.17, 0.33, 0.55, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_sky":       {"colour": [0.60, 0.76, 0.88, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_ochre":     {"colour": [0.83, 0.62, 0.20, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_red":       {"colour": [0.70, 0.19, 0.16, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_green":     {"colour": [0.33, 0.50, 0.28, 1.0], "roughness": 0.80, "metalness": 0.0},
    "art_charcoal":  {"colour": [0.16, 0.16, 0.17, 1.0], "roughness": 0.80, "metalness": 0.0},
}

# --------------------------------------------------------------------------
# the trade's dimensions
# --------------------------------------------------------------------------
BASE_BOX_H = 34.5
TOP_T = 1.5
KICK_H, KICK_D = 4.5, 3.0
DOOR_T = 0.75
STILE_W = 2.25                 # a five-piece door's stiles and rails
DRAWER_H = 6.0                 # the top drawer front, over doors
REVEAL = {"full": 0.125, "partial": 1.0}
WALL_UNDERSIDE = 54.0          # 36 in counter + 18 in backsplash
CORNER_LEG = 24.0
# 0368
COUNTER_H = BASE_BOX_H + TOP_T  # 36: where a unit standing on a base unit starts
DESK_BOX_H = 28.5              # a kitchen desk: 30 in to the top of its counter
DESK_DRAWER_H = 4.5            # the one shallow drawer under a desk's top
PANEL_T = 0.75                 # an end panel, a cap, a light rail

TYPES = ("base", "sink_base", "corner_base", "wall", "tall", "appliance",
         "island", "light", "fixture", "mirror",
         "kitchen_desk", "corner_wall", "suspended")

# Every catalog kind this file builds, with what it is born as. The generator
# writes each into the manifest (`cabinet`), refusing if a size here disagrees
# with the catalog's own.
PRESETS = {
    "base_cab_24": {"type": "base", "width_in": 24, "depth_in": 24},
    "base_cab_36": {"type": "base", "width_in": 36, "depth_in": 24},
    "drawer_base_18": {"type": "base", "width_in": 18, "depth_in": 24,
                       "front": "drawers", "drawers": 3},
    "sink_base_36": {"type": "sink_base", "width_in": 36, "depth_in": 24,
                     "sink": "double"},
    "corner_base_36": {"type": "corner_base", "width_in": 36, "depth_in": 36},
    "pantry_18": {"type": "tall", "width_in": 18, "depth_in": 24, "height_in": 84},
    "pantry_24": {"type": "tall", "width_in": 24, "depth_in": 24, "height_in": 84},
    "pantry_36": {"type": "tall", "width_in": 36, "depth_in": 24, "height_in": 84},
    "wall_cab_24": {"type": "wall", "width_in": 24, "depth_in": 12, "height_in": 30},
    "wall_cab_30": {"type": "wall", "width_in": 30, "depth_in": 12, "height_in": 30},
    "wall_cab_36": {"type": "wall", "width_in": 36, "depth_in": 12, "height_in": 30},
    # 0368. A tall unit of any width, one to four doors across: 84 in, the top
    # of a wall cabinet. `stands` puts it on the floor or on a base unit's
    # counter; either way it tops out with the wall cabinets.
    "tall_cab": {"type": "tall", "width_in": 24, "depth_in": 24, "height_in": 84},
    # the room's countertop at desk height, one shallow full-width drawer
    "kitchen_desk": {"type": "kitchen_desk", "width_in": 48, "depth_in": 24,
                     "height_in": DESK_BOX_H},
    # a corner WALL cabinet: two wings, `width_in` along the wall behind and
    # `wing_in` along the side wall, each `depth_in` deep
    "corner_wall_cab": {"type": "corner_wall", "width_in": 24, "wing_in": 24,
                        "depth_in": 12, "height_in": 30},
    # hung from the ceiling over an island: its height is its room's ceiling
    "ceiling_cab": {"type": "suspended", "width_in": 48, "depth_in": 15,
                    "height_in": 24},
    "vanity": {"type": "sink_base", "width_in": 30, "depth_in": 21,
               "height_in": 32.5, "sink": "single", "sink_material": "porcelain"},
    "vanity_24": {"type": "sink_base", "width_in": 24, "depth_in": 21,
                  "height_in": 32.5, "sink": "single", "sink_material": "porcelain"},
    "vanity_36": {"type": "sink_base", "width_in": 36, "depth_in": 21,
                  "height_in": 32.5, "sink": "single", "sink_material": "porcelain"},
    "vanity_48": {"type": "sink_base", "width_in": 48, "depth_in": 21,
                  "height_in": 32.5, "sink": "double", "sink_material": "porcelain"},
    "medicine_cabinet": {"type": "mirror", "width_in": 30, "has_cabinet": True,
                         "light_style": "bar"},
    "vanity_mirror": {"type": "mirror", "width_in": 36, "has_cabinet": False,
                      "light_style": "backlit"},
    "refrigerator": {"type": "appliance", "appliance": "refrigerator",
                     "width_in": 36, "depth_in": 30, "height_in": 70},
    "range": {"type": "appliance", "appliance": "range",
              "width_in": 30, "depth_in": 26, "height_in": 36},
    "dishwasher": {"type": "appliance", "appliance": "dishwasher",
                   "width_in": 24, "depth_in": 24, "height_in": 34},
    # gloss white by default; silver or black from the dialog
    "washer": {"type": "appliance", "appliance": "washer",
               "width_in": 27, "depth_in": 30, "height_in": 38,
               "finish_mode": "custom", "sheen": "gloss", "colour": "white"},
    "dryer": {"type": "appliance", "appliance": "dryer",
              "width_in": 27, "depth_in": 30, "height_in": 38,
              "finish_mode": "custom", "sheen": "gloss", "colour": "white"},
    # 0333: over the range.  Both hang on the wall: `floor_to_bottom_in`.
    "range_hood": {"type": "appliance", "appliance": "hood", "wall_mounted": True,
                   "width_in": 30, "depth_in": 20, "height_in": 18,
                   "floor_to_bottom_in": 66},
    "microwave_otr": {"type": "appliance", "appliance": "microwave",
                      "wall_mounted": True, "width_in": 30, "depth_in": 16,
                      "height_in": 17, "floor_to_bottom_in": 54},
    # An island: cabinets and appliances in SLOTS along one side, stools along
    # the other, one countertop over all of it.
    "kitchen_island": {"type": "island", "width_in": 72, "depth_in": 39,
                       "slot_1": "B36", "slot_2": "B36", "seats": 3},
    "island_sink": {"type": "island", "width_in": 84, "depth_in": 42,
                    "slot_1": "B24", "slot_2": "SB36", "slot_3": "DW24",
                    "seats": 3},
    # Lights.  A fixture's shape, colour and output are parameters; ceiling
    # fixtures hang from the ceiling of the room they are placed in.
    "light_recessed": {"type": "light", "fixture": "recessed", "width_in": 6,
                       "depth_in": 6, "size_in": 6, "beam": "spot"},
    "light_flush": {"type": "light", "fixture": "flush", "width_in": 14,
                    "depth_in": 14, "size_in": 14},
    "light_pendant": {"type": "light", "fixture": "pendant", "width_in": 12,
                      "depth_in": 12, "size_in": 12, "drop_in": 30},
    "light_linear": {"type": "light", "fixture": "linear", "width_in": 48,
                     "depth_in": 6, "size_in": 48},
    "light_sconce": {"type": "light", "fixture": "sconce", "width_in": 6,
                     "depth_in": 5, "size_in": 6, "floor_to_bottom_in": 66},
    # 0338: fixtures.  `model` says which; the kind decides it, never the file.
    "toilet": {"type": "fixture", "model": "toilet", "width_in": 20,
               "depth_in": 28, "height_in": 30},
    "bathtub": {"type": "fixture", "model": "bathtub", "width_in": 30,
                "depth_in": 60, "height_in": 20},
    # 0435: the showers become one parametric enclosure fixture (model "shower");
    # footprint + height agree with the catalog so the generator validates.
    "shower": {"type": "fixture", "model": "shower", "width_in": 36,
               "depth_in": 36, "height_in": 78, "walls": "alcove",
               "door": "pivot", "surround": "tile"},
    "walk_in_shower": {"type": "fixture", "model": "shower", "width_in": 60,
                       "depth_in": 42, "height_in": 78, "walls": "corner",
                       "door": "none", "bench": True, "surround": "tile"},
    "glass_shower": {"type": "fixture", "model": "shower", "width_in": 60,
                     "depth_in": 48, "height_in": 78, "walls": "glass",
                     "door": "pivot", "surround": "tile"},
    # 0436: the wet room -- a composite; height_in is the wall height.
    "wet_room": {"type": "fixture", "model": "wet_room", "width_in": 96,
                 "depth_in": 66, "height_in": 90, "surround": "tile"},
    "bookshelf": {"type": "fixture", "model": "bookshelf", "width_in": 36,
                  "depth_in": 12, "height_in": 72},
    "gas_fireplace": {"type": "fixture", "model": "fireplace", "width_in": 48,
                      "depth_in": 20, "height_in": 40},
    "grab_bar": {"type": "fixture", "model": "grab_bar", "wall_mounted": True,
                 "width_in": 24, "depth_in": 3.5, "height_in": 3,
                 "length_in": 24, "floor_to_bottom_in": 32},
    # 0340: the office.  `height_in` is the DESK top; a chair's is its back.
    "desk": {"type": "fixture", "model": "desk", "width_in": 60,
             "depth_in": 30, "height_in": 30},
    "office_chair": {"type": "fixture", "model": "office_chair",
                     "width_in": 24, "depth_in": 24, "height_in": 40,
                     "colour": "black"},
    "office_set": {"type": "fixture", "model": "office_set", "width_in": 54,
                   "depth_in": 36, "height_in": 30, "colour": "black"},
    # 0341
    "pedal_bin": {"type": "fixture", "model": "pedal_bin", "width_in": 13,
                  "depth_in": 16, "height_in": 24},
    "dog_crate": {"type": "fixture", "model": "dog_crate", "width_in": 36,
                  "depth_in": 24, "height_in": 26, "colour": "slate"},
    "sofa_table": {"type": "fixture", "model": "sofa_table", "width_in": 48,
                   "depth_in": 14, "height_in": 30, "shelves": 1},
    # 0376.  A corner desk: `width_in` along the wall, `depth_in` the return's
    # reach, `wing_in` each board's depth.  An umbrella table's footprint is its
    # table (`size_in`) plus a chair each side; a TV's is its diagonal.
    "corner_desk": {"type": "fixture", "model": "corner_desk", "width_in": 60,
                    "depth_in": 60, "wing_in": 24, "height_in": 30,
                    "computer": "none", "finish": "maple"},
    "armchair": {"type": "fixture", "model": "armchair", "width_in": 33,
                 "depth_in": 33, "height_in": 32, "colour": "slate"},
    "wicker_chair": {"type": "fixture", "model": "wicker_seat", "width_in": 27,
                     "depth_in": 28, "height_in": 33, "seats": 1, "colour": "cream"},
    "wicker_chair_small": {"type": "fixture", "model": "wicker_seat",
                           "width_in": 23, "depth_in": 24, "height_in": 31,
                           "seats": 1, "colour": "cream"},
    "wicker_loveseat": {"type": "fixture", "model": "wicker_seat", "width_in": 50,
                        "depth_in": 29, "height_in": 33, "seats": 2,
                        "colour": "cream"},
    "wicker_table": {"type": "fixture", "model": "wicker_table", "width_in": 20,
                     "depth_in": 20, "height_in": 20},
    "umbrella_table": {"type": "fixture", "model": "umbrella_table",
                       "width_in": 96, "depth_in": 96, "height_in": 30,
                       "size_in": 42, "colour": "navy", "finish": "oak"},
    "large_tv": {"type": "fixture", "model": "wall_tv", "wall_mounted": True,
                 "width_in": 66, "depth_in": 4, "height_in": 38, "size_in": 75,
                 "floor_to_bottom_in": 42},
    # 0397 §2 / 0398 §3.5: a pergola -- posts, doubled beams, rafters, purlins
    # and an optional lattice. All upright blocks; `attached` drops the back
    # posts for a ledger against a wall. Furnishings may stand under it.
    "pergola": {"type": "fixture", "model": "pergola", "width_in": 144,
                "depth_in": 120, "height_in": 96, "rafter_spacing_in": 16,
                "lattice": "none", "attached": False},
    # 0397 §2.1: a gas grill. `burners` sets the firebox width; the footprint
    # and height are DERIVED. `grill_base` built_in drops the cart, wheels and
    # shelves; `grill_shelves` extends the footprint; a side burner needs a shelf.
    "gas_grill": {"type": "fixture", "model": "gas_grill", "width_in": 54,
                  "depth_in": 25, "height_in": 47, "burners": 4,
                  "grill_shelves": "both", "side_burner": False,
                  "grill_base": "cart", "grill_finish": "stainless",
                  "lid": "closed"},
    # 0397 §2.2: a ceiling fan. It hangs from the room's ceiling; the footprint
    # is span x span. `light` kit makes it a real light; `downrod_in` 0 is a
    # hugger. The blade-clearance advisory fires under 84 in (cabinets.evaluate).
    "ceiling_fan": {"type": "fixture", "model": "ceiling_fan", "width_in": 52,
                    "depth_in": 52, "height_in": 14, "span_in": 52, "blades": 5,
                    "downrod_in": 0, "light": "kit", "fan_finish": "white",
                    "blade_finish": "same"},
    # 0398 §3: landscape -- a tree (canopy is the footprint), a shrub, a firepit.
    "tree": {"type": "fixture", "model": "tree", "width_in": 168, "depth_in": 168,
             "height_in": 240, "species": "broadleaf", "canopy_in": 168},
    "shrub": {"type": "fixture", "model": "shrub", "width_in": 54, "depth_in": 54,
              "height_in": 42, "shrub_form": "rounded"},
    "firepit": {"type": "fixture", "model": "firepit", "width_in": 48,
                "depth_in": 48, "height_in": 14, "firepit_shape": "round",
                "fuel": "wood", "lit": True},
    # decor.  What stands on a table says how high that table is, the way a
    # table lamp does: `floor_to_bottom_in`.
    "wall_art": {"type": "fixture", "model": "wall_art", "wall_mounted": True,
                 "width_in": 36, "depth_in": 1.5, "height_in": 24,
                 "floor_to_bottom_in": 48, "art": "abstract", "finish": "walnut"},
    "table_picture": {"type": "fixture", "model": "table_picture",
                      "wall_mounted": True, "width_in": 8, "depth_in": 4,
                      "height_in": 10, "floor_to_bottom_in": 30,
                      "art": "landscape", "finish": "espresso"},
    "plant_floor": {"type": "fixture", "model": "plant_floor", "width_in": 24,
                    "depth_in": 24, "height_in": 60},
    "plant_small": {"type": "fixture", "model": "plant_small",
                    "wall_mounted": True, "width_in": 10, "depth_in": 10,
                    "height_in": 14, "floor_to_bottom_in": 30},
    "table_arrangement": {"type": "fixture", "model": "table_arrangement",
                          "wall_mounted": True, "width_in": 10, "depth_in": 10,
                          "height_in": 18, "floor_to_bottom_in": 30},
    "floor_vase": {"type": "fixture", "model": "floor_vase", "width_in": 12,
                   "depth_in": 12, "height_in": 30, "colour": "navy"},
    # three pictures hung as one: `width_in` is the whole arrangement
    "picture_trio": {"type": "fixture", "model": "picture_trio",
                     "wall_mounted": True, "width_in": 72, "depth_in": 1.5,
                     "height_in": 30, "floor_to_bottom_in": 44,
                     "art": "abstract", "finish": "walnut"},
    # a lamp STANDS ON something: `floor_to_bottom_in` is that surface
    "table_lamp": {"type": "light", "fixture": "table", "width_in": 12,
                   "depth_in": 12, "size_in": 12, "floor_to_bottom_in": 30,
                   "drop_in": 22},
}

_TYPE_DEFAULTS = {
    "base": {"height_in": BASE_BOX_H, "front": "drawer_over_doors", "top_on": True},
    "sink_base": {"height_in": BASE_BOX_H, "front": "false_front", "top_on": True,
                  "sink": "single"},
    "corner_base": {"height_in": BASE_BOX_H, "front": "doors", "top_on": True,
                    "corner_type": "diagonal"},
    "wall": {"height_in": 30.0, "front": "doors", "top_on": False,
             "floor_to_bottom_in": WALL_UNDERSIDE},
    "tall": {"height_in": 84.0, "front": "doors", "top_on": False},
    "appliance": {"height_in": 36.0, "front": "doors", "top_on": False},
    "island": {"height_in": BASE_BOX_H, "front": "drawer_over_doors",
               "top_on": True},
    "light": {"height_in": 6.0, "top_on": False},
    "fixture": {"height_in": 30.0, "top_on": False},
    # a bathroom mirror / medicine cabinet, hung over a vanity
    "mirror": {"height_in": 36.0, "depth_in": 4.5, "top_on": False,
               "floor_to_bottom_in": 40.0},
    # 0368
    "kitchen_desk": {"height_in": DESK_BOX_H, "front": "drawers", "top_on": True,
                     "toe_kick_h_in": 0.0, "toe_kick_d_in": 0.0},
    "corner_wall": {"height_in": 30.0, "depth_in": 12.0, "front": "doors",
                    "top_on": False, "floor_to_bottom_in": WALL_UNDERSIDE},
    "suspended": {"height_in": 24.0, "depth_in": 15.0, "front": "doors",
                  "top_on": False, "drop_in": 0.0},
}

STATE_DEFAULTS = {
    "width_in": 24.0, "depth_in": 24.0, "height_in": BASE_BOX_H,
    "toe_kick_h_in": KICK_H, "toe_kick_d_in": KICK_D,
    "front": "drawer_over_doors", "doors": "auto", "drawers": 3,
    "hinge": "left", "door_style": ROOM, "overlay": "full", "pulls": "bar",
    "finish": ROOM, "hardware": ROOM,
    "top_on": True, "top_thickness_in": TOP_T, "top_overhang_in": 1.0,
    "top_material": ROOM, "backsplash_in": 0.0,
    "floor_to_bottom_in": WALL_UNDERSIDE,
    "sink": "none", "sink_material": "metal", "sink_side": "center",
    "corner_type": "diagonal", "hand": "left",
    # 0368: a tall unit's footing; a corner wall cabinet's second wing; a
    # ceiling cabinet's door sides and the light under it
    "stands": "floor", "wing_in": CORNER_LEG, "door_sides": "both",
    "under_light": True,
    "appliance": "generic", "finish_mode": "standard", "sheen": "gloss",
    "colour": "white", "wall_mounted": False,
    # island
    "slot_1": "none", "slot_2": "none", "slot_3": "none", "slot_4": "none",
    "slot_5": "none", "slot_6": "none", "seats": 0,
    # light -- `on` is the master switch EVERY light-bearing fixture honours
    # (a flush light, a lamp, a lit mirror, an under-cabinet strip, a fan kit):
    # off keeps the fixture but emits no light and stops the lens glow. It is
    # separate from `lumens` (which survives a switch-off) and from the per-kind
    # feature controls (`light_style`, `light`, `lit`).
    "on": True,
    "fixture": "flush", "light_colour": "soft_white", "lumens": 800.0,
    "size_in": 12.0, "drop_in": 30.0, "beam": "wide",
    # fixture
    "model": "toilet", "shelves": 4, "books": True, "surround": "stone",
    "lit": True, "bar": "horizontal", "length_in": 24.0,
    "computer": "desktop", "pedestal": "right", "arms": True,
    "bed": True,
    # 0376
    "tub_style": "alcove", "enclosure": "none", "shower": "none",
    # 0435: the parametric shower enclosure
    "walls": "alcove", "head": "wall", "door": "pivot", "bench": False,
    # 0436: the wet room -- one fixed wall (plumbing + shower head + blue dot)
    # and three tuneable walls; each wall tile / glass / fiberglass panel.
    "fixed_side": "back",
    "type_front": "glass", "type_back": "tile", "type_left": "tile",
    "type_right": "tile", "door_side": "front", "door_type": "slider",
    "door_offset_in": 30.0, "door_width_in": 30.0,
    # a partial-height TILED half wall (knee wall) on the door wall, of a chosen
    # width and height at a standard plumbing thickness (Patrick, 2026-12-13)
    "half_wall": False, "half_wall_width_in": 36.0, "half_wall_height_in": 36.0,
    "half_wall_offset_in": 0.0,
    # the shower trim: a wall head, a rain head and a hand rinse, each
    # independently on/off with its own offset (along the fixed wall) and
    # height (from the floor); the controls ride any non-glass wall.
    "head_wall": True, "wall_offset_in": 18.0, "wall_height_in": 80.0,
    "head_rain": False, "rain_offset_in": 24.0, "rain_height_in": 86.0,
    "head_rinse": False, "rinse_offset_in": 30.0, "rinse_height_in": 48.0,
    # 0442: the control defaults OFF to one side and lower so it never lands on
    # top of the hand rinse (both used to default to offset 30 / height 48).
    "control_side": "back", "control_offset_in": 12.0, "control_height_in": 44.0,
    # 0441: the shower-trim finish (chrome / gold / brushed_nickel / black_matte),
    # and the floor drain -- a round POINT drain at centre, or a linear STRIP
    # along the fixed wall of an adjustable length, shiftable along it by an offset.
    "fixture_finish": "brushed_nickel",
    "drain_type": "point", "drain_length_in": 36.0, "drain_offset_in": 0.0,
    # The wet room has NO built-in tub (removed 2026-12-13): it is shower-only,
    # and a tub is placed as a separate furnishing. `tub_style` (above, line ~565)
    # stays -- it belongs to the standalone bathtub fixture.
    "art": "abstract", "vase_fill": "branches",
    "species": "fig",            # 0398 §3.6 plant_floor; unions w/ tree species
    "trio_order": "ascending", "trio_shape": "row", "gap_in": 3.0,
    # mirror / wall unit
    "has_cabinet": True, "light_style": "bar",
    # 0397 §2 / 0398 §3.5: pergola
    "rafter_spacing_in": 16.0, "lattice": "none", "attached": False,
    # 0397 §2.1: gas grill
    "burners": 4, "grill_shelves": "both", "side_burner": False,
    "grill_base": "cart", "grill_finish": "stainless", "lid": "closed",
    # 0397 §2.2: ceiling fan
    "span_in": 52.0, "blades": 5, "downrod_in": 0.0, "light": "kit",
    "fan_finish": "white", "blade_finish": "same",
    # 0398 §3: landscape (species shares the default at 0398 §3.6's `"species"`
    # above -- the enum unions plant + tree species)
    "canopy_in": 168.0, "shrub_form": "rounded",
    "firepit_shape": "round", "fuel": "wood",
}
FRONTS = ("doors", "drawer_over_doors", "drawers", "false_front")
_ENUMS = {
    "front": FRONTS, "doors": ("auto", "1", "2", "3", "4"),
    "hinge": ("left", "right"),
    "stands": ("floor", "counter"), "door_sides": ("both", "one"),
    "door_style": (ROOM,) + tuple(k for k, _l in DOOR_STYLES),
    "overlay": ("full", "partial"), "pulls": ("bar", "knob", "none"),
    "finish": (ROOM,) + tuple(k for k, _l, _m in FINISHES),
    "hardware": (ROOM,) + tuple(k for k, _l, _m in HARDWARE),
    "top_material": (ROOM,) + tuple(k for k, _l, _m in COUNTERTOPS),
    "sink": ("none", "single", "double"),
    "sink_material": ("metal", "porcelain"),
    "sink_side": ("left", "center", "right"),
    "corner_type": ("diagonal", "l_shape", "blind"), "hand": ("left", "right"),
    "finish_mode": ("standard", "match", "custom"),
    "sheen": tuple(k for k, _l in SHEENS),
    "colour": tuple(k for k, _l, _h in COLOURS),
    "fixture": tuple(k for k, _l in FIXTURES),
    "light_colour": tuple(k for k, _l, _h in LIGHT_COLOURS),
    "beam": ("wide", "spot"),
    "model": FIXTURE_MODELS, "bar": ("horizontal", "vertical"),
    "computer": tuple(k for k, _l in COMPUTERS),
    "pedestal": tuple(k for k, _l in PEDESTALS),
    "surround": tuple(k for k, _l, _m in SURROUNDS),
    "light_style": ("none", "bar", "sconces", "backlit"),
    "tub_style": tuple(k for k, _l in TUB_STYLES),
    "enclosure": tuple(k for k, _l in ENCLOSURES),
    "shower": tuple(k for k, _l in SHOWERS),
    "walls": tuple(k for k, _l in SHOWER_WALLS),
    "head": tuple(k for k, _l in SHOWER_HEADS),
    "door": tuple(k for k, _l in SHOWER_DOORS),
    "fixed_side": WETROOM_SIDES,
    "type_front": tuple(k for k, _l in WALL_TYPES),
    "type_back": tuple(k for k, _l in WALL_TYPES),
    "type_left": tuple(k for k, _l in WALL_TYPES),
    "type_right": tuple(k for k, _l in WALL_TYPES),
    "door_side": WETROOM_SIDES,
    "door_type": tuple(k for k, _l in DOOR_TYPES),
    "control_side": WETROOM_SIDES,
    "fixture_finish": tuple(k for k, _l, _m in FIXTURE_FINISHES),
    "drain_type": ("point", "strip"),
    "art": tuple(k for k, _l in ART_STYLES),
    "vase_fill": tuple(k for k, _l in VASE_FILLS),
    # 0398 §3.6 plants + §3 landscape tree: one `species` enum, the union
    "species": tuple(k for k, _l in PLANT_SPECIES) + ("broadleaf", "conifer"),
    "trio_order": tuple(k for k, _l in TRIO_ORDERS),
    "trio_shape": tuple(k for k, _l in TRIO_SHAPES),
    "lattice": ("none", "back", "back_and_sides"),
    "grill_shelves": ("none", "left", "right", "both"),
    "grill_base": ("cart", "built_in"), "grill_finish": ("stainless", "black"),
    "lid": ("closed", "open"),
    "light": ("none", "kit"),
    "fan_finish": ("white", "black", "nickel", "bronze"),
    "blade_finish": ("same", "wood"),
    "shrub_form": ("rounded", "upright"),
    "firepit_shape": ("round", "square"), "fuel": ("wood", "gas"),
}
_ENUMS.update({key: tuple(row[0] for row in ISLAND_SLOTS)
               for key in ISLAND_SLOT_KEYS})
_NUMBERS = ("width_in", "depth_in", "height_in", "toe_kick_h_in",
            "toe_kick_d_in", "top_thickness_in", "top_overhang_in",
            "backsplash_in", "floor_to_bottom_in", "lumens", "size_in",
            "drop_in", "length_in", "wing_in", "gap_in", "rafter_spacing_in",
            "span_in", "downrod_in", "canopy_in")


@dataclass(frozen=True)
class Part:
    name: str
    role: str
    quad: tuple          # four (x, f) plan corners
    z0: float
    z1: float


@dataclass(frozen=True)
class Mesh:
    """0398 §2 (stage 1): a furnishing part given by its own VERTICES and
    triangle FACES in the fixture frame (x across, f out from the back, z up) --
    a solid that can TAPER, LEAN or BLOB, where a `Part` can only be a plan ring
    extruded straight up. Built by `frustum`, `rod` and `clump` below.

    A Mesh is a drop-in for a Part everywhere extent is read: `quad` is its
    bounding box's four plan corners, `z0`/`z1` its vertical bounds. So the
    elevation view (`cabinet_view`), the catalog-size census and the test
    extent helpers treat a Mesh as its box, unchanged; only
    `fp3d.build_cabinet` reads `verts`/`faces` for the true solid. No kind emits
    a Mesh yet (stage 1 is invisible); the kinds that do arrive in stage 2."""
    name: str
    role: str
    verts: tuple         # ((x, f, z), ...)
    faces: tuple         # ((i, j, k), ...) outward-wound triangles

    @property
    def quad(self):
        xs = [v[0] for v in self.verts]
        fs = [v[1] for v in self.verts]
        return ((min(xs), min(fs)), (max(xs), min(fs)),
                (max(xs), max(fs)), (min(xs), max(fs)))

    @property
    def z0(self):
        return min(v[2] for v in self.verts)

    @property
    def z1(self):
        return max(v[2] for v in self.verts)

    def tri_count(self):
        return len(self.faces)


# -- the three shapes stage 1 provides, all returning a Mesh -----------------
def _vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vcross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _vnorm(a):
    m = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) or 1.0
    return (a[0] / m, a[1] / m, a[2] / m)


def frustum(name, role, ring_lo, z_lo, ring_hi, z_hi):
    """A solid between two CONVEX rings of the same vertex count -- a straight
    prism when the rings match, a taper (a tree trunk, a pot, a flame) when the
    top ring is smaller or offset. `ring_lo`/`ring_hi` are lists of (x, f);
    `z_lo`/`z_hi` the two heights. Sides plus a fan cap at each end."""
    n = len(ring_lo)
    if len(ring_hi) != n or n < 3:
        raise ValueError("frustum needs two rings of the same count, >= 3")
    verts = [(x, f, z_lo) for x, f in ring_lo] + [(x, f, z_hi) for x, f in ring_hi]
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n))
        faces.append((i, j + n, i + n))
    for i in range(1, n - 1):            # caps: bottom faces down, top faces up
        faces.append((0, i + 1, i))
        faces.append((n, n + i, n + i + 1))
    return Mesh(name, role, tuple(verts), tuple(faces))


def rod(name, role, p0, p1, radius, sides=8):
    """A cylinder of `radius` between two points `p0`, `p1` (each (x, f, z)); it
    may LEAN -- a crossing tree limb, a downrod. A ring of `sides` is built
    perpendicular to the axis at each end, with a fan cap at each."""
    axis = _vnorm(_vsub(p1, p0))
    ref = (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0)
    u = _vnorm(_vcross(axis, ref))
    v = _vcross(axis, u)
    verts = []
    for p in (p0, p1):
        for s in range(sides):
            th = 2.0 * math.pi * s / sides
            c, sn = math.cos(th), math.sin(th)
            verts.append(tuple(p[k] + radius * (c * u[k] + sn * v[k])
                               for k in range(3)))
    faces = []
    for s in range(sides):
        t = (s + 1) % sides
        faces.append((s, t, t + sides))
        faces.append((s, t + sides, s + sides))
    for s in range(1, sides - 1):
        faces.append((0, s, s + 1))
        faces.append((sides, sides + s + 1, sides + s))
    return Mesh(name, role, tuple(verts), tuple(faces))


# a unit icosahedron (12 verts, 20 faces, outward-wound): the clump's base blob
def _icosahedron():
    t = (1.0 + math.sqrt(5.0)) / 2.0
    raw = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
           (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
           (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    m = math.sqrt(1.0 + t * t)
    verts = tuple((x / m, y / m, z / m) for x, y, z in raw)
    faces = ((0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
             (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
             (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1))
    return verts, faces


_ICOSA = _icosahedron()


def clump(name, role, center, size, seed, rough=0.22):
    """A closed faceted BLOB at `center` (x, f, z) -- a leaf cluster, a shrub
    mass, a flame. `size` is the diameter, or an (x, f, z) triple to SQUASH it
    per axis. Each vertex is jittered radially by a PRNG seeded from `seed`, so
    the SAME state gives the SAME mesh byte for byte (0398 §2.2). 20 facets."""
    rng = random.Random(seed)
    sx, sy, sz = (size, size, size) if not isinstance(size, (tuple, list)) else size
    base, faces = _ICOSA
    verts = []
    for x, y, z in base:
        j = 1.0 + rough * (rng.random() * 2.0 - 1.0)
        verts.append((center[0] + x * sx * 0.5 * j,
                      center[1] + y * sy * 0.5 * j,
                      center[2] + z * sz * 0.5 * j))
    return Mesh(name, role, tuple(verts), faces)


def is_cabinet_kind(kind):
    return kind in PRESETS


def preset_for(kind):
    return dict(PRESETS.get(kind) or {})


def normalize_state(state, preset=None):
    """A complete, type-clean parameter set: the stored `state` over the
    kind's `preset` over the type's defaults. A nonsense enum falls back and
    a number that will not parse takes its default; unknown keys are carried
    through, so a newer file's extra parameters survive an older build."""
    preset = dict(preset or {})
    src = dict(state or {})
    kind_type = preset.get("type", src.get("type", "base"))
    if kind_type not in TYPES:
        kind_type = "base"
    base = dict(STATE_DEFAULTS)
    base.update(_TYPE_DEFAULTS[kind_type])
    base.update(preset)
    out = dict(src)
    for key, default in base.items():
        value = src.get(key, default)
        if key in _NUMBERS:
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(default)
            if not math.isfinite(value):
                value = float(default)
        elif key in _ENUMS:
            value = str(value)
            if value not in _ENUMS[key]:
                value = str(default)
        elif key in ("top_on", "wall_mounted", "books", "lit", "arms", "bed",
                     "has_cabinet", "under_light", "attached", "side_burner",
                     "on"):
            value = bool(value)
        elif key == "burners":
            try:
                value = min(max(int(round(float(value))), 2), 6)
            except (TypeError, ValueError):
                value = int(default)
        elif key == "blades":
            try:
                value = min(max(int(round(float(value))), 3), 5)
            except (TypeError, ValueError):
                value = int(default)
        elif key == "shelves":
            try:
                value = min(max(int(value), 0), 10)
            except (TypeError, ValueError):
                value = int(default)
        elif key == "seats":
            try:
                value = min(max(int(value), 0), 8)
            except (TypeError, ValueError):
                value = int(default)
        elif key == "drawers":
            try:
                value = min(max(int(value), 2), 5)
            except (TypeError, ValueError):
                value = int(default)
        out[key] = value
    out["type"] = kind_type              # the kind decides, never the file
    for fixed in ("appliance", "wall_mounted", "model"):
        if fixed in preset:
            out[fixed] = preset[fixed]
    if kind_type == "fixture":
        model = out["model"]
        if model in ("toilet", "office_chair"):   # one size
            for key in ("width_in", "depth_in", "height_in"):
                out[key] = float(preset.get(key, out[key]))
        elif model == "pedal_bin":                # round, plus the pedal
            out["depth_in"] = out["width_in"] + 3.0
        elif model == "office_set":               # a desk, and room for the chair
            out["width_in"] = max(out["width_in"], CHAIR + 12.0)
            out["depth_in"] = SET_DESK_D + 12.0
        elif model == "corner_desk":              # room for a board and a leg
            out["wing_in"] = min(max(out["wing_in"], 18.0), 36.0)
            out["width_in"] = max(out["width_in"], out["wing_in"] + 18.0)
            out["depth_in"] = max(out["depth_in"], out["wing_in"] + 18.0)
        elif model == "umbrella_table":           # the table decides the square
            out["size_in"] = min(max(out["size_in"], 30.0), 72.0)
            out["width_in"] = out["depth_in"] = umbrella_side(out)
        elif model == "wall_tv":                  # the diagonal decides the set
            out["size_in"] = min(max(out["size_in"], 19.0), 110.0)
            out["width_in"], out["height_in"] = tv_size(out["size_in"])
            out["depth_in"] = float(preset.get("depth_in", 4.0))
        elif model in ("wicker_table", "plant_floor", "plant_small",
                       "table_arrangement", "floor_vase"):          # round
            out["depth_in"] = out["width_in"]
        elif model == "wicker_seat":
            out["seats"] = min(max(out["seats"], 1), 3)
        elif model == "picture_trio":             # room for three frames
            out["gap_in"] = min(max(out["gap_in"], 0.0), 12.0)
            out["width_in"] = max(out["width_in"], 2.0 * out["gap_in"] + 18.0)
        elif model == "bathtub" and out["tub_style"] == "walk_in":
            out["height_in"] = max(out["height_in"], WALK_IN_H)
            out["width_in"] = max(out["width_in"], 30.0)
        elif model == "bathtub" and out["tub_style"] == "soaker":
            out["height_in"] = max(out["height_in"], SOAKER_H)
        elif model == "shower":                   # a stall people can stand and turn in
            out["width_in"] = min(max(out["width_in"], 30.0), 72.0)
            out["depth_in"] = min(max(out["depth_in"], 30.0), 72.0)
            out["height_in"] = min(max(out["height_in"], 72.0), 96.0)
        elif model == "wet_room":                 # a room-sized wet zone
            out["width_in"] = min(max(out["width_in"], 48.0), 180.0)
            out["depth_in"] = min(max(out["depth_in"], 48.0), 180.0)
            out["height_in"] = min(max(out["height_in"], 78.0), 120.0)
            out["door_width_in"] = min(max(out["door_width_in"], 24.0), 48.0)
            # no built-in tub: the wet room is shower-only (Patrick, 2026-12-13)
            out["half_wall"] = bool(out.get("half_wall", False))
            out["half_wall_width_in"] = min(max(out["half_wall_width_in"], 6.0),
                                            out["width_in"])
            out["half_wall_height_in"] = min(max(out["half_wall_height_in"], 12.0),
                                             out["height_in"])
            out["half_wall_offset_in"] = max(out["half_wall_offset_in"], 0.0)
            # a strip drain runs along the fixed wall; its length fits the wall
            fixed_len = out["width_in"] if out["fixed_side"] in ("front", "back") \
                else out["depth_in"]
            out["drain_length_in"] = min(max(out["drain_length_in"], 6.0),
                                         fixed_len)
            # the strip's offset cannot push it off the ends of that wall
            room = (fixed_len - out["drain_length_in"]) / 2.0
            out["drain_offset_in"] = min(max(out["drain_offset_in"], -room), room)
            for k in ("door_offset_in", "wall_offset_in", "rain_offset_in",
                      "rinse_offset_in", "control_offset_in"):
                out[k] = max(out[k], 0.0)
            # each trim piece hangs somewhere between the floor and the ceiling
            for k in ("wall_height_in", "rain_height_in", "rinse_height_in",
                      "control_height_in"):
                out[k] = min(max(out[k], 6.0), out["height_in"])
            # the door opens in one of the THREE tuneable walls, never the fixed
            # (plumbing) wall
            fixed = out["fixed_side"]
            if out["door_side"] == fixed:
                out["door_side"] = next(s for s in WETROOM_SIDES if s != fixed)
            # the control valve slides along any wall that is NOT glass
            if out["type_" + out["control_side"]] == "glass":
                non_glass = [s for s in WETROOM_SIDES
                             if out["type_" + s] != "glass"]
                out["control_side"] = non_glass[0] if non_glass else fixed
            # every position and size is WHOLE inches (Patrick, 2026-12-13: the
            # position settings carry nothing after the decimal point)
            for k in ("width_in", "depth_in", "height_in", "door_offset_in",
                      "door_width_in", "wall_offset_in", "wall_height_in",
                      "rain_offset_in", "rain_height_in", "rinse_offset_in",
                      "rinse_height_in", "control_offset_in", "control_height_in",
                      "half_wall_width_in", "half_wall_height_in",
                      "half_wall_offset_in", "drain_length_in",
                      "drain_offset_in"):
                out[k] = float(round(out[k]))
        elif model == "gas_grill":
            built_in = out["grill_base"] == "built_in"
            if built_in:                           # a drop-in loses cart + shelves
                out["grill_shelves"] = "none"
            if out["grill_shelves"] == "none":     # a side burner needs a shelf
                out["side_burner"] = False
            cook = out["burners"] * 9.0            # ~36 in across for 4 burners
            firebox = cook + 7.0
            shelf = 0.0 if out["grill_shelves"] == "none" else 13.0
            left = shelf if out["grill_shelves"] in ("left", "both") else 0.0
            right = shelf if out["grill_shelves"] in ("right", "both") else 0.0
            out["width_in"] = firebox + left + right
            out["depth_in"] = 25.0
            out["height_in"] = 47.0                # the lid top, closed
        elif model == "ceiling_fan":
            out["span_in"] = min(max(out["span_in"], 36.0), 72.0)
            out["downrod_in"] = min(max(out["downrod_in"], 0.0), 36.0)
            out["width_in"] = out["depth_in"] = out["span_in"]
            out["height_in"] = 14.0
        elif model == "tree":
            out["height_in"] = min(max(out["height_in"], 96.0), 480.0)
            out["canopy_in"] = min(max(out["canopy_in"], 48.0), 360.0)
            out["width_in"] = out["depth_in"] = out["canopy_in"]   # footprint = canopy
        elif model == "shrub":
            out["width_in"] = min(max(out["width_in"], 18.0), 96.0)
            out["height_in"] = min(max(out["height_in"], 18.0), 96.0)
            out["depth_in"] = out["width_in"]                      # round footprint
        elif model == "firepit":
            out["width_in"] = min(max(out["width_in"], 30.0), 60.0)
            out["height_in"] = min(max(out["height_in"], 10.0), 20.0)
            out["depth_in"] = out["width_in"]
        elif model == "pergola":
            out["width_in"] = min(max(out["width_in"], 72.0), 288.0)
            out["depth_in"] = min(max(out["depth_in"], 72.0), 240.0)
            out["height_in"] = min(max(out["height_in"], 84.0), 120.0)
            out["rafter_spacing_in"] = min(max(out["rafter_spacing_in"], 12.0), 24.0)
        elif model == "grab_bar":
            length = min(max(out["length_in"], 9.0), 60.0)
            out["length_in"] = length
            out["depth_in"] = BAR_CLEAR + BAR_DIAMETER + 0.75
            if out["bar"] == "vertical":
                out["width_in"], out["height_in"] = 3.0, length
            else:
                out["width_in"], out["height_in"] = length, 3.0
        if out["colour"] not in FIXTURE_COLOURS and model in ("toilet", "bathtub"):
            out["colour"] = "white"
    if out.get("appliance") in ("washer", "dryer"):
        out["finish_mode"], out["sheen"] = "custom", "gloss"
        if out["colour"] not in LAUNDRY_COLOURS:
            out["colour"] = "white"
    if kind_type == "kitchen_desk":               # always a top, one drawer
        out["top_on"], out["front"] = True, "drawers"
        out["toe_kick_h_in"] = out["toe_kick_d_in"] = 0.0
    if kind_type == "corner_wall":
        if out["corner_type"] == "blind":         # a base cabinet's, not a wall's
            out["corner_type"] = "diagonal"
        out["depth_in"] = max(out["depth_in"], 6.0)
        reach = out["depth_in"] + 6.0             # room for a door past the corner
        out["width_in"] = max(out["width_in"], reach)
        out["wing_in"] = max(out["wing_in"], reach)
        out["top_on"] = False
    if kind_type == "suspended":
        out["depth_in"] = max(out["depth_in"], 9.0)
        out["drop_in"] = min(max(out["drop_in"], 0.0), 48.0)
        out["lumens"] = min(max(out["lumens"], 0.0), 20000.0)
        out["top_on"] = False
    if kind_type == "island":
        out["width_in"] = island_width(out)       # the slots ARE the length
        out["depth_in"] = max(out["depth_in"],
                              ISLAND_CABINET_D + ISLAND_FRONT_SETBACK + 1.0)
    if kind_type == "mirror":
        # a medicine cabinet stands proud of the wall; a plain mirror is thin.
        # the depth is the KIND's, never the file's, so the symbol and the 3D
        # agree with what `has_cabinet` says.
        out["depth_in"] = 4.5 if out["has_cabinet"] else 1.5
        out["top_on"] = False
        out["lumens"] = min(max(out["lumens"], 0.0), 20000.0)
    if kind_type == "light":
        out["size_in"] = min(max(out["size_in"], 2.0), 120.0)
        out["lumens"] = min(max(out["lumens"], 0.0), 20000.0)
        long_side = out["size_in"]
        if out["fixture"] == "linear":
            out["width_in"], out["depth_in"] = long_side, min(6.0, long_side)
        elif out["fixture"] == "sconce":
            out["width_in"], out["depth_in"] = long_side, 5.0
        else:
            out["width_in"] = out["depth_in"] = long_side
    return out


def island_slots(st):
    """[(code, width, type, overrides)] for the island's FILLED slots, in order."""
    table = {row[0]: row for row in ISLAND_SLOTS}
    out = []
    for key in ISLAND_SLOT_KEYS:
        code, _label, width, kind, over = table.get(st.get(key), table["none"])
        if kind is not None:
            out.append((code, width, kind, over))
    return out


def island_width(st):
    """An island is as long as what stands under it; an empty one is 48 in."""
    total = sum(width for _c, width, _k, _o in island_slots(st))
    return total if total > 0 else 48.0


def is_mounted(st):
    """True for anything hung on a wall at `floor_to_bottom_in` -- or, a
    `suspended` cabinet, from the ceiling: nothing of it stands on the floor."""
    return (st["type"] in ("wall", "mirror", "corner_wall", "suspended")
            or bool(st.get("wall_mounted"))
            or (st.get("type") == "fixture"            # 0397 §2.2: hangs from the ceiling
                and st.get("model") == "ceiling_fan"))


def footprint(st):
    """(width, depth) of the plan footprint these parameters occupy."""
    w = max(st["width_in"], 1.0)
    if st["type"] == "corner_base" and st["corner_type"] != "blind":
        return w, w
    if st["type"] == "corner_wall":               # one wing by the other
        return w, max(st["wing_in"], 1.0)
    return w, max(st["depth_in"], 1.0)


def overall_height(st, ceiling_in=96.0):
    """Floor to the highest point, countertop and backsplash included. A
    `suspended` cabinet's is its room's ceiling less its drop."""
    top = st["height_in"]
    if st["type"] == "suspended":
        return float(ceiling_in) - max(st["drop_in"], 0.0)
    if is_mounted(st):
        return st["floor_to_bottom_in"] + top
    if st["top_on"]:
        top += st["top_thickness_in"] + max(st["backsplash_in"], 0.0)
    return top


# --------------------------------------------------------------------------
# materials
# --------------------------------------------------------------------------
def _lookup(table, key, default_key):
    by = {k: m for k, _label, m in table}
    return by.get(key) or by[default_key]


def effective_style(room_style=None):
    """The room's style over the defaults; unknown values fall back."""
    out = dict(DEFAULT_STYLE)
    for key in STYLE_KEYS:
        value = (room_style or {}).get(key)
        if isinstance(value, str) and value:
            out[key] = value
    return out


def door_style_of(st, room_style=None):
    if st["door_style"] != ROOM:
        return st["door_style"]
    wanted = effective_style(room_style)["door_style"]
    return wanted if wanted in {k for k, _l in DOOR_STYLES} else "shaker"


def resolve_materials(st, room_style=None):
    """{role: material name}. Own choice, else the room's style, else the
    default -- for every role a part can carry."""
    style = effective_style(room_style)
    finish = st["finish"] if st["finish"] != ROOM else style["cabinet_finish"]
    top = st["top_material"] if st["top_material"] != ROOM else style["countertop"]
    hardware = st["hardware"] if st["hardware"] != ROOM else style["hardware"]
    cabinet = _lookup(FINISHES, finish, DEFAULT_STYLE["cabinet_finish"])
    counter = _lookup(COUNTERTOPS, top, DEFAULT_STYLE["countertop"])
    splash = style["backsplash"]
    backsplash = (counter if splash in ("countertop", "", None)
                  else _lookup(COUNTERTOPS, splash, top if top in
                               {k for k, _l, _m in COUNTERTOPS}
                               else DEFAULT_STYLE["countertop"]))
    if st["finish_mode"] == "match":
        appliance = cabinet
    elif st["finish_mode"] == "custom":
        hexes = {k: h for k, _l, h in COLOURS}
        appliance = f"sheen_{st['sheen']}{hexes.get(st['colour'], '#f2f2ee')}"
    else:
        appliance = "metal"
    on = bool(st.get("on", True))      # the master switch (see STATE_DEFAULTS)
    glow = {k: h for k, _l, h in LIGHT_COLOURS}.get(st["light_colour"], "#ffe4bf")
    china = "sheen_gloss" + {k: h for k, _l, h in COLOURS}.get(
        st["colour"], "#f2f2ee")
    grill = "metal" if st.get("grill_finish", "stainless") == "stainless" \
        else "sheen_matte#20242b"
    fan = {"white": "sheen_gloss#f5f5f0", "black": "sheen_matte#20242b",
           "nickel": "metal", "bronze": "sheen_matte#6b5842"}.get(
               st.get("fan_finish", "white"), "metal")
    blade = fan if st.get("blade_finish", "same") == "same" else cabinet
    return {"porcelain": china, "grill": grill, "fan": fan, "blade": blade,
            "upholstery": "sheen_matte" + china[len(
                "sheen_gloss"):],
            "screen": "screen_glass", "device": "metal",
            "surround": _lookup(SURROUNDS, st.get("surround"), "stone"),
            "panel": "sheen_matte#ecebe5",        # 0436: a fiberglass wall panel
            "hearth": "fp_hearth", "firebox": "fp_firebox", "log": "fp_log",
            "flame": ("light_emit#ff7a1a" if on else "fp_firebox"),
            "burner": "metal",
            "book_1": "book_1", "book_2": "book_2", "book_3": "book_3",
            "book_4": "book_4", "book_5": "book_5",
            "cabinet": cabinet, "countertop": counter, "backsplash": backsplash,
            "hardware": _lookup(HARDWARE, hardware, DEFAULT_STYLE["hardware"]),
            # 0441: the shower trim / valve follows the chosen fixture finish
            # (chrome / gold / brushed nickel / black matte), each tuned to read
            # in this no-probe renderer. (0439 used a mirror chrome that went
            # near-black; 0440 pinned satin brass; 0441 makes it selectable.)
            "chrome": _lookup(FIXTURE_FINISHES,
                              st.get("fixture_finish", "brushed_nickel"),
                              "brushed_nickel"),
            "kick": "cabinet_kick", "glass": "cabinet_glass",
            "mirror": "mirror_glass",
            "sink": st["sink_material"], "appliance": appliance,
            "appliance_dark": "auto_trim", "stool": "stool_seat",
            "fixture": "light_fixture",
            # off -> a pale unlit diffuser, not a glowing lens
            "lens": (f"light_emit{glow}" if on else "sheen_matte#d8d8d2"),
            # 0376: roles that ARE their material
            **{name: name for name in (
                "wicker", "wicker_dark", "wicker_light", "foliage", "foliage_dark",
                "terracotta", "soil", "curtain", "fp_log", "art_cream", "art_blue",
                "art_sky", "art_ochre", "art_red", "art_green", "art_charcoal",
                # 0397 §2.1: a grill's grates, knobs, wheels and legs
                "metal",
                # 0398 §3: the landscape palette
                "leaf_light", "leaf_warm", "conifer", "conifer_dark", "bark",
                "stone_1", "stone_2", "ash")}}


# --------------------------------------------------------------------------
# parts
# --------------------------------------------------------------------------
def _rect(x0, x1, f0, f1):
    return ((x0, f0), (x1, f0), (x1, f1), (x0, f1))


def _add(parts, name, role, x0, x1, f0, f1, z0, z1):
    if x1 - x0 > 1e-6 and f1 - f0 > 1e-6 and z1 - z0 > 1e-6:
        parts.append(Part(name, role, _rect(x0, x1, f0, f1), z0, z1))


def _ring(parts, name, role, ring, z0, z1):
    """A part over any CONVEX plan ring (the viewer builds 4 corners as a
    box and more as a prism)."""
    if len(ring) >= 3 and z1 - z0 > 1e-6:
        parts.append(Part(name, role, tuple(ring), z0, z1))


def _oval(parts, name, role, cx, cf, rx, rf, z0, z1, n=16):
    """An elliptical part, as an n-gon."""
    ring = [(cx + rx * math.cos(2.0 * math.pi * i / n),
             cf + rf * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
    _ring(parts, name, role, ring, z0, z1)


def _leaf(parts, name, x0, x1, z0, z1, face, style, role="cabinet"):
    """One door or drawer front on a face at depth `face`, `DOOR_T` thick.
    A five-piece style is a recessed panel inside two stiles and two rails;
    too narrow or too short for that, it is a slab."""
    back = face - DOOR_T
    five = (style in ("shaker", "raised", "glass")
            and x1 - x0 > 2 * STILE_W + 1.5 and z1 - z0 > 2 * STILE_W + 1.5)
    if not five:
        _add(parts, name, role, x0, x1, back, face, z0, z1)
        return
    _add(parts, f"{name}-stile-l", role, x0, x0 + STILE_W, back, face, z0, z1)
    _add(parts, f"{name}-stile-r", role, x1 - STILE_W, x1, back, face, z0, z1)
    _add(parts, f"{name}-rail-b", role, x0 + STILE_W, x1 - STILE_W, back, face,
         z0, z0 + STILE_W)
    _add(parts, f"{name}-rail-t", role, x0 + STILE_W, x1 - STILE_W, back, face,
         z1 - STILE_W, z1)
    px0, px1 = x0 + STILE_W, x1 - STILE_W
    pz0, pz1 = z0 + STILE_W, z1 - STILE_W
    if style == "glass":
        _add(parts, f"{name}-pane", "glass", px0, px1, back + 0.2, face - 0.4,
             pz0, pz1)
    else:
        _add(parts, f"{name}-panel", role, px0, px1, back, face - 0.3, pz0, pz1)
        if style == "raised":
            _add(parts, f"{name}-field", role, px0 + 1.0, px1 - 1.0, back,
                 face - 0.08, pz0 + 1.0, pz1 - 1.0)


def _pull(parts, name, kind, cx, cz, face, vertical):
    if kind == "none":
        return
    if kind == "knob":
        _add(parts, name, "hardware", cx - 0.6, cx + 0.6, face, face + 1.1,
             cz - 0.6, cz + 0.6)
    elif vertical:
        _add(parts, name, "hardware", cx - 0.3, cx + 0.3, face, face + 1.2,
             cz - 2.5, cz + 2.5)
    else:
        _add(parts, name, "hardware", cx - 2.5, cx + 2.5, face, face + 1.2,
             cz - 0.3, cz + 0.3)


def door_count(st, width=None):
    width = st["width_in"] if width is None else width
    if st["doors"] in ("1", "2", "3", "4"):
        return int(st["doors"])
    return 1 if width <= 21.0 else 2


def _front(parts, st, style, x0, x1, z0, z1, face, pulls_low=False,
           tag="", front=None):
    """Doors and drawers over the face `x0..x1`, `z0..z1`, at depth `face`.
    Adjacent leaves and the edges are a reveal apart: an eighth for full
    overlay, an inch for partial -- where the box behind shows as a frame."""
    g = REVEAL[st["overlay"]]
    front = front or st["front"]
    n = door_count(st, x1 - x0)
    cols = [(x0 + g + i * (x1 - x0 - g) / n, x0 + (i + 1) * (x1 - x0 - g) / n)
            for i in range(n)]

    def doors(lo, hi):
        for i, (a, b) in enumerate(cols):
            _leaf(parts, f"{tag}door-{i + 1}", a, b, lo, hi, face, style)
            if n == 1:
                inner = b - 2.2 if st["hinge"] == "left" else a + 2.2
            else:                      # in pairs; an odd last door hinges left
                inner = b - 2.2 if i % 2 == 0 else a + 2.2
            cz = (lo + 5.0) if pulls_low else (hi - 5.0)
            cz = min(max(cz, lo + 3.0), hi - 3.0)
            _pull(parts, f"{tag}pull-{i + 1}", st["pulls"], inner, cz, face, True)

    lo, hi = z0 + g, z1 - g
    if hi - lo < 3.0:
        return
    if front == "drawers":
        rows = max(int(st["drawers"]), 2)
        top_h = min(DRAWER_H, (hi - lo) / rows)
        rest = (hi - lo - top_h) / (rows - 1)
        edges = [hi, hi - top_h] + [hi - top_h - rest * k for k in range(1, rows)]
        for r in range(rows):
            a, b = edges[r + 1] + (g if r < rows - 1 else 0.0), edges[r]
            _leaf(parts, f"{tag}drawer-{r + 1}", x0 + g, x1 - g, a, b, face, style)
            _pull(parts, f"{tag}drawer-pull-{r + 1}", st["pulls"],
                  (x0 + x1) / 2.0, (a + b) / 2.0, face, False)
    elif front in ("drawer_over_doors", "false_front") and hi - lo > DRAWER_H + 8.0:
        split = hi - DRAWER_H
        for i, (a, b) in enumerate(cols):
            name = "false-front" if front == "false_front" else "drawer"
            # a drawer front is a slab unless the door is: keep the style
            _leaf(parts, f"{tag}{name}-{i + 1}", a, b, split, hi, face,
                  "slab" if style == "glass" else style)
            if front == "drawer_over_doors":
                _pull(parts, f"{tag}drawer-pull-{i + 1}", st["pulls"],
                      (a + b) / 2.0, (split + hi) / 2.0, face, False)
        doors(lo, split - g)
    else:
        doors(lo, hi)


def _sink_layout(st, x0, x1, depth):
    """Where a sink's bowls sit, as `([(a, f0, b, f1), ...], faucet_cx)` in the
    cabinet frame -- the ONE placement the 3D parts (`_sink`) and the plan
    symbol (`sink_base_plan`) both read, so a sink drawn on the plan can never
    disagree with the one built in 3D on its side. `([], None)` for no sink."""
    bowls = {"none": 0, "single": 1, "double": 2}[st["sink"]]
    if not bowls:
        return [], None
    span = x1 - x0
    bw = min((span - 6.0 - (bowls - 1) * 1.5) / bowls, 30.0)
    bd = min(depth - 8.5, 18.0)
    if bw < 6.0 or bd < 6.0:
        return [], None
    f0 = min(4.5, depth - bd - 2.5)
    total = bowls * bw + (bowls - 1) * 1.5
    # A SINGLE bowl honours `sink_side`: it slides to the left or right of the
    # top, inset from the end, the faucet riding its new centre. A double bowl
    # stays centred -- "the side of the sink" only means something for one.
    side = st.get("sink_side", "center")
    if bowls == 1 and side in ("left", "right"):
        bw = min(bw, max(span - 14.0, 10.0))   # keep counter on the open side
        total = bw
        inset = 3.0
        left = x0 + inset if side == "left" else x1 - inset - total
        left = max(x0 + 1.0, min(left, x1 - total - 1.0))
    else:
        left = (x0 + x1) / 2.0 - total / 2.0
    rects = [(left + i * (bw + 1.5), f0, left + i * (bw + 1.5) + bw, f0 + bd)
             for i in range(bowls)]
    return rects, left + total / 2.0


def _sink(parts, st, x0, x1, depth, top):
    """Bowls let into the top (returned as the plan rectangles the top must
    leave open), each a floor and four walls, with a faucet behind."""
    rects, cx = _sink_layout(st, x0, x1, depth)
    if not rects:
        return []
    drop, wall = 7.0, 0.4
    f0 = rects[0][1]
    holes = []
    for i, (a, _f0, b, f1) in enumerate(rects):
        holes.append((a, b, f0, f1))
        _add(parts, f"bowl-{i + 1}-floor", "sink", a, b, f0, f1,
             top - drop, top - drop + wall)
        for tag, r in (("l", (a, a + wall, f0, f1)),
                       ("r", (b - wall, b, f0, f1)),
                       ("b", (a, b, f0, f0 + wall)),
                       ("f", (a, b, f1 - wall, f1))):
            _add(parts, f"bowl-{i + 1}-wall-{tag}", "sink", *r,
                 top - drop + wall, top - 0.05)
    _add(parts, "faucet-post", "hardware", cx - 0.7, cx + 0.7, f0 - 2.6, f0 - 1.2,
         top, top + 9.0)
    _add(parts, "faucet-spout", "hardware", cx - 0.5, cx + 0.5, f0 - 2.6, f0 + 5.0,
         top + 8.0, top + 9.0)
    return holes


def sink_base_plan(st):
    """The plan symbol for a sink base / vanity, from its parameters: the top
    outline, the bowl(s) WHERE THEY ACTUALLY SIT (so an offset single sink
    shows on its side), the faucet, and door dividers along the front. A list
    of drawing primitives in the cabinet frame (x across centred, f down from
    the back edge); `items._paint_plan_prims` renders them."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    prims = [("outline", x0 + 0.75, 0.75, x1 - 0.75, d - 0.75)]
    rects, cx = _sink_layout(st, x0, x1, d)
    for a, f0, b, f1 in rects:
        prims.append(("bowl", a, f0, b, f1))
    if cx is not None:
        prims.append(("dot", cx, max(rects[0][1] - 2.0, 1.2), 1.1))
    doors = max(2, len(rects) * 2)
    fw = (w - 1.5) / doors
    for i in range(1, doors):
        xx = x0 + 0.75 + fw * i
        prims.append(("line", xx, d - 8.0, xx, d - 0.75))
    for i in range(doors):
        prims.append(("dot", x0 + 0.75 + fw * (i + 0.5), d - 3.0, 0.7))
    return prims


def mirror_plan(st):
    """The plan symbol for a mirror / medicine cabinet: a box (solid for a
    storage cabinet, dashed for a plain overhead mirror), the mirror diagonal,
    and the lights drawn per `light_style` -- a bar of bulbs, a sconce each
    side, or a backlit inner border. Primitives in the cabinet frame."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    f1 = max(d - 0.3, 0.6)
    prims = [("outline" if st["has_cabinet"] else "dashed", x0 + 0.4, 0.3,
              x1 - 0.4, f1),
             ("line", x0 + 0.6, f1, x1 - 0.6, 0.4)]          # mirror diagonal
    style = st["light_style"]
    if style == "bar":
        prims.append(("line", x0 + 2.0, 0.5, x1 - 2.0, 0.5))
        n = max(2, round(w / 12))
        for k in range(n):
            prims.append(("bulb", x0 + w * (k + 0.5) / n, min(0.9, d * 0.5), 0.5))
    elif style == "sconces":
        for cx in (x0 + 0.5, x1 - 0.5):
            prims.append(("bulb", cx, d * 0.5, 0.7))
    elif style == "backlit":
        prims.append(("dashed", x0 + 1.0, 0.8, x1 - 1.0, max(d - 0.8, 1.0)))
    if st["has_cabinet"]:
        prims.append(("dot", x1 - 1.5, d * 0.5, 0.6))        # the door pull
    return prims


def _top(parts, st, x0, x1, depth, z, holes=(), front=None):
    """The countertop over `x0..x1`, front overhang included, left open over
    each bowl; and the backsplash against the wall."""
    t = st["top_thickness_in"]
    front = depth + st["top_overhang_in"] if front is None else front
    if not holes:
        _add(parts, "countertop", "countertop", x0, x1, 0.0, front, z, z + t)
    else:
        f0 = min(h[2] for h in holes)
        f1 = max(h[3] for h in holes)
        _add(parts, "countertop-back", "countertop", x0, x1, 0.0, f0, z, z + t)
        _add(parts, "countertop-front", "countertop", x0, x1, f1, front, z, z + t)
        edge = x0
        for i, (a, b, _f0, _f1) in enumerate(sorted(holes)):
            _add(parts, f"countertop-web-{i + 1}", "countertop", edge, a, f0, f1,
                 z, z + t)
            edge = b
        _add(parts, "countertop-web-end", "countertop", edge, x1, f0, f1, z, z + t)
    if st["backsplash_in"] > 0:
        _add(parts, "backsplash", "backsplash", x0, x1, 0.0, 0.75,
             z + t, z + t + st["backsplash_in"])


def _base_like(parts, st, style):
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    kick = min(max(st["toe_kick_h_in"], 0.0), h - 6.0)
    _add(parts, "toe-kick", "kick", x0, x1, 0.0, d - st["toe_kick_d_in"], 0.0, kick)
    _add(parts, "carcass", "cabinet", x0, x1, 0.0, d - DOOR_T, kick, h)
    _front(parts, st, style, x0, x1, kick, h, d)
    if st["top_on"]:
        holes = (_sink(parts, st, x0, x1, d, h + st["top_thickness_in"])
                 if st["type"] == "sink_base" else [])
        _top(parts, st, x0, x1, d, h, holes)


def _tall(parts, st, style):
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    if st["stands"] == "counter":
        # 0368: on a base unit's counter -- no toe kick, one run of doors from
        # the counter to the top, which is still `height_in` above the FLOOR
        z0 = min(COUNTER_H, h - 6.0)
        _add(parts, "carcass", "cabinet", x0, x1, 0.0, d - DOOR_T, z0, h)
        _front(parts, st, style, x0, x1, z0, h, d, pulls_low=True, front="doors")
        return
    kick = min(max(st["toe_kick_h_in"], 0.0), h - 6.0)
    _add(parts, "toe-kick", "kick", x0, x1, 0.0, d - st["toe_kick_d_in"], 0.0, kick)
    _add(parts, "carcass", "cabinet", x0, x1, 0.0, d - DOOR_T, kick, h)
    split = 54.0
    if h > split + 12.0:
        _front(parts, st, style, x0, x1, kick, split, d, tag="lower-", front="doors")
        _front(parts, st, style, x0, x1, split, h, d, pulls_low=True, tag="upper-",
               front="doors")
    else:
        _front(parts, st, style, x0, x1, kick, h, d, front="doors")


def _wall(parts, st, style):
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    z0 = max(st["floor_to_bottom_in"], 0.0)
    x0, x1 = -w / 2.0, w / 2.0
    _add(parts, "carcass", "cabinet", x0, x1, 0.0, d - DOOR_T, z0, z0 + h)
    _front(parts, st, style, x0, x1, z0, z0 + h, d, pulls_low=True, front="doors")


def tall_plan(st):
    """0368: the plan symbol for a tall cabinet, from its parameters -- a box
    with its shelves, or DASHED when it stands on a counter (it is above the
    plan cut, like a wall cabinet), and one knob per door across."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    over = st["stands"] == "counter"
    prims = [("dashed" if over else "outline", x0 + 0.75, 0.75, x1 - 0.75, d - 0.75)]
    if not over:
        for j in range(1, 4):
            f = 0.75 + (d - 1.5) * j / 4.0
            prims.append(("dline", x0 + 2.5, f, x1 - 2.5, f))
    n = door_count(st)
    fw = (w - 1.5) / n
    for i in range(1, n):
        xx = x0 + 0.75 + fw * i
        prims.append(("dline" if over else "line", xx, 0.75, xx, d - 0.75))
    for i in range(n):
        prims.append(("dot", x0 + 0.75 + fw * (i + 0.5), d - 3.5, 0.8))
    return prims


def _kitchen_desk(parts, st, style):
    """0368: a kitchen desk -- the room's countertop on two end panels, one
    shallow full-width drawer under it, knee space below. `height_in` is the
    underside of the top, as a base cabinet's is."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    t, g = PANEL_T, REVEAL[st["overlay"]]
    dh = min(DESK_DRAWER_H, max(h - 20.0, 2.0))
    apron = h - dh
    _add(parts, "end-panel-l", "cabinet", x0, x0 + t, 0.0, d - DOOR_T, 0.0, h)
    _add(parts, "end-panel-r", "cabinet", x1 - t, x1, 0.0, d - DOOR_T, 0.0, h)
    _add(parts, "back-rail", "cabinet", x0 + t, x1 - t, 0.0, t, apron, h)
    _add(parts, "drawer-box", "cabinet", x0 + t, x1 - t, t, d - DOOR_T, apron, h)
    _leaf(parts, "drawer-1", x0 + g, x1 - g, apron + g, h - g, d,
          "slab" if style == "glass" else style)
    _pull(parts, "drawer-pull-1", st["pulls"], 0.0, apron + dh / 2.0, d, False)
    _top(parts, st, x0, x1, d, h)


def kitchen_desk_plan(st):
    """0368: the plan symbol for a kitchen desk: its top, the drawer front
    along the open edge, and the drawer's pull."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    return [("panel", x0 + 0.5, 0.5, x1 - 0.5, d - 0.5),
            ("line", x0 + 1.5, d - 3.0, x1 - 1.5, d - 3.0),
            ("line", -4.0, d - 1.6, 4.0, d - 1.6)]


def _corner_wall(parts, st, style):
    """0368: a corner WALL cabinet, hung at `floor_to_bottom_in`, its back
    corner at the plan symbol's top-left (top-right for a right hand). One
    wing runs `width_in` along the wall behind, the other `wing_in` along the
    side wall, each `depth_in` deep. `diagonal` has one door across the cut
    corner; `l_shape` has a door on each wing's inside face."""
    wa, wb, d, h = st["width_in"], st["wing_in"], st["depth_in"], st["height_in"]
    z0 = max(st["floor_to_bottom_in"], 0.0)
    z1 = z0 + h
    sign = 1.0 if st["hand"] == "left" else -1.0
    t, g = DOOR_T, REVEAL[st["overlay"]]

    def add_quad(name, role, pts, a=z0, b=z1):
        parts.append(Part(name, role,
                          tuple((sign * (u - wa / 2.0), f) for u, f in pts), a, b))

    def add_rect(name, role, u0, u1, f0, f1, a=z0, b=z1):
        if u1 - u0 > 1e-6 and f1 - f0 > 1e-6 and b - a > 1e-6:
            add_quad(name, role, [(u0, f0), (u1, f0), (u1, f1), (u0, f1)], a, b)

    pz = min(z0 + 5.0, z1 - 3.0)             # pulls low, as on a wall cabinet
    grip = 0.6 if st["pulls"] == "knob" else 2.5
    if st["corner_type"] == "l_shape":
        add_rect("carcass", "cabinet", 0.0, wa, 0.0, d - t)
        add_rect("carcass-leg", "cabinet", 0.0, d - t, d - t, wb)
        add_rect("door-1", "cabinet", d + g, wa - g, d - t, d, z0 + g, z1 - g)
        add_rect("door-2", "cabinet", d - t, d, d + g, wb - g, z0 + g, z1 - g)
        if st["pulls"] != "none":
            add_rect("pull-1", "hardware", d + 1.9, d + 2.5, d, d + 1.2,
                     pz - grip, pz + grip)
            add_rect("pull-2", "hardware", d, d + 1.2, d + 1.9, d + 2.5,
                     pz - grip, pz + grip)
        return
    a, b = wa - d, wb - d                    # the door runs (wa, d) -> (d, wb)
    run = math.hypot(a, b)
    k = min(t * run / b, d - 0.5)            # the door's thickness, along the wall
    add_rect("carcass", "cabinet", 0.0, wa, 0.0, d)
    add_quad("carcass-leg", "cabinet",
             [(0.0, d), (wa - k, d), (d - k, wb), (0.0, wb)])
    add_quad("door-1", "cabinet",
             [(wa - k, d), (wa, d), (d, wb), (d - k, wb)], z0 + g, z1 - g)
    if st["pulls"] != "none":
        mu = (wa + d) / 2.0 + 0.6 * b / run  # just proud of the door's middle
        mf = (d + wb) / 2.0 + 0.6 * a / run
        add_rect("pull-1", "hardware", mu - 0.45, mu + 0.45, mf - 0.45, mf + 0.45,
                 pz - grip, pz + grip)


def corner_wall_plan(st):
    """0368: the plan symbol for a corner wall cabinet: its outline DASHED (it
    is overhead), and a knob on each door."""
    wa, wb, d = st["width_in"], st["wing_in"], st["depth_in"]
    sign = 1.0 if st["hand"] == "left" else -1.0

    def at(u, f):
        return sign * (u - wa / 2.0), f

    if st["corner_type"] == "l_shape":
        ring = [(0.0, 0.0), (wa, 0.0), (wa, d), (d, d), (d, wb), (0.0, wb)]
        knobs = [((wa + d) / 2.0, d - 2.5), (d - 2.5, (wb + d) / 2.0)]
    else:
        ring = [(0.0, 0.0), (wa, 0.0), (wa, d), (d, wb), (0.0, wb)]
        a, b = wa - d, wb - d
        run = math.hypot(a, b)
        knobs = [((wa + d) / 2.0 - 2.5 * b / run, (d + wb) / 2.0 - 2.5 * a / run)]
    prims = [("poly", "dashed", [at(u, f) for u, f in ring])]
    for u, f in knobs:
        x, ff = at(u, f)
        prims.append(("dot", x, ff, 0.7))
    return prims


def corner_base_plan(st):
    """The plan symbol for a corner BASE cabinet, drawn FROM its parameters so
    the footprint on the plan matches the unit -- an L (`l_shape`), a cut
    corner (`diagonal`) or a straight box with a blind half (`blind`) -- with
    the door(s), a knob on each, and the counter nosing a base cabinet draws.
    SOLID (it stands on the floor), unlike the overhead `corner_wall` symbol;
    its back corner sits at the symbol's top-left (top-right for a right
    hand), the same frame `_corner` builds the 3D in."""
    w = st["width_in"]
    sign = 1.0 if st["hand"] == "left" else -1.0

    def at(u, f):
        return sign * (u - w / 2.0), f

    def line(u0, f0, u1, f1):
        return ("line", *at(u0, f0), *at(u1, f1))

    if st["corner_type"] == "blind":
        d = st["depth_in"]
        ring = [(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)]
        prims = [("poly", "solid", [at(u, f) for u, f in ring])]
        # the near half is a blank panel; the door is the far half, the break
        # between them a line (mirrors `_corner`'s blind-panel / door split)
        prims.append(line(w / 2.0, 0.0, w / 2.0, d))
        prims.append(line(w / 2.0 + 0.75, d - 1.3, w - 0.75, d - 1.3))  # nosing
        prims.append(("dot", *at(3.0 * w / 4.0, d - 3.5), 0.8))
        return prims

    leg = min(CORNER_LEG, w - 6.0)
    prims = []
    if st["corner_type"] == "l_shape":
        ring = [(0.0, 0.0), (w, 0.0), (w, leg), (leg, leg), (leg, w), (0.0, w)]
        # the two inside faces each carry a door: the back wing's at f=leg
        # (u from leg to w) and the side wing's at u=leg (f from leg to w)
        prims.append(line(leg + 0.75, leg - 1.3, w - 0.75, leg - 1.3))
        prims.append(line(leg - 1.3, leg + 0.75, leg - 1.3, w - 0.75))
        knobs = [((w + leg) / 2.0, leg - 2.2), (leg - 2.2, (w + leg) / 2.0)]
    else:                                    # diagonal: the door is the cut face
        ring = [(0.0, 0.0), (w, 0.0), (w, leg), (leg, w), (0.0, w)]
        a, b = w - leg, w - leg
        run = math.hypot(a, b) or 1.0
        # a leaf line just inside the cut, and a knob proud of its middle
        prims.append(line(w - 1.6, leg - 1.6, leg - 1.6, w - 1.6))
        knobs = [((w + leg) / 2.0 - 2.2 * b / run, (leg + w) / 2.0 - 2.2 * a / run)]
    prims.insert(0, ("poly", "solid", [at(u, f) for u, f in ring]))
    for u, f in knobs:
        prims.append(("dot", *at(u, f), 0.8))
    return prims


def _suspended(parts, st, style, ceiling_in):
    """0368: a cabinet hung from the ceiling over an island or a peninsula.
    Its top is `drop_in` below the ceiling -- 0 is tight to it, more hangs it
    on four rods -- so its underside follows the room. A cap and a light rail
    span the whole footprint; the doors sit back under them, on one long side
    or on both, and the rail hides an optional light strip. The strip carries
    the "lens" role, so it glows and `light_source` finds it."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    top = float(ceiling_in) - st["drop_in"]
    z0 = top - h
    t = PANEL_T
    both = st["door_sides"] == "both"
    face = d - ISLAND_FRONT_SETBACK
    back = (ISLAND_FRONT_SETBACK + DOOR_T) if both else 0.0
    _add(parts, "cap", "cabinet", x0, x1, 0.0, d, top - t, top)
    _add(parts, "light-rail", "cabinet", x0, x1, 0.0, d, z0, z0 + t)
    _add(parts, "carcass", "cabinet", x0, x1, back, face - DOOR_T, z0 + t, top - t)
    _front(parts, st, style, x0, x1, z0 + t, top - t, face, pulls_low=True,
           front="doors")
    if both:
        sub = []
        _front(sub, st, style, x0, x1, z0 + t, top - t, face, pulls_low=True,
               tag="back-", front="doors")
        for p in sub:                    # the same doors, turned to face away
            parts.append(Part(p.name, p.role,
                              tuple((-x, d - f) for x, f in p.quad), p.z0, p.z1))
    if st["drop_in"] > 0.5:
        for i, (rx, rf) in enumerate(((x0 + 2.0, 2.0), (x1 - 2.0, 2.0),
                                      (x1 - 2.0, d - 2.0), (x0 + 2.0, d - 2.0))):
            _add(parts, f"rod-{i + 1}", "hardware", rx - 0.3, rx + 0.3,
                 rf - 0.3, rf + 0.3, top, float(ceiling_in))
    if st["under_light"]:
        _add(parts, "light-strip", "lens", x0 + 1.5, x1 - 1.5, d / 2.0 - 1.0,
             d / 2.0 + 1.0, z0 - 0.3, z0)


def suspended_plan(st):
    """0368: the plan symbol for a ceiling cabinet: a DASHED box (overhead), a
    knob per door on each door side, and the light under it as bulbs."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    prims = [("dashed", x0 + 0.5, 0.5, x1 - 0.5, d - 0.5)]
    n = door_count(st)
    fw = (w - 1.0) / n
    for i in range(1, n):
        xx = x0 + 0.5 + fw * i
        prims.append(("dline", xx, 0.5, xx, d - 0.5))
    rows = (d - 2.5, 2.5) if st["door_sides"] == "both" else (d - 2.5,)
    for f in rows:
        for i in range(n):
            prims.append(("dot", x0 + 0.5 + fw * (i + 0.5), f, 0.7))
    if st["under_light"] and st["lumens"] > 0:
        m = max(2, round(w / 16.0))
        for k in range(m):
            prims.append(("bulb", x0 + w * (k + 0.5) / m, d / 2.0, 0.6))
    return prims


def _mirror(parts, st, _style=None):
    """A bathroom mirror / medicine cabinet hung on the wall at
    `floor_to_bottom_in`. `has_cabinet` makes it a storage box behind a
    mirrored door; otherwise it is a plain mirror panel. `light_style` adds a
    fixture over it, a sconce each side, or a backlit edge -- the lit parts
    carry the "lens" role so they glow and `light_source` can find them."""
    w, h, d = st["width_in"], st["height_in"], st["depth_in"]
    z0 = max(st["floor_to_bottom_in"], 0.0)
    z1 = z0 + h
    x0, x1 = -w / 2.0, w / 2.0
    if st["has_cabinet"]:
        _add(parts, "carcass", "cabinet", x0, x1, 0.0, max(d - 0.5, 0.25), z0, z1)
        _add(parts, "mirror-door", "mirror", x0 + 0.5, x1 - 0.5,
             max(d - 0.5, 0.25), d, z0 + 0.5, z1 - 0.5)
        _pull(parts, "door-pull", st["pulls"], x1 - 1.5, (z0 + z1) / 2.0, d, True)
    else:
        _add(parts, "frame", "cabinet", x0, x1, 0.0, max(d - 0.4, 0.2), z0, z1)
        _add(parts, "mirror-panel", "mirror", x0 + 0.5, x1 - 0.5,
             max(d - 0.4, 0.2), d, z0 + 0.5, z1 - 0.5)
    style = st["light_style"]
    if style == "bar":
        bx0, bx1 = -w / 4.0, w / 4.0
        _add(parts, "light-bar", "fixture", bx0, bx1, 0.0, 3.0, z1 + 1.0, z1 + 3.0)
        _add(parts, "light-bar-lens", "lens", bx0 + 0.5, bx1 - 0.5, 0.5, 2.5,
             z1 + 1.1, z1 + 1.4)
    elif style == "sconces":
        zc = (z0 + z1) / 2.0
        for tag, a, b in (("l", x0 - 3.0, x0 - 0.5), ("r", x1 + 0.5, x1 + 3.0)):
            _add(parts, f"sconce-{tag}", "fixture", a, b, 0.0, 3.0,
                 zc - 6.0, zc + 6.0)
            _add(parts, f"sconce-{tag}-lens", "lens", a + 0.4, b - 0.4, 0.4, 2.6,
                 zc - 5.0, zc + 5.0)
    elif style == "backlit":
        f0, f1 = d, d + 0.2                 # a glowing ring just proud of the glass
        t = 1.0
        _add(parts, "backlit-top", "lens", x0, x1, f0, f1, z1 - t, z1)
        _add(parts, "backlit-bottom", "lens", x0, x1, f0, f1, z0, z0 + t)
        _add(parts, "backlit-left", "lens", x0, x0 + t, f0, f1, z0, z1)
        _add(parts, "backlit-right", "lens", x1 - t, x1, f0, f1, z0, z1)


def _corner(parts, st, style):
    """A corner base, its back corner at the plan symbol's top-left (or
    top-right for a right hand). `blind` is a straight cabinet whose far half
    is a blank panel; `l_shape` has two short doors in the inside corner;
    `diagonal` has one door across the cut corner."""
    w, h = st["width_in"], st["height_in"]
    kick = min(max(st["toe_kick_h_in"], 0.0), h - 6.0)
    sign = 1.0 if st["hand"] == "left" else -1.0

    def X(u):                         # u: distance from the back corner's wall
        return sign * (u - w / 2.0)

    def quad(pts):
        return tuple((X(u), f) for u, f in pts)

    def add_quad(name, role, pts, z0, z1):
        parts.append(Part(name, role, quad(pts), z0, z1))

    def add_rect(name, role, u0, u1, f0, f1, z0, z1):
        if u1 - u0 > 1e-6 and f1 - f0 > 1e-6 and z1 - z0 > 1e-6:
            add_quad(name, role, [(u0, f0), (u1, f0), (u1, f1), (u0, f1)], z0, z1)

    leg = min(CORNER_LEG, w - 6.0)
    t, g = DOOR_T, REVEAL[st["overlay"]]
    top_t = st["top_thickness_in"] if st["top_on"] else 0.0
    if st["corner_type"] == "blind":
        d = st["depth_in"]
        add_rect("toe-kick", "kick", 0.0, w, 0.0, d - st["toe_kick_d_in"], 0.0, kick)
        add_rect("carcass", "cabinet", 0.0, w, 0.0, d - t, kick, h)
        add_rect("blind-panel", "cabinet", g, w / 2.0, d - t, d, kick + g, h - g)
        sub = []
        _front(sub, st, style, 0.0, w / 2.0, kick, h, d, front="doors")
        for p in sub:                  # the door half, moved to the far side
            pts = [(x + w / 2.0, f) for x, f in p.quad]
            add_quad(p.name, p.role, pts, p.z0, p.z1)
        if st["top_on"]:
            add_rect("countertop", "countertop", 0.0, w, 0.0,
                     d + st["top_overhang_in"], h, h + top_t)
        return
    add_rect("toe-kick", "kick", 0.0, w - 3.0, 0.0, leg - 3.0, 0.0, kick)
    add_rect("toe-kick-leg", "kick", 0.0, leg - 3.0, leg - 3.0, w - 3.0, 0.0, kick)
    if st["corner_type"] == "l_shape":
        add_rect("carcass", "cabinet", 0.0, w, 0.0, leg - t, kick, h)
        add_rect("carcass-leg", "cabinet", 0.0, leg - t, leg - t, w, kick, h)
        add_rect("door-1", "cabinet", leg + g, w - g, leg - t, leg, kick + g, h - g)
        add_rect("door-2", "cabinet", leg - t, leg, leg + g, w - g, kick + g, h - g)
        if st["pulls"] != "none":
            add_rect("pull-1", "hardware", leg + 1.6, leg + 2.2, leg, leg + 1.2,
                     h - 8.0, h - 3.0)
        if st["top_on"]:
            o = st["top_overhang_in"]
            add_rect("countertop", "countertop", 0.0, w, 0.0, leg + o, h, h + top_t)
            add_rect("countertop-leg", "countertop", 0.0, leg + o, leg + o, w,
                     h, h + top_t)
    else:                               # diagonal
        k = t * math.sqrt(2.0)
        add_rect("carcass", "cabinet", 0.0, w, 0.0, leg, kick, h)
        add_quad("carcass-leg", "cabinet",
                 [(0.0, leg), (w - k, leg), (leg - k, w), (0.0, w)], kick, h)
        add_quad("door-1", "cabinet",
                 [(w - k, leg), (w, leg), (leg, w), (leg - k, w)], kick + g, h - g)
        if st["top_on"]:
            add_rect("countertop", "countertop", 0.0, w, 0.0, leg, h, h + top_t)
            add_quad("countertop-leg", "countertop",
                     [(0.0, leg), (w, leg), (leg, w), (0.0, w)], h, h + top_t)
    if st["top_on"] and st["backsplash_in"] > 0:
        add_rect("backsplash", "backsplash", 0.0, w, 0.0, 0.75,
                 h + top_t, h + top_t + st["backsplash_in"])
        add_rect("backsplash-leg", "backsplash", 0.0, 0.75, 0.75, w,
                 h + top_t, h + top_t + st["backsplash_in"])


def _appliance(parts, st):
    """An appliance as a body in its finish, with the few dark and bright
    details that make it read: a door, a handle, a control strip."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    kind = st.get("appliance", "generic")
    face = d
    if kind == "refrigerator":
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 2.0, 0.0, h)
        _add(parts, "grille", "appliance_dark", x0 + 0.5, x1 - 0.5, d - 2.0, d - 1.0,
             0.0, 3.0)
        split = 28.0
        _add(parts, "freezer", "appliance", x0 + 0.2, x1 - 0.2, d - 2.0, face,
             3.3, split)
        _add(parts, "door-l", "appliance", x0 + 0.2, -0.15, d - 2.0, face,
             split + 0.4, h - 0.3)
        _add(parts, "door-r", "appliance", 0.15, x1 - 0.2, d - 2.0, face,
             split + 0.4, h - 0.3)
        for name, cx in (("handle-l", -1.6), ("handle-r", 1.6)):
            _add(parts, name, "hardware", cx - 0.4, cx + 0.4, face, face + 1.6,
                 split + 6.0, h - 12.0)
        _add(parts, "handle-freezer", "hardware", x0 + 6.0, x1 - 6.0, face,
             face + 1.6, split - 4.0, split - 3.2)
    elif kind == "range":
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 1.0, 0.0, h - 1.0)
        _add(parts, "cooktop", "appliance_dark", x0, x1, 0.0, d, h - 1.0, h)
        _add(parts, "backguard", "appliance", x0, x1, 0.0, 2.0, h, h + 4.0)
        _add(parts, "controls", "appliance_dark", x0 + 0.3, x1 - 0.3, d - 1.0, face,
             h - 6.5, h - 1.2)
        _add(parts, "oven-door", "appliance", x0 + 0.3, x1 - 0.3, d - 1.0, face,
             7.0, h - 7.0)
        _add(parts, "oven-window", "appliance_dark", x0 + 5.0, x1 - 5.0, face,
             face + 0.15, 12.0, h - 12.0)
        _add(parts, "handle", "hardware", x0 + 3.0, x1 - 3.0, face, face + 1.8,
             h - 9.0, h - 8.2)
        _add(parts, "drawer", "appliance", x0 + 0.3, x1 - 0.3, d - 1.0, face, 0.8, 6.5)
    elif kind == "dishwasher":
        kick = 4.0
        _add(parts, "toe-kick", "kick", x0, x1, 0.0, d - 3.0, 0.0, kick)
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 1.0, kick, h)
        _add(parts, "door", "appliance", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             kick + 0.3, h - 4.8)
        _add(parts, "controls", "appliance_dark", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             h - 4.5, h - 0.3)
        _add(parts, "handle", "hardware", x0 + 3.0, x1 - 3.0, face, face + 1.6,
             h - 7.2, h - 6.4)
    elif kind == "hood":
        # a canopy, a stepped shoulder and a chimney against the wall
        lip = min(6.0, h * 0.35)
        _add(parts, "canopy", "appliance", x0, x1, 0.0, d, 0.0, lip)
        _add(parts, "filters", "appliance_dark", x0 + 1.5, x1 - 1.5, 1.5, d - 1.5,
             -0.25, 0.0)
        _add(parts, "controls", "appliance_dark", x0 + 4.0, x1 - 4.0, d, d + 0.2,
             1.0, lip - 1.0)
        _add(parts, "shoulder", "appliance", x0 + w * 0.15, x1 - w * 0.15, 0.0,
             d * 0.8, lip, lip + 3.0)
        cw = min(12.0, w * 0.45) / 2.0
        _add(parts, "chimney", "appliance", -cw, cw, 0.0, min(11.0, d * 0.6),
             lip + 3.0, h)
    elif kind == "microwave":
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 1.0, 0.0, h)
        split = x1 - w * 0.24
        _add(parts, "door", "appliance", x0 + 0.2, split - 0.1, d - 1.0, face,
             2.0, h - 0.3)
        _add(parts, "window", "appliance_dark", x0 + 2.2, split - 2.2, face,
             face + 0.15, 4.0, h - 2.5)
        _add(parts, "panel", "appliance_dark", split + 0.1, x1 - 0.2, d - 1.0, face,
             2.0, h - 0.3)
        _add(parts, "handle", "hardware", split - 1.6, split - 0.9, face, face + 1.4,
             4.0, h - 2.5)
        _add(parts, "vent", "appliance_dark", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             0.2, 1.8)
    elif kind in ("washer", "dryer"):
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 1.0, 0.0, h)
        _add(parts, "front", "appliance", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             0.5, h - 6.0)
        _add(parts, "controls", "appliance_dark", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             h - 5.7, h - 0.3)
        side = min(w, h - 12.0) * 0.52
        _add(parts, "window", "appliance_dark", -side / 2.0, side / 2.0, face,
             face + 0.2, (h - 6.0) / 2.0 - side / 2.0, (h - 6.0) / 2.0 + side / 2.0)
    elif kind == "wine_cooler":
        kick = 4.0
        _add(parts, "toe-kick", "kick", x0, x1, 0.0, d - 3.0, 0.0, kick)
        _add(parts, "body", "appliance_dark", x0, x1, 0.0, d - 1.0, kick, h)
        for name, a, b in (("frame-l", x0 + 0.2, x0 + 2.0),
                           ("frame-r", x1 - 2.0, x1 - 0.2)):
            _add(parts, name, "appliance", a, b, d - 1.0, face, kick + 0.3, h - 0.3)
        _add(parts, "frame-b", "appliance", x0 + 2.0, x1 - 2.0, d - 1.0, face,
             kick + 0.3, kick + 2.3)
        _add(parts, "frame-t", "appliance", x0 + 2.0, x1 - 2.0, d - 1.0, face,
             h - 2.3, h - 0.3)
        _add(parts, "window", "glass", x0 + 2.0, x1 - 2.0, d - 1.0, face - 0.3,
             kick + 2.3, h - 2.3)
        n_racks = 5
        for i in range(1, n_racks + 1):
            z = kick + 2.3 + (h - kick - 4.6) * i / (n_racks + 1)
            _add(parts, f"rack-{i}", "hardware", x0 + 2.2, x1 - 2.2, face - 0.3,
                 face - 0.2, z - 0.15, z + 0.15)
        _add(parts, "handle", "hardware", x1 - 1.4, x1 - 0.7, face, face + 1.6,
             kick + 8.0, h - 8.0)
    elif kind == "microwave_drawer":
        kick = 4.0
        _add(parts, "toe-kick", "kick", x0, x1, 0.0, d - 3.0, 0.0, kick)
        _add(parts, "body", "appliance", x0, x1, 0.0, d - 1.0, kick, h)
        _add(parts, "panel", "appliance", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             kick + 0.3, h - 16.0)
        _add(parts, "drawer", "appliance", x0 + 0.2, x1 - 0.2, d - 1.0, face,
             h - 15.7, h - 0.3)
        _add(parts, "window", "appliance_dark", x0 + 2.0, x1 - 2.0, face,
             face + 0.15, h - 11.5, h - 4.5)
        _add(parts, "controls", "appliance_dark", x0 + 2.0, x1 - 2.0, face,
             face + 0.15, h - 3.5, h - 1.0)
        _add(parts, "handle", "hardware", x0 + 3.0, x1 - 3.0, face, face + 1.6,
             h - 14.2, h - 13.4)
    else:
        _add(parts, "body", "appliance", x0, x1, 0.0, d, 0.0, h)


def _moved(parts, dx=0.0, flip_depth=None, df=0.0, dz=0.0):
    """Copies of `parts` shifted by `dx` / `dz`, and -- for the cabinets under
    an island, whose doors face the other way -- turned back to front about
    a cabinet `flip_depth` deep, then set `df` out from the island's edge."""
    def mv(x, f):
        return (x + dx, (df + flip_depth - f) if flip_depth is not None else f + df)
    out = []
    for p in parts:
        if getattr(p, "faces", None) is not None:        # 0398 §3.6: a Mesh moves
            verts = tuple((*mv(x, f), z + dz) for x, f, z in p.verts)
            # a flip is a reflection -- reverse the winding to keep it outward
            faces = p.faces if flip_depth is None else tuple(
                (t[0], t[2], t[1]) for t in p.faces)
            out.append(Mesh(p.name, p.role, verts, faces))
        else:
            quad = tuple(mv(x, f) for x, f in p.quad)
            out.append(Part(p.name, p.role, quad, p.z0 + dz, p.z1 + dz))
    return out


def _island(parts, st, style):
    """An island. Along the DOOR side (the plan symbol's top) stand whatever
    its slots name -- base cabinets, drawer bases, a sink base, a dishwasher --
    built by the same code that builds them against a wall, turned to face
    out. Along the other side the top overhangs a row of short-backed stools.
    One countertop covers all of it, open over a sink's bowls."""
    w, depth, h = st["width_in"], st["depth_in"], st["height_in"]
    x0 = -w / 2.0
    cab_d, setback = ISLAND_CABINET_D, ISLAND_FRONT_SETBACK
    slots = island_slots(st)
    holes = []
    # Slot 1 is at the LEFT as you stand facing the doors. The doors are on
    # the f = 0 side, where a viewer's left is +x, so the run is laid out
    # from +x toward -x.
    cursor = -x0
    for n, (code, width, kind, over) in enumerate(slots, start=1):
        sub = dict(st)
        sub.update(over)
        sub.update({"type": kind, "width_in": width, "depth_in": cab_d,
                    "top_on": False, "doors": "auto"})
        sub.setdefault("front", "drawer_over_doors")
        if kind == "sink_base":
            sub["front"] = "false_front"
        made = []
        cx = cursor - width / 2.0
        top_z = h + st["top_thickness_in"]
        if kind == "appliance" and over.get("appliance") == "range":
            # a range stands THROUGH the top: its cooktop is the counter
            # there, and an island range has no backguard
            sub["height_in"] = top_z
            _appliance(made, sub)
            made = [p for p in made if p.name != "backguard"]
            holes.append((cx - width / 2.0, cx + width / 2.0, 0.0,
                          setback + cab_d))
        elif kind == "appliance":
            sub["height_in"] = min(34.0, h)
            _appliance(made, sub)
        else:
            _base_like(made, sub, style)
        if over.get("cooktop"):
            # a glass cooktop let into the counter, four burners on it
            a, b = cx - width / 2.0 + 1.5, cx + width / 2.0 - 1.5
            f0, f1 = setback + 2.0, setback + cab_d - 2.0
            _add(parts, f"slot{n}-{code}-cooktop", "appliance_dark", a, b, f0, f1,
                 top_z, top_z + 0.25)
            for i, (bx, bf, r) in enumerate((
                    (a + (b - a) * 0.27, f0 + (f1 - f0) * 0.30, 3.6),
                    (a + (b - a) * 0.73, f0 + (f1 - f0) * 0.30, 2.8),
                    (a + (b - a) * 0.27, f0 + (f1 - f0) * 0.72, 2.8),
                    (a + (b - a) * 0.73, f0 + (f1 - f0) * 0.72, 3.6)), start=1):
                _oval(parts, f"slot{n}-{code}-burner-{i}", "burner", bx, bf, r, r,
                      top_z + 0.25, top_z + 0.32, n=12)
        tagged = [Part(f"slot{n}-{code}-{p.name}", p.role, p.quad, p.z0, p.z1)
                  for p in made]
        parts.extend(_moved(tagged, dx=cx, flip_depth=cab_d, df=setback))
        if kind == "sink_base":
            bowls = []
            for a, b, f0, f1 in _sink(bowls, sub, -width / 2.0, width / 2.0,
                                      cab_d, h + st["top_thickness_in"]):
                holes.append((a + cx, b + cx, setback + cab_d - f1,
                              setback + cab_d - f0))
            parts.extend(_moved([Part(f"slot{n}-{p.name}", p.role, p.quad,
                                      p.z0, p.z1) for p in bowls],
                                dx=cx, flip_depth=cab_d, df=setback))
        cursor -= width
    if not slots:                        # nothing under it: legs and a panel
        _add(parts, "base", "cabinet", x0 + 2.0, -x0 - 2.0, setback,
             setback + cab_d, st["toe_kick_h_in"], h)
    # the finished back the stools look at, and the two end panels
    back = setback + cab_d
    kick = min(max(st["toe_kick_h_in"], 0.0), h - 6.0)
    _add(parts, "back-panel", "cabinet", x0, -x0, back, back + 0.75, kick, h)
    if st["top_on"]:
        _top_grid(parts, st, x0, -x0, depth, h, holes)
    for i, (_cx, a, b, f0, f1) in enumerate(island_stools(st)):
        name = f"stool-{i + 1}"
        _add(parts, f"{name}-seat", "stool", a, b, f0, f1,
             STOOL_SEAT_Z - 2.0, STOOL_SEAT_Z)
        for j, (lx, lf) in enumerate(((a, f0), (b - 1.2, f0), (a, f1 - 1.2),
                                      (b - 1.2, f1 - 1.2)), start=1):
            _add(parts, f"{name}-leg-{j}", "hardware", lx, lx + 1.2, lf,
                 lf + 1.2, 0.0, STOOL_SEAT_Z - 2.0)
        _add(parts, f"{name}-rung", "hardware", a + 1.2, b - 1.2, f0 + 0.2,
             f0 + 1.0, 8.0, 8.8)
        # the SHORT BACK, on the side away from the island
        _add(parts, f"{name}-back", "stool", a, b, f1 - 1.2, f1,
             STOOL_SEAT_Z + 3.0, STOOL_SEAT_Z + 8.0)
        for j, lx in enumerate((a, b - 1.2), start=1):
            _add(parts, f"{name}-post-{j}", "hardware", lx, lx + 1.2, f1 - 1.2,
                 f1, STOOL_SEAT_Z, STOOL_SEAT_Z + 3.0)


def island_stools(st):
    """[(centre x, x0, x1, f0, f1)] -- one per seat, evenly along the side
    away from the doors, tucked under the overhang clear of the back panel.
    The 3D stools and the plan symbol both read this."""
    w, depth = st["width_in"], st["depth_in"]
    seats = int(st["seats"])
    back = ISLAND_FRONT_SETBACK + ISLAND_CABINET_D
    f1 = depth - 0.5
    f0 = max(f1 - STOOL, back + 0.9)
    if seats <= 0 or f1 - f0 < 6.0:
        return []
    pitch = w / seats
    size = max(min(STOOL, pitch - 1.0), 6.0)    # crowded seats get narrower stools
    out = []
    for i in range(seats):
        cx = -w / 2.0 + pitch * (i + 0.5)
        out.append((cx, cx - size / 2.0, cx + size / 2.0, f0, f1))
    return out


def _top_grid(parts, st, x0, x1, front, z, holes):
    """An island's countertop over `x0..x1`, `0..front`, left open over each
    hole `(a, b, f0, f1)` -- a sink's bowl, a range. Holes may differ in
    depth, so the top is laid in strips between their edges."""
    t = st["top_thickness_in"]
    xs = sorted({x0, x1} | {min(max(v, x0), x1) for a, b, _f0, _f1 in holes
                            for v in (a, b)})
    n = 0
    for a, b in zip(xs[:-1], xs[1:], strict=False):
        if b - a <= 1e-6:
            continue
        mid = (a + b) / 2.0
        hole = next((h for h in holes if h[0] - 1e-6 <= mid <= h[1] + 1e-6), None)
        spans = ([(0.0, front)] if hole is None
                 else [(0.0, hole[2]), (hole[3], front)])
        for f0, f1 in spans:
            n += 1
            _add(parts, "countertop" if n == 1 else f"countertop-{n}",
                 "countertop", a, b, f0, f1, z, z + t)


def island_plan(st):
    """The island's PLAN SYMBOL from its parameters (0338), in the cabinet
    frame -- x across, f down the symbol from the door side:

        top      (x0, f0, x1, f1)             the countertop's outline
        back     f                            the line where the cabinets end
        slots    [(x0, x1, code)]             what stands under it
        bowls    [(x0, f0, x1, f1)]           sink bowls
        hobs     [(x0, f0, x1, f1)]           cooktops and ranges
        stools   [(x0, f0, x1, f1)]           one per seat
    """
    w, depth = st["width_in"], st["depth_in"]
    setback, cab_d = ISLAND_FRONT_SETBACK, ISLAND_CABINET_D
    slots, bowls, hobs = [], [], []
    cursor = w / 2.0
    for code, width, kind, over in island_slots(st):
        a, b = cursor - width, cursor
        slots.append((a, b, code))
        if kind == "sink_base":
            sub = dict(st, **over)
            made = []
            for ha, hb, f0, f1 in _sink(made, sub, -width / 2.0, width / 2.0,
                                        cab_d, 0.0):
                cx = (a + b) / 2.0
                bowls.append((ha + cx, setback + cab_d - f1, hb + cx,
                              setback + cab_d - f0))
        if over.get("cooktop") or over.get("appliance") == "range":
            hobs.append((a + 1.5, setback + 2.0, b - 1.5, setback + cab_d - 2.0))
        cursor -= width
    return {"top": (-w / 2.0, 0.0, w / 2.0, depth), "back": setback + cab_d,
            "slots": slots, "bowls": bowls, "hobs": hobs,
            "stools": [(a, f0, b, f1) for _cx, a, b, f0, f1 in island_stools(st)]}


# --------------------------------------------------------------------------
# fixtures (0338)
# --------------------------------------------------------------------------
def _toilet(parts, st):
    """Tank against the wall, an oval bowl on a pedestal, seat and lid."""
    h = st["height_in"]
    cf = 17.5                                   # the bowl's centre, off the wall
    half = st["width_in"] / 2.0
    _add(parts, "tank", "porcelain", -half + 0.5, half - 0.5, 0.4, 8.0, 14.5,
         h - 1.5)
    _add(parts, "tank-lid", "porcelain", -half, half, 0.0, 8.4, h - 1.5, h)
    _add(parts, "lever", "hardware", -half + 1.0, -half + 3.5, 8.0, 8.6,
         h - 5.0, h - 4.2)
    _add(parts, "neck", "porcelain", -4.5, 4.5, 6.0, 11.0, 6.0, 14.5)
    _oval(parts, "pedestal", "porcelain", 0.0, cf - 1.0, 4.6, 7.2, 0.0, 6.0)
    _oval(parts, "bowl-lower", "porcelain", 0.0, cf - 0.5, 5.8, 8.4, 6.0, 10.5)
    _oval(parts, "bowl", "porcelain", 0.0, cf, 7.0, 9.5, 10.5, 14.5)
    _oval(parts, "seat", "porcelain", 0.0, cf, 7.3, 9.8, 14.5, 15.2)
    _oval(parts, "lid", "porcelain", 0.0, cf + 0.2, 6.9, 9.3, 15.2, 15.8)
    _add(parts, "hinge", "hardware", -3.5, 3.5, 8.0, 9.2, 14.5, 15.6)


def _bookshelf(parts, st):
    """Two sides, a top, a plinth and a back; shelves spaced evenly; and,
    when asked, a deterministic run of books on each."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    t, kick = 0.75, min(3.0, h * 0.1)
    _add(parts, "side-l", "cabinet", x0, x0 + t, 0.0, d, 0.0, h)
    _add(parts, "side-r", "cabinet", x1 - t, x1, 0.0, d, 0.0, h)
    _add(parts, "top", "cabinet", x0 + t, x1 - t, 0.0, d, h - t, h)
    _add(parts, "back", "cabinet", x0 + t, x1 - t, 0.0, 0.25, kick, h - t)
    _add(parts, "plinth", "cabinet", x0 + t, x1 - t, d - 1.5, d - 0.75, 0.0, kick)
    n = int(st["shelves"])
    lo, hi = kick, h - t
    levels = [lo + (hi - lo) * i / (n + 1) for i in range(n + 1)]
    for i, z in enumerate(levels):
        _add(parts, "bottom" if i == 0 else f"shelf-{i}", "cabinet",
             x0 + t, x1 - t, 0.25, d - 0.4, z, z + t)
    if not st["books"]:
        return
    seed = 12345
    for i, z in enumerate(levels):
        clear = (levels[i + 1] if i + 1 < len(levels) else hi) - z - t
        if clear < 5.0:
            continue
        x = x0 + t + 0.3
        seed = (seed * 1103515245 + 12345 + i) % 2147483648
        stop = x0 + t + (w - 2 * t) * (0.55 + (seed % 1000) / 1000.0 * 0.4)
        k = 0
        while True:
            seed = (seed * 1103515245 + 12345) % 2147483648
            bw = 0.9 + (seed % 100) / 100.0 * 1.4
            seed = (seed * 1103515245 + 12345) % 2147483648
            bh = min(clear - 0.6, 11.0) * (0.68 + (seed % 100) / 100.0 * 0.3)
            seed = (seed * 1103515245 + 12345) % 2147483648
            bd = min(max(d - 2.0, 2.0), 6.0 + (seed % 100) / 100.0 * 3.0)
            if x + bw > stop:
                break
            k += 1
            _add(parts, f"book-{i + 1}-{k}", f"book_{seed % 5 + 1}", x, x + bw - 0.06,
                 d - 0.8 - bd, d - 0.8, z + t, z + t + bh)
            x += bw


def _fireplace(parts, st):
    """A gas fireplace: hearth, a surround with an open firebox, logs, flames
    when lit, and a mantel shelf."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    body = max(d - 6.0, 6.0)                    # the surround's depth
    leg = max(w / 6.0, 4.0)
    top = h - 3.0                               # underside of the mantel
    mouth = 2.0 + (top - 2.0) * 0.64            # top of the firebox opening
    a, b = x0 + leg, x1 - leg
    _add(parts, "hearth", "hearth", x0, x1, 0.0, d, 0.0, 2.0)
    _add(parts, "leg-l", "surround", x0, a, 0.0, body, 2.0, top)
    _add(parts, "leg-r", "surround", b, x1, 0.0, body, 2.0, top)
    _add(parts, "header", "surround", a, b, 0.0, body, mouth, top)
    _add(parts, "mantel", "cabinet", x0, x1, 0.0, min(body + 2.5, d), top, h)
    _add(parts, "firebox-back", "firebox", a, b, 0.0, 1.5, 2.0, mouth)
    _add(parts, "firebox-l", "firebox", a, a + 0.4, 1.5, body - 0.6, 2.0, mouth)
    _add(parts, "firebox-r", "firebox", b - 0.4, b, 1.5, body - 0.6, 2.0, mouth)
    _add(parts, "firebox-floor", "firebox", a, b, 1.5, body, 2.0, 2.3)
    _add(parts, "firebox-roof", "firebox", a, b, 1.5, body - 0.6, mouth - 0.4, mouth)
    for name, r in (("trim-l", (a - 1.0, a, 2.0, mouth + 1.0)),
                    ("trim-r", (b, b + 1.0, 2.0, mouth + 1.0)),
                    ("trim-t", (a, b, mouth, mouth + 1.0))):
        _add(parts, name, "appliance_dark", r[0], r[1], body, body + 0.3, r[2], r[3])
    span = b - a
    mid_f = 1.5 + (body - 1.5) * 0.5
    _add(parts, "log-1", "log", a + span * 0.12, b - span * 0.12, mid_f - 3.2,
         mid_f - 0.8, 2.3, 4.7)
    _add(parts, "log-2", "log", a + span * 0.18, b - span * 0.18, mid_f + 0.4,
         mid_f + 2.8, 2.3, 4.7)
    _add(parts, "log-3", "log", a + span * 0.26, b - span * 0.26, mid_f - 1.4,
         mid_f + 1.0, 4.7, 6.9)
    if st["lit"]:
        room = mouth - 8.5
        for i, (u, tall) in enumerate(((0.22, 0.55), (0.36, 0.9), (0.5, 0.7),
                                       (0.64, 1.0), (0.78, 0.5)), start=1):
            cx = a + span * u
            _add(parts, f"flame-{i}", "flame", cx - span * 0.045,
                 cx + span * 0.045, mid_f - 0.3, mid_f + 0.3, 6.9,
                 6.9 + max(room * tall, 1.0))


def _grab_bar(parts, st):
    """A grab bar: a round-ish bar `BAR_CLEAR` off the wall on two standoffs
    with their flanges. Built from z = 0; the caller lifts it to its height."""
    length = st["length_in"]
    r = BAR_DIAMETER / 2.0
    f0, f1 = BAR_CLEAR, BAR_CLEAR + BAR_DIAMETER
    if st["bar"] == "vertical":
        _add(parts, "bar", "hardware", -r, r, f0, f1, 0.0, length)
        for name, z in (("lower", 0.0), ("upper", length - 3.0)):
            _add(parts, f"flange-{name}", "hardware", -1.5, 1.5, 0.0, 0.3, z, z + 3.0)
            _add(parts, f"standoff-{name}", "hardware", -r, r, 0.3, f0,
                 z + 1.5 - r, z + 1.5 + r)
        return
    _add(parts, "bar", "hardware", -length / 2.0, length / 2.0, f0, f1,
         1.5 - r, 1.5 + r)
    for name, cx in (("left", -length / 2.0 + 1.5), ("right", length / 2.0 - 1.5)):
        _add(parts, f"flange-{name}", "hardware", cx - 1.5, cx + 1.5, 0.0, 0.3,
             0.0, 3.0)
        _add(parts, f"standoff-{name}", "hardware", cx - r, cx + r, 0.3, f0,
             1.5 - r, 1.5 + r)


def _monitor(parts, name, cx, top, width=24.0):
    """A flat monitor on a stand, facing the sitter (+f)."""
    half = width / 2.0
    _add(parts, f"{name}-foot", "appliance_dark", cx - 4.5, cx + 4.5, 4.5, 10.5,
         top, top + 0.5)
    _add(parts, f"{name}-neck", "appliance_dark", cx - 1.0, cx + 1.0, 6.2, 7.2,
         top + 0.5, top + 9.0)
    _add(parts, f"{name}-case", "appliance_dark", cx - half, cx + half, 7.2, 8.2,
         top + 4.5, top + 4.5 + width * 0.6)
    _add(parts, f"{name}-screen", "screen", cx - half + 0.6, cx + half - 0.6,
         8.2, 8.3, top + 5.3, top + 3.9 + width * 0.6)


def _computer(parts, st, top, depth):
    """What stands on the desk: `computer` says which."""
    kind = st["computer"]
    if kind == "none":
        return
    if kind == "laptop":
        _add(parts, "laptop-base", "device", -6.5, 6.5, depth - 17.0, depth - 8.0,
             top, top + 0.6)
        _add(parts, "laptop-keys", "appliance_dark", -5.5, 5.5, depth - 15.5,
             depth - 11.5, top + 0.6, top + 0.65)
        _add(parts, "laptop-lid", "device", -6.5, 6.5, depth - 17.6, depth - 17.0,
             top, top + 9.0)
        _add(parts, "laptop-screen", "screen", -6.0, 6.0, depth - 17.0,
             depth - 16.92, top + 0.9, top + 8.5)
        return
    if kind == "dual":
        _monitor(parts, "monitor-1", -11.5, top, 22.0)
        _monitor(parts, "monitor-2", 11.5, top, 22.0)
    else:
        _monitor(parts, "monitor", 0.0, top)
    _add(parts, "keyboard", "appliance_dark", -8.5, 8.5, depth - 12.0,
         depth - 6.0, top, top + 0.7)
    _oval(parts, "mouse", "appliance_dark", 13.0, depth - 9.0, 1.3, 2.1, top,
          top + 1.2, n=10)


def _desk_parts(parts, st, w, depth):
    """A desk `w` x `depth`: a top on end panels, a modesty panel at the
    back (f = 0), drawer pedestals facing the sitter, and the computer."""
    h = st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    top = h - DESK_TOP_T
    _add(parts, "top", "cabinet", x0, x1, 0.0, depth, top, h)
    side = st["pedestal"]
    ped = min(16.0, (w - CHAIR - 2.0) / 2.0) if side == "both" else min(16.0, w / 3.0)
    for tag, on, a, b in (("l", side in ("left", "both"), x0 + 1.0, x0 + 1.0 + ped),
                          ("r", side in ("right", "both"), x1 - 1.0 - ped, x1 - 1.0)):
        if on and ped >= 9.0:
            _add(parts, f"pedestal-{tag}", "cabinet", a, b, 2.0, depth - 2.25,
                 0.0, top)
            zs = [1.0, 12.0, 20.0, top - 0.4]
            for i in range(3):
                _add(parts, f"drawer-{tag}-{i + 1}", "cabinet", a + 0.3, b - 0.3,
                     depth - 2.25, depth - 1.5, zs[i] + 0.2, zs[i + 1] - 0.2)
                mid = (zs[i] + zs[i + 1]) / 2.0
                _add(parts, f"pull-{tag}-{i + 1}", "hardware", (a + b) / 2.0 - 2.5,
                     (a + b) / 2.0 + 2.5, depth - 1.5, depth - 0.5,
                     mid - 0.3, mid + 0.3)
        else:
            edge = x0 + 1.0 if tag == "l" else x1 - 2.5
            _add(parts, f"panel-{tag}", "cabinet", edge, edge + 1.5, 2.0,
                 depth - 2.0, 0.0, top)
    _add(parts, "modesty", "cabinet", x0 + 2.5, x1 - 2.5, 3.0, 3.75, 9.0, top)
    _computer(parts, st, h, depth)


def _desk(parts, st):
    _desk_parts(parts, st, st["width_in"], st["depth_in"])


def _office_chair(parts, st):
    """A task chair, its back at f = 0: a five-star base on casters, a gas
    column, an upholstered seat and back, and arms."""
    c = CHAIR / 2.0                             # the seat's centre, x and f
    seat = CHAIR_SEAT_Z
    for i in range(5):                          # the star, and a caster on each
        ang = math.radians(90.0 + 72.0 * i)
        ux, uf = math.cos(ang), math.sin(ang)
        px, pf = -uf, ux
        tip = (ux * 11.0, c + 0.3 + uf * 11.0)
        root = (ux * 1.0, c + 0.3 + uf * 1.0)
        _ring(parts, f"leg-{i + 1}", "appliance_dark",
              [(root[0] + px * 1.0, root[1] + pf * 1.0),
               (tip[0] + px * 0.7, tip[1] + pf * 0.7),
               (tip[0] - px * 0.7, tip[1] - pf * 0.7),
               (root[0] - px * 1.0, root[1] - pf * 1.0)], 2.2, 3.6)
        _oval(parts, f"caster-{i + 1}", "appliance_dark", ux * 10.3,
              c + 0.3 + uf * 10.3, 1.1, 1.1, 0.0, 2.2, n=8)
    _oval(parts, "hub", "appliance_dark", 0.0, c + 0.3, 1.8, 1.8, 2.2, 4.2, n=10)
    _oval(parts, "column", "hardware", 0.0, c + 0.3, 1.0, 1.0, 4.2, seat - 4.0, n=10)
    _add(parts, "mechanism", "appliance_dark", -4.0, 4.0, c - 3.0, c + 5.0,
         seat - 4.0, seat - 3.0)
    _oval(parts, "seat", "upholstery", 0.0, c + 1.5, 9.5, 9.0, seat - 3.0, seat,
          n=16)
    _add(parts, "back-post", "appliance_dark", -1.2, 1.2, 1.5, 4.5, seat - 4.0,
         seat + 6.0)
    for name, ring in (
            ("back-l", [(-9.0, 2.2), (-3.0, 0.0), (-3.0, 2.0), (-8.2, 4.0)]),
            ("back-c", [(-3.0, 0.0), (3.0, 0.0), (3.0, 2.0), (-3.0, 2.0)]),
            ("back-r", [(3.0, 0.0), (9.0, 2.2), (8.2, 4.0), (3.0, 2.0)])):
        _ring(parts, name, "upholstery", ring, seat + 4.0, st["height_in"])
    if st["arms"]:
        _add(parts, "arm-bar", "appliance_dark", -c + 0.4, c - 0.4, c - 0.8,
             c + 0.8, seat - 3.8, seat - 3.0)
        for tag, a, b in (("l", -c, -c + 2.0), ("r", c - 2.0, c)):
            _add(parts, f"arm-{tag}-post", "appliance_dark", a + 0.4, b - 0.4,
                 c - 1.0, c + 1.0, seat - 3.8, seat + 6.2)
            _add(parts, f"arm-{tag}-pad", "appliance_dark", a, b, c - 5.0, c + 5.0,
                 seat + 6.2, seat + 7.2)


def _office_set(parts, st):
    """A desk with its chair drawn up to it, facing the desk."""
    w, depth = st["width_in"], st["depth_in"]
    _desk_parts(parts, st, w, SET_DESK_D)
    chair = []
    _office_chair(chair, dict(st, height_in=40.0))
    # clear of a single drawer pedestal: slid just far enough the other way
    side = st["pedestal"]
    inner = w / 2.0 - 1.0 - min(16.0, w / 3.0)      # the pedestal's inside face
    slide = max(0.0, CHAIR / 2.0 + 1.0 - inner)
    dx = {"right": -slide, "left": slide}.get(side, 0.0)
    named = [Part(f"chair-{p.name}", p.role, p.quad, p.z0, p.z1) for p in chair]
    parts.extend(_moved(named, dx=dx, flip_depth=CHAIR, df=depth - CHAIR))


def _pedal_bin(parts, st):
    """A step bin: a round body on a dark base ring, a domed lid hinged at
    the back (f = 0), and the pedal out at the front."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    r = w / 2.0
    cf = r                                      # the body stands at the back
    _oval(parts, "base", "appliance_dark", 0.0, cf, r, r, 0.0, 1.4)
    _oval(parts, "body", "appliance", 0.0, cf, r - 0.3, r - 0.3, 1.4, h - 2.4)
    _oval(parts, "rim", "appliance_dark", 0.0, cf, r, r, h - 2.4, h - 1.9)
    _oval(parts, "lid", "appliance", 0.0, cf, r - 0.1, r - 0.1, h - 1.9, h - 0.9)
    _oval(parts, "lid-crown", "appliance", 0.0, cf, r * 0.72, r * 0.72, h - 0.9, h)
    _add(parts, "hinge", "appliance_dark", -2.0, 2.0, 0.0, 0.9, h - 3.4, h - 1.2)
    _add(parts, "pedal-arm", "appliance_dark", -0.6, 0.6, cf + r - 1.0, d - 2.5,
         0.5, 1.1)
    _add(parts, "pedal", "appliance_dark", -2.3, 2.3, d - 3.2, d, 0.5, 1.3)


def _dog_crate(parts, st):
    """A wire crate: a tube frame, wires up the sides and across the top, a
    pan, a door in one end with its latch, and (when asked) a bed."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    t, wire, role = 0.4, 0.14, "appliance_dark"
    _add(parts, "pan", role, x0 + t, x1 - t, t, d - t, 0.0, 1.0)
    if st["bed"]:
        _add(parts, "bed", "upholstery", x0 + 2.0, x1 - 2.0, 2.0, d - 2.0, 1.0, 3.2)
        _add(parts, "bolster", "upholstery", x0 + 2.0, x1 - 2.0, 2.0, 5.0, 3.2, 5.6)
    for i, (px, pf) in enumerate(((x0, 0.0), (x1 - t, 0.0), (x0, d - t),
                                  (x1 - t, d - t)), start=1):
        _add(parts, f"post-{i}", role, px, px + t, pf, pf + t, 0.0, h)
    for tag, z in (("low", 0.0), ("high", h - t)):
        _add(parts, f"rail-back-{tag}", role, x0 + t, x1 - t, 0.0, t, z, z + t)
        _add(parts, f"rail-front-{tag}", role, x0 + t, x1 - t, d - t, d, z, z + t)
        _add(parts, f"rail-left-{tag}", role, x0, x0 + t, t, d - t, z, z + t)
        _add(parts, f"rail-right-{tag}", role, x1 - t, x1, t, d - t, z, z + t)
    pitch = 2.5
    nx = max(2, int(round((w - 2 * t) / pitch)))
    nf = max(2, int(round((d - 2 * t) / pitch)))
    off = (t - wire) / 2.0
    for i in range(1, nx):                      # the long sides and the top
        x = x0 + t + (w - 2 * t) * i / nx - wire / 2.0
        _add(parts, f"wire-back-{i}", role, x, x + wire, off, off + wire, t, h - t)
        _add(parts, f"wire-front-{i}", role, x, x + wire, d - off - wire, d - off,
             t, h - t)
        _add(parts, f"wire-top-x-{i}", role, x, x + wire, t, d - t,
             h - off - wire, h - off)
    for i in range(1, nf):                      # the ends
        f = t + (d - 2 * t) * i / nf - wire / 2.0
        _add(parts, f"wire-left-{i}", role, x0 + off, x0 + off + wire, f, f + wire,
             t, h - t)
        _add(parts, f"wire-right-{i}", role, x1 - off - wire, x1 - off, f,
             f + wire, t, h - t)
    for j in range(1, 4):                       # three hoops round the sides
        z = t + (h - 2 * t) * j / 4.0
        _add(parts, f"hoop-back-{j}", role, x0 + t, x1 - t, off, off + wire,
             z, z + wire)
        _add(parts, f"hoop-front-{j}", role, x0 + t, x1 - t, d - off - wire,
             d - off, z, z + wire)
        _add(parts, f"hoop-left-{j}", role, x0 + off, x0 + off + wire, t, d - t,
             z, z + wire)
        _add(parts, f"hoop-right-{j}", role, x1 - off - wire, x1 - off, t, d - t,
             z, z + wire)
    for i in range(1, 4):
        f = t + (d - 2 * t) * i / 4.0
        _add(parts, f"wire-top-f-{i}", role, x0 + t, x1 - t, f, f + wire,
             h - off - wire, h - off)
    # the door, in the +x end: a frame just inside the end, and its latch
    f0, f1 = d * 0.2, d * 0.8
    z0, z1 = 2.0, h - 3.0
    for name, r in (("door-jamb-1", (f0, f0 + 0.3, z0, z1)),
                    ("door-jamb-2", (f1 - 0.3, f1, z0, z1)),
                    ("door-sill", (f0, f1, z0, z0 + 0.3)),
                    ("door-head", (f0, f1, z1 - 0.3, z1))):
        _add(parts, name, role, x1 - t - 0.3, x1 - t, r[0], r[1], r[2], r[3])
    _add(parts, "latch", "hardware", x1 - t - 0.6, x1 - t - 0.3, f1 - 2.5,
         f1 + 1.0, (z0 + z1) / 2.0 - 0.3, (z0 + z1) / 2.0 + 0.3)
    _add(parts, "handle", role, x0 + w * 0.35, x1 - w * 0.35, d / 2.0 - 0.3,
         d / 2.0 + 0.3, h - t, h)


def _sofa_table(parts, st):
    """A console table: a top, an apron, four legs and low shelves."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    leg, top_t, inset = 2.0, 1.25, 1.0
    _add(parts, "top", "cabinet", x0, x1, 0.0, d, h - top_t, h)
    a, b, f0, f1 = x0 + inset, x1 - inset, inset, d - inset
    for i, (lx, lf) in enumerate(((a, f0), (b - leg, f0), (a, f1 - leg),
                                  (b - leg, f1 - leg)), start=1):
        _add(parts, f"leg-{i}", "cabinet", lx, lx + leg, lf, lf + leg, 0.0, h - top_t)
    apron = min(3.5, h * 0.15)
    z = h - top_t - apron
    _add(parts, "apron-back", "cabinet", a + leg, b - leg, f0 + 0.4, f0 + 1.2,
         z, h - top_t)
    _add(parts, "apron-front", "cabinet", a + leg, b - leg, f1 - 1.2, f1 - 0.4,
         z, h - top_t)
    _add(parts, "apron-left", "cabinet", a + 0.4, a + 1.2, f0 + leg, f1 - leg,
         z, h - top_t)
    _add(parts, "apron-right", "cabinet", b - 1.2, b - 0.4, f0 + leg, f1 - leg,
         z, h - top_t)
    n = min(int(st["shelves"]), 3)
    for i in range(1, n + 1):
        sz = 5.0 + (z - 5.0) * (i - 1) / max(n, 1)
        _add(parts, f"shelf-{i}", "cabinet", a + 0.3, b - 0.3, f0 + 0.3, f1 - 0.3,
             sz, sz + 0.75)


# --------------------------------------------------------------------------
# 0376 (Patrick, 2026-11-26): a corner desk that IS one, a sized armchair, the
# umbrella table with its chairs and parasol, tub styles and showers, wicker
# that is woven, a wall TV by its diagonal, and the decor.
# --------------------------------------------------------------------------
def _mirrored(parts):
    """`parts` mirrored left for right (x -> -x)."""
    return [Part(p.name, p.role, tuple((-x, f) for x, f in p.quad), p.z0, p.z1)
            for p in parts]


def _turned(parts, quarters, cx, cf, prefix=""):
    """Copies of `parts` turned `quarters` quarter turns about (0, 0) and set
    down at (cx, cf)."""
    out = []
    for p in parts:
        quad = []
        for x, f in p.quad:
            for _ in range(quarters % 4):
                x, f = -f, x
            quad.append((x + cx, f + cf))
        out.append(Part(prefix + p.name, p.role, tuple(quad), p.z0, p.z1))
    return out


def _stack(parts, name, role, cx, cf, profile, n=12):
    """A turned shape -- a pot, a vase -- as stacked ovals: `profile` is
    [(z, radius), ...] bottom to top, one oval per step at the larger radius."""
    for i, ((za, ra), (zb, rb)) in enumerate(zip(profile, profile[1:], strict=False)):
        r = max(ra, rb)
        _oval(parts, f"{name}-{i + 1}", role, cx, cf, r, r, za, zb, n=n)


# -- the corner desk ---------------------------------------------------------
def _corner_desk(parts, st):
    """An L-shaped standing desk (FlexiSpot E7L pattern): two boards meeting
    in the corner on a three-leg frame, the legs two-stage columns on feet.
    `width_in` is the side along the wall behind, `depth_in` the return's
    reach, `wing_in` how deep each board is. `hand` puts the return left or
    right."""
    w, ret, wd, h = st["width_in"], st["depth_in"], st["wing_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    top = h - 1.0
    own = []
    _add(own, "top-main", "cabinet", x0, x1, 0.0, wd, top, h)
    _add(own, "top-return", "cabinet", x0, x0 + wd, wd, ret, top, h)
    legs = (("main", x1 - 6.0, wd / 2.0, True),
            ("corner", x0 + wd / 2.0, wd / 2.0, True),
            ("return", x0 + wd / 2.0, ret - 6.0, False))
    for tag, cx, cf, along_f in legs:
        if along_f:                                # the foot runs front to back
            _add(own, f"foot-{tag}", "appliance_dark", cx - 1.6, cx + 1.6,
                 1.0, wd - 1.0, 0.0, 1.2)
        else:
            _add(own, f"foot-{tag}", "appliance_dark", x0 + 1.0, x0 + wd - 1.0,
                 cf - 1.6, cf + 1.6, 0.0, 1.2)
        mid = 1.2 + (top - 2.7) * 0.55
        _add(own, f"column-{tag}-lower", "appliance_dark", cx - 1.7, cx + 1.7,
             cf - 1.3, cf + 1.3, 1.2, mid)
        _add(own, f"column-{tag}-upper", "hardware", cx - 1.3, cx + 1.3,
             cf - 1.0, cf + 1.0, mid, top - 1.5)
    _add(own, "beam-main", "appliance_dark", x0 + wd / 2.0, x1 - 6.0,
         wd / 2.0 - 1.0, wd / 2.0 + 1.0, top - 1.5, top)
    _add(own, "beam-return", "appliance_dark", x0 + wd / 2.0 - 1.0,
         x0 + wd / 2.0 + 1.0, wd / 2.0, ret - 6.0, top - 1.5, top)
    _add(own, "keypad", "appliance_dark", x1 - 16.0, x1 - 9.0, wd - 1.2, wd + 0.3,
         top - 0.9, top)
    if st["hand"] == "right":
        own = _mirrored(own)
    parts.extend(own)
    desk = []
    _computer(desk, st, h, wd)                     # on the board along the wall
    shift = (wd / 2.0) * (1.0 if st["hand"] == "left" else -1.0)
    parts.extend(_moved(desk, dx=shift))


def corner_desk_plan(st):
    """The L from above, return on the chosen hand, and the three legs."""
    w, ret, wd = st["width_in"], st["depth_in"], st["wing_in"]
    sign = 1.0 if st["hand"] == "left" else -1.0

    def at(u, f):
        return sign * (u - w / 2.0), f

    ring = [(0.5, 0.5), (w - 0.5, 0.5), (w - 0.5, wd), (wd, wd), (wd, ret - 0.5),
            (0.5, ret - 0.5)]
    prims = [("poly", "panel", [at(u, f) for u, f in ring]),
             ("line", *at(wd, wd), *at(0.5, wd))]
    for u, f in ((w - 6.0, wd / 2.0), (wd / 2.0, wd / 2.0), (wd / 2.0, ret - 6.0)):
        x, ff = at(u, f)
        prims.append(("dot", x, ff, 1.2))
    return prims


# -- the armchair ------------------------------------------------------------
ARM_SEAT_Z = 17.0             # the catalog symbol's own seat height


def _armchair(parts, st):
    """An upholstered armchair, its back at f = 0: feet, a base, a seat
    cushion between two arms, and a back with its own cushion."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    arm = min(max(w * 0.18, 4.0), 8.0)
    back = min(max(d * 0.2, 5.0), 8.0)
    arm_h = min(max(h - 8.0, ARM_SEAT_Z + 3.0), 25.0)
    for i, (lx, lf) in enumerate(((x0 + 1.0, 1.0), (x1 - 3.0, 1.0),
                                  (x0 + 1.0, d - 3.0), (x1 - 3.0, d - 3.0)), start=1):
        _add(parts, f"foot-{i}", "appliance_dark", lx, lx + 2.0, lf, lf + 2.0, 0.0, 4.0)
    _add(parts, "base", "upholstery", x0, x1, 0.0, d - 0.5, 4.0, 11.0)
    _add(parts, "back", "upholstery", x0, x1, 0.0, back, 11.0, h)
    _add(parts, "arm-l", "upholstery", x0, x0 + arm, back, d - 0.5, 11.0, arm_h)
    _add(parts, "arm-r", "upholstery", x1 - arm, x1, back, d - 0.5, 11.0, arm_h)
    _add(parts, "seat-cushion", "upholstery", x0 + arm + 0.3, x1 - arm - 0.3,
         back + 0.3, d, 11.0, ARM_SEAT_Z)
    _add(parts, "back-cushion", "upholstery", x0 + arm + 0.3, x1 - arm - 0.3,
         back, back + 3.5, ARM_SEAT_Z, h - 1.5)


# -- wicker ------------------------------------------------------------------
def _weave(parts, name, x0, x1, f0, f1, z0, z1):
    """A WOVEN panel standing between z0 and z1 -- thin whichever way the
    rectangle is thin. A dark core, horizontal strands standing proud of it in
    alternating rows and two tones, and stakes proud of the strands: it reads
    as wicker from either face and from across a room."""
    along_x = (x1 - x0) >= (f1 - f0)
    length = (x1 - x0) if along_x else (f1 - f0)
    _add(parts, f"{name}-core", "wicker_dark", x0, x1, f0, f1, z0, z1)
    rows = max(int((z1 - z0) / 1.5), 2)
    step = (z1 - z0) / rows
    for i in range(rows):
        e = 0.28 if i % 2 == 0 else 0.12
        role = "wicker" if i % 2 == 0 else "wicker_light"
        za, zb = z0 + i * step + 0.12, z0 + (i + 1) * step - 0.12
        if along_x:
            _add(parts, f"{name}-strand-{i + 1}", role, x0, x1, f0 - e, f1 + e, za, zb)
        else:
            _add(parts, f"{name}-strand-{i + 1}", role, x0 - e, x1 + e, f0, f1, za, zb)
    n = max(int(length / 3.4), 2)
    for i in range(n + 1):
        c = (x0 if along_x else f0) + length * i / n
        c = min(max(c, (x0 if along_x else f0) + 0.4), (x1 if along_x else f1) - 0.4)
        if along_x:
            _add(parts, f"{name}-stake-{i + 1}", "wicker_dark", c - 0.4, c + 0.4,
                 f0 - 0.45, f1 + 0.45, z0, z1)
        else:
            _add(parts, f"{name}-stake-{i + 1}", "wicker_dark", x0 - 0.45, x1 + 0.45,
                 c - 0.4, c + 0.4, z0, z1)


WICKER_SEAT_Z = 16.0


def _wicker_seat(parts, st):
    """A wicker chair or loveseat, back at f = 0: woven skirt, back and arms
    with a rolled rim, on short feet, with loose cushions (`seats` of them)."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    arm = min(max(w * 0.14, 3.2), 4.5) if w < 40.0 else 4.5
    deck = WICKER_SEAT_Z - 4.0
    arm_h = min(max(h - 10.0, WICKER_SEAT_Z + 3.0), 24.0)
    e = 0.5                                    # the weave stands this proud
    for i, (lx, lf) in enumerate(((x0 + e, e), (x1 - e - 1.6, e),
                                  (x0 + e, d - e - 1.6), (x1 - e - 1.6, d - e - 1.6)),
                                 start=1):
        _add(parts, f"foot-{i}", "wicker_dark", lx, lx + 1.6, lf, lf + 1.6, 0.0, 2.0)
    _weave(parts, "skirt-front", x0 + e, x1 - e, d - e - 1.0, d - e, 2.0, deck)
    _weave(parts, "skirt-left", x0 + e, x0 + e + 1.0, 3.0, d - e - 1.0, 2.0, deck)
    _weave(parts, "skirt-right", x1 - e - 1.0, x1 - e, 3.0, d - e - 1.0, 2.0, deck)
    _add(parts, "deck", "wicker_dark", x0 + e, x1 - e, e, d - e, deck - 1.0, deck)
    _weave(parts, "back", x0 + e, x1 - e, e, e + 2.0, 2.0, h - 1.6)
    _add(parts, "back-rim", "wicker", x0, x1, 0.0, 3.0, h - 1.6, h)
    for tag, a, b in (("l", x0 + e, x0 + arm - e), ("r", x1 - arm + e, x1 - e)):
        _weave(parts, f"arm-{tag}", a, b, 3.0, d - e, deck, arm_h - 1.4)
        _add(parts, f"arm-{tag}-rim", "wicker", a - e, b + e, 2.5, d, arm_h - 1.4, arm_h)
    n = max(int(st["seats"]), 1)
    a, b = x0 + arm + 0.4, x1 - arm - 0.4
    for i in range(n):
        ca, cb = a + (b - a) * i / n + 0.2, a + (b - a) * (i + 1) / n - 0.2
        _add(parts, f"cushion-{i + 1}", "upholstery", ca, cb, 3.2, d - 0.8,
             deck, WICKER_SEAT_Z)
        _add(parts, f"back-cushion-{i + 1}", "upholstery", ca, cb, 2.9, 6.4,
             WICKER_SEAT_Z, h - 3.0)


def _wicker_table(parts, st):
    """A round wicker side table: a drum woven in rings, on a foot ring, under
    a glass top."""
    r, h = st["width_in"] / 2.0, st["height_in"]
    c = r
    _oval(parts, "foot", "wicker_dark", 0.0, c, r - 1.2, r - 1.2, 0.0, 1.5, n=16)
    rows = max(int((h - 3.0) / 1.5), 2)
    step = (h - 3.0) / rows
    for i in range(rows):
        rr = r - (0.6 if i % 2 == 0 else 0.9)
        _oval(parts, f"ring-{i + 1}", "wicker" if i % 2 == 0 else "wicker_light",
              0.0, c, rr, rr, 1.5 + i * step, 1.5 + (i + 1) * step, n=16)
    for i in range(12):                             # the stakes round the drum
        ang = 2.0 * math.pi * i / 12
        px, pf = (r - 0.5) * math.cos(ang), c + (r - 0.5) * math.sin(ang)
        _oval(parts, f"stake-{i + 1}", "wicker_dark", px, pf, 0.45, 0.45, 1.5,
              h - 1.5, n=6)
    _oval(parts, "rim", "wicker", 0.0, c, r, r, h - 1.5, h - 0.5, n=16)
    _oval(parts, "top", "glass", 0.0, c, r - 0.8, r - 0.8, h - 0.5, h, n=16)


# -- the umbrella table ------------------------------------------------------
PATIO_CHAIR_W = 20.0
PATIO_CHAIR_D = 22.0
PATIO_REACH = 27.0             # table edge to the back of a chair drawn up
PARASOL_Z = 84.0               # the canopy's rim: headroom under it
PARASOL_RISE = 18.0


def umbrella_side(st):
    """The side of the square an umbrella table takes: table, and a chair's
    reach each side."""
    return st["size_in"] + 2.0 * PATIO_REACH


def _patio_chair(tag):
    """One dining chair about its own centre, facing +f (its back at -f)."""
    parts = []
    hw, hd = PATIO_CHAIR_W / 2.0, PATIO_CHAIR_D / 2.0
    for i, (lx, lf) in enumerate(((-hw, -hd), (hw - 1.4, -hd), (-hw, hd - 1.4),
                                  (hw - 1.4, hd - 1.4)), start=1):
        _add(parts, f"{tag}-leg-{i}", "cabinet", lx, lx + 1.4, lf, lf + 1.4, 0.0,
             16.0 if lf > 0 else 34.0)
    _add(parts, f"{tag}-seat", "cabinet", -hw, hw, -hd + 1.0, hd, 16.0, 17.2)
    _add(parts, f"{tag}-cushion", "upholstery", -hw + 1.2, hw - 1.2, -hd + 2.6,
         hd - 0.8, 17.2, 19.0)
    for i, z in enumerate((22.0, 26.5, 31.0), start=1):
        _add(parts, f"{tag}-slat-{i}", "cabinet", -hw + 1.4, hw - 1.4, -hd + 0.2,
             -hd + 1.0, z, z + 3.0)
    for side, a in (("l", -hw), ("r", hw - 1.4)):
        _add(parts, f"{tag}-arm-{side}", "cabinet", a, a + 1.4, -hd + 1.4, hd - 2.0,
             24.0, 25.2)
        _add(parts, f"{tag}-arm-post-{side}", "cabinet", a, a + 1.4, hd - 3.4,
             hd - 2.0, 17.2, 24.0)
    return parts


def _umbrella_table(parts, st):
    """A square patio table of `size_in`, four chairs drawn up to it, and a
    parasol on a pole through its middle."""
    t, h = st["size_in"], st["height_in"]
    side = umbrella_side(st)
    c = side / 2.0                                  # the pole, in f
    ht = t / 2.0
    _add(parts, "top", "cabinet", -ht, ht, c - ht, c + ht, h - 1.5, h)
    for i, (lx, lf) in enumerate(((-ht + 2.0, c - ht + 2.0), (ht - 4.0, c - ht + 2.0),
                                  (-ht + 2.0, c + ht - 4.0), (ht - 4.0, c + ht - 4.0)),
                                 start=1):
        _add(parts, f"leg-{i}", "cabinet", lx, lx + 2.0, lf, lf + 2.0, 0.0, h - 1.5)
    _add(parts, "apron-back", "cabinet", -ht + 4.0, ht - 4.0, c - ht + 2.4,
         c - ht + 3.4, h - 5.0, h - 1.5)
    _add(parts, "apron-front", "cabinet", -ht + 4.0, ht - 4.0, c + ht - 3.4,
         c + ht - 2.4, h - 5.0, h - 1.5)
    reach = ht + PATIO_REACH - PATIO_CHAIR_D / 2.0   # a chair's centre, off the pole
    for k, (dx, df) in enumerate(((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0))):
        # quarter turns: 0 faces +f, so the chair BEHIND the table (df = -1) is 0
        parts.extend(_turned(_patio_chair("chair"), k, dx * reach, c + df * reach,
                             prefix=f"{k + 1}-"))
    _oval(parts, "base", "appliance_dark", 0.0, c, 9.0, 9.0, 0.0, 2.5, n=12)
    top = PARASOL_Z + PARASOL_RISE
    _oval(parts, "pole", "hardware", 0.0, c, 0.9, 0.9, 2.5, top + 1.0, n=8)
    r = c                                           # the canopy shades the chairs
    tiers = 9
    for i in range(tiers):
        rr = r * (1.0 - i / tiers)
        z = PARASOL_Z + PARASOL_RISE * i / tiers
        _oval(parts, f"canopy-{i + 1}", "upholstery", 0.0, c, rr, rr, z,
              z + PARASOL_RISE / tiers + 0.4, n=8)
    for i in range(8):                              # the ribs under the canopy
        ang = 2.0 * math.pi * (i + 0.5) / 8
        ux, uf = math.cos(ang), math.sin(ang)
        px, pf = -uf * 0.35, ux * 0.35
        _ring(parts, f"rib-{i + 1}", "hardware",
              [(ux * 2.0 + px, c + uf * 2.0 + pf), (ux * (r - 1.0) + px, c + uf * (r - 1.0) + pf),
               (ux * (r - 1.0) - px, c + uf * (r - 1.0) - pf), (ux * 2.0 - px, c + uf * 2.0 - pf)],
              PARASOL_Z - 0.7, PARASOL_Z)
    _oval(parts, "finial", "hardware", 0.0, c, 1.6, 1.6, top + 1.0, top + 3.0, n=8)


def umbrella_table_plan(st):
    """The table, its four chairs, the pole, and the canopy overhead, dashed."""
    t = st["size_in"]
    c, ht = umbrella_side(st) / 2.0, t / 2.0
    r = c - 0.5
    prims = [("poly", "dashed", [(r * math.cos(2.0 * math.pi * i / 16),
                                  c + r * math.sin(2.0 * math.pi * i / 16))
                                 for i in range(16)]),
             ("panel", -ht, c - ht, ht, c + ht), ("dot", 0.0, c, 1.8)]
    hw, hd = PATIO_CHAIR_W / 2.0, PATIO_CHAIR_D / 2.0
    reach = ht + PATIO_REACH - hd
    for dx, df in ((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)):
        a, b = (hw, hd) if dx == 0.0 else (hd, hw)
        cx, cf = dx * reach, c + df * reach
        prims.append(("outline", cx - a, cf - b, cx + a, cf + b))
    return prims


def pergola_plan(st):
    """0397 §2 / 0398 §3.5: the footprint frame, the posts (filled), and the
    rafters overhead (dashed) -- so what stands under the pergola still shows."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    POST, RAFTER_T = 4.0, 1.5
    prims = [("outline", x0, 0.0, x1, d)]
    corners = [(x0, d - POST), (x1 - POST, d - POST)]         # front posts
    if not st["attached"]:
        corners += [(x0, 0.0), (x1 - POST, 0.0)]              # back posts
    for px, pf in corners:
        prims.append(("panel", px, pf, px + POST, pf + POST))
    span = max(d - RAFTER_T, 1.0)
    n = max(int(round(span / st["rafter_spacing_in"])), 1)
    for i in range(n + 1):
        f = span * i / n + RAFTER_T / 2.0
        prims.append(("poly", "dashed", [(x0, f), (x1, f)]))
    return prims


def gas_grill_plan(st):
    """0397 §2.1: the firebox with its grates, the side shelves, and a knob per
    burner on the front -- one connected body stretched to the live burners."""
    w, d = st["width_in"], st["depth_in"]
    burners = int(st["burners"])
    firebox = burners * 9.0 + 7.0
    left = 13.0 if st["grill_shelves"] in ("left", "both") else 0.0
    fb_x0 = -w / 2.0 + left
    fb_x1 = fb_x0 + firebox
    f0, f1 = 1.0, d - 1.0
    prims = [("outline", fb_x0, f0, fb_x1, f1)]           # the firebox / lid
    for i in range(1, burners * 2):
        gx = fb_x0 + (fb_x1 - fb_x0) * i / (burners * 2)
        prims.append(("line", gx, f0 + 2.0, gx, f1 - 2.0))
    if left:
        prims.append(("outline", -w / 2.0, f0 + 2.0, fb_x0, f1 - 2.0))
    if st["grill_shelves"] in ("right", "both"):
        prims.append(("outline", fb_x1, f0 + 2.0, w / 2.0, f1 - 2.0))
    for i in range(burners):
        kx = fb_x0 + firebox * (i + 0.5) / burners
        prims.append(("dot", kx, f1 - 1.0, 0.8))
    return prims


def _circle_pts(cx, cf, r, n=24):
    return [(cx + r * math.cos(2.0 * math.pi * i / n),
             cf + r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def tree_plan(st):
    """0398 §3.1: the canopy as an OPEN dashed circle with the trunk, so what
    stands under the tree still shows."""
    c = st["canopy_in"] / 2.0
    return [("poly", "dashed", _circle_pts(0.0, c, c)),
            ("dot", 0.0, c, max(st["height_in"] * 0.02, 2.0))]


def shrub_plan(st):
    """0398 §3.2: a soft dashed mound outline."""
    c = st["width_in"] / 2.0
    return [("poly", "dashed", _circle_pts(0.0, c, c)),
            ("poly", "dashed", _circle_pts(0.0, c, c * 0.6))]


def firepit_plan(st):
    """0398 §3.4: the ring (round or square) with the fire at the centre."""
    c = st["width_in"] / 2.0
    if st["firepit_shape"] == "square":
        ring = ("outline", -c, 0.0, c, 2.0 * c)
    else:
        ring = ("poly", "solid", _circle_pts(0.0, c, c))
    prims = [ring]
    if st["lit"]:
        prims.append(("dot", 0.0, c, c * 0.35))
    return prims


def ceiling_fan_plan(st):
    """0397 §2.2: the sweep as a dashed circle, the blades, and the hub -- so
    what stands under the fan still shows."""
    span = st["span_in"]
    blades = int(st["blades"])
    c = r = span / 2.0
    prims = [("poly", "dashed",
              [(r * math.cos(2.0 * math.pi * i / 24),
                c + r * math.sin(2.0 * math.pi * i / 24)) for i in range(24)])]
    r0, r1, hw = 3.0, r - 1.0, 2.5
    for i in range(blades):
        th = 2.0 * math.pi * i / blades
        cc, s = math.cos(th), math.sin(th)
        quad = [(x * cc - y * s, c + x * s + y * cc)
                for x, y in ((r0, -hw), (r1, -hw), (r1, hw), (r0, hw))]
        prims.append(("poly", "solid", quad))
    prims.append(("dot", 0.0, c, 3.0))
    return prims


# -- the tub -----------------------------------------------------------------
SURROUND_Z = 78.0              # the top of a wall insert, a door, a curtain rod
WALK_IN_H = 40.0               # his drawing: a 40 in deep walk-in shell
SOAKER_H = 24.0                # a freestanding soaker is a deep vessel


def _tub_shell(parts, st, h):
    """The alcove shell: floor, four walls, eased corners, drain, filler."""
    w, length = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    rim, floor = 3.0, min(4.0, h * 0.3)       # 4 in: the symbol's own well floor
    _add(parts, "floor", "porcelain", x0, x1, 0.0, length, 0.0, floor)
    _add(parts, "wall-l", "porcelain", x0, x0 + rim, 0.0, length, floor, h)
    _add(parts, "wall-r", "porcelain", x1 - rim, x1, 0.0, length, floor, h)
    _add(parts, "wall-head", "porcelain", x0 + rim, x1 - rim, 0.0, rim + 1.5,
         floor, h)
    _add(parts, "wall-foot", "porcelain", x0 + rim, x1 - rim, length - rim,
         length, floor, h)
    e = 4.0                                     # the well's eased corners
    a, b, f0, f1 = x0 + rim, x1 - rim, rim + 1.5, length - rim
    for name, ring in (
            ("ease-1", [(a, f0), (a + e, f0), (a, f0 + e)]),
            ("ease-2", [(b, f0), (b, f0 + e), (b - e, f0)]),
            ("ease-3", [(b, f1), (b - e, f1), (b, f1 - e)]),
            ("ease-4", [(a, f1), (a, f1 - e), (a + e, f1)])):
        _ring(parts, name, "porcelain", ring, floor, h)
    _oval(parts, "drain", "hardware", 0.0, f0 + 6.0, 1.1, 1.1, floor,
          floor + 0.12, n=10)
    _add(parts, "overflow", "hardware", -1.0, 1.0, f0, f0 + 0.15, h - 7.0, h - 5.0)
    _add(parts, "filler-post", "hardware", -0.7, 0.7, 1.2, 2.6, h, h + 5.0)
    _add(parts, "filler-spout", "hardware", -0.55, 0.55, 1.2, f0 + 3.0,
         h + 4.0, h + 5.0)
    for name, cx in (("tap-l", -4.5), ("tap-r", 4.5)):
        _add(parts, name, "hardware", cx - 0.9, cx + 0.9, 1.0, 2.8, h, h + 2.2)


def _tub_clawfoot(parts, st, h):
    """A freestanding tub on four feet: an oval shell built as a ring of wall
    segments round an oval floor, and a floor-standing filler at its head."""
    w, length = st["width_in"], st["depth_in"]
    feet = 6.0
    cf, rx, rf = (length + 3.0) / 2.0, w / 2.0, (length - 3.0) / 2.0
    _oval(parts, "floor", "porcelain", 0.0, cf, rx - 1.0, rf - 1.0, feet, feet + 3.0)
    n = 16
    for i in range(n):
        a0, a1 = 2.0 * math.pi * i / n, 2.0 * math.pi * (i + 1) / n
        ring = [(rx * math.cos(a0), cf + rf * math.sin(a0)),
                (rx * math.cos(a1), cf + rf * math.sin(a1)),
                ((rx - 1.8) * math.cos(a1), cf + (rf - 1.8) * math.sin(a1)),
                ((rx - 1.8) * math.cos(a0), cf + (rf - 1.8) * math.sin(a0))]
        _ring(parts, f"shell-{i + 1}", "porcelain", ring, feet + 3.0, h)
    for i, (sx, sf) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1)), start=1):
        _oval(parts, f"claw-{i}", "hardware", sx * rx * 0.55, cf + sf * rf * 0.62,
              1.8, 1.8, 0.0, feet, n=8)
    _oval(parts, "drain", "hardware", 0.0, cf - rf * 0.6, 1.1, 1.1, feet + 3.0,
          feet + 3.12, n=10)
    _add(parts, "filler-riser", "hardware", -0.7, 0.7, 0.0, 1.4, 0.0, h + 8.0)
    _add(parts, "filler-spout", "hardware", -0.55, 0.55, 0.6, 7.0, h + 7.0, h + 8.0)
    for name, cx in (("tap-l", -3.5), ("tap-r", 3.5)):
        _add(parts, name, "hardware", cx - 0.9, cx + 0.9, 0.4, 2.2, h + 3.0, h + 5.2)


def _tub_walk_in(parts, st, h, open_sign):
    """A walk-in tub (his drawing): a deep ~40 in shell with a molded seat and
    backrest at the head end, an inward door through the front (open) long side
    with a ~6.5 in step-in sill, two grab bars, and a floor-level filler with a
    temperature control at the foot."""
    w, length = st["width_in"], st["depth_in"]
    x0, x1 = -w / 2.0, w / 2.0
    rim, floor, sill = 3.0, 4.0, 6.5
    seat_f = rim + 1.5 + min(24.0, length * 0.40)       # the seat occupies the head end
    _add(parts, "floor", "porcelain", x0, x1, 0.0, length, 0.0, floor)
    _add(parts, "wall-head", "porcelain", x0, x1, 0.0, rim + 1.5, floor, h)
    _add(parts, "wall-foot", "porcelain", x0, x1, length - rim, length, floor, h)
    wa, wb = (x0, x0 + rim) if open_sign > 0 else (x1 - rim, x1)     # the solid long side
    oa, ob = (x1 - rim, x1) if open_sign > 0 else (x0, x0 + rim)     # the door long side
    _add(parts, "wall-back", "porcelain", wa, wb, rim + 1.5, length - rim, floor, h)
    d0 = seat_f + 3.0                                    # the inward door, bathing half
    d1 = min(d0 + 20.0, length - rim - 2.0)
    _add(parts, "wall-door-a", "porcelain", oa, ob, rim + 1.5, d0, floor, h)
    _add(parts, "wall-door-b", "porcelain", oa, ob, d1, length - rim, floor, h)
    _add(parts, "door-sill", "porcelain", oa, ob, d0, d1, floor, floor + sill)
    edge = x1 if open_sign > 0 else x0
    inward = -open_sign                         # from the open face, into the tub
    la, lb = sorted((edge + inward * 1.0, edge + inward * 2.4))
    _add(parts, "door", "porcelain", la, lb, d0 + 0.3, d1 - 0.3, floor + sill, h - 1.0)
    ha, hb = sorted((edge + inward * 0.3, edge + inward * 1.1))
    _add(parts, "door-hinge", "hardware", ha, hb, d0 + 0.3, d0 + 1.6, floor + sill, h - 1.0)
    _add(parts, "door-lever", "hardware", ha, hb, d1 - 4.6, d1 - 1.8,
         floor + 20.0, floor + 21.6)
    _add(parts, "seat", "porcelain", x0 + rim, x1 - rim, rim + 1.5, seat_f, floor, 17.5)
    _add(parts, "seat-back", "porcelain", x0 + rim, x1 - rim, rim + 1.5, rim + 4.0,
         17.5, h - 3.0)
    gwa, gwb = (wb, wb + 1.2) if open_sign > 0 else (wa - 1.2, wa)   # grab bar, wall side
    _add(parts, "grab-bar-wall", "hardware", min(gwa, gwb), max(gwa, gwb),
         seat_f + 3.0, seat_f + 21.0, h - 12.0, h - 10.8)
    _add(parts, "grab-bar-head", "hardware", x0 + rim + 2.0, x1 - rim - 2.0,
         rim + 2.2, rim + 3.4, 24.0, 25.2)
    _oval(parts, "drain", "hardware", 0.0, length - rim - 8.0, 1.1, 1.1, floor,
          floor + 0.12, n=10)
    _add(parts, "filler-post", "hardware", -0.7, 0.7, length - rim - 2.6,
         length - rim - 1.2, floor, h + 4.0)
    _add(parts, "filler-spout", "hardware", -0.55, 0.55, length - rim - 6.0,
         length - rim - 1.2, h + 3.0, h + 4.0)
    gi = 1.0 if open_sign > 0 else -1.0
    _oval(parts, "temp-control", "hardware", 4.0 * gi, length - rim - 1.0, 1.4, 1.4,
          30.0, 33.0, n=10)


def _tub_soaker(parts, st, h):
    """A freestanding soaker: a deep oval vessel on a low plinth, its back end
    rising into a slipper backrest, with a floor-standing filler, a temperature
    control and a hand shower at the head."""
    w, length = st["width_in"], st["depth_in"]
    rx, cf, rf = w / 2.0, (length + 2.0) / 2.0, (length - 2.0) / 2.0
    base, wall = 2.0, 2.2
    _oval(parts, "plinth", "porcelain", 0.0, cf, rx - 0.5, rf - 0.5, 0.0, base, n=22)
    n = 22
    for i in range(n):
        a0, a1 = 2.0 * math.pi * i / n, 2.0 * math.pi * (i + 1) / n
        ring = [(rx * math.cos(a0), cf + rf * math.sin(a0)),
                (rx * math.cos(a1), cf + rf * math.sin(a1)),
                ((rx - wall) * math.cos(a1), cf + (rf - wall) * math.sin(a1)),
                ((rx - wall) * math.cos(a0), cf + (rf - wall) * math.sin(a0))]
        sf = math.sin((a0 + a1) / 2.0)          # +1 at the foot, -1 at the head
        top = h + (14.0 if sf > 0.55 else 0.0)  # the slipper back rises at the foot
        _ring(parts, f"shell-{i + 1}", "porcelain", ring, base, top)
    _oval(parts, "floor", "porcelain", 0.0, cf, rx - wall, rf - wall, base, base + 3.0, n=22)
    _oval(parts, "drain", "hardware", 0.0, cf - rf * 0.5, 1.1, 1.1, base + 3.0,
          base + 3.12, n=10)
    _add(parts, "filler-riser", "hardware", -0.7, 0.7, 0.0, 1.4, 0.0, h + 8.0)
    _add(parts, "filler-spout", "hardware", -0.55, 0.55, 0.6, 7.0, h + 7.0, h + 8.0)
    _oval(parts, "temp-control", "hardware", 2.8, 1.4, 1.5, 1.5, h - 4.0, h - 1.0, n=10)
    _add(parts, "hand-shower", "hardware", -4.2, -2.8, 0.4, 1.8, h - 8.0, h - 2.0)


def _wet_room(parts, st):
    """A self-contained wet room: a tiled floor; four perimeter walls -- one
    FIXED (the plumbing wall that carries the shower head) and three tuneable --
    each tile / glass / fiberglass panel; a door opening (doorway / left-hand /
    right-hand / slider) cut in one of the tuneable walls; and the shower trim
    (wall head / rain head / hand rinse + a valve) on the fixed wall. It is
    SHOWER-ONLY -- no built-in tub; a tub is a separate furnishing. Everything
    is drawn by the item -- the glass and the door are NOT structural walls.
    Reuses the enclosure vocabulary of `_shower`."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1, f0, f1 = -w / 2.0, w / 2.0, 0.0, d
    THICK = {"tile": 3.0, "panel": 2.0, "glass": 0.5}
    ROLE = {"tile": "surround", "panel": "panel", "glass": "glass"}
    _add(parts, "floor", "surround", x0, x1, f0, f1, 0.0, 0.5)

    def side_len(side):
        return w if side in ("front", "back") else d

    def anchor(side, L):
        # (x, f, inward_dx, inward_df) at length L from the wall's low end
        if side == "front":
            return (x0 + L, f0, 0.0, 1.0)
        if side == "back":
            return (x0 + L, f1, 0.0, -1.0)
        if side == "left":
            return (x0, f0 + L, 1.0, 0.0)
        return (x1, f0 + L, -1.0, 0.0)

    def band(side, la, lb, role, thick, z0, z1, name):
        if side in ("front", "back"):
            fa, fb = (f0, f0 + thick) if side == "front" else (f1 - thick, f1)
            _add(parts, name, role, x0 + la, x0 + lb, fa, fb, z0, z1)
        else:
            xa, xb = (x0, x0 + thick) if side == "left" else (x1 - thick, x1)
            _add(parts, name, role, xa, xb, f0 + la, f0 + lb, z0, z1)

    def bar(ax, af, idx, idf, length, half, z0, z1, role, name):
        # a bar from (ax, af) extending inward by `length`, half-width `half`
        ex, ef = ax + idx * length, af + idf * length
        if idx != 0.0:
            xa, xb = sorted((ax, ex))
            _add(parts, name, role, xa, xb, af - half, af + half, z0, z1)
        else:
            fa, fb = sorted((af, ef))
            _add(parts, name, role, ax - half, ax + half, fa, fb, z0, z1)

    fixed = st["fixed_side"]
    door_side, door_type = st["door_side"], st["door_type"]
    doff, dwid = st["door_offset_in"], st["door_width_in"]

    # -- the four walls, with the door's opening cut from its (tuneable) side --
    for side in WETROOM_SIDES:
        wtype = st["type_" + side]
        role, thick = ROLE[wtype], THICK[wtype]
        length = side_len(side)
        if side == door_side and side != fixed:
            o0 = min(max(doff, 0.0), max(length - dwid, 0.0))
            o1 = o0 + dwid
            band(side, 0.0, o0, role, thick, 0.0, h, f"wall-{side}-a")
            band(side, o1, length, role, thick, 0.0, h, f"wall-{side}-b")
            if door_type == "doorway":          # a low threshold across the gap
                band(side, o0, o1, "surround", thick, 0.0, 1.5, f"sill-{side}")
        else:
            band(side, 0.0, length, role, thick, 0.0, h, f"wall-{side}")

    # -- a tiled HALF WALL (knee wall) on the door wall: a partial-width,
    # partial-height solid at a standard plumbing thickness (Patrick, 2026-12-13)
    if st.get("half_wall"):
        HALF_WALL_THICK = 5.5                      # a 2x6 plumbing wall + tile
        dlen = side_len(door_side)
        hw_w = min(max(st["half_wall_width_in"], 1.0), dlen)
        hw_h = min(max(st["half_wall_height_in"], 1.0), h)
        o0 = min(max(st["half_wall_offset_in"], 0.0), dlen - hw_w)
        band(door_side, o0, o0 + hw_w, "surround", HALF_WALL_THICK,
             0.0, hw_h, "half-wall")

    # -- the door leaf (glass in a glass wall, else a solid panel leaf) --------
    length = side_len(door_side)
    o0 = min(max(doff, 0.0), max(length - dwid, 0.0))
    leaf = "glass" if st["type_" + door_side] == "glass" else "panel"
    if door_type in ("left_hand", "right_hand"):
        hinge_l = o0 if door_type == "left_hand" else o0 + dwid
        ax, af, idx, idf = anchor(door_side, hinge_l)
        bar(ax, af, idx, idf, dwid, 0.5, 0.0, h - 0.5, leaf, "door")
        px, pf = ax + idx * dwid * 0.85, af + idf * dwid * 0.85
        _add(parts, "door-pull", "hardware", px - 0.7, px + 0.7, pf - 0.7,
             pf + 0.7, h * 0.45, h * 0.6)
    elif door_type == "slider":
        ax, af, idx, idf = anchor(door_side, o0)
        if door_side in ("front", "back"):
            foff = idf * 2.0
            _add(parts, "door", leaf, x0 + o0, x0 + o0 + dwid,
                 min(af + foff - 0.5, af + foff), max(af + foff - 0.5, af + foff),
                 0.0, h - 0.5)
        else:
            xoff = idx * 2.0
            _add(parts, "door", leaf, min(ax + xoff - 0.5, ax + xoff),
                 max(ax + xoff - 0.5, ax + xoff), f0 + o0, f0 + o0 + dwid, 0.0, h - 0.5)

    # -- the shower trim on the FIXED wall: a wall head, a rain head and/or a
    # hand rinse, each independently on with its own offset and height; the
    # valve on its own (non-glass) wall at its offset and height --------------
    def inner_anchor(side, off):
        # 0442: mount trim on the ROOM-SIDE face of the wall, not the footprint
        # edge -- the wall is THICK[type] deep, so anchoring at the edge buried
        # the shorter fixtures (valve, rinse) inside the tile (Patrick).
        ax, af, idx, idf = anchor(side, min(max(off, 0.0), side_len(side)))
        t = THICK[st["type_" + side]]
        return (ax + idx * t, af + idf * t, idx, idf)

    def fixed_anchor(off):
        return inner_anchor(fixed, off)

    # 0440: the trim is built from ROUND solids (rod = a cylinder at any angle,
    # frustum = a tapered disc) in satin brass, so the arms are real pipes, the
    # heads real spray faces, and the valve a round escutcheon + lever -- a far
    # better model than the stacked boxes/ovals before (Patrick, 2026-12-13).
    def circ(cx, cf, r, n=16):
        return [(cx + r * math.cos(2.0 * math.pi * i / n),
                 cf + r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]

    if st["head_wall"]:                            # a wall head on an ELBOW arm
        wh = min(st["wall_height_in"], h)
        ax, af, idx, idf = fixed_anchor(st["wall_offset_in"])
        ex, ef = ax + idx * 3.5, af + idf * 3.5    # the elbow, out of the wall
        hx, hf = ax + idx * 5.2, af + idf * 5.2    # the head, past a down bend
        parts.append(rod("wall-arm", "chrome", (ax, af, wh), (ex, ef, wh),
                         0.45, sides=10))          # horizontal stub (touches wall)
        parts.append(rod("wall-neck", "chrome", (ex, ef, wh), (hx, hf, wh - 1.6),
                         0.45, sides=10))          # the bend, angling down
        # the spray face: a dome flaring DOWN to a wide flat face (a shower head)
        parts.append(frustum("wall-head", "chrome", circ(hx, hf, 2.7, 20),
                             wh - 4.2, circ(hx, hf, 1.1, 20), wh - 1.6))
    if st["head_rain"]:                            # a rain head on a CEILING drop
        rhh = min(st["rain_height_in"], h - 2.0)
        ax, af, idx, idf = fixed_anchor(st["rain_offset_in"])
        rx, rf = ax + idx * 12.0, af + idf * 12.0  # out over the shower floor
        parts.append(rod("rain-pipe", "chrome", (rx, rf, h - 0.3),
                         (rx, rf, rhh + 1.0), 0.5, sides=12))   # drops from ceiling
        parts.append(rod("rain-hub", "chrome", (rx, rf, rhh + 1.1),
                         (rx, rf, rhh + 0.2), 1.5, sides=16))    # the hub
        # a wide, flat disc -- the rain face
        parts.append(frustum("rain-head", "chrome", circ(rx, rf, 6.0, 28),
                             rhh, circ(rx, rf, 5.6, 28), rhh + 0.9))
    if st["head_rinse"]:                           # a handset in a bracket + hose
        rih = min(st["rinse_height_in"], h)
        ax, af, idx, idf = fixed_anchor(st["rinse_offset_in"])
        bx, bf = ax + idx * 1.8, af + idf * 1.8    # the wall bracket arm
        parts.append(rod("rinse-bracket", "chrome", (ax, af, rih),
                         (bx, bf, rih), 0.4, sides=8))
        gx, gf = ax + idx * 2.5, af + idf * 2.5    # the handset in the cradle
        parts.append(rod("rinse-grip", "chrome", (gx, gf, rih + 3.2),
                         (gx, gf, rih - 1.4), 0.7, sides=12))
        parts.append(frustum("rinse-head", "chrome", circ(gx, gf, 1.5, 16),
                             rih - 2.6, circ(gx, gf, 1.0, 16), rih - 1.4))
        # a draped, LOOPING hose: handset -> down & out -> back to a low supply
        sx, sf = ax + idx * 1.0, af + idf * 1.0
        hose = [(gx, gf, rih - 1.0),
                (gx + idx * 2.6, gf + idf * 2.6, rih - 7.0),
                (gx + idx * 1.4, gf + idf * 1.4, rih - 11.0),
                (sx, sf, rih - 9.0)]
        for a, b in zip(hose, hose[1:], strict=False):
            parts.append(rod("rinse-hose", "hardware", a, b, 0.33, sides=8))

    cside = st["control_side"]
    chh = min(st["control_height_in"], h)
    cx, cf, cdx, cdf = inner_anchor(cside, st["control_offset_in"])
    tx, tf = -cdf, cdx                     # along the wall, horizontal

    def ctrl(up, out):                     # a point `out` off the plate, `up` high
        return (cx + cdx * out, cf + cdf * out, chh + up)

    # 0441: a STANDARD ROUND control (Patrick's reference): a big round escutcheon
    # plate flush to the wall, an UPPER round boss + lever, and a LOWER round knob
    # + lever -- a pressure-balance / diverter trim.
    parts.append(rod("valve-plate", "chrome", ctrl(0.0, 0.0), ctrl(0.0, 0.5),
                     3.4, sides=24))
    parts.append(rod("valve", "chrome", ctrl(1.5, 0.3), ctrl(1.5, 1.3),
                     1.4, sides=16))
    parts.append(rod("valve-handle", "chrome", ctrl(1.5, 1.3),
                     (cx + cdx * 1.8 + tx * 1.6, cf + cdf * 1.8 + tf * 1.6,
                      chh + 3.2), 0.35, sides=8))
    parts.append(rod("valve-knob", "chrome", ctrl(-1.6, 0.3), ctrl(-1.6, 1.5),
                     1.6, sides=18))
    parts.append(rod("valve-lever", "chrome", ctrl(-1.6, 1.5),
                     (cx + cdx * 1.9, cf + cdf * 1.9, chh - 3.8), 0.35, sides=8))

    # the floor drain: a round POINT drain at centre, or a linear STRIP along the
    # fixed wall, centred on it, of an adjustable length (Patrick, 2026-12-13)
    if st.get("drain_type", "point") == "strip":
        slen = side_len(fixed)
        dlen = min(max(st.get("drain_length_in", 36.0), 6.0), slen)
        c = slen / 2.0 + st.get("drain_offset_in", 0.0)      # shift along the wall
        c = min(max(c, dlen / 2.0), slen - dlen / 2.0)       # ...kept on the wall
        inset = 5.0                        # the strip sits this far off the wall
        ax0, af0, gdx, gdf = anchor(fixed, c - dlen / 2.0)
        ax1, af1, _i, _j = anchor(fixed, c + dlen / 2.0)
        p0 = (ax0 + gdx * (inset - 1.4), af0 + gdf * (inset - 1.4))
        p1 = (ax1 + gdx * (inset + 1.4), af1 + gdf * (inset + 1.4))
        xa, xb = sorted((p0[0], p1[0]))
        fa, fb = sorted((p0[1], p1[1]))
        _add(parts, "floor-drain", "hardware", xa, xb, fa, fb, 0.5, 0.72)
    else:
        _oval(parts, "floor-drain", "hardware", 0.0, d * 0.5, 1.4, 1.4,
              0.5, 0.62, n=12)

    # No built-in tub: the wet room is shower-only. Patrick places a tub as a
    # separate furnishing where he wants it (ruling 2026-12-13, after the on/off
    # toggle kept leaking a tub into the 3D build -- removed rather than fixed).


# the plan frame of a wet-room side, as (along_unit, inward_unit, base_point):
# `base + along * L` walks the wall from its low end; `inward` points into the room.
def _wetroom_axes(side, x0, x1, f0, f1):
    if side == "front":
        return (1.0, 0.0), (0.0, 1.0), (x0, f0)
    if side == "back":
        return (1.0, 0.0), (0.0, -1.0), (x0, f1)
    if side == "left":
        return (0.0, 1.0), (1.0, 0.0), (x0, f0)
    return (0.0, 1.0), (-1.0, 0.0), (x1, f0)      # right


def wet_room_plan(st):
    """0436: the wet-room plan symbol drawn from its parameters -- a filled
    footprint whose OUTLINE is the walls themselves, each by type (tile / panel a
    thick solid line, glass a dashed line), with the door drawn as a GAP in that
    outline (plus a swing arc or slider panel); the shower pieces and valve;
    and a BLUE DOT on the fixed (plumbing) wall. The wet room has no built-in
    tub (shower-only)."""
    w, d = st["width_in"], st["depth_in"]
    x0, x1, f0, f1 = -w / 2.0, w / 2.0, 0.0, d
    fixed, cside = st["fixed_side"], st["control_side"]
    door_side, dtype = st["door_side"], st["door_type"]
    doff, dwid = st["door_offset_in"], st["door_width_in"]
    # the footprint is a FILL only -- no border -- so the walls below form the
    # visible outline and the doorway reads as a true gap in it
    prims = [("fillrect", x0, f0, x1, f1)]

    def pt(side, L):
        along, _inward, (bx, bf) = _wetroom_axes(side, x0, x1, f0, f1)
        return (bx + along[0] * L, bf + along[1] * L)

    def seg(side, la, lb, op):
        (x0a, f0a), (x1a, f1a) = pt(side, la), pt(side, lb)
        prims.append((op, x0a, f0a, x1a, f1a))

    for side in WETROOM_SIDES:
        length = w if side in ("front", "back") else d
        # a glass wall is a dashed line; tile / panel a thick solid "wall" line
        op = "gline" if st["type_" + side] == "glass" else "wall"
        if side == door_side and side != fixed:
            o0 = min(max(doff, 0.0), max(length - dwid, 0.0))
            o1 = o0 + dwid
            seg(side, 0.0, o0, op)
            seg(side, o1, length, op)
            along, inward, (bx, bf) = _wetroom_axes(side, x0, x1, f0, f1)
            # the opening [o0, o1] is left as a GAP in the outline; a doorway
            # draws nothing across it, a slider/hinge adds its own mark
            if dtype == "slider":
                # a panel sitting just inside the opening
                sx0, sf0 = bx + along[0] * o0 + inward[0] * 2.0, \
                    bf + along[1] * o0 + inward[1] * 2.0
                sx1, sf1 = bx + along[0] * o1 + inward[0] * 2.0, \
                    bf + along[1] * o1 + inward[1] * 2.0
                prims.append(("line", sx0, sf0, sx1, sf1))
            elif dtype in ("left_hand", "right_hand"):    # hinged: leaf + swing
                hl = o0 if dtype == "left_hand" else o1
                sgn = 1.0 if dtype == "left_hand" else -1.0
                hx, hy = bx + along[0] * hl, bf + along[1] * hl
                ox, oy = hx + inward[0] * dwid, hy + inward[1] * dwid
                prims.append(("line", hx, hy, ox, oy))
                for i in range(8):
                    a0, a1 = math.pi / 2.0 * i / 8.0, math.pi / 2.0 * (i + 1) / 8.0
                    p0 = (hx + (along[0] * sgn * math.cos(a0) + inward[0]
                                * math.sin(a0)) * dwid,
                          hy + (along[1] * sgn * math.cos(a0) + inward[1]
                                * math.sin(a0)) * dwid)
                    p1 = (hx + (along[0] * sgn * math.cos(a1) + inward[0]
                                * math.sin(a1)) * dwid,
                          hy + (along[1] * sgn * math.cos(a1) + inward[1]
                                * math.sin(a1)) * dwid)
                    prims.append(("dline", p0[0], p0[1], p1[0], p1[1]))
        else:
            seg(side, 0.0, length, op)

    # a tiled HALF WALL on the door wall -- a filled rectangle of its standard
    # thickness, so the knee wall reads on the plan (Patrick, 2026-12-13)
    if st.get("half_wall"):
        HALF_WALL_THICK = 5.5
        along, inward, (bx, bf) = _wetroom_axes(door_side, x0, x1, f0, f1)
        dlen = w if door_side in ("front", "back") else d
        hw_w = min(max(st["half_wall_width_in"], 1.0), dlen)
        o0 = min(max(st["half_wall_offset_in"], 0.0), dlen - hw_w)
        o1 = o0 + hw_w
        q = []
        for ll, tt in ((o0, 0.0), (o1, 0.0), (o1, HALF_WALL_THICK),
                       (o0, HALF_WALL_THICK)):
            q.append((bx + along[0] * ll + inward[0] * tt,
                      bf + along[1] * ll + inward[1] * tt))
        prims.append(("poly", "panel", q))

    # 0442: the floor drain goes down FIRST, right at the fixed (back) wall, so
    # the fixtures paint OVER it -- a round POINT at centre, or a STRIP along the
    # fixed wall near it (centred + an offset, adjustable length) (Patrick)
    if st.get("drain_type", "point") == "strip":
        along, inward, (bx, bf) = _wetroom_axes(fixed, x0, x1, f0, f1)
        flen = w if fixed in ("front", "back") else d
        dlen = min(max(st.get("drain_length_in", 36.0), 6.0), flen)
        c = flen / 2.0 + st.get("drain_offset_in", 0.0)
        c = min(max(c, dlen / 2.0), flen - dlen / 2.0)
        q = []
        for ll, tt in ((c - dlen / 2.0, 1.5), (c + dlen / 2.0, 1.5),
                       (c + dlen / 2.0, 4.3), (c - dlen / 2.0, 4.3)):
            q.append((bx + along[0] * ll + inward[0] * tt,
                      bf + along[1] * ll + inward[1] * tt))
        prims.append(("poly", "drain", q))
    else:
        prims.append(("dot", 0.0, d * 0.5, 1.4))

    # then a dot for each shower piece that is ON (wall head / rain head / rinse
    # on the fixed wall, the valve on the controls wall), drawn SHORTEST-FIRST so
    # the tallest fixture lands on top -- back-to-front by height (Patrick, 0442)
    dots = []
    if st["head_wall"]:
        dots.append((st["wall_height_in"], fixed, st["wall_offset_in"], 2.6))
    if st["head_rain"]:
        dots.append((st["rain_height_in"], fixed, st["rain_offset_in"], 3.2))
    if st["head_rinse"]:
        dots.append((st["rinse_height_in"], fixed, st["rinse_offset_in"], 1.6))
    dots.append((st["control_height_in"], cside, st["control_offset_in"], 1.4))
    for _hgt, side, off, r in sorted(dots, key=lambda t: t[0]):
        along, inward, (bx, bf) = _wetroom_axes(side, x0, x1, f0, f1)
        length = w if side in ("front", "back") else d
        L = min(max(off, 0.0), length)
        cx = bx + along[0] * L + inward[0] * 3.0
        cy = bf + along[1] * L + inward[1] * 3.0
        prims.append(("dot", cx, cy, r))

    # the BLUE DOT that marks the fixed (plumbing) wall
    along, inward, (bx, bf) = _wetroom_axes(fixed, x0, x1, f0, f1)
    L = (w if fixed in ("front", "back") else d) / 2.0
    prims.append(("bluedot", bx + along[0] * L + inward[0] * 2.4,
                  bf + along[1] * L + inward[1] * 2.4, 2.4))
    return prims


def _shower(parts, st):
    """A parametric shower enclosure (shared by the standalone showers and the
    wet room): a pan with a front curb; tiled and/or glass walls per `walls`
    (the back is always the tiled plumbing wall); a head (`wall`/`rain`/`both`)
    and a valve on the back; an optional glass door (`pivot`/`slider`) in the
    front opening; and an optional tiled bench. `hand` is the open/door side;
    `surround` is the tile material."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    walls, door, head = st["walls"], st["door"], st["head"]
    open_sign = 1.0 if st["hand"] == "right" else -1.0    # +1: the opening is on +x
    wt, gt, curb = 1.6, 0.5, 3.5
    _add(parts, "pan", "porcelain", x0, x1, 0.0, d, 0.0, 1.0)
    _add(parts, "curb", "porcelain", x0, x1, d - 2.0, d, 0.0, curb)
    _add(parts, "wall-back", "surround", x0, x1, 0.0, wt, 0.0, h)
    _add(parts, "drain", "hardware", -1.4, 1.4, d - 10.0, d - 7.2, 1.0, 1.15)
    if walls == "alcove":
        l_glass = r_glass = False
    elif walls == "glass":
        l_glass = r_glass = True
    else:                                   # corner: the open side glass, the other tiled
        l_glass, r_glass = (open_sign < 0), (open_sign > 0)
    if l_glass:
        _add(parts, "glass-left", "glass", x0, x0 + gt, wt, d - gt, curb, h)
    else:
        _add(parts, "wall-left", "surround", x0, x0 + wt, 0.0, d, 0.0, h)
    if r_glass:
        _add(parts, "glass-right", "glass", x1 - gt, x1, wt, d - gt, curb, h)
    else:
        _add(parts, "wall-right", "surround", x1 - wt, x1, 0.0, d, 0.0, h)
    opening = min(0.52 * w, 30.0)           # the entry, on the hand side
    ga, gb = (x1 - opening, x1) if open_sign > 0 else (x0, x0 + opening)
    if ga > x0 + 0.1:
        _add(parts, "glass-front-a", "glass", x0, ga, d - gt, d, curb, h)
    if gb < x1 - 0.1:
        _add(parts, "glass-front-b", "glass", gb, x1, d - gt, d, curb, h)
    if door == "pivot":
        _add(parts, "door", "glass", ga, gb, d - gt - 0.7, d - 0.2, curb, h - 0.5)
        hx = ga if open_sign > 0 else gb
        _add(parts, "door-hinge", "hardware", hx - 0.4, hx + 0.4, d - gt - 1.0,
             d - 0.1, curb, h - 0.5)
        px = gb - 1.6 if open_sign > 0 else ga + 0.8
        _add(parts, "door-pull", "hardware", px - 0.4, px + 0.4, d - gt - 2.2,
             d - gt - 0.7, curb + 30.0, curb + 42.0)
    elif door == "slider":
        _add(parts, "slide-rail", "hardware", x0, x1, d - 1.1, d - 0.5, h - 2.2, h - 1.2)
        _add(parts, "door", "glass", ga, gb, d - 1.4, d - 0.9, curb, h - 2.2)
        px = gb - 1.6 if open_sign > 0 else ga + 0.8
        _add(parts, "door-pull", "hardware", px - 0.4, px + 0.4, d - 1.4, d - 0.5,
             curb + 30.0, curb + 42.0)
    if head in ("wall", "both"):
        _add(parts, "head-arm", "hardware", -0.4, 0.4, wt, wt + 9.0, h - 10.0, h - 9.2)
        _oval(parts, "wall-head", "hardware", 0.0, wt + 9.5, 3.2, 3.2, h - 10.6,
              h - 9.2, n=12)
    if head in ("rain", "both"):
        _add(parts, "rain-arm", "hardware", -0.4, 0.4, wt, d * 0.42, h - 0.9, h - 0.5)
        _oval(parts, "rain-head", "hardware", 0.0, d * 0.42, 5.0, 5.0, h - 1.5,
              h - 0.7, n=14)
    _add(parts, "valve", "hardware", -2.6, 2.6, wt, wt + 0.7, 44.0, 50.0)
    _add(parts, "valve-handle", "hardware", -1.0, 1.0, wt + 0.7, wt + 2.2, 46.0, 48.0)
    if st["bench"]:
        if open_sign > 0:                   # open on +x -> bench against the -x wall
            bx0, bx1 = x0 + wt, x0 + wt + 16.0
        else:
            bx0, bx1 = x1 - wt - 16.0, x1 - wt
        _add(parts, "bench", "surround", bx0, bx1, wt, wt + 15.0, 0.0, 18.0)


def _bathtub(parts, st):
    """A tub by its `tub_style`, with whatever `shower` and `enclosure` say.
    The head (the filler) is at f = 0; `hand` is the long side that stands
    against a wall -- the other long side is the open one."""
    w, length, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    style = st["tub_style"]
    open_sign = 1.0 if st["hand"] == "left" else -1.0     # the open side's x sign
    if style == "clawfoot":
        _tub_clawfoot(parts, st, h)
    elif style == "walk_in":
        _tub_walk_in(parts, st, h, open_sign)
    elif style == "soaker":
        _tub_soaker(parts, st, h)
    else:
        _tub_shell(parts, st, h)
    wall_x = x0 if open_sign > 0 else x1
    if style == "insert":                       # the three-wall fiberglass surround
        _add(parts, "surround-head", "porcelain", x0, x1, 0.0, 0.75, h, SURROUND_Z)
        _add(parts, "surround-foot", "porcelain", x0, x1, length - 0.75, length,
             h, SURROUND_Z)
        a, b = (wall_x, wall_x + 0.75) if open_sign > 0 else (wall_x - 0.75, wall_x)
        _add(parts, "surround-back", "porcelain", a, b, 0.75, length - 0.75, h,
             SURROUND_Z)
        for i, z in enumerate((h + 24.0, h + 40.0), start=1):       # moulded shelves
            sa, sb = (a + 0.75, a + 4.75) if open_sign > 0 else (b - 4.75, b - 0.75)
            _add(parts, f"shelf-{i}", "porcelain", sa, sb, length - 9.0,
                 length - 0.75, z, z + 0.8)
    if st["shower"] != "none":
        _add(parts, "shower-valve", "hardware", -2.5, 2.5, 0.75, 1.3, 44.0, 49.0)
        _add(parts, "shower-riser", "hardware", -0.45, 0.45, 0.75, 1.5, 49.0, 77.0)
        _add(parts, "shower-arm", "hardware", -0.45, 0.45, 1.5, 9.0, 76.0, 77.0)
        _oval(parts, "shower-head", "hardware", 0.0, 9.0, 2.6, 2.6, 74.4, 76.0, n=12)
    if st["shower"] == "multi":
        _add(parts, "rain-arm", "hardware", -0.45, 0.45, 9.0, length * 0.42,
             77.0, 78.0)
        _oval(parts, "rain-head", "hardware", 0.0, length * 0.42, 5.0, 5.0, 76.0,
              77.0, n=14)
        sx = 8.0 * open_sign                    # the hand shower, on a slide bar
        _add(parts, "slide-bar", "hardware", sx - 0.4, sx + 0.4, 0.75, 1.5, 40.0, 68.0)
        _add(parts, "hand-shower", "hardware", sx - 0.9, sx + 0.9, 1.5, 4.5, 60.0, 62.0)
        bx = -8.0 * open_sign                   # body sprays up the head wall
        for i, z in enumerate((30.0, 42.0, 54.0), start=1):
            _add(parts, f"body-spray-{i}", "hardware", bx - 1.4, bx + 1.4, 0.75,
                 1.4, z, z + 2.8)
    edge = x1 if open_sign > 0 else x0          # the open long side
    inward = -open_sign
    if st["enclosure"] != "none":
        ra, rb = sorted((edge + inward * 0.4, edge + inward * 1.6))
        _add(parts, "enclosure-rail", "hardware", ra, rb, 0.0, length,
             SURROUND_Z - 2.0, SURROUND_Z - 0.8)
    if st["enclosure"] == "glass":
        ga, gb = sorted((edge + inward * 0.5, edge + inward * 0.9))
        _add(parts, "glass-fixed", "glass", ga, gb, length / 2.0 - 1.5, length - 0.8,
             h, SURROUND_Z - 2.0)
        sa, sb = sorted((edge + inward * 1.1, edge + inward * 1.5))
        _add(parts, "glass-sliding", "glass", sa, sb, 0.8, length / 2.0 + 1.5, h,
             SURROUND_Z - 2.0)
        _add(parts, "glass-pull", "hardware", sb, sb + 0.6, length / 2.0 - 2.0,
             length / 2.0 - 0.8, h + 22.0, h + 30.0)
    elif st["enclosure"] == "curtain":
        folds = max(int(length * 0.55 / 3.0), 3)
        for i in range(folds):
            off = 0.9 + (0.5 if i % 2 else 0.0)
            ca, cb = sorted((edge + inward * off, edge + inward * (off + 0.35)))
            _add(parts, f"curtain-{i + 1}", "curtain", ca, cb, 0.8 + 3.0 * i,
                 0.8 + 3.0 * (i + 1) + 0.3, max(h - 6.0, 4.0), SURROUND_Z - 2.0)


# -- the wall TV -------------------------------------------------------------
def tv_size(diagonal):
    """(width, height) of a 16:9 set with its bezel, to the whole inch."""
    return (float(round(diagonal * 0.8716 + 0.6)),
            float(round(diagonal * 0.4903 + 1.2)))


def _wall_tv(parts, st):
    """A flat panel hung on the wall: a bracket, the case, the screen."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    _add(parts, "bracket", "hardware", -min(8.0, w / 4.0), min(8.0, w / 4.0), 0.0,
         d - 1.6, h * 0.3, h * 0.7)
    _add(parts, "case", "appliance_dark", x0, x1, d - 1.6, d - 0.15, 0.0, h)
    _add(parts, "screen", "screen", x0 + 0.5, x1 - 0.5, d - 0.15, d, 0.9, h - 0.5)


# -- decor -------------------------------------------------------------------
# each: [(x0, x1, z0, z1, role)] in fractions of the canvas, painted back to front
_ART = {
    "abstract": (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_blue", 0.08, 0.55, 0.42, 0.92),
                 ("art_ochre", 0.38, 0.9, 0.12, 0.6), ("art_red", 0.62, 0.84, 0.66, 0.88),
                 ("art_charcoal", 0.1, 0.3, 0.1, 0.16)),
    "landscape": (("art_sky", 0.0, 1.0, 0.45, 1.0), ("art_cream", 0.62, 0.78, 0.68, 0.86),
                  ("art_blue", 0.0, 1.0, 0.36, 0.5), ("art_green", 0.0, 1.0, 0.0, 0.38),
                  ("art_ochre", 0.0, 1.0, 0.0, 0.12)),
    "botanical": (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_green", 0.47, 0.53, 0.08, 0.8),
                  ("art_green", 0.24, 0.47, 0.5, 0.62), ("art_green", 0.53, 0.78, 0.36, 0.48),
                  ("art_green", 0.3, 0.47, 0.22, 0.32), ("art_red", 0.4, 0.6, 0.78, 0.92)),
    "mono": (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_charcoal", 0.0, 1.0, 0.0, 0.34),
             ("art_charcoal", 0.14, 0.4, 0.34, 0.74), ("art_charcoal", 0.55, 0.7, 0.34, 0.6)),
}


def _picture(parts, st, x0, x1, f_face, z0, z1, frame, tag="", layers=None):
    """A framed picture facing +f at `f_face`: four frame bars, then the
    composition `art` names (or the `layers` given), each colour a hair proud
    of the one behind. `tag` prefixes the part names."""
    for name, a, b, za, zb in ((f"{tag}frame-top", x0, x1, z1 - frame, z1),
                               (f"{tag}frame-bottom", x0, x1, z0, z0 + frame),
                               (f"{tag}frame-left", x0, x0 + frame, z0 + frame,
                                z1 - frame),
                               (f"{tag}frame-right", x1 - frame, x1, z0 + frame,
                                z1 - frame)):
        _add(parts, name, "cabinet", a, b, f_face - 1.0, f_face + 0.5, za, zb)
    ax, az = x0 + frame, z0 + frame
    aw, ah = (x1 - x0) - 2.0 * frame, (z1 - z0) - 2.0 * frame
    for i, (role, u0, u1, v0, v1) in enumerate(layers or _ART[st["art"]]):
        _add(parts, f"{tag}art-{i + 1}", role, ax + aw * u0, ax + aw * u1,
             f_face - 0.6, f_face - 0.3 + 0.12 * i, az + ah * v0, az + ah * v1)


def _wall_art(parts, st):
    """A painting on the wall, `width_in` by `height_in`."""
    w, h = st["width_in"], st["height_in"]
    _picture(parts, st, -w / 2.0, w / 2.0, 1.0, 0.0, h, min(1.5, w * 0.08))


# Three pictures that belong together: one palette, three compositions. The
# abstract runs from blue through to its complement, ochre; the landscape is
# one view across all three, the sun in the middle; the botanical is three
# stems; the black and white is three pieces of one skyline.
_ART_TRIO = {
    "abstract": (
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_blue", 0.12, 0.88, 0.34, 0.9),
         ("art_ochre", 0.3, 0.7, 0.1, 0.26)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_blue", 0.08, 0.52, 0.4, 0.92),
         ("art_ochre", 0.4, 0.92, 0.1, 0.6), ("art_red", 0.62, 0.84, 0.68, 0.88)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_ochre", 0.1, 0.9, 0.1, 0.64),
         ("art_blue", 0.28, 0.72, 0.72, 0.9), ("art_charcoal", 0.1, 0.3, 0.76, 0.82))),
    "landscape": (
        (("art_sky", 0.0, 1.0, 0.45, 1.0), ("art_blue", 0.0, 1.0, 0.36, 0.58),
         ("art_green", 0.0, 1.0, 0.0, 0.38), ("art_ochre", 0.0, 1.0, 0.0, 0.12)),
        (("art_sky", 0.0, 1.0, 0.45, 1.0), ("art_cream", 0.42, 0.58, 0.7, 0.86),
         ("art_blue", 0.0, 1.0, 0.36, 0.5), ("art_green", 0.0, 1.0, 0.0, 0.38),
         ("art_ochre", 0.0, 1.0, 0.0, 0.12)),
        (("art_sky", 0.0, 1.0, 0.45, 1.0), ("art_blue", 0.0, 1.0, 0.36, 0.46),
         ("art_green", 0.0, 1.0, 0.0, 0.38), ("art_green", 0.55, 0.8, 0.38, 0.62),
         ("art_ochre", 0.0, 1.0, 0.0, 0.12))),
    "botanical": (
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_green", 0.46, 0.54, 0.08, 0.74),
         ("art_green", 0.2, 0.46, 0.3, 0.42), ("art_ochre", 0.36, 0.64, 0.72, 0.9)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_green", 0.47, 0.53, 0.08, 0.8),
         ("art_green", 0.24, 0.47, 0.5, 0.62), ("art_green", 0.53, 0.78, 0.36, 0.48),
         ("art_red", 0.4, 0.6, 0.78, 0.92)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_green", 0.46, 0.54, 0.08, 0.7),
         ("art_green", 0.54, 0.8, 0.44, 0.56), ("art_blue", 0.38, 0.62, 0.68, 0.86))),
    "mono": (
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_charcoal", 0.0, 1.0, 0.0, 0.3),
         ("art_charcoal", 0.3, 0.7, 0.3, 0.62)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_charcoal", 0.0, 1.0, 0.0, 0.34),
         ("art_charcoal", 0.14, 0.4, 0.34, 0.74), ("art_charcoal", 0.55, 0.7, 0.34, 0.6)),
        (("art_cream", 0.0, 1.0, 0.0, 1.0), ("art_charcoal", 0.0, 1.0, 0.0, 0.26),
         ("art_charcoal", 0.5, 0.86, 0.26, 0.8), ("art_charcoal", 0.12, 0.34, 0.26, 0.44))),
}


def trio_frames(st):
    """The three pictures of an arrangement, left to right as hung:
    [(x0, x1, z0, z1, composition index)]. The widths share the arrangement's
    width less two gaps in the ratio 2 : 3 : 4; `stepped` scales the heights
    the same way about one centre line."""
    w, h, gap = st["width_in"], st["height_in"], st["gap_in"]
    unit = (w - 2.0 * gap) / sum(TRIO_RATIO)
    order = (0, 1, 2) if st["trio_order"] == "ascending" else (2, 1, 0)
    out, x = [], -w / 2.0
    for k in order:
        pw = unit * TRIO_RATIO[k]
        ph = h * TRIO_RATIO[k] / TRIO_RATIO[-1] if st["trio_shape"] == "stepped" else h
        out.append((x, x + pw, (h - ph) / 2.0, (h + ph) / 2.0, k))
        x += pw + gap
    return out


def _picture_trio(parts, st):
    """Three framed pictures hung as one arrangement, 2 - 3 - 4."""
    for x0, x1, z0, z1, k in trio_frames(st):
        _picture(parts, st, x0, x1, 1.0, z0, z1, min(1.25, (x1 - x0) * 0.08),
                 tag=f"p{k + 1}-", layers=_ART_TRIO[st["art"]][k])


def picture_trio_plan(st):
    """Three thin frames along the wall."""
    return [("panel", x0, 0.2, x1, st["depth_in"] - 0.2)
            for x0, x1, _z0, _z1, _k in trio_frames(st)]


def _table_picture(parts, st):
    """A framed photograph standing on a table, on its easel back."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    _picture(parts, st, -w / 2.0, w / 2.0, d - 0.5, 0.0, h, min(0.8, w * 0.1))
    _add(parts, "easel", "appliance_dark", -0.6, 0.6, 0.0, d - 1.5, 0.0, h * 0.55)


# (dx, df, radius, bottom, top): fractions of the head's radius and height.
# A crown in layers -- widest at the middle, where it fills the footprint --
# with a few clumps off-centre so it does not read as a turned post.
_FOLIAGE = ((0.0, 0.0, 0.34, 0.0, 0.14), (0.0, 0.0, 0.62, 0.12, 0.3),
            (0.0, 0.0, 0.86, 0.28, 0.46), (0.0, 0.0, 1.0, 0.44, 0.6),
            (0.0, 0.0, 0.86, 0.58, 0.76), (0.0, 0.0, 0.6, 0.74, 0.9),
            (0.0, 0.0, 0.34, 0.88, 1.0), (0.46, 0.2, 0.4, 0.5, 0.82),
            (-0.42, -0.3, 0.42, 0.34, 0.68), (0.1, 0.5, 0.36, 0.2, 0.5),
            (-0.3, 0.42, 0.32, 0.62, 0.9))


def _plant_ring(cx, cf, radius, n):
    """`n` (x, f) points round a circle; n divisible by 4 puts a vertex on each
    axis, so a disc built on it has an EXACT radius x 2 footprint and a near
    edge at f = 0 -- how the rebuilt plants keep their old footprint."""
    return [(cx + radius * math.cos(2.0 * math.pi * i / n),
             cf + radius * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def _plant_seed(st):
    """A stable seed from a plant's state, so its clumps are the same mesh for
    the same state (0398 §2.2)."""
    return abs(hash((st.get("model"), st.get("species", ""), st.get("vase_fill", ""),
                     round(st.get("width_in", 0.0), 1),
                     round(st.get("height_in", 0.0), 1)))) % (2 ** 31)


def _foliage(parts, cx, cf, r, z0, z1, seed=0):
    """0398 §3.6: a plant's head REBUILT as faceted clumps (the Mesh part) in two
    greens, kept inside radius `r`, with a thin disc at the head's waist pinning
    the r x 2 footprint the ovals used to define."""
    span = z1 - z0
    base = z0 + span * 0.25
    low = _plant_ring(cx, cf, r, 16)                     # the canopy's wide waist
    high = _plant_ring(cx, cf, r * 0.34, 16)             # narrowing to a crown
    parts.append(frustum("head", "foliage_dark", low, base, high, z1 - span * 0.05))
    for i in range(16):                                  # clumps give it a leafy skin
        g = random.Random(seed + 11 + i)
        rr = r * 0.58 * math.sqrt(g.random())            # denser toward the rim
        ang = 2.0 * math.pi * g.random()
        px = cx + rr * math.cos(ang)
        pf = cf + rr * math.sin(ang)
        sz = r * (0.3 + 0.16 * g.random())
        # a dome: the rim rides low, the middle rides high
        pz = base + span * (0.15 + 0.6 * g.random()) * (1.0 - 0.45 * rr / r)
        pz = min(max(pz, z0 + sz * 0.4), z1 - sz * 0.7)
        parts.append(clump(f"leaf-{i}", "foliage" if i % 2 else "foliage_dark",
                           (px, pf, pz), sz, seed + i, rough=0.32))


def _plant_floor(parts, st):
    """A large potted floor plant, its head REBUILT with the Mesh part (0398
    §3.6). `species`: fig (a trunk and a broad leafy crown), palm (a trunk and
    radiating fronds), or snake plant (upright splayed blades, no trunk)."""
    w, h = st["width_in"], st["height_in"]
    c, r = w / 2.0, w / 2.0
    seed = _plant_seed(st)
    species = st["species"]
    pot_r, pot_h = max(w * 0.3, 5.0), min(max(h * 0.24, 9.0), 20.0)
    _stack(parts, "pot", "terracotta", 0.0, c,
           [(0.0, pot_r * 0.72), (pot_h * 0.5, pot_r * 0.86), (pot_h - 1.2, pot_r),
            (pot_h, pot_r + 0.6)])
    _oval(parts, "soil", "soil", 0.0, c, pot_r - 0.8, pot_r - 0.8, pot_h - 1.0,
          pot_h + 0.1, n=12)
    pin = _plant_ring(0.0, c, r, 16)                  # pins the width footprint
    if species == "snake":
        top = h * 0.98
        crown = _plant_ring(0.0, c, r * 0.45, 16)       # a shallow domed crown
        parts.append(frustum("spread", "foliage_dark", pin, top - r * 0.2, crown, top))
        nb = 9
        for i in range(nb):                           # flat blades splayed upward
            ang = 2.0 * math.pi * i / nb
            tx, tf = r * 0.72 * math.cos(ang), c + r * 0.72 * math.sin(ang)
            base = (r * 0.06 * math.cos(ang), c + r * 0.06 * math.sin(ang), pot_h)
            parts.append(rod(f"blade-{i}", "foliage" if i % 2 else "foliage_dark",
                             base, (tx, tf, top), 1.3, sides=4))
    elif species == "palm":
        crown = h * 0.60
        _oval(parts, "trunk", "fp_log", 0.0, c, 1.2, 1.2, pot_h, crown, n=8)
        mid = crown + (h - crown) * 0.45
        dome = _plant_ring(0.0, c, r * 0.5, 16)         # a shallow domed heart
        parts.append(frustum("spread", "foliage_dark", pin, mid - r * 0.14, dome, mid + 1.0))
        nf = 7
        for i in range(nf):
            ang = 2.0 * math.pi * i / nf
            tx, tf = r * 0.72 * math.cos(ang), c + r * 0.72 * math.sin(ang)
            parts.append(rod(f"frond-{i}", "foliage", (0.0, c, crown), (tx, tf, h - 1.5), 1.0))
            parts.append(clump(f"tip-{i}", "foliage" if i % 2 else "foliage_dark",
                               (tx * 0.85, c + (tf - c) * 0.85, h - 4.0),
                               (r * 0.28, r * 0.28, 6.0), seed + i, rough=0.22))
    else:                                             # fig
        _oval(parts, "trunk", "fp_log", 0.0, c, 0.9, 0.9, pot_h, h * 0.5, n=8)
        _foliage(parts, 0.0, c, r, h * 0.36, h, seed)


def _plant_small(parts, st):
    """A small potted plant for a table or a sill."""
    w, h = st["width_in"], st["height_in"]
    c = w / 2.0
    pot_r, pot_h = w * 0.34, h * 0.38
    _stack(parts, "pot", "terracotta", 0.0, c,
           [(0.0, pot_r * 0.75), (pot_h * 0.6, pot_r), (pot_h, pot_r + 0.3)], n=10)
    _oval(parts, "soil", "soil", 0.0, c, pot_r - 0.5, pot_r - 0.5, pot_h - 0.6,
          pot_h + 0.05, n=10)
    _foliage(parts, 0.0, c, w / 2.0, pot_h * 0.8, h, _plant_seed(st))


def _table_arrangement(parts, st):
    """Cut flowers in a glass vase; blooms and greens REBUILT as clumps (0398
    §3.6) on thin stems, a leafy collar pinning the width footprint."""
    w, h = st["width_in"], st["height_in"]
    c = w / 2.0
    seed = _plant_seed(st)
    vase_h = h * 0.5
    _stack(parts, "vase", "glass", 0.0, c,
           [(0.0, w * 0.2), (vase_h * 0.5, w * 0.26), (vase_h, w * 0.18)], n=10)
    pin = _plant_ring(0.0, c, w / 2.0, 16)
    parts.append(frustum("greens", "foliage", pin, vase_h, pin, vase_h + h * 0.1))
    blooms = ((0.0, 0.0, "art_red"), (0.3, 0.12, "art_ochre"), (-0.28, 0.2, "art_cream"),
              (0.1, -0.32, "art_red"), (-0.14, -0.26, "art_ochre"), (0.26, -0.2, "art_cream"))
    for i, (dx, df, role) in enumerate(blooms, start=1):
        px, pf = dx * w, c + df * w
        top = h - (i % 3) * h * 0.07
        parts.append(rod(f"stem-{i}", "foliage_dark", (px * 0.3, c + (pf - c) * 0.3, vase_h),
                         (px, pf, top - 1.4), 0.3, sides=4))
        parts.append(clump(f"bloom-{i}", role, (px, pf, top - 0.8),
                           (w * 0.24, w * 0.24, h * 0.12), seed + i, rough=0.3))


VASE_BRANCH = 20.0             # how far the branches stand above the lip


def _floor_vase(parts, st):
    """A tall floor vase, turned -- foot, belly, shoulder, neck and lip --
    with tall branches standing in it or not (`vase_fill`)."""
    w, h = st["width_in"], st["height_in"]
    r, c = w / 2.0, w / 2.0
    seed = _plant_seed(st)
    _stack(parts, "vase", "porcelain", 0.0, c,
           [(0.0, r * 0.5), (h * 0.08, r * 0.62), (h * 0.3, r * 0.92), (h * 0.5, r),
            (h * 0.68, r * 0.84), (h * 0.84, r * 0.52), (h * 0.95, r * 0.42), (h, r * 0.56)])
    if st["vase_fill"] == "branches":                 # tufts REBUILT as clumps (§3.6)
        for i, (dx, df, extra) in enumerate(((0.0, 0.0, 1.0), (0.3, 0.1, 0.8),
                                             (-0.26, 0.16, 0.9), (0.08, -0.3, 0.7),
                                             (-0.18, -0.22, 0.6)), start=1):
            px, pf = dx * r, c + df * r
            tip = h + VASE_BRANCH * extra
            parts.append(rod(f"branch-{i}", "fp_log", (px * 0.2, c + (pf - c) * 0.2, h * 0.9),
                             (px, pf, tip), 0.25, sides=5))
            parts.append(clump(f"tuft-{i}", "foliage_dark", (px, pf, tip - 2.0),
                               (3.6, 3.6, 4.0), seed + i, rough=0.3))


def _lattice(parts, prefix, x0, x1, f0, f1, z0, z1, cell=9.0, slat=0.75):
    """A square trellis filling a thin vertical rectangle: slats across the
    long plan direction and level rails up it, as thin boxes. The plane is thin
    in whichever of x / f is (near) degenerate."""
    along_x = abs(x1 - x0) >= abs(f1 - f0)
    lo, hi = (x0, x1) if along_x else (f0, f1)
    n = max(int(round((hi - lo) / cell)), 1)
    for i in range(1, n):
        p = lo + (hi - lo) * i / n
        if along_x:
            _add(parts, f"{prefix}-v{i}", "cabinet", p - slat, p + slat, f0, f1, z0, z1)
        else:
            _add(parts, f"{prefix}-v{i}", "cabinet", x0, x1, p - slat, p + slat, z0, z1)
    m = max(int(round((z1 - z0) / cell)), 1)
    for j in range(1, m):
        z = z0 + (z1 - z0) * j / m
        _add(parts, f"{prefix}-h{j}", "cabinet", x0, x1, f0, f1, z - slat, z + slat)


def _pergola(parts, st):
    """0397 §2 / 0398 §3.5: posts, doubled side beams, rafters across them, thin
    purlins on top, and an optional lattice on the named sides. All upright
    blocks. `attached` drops the back (f=0) posts for a wall ledger; a furnishing
    may stand under it. `rafter_spacing_in` sets how many rafters span the depth."""
    w, d, h = st["width_in"], st["depth_in"], st["height_in"]
    x0, x1 = -w / 2.0, w / 2.0
    POST, BEAM_H, RAFTER_H, PURLIN_H = 4.0, 9.0, 5.5, 2.0
    BEAM_T, RAFTER_T, PURLIN_T = 1.5, 1.5, 1.5
    rafter_z1 = h - PURLIN_H
    rafter_z0 = rafter_z1 - RAFTER_H
    beam_z1 = rafter_z0
    beam_z0 = beam_z1 - BEAM_H
    post_top = beam_z0
    # posts: four corners, front (f=d) always; back (f=0) unless attached, when a
    # ledger board takes the back beam's load against the wall instead
    place = [("post-front-l", x0, d - POST), ("post-front-r", x1 - POST, d - POST)]
    if st["attached"]:
        _add(parts, "ledger", "cabinet", x0, x1, 0.0, BEAM_T, beam_z0, beam_z1)
    else:
        place += [("post-back-l", x0, 0.0), ("post-back-r", x1 - POST, 0.0)]
    for name, px, pf in place:
        _add(parts, name, "cabinet", px, px + POST, pf, pf + POST, 0.0, post_top)
    # doubled beams down the left and right sides (run f: 0..d)
    for side, bx in (("l", x0), ("r", x1 - POST)):
        _add(parts, f"beam-{side}-out", "cabinet", bx, bx + BEAM_T, 0.0, d,
             beam_z0, beam_z1)
        _add(parts, f"beam-{side}-in", "cabinet", bx + POST - BEAM_T, bx + POST,
             0.0, d, beam_z0, beam_z1)
    # rafters across the top (run x: x0..x1), spaced along the depth
    span = max(d - RAFTER_T, 1.0)
    n = max(int(round(span / st["rafter_spacing_in"])), 1)
    for i in range(n + 1):
        f = span * i / n
        _add(parts, f"rafter-{i + 1}", "cabinet", x0, x1, f, f + RAFTER_T,
             rafter_z0, rafter_z1)
    # a few purlins on top of the rafters (run f: 0..d)
    for i in range(1, 5):
        px = x0 + (x1 - x0) * i / 5.0
        _add(parts, f"purlin-{i}", "cabinet", px - PURLIN_T / 2.0,
             px + PURLIN_T / 2.0, 0.0, d, rafter_z1, h)
    # lattice on the named sides, a valance in the top of the posts
    lat = st["lattice"]
    if lat != "none":
        lz0, lz1 = max(post_top - 36.0, post_top * 0.5), post_top
        _lattice(parts, "lat-back", x0 + POST, x1 - POST, 0.5, 2.0, lz0, lz1)
        if lat == "back_and_sides":
            _lattice(parts, "lat-left", x0 + 0.5, x0 + 2.0, POST, d - POST, lz0, lz1)
            _lattice(parts, "lat-right", x1 - 2.0, x1 - 0.5, POST, d - POST, lz0, lz1)


def _gas_grill(parts, st):
    """0397 §2.1: a firebox on a cart (or built in), a domed lid with a handle,
    a knob per burner on the front, and side shelves that extend the footprint.
    `burners` sizes the firebox; `grill_base` built_in drops the cart, wheels and
    shelves; the lid stands up when open. x is centred, f runs front from 0."""
    w, d = st["width_in"], st["depth_in"]
    burners = int(st["burners"])
    built_in = st["grill_base"] == "built_in"
    firebox = burners * 9.0 + 7.0
    shelf = 0.0 if st["grill_shelves"] == "none" else 13.0
    left = shelf if st["grill_shelves"] in ("left", "both") else 0.0
    right = shelf if st["grill_shelves"] in ("right", "both") else 0.0
    fb_x0 = -w / 2.0 + left
    fb_x1 = fb_x0 + firebox
    counter, fb_top, lid_top = 32.0, 39.0, 47.0
    f0, f1 = 0.0, d                               # the body spans the full depth
    # cart, or a built-in masonry base
    if built_in:
        _add(parts, "base", "grill", fb_x0, fb_x1, f0, f1, 0.0, counter)
    else:
        _add(parts, "cart", "grill", fb_x0 + 1.0, fb_x1 - 1.0, f0 + 2.0, f1 - 2.0,
             7.0, counter)
        for wx in (fb_x0 + 4.0, fb_x1 - 4.0):          # two casters, at the front
            _oval(parts, "wheel", "metal", wx, f1 - 3.0, 1.6, 1.6, 0.0, 6.0, n=12)
        for lx in (fb_x0 + 3.0, fb_x1 - 5.0):          # two legs, at the back
            _add(parts, "leg", "metal", lx, lx + 2.0, f0 + 2.0, f0 + 4.0, 0.0, 7.0)
    # firebox and the cooking grates on top
    _add(parts, "firebox", "grill", fb_x0, fb_x1, f0, f1, counter, fb_top)
    gx0, gx1, m = fb_x0 + 2.0, fb_x1 - 2.0, burners * 2
    for i in range(m):
        gx = gx0 + (gx1 - gx0) * i / m
        _add(parts, f"grate-{i}", "metal", gx, gx + 0.5, f0 + 2.0, f1 - 2.0,
             fb_top - 0.5, fb_top)
    # the lid: a stepped dome when closed, stood up at the back when open
    if st["lid"] == "closed":
        for i, (a, b, z0, z1) in enumerate((
                (f0, f1, fb_top, fb_top + 4.0),
                (f0 + 2.0, f1 - 2.0, fb_top + 4.0, fb_top + 6.5),
                (f0 + 4.0, f1 - 4.0, fb_top + 6.5, lid_top))):
            _add(parts, f"lid-{i}", "grill", fb_x0, fb_x1, a, b, z0, z1)
        _add(parts, "handle", "metal", fb_x0 + firebox * 0.3, fb_x1 - firebox * 0.3,
             f1 - 2.5, f1 - 1.0, fb_top + 2.0, fb_top + 3.0)
    else:
        _add(parts, "lid-open", "grill", fb_x0, fb_x1, f0, f0 + 2.0, fb_top,
             fb_top + 14.0)
        _add(parts, "handle", "metal", fb_x0 + firebox * 0.3, fb_x1 - firebox * 0.3,
             f0 + 0.5, f0 + 2.0, fb_top + 13.0, fb_top + 14.0)
    # a control knob per burner, on the front face
    kz = counter - 2.0
    for i in range(burners):
        kx = fb_x0 + firebox * (i + 0.5) / burners
        _oval(parts, f"knob-{i}", "metal", kx, f1 - 1.0, 0.9, 0.5,
              kz - 0.9, kz + 0.9, n=8)
    # side shelves, and a side burner on one of them
    sz0, sz1 = counter - 1.0, counter
    if left:
        _add(parts, "shelf-left", "grill", -w / 2.0, fb_x0, f0 + 2.0, f1 - 2.0,
             sz0, sz1)
    if right:
        _add(parts, "shelf-right", "grill", fb_x1, w / 2.0, f0 + 2.0, f1 - 2.0,
             sz0, sz1)
    if st["side_burner"] and (left or right):
        sx = (-w / 2.0 + fb_x0) / 2.0 if left else (fb_x1 + w / 2.0) / 2.0
        mf = (f0 + f1) / 2.0
        _oval(parts, "side-burner", "metal", sx, mf, 4.0, 4.0, counter,
              counter + 1.5, n=12)


def _ceiling_fan(parts, st, ceiling_in):
    """0397 §2.2: a fan hung from the room ceiling -- a thin sweep disc that
    defines the span x span footprint, the blades on it, a motor hub, a downrod
    to the canopy at the ceiling, and (with `light` kit) a glowing lens that
    makes it a real light. `downrod_in` 0 is a hugger; the blade-clearance
    advisory lives in cabinets.evaluate."""
    span = st["span_in"]
    blades = int(st["blades"])
    cx, cf, r = 0.0, span / 2.0, span / 2.0
    top = float(ceiling_in)
    blade_z = top - st["downrod_in"] - 11.0               # the blade underside
    # a very thin sweep plane whose rim reaches exactly span/2, so the footprint
    # is span x span whatever the blade count; the blades stand proud of it so
    # they, not the disc, are what the eye reads
    _oval(parts, "sweep", "blade", cx, cf, r, r, blade_z, blade_z + 0.12, n=24)
    hw = 3.2
    r0, r1 = 4.0, r - 1.0
    for i in range(blades):
        th = 2.0 * math.pi * i / blades
        c, s = math.cos(th), math.sin(th)
        quad = tuple((cx + x * c - y * s, cf + x * s + y * c)
                     for x, y in ((r0, -hw), (r1, -hw), (r1, hw), (r0, hw)))
        parts.append(Part(f"blade-{i}", "blade", quad, blade_z, blade_z + 1.1))
    _oval(parts, "motor", "fan", cx, cf, 5.0, 5.0, blade_z + 1.1, blade_z + 6.0, n=16)
    _add(parts, "downrod", "fan", cx - 0.8, cx + 0.8, cf - 0.8, cf + 0.8,
         blade_z + 6.0, top - 1.0)
    _oval(parts, "canopy", "fan", cx, cf, 3.0, 3.0, top - 1.0, top, n=12)
    if st["light"] == "kit":
        _oval(parts, "lens", "lens", cx, cf, 3.6, 3.6, blade_z - 2.0,
              blade_z + 0.3, n=16)


def _seed(st, *extra):
    """A stable int seed from a kind's state, so a clump's roughness is fixed by
    the kind and its parameters (0398 §2.2) -- the same state, the same mesh."""
    key = (st.get("model"), st.get("species"), st.get("form"), st.get("shape"),
           round(st.get("height_in", 0.0), 2), round(st.get("width_in", 0.0), 2),
           round(st.get("canopy_in", 0.0), 2)) + extra
    return abs(hash(key)) % (2 ** 31)


def _ring_pts(cx, cf, radius, n):
    """`n` (x, f) points evenly round a circle -- a ring for `frustum`."""
    return [(cx + radius * math.cos(2.0 * math.pi * i / n),
             cf + radius * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def _tree(parts, st):
    """0398 §3.1: a tree. Broadleaf -- a tapered trunk, a few leaning limbs, a
    crown of clumps in several greens. Conifer -- a short trunk and a stack of
    overlapping cones. The footprint is the canopy (`canopy_in` square)."""
    h, c = st["height_in"], st["canopy_in"]
    r = c / 2.0
    cx, cf = 0.0, r                               # centred; f spans 0..canopy
    seed = _seed(st)
    if st["species"] == "conifer":
        trunk_h = h * 0.10
        parts.append(frustum("trunk", "bark", _ring_pts(cx, cf, h * 0.018, 8),
                             0.0, _ring_pts(cx, cf, h * 0.010, 8), trunk_h))
        n = 6
        for i in range(n):
            z0 = trunk_h + (h - trunk_h) * i / n
            z1 = trunk_h + (h - trunk_h) * min(i + 1.25, n) / n
            rad = r * (1.0 - 0.85 * i / float(n))  # the bottom cone spans the canopy
            mat = "conifer" if i % 2 == 0 else "conifer_dark"
            # 16 (divisible by 4) so a ring vertex lands on each axis -> the
            # footprint is exactly canopy x canopy and its near edge is f = 0
            parts.append(frustum(f"cone-{i}", mat, _ring_pts(cx, cf, rad, 16),
                                 z0, _ring_pts(cx, cf, rad * 0.12, 16), z1))
    else:                                         # broadleaf
        trunk_h = h * 0.42
        parts.append(frustum("trunk", "bark", _ring_pts(cx, cf, h * 0.026, 8),
                             0.0, _ring_pts(cx, cf, h * 0.013, 8), trunk_h))
        # a thin canopy disc at the crown's waist pins the canopy footprint; the
        # clumps below cover it, so what reads is the blob, not the disc
        crown_waist = trunk_h + (h - trunk_h) / 2.0
        ring = _ring_pts(cx, cf, r, 16)
        parts.append(frustum("canopy", "foliage_dark", ring, crown_waist - 0.3,
                             ring, crown_waist + 0.3))
        rng = random.Random(seed)
        for i in range(5):                        # limbs leaning out into the crown
            th = 2.0 * math.pi * i / 5 + rng.random() * 0.6
            lx = cx + r * 0.35 * math.cos(th)
            lf = cf + r * 0.35 * math.sin(th)
            parts.append(rod(f"limb-{i}", "bark", (cx, cf, trunk_h * 0.65),
                             (lx, lf, trunk_h + r * 0.25), max(h * 0.007, 0.6)))
        greens = ("foliage", "foliage_dark", "leaf_light", "leaf_warm")
        crown_z = trunk_h + (h - trunk_h) / 2.0
        half = (h - trunk_h) / 2.0
        for i in range(40):                       # a crown filling a soft ellipsoid
            g = random.Random(seed + 101 + i)
            # kept inside the canopy radius (reach = rr + size/2*(1+rough) < r),
            # so the disc, not a stray clump, defines the footprint
            rr = r * (0.20 + 0.52 * g.random())
            ang = 2.0 * math.pi * g.random()
            zt = g.random() * 2.0 - 1.0
            flat = math.sqrt(max(1.0 - zt * zt, 0.0))
            px = cx + rr * flat * math.cos(ang)
            pf = cf + rr * flat * math.sin(ang)
            pz = crown_z + zt * half * 0.92
            sz = r * (0.16 + 0.12 * g.random())
            parts.append(clump(f"leaf-{i}", greens[i % 4], (px, pf, pz), sz,
                               seed + i, rough=0.32))


def _shrub(parts, st):
    """0398 §3.2: a shrub -- a few clumps, no trunk showing. `shrub_form`
    rounded (a mound) or upright. A thin base disc at the ground pins the
    width x width footprint and the clumps mound above it."""
    w, h = st["width_in"], st["height_in"]
    r = w / 2.0
    cx, cf = 0.0, r
    seed = _seed(st)
    upright = st["shrub_form"] == "upright"
    ring = _ring_pts(cx, cf, r, 16)               # z=0 disc: footprint + ground
    parts.append(frustum("base", "foliage_dark", ring, 0.0, ring, 0.6))
    greens = ("foliage", "foliage_dark", "leaf_light", "leaf_warm")
    n = 13
    for i in range(n):
        g = random.Random(seed + 7 + i)
        rr = r * (0.12 + 0.50 * g.random())
        ang = 2.0 * math.pi * g.random()
        t = g.random()
        flat = (1.0 - 0.45 * t) if upright else math.sqrt(max(1.0 - t * t, 0.0))
        px = cx + rr * flat * math.cos(ang)
        pf = cf + rr * flat * math.sin(ang)
        sz = r * (0.26 + 0.16 * g.random())
        # never dip below the ground: the base disc stays the lowest part
        pz = max(h * (0.18 + 0.72 * t), sz * 0.7)
        parts.append(clump(f"clump-{i}", greens[i % 4], (px, pf, pz), sz,
                           seed + i, rough=0.30))


def _firepit(parts, st):
    """0398 §3.4: a firepit -- a ring of stone blocks, ash, and logs (wood) or a
    burner pan (gas). `lit` adds flames (and makes it a light, via light_source).
    A thin ash disc at the ground pins the round/square footprint."""
    w, h = st["width_in"], st["height_in"]
    r = w / 2.0
    cx, cf = 0.0, r
    square = st["firepit_shape"] == "square"
    if square:                                    # a square footprint ring
        ash_ring = [(cx - r, cf - r), (cx + r, cf - r),
                    (cx + r, cf + r), (cx - r, cf + r)]
    else:
        ash_ring = _ring_pts(cx, cf, r, 16)
    parts.append(frustum("ash", "ash", ash_ring, 0.0, ash_ring, 1.5))
    # the stone ring, inside the ash pad so the pad stays the footprint-definer
    if square:                                    # a wall per side, flush to the edge
        wall = 3.0
        _add(parts, "stone-0", "stone_1", -r, r, 0.0, wall, 0.0, h)
        _add(parts, "stone-1", "stone_2", -r, r, 2.0 * r - wall, 2.0 * r, 0.0, h)
        _add(parts, "stone-2", "stone_1", -r, -r + wall, 0.0, 2.0 * r, 0.0, h)
        _add(parts, "stone-3", "stone_2", r - wall, r, 0.0, 2.0 * r, 0.0, h)
    else:                                         # 12 blocks round the circle
        br = r - 4.0
        for i in range(12):
            th = 2.0 * math.pi * i / 12
            sx, sf = cx + br * math.cos(th), cf + br * math.sin(th)
            mat = "stone_1" if i % 2 == 0 else "stone_2"
            _add(parts, f"stone-{i}", mat, sx - 2.6, sx + 2.6, sf - 2.6, sf + 2.6,
                 0.0, h)
    inner_r = r - 7.0
    if st["fuel"] == "gas":
        inner = _ring_pts(cx, cf, inner_r, 12)
        parts.append(frustum("pan", "metal", inner, 1.5, inner, 2.5))
    else:
        seed = _seed(st)
        rng = random.Random(seed)
        for i in range(4):                        # crossed logs
            th = math.pi * i / 4 + rng.random() * 0.3
            dx, dy = math.cos(th) * inner_r, math.sin(th) * inner_r
            parts.append(rod(f"log-{i}", "fp_log", (cx - dx, cf - dy, 2.5),
                             (cx + dx, cf + dy, 3.5), 1.4))
    if st["lit"]:
        seed = _seed(st, "flame")
        for i in range(5):                        # flame clumps rising from centre
            g = random.Random(seed + i)
            fx = cx + (g.random() - 0.5) * inner_r * 0.5
            ff = cf + (g.random() - 0.5) * inner_r * 0.5
            parts.append(clump(f"flame-{i}", "flame",
                               (fx, ff, h + 3.0 + i * 2.0),
                               (5.0, 5.0, 10.0 + i), seed + 50 + i, rough=0.4))


_FIXTURE_BUILDERS = {"toilet": _toilet, "bathtub": _bathtub, "shower": _shower,
                     "wet_room": _wet_room,
                     "corner_desk": _corner_desk, "armchair": _armchair,
                     "wicker_seat": _wicker_seat, "wicker_table": _wicker_table,
                     "umbrella_table": _umbrella_table, "wall_tv": _wall_tv,
                     "wall_art": _wall_art, "table_picture": _table_picture,
                     "plant_floor": _plant_floor, "plant_small": _plant_small,
                     "table_arrangement": _table_arrangement,
                     "floor_vase": _floor_vase, "picture_trio": _picture_trio,
                     "pergola": _pergola, "gas_grill": _gas_grill, "tree": _tree,
                     "shrub": _shrub, "firepit": _firepit,
                     "bookshelf": _bookshelf, "fireplace": _fireplace,
                     "grab_bar": _grab_bar, "desk": _desk,
                     "office_chair": _office_chair, "office_set": _office_set,
                     "pedal_bin": _pedal_bin, "dog_crate": _dog_crate,
                     "sofa_table": _sofa_table}


def _light(parts, st, ceiling_in):
    """A light as a simple fixture: a body, and a LENS that glows the light's
    colour. Ceiling fixtures hang from `ceiling_in`; a sconce sits on the
    wall (f = 0) at `floor_to_bottom_in`."""
    size = st["size_in"]
    r = size / 2.0
    top = float(ceiling_in)
    fx = st["fixture"]
    d = st["depth_in"]
    mid = d / 2.0
    if fx == "recessed":
        _add(parts, "trim", "fixture", -r, r, mid - r, mid + r, top - 0.4, top)
        _add(parts, "lens", "lens", -r + 0.8, r - 0.8, mid - r + 0.8, mid + r - 0.8,
             top - 0.6, top - 0.4)
    elif fx == "flush":
        _add(parts, "base", "fixture", -r, r, mid - r, mid + r, top - 1.2, top)
        _add(parts, "lens", "lens", -r + 1.0, r - 1.0, mid - r + 1.0, mid + r - 1.0,
             top - 4.5, top - 1.2)
    elif fx in ("pendant", "globe"):
        drop = max(st["drop_in"], 4.0) if fx == "pendant" else r + 2.0
        _add(parts, "canopy", "fixture", -2.5, 2.5, mid - 2.5, mid + 2.5,
             top - 1.0, top)
        _add(parts, "stem", "fixture", -0.3, 0.3, mid - 0.3, mid + 0.3,
             top - drop, top - 1.0)
        shade = size * (0.7 if fx == "pendant" else 1.0)
        if fx == "pendant":
            _add(parts, "shade", "fixture", -r, r, mid - r, mid + r,
                 top - drop - shade * 0.3, top - drop)
            _add(parts, "lens", "lens", -r + 1.0, r - 1.0, mid - r + 1.0,
                 mid + r - 1.0, top - drop - shade, top - drop - shade * 0.3)
        else:
            _add(parts, "lens", "lens", -r, r, mid - r, mid + r,
                 top - drop - size, top - drop)
    elif fx == "linear":
        w2 = d / 2.0
        _add(parts, "housing", "fixture", -r, r, mid - w2, mid + w2, top - 2.0, top)
        _add(parts, "lens", "lens", -r + 0.5, r - 0.5, mid - w2 + 0.8,
             mid + w2 - 0.8, top - 2.6, top - 2.0)
    elif fx == "table":
        # stands on a table top at `floor_to_bottom_in`; `drop_in` is the
        # lamp's own height, `size_in` its shade's width
        z0 = max(st["floor_to_bottom_in"], 0.0)
        tall = min(max(st["drop_in"], 10.0), 48.0)
        shade = tall * 0.38
        s0 = z0 + tall - shade
        _oval(parts, "lens", "lens", 0.0, mid, r, r, s0, s0 + shade * 0.4)
        _oval(parts, "lens-mid", "lens", 0.0, mid, r * 0.88, r * 0.88,
              s0 + shade * 0.4, s0 + shade * 0.75)
        _oval(parts, "lens-top", "lens", 0.0, mid, r * 0.76, r * 0.76,
              s0 + shade * 0.75, z0 + tall)
        _oval(parts, "foot", "fixture", 0.0, mid, min(r * 0.55, 3.2),
              min(r * 0.55, 3.2), z0, z0 + 0.8, n=12)
        _oval(parts, "body", "fixture", 0.0, mid, min(r * 0.38, 2.2),
              min(r * 0.38, 2.2), z0 + 0.8, z0 + (tall - shade) * 0.7, n=12)
        _oval(parts, "stem", "fixture", 0.0, mid, 0.4, 0.4,
              z0 + (tall - shade) * 0.7, s0 + shade * 0.3, n=8)
    else:                                   # sconce
        z0 = st["floor_to_bottom_in"]
        _add(parts, "backplate", "fixture", -r, r, 0.0, 0.8, z0, z0 + size * 1.6)
        _add(parts, "arm", "fixture", -0.5, 0.5, 0.8, 2.5, z0 + size * 0.7,
             z0 + size * 0.9)
        _add(parts, "lens", "lens", -r + 0.5, r - 0.5, 1.2, d, z0 + size * 0.3,
             z0 + size * 1.3)


def light_source(st, ceiling_in=96.0):
    """Where a light's light comes from, and what it is: a dict with `pos`
    (x, f, z in the cabinet frame), `colour` (r, g, b in 0..1), `lumens`,
    `kind` ("point" or "spot", a spot aims straight down) and `cone_deg`.
    None for anything that is not a light, or is switched to zero output."""
    if not st.get("on", True):      # the master switch: off emits nothing
        return None
    if st.get("type") == "fixture" and st.get("model") == "firepit":
        # 0398 §3.4: a lit firepit IS a light, as a table lamp is -- a warm
        # source just above the pit
        if not st.get("lit"):
            return None
        return {"pos": (0.0, st["width_in"] / 2.0, st["height_in"] + 6.0),
                "colour": (1.0, 0.48, 0.17), "lumens": 600.0,
                "kind": "point", "cone_deg": 180.0}
    if st.get("type") == "fixture" and st.get("model") == "ceiling_fan":
        # 0397 §2.2: a fan with the light kit IS a light, as a table lamp is
        if st.get("light") != "kit":
            return None
        z = float(ceiling_in) - st["downrod_in"] - 12.5     # just under the lens
        return {"pos": (0.0, st["span_in"] / 2.0, z),
                "colour": (1.0, 0.894, 0.749), "lumens": 1100.0,
                "kind": "spot", "cone_deg": 150.0}
    if st["lumens"] <= 0:
        return None
    if st["type"] == "light":
        parts = []
        _light(parts, st, ceiling_in)
        lens = next((p for p in parts if p.role == "lens"), None)
        if lens is None:
            return None
        x = sum(q[0] for q in lens.quad) / 4.0
        f = sum(q[1] for q in lens.quad) / 4.0
        z = lens.z0 - 0.5
    elif st["type"] == "mirror" and st["light_style"] != "none":
        parts = []
        _mirror(parts, st)
        lenses = [p for p in parts if p.role == "lens"]
        if not lenses:
            return None
        pts = [q for p in lenses for q in p.quad]
        x = sum(q[0] for q in pts) / len(pts)
        f = sum(q[1] for q in pts) / len(pts) + 2.0        # cast into the room
        z = sum((p.z0 + p.z1) / 2.0 for p in lenses) / len(lenses)
    elif st["type"] == "suspended" and st["under_light"]:
        # 0368: the strip under a ceiling cabinet, aimed at the counter below
        x, f = 0.0, st["depth_in"] / 2.0
        z = float(ceiling_in) - st["drop_in"] - st["height_in"] - 0.8
    else:
        return None
    hexa = {k: h for k, _l, h in LIGHT_COLOURS}.get(st["light_colour"], "#ffe4bf")
    rgb = tuple(int(hexa[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    spot = (st["type"] == "light" and st["beam"] == "spot"
            and st["fixture"] not in ("sconce", "table"))
    cone = 60.0 if spot else 180.0
    if st["type"] == "suspended":            # a downlight, wider than a can's
        spot, cone = True, 110.0
    return {"pos": (x, f, z), "colour": rgb,
            "lumens": float(st["lumens"]), "kind": "spot" if spot else "point",
            "cone_deg": cone}


def cabinet_parts(st, room_style=None, ceiling_in=96.0):
    """The parts of one cabinet, appliance, island or light, from a
    NORMALIZED state. `ceiling_in` is the room's ceiling, for a ceiling
    light or a cabinet hung from it; everything else ignores it."""
    parts = []
    style = door_style_of(st, room_style)
    kind = st["type"]
    if kind == "light":
        _light(parts, st, ceiling_in)
    elif kind == "fixture":
        if st["model"] == "ceiling_fan":          # 0397 §2.2: needs the ceiling
            _ceiling_fan(parts, st, ceiling_in)
        else:
            _FIXTURE_BUILDERS[st["model"]](parts, st)
        if st.get("wall_mounted"):
            parts = _moved(parts, dz=max(st["floor_to_bottom_in"], 0.0))
    elif kind == "island":
        _island(parts, st, style)
    elif kind == "appliance":
        _appliance(parts, st)
        if st.get("wall_mounted"):
            parts = _moved(parts, dz=max(st["floor_to_bottom_in"], 0.0))
    elif kind == "wall":
        _wall(parts, st, style)
    elif kind == "tall":
        _tall(parts, st, style)
    elif kind == "corner_base":
        _corner(parts, st, style)
    elif kind == "mirror":
        _mirror(parts, st, style)
    elif kind == "kitchen_desk":
        _kitchen_desk(parts, st, style)
    elif kind == "corner_wall":
        _corner_wall(parts, st, style)
    elif kind == "suspended":
        _suspended(parts, st, style, ceiling_in)
    else:
        _base_like(parts, st, style)
    return parts


def trade_code(st):
    """The catalog code a supplier would use: B33, SB36, W3030, U2484."""
    w = st["width_in"]
    width = str(int(w)) if abs(w - round(w)) < 1e-6 else f"{w:g}"
    h = int(round(st["height_in"]))
    kind = st["type"]
    if kind == "wall":
        return f"W{width}{h}"
    if kind == "tall":
        return f"U{width}{h}"
    if kind == "sink_base":
        return f"SB{width}"
    if kind == "corner_base":
        return {"blind": "BBC", "l_shape": "LS", "diagonal": "DCB"}[
            st["corner_type"]] + width
    if kind == "base":
        return ("DB" if st["front"] == "drawers" else "B") + width
    if kind == "island":
        return "+".join(code for code, _w, _k, _o in island_slots(st))
    if kind == "corner_wall":
        return {"l_shape": "WLS", "diagonal": "DCW"}[st["corner_type"]] + f"{width}{h}"
    if kind == "kitchen_desk":
        return f"KD{width}"
    return ""
