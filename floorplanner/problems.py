"""The "Malformed design file" report as a window that takes you there.

Patrick, 2026-10-07: *"I need a feature that lets me zoom into an area of a
design that has been opened when I get an error ... I want to be able to
click on the error items and have the tool take me to the point on the
design and zoom in."* The report used to be a modal `QMessageBox` with the
first three violations run together in one sentence; this is a non-modal
list of every violation. Selecting one switches to its level and fits the
view to the place it names (`design.locate`), with a margin so the
surroundings show; the status line says what was found and, when a message
names something the document does not hold, what was not.

`MainWindow.zoom_to_spot` is the navigation itself, on the window so a macro
or a test can call it without the dialog.

FOCUS ON SELECT (2026-12, Patrick): selecting a row does not only take the
view there -- it draws a HEAVY BLUE box tight around the SPECIFIC vertex/wall
the message names (`locate(..., precise=True)`), not the whole room, and the
view zooms to that same area. So "where exactly is the problem" is answered on
the plan, not just by the viewport moving. The box is the CLICKED one only (one
at a time) and closing the dialog takes it down. It is distinct from the thin
red at-a-glance boxes `Check plan` paints over every problem: red is the
overview, blue is the one you are looking at.

DECISION MODE (Phase 2): with `accept_text`/`on_accept`/`on_reject` the dialog
is non-modal but gates a decision -- the Save boundary. The plan stays
clickable so each finding can be inspected; the accept button runs the write,
and exactly one of accept/reject fires however the window is dismissed.
"""
from __future__ import annotations

import html
import math
import re
import textwrap

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from floorplanner.annotations import set_report_open   # 0265
from floorplanner.design.locate import locate
from floorplanner.plancheck import PlanCheckOverlay, ProblemSpot

#: the least the view shows around a problem, in inches, so a single vertex
#: or a 3ft door is not fitted to the whole window
MIN_VIEW_IN = 10 * 12.0
#: breathing room around the problem's own rectangle
MARGIN_IN = 3 * 12.0
#: the grey a dimmed row's text is painted, and the warning red a BLOCKING
#: (hard-invariant) row is painted, plus the data role each row's reason rides on
DIM_INK = QColor(150, 150, 150)
BLOCK_INK = QColor(200, 50, 30)
_REASON_ROLE = Qt.ItemDataRole.UserRole + 1


def _square_tooltip(text: str) -> str:
    """Wrap a long tooltip into a roughly SQUARE block, so it takes the least
    screen it can instead of stretching into one wide strip (Patrick). Qt sizes
    a RICH-text tooltip (one carrying tags) to its own content, so we hand it
    `<br>`-separated lines whose width is ~the square root of the length -- a
    square minimises the bounding box for fixed text. Short text is left plain."""
    text = " ".join(text.split())
    if len(text) <= 40:
        return text
    width = max(30, min(50, int(math.sqrt(len(text)) * 1.8)))
    lines = textwrap.wrap(text, width)
    return "<div>" + "<br>".join(html.escape(ln) for ln in lines) + "</div>"


class DesignProblemsDialog(QDialog):
    def __init__(self, win, title: str, head: str, messages, doc,
                 *, spots=None, dim=None, block=None, can_accept=True,
                 allow_override=False, accept_text=None,
                 on_accept=None, on_reject=None):
        super().__init__(win)
        self.win = win
        self.doc = doc
        n = len(list(messages))
        # UNIFY + ROW STYLES (2026-12, Patrick): every surface lists ALL the
        # plan's problems; a row a surface cannot act on is marked, never
        # filtered away, so nothing seems to vanish. Two per-row marks, each a
        # list parallel to `messages`:
        #   * `dim[i]`   -- a reason: this row is GREYED, shown for awareness
        #                   (off-floor / unplaceable). It is not the thing to do
        #                   here.
        #   * `block[i]` -- a reason: this row BLOCKS the accept action (a hard
        #                   invariant at Save). It is drawn in WARNING RED, bold,
        #                   so it stands OUT as the thing to clean up, with the
        #                   why-and-downstream in its tooltip (Patrick's ask: the
        #                   blocker must not look dismissible).
        # `can_accept=False` disables the accept button (Save); `allow_override`
        # then adds a "Save anyway" button so the user is never trapped.
        self._dim = list(dim) if dim is not None else [None] * n
        self._block = list(block) if block is not None else [None] * n
        # When given, `spots[i]` is the pre-resolved room-level `locate.Spot`
        # for row i (Check plan already has the geometry, and a gap names no id
        # to re-`locate`). Otherwise each row resolves its message on demand.
        self._spots = list(spots) if spots is not None else None
        # The HEAVY BLUE focus box drawn around the selected problem's precise
        # vertex/wall (one at a time), distinct from the thin red plan boxes:
        # a different colour, a heavier pen, a tighter pad, its own marker tag,
        # and a band just above the plan boxes so it reads on top of them.
        self._focus = None
        if getattr(win, "scene", None) is not None:
            self._focus = PlanCheckOverlay(
                win.scene, color=(20, 90, 230), width=4.0, pad=4.0,
                tag="_fp_focus_marker", z=PlanCheckOverlay.ZVALUE + 1)
        # Phase 2: when `accept_text` is set this is a DECISION dialog (Save
        # boundary) -- the button box carries that accept action plus Cancel,
        # and exactly one of `on_accept`/`on_reject` fires, whether the user
        # clicks a button or the window's close box. Otherwise it is a plain
        # report with a Close button.
        self._on_accept = on_accept
        self._on_reject = on_reject
        self._accept_text = accept_text
        self._can_accept = can_accept
        self._allow_override = allow_override
        self._decided = False
        self.setWindowTitle(title)
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(640, 360)

        lay = QVBoxLayout(self)
        lbl = QLabel(head)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.list = QListWidget()
        # 0265: the rows say the SESSION LABELS (W7, O15) the screen shows,
        # translated from the document ids the validator names; the original
        # message rides as data for the zoom, which resolves document ids
        self._label_of = _session_labels_of(getattr(win, "scene", None))
        for i, m in enumerate(messages):
            it = QListWidgetItem(_with_session_labels(m, self._label_of), self.list)
            it.setData(Qt.ItemDataRole.UserRole, m)
            blk = self._block[i] if i < len(self._block) else None
            reason = self._dim[i] if i < len(self._dim) else None
            if blk:                                # a BLOCKING row: red, bold, why
                it.setForeground(QBrush(BLOCK_INK))
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setToolTip(_square_tooltip(blk))
                it.setData(_REASON_ROLE, blk)
            elif reason:                           # a dimmed row: grey + why
                it.setForeground(QBrush(DIM_INK))
                it.setToolTip(_square_tooltip(reason))
                it.setData(_REASON_ROLE, reason)
        self.list.setToolTip("Select a problem to go to it; double-click or "
                             "Zoom to fits the view to the place it names. Greyed "
                             "rows are shown for awareness -- select one for why.")
        lay.addWidget(self.list, 1)
        self.where = QLabel("")
        self.where.setWordWrap(True)
        lay.addWidget(self.where)

        row = QHBoxLayout()
        self.b_zoom = QPushButton("Zoom to")
        self.b_zoom.setEnabled(False)
        row.addWidget(self.b_zoom)
        row.addStretch(1)
        self.b_override = None
        if accept_text:
            bb = QDialogButtonBox()
            self.b_accept = bb.addButton(
                accept_text, QDialogButtonBox.ButtonRole.AcceptRole)
            if not can_accept:                     # blocked by a hard invariant
                self.b_accept.setEnabled(False)
                self.b_accept.setToolTip(_square_tooltip(
                    "Fix the red blocking problem(s) first -- select one to go "
                    "to it. Or use \u201cSave anyway\u201d to write despite them."))
                if allow_override:                 # the escape hatch (Patrick)
                    self.b_override = bb.addButton(
                        "Save anyway",
                        QDialogButtonBox.ButtonRole.ActionRole)
                    self.b_override.setToolTip(_square_tooltip(
                        "Write the plan despite the red blocking problem(s). The "
                        "saved file will be internally inconsistent until they "
                        "are fixed."))
                    self.b_override.clicked.connect(self._accept_anyway)
            self.b_cancel = bb.addButton(
                QDialogButtonBox.StandardButton.Cancel)
            bb.accepted.connect(self._accept)
            bb.rejected.connect(self.close)      # Cancel -> close -> on_reject
        else:
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            bb.rejected.connect(self.close)
        row.addWidget(bb)
        lay.addLayout(row)

        self.list.currentRowChanged.connect(self._on_row)
        self.list.itemActivated.connect(lambda _it: self.zoom_to_current())
        self.b_zoom.clicked.connect(self.zoom_to_current)

    def _accept(self):
        """The accept button (e.g. Save): run `on_accept` ONCE, then close.
        Marking the decision first stops `closeEvent` also firing `on_reject` --
        a Save is not a Cancel. Refuses when `can_accept` is False (a hard
        invariant blocks the write) -- the button is disabled in the UI, and
        this makes a programmatic call honour it too. The override is a separate,
        explicit path (`_accept_anyway`)."""
        if self._decided or not self._can_accept:
            return
        self._fire_accept()

    def _accept_anyway(self):
        """The "Save anyway" button: an EXPLICIT override of the hard-invariant
        block (Patrick: never trap the user with unsaveable work). Only wired
        when `allow_override` and the plan is blocked, so reaching it is itself
        the deliberate choice; it runs the same `on_accept` the write uses."""
        if self._decided:
            return
        self._fire_accept()

    def _fire_accept(self):
        self._decided = True
        if self._on_accept is not None:
            self._on_accept()
        self.close()

    @property
    def messages(self):
        """The validator's own messages (document ids), as given."""
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    @property
    def shown_messages(self):
        """The rows as displayed: the session labels."""
        return [self.list.item(i).text() for i in range(self.list.count())]

    def showEvent(self, e):
        # 0265: while this report is open a callout whose label differs from
        # the file's id shows both, so the zoom lands on what the screen says
        set_report_open(True)
        sc = getattr(self.win, "scene", None)
        if sc is not None:
            sc.update()
        super().showEvent(e)

    def closeEvent(self, e):
        set_report_open(False)
        if self._focus is not None:
            self._focus.clear()                    # take the focus box down
        # a decision dialog that is closing undecided (Cancel, or the window's
        # close box) counts as reject -- fire it once.
        if not self._decided and self._on_reject is not None:
            self._decided = True
            self._on_reject()
        sc = getattr(self.win, "scene", None)
        if sc is not None:
            sc.update()
        super().closeEvent(e)

    def _on_row(self, row: int):
        self.b_zoom.setEnabled(row >= 0)
        if row >= 0:
            self.zoom_to_current()

    def _row_spots(self, row: int, message: str):
        """`(room_spot, focus_spot)` for a row: the room-level place the message
        covers, and the PRECISE vertex/wall within it. `focus_spot` is what the
        view and the blue box land on; it falls back to the room spot when a
        message has no finer point (a room overlap, a gap)."""
        if self._spots is not None:
            room = self._spots[row] if 0 <= row < len(self._spots) else None
        else:
            room = locate(self.doc, message)
        focus = locate(self.doc, message, precise=True) if self.doc else None
        return room, (focus or room)

    def zoom_to_current(self):
        item = self.list.currentItem()
        if item is None:
            return None
        row = self.list.currentRow()
        message = item.data(Qt.ItemDataRole.UserRole) or item.text()
        # a marked row explains itself first, so a blocker never looks
        # dismissible and a greyed one never looks like it vanished -- the
        # reason leads the "where" line, worded for which kind of mark it is.
        reason = item.data(_REASON_ROLE)
        blocking = bool(0 <= row < len(self._block) and self._block[row])
        lead = (f"BLOCKS SAVING -- {reason}. " if blocking and reason
                else f"Shown for awareness -- {reason}. " if reason else "")
        room, focus = self._row_spots(row, message)
        if focus is None:
            if self._focus is not None:
                self._focus.clear()
            self.where.setText(
                lead + "Nothing in this message can be placed on the design.")
            return None
        self.win.zoom_to_spot(focus)               # focus on the specific area
        # the heavy blue box on the clicked problem only -- show_spots replaces
        # any prior box
        if self._focus is not None and focus.rect:
            self._focus.show_spots([ProblemSpot(
                floor=focus.level, rect=tuple(focus.rect),
                label=message, kind="invariant")])
        src = room or focus
        text = (f"At {', '.join(src.found)}" if src.found
                else "At the highlighted location")
        if src.level:
            text += f" on level '{src.level}'"
        if src.missing:
            text += f"; not in the document: {', '.join(src.missing)}"
        self.where.setText(lead + text + ".")
        return focus


def _session_labels_of(scene) -> dict:
    """`{document id: session label}` for everything on the scene that was
    stamped with a document id (a load, or the settle's walk)."""
    out = {}
    if scene is None:
        return out
    from floorplanner.rooms import RoomItem
    from floorplanner.walls import WallItem

    def note(obj):
        did = getattr(obj, "doc_id", None)
        if not did:
            return
        uid = getattr(obj, "uid", None)
        if not uid:
            return
        for d in (did if isinstance(did, list) else [did]):
            out.setdefault(d, uid)
    for it in scene.items():
        note(it)
        if isinstance(it, WallItem):
            for op in it.openings:
                note(op)
            for a in ("p1", "p2"):
                v = it.end_vertex(a)
                if v is not None:
                    note(v)
        elif isinstance(it, RoomItem):
            for e in it.outline:
                if e.v is not None:
                    note(e.v)
    return out


def _with_session_labels(message: str, label_of: dict) -> str:
    """The message with each document id it names replaced by the session
    label of the thing it is (0265); an id with no label stays as it is."""
    from floorplanner.design.locate import subjects
    out = message
    for s in subjects(message):
        lab = label_of.get(s)
        if lab and lab != s:
            out = re.sub(rf"\b{re.escape(s)}\b", lab, out)
    return out


def zoom_to_spot(win, spot) -> QRectF:
    """`MainWindow.zoom_to_spot`: switch to the spot's level when the plan
    has it, then fit the view to its rectangle, grown to at least
    `MIN_VIEW_IN` square and by `MARGIN_IN` all round. Returns the scene
    rectangle fitted."""
    if spot.level and win._floor(spot.level) is not None \
            and spot.level != win.active_floor:
        win.switch_floor(spot.level)
    x0, y0, x1, y1 = spot.rect
    w, h = max(x1 - x0, MIN_VIEW_IN), max(y1 - y0, MIN_VIEW_IN)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    rect = QRectF(cx - w / 2.0, cy - h / 2.0, w, h).adjusted(
        -MARGIN_IN, -MARGIN_IN, MARGIN_IN, MARGIN_IN)
    win.view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
    win.view.centerOn(cx, cy)
    return rect
