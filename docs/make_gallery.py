"""Regenerate the feature gallery under docs/gallery/ (and the hero
docs/screenshot.png).

Builds one demo plan and captures a framed window shot per feature, plus a
few dialog shots.  Run with:  python docs/make_gallery.py
"""
import html
import math
import os
import subprocess
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QFont, QPixmap, QTextCursor
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QVBoxLayout,
                             QWidget)

import FloorPlanner as FP
from floorplanner.export import fp2pdf
from floorplanner.annotations import (  # not re-exported by the package
    DatumItem, DimensionItem, LeaderItem, TextAnnotationItem, sync_annotation_visibility,
)
from floorplanner.vertex import Vertex

os.environ.setdefault("QT_QPA_FONTDIR", str(FP.FONT_DIR))
app = QApplication([])
app.setApplicationName(FP.APP_NAME)      # so About shows the real config path
FP.load_fonts()
app.setFont(QFont(FP.FONT_FAMILY, 10))
GALLERY = os.path.join("docs", "gallery")
os.makedirs(GALLERY, exist_ok=True)
KEEP = Qt.AspectRatioMode.KeepAspectRatio


def frame(win, name, rect=None, palette=None, select=None, tool=None,
          size=(1500, 950)):
    """Save a full-window shot of `win`, with the canvas fit to `rect`
    (scene coords) or zoom-fit when None."""
    win.resize(*size)
    win.show()
    app.processEvents()
    if palette is not None:
        names = [g["name"] for g in FP.furnishing_groups()]
        if palette in names:
            win.furn_palette.setCurrentIndex(names.index(palette))
    if tool is not None:
        win.set_tool(tool)
    win.scene.clearSelection()
    for it in select or []:
        it.setSelected(True)
    app.processEvents()
    if rect is None:
        win.zoom_fit()
    else:
        win.view.fitInView(QRectF(*rect), KEEP)
    app.processEvents()
    path = os.path.join(GALLERY, f"{name}.png")
    win.grab().save(path)
    print("saved", path)
    return path


def shot_widget(w, name, size=None):
    if size:
        w.resize(*size)
    w.show()
    app.processEvents()
    path = os.path.join(GALLERY, f"{name}.png")
    w.grab().save(path)
    print("saved", path)
    w.close()


# ---------------------------------------------------------------------------
# Build the demo plan
# ---------------------------------------------------------------------------
def build():
    FP.SETTINGS["cost_per_sqft"] = 225.0
    win = FP.MainWindow()
    sc = win.scene
    W = [((0, 0), (480, 0), "exterior"), ((480, 0), (480, 336), "exterior"),
         ((480, 336), (0, 336), "exterior"), ((0, 336), (0, 0), "exterior"),
         ((192, 0), (192, 192), "interior"), ((0, 192), (192, 192), "interior"),
         ((96, 192), (96, 336), "interior"),
         ((480, 48), (744, 48), "exterior"), ((744, 48), (744, 336),
                                              "exterior"),
         ((480, 336), (744, 336), "exterior"),
         ((192, 336), (192, 576), "exterior"),
         ((192, 576), (480, 576), "exterior"),
         ((480, 576), (480, 336), "exterior")]
    walls = [FP.WallItem(QPointF(*p1), QPointF(*p2), t) for p1, p2, t in W]
    for w in walls:
        sc.addItem(w)
    FP.rebuild_all_walls(sc)

    def wall_at(p1, p2):
        for w in walls:
            if (w.p1 - QPointF(*p1)).manhattanLength() < 1 and \
               (w.p2 - QPointF(*p2)).manhattanLength() < 1:
                return w
        raise LookupError((p1, p2))

    def opening(w, kind, code, s, door_type="LH", swing=None):
        op = FP.OpeningItem(w, kind, code, s)
        op.door_type = door_type
        if swing is not None:
            op.swing = swing
        w.openings.append(op)
        w.rebuild()

    opening(wall_at((192, 0), (192, 192)), "door", "3280", 156)
    opening(wall_at((0, 192), (192, 192)), "door", "2880", 48)
    opening(wall_at((96, 192), (96, 336)), "door", "2880", 72, "RH")
    opening(wall_at((480, 0), (480, 336)), "door", "3280", 180)
    opening(wall_at((480, 336), (0, 336)), "door", "3680", 144, "FRENCH")
    opening(wall_at((0, 0), (480, 0)), "window", "3648", 96)
    opening(wall_at((0, 0), (480, 0)), "window", "3648", 320)
    opening(wall_at((0, 336), (0, 0)), "window", "4848", 168)
    opening(wall_at((192, 576), (480, 576)), "window", "9648", 96)
    opening(wall_at((192, 576), (480, 576)), "window", "9648", 200)
    opening(wall_at((480, 336), (744, 336)), "door", "19284", 132,
            "GARAGE-2", swing=-1)

    rooms = {}

    def room(name, anchor, rtype="", dims=False):
        res = FP.detect_room(sc, QPointF(*anchor))
        r = FP.RoomItem(name, QPointF(*anchor), res[0], res[1], corners=res[2])
        if rtype:
            r.properties["room_type"] = rtype
        r.show_dims = dims
        sc.addItem(r)
        FP.bind_room_walls(sc, r)
        rooms[name] = r
        return r

    room("Bedroom", (96, 96), "Bedroom", dims=True)
    room("Bath", (48, 264), "Bathroom")
    room("Shop", (144, 264), "Shop")
    room("Living Room", (336, 168), "Living Room")
    room("Garage", (612, 192), "Garage")
    room("Sunroom", (336, 456), "Sunroom")

    F = [("bed_queen", (96, 78), 0), ("nightstand", (38, 26), 0),
         ("nightstand", (154, 26), 0), ("dresser", (120, 176), 180),
         ("bathtub", (20, 300), 0), ("toilet", (60, 212), 180),
         ("vanity", (62, 320), 180),
         ("table_saw", (144, 240), 0), ("toolchest", (150, 318), 0),
         ("sofa", (320, 44), 0), ("coffee_table", (320, 102), 0),
         ("armchair", (236, 90), 75), ("tv_stand", (320, 160), 180),
         ("large_tv", (320, 151), 0),            # flat screen above the console
         ("gas_fireplace", (264, 10), 0),        # fireplace on the north wall
         ("dining_table", (404, 250), 90),
         ("dining_chair", (366, 228), 270), ("dining_chair", (366, 272), 270),
         ("dining_chair", (442, 228), 90), ("dining_chair", (442, 272), 90),
         ("buffet", (404, 327), 180),            # sideboard on the south wall
         ("hutch", (468, 250), 90),              # china hutch on the east wall
         ("refrigerator", (456, 60), 90),
         ("suv", (560, 200), 0), ("bicycle", (706, 110), 0),
         ("garden_tractor", (650, 215), 0),      # tractor parked by the car
         ("workbench", (620, 70), 0), ("trashcan", (718, 310), 0),
         ("whirlpool", (428, 522), 0), ("lounge_chair", (222, 480), 0),
         ("lounge_chair", (258, 480), 0),
         ("gas_furnace", (506, 100), 0), ("gas_water_heater", (506, 146), 0),
         ("electric_panel", (500, 64), 90), ("well_pump", (520, 250), 0),
         ("car_charger", (700, 252), 0)]
    prices = {"sofa": 1200, "dining_table": 900, "refrigerator": 2400,
              "bed_queen": 1500, "suv": 38000, "gas_furnace": 3200}
    items = {}
    for kind, pos, rot in F:
        it = FP.FurnishingItem(kind, QPointF(*pos), rot)
        it.price = float(prices.get(kind, 0))
        sc.addItem(it)
        items.setdefault(kind, []).append(it)

    umb = FP.FurnishingItem("umbrella_table", QPointF(348, 460), 0)
    sc.addItem(umb)
    grp = FP.GroupItem()
    sc.addItem(grp)
    for it in [umb] + items["lounge_chair"]:
        grp.adopt(it)
    gc = grp.childrenBoundingRect().center()
    grp._begin_rotation(QPointF(gc.x() + 100, gc.y()))
    ang = math.radians(22)
    grp._apply_rotation(QPointF(gc.x() + 100 * math.cos(ang),
                                gc.y() + 100 * math.sin(ang)), False)
    grp._finish_rotation()

    stair = FP.make_furnishing("stairs", QPointF(250, 250), 0)
    sc.addItem(stair)
    sc.addItem(FP.make_furnishing("elevator", QPointF(650, 288), 0))
    win._update_totals()
    win._commit_if_changed()
    return win, dict(rooms=rooms, items=items, group=grp, stair=stair)


def build_open_wall():
    """A small separate plan with one room whose right-bottom side is open."""
    win = FP.MainWindow()
    sc = win.scene
    for a, b in [((0, 0), (216, 0)), ((216, 0), (216, 168)),
                 ((216, 168), (0, 168)), ((0, 168), (0, 0))]:
        sc.addItem(FP.WallItem(QPointF(*a), QPointF(*b), "interior"))
    FP.rebuild_all_walls(sc)
    res = FP.detect_room(sc, QPointF(108, 84))
    r = FP.RoomItem("Great Room", QPointF(108, 84), res[0], res[1],
                    corners=res[2])
    sc.addItem(r)
    FP.bind_room_walls(sc, r)
    bottom = next(w for w in r.walls
                  if abs(w.p1.y() - 168) < 1 and abs(w.p2.y() - 168) < 1)
    FP.detach_wall_from_room(sc, bottom)
    # leave the right half open: DETACH the end onto a fresh corner, so the
    # room's outline stays put and the vacated stretch reads as an open edge
    attr = "p1" if abs(bottom.p1.x() - 216) < 1 else "p2"
    bottom.set_end_vertex(attr, Vertex.at(QPointF(108, 168)))
    bottom.rebuild()
    FP.rebuild_all_walls(sc)
    win._update_totals()
    return win, bottom


def build_coincident_door():
    """Two adjacent rooms that each own their own wall on the shared boundary
    (coincident party walls) with one door between them -- the plain wall
    opens for it, so there's a single clean door, never two stacked."""
    win = FP.MainWindow()
    sc = win.scene
    for a, b in [((0, 0), (144, 0)), ((144, 0), (144, 120)),
                 ((144, 120), (0, 120)), ((0, 120), (0, 0))]:
        sc.addItem(FP.WallItem(QPointF(*a), QPointF(*b), "interior"))
    FP.rebuild_all_walls(sc)
    res = FP.detect_room(sc, QPointF(72, 60))
    kit = FP.RoomItem("Kitchen", QPointF(72, 60), res[0], res[1],
                      corners=res[2])
    kit.properties["room_type"] = "Kitchen"
    sc.addItem(kit)
    FP.bind_room_walls(sc, kit)
    shared = next(w for w in kit.walls
                  if abs(w.p1.x() - 144) < 1 and abs(w.p2.x() - 144) < 1)
    door = FP.OpeningItem(shared, "door", "3280", 60)
    shared.openings.append(door)
    FP.rebuild_all_walls(sc)
    for a, b in [((144, 0), (288, 0)), ((288, 0), (288, 120)),
                 ((288, 120), (144, 120))]:       # reuse the shared wall
        sc.addItem(FP.WallItem(QPointF(*a), QPointF(*b), "interior"))
    FP.rebuild_all_walls(sc)
    res = FP.detect_room(sc, QPointF(216, 60))
    din = FP.RoomItem("Dining", QPointF(216, 60), res[0], res[1],
                      corners=res[2])
    din.properties["room_type"] = "Dining Room"
    sc.addItem(din)
    FP.bind_room_walls(sc, din)                    # synthesizes its own copy
    win._update_totals()
    return win


def build_bathroom():
    """A master bath laid out with the two luxury walk-in showers (glass and
    tiled) plus a toilet and vanity, all at true scale."""
    win = FP.MainWindow()
    sc = win.scene
    for a, b in [((0, 0), (168, 0)), ((168, 0), (168, 108)),
                 ((168, 108), (0, 108)), ((0, 108), (0, 0))]:
        sc.addItem(FP.WallItem(QPointF(*a), QPointF(*b), "interior"))
    FP.rebuild_all_walls(sc)
    res = FP.detect_room(sc, QPointF(84, 54))
    r = FP.RoomItem("Master Bath", QPointF(84, 54), res[0], res[1],
                    corners=res[2])
    r.properties["room_type"] = "Bathroom"
    r.label_offset = QPointF(0, 24)                # clear of the showers
    sc.addItem(r)
    FP.bind_room_walls(sc, r)
    for kind, pos, rot in [("glass_shower", (40, 30), 0),
                           ("walk_in_shower", (128, 31), 0),
                           ("toilet", (24, 92), 0),
                           ("vanity_48", (108, 95), 0)]:   # double-vanity base
        sc.addItem(FP.FurnishingItem(kind, QPointF(*pos), rot))
    win._update_totals()
    return win


def build_kitchen():
    """A kitchen with a run of standard base cabinets (door bases, sink base,
    drawer base, corner lazy-susan), dashed wall cabinets above, a centre
    island with cabinets, and tall pantry cabinets -- all at true scale."""
    win = FP.MainWindow()
    sc = win.scene
    for a, b in [((0, 0), (192, 0)), ((192, 0), (192, 156)),
                 ((192, 156), (0, 156)), ((0, 156), (0, 0))]:
        sc.addItem(FP.WallItem(QPointF(*a), QPointF(*b), "interior"))
    FP.rebuild_all_walls(sc)
    res = FP.detect_room(sc, QPointF(96, 78))
    r = FP.RoomItem("Kitchen", QPointF(96, 78), res[0], res[1],
                    corners=res[2])
    r.properties["room_type"] = "Kitchen"
    r.label_offset = QPointF(60, 56)
    sc.addItem(r)
    FP.bind_room_walls(sc, r)
    units = [("corner_base_36", (18, 18), 0),      # base run along the back
             ("base_cab_36", (54, 12), 0), ("sink_base_36", (90, 12), 0),
             ("drawer_base_18", (117, 12), 0), ("base_cab_24", (138, 12), 0),
             ("wall_cab_36", (54, 6), 0),          # dashed wall cabinets above
             ("wall_cab_30", (90, 6), 0), ("wall_cab_24", (138, 6), 0),
             ("kitchen_island", (96, 84), 0),      # centre island w/ cabinets
             ("pantry_18", (15, 132), 0),          # tall pantry row
             ("pantry_24", (48, 132), 0), ("pantry_36", (93, 132), 0)]
    for kind, pos, rot in units:
        sc.addItem(FP.FurnishingItem(kind, QPointF(*pos), rot))
    win._update_totals()
    return win


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------
win, h = build()
rooms, items, group, stair = h["rooms"], h["items"], h["group"], h["stair"]
# the item callouts (0264: on whenever a plan opens) are a layer of their own;
# the classic frames show the plan without them, frame 19 shows them on
FP.SETTINGS["show_callouts"] = False

# 1. overview (also the README hero)
frame(win, "01-overview", palette="All", tool=FP.TOOL_SELECT)
win.grab().save("docs/screenshot.png")
print("saved docs/screenshot.png")

# 2. furnishings library at true scale + palette
frame(win, "02-furnishings", rect=(186, -16, 320, 360), palette="All")

# 3. doors & windows (front wall windows + double garage door)
frame(win, "03-doors-windows", rect=(360, 280, 400, 130), palette="All")

# 4. rooms: areas + dimension arrows on the bedroom
frame(win, "04-rooms", rect=(-16, -16, 230, 230), palette="All")

# 5. stairs (Framing) close-up
stair.setSelected(True)
frame(win, "05-stairs",
      rect=tuple(stair.sceneBoundingRect().adjusted(-90, -50, 150, 50)
                 .getRect()),
      palette="Framing", select=[stair])

# 6. groups + rotation (sunroom umbrella set, tilted selection box)
frame(win, "06-groups-rotation", rect=(196, 412, 300, 176), palette="Sunroom",
      select=[group])

# 7. HVAC equipment in the garage
frame(win, "07-hvac", rect=(486, 44, 270, 300), palette="HVAC")

# 8. open walls (separate small plan)
ow_win, ow_wall = build_open_wall()
frame(ow_win, "08-open-walls", rect=(-40, -40, 296, 248), palette="All",
      select=[ow_wall], size=(1100, 850))
ow_win.close()

# 9. coincident party wall opens for one door (no stacking)
cd_win = build_coincident_door()
frame(cd_win, "09-coincident-door", rect=(-36, -36, 360, 192), palette="All",
      tool=FP.TOOL_SELECT, size=(1100, 800))
cd_win.close()

# 10. bathroom fixtures: the glass and tiled luxury walk-in showers
bath_win = build_bathroom()
frame(bath_win, "10-bathroom", rect=(-30, -30, 228, 168), palette="Bathroom",
      tool=FP.TOOL_SELECT, size=(1100, 850))
bath_win.close()

# 11. kitchen cabinets: base cabinet run + tall pantry cabinets
kit_win = build_kitchen()
frame(kit_win, "11-kitchen", rect=(-24, -24, 240, 204), palette="Kitchen",
      tool=FP.TOOL_SELECT, size=(1100, 850))
kit_win.close()

# --- dialogs ----------------------------------------------------------------
# 12. total inventory table (Excel-ready)
rows = FP.total_inventory_rows(win.scene)
shot_widget(FP.InventoryDialog("Inventory — Total", FP.TOTAL_INV_HEADERS,
                               rows), "12-inventory", size=(560, 360))

# 13. AI furnishing-price dialog
shot_widget(FP.AIPricingDialog(), "13-ai-pricing", size=(640, 560))

# 14. Help → About (where files are stored)
shot_widget(FP.AboutDialog(), "14-about", size=(520, 320))


# 15. headless macro driver: a macro in, a rendered canvas snapshot out
def build_macro_demo():
    """Run a small macro through the in-app hook and render the result, the
    same way the fp_macro.py driver does headlessly."""
    macro = (
        "WALL 0 0 252 0 ext   WALL 252 0 252 180 ext\n"
        "WALL 252 180 0 180 ext   WALL 0 180 0 0 ext\n"
        "ROOM Studio 126 90   DOOR 126 0 3280   WINDOW 252 90 4848\n"
        "PLACE bed_queen 66 66 90   PLACE dresser 210 22 0\n"
        "PLACE sofa 168 150 0   PLACE armchair 60 150 0"
    )
    mwin = FP.MainWindow()
    mwin.prepare_headless()
    result = mwin.run_macro(macro)
    tmp = os.path.join(GALLERY, "_macro_tmp.png")
    mwin.export_canvas(tmp, scale=2.5)
    pm = QPixmap(tmp)
    os.remove(tmp)
    mwin.close()
    return macro, result, pm


def macro_widget(macro, result, pm):
    """Compose a 'macro in -> visualization out' card for the gallery."""
    c = result["counts"]
    summary = (
        '{ "ok": %s, "steps": %d,\n'
        '  "counts": { "walls": %d, "rooms": %d,\n'
        '              "furnishings": %d } }' % (
            "true" if result["ok"] else "false", result["steps"],
            c["walls"], c["rooms"], c["furnishings"]))
    term_html = (
        "<pre style=\"font-family:'DejaVu Sans Mono'; font-size:12px; "
        "margin:0; color:#e6e6e6;\">"
        "<span style='color:#8ae234;'>$ python fp_macro.py --svg studio.svg "
        "--out studio.json \\<br>&nbsp;&nbsp;&nbsp;&nbsp;--macro \"</span>"
        f"{html.escape(macro)}"
        "<span style='color:#8ae234;'>\"</span><br><br>"
        f"<span style='color:#aab2c0;'>{html.escape(summary)}</span>"
        "</pre>"
    )
    w = QWidget()
    w.setStyleSheet("background:#ffffff;")
    outer = QVBoxLayout(w)
    title = QLabel("Headless macro driver  ·  fp_macro.py")
    title.setStyleSheet("font-size:18px; font-weight:bold; color:#1f2937;"
                        " padding:6px 2px;")
    outer.addWidget(title)
    row = QHBoxLayout()
    term = QLabel(term_html)
    term.setStyleSheet("background:#1e1e2e; border-radius:8px; padding:14px;")
    term.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    term.setFixedWidth(548)
    row.addWidget(term)
    right = QVBoxLayout()
    img = QLabel()
    img.setPixmap(pm.scaledToWidth(
        512, Qt.TransformationMode.SmoothTransformation))
    img.setStyleSheet("background:#ffffff; border:1px solid #cbd2dc;"
                      " border-radius:8px; padding:8px;")
    img.setAlignment(Qt.AlignmentFlag.AlignCenter)
    cap = QLabel("Rendered canvas snapshot — studio.svg / .png")
    cap.setStyleSheet("color:#6b7280; font-size:12px; padding-top:6px;")
    cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
    right.addWidget(img)
    right.addWidget(cap)
    row.addLayout(right)
    outer.addLayout(row)
    return w


_m_macro, _m_result, _m_pm = build_macro_demo()
shot_widget(macro_widget(_m_macro, _m_result, _m_pm), "15-macro-driver",
            size=(1150, 560))

# 16. macro recorder / debugger window (Macro ▸ Record / Debug…)
rec = FP.MacroRecorderDialog(win)
rec.edit.setPlainText(
    "E DRAG 0 0 252 0\n"
    "E DRAG 252 0 252 180\n"
    "E DRAG 252 180 0 180\n"
    "E DRAG 0 180 0 0\n"
    "R ROOM Studio 126 90\n"
    "W WINDOW 252 90 4848\n"
    'PUP 252 90 DOWN ENTER BACKSPACE TYPE "4466" ENTER\n'
    "PLACE bed_queen 66 66 90\n"
    "PLACE sofa 168 150 0")
rec.status_lbl.setText("Stopped.  Select macro text and Replay, or Save As….")
# select the PUP line so the Replay button reads as enabled in the shot
rec.edit.moveCursor(QTextCursor.MoveOperation.Start)
rec.edit.find('PUP 252 90 DOWN ENTER BACKSPACE TYPE "4466" ENTER')
rec._sync_buttons()
shot_widget(rec, "16-macro-recorder", size=(600, 440))



# --- roofs, annotations, 3D (0273) -------------------------------------------
def build_roofs(win):
    """Three roof forms on the demo house: a gable over the main block with
    a dormer on its south slope (the DORMER macro command builds the dormer
    the way the Dormer tool does, no dialog), a HIP over the garage, and a
    SHED over the sunroom. Returns the main roof."""
    sc = win.scene
    main = FP.RoofItem(QPointF(-12, 168), QPointF(492, 168),
                       eaves_h_in=96.0, ridge_h_in=156.0, overhang_in=12.0,
                       gable=[True, True], span_in=168.0, marker_end=1)
    sc.addItem(main)
    garage = FP.RoofItem(QPointF(480, 192), QPointF(756, 192),
                         eaves_h_in=96.0, ridge_h_in=138.0, overhang_in=12.0,
                         gable=[False, False], span_in=144.0, marker_end=1,
                         hip_run_in=[60.0, 60.0])
    sc.addItem(garage)
    # a shed: the ridge is its HIGH edge, on the house wall; the one plane
    # falls to the left of the ridge's direction (south here), its span the
    # depth to the eaves line and its overhang past that (0262's recipe)
    sun = FP.RoofItem(QPointF(180, 336), QPointF(492, 336),
                      eaves_h_in=84.0, ridge_h_in=120.0, overhang_in=[12.0, 0.0],
                      gable=[True, True], span_in=[240.0, 0.0], marker_end=1,
                      form="shed")
    sc.addItem(sun)
    win._set_show_roofs(True)
    win._set_edit_roofs(True)
    res = win.run_macro("DORMER 300 300 72 116 140")
    assert res["ok"], res["errors"]
    win._commit_if_changed()
    return main


def build_gazebo():
    """An octagonal gazebo: an exterior deck 12 ft across the flats, a post at
    each corner, and an eight-sided PYRAMID ROOF over it (a Framing furnishing).
    The plan draws the polygon wall line, the hips running up to the apex, and
    the eave overhang past the wall."""
    from floorplanner.parametric import pyramid_geometry as pg
    centre, inradius, sides = (240.0, 240.0), 72.0, 8
    st = {"sides": sides, "inradius_in": inradius, "eaves_bind": "manual",
          "eaves_h_in": 96.0, "pitch_12": 10.0, "overhang_in": 12.0, "weld": "auto"}
    corners = [pg.to_plan(centre, 0.0, v) for v in pg.wall_polygon(st)]
    verts = [{"id": f"gv{i}", "level": "L1", "x": round(x, 3), "y": round(y, 3)}
             for i, (x, y) in enumerate(corners)]
    room = {"id": "gazebo", "level": "L1", "name": "Gazebo", "category": "exterior",
            "outline": [{"v": f"gv{i}"} for i in range(sides)],
            "placement": {"state": "floating"}}
    posts = [{"id": f"gpost{i}", "level": "L1", "kind": "post",
              "pos": [round(x, 3), round(y, 3)], "rotation": 0.0}
             for i, (x, y) in enumerate(corners)]
    pyramid = {"id": "groof", "level": "L1", "kind": "pyramid_roof",
               "pos": [centre[0], centre[1]], "rotation": 0.0, "state": st}
    doc = {"format": "floorplanner-design", "version": 6, "units": "inches",
           "levels": [{"id": "L1", "name": "Main", "elevation_in": 0.0,
                       "height_in": 96.0}],
           "vertices": verts, "walls": [], "rooms": [room],
           "furnishings": posts + [pyramid]}
    gwin = FP.MainWindow()
    gwin.open_document(doc, interactive=False)
    gwin._set_show_roofs(True)
    gwin._set_edit_roofs(True)
    for it in gwin.scene.items():                 # clear the label of the apex
        if isinstance(it, FP.RoomItem) and it.name == "Gazebo":
            it.label_offset = QPointF(0, 54)
            it.update()
    return gwin


def build_landscape():
    """The 0398 planting on the Mesh part: a hedge border, a broadleaf and a
    conifer tree, rounded and upright shrubs, a lit firepit, and the four
    rebuilt potted plants/vases -- a garden for the 3D view."""
    furn = []

    def f(fid, kind, x, y, state=None):
        d = {"id": fid, "level": "L1", "kind": kind,
             "pos": [float(x), float(y)], "rotation": 0.0}
        if state:
            d["state"] = state
        furn.append(d)

    f("lt1", "tree", 150, 170, {"species": "broadleaf", "height_in": 300.0, "canopy_in": 190.0})
    f("lt2", "tree", 560, 180, {"species": "conifer", "height_in": 360.0, "canopy_in": 150.0})
    f("ls1", "shrub", 300, 470, {"shrub_form": "rounded"})
    f("ls2", "shrub", 390, 470, {"shrub_form": "upright"})
    f("lfp", "firepit", 350, 330, {"fuel": "wood", "lit": True})
    f("lp1", "plant_floor", 110, 600, {"species": "fig"})
    f("lp2", "plant_floor", 180, 600, {"species": "palm"})
    f("lp3", "plant_floor", 250, 600, {"species": "snake"})
    f("lp4", "floor_vase", 320, 600)
    f("lp5", "table_arrangement", 400, 600)
    vx = [("lhv0", -60, 60), ("lhv1", 700, 60), ("lhv2", 700, 540)]
    verts = [{"id": i, "level": "L1", "x": float(x), "y": float(y)} for i, x, y in vx]
    walls = [{"id": "lh1", "level": "L1", "v1": "lhv0", "v2": "lhv1", "type": "hedge"},
             {"id": "lh2", "level": "L1", "v1": "lhv1", "v2": "lhv2", "type": "hedge"}]
    doc = {"format": "floorplanner-design", "version": 6, "units": "inches",
           "levels": [{"id": "L1", "name": "Garden", "elevation_in": 0.0, "height_in": 96.0}],
           "vertices": verts, "walls": walls, "rooms": [], "furnishings": furn}
    lwin = FP.MainWindow()
    lwin.open_document(doc, interactive=False)
    return lwin


main_roof = build_roofs(win)

# 17. roofs: the three forms, the dormer, the grips (Roof > Edit roof on)
frame(win, "17-roofs", rect=(-40, -40, 820, 640), palette="All",
      select=[main_roof], tool=FP.TOOL_SELECT)

# 18. the End-On dialog: the section the roof's parameters edit
shot_widget(FP.RoofEndOnDialog(main_roof, win), "18-roof-end-on", size=(980, 620))

# 19. annotations: a text, a measure (selected: its four knobs), a leader,
#     the datum, and the item callouts in their one font and colour
FP.SETTINGS["show_callouts"] = True
win._set_edit_roofs(False)
win._set_show_roofs(False)
rooms["Bedroom"].show_dims = False          # the room's own arrows would compete
rooms["Bedroom"].update()
sc = win.scene
sc.addItem(TextAnnotationItem(QPointF(16, -40), "NORTH ELEVATION  -  bedroom wing"))
dim = DimensionItem(QPointF(0, 0), QPointF(192, 0), offset_in=-30.0)
sc.addItem(dim)
sc.addItem(DimensionItem(QPointF(0, 0), QPointF(0, 192), offset_in=30.0))
sc.addItem(LeaderItem(QPointF(120, 176), QPointF(236, 150), "Dresser: relocate under window"))
sc.addItem(DatumItem(QPointF(0, 192)))
sync_annotation_visibility(sc)
frame(win, "19-annotations", rect=(-70, -70, 340, 300), palette="All",
      select=[dim], tool=FP.TOOL_SELECT)
FP.SETTINGS["show_callouts"] = False
rooms["Bedroom"].show_dims = True

# 22. a pyramid roof (gazebo): the polygon wall line, the hips to the apex and
#     the eave overhang -- a Framing furnishing over a bump-out (0367)
gazebo_win = build_gazebo()
FP.SETTINGS["show_callouts"] = False          # match the other plan frames
sync_annotation_visibility(gazebo_win.scene)
frame(gazebo_win, "22-pyramid-gazebo", rect=(140, 140, 200, 200), palette="All",
      tool=FP.TOOL_SELECT)

# 20. the 3D view: the same demo plan, rendered by the Qt Quick 3D viewer
#     (fp3dq --shot, in its own process on the windows platform: Quick 3D
#     needs a real GPU surface, which the offscreen platform does not give)
win._set_show_roofs(True)
tmp = os.path.join(tempfile.gettempdir(), "fp_gallery_demo.json")
win.save_path(tmp)
shot = os.path.join(GALLERY, "20-3d-view.png")
env = dict(os.environ, QT_QPA_PLATFORM="windows")
res = subprocess.run([sys.executable, "-m", "floorplanner.viewer.fp3dq", tmp,
                      "--shot", shot, "--yaw", "35", "--pitch", "-22",
                      "--zoom", "1.15", "--fov", "28", "--shot-delay", "1500"],
                     env=env, capture_output=True, text=True, timeout=180)
if res.returncode != 0 or not os.path.exists(shot):
    print("3D shot FAILED:", res.stdout[-400:], res.stderr[-400:])
    sys.exit(1)
print("saved", shot)
os.remove(tmp)

# 21. the LANDSCAPE: the new 0398 planting kinds -- a hedge border, broadleaf +
#     conifer trees, shrubs, a lit firepit, and the rebuilt potted plants --
#     rendered in the Qt Quick 3D view (fp3dq --shot, windows platform as above)
land_win = build_landscape()
tmpl = os.path.join(tempfile.gettempdir(), "fp_gallery_landscape.json")
land_win.save_path(tmpl)
shotl = os.path.join(GALLERY, "21-landscape.png")
res = subprocess.run([sys.executable, "-m", "floorplanner.viewer.fp3dq", tmpl,
                      "--shot", shotl, "--yaw", "35", "--pitch", "-18",
                      "--zoom", "1.1", "--fov", "30", "--shot-delay", "1500"],
                     env=env, capture_output=True, text=True, timeout=180)
if res.returncode != 0 or not os.path.exists(shotl):
    print("landscape 3D shot FAILED:", res.stdout[-400:], res.stderr[-400:])
    sys.exit(1)
print("saved", shotl)
os.remove(tmpl)

# 23. the PDF export sheet: the demo plan exported to the architect's transmittal
#     PDF and rasterised with QtPdf -- furnishings as their real catalog symbols
#     (0405), walls FUSED at every junction (0409), the stair drawn from real
#     geometry with its UP arrow + break line (0407/0408); partitions and
#     furniture labels omitted, as the transmittal is structure
pdf_win, _ = build()
pdf_doc = pdf_win.design_document()
tmpp = os.path.join(tempfile.gettempdir(), "fp_gallery_export.pdf")
pdf_meta = {"title": "FLOORPLANNER DEMO — MAIN FLOOR",
            "subtitle": "transmittal to the architect", "author": "FloorPlanner",
            "assembly_note": "", "dim_note": ""}
fp2pdf.convert(pdf_doc, tmpp, pdf_meta, include_furnishings=True)
qpdf = QPdfDocument(None)
qpdf.load(tmpp)
if qpdf.status() != QPdfDocument.Status.Ready or qpdf.pageCount() < 1:
    print("PDF export shot FAILED: status", qpdf.status())
    sys.exit(1)
pts = qpdf.pagePointSize(0)
dpi = 130.0
img = qpdf.render(0, QSize(round(pts.width() * dpi / 72.0),
                           round(pts.height() * dpi / 72.0)))
shotp = os.path.join(GALLERY, "23-pdf-export.png")
if img.isNull() or not img.save(shotp):
    print("PDF export shot FAILED: render/save")
    sys.exit(1)
print("saved", shotp)
qpdf.close()
del qpdf
try:                                          # QtPdf may still hold the handle
    os.remove(tmpp)
except OSError:
    pass

print("gallery complete")
