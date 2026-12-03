"""The North arrow (0412/0413): the plan's site heading, drawn ON the plan as a
surveyor's north arrow -- a slim needle with a filled flag near the tip and an
"N" beside it. It is a scene item (so it prints and lives in the drawing), owned
by the window and rebuilt from doc["site"] after every scene rebuild
(`MainWindow.refresh_site_marker`); it is NOT a serialized scene object -- its
state (heading + position) is the one document datum `doc["site"]`, carried on
the window as `_site`.

Interaction: drag the body to reposition it, drag the round grip above the tip
to turn North, or double-click it to open the Site dialog (location + heading).
`north_deg` is the compass bearing, CLOCKWISE, of plan-up; the glyph points up at
0 and the item's rotation IS the heading (Qt rotates clockwise in the y-down
scene), so the needle points along the bearing.
"""
import math

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QPainterPath, QPen, QPolygonF)
from PyQt6.QtWidgets import QGraphicsItem

from floorplanner.config import canvas_rect

_INK = QColor(20, 20, 20)
_SEL = QColor(0, 110, 255)
L = 84.0              # needle length, scene inches (7 ft)
FLAG_LEN = 34.0       # the filled flag, from the tip down the shaft
FLAG_W = 9.0          # the flag's reach to the left of the shaft
N_IN = 18.0           # the "N" cap height, scene inches


def default_pos():
    """Where a never-placed arrow sits: the top-RIGHT corner of the canvas, out
    of the drawing area (a sheet's north arrow belongs in a corner)."""
    r = canvas_rect()
    return QPointF(r.right() - 120.0, r.top() + 120.0)


class NorthArrowItem(QGraphicsItem):
    """The on-plan north arrow. Reads/writes the window's `_site` datum."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self._rotating = False
        self._rot_offset = 0.0
        self._syncing = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsScenePositionChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(50)                 # above the plan, like a camera marker
        self.sync_from_site()

    # -- site <-> item ------------------------------------------------------
    def sync_from_site(self):
        """Place and orient the item from the window's `_site`, without writing
        back (a load must not dirty the plan)."""
        site = getattr(self.win, "_site", None) or {}
        self._syncing = True
        try:
            pos = site.get("pos")
            self.setPos(QPointF(float(pos[0]), float(pos[1]))
                        if pos and len(pos) == 2 else default_pos())
            self.setRotation(float(site.get("north_deg", 0.0) or 0.0) % 360.0)
        finally:
            self._syncing = False

    def _write_site(self, **kw):
        """Merge fields into `_site` (creating the block) and dirty the plan."""
        if self._syncing:
            return
        site = dict(getattr(self.win, "_site", None) or {})
        site.update(kw)
        self.win._site = site
        if hasattr(self.win, "_mark_dirty"):
            self.win._mark_dirty()

    # -- geometry -----------------------------------------------------------
    def _view_scale(self) -> float:
        sc = self.scene()
        if sc and sc.views():
            return max(sc.views()[0].transform().m11(), 1e-6)
        return 1.0

    def _handle(self) -> tuple:
        """(centre, radius) of the rotate grip, above the needle tip; sized in
        view pixels so it stays grabbable at any zoom."""
        s = self._view_scale()
        stem, r = 16.0 / s, 5.0 / s
        return QPointF(0.0, -L / 2.0 - stem - r), r

    def _on_handle(self, item_pt: QPointF) -> bool:
        c, r = self._handle()
        return QLineF(item_pt, c).length() <= r * 1.8

    def boundingRect(self) -> QRectF:
        c, r = self._handle()
        rect = QRectF(-FLAG_W - 4.0, -L / 2.0 - 2.0,
                      FLAG_W + 4.0 + N_IN * 1.4, L + 4.0)
        rect.setTop(min(rect.top(), c.y() - r - 2.0))
        return rect

    def shape(self) -> QPainterPath:
        # A TIGHT hit area -- only the glyph itself, so the arrow does not steal
        # clicks from the plan under it: a slim strip around the needle, the
        # flag, the "N", and (when selected) the rotate grip.
        path = QPainterPath()
        path.addRect(QRectF(-3.0, -L / 2.0, 6.0, L))
        path.addPolygon(QPolygonF([QPointF(0.0, -L / 2.0),
                                   QPointF(0.0, -L / 2.0 + FLAG_LEN),
                                   QPointF(-FLAG_W, -L / 2.0 + FLAG_LEN * 0.82)]))
        path.addRect(QRectF(FLAG_W * 0.3, -L / 2.0 - 3.0, N_IN * 1.3, N_IN * 1.3))
        if self.isSelected():
            c, r = self._handle()
            path.addEllipse(c, r * 1.8, r * 1.8)
        return path

    def paint(self, painter, option, widget=None):
        top = QPointF(0.0, -L / 2.0)
        bottom = QPointF(0.0, L / 2.0)
        # the shaft (a thin cosmetic line, crisp at any zoom)
        painter.setPen(QPen(_INK, 0))
        painter.drawLine(top, bottom)
        # the filled flag: tip, down the shaft, out to the left
        flag = QPolygonF([top,
                          QPointF(0.0, -L / 2.0 + FLAG_LEN),
                          QPointF(-FLAG_W, -L / 2.0 + FLAG_LEN * 0.82)])
        painter.setPen(QPen(_INK, 0))
        painter.setBrush(QBrush(_INK))
        painter.drawPolygon(flag)
        # the "N", upright beside the tip
        f = QFont()
        f.setBold(True)
        f.setPixelSize(int(N_IN))
        painter.setFont(f)
        painter.setPen(QPen(_INK, 0))
        painter.drawText(QRectF(FLAG_W * 0.3, -L / 2.0 - 3.0, N_IN * 1.3, N_IN * 1.3),
                         Qt.AlignmentFlag.AlignCenter, "N")
        # selection box + rotate grip
        if self.isSelected():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_SEL, 0, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(-FLAG_W - 3.0, -L / 2.0 - 1.0,
                                    FLAG_W + 3.0 + N_IN, L + 2.0))
            c, hr = self._handle()
            painter.setPen(QPen(_SEL, 0))
            painter.drawLine(top, QPointF(c.x(), c.y() + hr))
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawEllipse(c, hr, hr)
            painter.setBrush(QBrush(_SEL))
            painter.drawEllipse(c, hr * 0.35, hr * 0.35)

    # -- interaction --------------------------------------------------------
    def hoverMoveEvent(self, e):
        if self.isSelected() and self._on_handle(e.pos()):
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()
        super().hoverMoveEvent(e)

    def _mouse_angle(self, scene_pt: QPointF) -> float:
        return math.degrees(math.atan2(scene_pt.y() - self.pos().y(),
                                       scene_pt.x() - self.pos().x()))

    def mousePressEvent(self, e):
        if (e.button() == Qt.MouseButton.LeftButton and self.isSelected()
                and self._on_handle(e.pos())):
            self._rotating = True
            self._rot_offset = self.rotation() - self._mouse_angle(e.scenePos())
            e.accept()
            return
        self._rotating = False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._rotating:
            rot = self._mouse_angle(e.scenePos()) + self._rot_offset
            from floorplanner.config import SETTINGS
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                step = max(SETTINGS.get("rotate_snap_deg", 15.0), 1.0)
                rot = round(rot / step) * step
            else:
                rot = round(rot)
            self.setRotation(rot % 360.0)
            self._write_site(north_deg=self.rotation())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._rotating:
            self._rotating = False
            self._write_site(north_deg=self.rotation())
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        open_site_dialog(self.win)
        e.accept()

    def itemChange(self, change, value):
        if (change == QGraphicsItem.GraphicsItemChange.ItemScenePositionHasChanged
                and not self._syncing):
            p = self.pos()
            self._write_site(pos=[round(p.x(), 3), round(p.y(), 3)])
        return super().itemChange(change, value)


def open_site_dialog(win) -> None:
    """Open the Site dialog on the window's `_site` datum. On OK, merge the
    cleaned location/heading back into `_site` (keeping `pos`), re-sync the
    on-plan arrow and mark the plan dirty. An external location API sets `_site`
    the same way, bypassing the dialog."""
    from floorplanner.parametric.dialog import ParametricDialog
    from floorplanner.parametric.site_location import SITE_LOCATION

    dlg = ParametricDialog(SITE_LOCATION, dict(win._site or {}), {}, win)
    if dlg.exec() and dlg.result_state() is not None:
        win._site = {**(win._site or {}), **SITE_LOCATION.to_state(dlg.result_state())}
        if hasattr(win, "refresh_site_marker"):
            win.refresh_site_marker()
        if hasattr(win, "_mark_dirty"):
            win._mark_dirty()
