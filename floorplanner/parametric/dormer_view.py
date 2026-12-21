"""The dormer preview for the properties dialog (PyQt6): the GABLE END in the
CENTRE with a SIDE elevation beside it -- the dormer's box unfolded about the
gable -- all drawn TO SCALE at ONE shared scale, so the level's floor and the
orange ceiling line run straight across the panels, and the row JUSTIFIED to the
TOP of the canvas (Patrick, 0360).

The gable end shows the roof line, the floor, the ceiling line, the wall the
user drew under the face (when there is one) and its windows and doors at their
sill and head. Each SIDE is a TRUE left projection: the cheek wall solid, the
host roof's line DASHED and labelled "host roof" -- the plane the dormer sits on
-- and the dormer's OWN roof as a HIDDEN dashed line (ridge at the top, front
rake hanging over the face by the overhang, back dying into the host roof). The
right side is drawn only when the
dormer is NOT symmetric; a symmetric dormer's right side is the left's mirror, so
it is dropped (Patrick, 0360). LOOK-ONLY (Patrick, 0356):
openings are edited on the wall in the plan. An opening ABOVE the ceiling line is
legitimate (the gable rises above it) and is drawn like any other; one the roof
line cuts is red. Every number is `dormer_geometry`'s (`face_profile`,
`face_openings`, `side_profile`, `side_openings`), computed by `DormerKind`.
"""

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPen,
                         QPolygonF)
from PyQt6.QtWidgets import QWidget

_INK = QColor(31, 41, 55)
_DIM = QColor(71, 85, 105)
_REF = QColor(150, 160, 175)           # the dashed dormer-roof reference
_WALL = QColor(241, 245, 249)
_ROOFBAND = QColor(224, 226, 230)      # a shed's roof seen end-on, filled
_GLASS = QColor(205, 225, 245)
_DOOR = QColor(226, 214, 196)
_BAD = QColor(185, 28, 28)
_CEILING = QColor(234, 120, 20)        # the knee-line orange


def _fmt(x, places=1):
    return f"{x:.{places}f}".rstrip("0").rstrip(".")


def _extent(points):
    xs = [x for x, _z in points]
    return (min(xs), max(xs)) if xs else (0.0, 1.0)


class DormerFaceView(QWidget):
    """Three elevations in a row: the gable end centred, a side on each flank."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._derived = None
        self.setMinimumSize(560, 360)
        self.setAccessibleName("Dormer gable end and side elevations")

    def sizeHint(self):
        return QSize(740, 420)

    def set_data(self, values, derived, context=None):
        del values, context
        self._derived = derived
        self.update()

    # -- what to draw --------------------------------------------------------
    def panels(self):
        """[(title, panel)] in ROW order (left | gable | [right]). A panel:
        `wall` and `roof` point lists `(across, z)`, `host` (the host roof's
        line, dashed and labelled -- a side only, else None), `openings`,
        `has_wall`, `flip` (draw across right-to-left), `face_mark` (a side,
        whose face/gable end -- toward the centre -- is labelled).

        The right side is dropped when the dormer is symmetric (its right is
        the left mirrored), so a symmetric dormer reads as [left | gable]."""
        d = self._derived
        if not d or not d.get("face_profile"):
            return []
        prof = d["face_profile"]
        state = d.get("state") or {}
        shed = state.get("form") == "shed"
        gable = ("Front" if shed else "Gable end", {
            "wall": prof["wall"], "roof": prof["roof"], "host": None,
            "openings": d.get("face_openings") or [],
            "has_wall": bool(d.get("face_wall")), "flip": False,
            "face_mark": False, "roof_fill": shed,   # the shed's roof band, filled
            "eave_z": prof.get("eave_z"),            # overhang front edge (shed)
            "label": f"ridge {_fmt(prof['peak'][1])} in"})
        # ONE side beside the face: a symmetric gable's right is the left
        # mirrored, and a symmetric SHED's two sides read the same trapezoid,
        # so both drop to [left | front]; a free (asymmetric) dormer shows both.
        symmetric = bool(state.get("symmetric", True))
        want = ("left",) if symmetric else ("left", "right")
        sides = {}
        for side in want:
            info = (d.get("sides") or {}).get(side)
            if not info:
                continue
            sp = info["profile"]
            sides[side] = (f"{side.capitalize()} side", {
                "wall": sp["wall"], "roof": sp["roof"], "host": sp["host"],
                "ridge": sp.get("ridge"),
                "eave_bottom": sp.get("eave_bottom"),   # the fascia: above it is
                "face_hidden": sp.get("face_hidden"),   # roof; the face hidden line
                "openings": info["openings"], "has_wall": bool(info["wall"]),
                # the box unfolded about the gable: each cheek's face/gable end
                # sits toward the CENTRE -- left cheek's face on its right (so
                # flip), right cheek's on its left. Still each an exterior view.
                "flip": side == "left", "face_mark": True,
                "label": f"top {_fmt(sp['top'])} in"})
        return ([sides["left"]] if "left" in sides else []) + [gable] \
            + ([sides["right"]] if "right" in sides else [])

    # -- drawing -------------------------------------------------------------
    def _text(self, p, size, bold=False):
        f = QFont(p.font())
        f.setPointSizeF(size)
        f.setBold(bold)
        p.setFont(f)

    def _panel_x_extent(self, pn):
        pts = list(pn["wall"]) + list(pn["roof"])
        if pn.get("ridge"):                    # the ridge runs back past the wall
            pts += list(pn["ridge"])
        pts += [(o[k], 0.0) for o in pn["openings"] for k in ("x0", "x1")]
        return _extent(pts)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(255, 255, 255))
        row = self.panels()
        if not row:
            p.setPen(QPen(_DIM))
            self._text(p, 10)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "No dormer to draw with these values")
            p.end()
            return
        ceiling = self._derived.get("ceiling_in")

        def panel_zs(pn):
            zs = [z for _x, z in list(pn["wall"]) + list(pn["roof"])]
            if pn.get("host"):                 # the host line is the reference
                zs += [z for _x, z in pn["host"]]
            if pn.get("ridge"):                # the dormer roof rises to the ridge
                zs += [z for _x, z in pn["ridge"]]
            zs += [o["head_in"] for o in pn["openings"]]
            return zs
        z_hi = max([z for _t, pn in row for z in panel_zs(pn)] + [1.0])

        W, H = float(self.width()), float(self.height())
        m_t, m_b = 30.0, 26.0                  # title / foot labels
        m_x = 10.0                             # a panel's side margin
        H_use = max(H - m_t - m_b, 10.0)

        n = len(row)
        if n == 3:
            fracs = [0.29, 0.42, 0.29]
        elif n == 2:
            fracs = [0.5, 0.5]
        else:
            fracs = [1.0]
        lefts, widths, acc = [], [], 0.0
        for fr in fracs:
            lefts.append(acc * W)
            widths.append(fr * W)
            acc += fr

        # ONE shared scale: fit the tallest panel vertically AND the widest
        # panel horizontally, so every panel is to-scale and comparable.
        exts = [self._panel_x_extent(pn) for _t, pn in row]
        k = H_use / z_hi
        for (lo, hi), cw in zip([e for e in exts], widths, strict=False):
            usable = max(cw - 2 * m_x, 10.0)
            if hi - lo > 1e-6:
                k = min(k, usable / (hi - lo))

        # JUSTIFY TO THE TOP: the drawing is k * z_hi tall; drop ONE floor
        # baseline that far below the top margin (never past the foot margin),
        # so a width-limited row rides the top of the canvas, not its middle.
        oz = m_t + min(z_hi * k, H_use)

        for i, (title, pn) in enumerate(row):
            cell = QRectF(lefts[i], 0.0, widths[i], H)
            p.save()
            p.setClipRect(cell)                # a panel stays in its own cell
            self._panel(p, cell, title, pn, ceiling, k, oz, m_x, exts[i])
            p.restore()
        p.end()

    def _panel(self, p, cell, title, pn, ceiling, k, oz, m_x, ext):
        x_lo, x_hi = ext
        usable = max(cell.width() - 2 * m_x, 10.0)
        pad = (usable - (x_hi - x_lo) * k) / 2.0
        x0 = cell.left() + m_x + pad
        flip = pn["flip"]

        def q(x, z, lo=x_lo, hi=x_hi):
            along = (hi - x) if flip else (x - lo)
            return QPointF(x0 + along * k, oz - z * k)

        # the wall
        if pn["has_wall"]:
            p.setPen(QPen(_INK, 1.2))
            p.setBrush(QBrush(_WALL))
        else:
            p.setPen(QPen(_DIM, 1.0, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([q(x, z) for x, z in pn["wall"]]))

        # the floor and the ceiling line (shared scale -> straight across)
        p.setPen(QPen(_INK, 1.6))
        p.drawLine(QPointF(cell.left() + m_x, oz),
                   QPointF(cell.right() - m_x, oz))
        self._text(p, 8)
        if ceiling is not None and ceiling * k < oz - cell.top():
            cy = oz - ceiling * k
            p.setPen(QPen(_CEILING, 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(cell.left() + m_x, cy),
                       QPointF(cell.right() - m_x, cy))
            if title == "Gable end":
                p.drawText(QRectF(cell.left() + m_x, cy - 15,
                                  cell.width() - 2 * m_x, 13),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                           f"ceiling {_fmt(ceiling)}")

        # the host roof's line -- the plane the dormer sits on -- dashed and
        # labelled, the reference the short cheek reads against (Patrick, 0360)
        if pn["host"]:
            a, b = q(*pn["host"][0]), q(*pn["host"][1])
            p.setPen(QPen(_REF, 1.4, Qt.PenStyle.DashLine))
            p.drawLine(a, b)
            mid = QPointF((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0)
            p.setPen(QPen(_DIM))
            self._text(p, 7)
            p.drawText(QRectF(mid.x() - 44, mid.y() - 15, 88, 12),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                       "host roof")

        # the dormer's OWN roof in this projection is the SOLID outline of the
        # roof -- eave over the face by the overhang, front rake up to the ridge,
        # back rake down to the host -- drawn at the END (on top), a closed
        # polygon. The parts of the cheek the roof hides read as hidden lines
        # (Patrick 2026-12-20, reversing the 0361 all-hidden convention).

        # A shed's FRONT draws its single roof plane as a FILLED BAND, from the
        # front eave (which OVERHANGS the face -- so it sits just below the wall
        # top and reaches past the sides) up to the back ridge. It is drawn
        # BEFORE the windows so a window rising behind the overhang shows through
        # it as a hidden (dashed) line (Patrick 2026-12-20).
        if pn.get("roof_fill"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(_ROOFBAND))
            p.drawPolygon(QPolygonF([q(x, z) for x, z in pn["roof"]]))

        # The HIDDEN region(s) of this panel -- where a window (or the part of it
        # there) is behind a roof and draws as a dashed HIDDEN line. A SHED front
        # hides behind its eave overhang (gray, already approved). A GABLE SIDE
        # hides the part BELOW the host-roof line (buried in the main house roof)
        # and any part ABOVE the dormer eave (into the dormer roof); a GABLE END
        # hides the part ABOVE the rakes (behind the dormer roof). The gable's
        # hidden lines are dashed RED. A window straddling a boundary draws solid
        # where it shows and dashed where it is hidden (Patrick 2026-12-20).
        # Each hidden zone has its OWN pen: an ordinary GRAY dashed line where a
        # window is simply hidden behind a roof (tucked under the eave, say), but
        # RED where it is where it cannot be -- poking up through the dormer roof
        # above the cheek wall, or buried below the host roof (Patrick 2026-12-20).
        hidden_zones = []                               # (region, pen)
        gray = QPen(_REF, 1.1, Qt.PenStyle.DashLine)
        red = QPen(_BAD, 1.3, Qt.PenStyle.DashLine)

        def _rect_above(y):
            r = QPainterPath()
            r.addRect(QRectF(cell.left(), cell.top(), cell.width(),
                             max(y - cell.top(), 0.0)))
            return r

        def _below_host():
            a, b = q(*pn["host"][0]), q(*pn["host"][1])
            if abs(b.x() - a.x()) <= 1e-6:
                return None
            sc = (b.y() - a.y()) / (b.x() - a.x())
            yl = a.y() + sc * (cell.left() - a.x())
            yr = a.y() + sc * (cell.right() - a.x())
            r = QPainterPath()
            r.addPolygon(QPolygonF([
                QPointF(cell.left(), yl), QPointF(cell.right(), yr),
                QPointF(cell.right(), cell.bottom()), QPointF(cell.left(), cell.bottom())]))
            return r

        eave_z = pn.get("eave_z")
        eb = pn.get("eave_bottom")
        if eave_z is not None:                          # shed front: above the eave
            hidden_zones.append((_rect_above(oz - eave_z * k), gray))
        elif eb is not None:                            # a gable CHEEK
            wall_top = max((z for _x, z in pn["wall"]), default=eb)
            ey, wy = oz - eb * k, oz - wall_top * k
            if ey - wy > 0.5:                           # under the eave overhang,
                band = QPainterPath()                   # still on the wall -> GRAY
                band.addRect(QRectF(cell.left(), wy, cell.width(), ey - wy))
                hidden_zones.append((band, gray))
            hidden_zones.append((_rect_above(wy), red))  # above the cheek top -> RED
            if pn.get("host"):                          # buried below the host -> RED
                bh = _below_host()
                if bh is not None:
                    hidden_zones.append((bh, red))
        elif pn.get("host"):                            # a SHED side (host diagonal)
            path = QPainterPath()
            bh = _below_host()
            if bh is not None:
                path.addPath(bh)
            wall_top = max((z for _x, z in pn["wall"]), default=None)
            if wall_top is not None:                    # above the dormer eave
                path.addPath(_rect_above(oz - wall_top * k))
            hidden_zones.append((path, red))
        elif title == "Gable end" and pn.get("roof"):   # above the rakes
            pts = [q(x, z) for x, z in pn["roof"]]
            path = QPainterPath()
            path.addPolygon(QPolygonF(
                pts + [QPointF(cell.right(), cell.top()),
                       QPointF(cell.left(), cell.top())]))
            hidden_zones.append((path, red))

        hidden_all = None
        if hidden_zones:
            hidden_all = QPainterPath()
            for hp, _pen in hidden_zones:
                hidden_all = hidden_all.united(hp)

        def _draw_opening(o, pen=None):
            """One opening's outline. A `pen` => a dashed HIDDEN line (the part
            behind a roof), no fill; else solid with its glass/door fill. The
            caller clips each pass to the visible region or to a hidden zone."""
            if pen is not None:
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                # a part behind a roof is shown hidden, not flagged -- so the
                # visible part is "bad" only if it overlaps or runs off the wall
                # (through_roof alone is just the hidden part, handled above).
                bad = o["overlaps"] or o["off_wall"] or (
                    o["through_roof"] and hidden_all is None)
                p.setPen(QPen(_BAD if bad else _INK, 1.6 if bad else 1.1))
                p.setBrush(QBrush(_DOOR if o.get("kind") in ("door", "gate", "cased")
                                  else _GLASS))
            box = QRectF(q(o["x0"], o["head_in"]),
                         q(o["x1"], o["sill_in"])).normalized()
            shape = o.get("shape", "rect")
            if shape == "round":
                p.drawEllipse(box)
            elif shape == "octagon":
                cx, cy = box.width() * 0.2929, box.height() * 0.2929
                p.drawPolygon(QPolygonF([
                    QPointF(box.left() + cx, box.top()),
                    QPointF(box.right() - cx, box.top()),
                    QPointF(box.right(), box.top() + cy),
                    QPointF(box.right(), box.bottom() - cy),
                    QPointF(box.right() - cx, box.bottom()),
                    QPointF(box.left() + cx, box.bottom()),
                    QPointF(box.left(), box.bottom() - cy),
                    QPointF(box.left(), box.top() + cy)]))
            else:
                p.drawRect(box)
            return box

        for o in pn["openings"]:
            bad = o["overlaps"] or o["off_wall"] or (
                o["through_roof"] and hidden_all is None)
            box = QRectF(q(o["x0"], o["head_in"]),
                         q(o["x1"], o["sill_in"])).normalized()
            if hidden_all is not None and hidden_all.intersects(box):
                # solid where it shows, then each hidden zone in its OWN pen
                visible = QPainterPath()
                visible.addRect(QRectF(cell))
                visible = visible.subtracted(hidden_all)
                p.save()
                p.setClipPath(visible, Qt.ClipOperation.IntersectClip)
                _draw_opening(o)
                p.restore()
                for hp, pen in hidden_zones:
                    if hp.intersects(box):
                        p.save()
                        p.setClipPath(hp, Qt.ClipOperation.IntersectClip)
                        _draw_opening(o, pen)
                        p.restore()
            else:
                _draw_opening(o)
            if box.width() > 34 and box.height() > 22:
                p.setPen(QPen(_BAD if bad else _DIM))
                self._text(p, 7.5)
                label = str(o.get("code") or "")
                if o.get("kind") != "door":
                    label += f"\nsill {_fmt(o['sill_in'])}"
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, label.strip())

        # the roof line on top, solid. A shed's FRONT is a CLOSED band whose
        # BOTTOM edge is the front EAVE -- drawn as a solid black line (Patrick
        # 2026-12-20) -- and whose face wall top sits BEHIND the overhang, so that
        # line is HIDDEN (dashed). A gable/side roof is an open rake.
        p.setBrush(Qt.BrushStyle.NoBrush)
        roof_pts = QPolygonF([q(x, z) for x, z in pn["roof"]])
        if pn.get("roof_fill"):
            p.setPen(QPen(_INK, 2.4))
            p.drawPolygon(roof_pts)                 # closed -> the eave edge is solid
            wall_top = max((z for _x, z in pn["wall"]), default=None)
            if wall_top is not None:
                ends = [q(x, z) for x, z in pn["wall"] if abs(z - wall_top) < 1e-6]
                if len(ends) >= 2:
                    p.setPen(QPen(_REF, 1.3, Qt.PenStyle.DashLine))
                    p.drawLine(ends[0], ends[-1])   # the face top, behind the eaves
        elif pn.get("ridge"):
            # a SIDE: the roof silhouette (eave + front rake + ridge + back rake)
            # is the SOLID outline; the `ridge` points close through the eave.
            p.setPen(QPen(_INK, 2.4))
            p.drawPolygon(QPolygonF([q(x, z) for x, z in pn["ridge"]]))
        else:
            p.setPen(QPen(_INK, 2.4))
            p.drawPolyline(roof_pts)

        # the dormer FACE seen edge-on from a cheek: one vertical HIDDEN line at
        # the face, eave up to the ridge, standing behind the eave overhang
        # (Patrick 2026-12-20). Drawn after the roof so it reads on top.
        if pn.get("face_hidden"):
            (ax, az), (bx, bz) = pn["face_hidden"]
            p.setPen(QPen(_INK, 1.8, Qt.PenStyle.DashLine))
            p.drawLine(q(ax, az), q(bx, bz))

        # the title
        p.setPen(QPen(_INK if pn["has_wall"] else _DIM))
        self._text(p, 8.5, bold=True)
        note = "" if pn["has_wall"] else "  (no wall)"
        p.drawText(QRectF(cell.left(), cell.top() + 4, cell.width(), 18),
                   Qt.AlignmentFlag.AlignCenter,
                   f"{title}{note}  -  {pn['label']}")

        # a side's face/gable end (toward the centre), labelled
        if pn.get("face_mark"):
            fxp = q(pn["wall"][0][0], 0.0).x()
            p.setPen(QPen(_DIM))
            self._text(p, 7.5, bold=True)
            p.drawText(QRectF(fxp - 24, oz + 3, 48, 13),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                       "face")
