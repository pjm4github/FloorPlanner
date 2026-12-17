"""The plan canvas (PlanView) and the furnishing palette widgets."""
import math

from PyQt6 import sip  # noqa: F401
from PyQt6.QtCore import *  # noqa: F401
from PyQt6.QtGui import *  # noqa: F401
from PyQt6.QtWidgets import *  # noqa: F401

from floorplanner.config import *  # noqa: F401
from floorplanner.geometry import *  # noqa: F401
from floorplanner.catalog import *  # noqa: F401
from floorplanner.walls import *  # noqa: F401
from floorplanner.rooms import *  # noqa: F401
from floorplanner.rooms import _wall_endpoints_match  # star skips underscores
from floorplanner.roofs import (
    RoofEndMarkerItem, RoofGripItem, RoofItem, eaves_spans_per_side,
)
from floorplanner.roofs import (  # R5b: the Dormer tool; R6.b: the hold
    DORMER_MIN_SPAN_IN, MIN_RIDGE_LEN_IN, dormer_defaults, hold_roof_clips, hold_rooms,
    host_roof_at, snap_to_trace, upslope_direction,
)
from floorplanner.items import *  # noqa: F401
from floorplanner.items import _hit_rank  # ranked click-cycle order (not in *)
from floorplanner.annotations import (  # 0263: the Annotation, Measure and Datum tools; 0270: Leader
    MEASURE_SNAP_IN, DatumItem, DimensionItem, LeaderItem, TextAnnotationItem, datum_on, nearest_datum,
)


class FurnishingList(QListWidget):
    """One palette section: an icon grid of furnishing symbols; drag a
    symbol onto the plan to place it at true scale."""

    def __init__(self, specs, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(52, 52))
        self.setGridSize(QSize(88, 92))
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setDragEnabled(True)
        self.setWordWrap(True)
        self.setSpacing(2)
        for spec in specs:
            it = QListWidgetItem(self._icon(spec), spec["name"])
            it.setData(Qt.ItemDataRole.UserRole, spec["id"])
            it.setToolTip(self._tooltip(spec))
            self.addItem(it)

    @staticmethod
    def _tooltip(spec) -> str:
        t = (f'{spec["name"]} — {fmt_in(spec["width_in"])} × '
             f'{fmt_in(spec["depth_in"])}  ({spec["category"]})')
        price = float(spec.get("price", 0.0) or 0.0)
        if price > 0:
            t += f'  ·  ${price:,.0f}'
        return t

    def refresh_tooltips(self):
        """Re-read each item's price from the live catalog (after an AI
        price update) and rebuild its tooltip."""
        for row in range(self.count()):
            it = self.item(row)
            spec = furnishing_spec(it.data(Qt.ItemDataRole.UserRole))
            if spec is not None:
                it.setToolTip(self._tooltip(spec))

    @staticmethod
    def _icon(spec) -> QIcon:
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        r = furnishing_renderer(spec["id"])
        if r is not None:
            w, d = spec["width_in"], spec["depth_in"]
            s = 56.0 / max(w, d)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r.render(p, QRectF((64 - w * s) / 2, (64 - d * s) / 2,
                               w * s, d * s))
            p.end()
        return QIcon(pm)

    def startDrag(self, actions):
        it = self.currentItem()
        kind = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not kind:
            return
        mime = QMimeData()
        mime.setData(FURN_MIME, str(kind).encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pm = it.icon().pixmap(48, 48)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)


def _project_on_wall(wall, p: QPointF) -> QPointF:
    """`p` projected onto `wall`'s centreline (0263: a measure with both
    ends on one wall runs parallel to it)."""
    dx, dy = wall.p2.x() - wall.p1.x(), wall.p2.y() - wall.p1.y()
    ln2 = dx * dx + dy * dy
    if ln2 < 1e-9:
        return QPointF(wall.p1)
    t = ((p.x() - wall.p1.x()) * dx + (p.y() - wall.p1.y()) * dy) / ln2
    return QPointF(wall.p1.x() + dx * t, wall.p1.y() + dy * t)


def _nearest_jamb(scene, p: QPointF, tol: float):
    """0263: the nearest opening jamb (an opening's end on its wall's
    centreline) within `tol` -- `(point, wall)` or None. Openings on the
    active floor only, like the wall snaps."""
    best, best_d = None, tol
    if scene is None:
        return None
    for it in scene.items():
        if not isinstance(it, WallItem) or it.floor != active_floor():
            continue
        for op in it.openings:
            for s in (op.s - op.width / 2.0, op.s + op.width / 2.0):
                q = it.point_at(s)
                d = math.hypot(q.x() - p.x(), q.y() - p.y())
                if d < best_d:
                    best, best_d = (QPointF(q), it), d
    return best


class FurnishingPalette(QToolBox):
    """Right-hand palette: one expandable tab per room group from
    assets/furnishings/groups.json (a furnishing may appear in several
    groups).  Clicking a tab expands that section; "All" — the whole
    library — is the section open by default."""

    def __init__(self, parent=None):
        super().__init__(parent)
        all_index = 0
        for i, group in enumerate(furnishing_groups()):
            lst = FurnishingList(group["specs"], self)
            self.addItem(lst, f'{group["name"]}  ({len(group["specs"])})')
            if group["name"].lower() == "all":
                all_index = i
        self.setCurrentIndex(all_index)

    def refresh_prices(self):
        """Refresh every section's tooltips after an AI price update."""
        for i in range(self.count()):
            w = self.widget(i)
            if isinstance(w, FurnishingList):
                w.refresh_tooltips()


class PlanView(QGraphicsView):
    def __init__(self, scene, win):
        super().__init__(scene)
        self.win = win
        self.setAcceptDrops(True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        # 0279 (0275 sec5 step 4, his word "repaint only on what changed"):
        # each frame repaints the regions items report as changed, not the
        # whole viewport; every item paints inside its own boundingRect
        # (docs/evidence/0275-drag-timing/bounds_audit.py), and a gesture's
        # release repaints everything once (`hold_rooms(..., False)`), so a
        # paint that depends on ANOTHER item (a roof's trace on the rooms, a
        # wall's dashes on the roofs) is never left stale past the gesture
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setMouseTracking(True)
        self._panning = False
        self._pan_last = None
        self._temp_wall = None
        self._temp_roof = None            # ridge being dragged, or None
        self._temp_dim = None             # 0263: a measure being dragged, or None
        self._temp_leader = None          # 0270: a leader being dragged, or None
        self._dim_walls = (None, None)    # ...and the wall each end snapped to
        self._roof_awaiting_eaves = None  # ridge fixed, awaiting the eaves pick
        self._temp_dormer = None          # R5b: dormer being dragged, or None
        self._dormer_dragged = False
        self._last_scene = None           # last mouse position (paste target)
        self._rubber = None               # Ctrl+drag selection rubber band
        self._rubber_origin = None
        self._img_mode = None             # None | "calibrate" | "crop"
        self._img_ref = None              # the ReferenceImageItem being edited
        self._calib_pts = []              # collected calibration points
        self._crop_start = None           # crop rubber-band start (scene)
        # click-cycle (Alt+click) through items stacked under one point, so an
        # item buried under others -- a dormer under its own minted walls, or
        # under a raised room's walls -- can be reached and selected (2026-11-07)
        self._cycle_vp = None             # last Alt-click viewport point
        self._cycle_ids = None            # the stacked candidate ids there
        self._cycle_i = 0
        # 0397 R1: the Paving tool gathers a centreline (or an apron ring) click
        # by click, a dashed preview tracking the cursor; a double-click or Enter
        # finishes the run, Esc clears it.
        self._paving_pts = []
        self._temp_paving = None
        self._paving_spec = None
        # coalesce a wheel burst into one zoom/repaint -- high-res wheels and
        # trackpads emit dozens of wheelEvents per physical notch; with a full
        # viewport repaint per event a large plan stalls for seconds.
        self._zoom_accum = 0
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.setInterval(16)  # ~one 60 Hz frame
        self._zoom_timer.timeout.connect(self._apply_zoom)

    # -- reference-image (PNG import) modes ----------------------------------
    def start_image_calibrate(self, item):
        self._img_mode, self._img_ref, self._calib_pts = "calibrate", item, []
        self.win.status("Calibrate: click two points a known distance apart "
                        "on the image (Esc to cancel).")

    def start_image_crop(self, item):
        self._img_mode, self._img_ref = "crop", item
        self._crop_start = None
        self.win.status("Crop: drag a rectangle over the area to keep "
                        "(Esc to cancel).")

    def _end_image_mode(self):
        self._img_mode = self._img_ref = self._crop_start = None
        self._calib_pts = []
        if self._rubber is not None:
            self._rubber.hide()

    # -- zoom ------------------------------------------------------------------
    def wheelEvent(self, e):
        delta = e.angleDelta().y()
        if delta == 0:
            return
        # accumulate; apply once on the next frame so a burst of events is a
        # single scale() + repaint instead of one full repaint per event.
        self._zoom_accum += delta
        if not self._zoom_timer.isActive():
            self._zoom_timer.start()
        e.accept()

    def _apply_zoom(self):
        delta, self._zoom_accum = self._zoom_accum, 0
        if delta == 0:
            return
        factor = 1.0015 ** delta
        cur = self.transform().m11()
        target = max(0.03, min(40.0, cur * factor))
        if target == cur:
            return
        self.scale(target / cur, target / cur)

    # -- background grid --------------------------------------------------------
    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor(252, 252, 250))
        lod = max(self.transform().m11(), 1e-6)

        def vgrid(step, pen):
            painter.setPen(pen)
            x = math.floor(rect.left() / step) * step
            while x <= rect.right():
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                x += step
            y = math.floor(rect.top() / step) * step
            while y <= rect.bottom():
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
                y += step

        if lod > 0.22:
            vgrid(GRID_MINOR, QPen(QColor(234, 237, 241), 0))
        if lod > 0.05:
            vgrid(GRID_MAJOR, QPen(QColor(206, 213, 221), 0))

        # canvas outline (size from File > Settings…; default 100' x 70')
        painter.setPen(QPen(QColor(150, 158, 170), 0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(canvas_rect())

        # foot labels along the major grid
        if lod > 0.08:
            f = QFont()
            f.setPixelSize(max(2, int(11.0 / lod)))
            painter.setFont(f)
            painter.setPen(QPen(QColor(160, 166, 176), 0))
            x = math.floor(rect.left() / GRID_MAJOR) * GRID_MAJOR
            ytop = rect.top() + 14.0 / lod
            while x <= rect.right():
                painter.drawText(QPointF(x + 2.0 / lod, ytop), f"{int(x // 12)}'")
                x += GRID_MAJOR
            y = math.floor(rect.top() / GRID_MAJOR) * GRID_MAJOR
            xleft = rect.left() + 3.0 / lod
            while y <= rect.bottom():
                painter.drawText(QPointF(xleft, y - 2.0 / lod), f"{int(y // 12)}'")
                y += GRID_MAJOR

    # -- snapping helpers ---------------------------------------------------------
    def _snap_start(self, sp: QPointF) -> QPointF:
        # A6 (0207-report.md): SCENE-SPACE, never divided by the zoom -- where
        # a wall starts is committed geometry (defect 13's ruling), and it
        # used to start on a wall end 32in away at 0.25x and on the grid at
        # 2x. A wall end within the gesture's 3in reach is caught, on the
        # grid or off it; further away the press lands on the grid. (It
        # was 9in toward an off-grid end until 0210-report.md: one reach
        # for every pull.)
        q = nearest_wall_endpoint(self.scene(), sp, GESTURE_WELD_IN + 1e-6)
        if q is not None:
            return q
        hit = nearest_wall_body(self.scene(), sp, GESTURE_WELD_IN, exact=True)
        if hit is not None:
            return self._grid_snap_t_junction(*hit)
        return wall_snap(sp)

    def _measure_snap(self, sp: QPointF):
        """0263: where a measure's end lands -- `(point, wall)`: the datum,
        a corner (wall end), an opening's jamb, a wall's centreline (with
        the wall, so a measure with both ends on one wall runs along it),
        else the grid. The reach is one grid step (`MEASURE_SNAP_IN`), in
        scene inches: a measure's end must land ON the item, and a quick
        gesture lands near it."""
        reach = MEASURE_SNAP_IN + 1e-6
        q = nearest_datum(self.scene(), sp, reach)
        if q is not None:
            return q, None
        q = nearest_wall_endpoint(self.scene(), sp, reach)
        if q is not None:
            return q, None
        jamb = _nearest_jamb(self.scene(), sp, reach)
        if jamb is not None:
            return jamb
        hit = nearest_wall_body(self.scene(), sp, reach, exact=True)
        if hit is not None:
            # on the wall's line, and on the grid ALONG it (0070 sec3: on the
            # grid, never by it -- the wall tool's own T-junction rule)
            return self._grid_snap_t_junction(*hit), hit[0]
        return wall_snap(sp), None

    @staticmethod
    def _grid_snap_t_junction(wall, q: QPointF) -> QPointF:
        """0070-ruling.md sec3/sec5: `q` is the raw geometric projection of
        the click onto `wall`'s centreline -- exactly on the host's line,
        but never rounded to the grid, so a fresh wall started against an
        existing wall's body (a T-junction) silently inherited whatever
        fraction the click happened to land on and no later operation could
        remove it (this was the FIRST bad step the bisect named, identical
        with weld/coalesce on or off -- the seed is here, not in
        normalisation). Snap the position ALONG the host to the grid,
        leaving the coordinate ACROSS it untouched so the point stays
        exactly on the host's line. Only for an axis-aligned host: a
        diagonal wall has no single grid position to round the point onto,
        so it is returned unchanged, same as before this fix."""
        dx, dy = wall.p2.x() - wall.p1.x(), wall.p2.y() - wall.p1.y()
        if abs(dy) < 1e-6:                          # horizontal host
            return QPointF(wall_snap_len(q.x()), q.y())
        if abs(dx) < 1e-6:                          # vertical host
            return QPointF(q.x(), wall_snap_len(q.y()))
        return q

    def _align_to_wall(self, exclude, pt, horizontal) -> QPointF:
        """Snap the drawn endpoint's free coordinate (x when horizontal, y
        when vertical) to the projected line of a nearby OPEN-ENDED wall (a
        dangling end), so the new wall lines up with it while staying H/V.
        Fully-joined walls are ignored, and any gap is left as-is -- nothing
        auto-grows; the user extends to meet by hand."""
        sc = self.scene()
        if sc is None:
            return pt
        active = active_floor()
        # A6: scene-space (it was `16 / zoom` -- the same drawn end landed at
        # x=402 at 0.25x and x=426 at 2x) and 3in, the one reach of every
        # gesture pull (0210-report.md). `base` is already on the grid, so
        # an on-grid line is either under it or a full step away; only an
        # off-grid line can sit inside the reach, and then the end goes to it.
        tol = WALL_PROJECT_STICK + 1e-6
        base = pt.x() if horizontal else pt.y()
        best, bestd = None, tol
        for w in sc.items():
            if not isinstance(w, WallItem) or w is exclude or w.floor != active:
                continue                          # align only to the active floor
            for end in (w.p1, w.p2):
                if not wall_endpoint_open(sc, end, ignore=(w, exclude), floor=active):
                    continue
                c = end.x() if horizontal else end.y()
                # NEARBY means nearby (0210-report.md): the wall itself must
                # pass within WALL_PROJECT_NEAR of where the end would land --
                # the same limit, measured the same way, as the end drag's
                # stick. Without it ANY open-ended wall in the plan pulled,
                # however far off along its line: on the check plan a wall
                # 7ft away took an end from 5ft-6 to 5ft-3 1/4.
                land = QPointF(c, pt.y()) if horizontal else QPointF(pt.x(), c)
                if dist_point_segment(land, w.p1, w.p2) > WALL_PROJECT_NEAR:
                    continue
                d = abs(base - c)
                if d < bestd:
                    bestd, best = d, c
        if best is None:
            return pt
        return QPointF(best, pt.y()) if horizontal else QPointF(pt.x(), best)

    def _wall_end_point(self, wall, sp, mods) -> QPointF:
        dx, dy = sp.x() - wall.p1.x(), sp.y() - wall.p1.y()
        if math.hypot(dx, dy) < 1e-6:
            return QPointF(wall.p1)
        if mods & Qt.KeyboardModifier.ShiftModifier:
            # A6 (0207 sec4.2): Shift means UNCONSTRAINED -- the cursor itself,
            # no grid, any angle. It used to mean "free angle, on the grid".
            return QPointF(sp)
        if mods & Qt.KeyboardModifier.ControlModifier:
            # fixed angular increments off the anchor (SETTINGS['rotate_snap_deg'],
            # default 15deg) -- same formula WallItem._angle_snapped_target uses
            # for a re-angle DRAG on an existing wall's end; this is the DRAW
            # gesture's own copy, anchored at wall.p1 instead of self._anchor.
            step = math.radians(max(1.0, SETTINGS.get("rotate_snap_deg", 15.0)))
            ang = round(math.atan2(dy, dx) / step) * step
            length = max(MIN_WALL_LEN, wall_snap_len(math.hypot(dx, dy)))
            return QPointF(wall.p1.x() + math.cos(ang) * length,
                           wall.p1.y() + math.sin(ang) * length)
        ang = math.atan2(dy, dx)              # orthogonal from the anchor
        a = round(ang / (math.pi / 2)) * (math.pi / 2)
        horizontal = abs(math.cos(a)) > 0.5
        # A6 (0207 sec4.1): the end LANDS on the grid -- its own coordinate
        # along the axis is what is rounded, not the length from the anchor,
        # so a wall drawn from an off-grid corner still ends on the grid
        # (the corner it started from is not moved).
        ca, sa = round(math.cos(a)), round(math.sin(a))
        origin = wall.p1.x() * ca + wall.p1.y() * sa
        proj = wall_snap_landing(origin, dx * ca + dy * sa)
        pt = QPointF(wall.p1.x() + ca * proj, wall.p1.y() + sa * proj)
        # align the endpoint with the nearest orthogonal wall, staying H/V
        return self._align_to_wall(wall, pt, horizontal)

    def _make_named_room(self, sp, name, res):
        """Create a named room at sp from a detection result; the Room tool
        is one-shot, so it reverts to Select unless it was Ctrl-set sticky."""
        path, area, corners = res
        name = unique_room_name(self.scene(), name)
        room = RoomItem(name, grid_snap(sp), path, area, corners=corners)
        self.scene().addItem(room)
        bind_room_walls(self.scene(), room)   # fuse the enclosing walls in
        room.raise_to_front()
        if self.win._recorder is not None:
            # record the name the user typed so replay needs no dialog
            self.win._recorder.on_room(name, room.anchor)
        if not self.win._room_sticky:
            self.win.set_tool(TOOL_SELECT)
        return room

    # -- mouse / tools ----------------------------------------------------------
    # -- hit resolution (D53) --------------------------------------------------
    # Two questions, written down rather than inferred from `itemAt(...) is
    # None`. That expression had been STANDING IN for both, and they are not
    # the same: "which item did the user mean" and "is there anything here at
    # all" diverge the moment a room's shape covers its region.
    def hit(self, pos):
        """The item the user MEANT at a VIEWPORT point, by type priority.

        Candidates come from `QGraphicsView.items(pos)`, which is how Qt's own
        `itemAt` asks: a 1x1 PIXEL RECT, not an exact point. That matters and
        was measured -- a viewport coordinate is an integer, so mapping it to
        the scene and testing an exact point lands a fraction off a wall's edge
        and reports blank canvas over a wall. Five wall-drag tests failed on
        exactly that before this used the view's own query.
        """
        return best_by_priority(self.items(pos))

    def blank(self, pos) -> bool:
        """True when NO item of any type is under a VIEWPORT point."""
        return not self.items(pos)

    def _band_may_start(self, pos) -> bool:
        """May a Ctrl+drag start a selection band here?

        A REFUTED PREMISE, not a compromise -- and it is recorded that way
        because the two read differently to whoever changes this next.

        The ruling was: "an explicit modifier gesture should never depend on
        what happens to sit under the press point." Sound in general. FALSE
        HERE, and the premise it rests on is what fails: **CTRL IS ALREADY AN
        ITEM-LEVEL MODIFIER IN THIS APPLICATION** -- it is the label-only nudge
        on a room's label, and it drives the wall corner-drags. An unconditional
        Ctrl band eats gestures older than this record, because the press never
        reaches those items at all. Six tests said so before any reasoning did:
        `test_room_label_ctrl_drag_nudges_label`,
        `test_a_dragged_end_near_a_jamb_snaps_to_it`,
        `test_dragging_an_end_into_a_doorway_names_the_doorway_at_release`,
        `test_closing_gap_refuses_and_relocks`, and two macro replays.

        WHAT THE RULING WAS FOR IS KEPT WHOLE: the band was blocked by
        `itemAt(pos) is None`, so once a room's shape covered its region you
        could never start one from inside a room. That is exactly what this
        allows. The band starts on blank canvas and over a room's REGION; it
        does not start on a room's LABEL (the room's own handle) or on any
        other item, whose ctrl gestures are older than this record.
        """
        target = self.hit(pos)
        if target is None:
            return True
        if isinstance(target, RoomItem):
            item_pt = target.mapFromScene(self.mapToScene(pos))
            return not target._label_rect().contains(item_pt)
        return False

    _CYCLE_PX = 14                    # Alt+clicks within this count as "same spot"
    #: forgiving on purpose: a person clicking "the same spot" twice moves the
    #: cursor several pixels between clicks, and a radius too tight (4px was) made
    #: every Alt+click restart at the top of the stack, so the cycle never
    #: advanced to the item beneath -- the dormer under its wall never arrived
    #: (his report, 2026-11-07). Matched to the roof marker's own 14px hit.

    def _stacked_targets(self, pos):
        """Every SELECTABLE top-level item under a viewport point, in a STABLE
        priority order (`_hit_rank`, then identity) -- independent of z, so the
        order a click-cycle walks does not change as lifting churns z. A child
        (a roof grip, an opening) resolves to its top-level parent (the roof,
        the wall), so the stack is the real objects, not their handles."""
        seen, out = set(), []
        for it in self.items(pos):
            top = it
            while top.parentItem() is not None:
                top = top.parentItem()
            if id(top) in seen:
                continue
            if not (top.flags()
                    & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable):
                continue
            seen.add(id(top))
            out.append(top)
        out.sort(key=lambda it: (_hit_rank(it), id(it)))
        return out

    def _cycle_select(self, pos):
        """Alt+click selection cycling. The first click takes the top item; a
        repeat click at the same point advances to the next down and LIFTS it
        above the others there, so a buried item can be reached. Returns True
        when it selected something (nothing selectable -> False, fall through)."""
        cands = self._stacked_targets(pos)
        if not cands:
            self._cycle_vp = None
            return False
        ids = tuple(id(c) for c in cands)
        repeat = (self._cycle_vp is not None and ids == self._cycle_ids
                  and abs(pos.x() - self._cycle_vp.x()) <= self._CYCLE_PX
                  and abs(pos.y() - self._cycle_vp.y()) <= self._CYCLE_PX)
        self._cycle_i = (self._cycle_i + 1) % len(cands) if repeat else 0
        self._cycle_vp, self._cycle_ids = QPoint(pos), ids
        chosen = cands[self._cycle_i]
        top_z = max(c.zValue() for c in cands)      # lift above the rest here
        if chosen.zValue() <= top_z:
            chosen.setZValue(top_z + 1.0)
        sc = self.scene()
        if sc is not None:
            sc.clearSelection()
        chosen.setSelected(True)
        self._announce_cycle(chosen, self._cycle_i, len(cands))
        return True

    def _announce_cycle(self, item, i, n):
        from floorplanner.roofs import RoofItem
        hint = ""
        if isinstance(item, RoofItem):
            hint = (" -- double-click it or right-click for Edit dormer"
                    if item.is_dormer()
                    else " -- double-click it or right-click for Roof parameters")
        self.win.status(f"Selected {self._describe(item)} ({i + 1} of {n})"
                        f"{hint}. Alt+click again to cycle.")

    def _describe(self, item):
        from floorplanner.rooms import RoomItem
        from floorplanner.roofs import RoofItem
        from floorplanner.walls import WallItem
        if isinstance(item, RoofItem):
            return "dormer" if item.is_dormer() else "roof"
        if isinstance(item, WallItem):
            return f"{item.wall_type} wall"
        if isinstance(item, RoomItem):
            return f"room {item.name}" if getattr(item, "name", None) else "room"
        return type(item).__name__

    def mousePressEvent(self, e):
        # 0279: a left button down on the plan holds the rooms for the roof
        # traces and the wall dashes until it comes up (roofs.hold_rooms)
        if e.button() == Qt.MouseButton.LeftButton:
            hold_rooms(self.scene(), True)
        self._mouse_press(e)

    def mouseReleaseEvent(self, e):
        try:
            self._mouse_release(e)
        finally:
            if e.button() == Qt.MouseButton.LeftButton:
                hold_rooms(self.scene(), False)    # ...and repaints, once

    def _mouse_press(self, e):
        pos = e.position().toPoint()
        sp = self.mapToScene(pos)
        tool = self.win.tool

        if self._img_mode is not None \
                and e.button() == Qt.MouseButton.LeftButton:
            if self._img_mode == "calibrate":
                self._calib_pts.append(QPointF(sp))
                if len(self._calib_pts) == 2:
                    self.win._finish_calibrate(
                        self._img_ref, self._calib_pts)
                    self._end_image_mode()
                e.accept()
                return
            if self._img_mode == "crop":
                self._crop_start = QPointF(sp)
                e.accept()
                return

        if e.button() == Qt.MouseButton.MiddleButton:
            self._panning, self._pan_last = True, pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            e.accept()
            return

        if e.button() == Qt.MouseButton.LeftButton:
            # Ctrl+drag: rubber-band that ADDS to the selection set.
            #
            # UNCONDITIONAL since D53 (ruled 2026-08-08). It used to require
            # `itemAt(pos) is None`, so an explicit modifier gesture depended
            # on what happened to sit under the press point -- incidental all
            # along, and untenable once a room's shape covers its region, since
            # the band could then never be started from inside a room.
            #
            # THE CTRL-CLICK HALF IS SETTLED AT RELEASE, not here, because this
            # ruling and D53(b) ("ctrl-click toggles membership") would
            # otherwise contradict: starting a band on every ctrl-press means
            # the press never reaches the item. A band that never grew past a
            # few pixels WAS a click, and `mouseReleaseEvent` treats it as one.
            if (tool == TOOL_SELECT
                    and e.modifiers() & Qt.KeyboardModifier.ControlModifier
                    and self._band_may_start(pos)):
                # ARM the band; do not SHOW one yet. The widget appears on
                # the first move (`mouseMoveEvent`), for two reasons:
                #   * a ctrl-CLICK must not flash a one-pixel rubber band, and
                #     under D53 every ctrl-press arms this gesture, so clicks
                #     now come through here constantly;
                #   * `QRubberBand.show()` on an OFFSCREEN viewport takes the
                #     process down -- measured 2026-08-08, and PRE-EXISTING:
                #     a ctrl-click on empty canvas crashes identically at
                #     `a1172be`, which is why no headless test has ever covered
                #     this gesture. Deferring the show is what makes the
                #     ctrl-click half testable at all.
                self._rubber_origin = pos
                e.accept()
                return
            if (tool == TOOL_SELECT
                    and e.modifiers() & Qt.KeyboardModifier.AltModifier):
                # CLICK-CYCLE (his report 2026-11-07: a wall drawn over a dormer
                # on L2 blocks reaching it -- a raised room's walls and the
                # dormer's own minted walls sit above the roof's grips, which
                # appear only once the roof is selected, so selection can never
                # start). Alt+click selects the topmost selectable item under the
                # point; Alt+click AGAIN at the same spot cycles to the next one
                # down and LIFTS it, so the buried dormer can be reached and
                # selected -- its grips then appear and its doors open it.
                if self._cycle_select(pos):
                    e.accept()
                    return
            if tool == TOOL_PAVING:
                # 0397 R1: collect a centreline / apron point; double-click or
                # Enter finishes, Esc clears
                if self._paving_spec is not None:
                    self.paving_add_point(wall_snap(sp))
                e.accept()
                return
            if tool == TOOL_TEXT:
                # 0263: a text at the click; the dialog asks for it
                text, ok = QInputDialog.getText(self, "Annotation", "Text:")
                if ok and text.strip():
                    item = TextAnnotationItem(wall_snap(sp), text.strip())
                    self.scene().addItem(item)
                    self.win.status("Annotation placed. Drag it to move it; "
                                    "double-click to edit it.")
                    if self.win._recorder is not None:
                        # the dialog's text rides in one TEXT token (0270)
                        self.win._recorder.on_text(text.strip(), item.pos())
                e.accept()
                return
            if tool == TOOL_DATUM:
                # one per level: placing another moves it
                p = self._measure_snap(sp)[0]
                d = datum_on(self.scene(), active_floor())
                if d is None:
                    self.scene().addItem(DatumItem(p))
                else:
                    d.setPos(p)
                self.win.status("Datum placed. The Measure tool snaps to it.")
                if self.win._recorder is not None:
                    self.win._recorder.on_datum(p)            # one DATUM token (0270)
                self.win.set_tool(TOOL_SELECT)
                e.accept()
                return
            if tool == TOOL_CAMERA:
                # 0313: drop a viewpoint; aim it with its handle, double-click
                # it (or right-click -> Open elevation) for the wall's elevation
                from floorplanner.cameras import CameraItem
                cam = CameraItem(sp)
                self.scene().addItem(cam)
                if not getattr(self.win, "_cameras_visible", True):
                    cam.setVisible(False)
                self.win.status("Camera placed. Drag the round handle to aim it; "
                                "double-click it for the elevation.")
                self.win.set_tool(TOOL_SELECT)
                e.accept()
                return
            if tool == TOOL_MEASURE:
                p, w = self._measure_snap(sp)
                item = DimensionItem(p, p)
                self.scene().addItem(item)
                self._temp_dim = item
                self._dim_walls = (w, None)
                e.accept()
                return
            if tool == TOOL_LEADER:
                # 0270: the arrow's point snaps as a measure's end does; the
                # drag puts the text; the release asks for it
                p, _ = self._measure_snap(sp)
                item = LeaderItem(p, p, "")
                self.scene().addItem(item)
                self._temp_leader = item
                e.accept()
                return
            if tool in (TOOL_WALL_EXT, TOOL_WALL_INT):
                p = self._snap_start(sp)
                wt = "exterior" if tool == TOOL_WALL_EXT else "interior"
                w = WallItem(p, p, wt)
                w._drawing = True
                self.scene().addItem(w)
                self._temp_wall = w
                e.accept()
                return
            if tool == TOOL_DOOR:
                self._place_opening(sp, "door")
                e.accept()
                return
            if tool == TOOL_WINDOW:
                self._place_opening(sp, "window")
                e.accept()
                return
            if tool == TOOL_ROOM:
                res = detect_room(self.scene(), sp)
                if res is None:
                    QMessageBox.information(
                        self, "Room",
                        "Click inside an area completely enclosed by walls.")
                else:
                    name, ok = QInputDialog.getText(self, "Room name", "Name:")
                    if ok and name.strip():
                        self._make_named_room(sp, name.strip(), res)
                e.accept()
                return
            if tool == TOOL_ROOF_DORMER:
                # R5b (0191-ruling.md sec2): its own tool. Press on a roof
                # plane -- the roof whose drawn territory holds the point
                # is the host -- snapped onto the host's clip trace (the
                # placement map) when within reach; the ridge runs
                # up-slope by default; the drag sets the width.
                self.win._set_show_roofs(True)
                self.win._set_edit_roofs(True)
                for it in self.scene().items(sp):
                    if isinstance(it, (RoofGripItem, RoofEndMarkerItem)):
                        break             # a grip/marker press keeps its meaning
                else:
                    host = host_roof_at(self.scene(), sp, active_floor())
                    if host is None:
                        # R6.c: a roof of another level may be drawn here
                        # (R6.a's covering roof); it cannot host from this
                        # level, and the refusal says where it lives
                        other = next(
                            (rf for rf in self.scene().items()
                             if isinstance(rf, RoofItem) and rf.isVisible()
                             and rf.floor != active_floor()
                             and host_roof_at(self.scene(), sp, rf.floor) is rf),
                            None)
                        if other is not None:
                            self.win.status(
                                f"Dormer: the roof here is on level "
                                f"'{other.floor}' -- switch to that level to "
                                "put a dormer on it.")
                        else:
                            self.win.status("Dormer: press on a roof plane -- the "
                                            "orange clip trace is where the face "
                                            "goes (Esc cancels).")
                        e.accept()
                        return
                    if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        # Build Dormer: one Shift+click near the host's ridge
                        # builds a whole gable dormer down to the eaves, its
                        # cheeks at the host's pitch, no drag and no dialog
                        # (its own helper derives every value from the point).
                        self._build_dormer_auto(host, wall_snap(sp))
                        e.accept()
                        return
                    p = wall_snap(sp)                 # the box's anchor corner, on the grid
                    u = upslope_direction(host, p)
                    if u is None:
                        self.win.status("Dormer: press on a roof SLOPE, not "
                                        "on the ridge line.")
                        e.accept()
                        return
                    ax, ay, _, _ = host._axis()       # ALONG the ridge = the width axis
                    eaves_h, slope = dormer_defaults(self.scene(), host, p, active_floor())
                    item = RoofItem(p, QPointF(p.x() + u[0] * MIN_RIDGE_LEN_IN,
                                               p.y() + u[1] * MIN_RIDGE_LEN_IN),
                                    eaves_h_in=eaves_h,
                                    ridge_h_in=eaves_h + DORMER_MIN_SPAN_IN * slope,
                                    overhang_in=0.0, gable=[True, True],
                                    span_in=DORMER_MIN_SPAN_IN, marker_end=0,
                                    host=host)
                    # the dormer's floor is where it is DRAWN (the storey its
                    # gable occupies), not the host's -- the host may be a level
                    # down (2026-11); its geometry anchors to the host in 3D
                    item.floor = active_floor()
                    hold_roof_clips(self.scene(), True)   # R6.b: once, at release
                    self.scene().addItem(item)
                    self._temp_dormer = item
                    self._dormer_dragged = False
                    # 0462 (Patrick 2026-12-17): the press is ONE corner of the
                    # dormer's footprint BOX; the drag sets the opposite corner.
                    # Width runs along the ridge, depth up the slope, and the apex
                    # is nailed to the host surface so the dormer always stands
                    # (see mouseMoveEvent's dormer branch).
                    self._dormer_start = p
                    self._dormer_host = host
                    self._dormer_up = u               # up-slope unit (perp to the ridge)
                    self._dormer_across = (ax, ay)    # along-ridge unit (the width axis)
                    e.accept()
                    return
            if tool == TOOL_ROOF_RIDGE:
                # R2c (0145-ruling.md sec2): "sketching the first ridge via
                # the menu turns both switches on" -- the menu/toolbar
                # action is disabled while Edit is off, but this tool can
                # still be reached via a macro's bare "G" token (it bypasses
                # QAction.isEnabled entirely), so the force-on lives at the
                # gesture itself, not only at the action that usually starts
                # it. A same-value guard inside each setter keeps this a
                # no-op on every ordinary press.
                self.win._set_show_roofs(True)
                self.win._set_edit_roofs(True)
                if self._roof_awaiting_eaves is not None:
                    # STAGE 2: this press is the eaves pick, not a new ridge
                    # (0139-ruling.md sec1/sec3: "pick a ridge line, pick an
                    # eaves line"). R6.c: a wall of the roof's OWN level only
                    # -- with other floors shown, a ghosted wall of another
                    # level is under the cursor too, and the pick used to
                    # take it and measure the span to it.
                    pending = self._roof_awaiting_eaves
                    wall = None
                    for it in self.scene().items(sp):
                        if isinstance(it, WallItem) and it.floor == pending.floor:
                            wall = it
                            break
                    if wall is None:
                        self.win.status(
                            "Roof ridge: click the eaves wall this roof "
                            "spans over (Esc cancels).")
                        e.accept()
                        return
                    item = self._roof_awaiting_eaves
                    self._roof_awaiting_eaves = None
                    self.win.finish_roof_ridge(item, wall)
                    e.accept()
                    return
                # A press on an EXISTING roof's own marker or ridge is not
                # "start a new ridge here" -- it is the marker drag / the
                # ridge's own selection (R2b: the marker stays draggable
                # while the ridge tool is the sticky active tool, same as
                # a fresh sketch). Falls through to Qt's normal item
                # dispatch, which is what lets RoofEndMarkerItem's own
                # mousePressEvent -- and RoofItem's own selection -- run.
                for it in self.scene().items(sp):
                    if isinstance(it, (RoofGripItem, RoofEndMarkerItem, RoofItem)):
                        break
                else:
                    # STAGE 1: start the ridge, same anchor snap a wall gets
                    p = self._snap_start(sp)
                    item = RoofItem(p, p)
                    hold_roof_clips(self.scene(), True)   # R6.b: once, at release
                    self.scene().addItem(item)
                    self._temp_roof = item
                    e.accept()
                    return
            # SELECT tool: pan when pressing empty space.
            #
            # D53: `on_blank_canvas`, not `itemAt(...) is None`. Now that a
            # room's shape covers its region, a left-drag pan started INSIDE a
            # room goes away -- ruled, and no reach is lost, because
            # MIDDLE-MOUSE DRAG PANS ANYWHERE UNCONDITIONALLY and is checked
            # first (see the MiddleButton branch above). Keep it that way: it
            # is the pan that does not depend on what is under the cursor, and
            # it is what makes this branch safe to narrow.
            if self.blank(pos):
                self._panning, self._pan_last = True, pos
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.scene().clearSelection()
                e.accept()
                return

        super().mousePressEvent(e)

    def _build_dormer_auto(self, host, apex):
        """Build Dormer (the M tool's Shift+click): from one point `apex`
        near the host's ridge, build a full gable dormer whose face drops
        straight down-slope to the host's eave, whose two cheeks take the
        host's own pitch, and whose ridge apex sits at `apex` -- no drag,
        no dialog. The half-span is the up-slope run from the eave to the
        apex, so the cheek pitch (and so the gable-end pitch) equals the
        host's by construction; `ridge_h` is the host's surface at the apex
        and the dormer's eaves sit on the host's eaves. Refused with a
        status line, nothing built, when `apex` is on the ridge line, too
        close to the eaves, or where the ridge cannot meet the host."""
        from floorplanner.roofclip import Pt, surface_height
        d = upslope_direction(host, apex)
        if d is None:
            self.win.status("Build dormer: Shift+click on a roof SLOPE, not "
                            "on the ridge line.")
            return
        _, _, nx, ny = host._axis()
        signed = (apex.x() - host.p1.x()) * nx + (apex.y() - host.p1.y()) * ny
        side = 0 if signed >= 0 else 1
        run = host.span_in[side] - abs(signed)
        if run < DORMER_MIN_SPAN_IN:
            self.win.status("Build dormer: Shift+click higher up the slope -- "
                            "too close to the eaves to build one here.")
            return
        face = QPointF(apex.x() - d[0] * run, apex.y() - d[1] * run)
        item = RoofItem(face, QPointF(apex.x(), apex.y()),
                        eaves_h_in=host.eaves_h_in,
                        ridge_h_in=surface_height(host, Pt(apex.x(), apex.y())),
                        overhang_in=0.0, gable=[True, True],
                        span_in=run, marker_end=0, host=host)
        item.floor = active_floor()              # the DRAWN floor; host may be a level down
        try:
            hold_roof_clips(self.scene(), True)
            self.scene().addItem(item)
            item.rebuild()                   # derive the back end, sync the clip
            hold_roof_clips(self.scene(), False)
            self.win.finish_roof_dormer(item, auto=True)
        except Exception:
            # A single click must never take the app down (PyQt6 aborts the
            # process on an unhandled exception in the mouse-event override --
            # CLAUDE.md). The roof compose (`roofclip`) is the fragile step;
            # if it raises, drop the half-built dormer, re-compose the roofs
            # that remain, and report -- with the full traceback printed and
            # logged so the state that triggered it can be fixed.
            import os
            import traceback
            tb = traceback.format_exc()
            traceback.print_exc()
            try:
                root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                with open(os.path.join(root, "dormer_crash.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write(tb + "\n")
            except OSError:
                pass
            sc = self.scene()
            if sc is not None and not sip.isdeleted(item) and item.scene() is sc:
                sc.removeItem(item)          # drop it before re-composing
            try:
                hold_roof_clips(sc, False)   # clears the hold and re-composes
            except Exception:
                traceback.print_exc()
            self.win.status("Build dormer failed here -- the dormer was not "
                            "placed (details written to dormer_crash.log).")

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        sp = self.mapToScene(pos)
        self._last_scene = QPointF(sp)
        self.win.show_coords(sp)

        # the selection band becomes a real widget only once the press has
        # actually MOVED -- see mousePressEvent for why it is not shown there
        if self._rubber_origin is not None:
            if self._rubber is None:
                self._rubber = QRubberBand(QRubberBand.Shape.Rectangle,
                                           self.viewport())
            self._rubber.setGeometry(
                QRect(self._rubber_origin, pos).normalized())
            self._rubber.show()

        if self._img_mode == "crop" and self._crop_start is not None:
            origin = self.mapFromScene(self._crop_start)
            if self._rubber is None:
                self._rubber = QRubberBand(QRubberBand.Shape.Rectangle,
                                           self.viewport())
            self._rubber.setGeometry(QRect(origin, pos).normalized())
            self._rubber.show()
            e.accept()
            return

        if self._rubber_origin is not None:
            self._rubber.setGeometry(
                QRect(self._rubber_origin, pos).normalized())
            e.accept()
            return

        if self._panning and self._pan_last is not None:
            d = pos - self._pan_last
            self._pan_last = pos
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - d.y())
            e.accept()
            return

        if self._temp_wall is not None:
            # RELOCATE, do not assign. This was the last `p1`/`p2` writer in
            # `floorplanner/` (the P3.1 split-on-write shim's final call site),
            # and it fired on EVERY mouse-move of the draw gesture -- a fresh
            # `Vertex` per event for an end nobody else was holding yet.
            # Nothing observable changes here, because the drawn end is not
            # shared until release welds it; what changes is that the shim now
            # has no production caller at all, which is what lets the setters
            # go. `relocated_to` carries the identity, so a moving end is the
            # same corner throughout the gesture rather than a new one 60
            # times a second.
            w = self._temp_wall
            w.set_end_vertex("p2", w.end_vertex("p2").relocated_to(
                self._wall_end_point(w, sp, e.modifiers())))
            self.win.show_wall_readout(w, "p2")
            w.rebuild()
            e.accept()
            return

        if self._temp_dormer is not None:
            # 0462 (Patrick 2026-12-17): the drag is the dormer's footprint BOX.
            # Its extent ALONG the host ridge is the width; its extent UP the
            # slope is the depth, from the face (the box's down-slope edge) to the
            # apex (its up-slope edge), whose point is NAILED to the host surface
            # so the dormer always stands. Both land on the grid; the apex is
            # clamped so it never climbs past the host ridge.
            from floorplanner.roofclip import Pt, surface_height  # late: cycle guard
            item = self._temp_dormer
            host = self._dormer_host
            P0 = self._dormer_start
            ux, uy = self._dormer_up
            ax, ay = self._dormer_across
            vx, vy = sp.x() - P0.x(), sp.y() - P0.y()
            du = vx * ux + vy * uy            # up-slope component (signed)
            da = vx * ax + vy * ay            # along-ridge component (signed)
            depth = wall_snap_len(abs(du))
            width = wall_snap_len(abs(da))
            half = max(width / 2.0, DORMER_MIN_SPAN_IN)
            # the face is the box's DOWN-slope edge, the apex its UP-slope edge,
            # centred across; the drag direction decides which side of P0 they lie
            face_off = min(0.0, du)           # most down-slope u-offset from P0
            _, _, nx, ny = host._axis()
            from_ridge = abs((P0.x() - host.p1.x()) * nx + (P0.y() - host.p1.y()) * ny)
            apex_off = min(face_off + depth, from_ridge - DORMER_MIN_SPAN_IN)
            depth = max(DORMER_MIN_SPAN_IN, apex_off - face_off)
            if depth > DORMER_MIN_SPAN_IN + 1e-6 and width > 2 * DORMER_MIN_SPAN_IN + 1e-6:
                self._dormer_dragged = True
            across = half if da >= 0 else -half
            face = QPointF(P0.x() + ux * face_off + ax * across,
                           P0.y() + uy * face_off + ay * across)
            # seat the face on the host's clip trace when it is near it (the
            # dormer's down-slope edge sits on the roof's placement line); the
            # apex stays nailed to the host surface regardless
            tol = max(12.0, 20.0 / max(self.transform().m11(), 1e-6))
            face = snap_to_trace(self.scene(), host, face, tol) or face
            apex = QPointF(P0.x() + ux * apex_off + ax * across,
                           P0.y() + uy * apex_off + ay * across)
            ridge_h = surface_height(host, Pt(apex.x(), apex.y()))
            eaves_h = min(dormer_defaults(self.scene(), host, face, active_floor())[0],
                          ridge_h - DORMER_MIN_SPAN_IN)
            item.span_in = half
            item.eaves_h_in = eaves_h
            item.ridge_h_in = ridge_h
            item.set_ridge(face, apex)        # p1=face, p2=apex; rebuild derives the rest
            e.accept()
            return

        if self._temp_dim is not None:
            # 0263: the second end snaps like the first; on one wall the
            # measure runs along that wall (parallel to what it measures)
            q, w = self._measure_snap(sp)
            a = self._temp_dim.a
            w0 = self._dim_walls[0]
            if w0 is not None and w is w0:
                q = _project_on_wall(w0, q)
                a = _project_on_wall(w0, a)
            self._dim_walls = (w0, w)
            self._temp_dim.set_points(a, q)
            e.accept()
            return

        if self._temp_leader is not None:
            self._temp_leader.set_points(self._temp_leader.tip, wall_snap(sp))
            e.accept()
            return

        if self._temp_roof is not None:
            # SAME snap math as a wall drag (0139-ruling.md sec1: "the ridge
            # tool calls that machinery") -- `_wall_end_point` only reads
            # `wall.p1`, so a RoofItem duck-types as the `wall` it expects.
            item = self._temp_roof
            item.set_ridge(item.p1, self._wall_end_point(item, sp, e.modifiers()))
            e.accept()
            return

        super().mouseMoveEvent(e)

    def select_in_rect(self, area: QRectF):
        """Additively select everything the rubber band fully encloses.

        Only items wholly inside `area` are selected, so a room can be picked
        out by its walls while the longer party walls that run past it stay
        unselected.

        SELECTION CREATES NOTHING (defect 10, P0.5). This docstring used to
        promise the opposite -- that an edge carried by a longer party wall was
        SYNTHESIZED as a fresh copy "so the room comes through as a complete,
        movable loop" -- and that synthesis was removed three phases ago,
        because a selection gesture that mutates the document is the worse
        defect. The prose survived the code, which made it a promise the
        function had stopped keeping.

        IT MATTERS BECAUSE IT DESCRIBES THE MISSING MECHANISM BEHIND A REPORTED
        SYMPTOM. A band that clips any of a room's walls leaves that room
        without a complete selected loop, `group_selected` duplicates the rest,
        `room_owns_walls` is then correctly false, and the room is NOT carried
        by the move -- it stays put as a dashed outline while the walls walk
        away. That is defect 23, it is expected until P4.5 decides what a group
        IS, and the workaround is exact: band the WHOLE plan. Measured on
        `planc1TestV5.json` -- a band at 100% coverage strands zero rooms, and
        every band short of it strands the rooms it clipped."""
        scene = self.scene()
        if scene is None:
            return
        # walls / furnishings / groups that sit entirely within the band
        for it in scene.items(area, Qt.ItemSelectionMode.IntersectsItemShape):
            top = it.group() or it         # grouped items select the group
            if (isinstance(top, (WallItem, FurnishingItem, GroupItem))
                    and item_fully_inside(top, area)):
                top.setSelected(True)
        # rooms whose perimeter is enclosed: select the room, and select the
        # walls that back its edges -- WITHOUT creating any (see the docstring;
        # the old comment here said "duplicating shared/longer walls", which
        # has not been true since P0.5)
        rooms = [it for it in scene.items() if isinstance(it, RoomItem)]
        for room in rooms:
            if not room.corners or not item_fully_inside(room, area):
                continue
            room.setSelected(True)
            n = len(room.corners)
            for i in range(n):
                a, b = room.corners[i], room.corners[(i + 1) % n]
                w = next((x for x in scene.items()
                          if isinstance(x, WallItem)
                          and _wall_endpoints_match(x, a, b)), None)
                if w is not None:
                    w.setSelected(True)      # the room's own edge wall
                # selection is READ-ONLY (defect 10): an edge backed only by a
                # longer/party wall is left unselected, not duplicated. Nothing
                # is created, so no rebuild is needed.

    def _mouse_release(self, e):
        if (self._img_mode == "crop" and self._crop_start is not None
                and e.button() == Qt.MouseButton.LeftButton):
            rect = QRectF(self._crop_start,
                          self.mapToScene(e.position().toPoint())).normalized()
            ref = self._img_ref
            self._end_image_mode()
            if ref is not None and rect.width() > 1 and rect.height() > 1:
                ref.crop_to_scene_rect(rect)
                self.win.status("Cropped the image.")
            e.accept()
            return

        if (self._rubber_origin is not None
                and e.button() == Qt.MouseButton.LeftButton):
            rect = QRect(self._rubber_origin,
                         e.position().toPoint()).normalized()
            if self._rubber is not None:
                self._rubber.hide()
            origin, self._rubber_origin = self._rubber_origin, None
            # D53: the band is now started on EVERY ctrl-press, so a press that
            # never moved is a ctrl-CLICK and must toggle membership -- D53(b),
            # which the unconditional band would otherwise swallow. Threshold
            # rather than exact equality: a real click jitters by a pixel.
            if rect.width() <= CLICK_SLOP and rect.height() <= CLICK_SLOP:
                target = self.hit(origin)
                if target is not None and target.flags() &                         QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
                    target.setSelected(not target.isSelected())
                e.accept()
                return
            area = self.mapToScene(rect).boundingRect()
            self.select_in_rect(area)
            e.accept()
            return

        if self._panning and e.button() in (Qt.MouseButton.LeftButton,
                                            Qt.MouseButton.MiddleButton):
            self._panning, self._pan_last = False, None
            self.unsetCursor()
            e.accept()
            return

        if self._temp_wall is not None and e.button() == Qt.MouseButton.LeftButton:
            w, self._temp_wall = self._temp_wall, None
            w._drawing = False
            if w.length() < MIN_WALL_LEN:
                self.scene().removeItem(w)
            else:
                # an overlapping same-type wall coalesces into one; then the
                # drawn end welds onto whatever wall it lands on (T/L joint) so
                # it reads as one connected structure, not a loose segment.
                # The weld pass is auto_weld's (P4.3): with it off -- or under
                # shuffle -- the wall lands exactly where drawn, nothing snaps,
                # and the doorway report stays quiet (an unwelded end is the
                # chosen state, not a tear).
                # A GESTURE merges at GESTURE_WELD_IN, not the grid step
                # (Patrick's report, 0210-report.md sec6: two parallel walls
                # drawn 6in apart merged into one, so a 6in gap could not be
                # drawn) -- A6's own rule: within 3in of another wall's line
                # it goes to that; a 6in reveal survives. Load and Edit >
                # Coalesce keep the grid-step tolerance, as JOIN_TOL stays
                # 9in for the explicit passes.
                merge_wall(self.scene(), w, perp_tol=GESTURE_WELD_IN)
                if w.scene() is not None and editing_enabled("auto_weld"):
                    # ruling 2, tier 1: a jamb within the join tolerance is
                    # the junction the user meant -- snap to it; else the end
                    # lands as drawn and tier 2 reports (P4.1b's message)
                    snap_end_to_doorway_jamb(self.scene(), w)
                    weld_wall_ends(self.scene(), w, rebuild=False,
                                   tol=GESTURE_WELD_IN)
                    # defect 25 (P4.1b): a drawn end that came to rest inside
                    # a doorway reports at the gesture -- the walk would only
                    # say "torn network" later, blaming a tear, not this draw
                    report_doorway_landings(self.scene(), w, "drawing a wall")
                rebuild_all_walls(self.scene())
            e.accept()
            return

        if self._temp_dormer is not None and e.button() == Qt.MouseButton.LeftButton:
            item, self._temp_dormer = self._temp_dormer, None
            if not self._dormer_dragged:
                self.scene().removeItem(item)
                hold_roof_clips(self.scene(), False)
                self.win.status("Dormer too small; drag a box on one roof "
                                "plane to set its width and depth.")
            else:
                hold_roof_clips(self.scene(), False)
                self.win.finish_roof_dormer(item)
            e.accept()
            return

        if self._temp_dim is not None and e.button() == Qt.MouseButton.LeftButton:
            item, self._temp_dim = self._temp_dim, None
            self._dim_walls = (None, None)
            if item.length() < 1.0:
                self.scene().removeItem(item)
                self.win.status("Measure: drag from the first point to the second.")
            else:
                self.win.status(f"Measured {item.label()}. Drag the measure to set "
                                "it off the wall; Delete removes it.")
            e.accept()
            return

        if self._temp_leader is not None and e.button() == Qt.MouseButton.LeftButton:
            item, self._temp_leader = self._temp_leader, None
            if (item.anchor - item.tip).manhattanLength() < 1.0:
                # a click, no drag: the text up and to the right of the point
                item.set_points(item.tip, QPointF(item.tip.x() + LeaderItem.DEFAULT_OFFSET_IN,
                                                  item.tip.y() - LeaderItem.DEFAULT_OFFSET_IN))
            text, ok = QInputDialog.getText(self, "Leader", "Text:")
            if ok and text.strip():
                item.set_text(text.strip())
                self.win.status("Leader placed. Drag it to move it; select it for its "
                                "two knobs; double-click to edit the text.")
                if self.win._recorder is not None:
                    # the tip, the text's end and the dialog's text in one
                    # LEADER token (0270)
                    self.win._recorder.on_leader(item)
            else:
                self.scene().removeItem(item)
            e.accept()
            return

        if self._temp_roof is not None and e.button() == Qt.MouseButton.LeftButton:
            item, self._temp_roof = self._temp_roof, None
            hold_roof_clips(self.scene(), False)          # R6.b: the drag is over
            if item.length() < MIN_WALL_LEN:
                self.scene().removeItem(item)
                self.win.status("Roof ridge too short; try again.")
            else:
                self._roof_awaiting_eaves = item
                self.win.status(
                    "Roof ridge set. Click the eaves wall this roof spans "
                    "over (Esc cancels).")
            e.accept()
            return

        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        # Room Name tool + BLANK CANVAS -> paste the copied room, or type a
        # new CONCEPT room right here (P4.4: the dialog is on this menu and
        # on Rooms > New concept room…, per the ruling)
        #
        # A RIGHT-CLICK RESOLVES THROUGH THE SAME TYPE-PRIORITY RESOLVER AS A
        # LEFT-CLICK, and each type answers with its OWN menu; the blank-canvas
        # menus below fire only on `blank()`. Ruled 2026-08-08.
        #
        # The previous clause fired these on "no item OR a room", written when
        # a room menu was believed not to exist. It does: `RoomItem.
        # contextMenuEvent` is 68 lines and offers Extract room / Join room.
        # The clause SHADOWED it -- measured, and reported by hand rather than
        # by any test. It is deleted, not tuned.
        #
        # THE FLOOR POPUP LOSES ITS REGION ROUTE, and that is accepted: with
        # the region in a room's shape, a right-click there gives the ROOM
        # menu, so the popup is blank-canvas only. NO REACH IS LOST, and the
        # justification is measured rather than assumed (the same standard the
        # left-drag pan's retirement was held to, where middle-mouse drag was
        # the surviving route). The popup offers exactly ONE operation --
        # switch floor -- and `Floors > Select…` opens THE IDENTICAL POPUP via
        # `select_floor_popup()`, on Ctrl+F, with `Edit this floor` per floor
        # as a direct switch besides.
        if self.win.tool == TOOL_ROOM and self.blank(e.pos()):
            menu = QMenu(self)
            a_paste = menu.addAction("Paste room")
            a_paste.setEnabled(self.win.room_clipboard is not None)
            a_concept = menu.addAction("New concept room…")
            menu.addSeparator()
            a_3d = menu.addAction("3D view…")
            a_dollhouse = menu.addAction("Dollhouse View…")
            chosen = menu.exec(e.globalPos())
            at = self.mapToScene(e.pos())
            if chosen is a_paste:
                self.win.paste_room(grid_snap(at))
            elif chosen is a_concept:
                self.win.new_concept_room(at=grid_snap(at))
            elif chosen is a_3d:
                self.win.show_3d_view()
            elif chosen is a_dollhouse:
                self.win.show_dollhouse_view()
            e.accept()
            return
        if self.blank(e.pos()):
            # BLANK CANVAS ONLY (D53) -> the floor popup (P4.2 spec):
            # default pre-highlighted so ENTER selects it, DOWN walks the
            # floors, ESC cancels. Recorded as a PUP line; the resulting
            # switch appends its deterministic `# ^F "name"` comment.
            self.win.select_floor_popup(e.globalPos(), scene_menu=True)
            e.accept()
            return
        super().contextMenuEvent(e)

    # -- furnishing drag & drop ---------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(FURN_MIME):
            e.acceptProposedAction()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(FURN_MIME):
            e.acceptProposedAction()
            return
        super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasFormat(FURN_MIME):
            kind = bytes(e.mimeData().data(FURN_MIME)).decode("utf-8")
            sp = grid_snap(self.mapToScene(e.position().toPoint()))
            item = make_furnishing(kind, sp, new=True)   # 0323: a fresh drop
            self.scene().addItem(item)
            if self.win._recorder is not None:
                self.win._recorder.on_place(kind, sp)
            self.win.status(f"Placed {item.name} ({fmt_ftin(item.w)} × "
                            f"{fmt_ftin(item.d)}). Drag to move; select and "
                            f"drag the round handle to rotate (Ctrl = 15° "
                            f"steps).")
            e.acceptProposedAction()
            return
        super().dropEvent(e)

    def mouseDoubleClickEvent(self, e):
        # 0397 R1: a double-click ends a paving run (the first click of the pair
        # already added the final point via mousePressEvent)
        if self.win.tool == TOOL_PAVING and self._paving_spec is not None:
            self.paving_finish()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self._img_mode is not None:
                self._end_image_mode()
                self.win.status("Cancelled.")
                return
            self.cancel_temp()
            super().keyPressEvent(e)
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):   # 0397 R1
            if self.win.tool == TOOL_PAVING and self._paving_spec is not None:
                self.paving_finish()
                e.accept()
                return
        nudges = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                  Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if e.key() in nudges:
            dx, dy = nudges[e.key()]
            fine = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
            if self.win.nudge_selected(dx, dy, fine):
                e.accept()
                return
        super().keyPressEvent(e)

    # ---- 0397 R1: the Paving tool (driveway / sidewalk / apron) -----------
    def arm_paving(self, spec):
        """Begin a paving run. `spec` = {name, width_in, surface, apron}: a
        strip mitres its centreline to `width_in`; an apron closes its clicks
        into a free polygon."""
        self.cancel_temp()
        self._paving_spec = dict(spec)
        self._paving_pts = []

    def paving_add_point(self, p):
        """Add one clicked centreline / ring point and refresh the preview."""
        if self._paving_spec is None:
            return
        self._paving_pts.append(QPointF(p))
        self._paving_preview(None)

    def _paving_ring(self, cursor):
        """The outline to draw / build from the points so far (+ `cursor` as a
        provisional last point), or None when there are too few."""
        pts = list(self._paving_pts) + ([QPointF(cursor)] if cursor is not None else [])
        if self._paving_spec and self._paving_spec.get("apron"):
            return pts if len(pts) >= 3 else None
        if len(pts) >= 2:
            from floorplanner.rooms import paving_outline
            try:
                return paving_outline(pts, self._paving_spec["width_in"])
            except ValueError:
                return None
        return None

    def _paving_preview(self, cursor):
        if self._temp_paving is not None:
            self.scene().removeItem(self._temp_paving)
            self._temp_paving = None
        ring = self._paving_ring(cursor)
        if not ring:
            return
        item = QGraphicsPolygonItem(QPolygonF(ring))
        pen = QPen(QColor(90, 90, 95), 0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        item.setPen(pen)
        item.setBrush(QBrush(QColor(150, 152, 156, 70)))
        item.setZValue(50)
        self.scene().addItem(item)
        self._temp_paving = item

    def paving_finish(self):
        """Build the site room from the collected run, or nothing if too short.
        Returns the RoomItem (or None) and reverts to Select."""
        spec, pts = self._paving_spec, list(self._paving_pts)
        self.cancel_temp()
        room = None
        if spec is not None:
            from floorplanner.rooms import make_paving_polygon, make_paving_room
            try:
                if spec.get("apron") and len(pts) >= 3:
                    room = make_paving_polygon(self.scene(), spec["name"], pts,
                                               spec["surface"], active_floor())
                elif not spec.get("apron") and len(pts) >= 2:
                    room = make_paving_room(self.scene(), spec["name"], pts,
                                            spec["width_in"], spec["surface"],
                                            active_floor())
            except ValueError:
                room = None
        self._paving_spec = None
        if room is not None:
            self.win.status("%s placed." % spec["name"].title())
            self.win._mark_dirty()
        self.win.set_tool(TOOL_SELECT)
        return room

    def cancel_temp(self):
        if getattr(self, "_temp_paving", None) is not None:   # 0397 R1
            self.scene().removeItem(self._temp_paving)
            self._temp_paving = None
        self._paving_pts = []
        if self._temp_wall is not None:
            self.scene().removeItem(self._temp_wall)
            self._temp_wall = None
        if self._temp_dim is not None:              # 0263: a measure in progress
            self.scene().removeItem(self._temp_dim)
            self._temp_dim = None
            self._dim_walls = (None, None)
        if self._temp_leader is not None:           # 0270: a leader in progress
            self.scene().removeItem(self._temp_leader)
            self._temp_leader = None
        if self._temp_dormer is not None:          # R5b: a drag in progress
            self.scene().removeItem(self._temp_dormer)
            self._temp_dormer = None
            hold_roof_clips(self.scene(), False)
        if self._temp_roof is not None:
            # STILL BEING DRAGGED (the ridge itself not yet released) --
            # matches the wall tool's own precedent exactly: an
            # in-progress drag is free to cancel.
            self.scene().removeItem(self._temp_roof)
            self._temp_roof = None
            hold_roof_clips(self.scene(), False)
        if self._roof_awaiting_eaves is not None:
            # NOT the same case. The ridge is already released and drawn
            # -- with a full eave/gable preview, per Patrick's own report
            # ("disappearingroof.fpm": G CLICK...DRAG... then S with no
            # eaves click at all) -- so it already READS as a finished
            # roof on screen. Discarding it here silently threw away
            # something the user reasonably believed was done. Auto-
            # complete instead, with the SAME nearest-wall search a
            # finished eaves pick uses (`finish_roof_ridge`) -- heights
            # stay at RoofItem's own constructor defaults, adjustable
            # afterward from the marker's own dialog. Spans are measured
            # per side (`eaves_spans_per_side`, no picked wall: each side
            # takes its own nearest parallel wall, mirroring only where
            # there is none), same as a finished pick -- R4b's own fix
            # from Patrick's check, applied to both pick paths.
            item, self._roof_awaiting_eaves = self._roof_awaiting_eaves, None
            item.span_in = eaves_spans_per_side(self.scene(), item.p1,
                                                item.p2, item.floor)
            item.rebuild()
            self.win.status(
                "Roof ridge kept -- eaves set from the nearest wall. "
                "Right-click the marker to adjust heights.")

    # -- door / window placement ---------------------------------------------------
    def _place_opening(self, sp: QPointF, kind: str):
        # D67's class (0202-report.md sec4): a wall of the ACTIVE level only.
        # Another level's ghosted wall under the cursor is drawn, not
        # offered -- it took the first wall here and cut the lower level.
        wall = None
        for it in self.scene().items(sp):
            if isinstance(it, OpeningItem):
                it = it.wall
            if isinstance(it, WallItem) and it.floor == active_floor():
                wall = it
                break
        if wall is None:
            self.win.status(f"Click on a wall to place a {kind}.")
            return

        default = self.win.last_door if kind == "door" else self.win.last_window
        code, ok = QInputDialog.getText(
            self, f"{kind.title()} size",
            'Size WWHH (width inches, height inches):', text=default)
        if not ok:
            return
        try:
            w, _h = parse_wwhh(code)
        except ValueError as ex:
            QMessageBox.warning(self, "Invalid size", str(ex))
            return
        if w > wall.length():
            QMessageBox.warning(self, "Too wide",
                                f"A {fmt_ftin(w)} opening will not fit in a "
                                f"{fmt_ftin(wall.length())} wall.")
            return

        s = round(wall.s_of(sp))
        s = min(max(s, w / 2), wall.length() - w / 2)
        # never stack two openings on top of each other (on this wall or a
        # coincident party wall): refuse if one already overlaps this span
        ctr = wall.point_at(s)
        for ow in [wall, *coincident_walls(self.scene(), wall)]:
            for ex in ow.openings:
                if QLineF(ow.point_at(ex.s), ctr).length() < (w + ex.width) / 2:
                    QMessageBox.warning(
                        self, "Opening in the way",
                        "There is already a door or window here (on this wall "
                        "or the wall coincident with it). Move or resize that "
                        "one instead.")
                    return
        # A GATE IS A DOOR IN A LANDSCAPE WALL (Phase 5). Invariant I7 has
        # required this since P0.7 -- "only gates are allowed" in a railing,
        # fence, hedge or retaining wall -- and nothing could produce one, so
        # the rule guarded a state the editor could not reach.
        #
        # DERIVED, NOT CHOSEN: the user places a door and gets a gate because
        # of what they placed it IN. That adds no mode, no tool and nothing to
        # learn, and it makes I7 true by construction rather than by a check
        # the user can fail. A separate gate tool would let someone put a gate
        # in a bedroom wall and then be told off for it.
        if kind == "door" and wall.wall_type in LANDSCAPE_TYPES:
            kind = "gate"
        op = OpeningItem(wall, kind, code.strip(), s)
        wall.openings.append(op)
        rebuild_all_walls(self.scene())   # coincident walls open for the new one
        if kind in ("door", "gate"):
            self.win.last_door = code.strip()
        else:
            self.win.last_window = code.strip()
        if self.win._recorder is not None:
            # record the size the user typed so replay needs no dialog
            self.win._recorder.on_opening(kind, sp, code.strip())
