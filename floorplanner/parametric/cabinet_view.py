"""The cabinet preview for the properties dialog (PyQt6): a FRONT ELEVATION
and a plan inset, painted from the same parts the 3D viewer builds, in the
materials the cabinet's parameters and its room's style resolve to.

Nothing here is a picture of a cabinet: each rectangle is one part the
calculator returned -- a door, a rail, a pull -- so what the dialog shows is
what the 3D view and, later, the camera elevation will show.
"""
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPen,
                         QPolygonF)
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from floorplanner.parametric import cabinet_geometry as cg

_INK = QColor(31, 41, 55)
_DIM = QColor(71, 85, 105)
# materials the calculator names but does not define (they are the catalog's)
_OTHER = {"metal": (0.66, 0.68, 0.71), "porcelain": (0.93, 0.94, 0.95),
          "auto_trim": (0.11, 0.11, 0.12), "unknown": (0.85, 0.35, 0.55)}


def material_colour(name):
    """A QColor for a material name, including a "sheen#rrggbb" custom one."""
    name = str(name)
    if "#" in name:
        return QColor("#" + name.partition("#")[2])
    spec = cg.MATERIALS.get(name)
    rgb = spec["colour"][:3] if spec else _OTHER.get(name, _OTHER["unknown"])
    return QColor.fromRgbF(float(rgb[0]), float(rgb[1]), float(rgb[2]))


def _fmt(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _font(painter, size, bold=False):
    f = QFont(painter.font())
    f.setPointSizeF(size)
    f.setBold(bold)
    painter.setFont(f)


class _PartsView(QWidget):
    """Parts projected onto one plane, painted back to front."""

    title = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._derived = None
        self.setMinimumSize(380, 200)

    def set_data(self, values, derived, context=None):
        self._derived = derived
        self.update()

    def _rows(self, derived):
        """[(depth key, [(u, v)] polygon, material)] in drawing units, v UP."""
        raise NotImplementedError

    def _caption(self, derived):
        return ""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(255, 255, 255))
        p.setPen(QPen(_INK))
        _font(p, 8.5, bold=True)
        p.drawText(QPointF(8, 16), self.title)
        d = self._derived
        if not d or not d.get("parts"):
            p.end()
            return
        _font(p, 8)
        p.setPen(QPen(_DIM))
        p.drawText(QPointF(130, 16), self._caption(d))
        rows = sorted(self._rows(d), key=lambda r: r[0])
        us = [u for _k, poly, _m in rows for u, _v in poly]
        vs = [v for _k, poly, _m in rows for _u, v in poly]
        u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
        top, margin = 26.0, 14.0
        k = min((self.width() - 2 * margin) / max(u1 - u0, 1.0),
                (self.height() - top - margin) / max(v1 - v0, 1.0))
        if k <= 0:
            p.end()
            return
        ox = (self.width() - (u1 - u0) * k) / 2.0
        oy = top + (self.height() - top - margin + (v1 - v0) * k) / 2.0
        for _key, poly, material in rows:
            p.setPen(QPen(_INK, 0.6))
            p.setBrush(QBrush(material_colour(material)))
            p.drawPolygon(QPolygonF([QPointF(ox + (u - u0) * k, oy - (v - v0) * k)
                                     for u, v in poly]))
        p.end()


class CabinetFrontView(_PartsView):
    title = "Front elevation"

    def sizeHint(self):
        return QSize(460, 340)

    def _caption(self, d):
        w, _depth = d["footprint"]
        return (f"{_fmt(w)} in wide · {_fmt(d['height'])} in to the top"
                + (f" · {d['code']}" if d.get("code") else ""))

    def _rows(self, d):
        rows = []
        for part in d["parts"]:
            xs = [x for x, _f in part.quad]
            front = max(f for _x, f in part.quad)
            rows.append((front, [(min(xs), part.z0), (max(xs), part.z0),
                                 (max(xs), part.z1), (min(xs), part.z1)],
                         d["materials"].get(part.role, "unknown")))
        return rows


class CabinetPlanView(_PartsView):
    title = "Plan"

    def sizeHint(self):
        return QSize(460, 180)

    def _caption(self, d):
        w, depth = d["footprint"]
        return f"{_fmt(w)} x {_fmt(depth)} in · wall at the top"

    def _rows(self, d):
        # seen from above: the highest part is painted last; the wall (f = 0)
        # is at the top of the drawing, so v = -f
        return [(part.z1, [(x, -f) for x, f in part.quad],
                 d["materials"].get(part.role, "unknown")) for part in d["parts"]]


class CabinetPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.front = CabinetFrontView(self)
        self.plan = CabinetPlanView(self)
        lay.addWidget(self.front, 2)
        lay.addWidget(self.plan, 1)
        self.setAccessibleName("Cabinet preview")

    def set_data(self, values, derived, context=None):
        self.front.set_data(values, derived, context)
        self.plan.set_data(values, derived, context)


# --------------------------------------------------------------------------
# 0436: the wet room shows a SCHEMATIC elevation of its fixed (plumbing) wall --
# the wall the shower head is on, marked with a blue dot in the plan -- with the
# head drawn like a real valve/riser/head rather than the 3D's crude oval. The
# VIEW follows the fixed wall: head on the BACK wall is a front view; on the
# RIGHT wall a side view; on the LEFT wall a mirrored side view.
# --------------------------------------------------------------------------
_CHROME = QColor(96, 102, 110)
_CHROME_LT = QColor(150, 156, 164)
_WALL_TINT = {"tile": QColor(226, 220, 208), "glass": QColor(212, 229, 236),
              "panel": QColor(236, 234, 228)}


_EDGE_WALLS = {"back": ("left", "right"), "front": ("left", "right"),
               "left": ("front", "back"), "right": ("front", "back")}


def tub_elevation_span(st, fixed, U):
    """Where the freestanding tub falls on the fixed-wall elevation: (centre,
    half-width) in inches along that wall's u-axis. Looking at the front/back
    wall we see the tub's WIDTH at its 'across' position; looking at a side wall
    we see its LENGTH at its 'along' position (mirrored for the far side so
    left/right read correctly). So the tub re-projects when the fixed wall
    changes. The centre is clamped to keep the silhouette inside the wall."""
    tlen = float(st.get("tub_length_in", 60.0))
    twid = float(st.get("tub_width_in", 32.0))
    across = float(st.get("tub_x_in", U / 2.0))          # from the left wall
    along = float(st.get("tub_y_in", U / 2.0))           # from the front wall
    # tub_rotated runs the LONG axis across the room, so the silhouette we see on
    # a front/back wall is the LENGTH, and on a side wall the WIDTH (swapped)
    rot = bool(st.get("tub_rotated", False))
    fb_half, lr_half = ((tlen / 2.0, twid / 2.0) if rot
                        else (twid / 2.0, tlen / 2.0))
    if fixed == "back":
        uc, half = across, fb_half
    elif fixed == "front":
        uc, half = U - across, fb_half
    elif fixed == "left":
        uc, half = along, lr_half
    else:                                                # right
        uc, half = U - along, lr_half
    if 2.0 * half < U:
        uc = min(max(uc, half), U - half)
    else:
        uc, half = U / 2.0, min(half, U / 2.0)
    return uc, half


def control_placement(fixed_side, control_side):
    """How the controls read in the fixed-wall elevation: 'face' (on the viewed
    wall, drawn at its offset), 'left_edge'/'right_edge' (on a side wall, drawn
    at that edge as a side glyph -- its offset shows only in the plan), or
    'opposite' (the far wall, drawn face-on as a fallback)."""
    if control_side == fixed_side:
        return "face"
    left_wall, right_wall = _EDGE_WALLS[fixed_side]
    if control_side == left_wall:
        return "left_edge"
    if control_side == right_wall:
        return "right_edge"
    return "opposite"


class WetRoomElevationView(QWidget):
    """A true-scale, FACE-ON elevation of the fixed (plumbing) wall -- the wall
    the blue dot marks -- at the room's full width (or depth) and height. Every
    checked shower piece is drawn at its own offset and height: a wall head as a
    bell with NO riser, a rain head as a flat disc on a ceiling drop, a hand
    rinse as a handset on a looping hose. The controls sit on the fixed wall at
    their offset, or -- when they ride a side wall -- at that edge as a side
    glyph (their offset then shows only in the plan)."""
    title = "Fixed wall elevation"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._st = None
        self.setMinimumSize(240, 180)

    def sizeHint(self):
        return QSize(300, 260)

    def set_data(self, values, derived, context=None):
        self._st = dict(values) if values else None
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(255, 255, 255))
        p.setPen(QPen(_INK))
        _font(p, 8.5, bold=True)
        p.drawText(QPointF(8, 16), self.title)
        st = self._st
        if not st:
            p.end()
            return
        fixed = st.get("fixed_side", "back")
        h = float(st.get("height_in", 90.0))
        U = float(st["width_in"] if fixed in ("front", "back")
                  else st["depth_in"])
        wtype = st.get("type_" + fixed, "tile")
        _font(p, 8)
        p.setPen(QPen(_DIM))
        p.drawText(QPointF(130, 16),
                   f"the {fixed} wall · {_fmt(U)} × {_fmt(h)} in")

        # inch box: u across [0, U] (the wall, left to right), v up [0, h].
        top, margin = 26.0, 16.0
        k = min((self.width() - 2 * margin) / max(U, 1.0),
                (self.height() - top - margin) / max(h, 1.0))
        if k <= 0:
            p.end()
            return
        ox = (self.width() - U * k) / 2.0
        oy = top + (self.height() - top - margin + h * k) / 2.0

        def pt(u, v):
            return QPointF(ox + u * k, oy - v * k)

        def sc(inch):
            return inch * k

        # the wall backdrop, tinted and textured by its type
        tint = _WALL_TINT.get(wtype, _WALL_TINT["tile"])
        p.setPen(QPen(_CHROME_LT, 1.0))
        p.setBrush(QBrush(tint))
        p.drawRect(QRectF(pt(0.0, h), pt(U, 0.0)))
        if wtype == "tile":                              # faint tile courses
            p.setPen(QPen(QColor(255, 255, 255, 150), 0.0))
            u = 8.0
            while u < U:
                p.drawLine(pt(u, 0.0), pt(u, h))
                u += 8.0
            v = 8.0
            while v < h:
                p.drawLine(pt(0.0, v), pt(U, v))
                v += 8.0
        elif wtype == "glass":                           # a couple of mullions
            p.setPen(QPen(QColor(255, 255, 255, 120), 0.0))
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                p.drawLine(pt(U * frac, 0.0), pt(U * frac, h))
        p.setPen(QPen(_INK, 1.4))                        # floor line
        p.drawLine(pt(0.0, 0.0), pt(U, 0.0))

        self._draw_tub(p, pt, sc, st, fixed, U, h)
        self._draw_trim(p, pt, sc, st, U, h)
        p.end()

    def _draw_tub(self, p, pt, sc, st, fixed, U, h):
        """The freestanding tub, seen through the fixed wall as HIDDEN (dashed)
        lines. Its place in the view re-projects when the fixed wall changes:
        looking at the front/back wall we see its WIDTH at its 'across' position;
        looking at a side wall we see its LENGTH at its 'along' position."""
        if not st.get("tub_on", True):     # the tub is switched off: nothing here
            return
        th = min(float(st.get("tub_height_in", 22.0)), h)
        uc, half = tub_elevation_span(st, fixed, U)
        p.setPen(QPen(QColor(150, 120, 96), 1.1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        body = QRectF(pt(uc - half, th), pt(uc + half, 0.0)).normalized()
        p.drawRoundedRect(body, sc(2.4), sc(2.4))
        p.drawLine(pt(uc - half + 1.6, th - 2.2), pt(uc + half - 1.6, th - 2.2))

    def _draw_trim(self, p, pt, sc, st, U, h):
        chrome = QPen(_CHROME, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        thin = QPen(_CHROME, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        hose_pen = QPen(QColor(44, 46, 50), 3.0, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap)
        dark = QColor(92, 97, 104)

        def ell(u, v, rx, ry, fill=_CHROME_LT, pen=thin):
            p.setPen(pen)
            p.setBrush(QBrush(fill) if fill is not None
                       else Qt.BrushStyle.NoBrush)
            p.drawEllipse(pt(u, v), sc(rx), sc(ry))

        def clampu(u):
            return min(max(u, 0.0), U)

        # ---- the rain head: a flat disc on a short drop from the ceiling
        if st.get("head_rain"):
            u = clampu(float(st["rain_offset_in"]))
            v = min(float(st["rain_height_in"]), h)
            p.setPen(chrome)
            p.drawLine(pt(u, min(v + 6.0, h)), pt(u, v + 1.2))
            ell(u, v + 0.6, 1.4, 1.0)                     # hub
            ell(u, v, 6.0, 1.4, _CHROME_LT, QPen(_CHROME, 1.0))  # disc
            p.setPen(QPen(_CHROME_LT, 0.0))
            for dd in (-4.5, -3.0, -1.5, 0.0, 1.5, 3.0, 4.5):
                p.drawLine(pt(u + dd, v - 1.4), pt(u + dd, v - 5.0))

        # ---- the wall head: a bell that flares down, with NO vertical riser
        if st.get("head_wall"):
            u = clampu(float(st["wall_offset_in"]))
            v = min(float(st["wall_height_in"]), h)
            self._bell(p, pt, sc, u, v)

        # ---- the hand rinse: a handset on a bracket with a looping hose
        if st.get("head_rinse"):
            u = clampu(float(st["rinse_offset_in"]))
            v = min(float(st["rinse_height_in"]), h)
            p.setPen(thin)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(pt(u - 1.0, v + 1.2), pt(u + 1.0, v + 1.2))  # bracket
            ell(u, v, 2.3, 1.1, dark, thin)               # spray face
            p.setPen(chrome)
            p.drawLine(pt(u, v - 1.1), pt(u, v - 4.2))    # handle
            ell(u, v - 4.8, 1.1, 0.9)                     # grip end
            hx = clampu(u + 8.0)
            hose = QPainterPath(pt(u, v - 5.6))
            hose.cubicTo(pt(u, v - 14.0), pt(hx, v - 12.0), pt(hx, v - 2.0))
            p.setPen(hose_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(hose)

        # ---- the controls: face-on at their offset, or at a side edge
        fixed = st.get("fixed_side", "back")
        place = control_placement(fixed, st.get("control_side", fixed))
        cv = min(float(st["control_height_in"]), h)
        if place in ("face", "opposite"):
            cu = clampu(float(st["control_offset_in"]))
            ell(cu, cv, 3.3, 3.3, QColor(214, 219, 224), QPen(_CHROME_LT, 1.0))
            ell(cu, cv, 1.9, 1.9, _CHROME, thin)
            p.setPen(QPen(_CHROME, 2.6, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(pt(cu, cv), pt(cu - 3.0, cv + 3.2))
            ell(cu - 3.6, cv + 3.6, 1.2, 0.8, _CHROME, thin)
        else:
            out = 1.0 if place == "left_edge" else -1.0
            cu = 0.0 if place == "left_edge" else U
            p.setPen(QPen(_CHROME_LT, 1.0))              # a wall plate...
            p.setBrush(QBrush(QColor(224, 227, 231)))
            plate = QRectF(pt(cu, cv + 3.4), pt(cu + out * 1.8, cv - 3.4))
            p.drawRoundedRect(plate.normalized(), sc(0.9), sc(0.9))
            p.setPen(chrome)                             # ...lever into the room
            p.drawLine(pt(cu + out * 1.4, cv), pt(cu + out * 4.4, cv + 2.6))
            ell(cu + out * 4.8, cv + 3.0, 1.1, 0.8, _CHROME, thin)

    def _bell(self, p, pt, sc, u, v):
        """A trumpet/bell wall head flaring downward from (u, v)."""
        top_w, bot_w = 1.5, 3.4
        path = QPainterPath(pt(u - top_w, v))
        path.lineTo(pt(u + top_w, v))
        path.lineTo(pt(u + bot_w, v - 4.3))
        path.quadTo(pt(u, v - 5.6), pt(u - bot_w, v - 4.3))
        path.closeSubpath()
        p.setPen(QPen(_CHROME, 1.0))
        p.setBrush(QBrush(QColor(222, 226, 230)))
        p.drawPath(path)
        p.setPen(QPen(_CHROME_LT, 0.8))                       # the lit underside
        p.setBrush(QBrush(QColor(238, 241, 244)))
        p.drawEllipse(pt(u, v - 4.4), sc(bot_w), sc(0.8))
        p.setPen(QPen(_CHROME_LT, 0.0))                       # a little spray
        for d in (-1.8, 0.0, 1.8):
            p.drawLine(pt(u + d, v - 5.2), pt(u + d, v - 8.2))


class WetRoomPlanInset(QWidget):
    """The wet-room plan symbol (cg.wet_room_plan), painted the way items.py
    paints it so the blue fixed-wall dot shows."""
    title = "Plan"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._st = None
        self.setMinimumSize(240, 110)

    def sizeHint(self):
        return QSize(300, 150)

    def set_data(self, values, derived, context=None):
        self._st = dict(values) if values else None
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(255, 255, 255))
        p.setPen(QPen(_INK))
        _font(p, 8.5, bold=True)
        p.drawText(QPointF(8, 16), self.title)
        st = self._st
        if not st:
            p.end()
            return
        prims = cg.wet_room_plan(st)
        w = float(st["width_in"])
        d = float(st["depth_in"])
        top, margin = 24.0, 12.0
        k = min((self.width() - 2 * margin) / max(w, 1.0),
                (self.height() - top - margin) / max(d, 1.0))
        ox = self.width() / 2.0                     # x is centred in [-w/2, w/2]
        oy = top + (self.height() - top - margin - d * k) / 2.0

        # The plan is always oriented with the BACK wall (f = d) at the top and
        # the FRONT wall (f = 0) at the bottom, whichever wall the fixtures are
        # on (Patrick, 2026-12-13) -- so f maps UP the drawing.
        def pt(x, f):
            return QPointF(ox + x * k, oy + (d - f) * k)

        for prim in prims:
            op = prim[0]
            if op in ("outline", "fillrect"):
                _o, x0, f0, x1, f1 = prim
                p.setPen(QPen(_INK, 1.0) if op == "outline" else Qt.PenStyle.NoPen)
                p.setBrush(QColor(248, 250, 252))
                p.drawRect(QRectF(pt(x0, f0), pt(x1, f1)))
            elif op == "wall":                      # a solid wall: thick line
                _o, x0, f0, x1, f1 = prim
                p.setPen(QPen(_INK, 2.4))
                p.drawLine(pt(x0, f0), pt(x1, f1))
            elif op in ("line", "dline"):
                _o, x0, f0, x1, f1 = prim
                p.setPen(QPen(_INK, 1.6 if op == "line" else 1.0,
                              Qt.PenStyle.DashLine if op == "dline"
                              else Qt.PenStyle.SolidLine))
                p.drawLine(pt(x0, f0), pt(x1, f1))
            elif op == "gline":                     # a glass wall: blue dashed
                _o, x0, f0, x1, f1 = prim
                p.setPen(QPen(QColor(90, 150, 185), 1.3, Qt.PenStyle.DashLine))
                p.drawLine(pt(x0, f0), pt(x1, f1))
            elif op == "poly":
                _o, style, points = prim
                p.setPen(QPen(_INK, 1.0, Qt.PenStyle.DashLine
                              if style == "dashed" else Qt.PenStyle.SolidLine))
                p.setBrush(QColor(255, 255, 255))
                p.drawPolygon(QPolygonF([pt(x, f) for x, f in points]))
            elif op == "dot":
                _o, cx, cf, r = prim
                p.setPen(QPen(_INK, 0.9))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(pt(cx, cf), r * k, r * k)
            elif op == "bluedot":
                _o, cx, cf, r = prim
                blue = QColor(0, 110, 255)
                p.setPen(QPen(blue, 0.6))
                p.setBrush(QBrush(blue))
                p.drawEllipse(pt(cx, cf), r * k, r * k)
        # the plan is always back-at-top / front-at-bottom, so label those edges
        # (the blue dot, drawn above, marks whichever wall carries the fixtures)
        _font(p, 8)
        p.setPen(QPen(QColor(0, 110, 255)))
        p.drawText(QRectF(pt(0.0, d).x() - 24, pt(0.0, d).y() - 1, 48, 12),
                   Qt.AlignmentFlag.AlignCenter, "(back)")
        p.setPen(QPen(_DIM))
        p.drawText(QRectF(pt(0.0, 0.0).x() - 24, pt(0.0, 0.0).y() - 11, 48, 12),
                   Qt.AlignmentFlag.AlignCenter, "(front)")
        p.end()


class WetRoomPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.elevation = WetRoomElevationView(self)
        self.plan = WetRoomPlanInset(self)
        lay.addWidget(self.elevation, 2)
        lay.addWidget(self.plan, 1)
        self.setAccessibleName("Wet room preview")

    def set_data(self, values, derived, context=None):
        self.elevation.set_data(values, derived, context)
        self.plan.set_data(values, derived, context)
