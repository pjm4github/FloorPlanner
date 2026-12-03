"""The North-arrow overlay (0412): the plan's site heading, drawn as a compass
in the corner of the VIEW (screen-fixed, so it survives every scene rebuild).
Double-clicking it opens the Site dialog -- the plan's location and the heading
of North, stored in doc["site"] on the window as `_site`.

Screen-fixed, not a scene item, on purpose: the site is one datum per plan, the
overlay is a view aid for it, and keeping it off the scene means no detach /
reattach dance at the four `scene.clear()` sites. It does not print to the PDF
(which renders the scene); a drawn-on-the-plan north symbol can come later.

`north_deg` is the compass bearing, CLOCKWISE, of plan-up: 0 points the needle
up the screen, 90 points it right. In device pixels y is DOWN, so the
screen-clockwise rotation of the up vector (0, -1) is (sin, -cos) -- the same
convention the 3D near-wall cut and `site_location.plan_symbol` use.
"""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF

_INK = QColor(55, 65, 81)
_RING = QColor(120, 130, 145)
_BG = QColor(255, 255, 255, 215)
_R = 30.0            # the compass disk radius, in device pixels
_MARGIN = 20.0       # inset of the disk from the top-right corner, in pixels


def north_arrow_rect(viewport_rect) -> QRectF:
    """The compass's device-pixel bounding square, tucked into the top-right
    corner of the viewport. The hit area for a double-click, too."""
    cx = viewport_rect.right() - _MARGIN - _R
    cy = viewport_rect.top() + _MARGIN + _R
    return QRectF(cx - _R, cy - _R, 2.0 * _R, 2.0 * _R)


def draw_north_arrow(painter: QPainter, viewport_rect, north_deg) -> None:
    """Draw the compass into `painter` (device/viewport coordinates)."""
    rect = north_arrow_rect(viewport_rect)
    cx, cy = rect.center().x(), rect.center().y()
    r = _R
    th = math.radians(float(north_deg or 0.0))
    ux, uy = math.sin(th), -math.cos(th)          # unit vector toward North
    px, py = -uy, ux                               # perpendicular (the barb width)
    w = 5.0

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # the disk
    painter.setPen(QPen(_RING, 1.2))
    painter.setBrush(QBrush(_BG))
    painter.drawEllipse(rect)

    tip = QPointF(cx + (r - 4.0) * ux, cy + (r - 4.0) * uy)
    tail = QPointF(cx - (r - 8.0) * ux, cy - (r - 8.0) * uy)
    left = QPointF(cx + px * w, cy + py * w)
    right = QPointF(cx - px * w, cy - py * w)
    hub = QPointF(cx, cy)
    # the filled North half, and the open South half
    painter.setPen(QPen(_INK, 1.0))
    painter.setBrush(QBrush(_INK))
    painter.drawPolygon(QPolygonF([tip, left, hub, right]))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolygon(QPolygonF([tail, left, hub, right]))

    # the "N", just inside the ring at the needle's tip
    f = QFont()
    f.setBold(True)
    f.setPixelSize(11)
    painter.setFont(f)
    lx, ly = cx + (r - 13.0) * ux, cy + (r - 13.0) * uy
    painter.setPen(QPen(_INK, 1.0))
    painter.drawText(QRectF(lx - 7.0, ly - 7.0, 14.0, 14.0),
                     Qt.AlignmentFlag.AlignCenter, "N")
    painter.restore()


def open_site_dialog(win) -> None:
    """Open the Site dialog on the window's `_site` datum. On OK, write the
    cleaned state back to `win._site` and mark the plan dirty (so it rides
    snapshot/undo and the save). An external location API sets `_site` the same
    way, bypassing the dialog."""
    from floorplanner.parametric.dialog import ParametricDialog
    from floorplanner.parametric.site_location import SITE_LOCATION

    dlg = ParametricDialog(SITE_LOCATION, dict(win._site or {}), {}, win)
    if dlg.exec() and dlg.result_state() is not None:
        win._site = SITE_LOCATION.to_state(dlg.result_state())
        win._mark_dirty()
        win.view.viewport().update()
