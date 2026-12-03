"""The floor roster: create / rename / switch / delete levels (P2.5).

Lifted VERBATIM out of `MainWindow` -- a mixin, not a delegating wrapper, so
every existing call site and test still resolves `win.switch_floor(...)` exactly
as before. The split is internal structure and invisible at the API.

`self.floors` + `self.active_floor` stay the authoritative roster;
`_sync_floor_state` mirrors them into config's runtime cache.
"""

from PyQt6 import sip  # noqa: F401
from PyQt6.QtCore import *  # noqa: F401
from PyQt6.QtGui import *  # noqa: F401
from PyQt6.QtWidgets import *  # noqa: F401

try:
    from PyQt6.QtSvg import QSvgGenerator
except ImportError:
    QSvgGenerator = None

from floorplanner.config import *  # noqa: F401
from floorplanner.geometry import *  # noqa: F401
from floorplanner.catalog import *  # noqa: F401
from floorplanner.walls import *  # noqa: F401
from floorplanner.rooms import *  # noqa: F401
from floorplanner.items import *  # noqa: F401
from floorplanner.model import (  # serialization bridge (aliased)
    Floor,
)
from floorplanner.dialogs import *  # noqa: F401
from floorplanner.view import *  # noqa: F401
from floorplanner.macro import *  # noqa: F401
from floorplanner.annotations import sync_annotation_visibility
from floorplanner.roofs import apply_roof_visibility, sync_roof_clips


class LevelsMixin:
    # z-band between floors (P4.2): the ACTIVE floor's band is 0, so every
    # newly created item (walls z=5, rooms 4, ...) lands in it with nothing
    # to re-apply; ghosted floors sit on NEGATIVE bands in the user's display
    # order. Wide enough that within-floor z machinery (raise_to_front's
    # running max) can never bleed across bands. VIEW STATE, like
    # active_floor: not serialized, not undoable. (Defect 11's P4.5 z-order
    # collapse should fold this band in as the one BETWEEN-floor term.)
    FLOOR_Z_BAND = 100_000.0

    def _sync_floor_state(self):
        """Mirror the authoritative roster (self.floors / active_floor /
        show_other_floors) into config's runtime cache, then re-apply
        visibility, floor stacking and repaint.  Cheap; called on init,
        load, and floor ops."""
        # R6.b: the roster's elevations ride along, and a CHANGE of them
        # re-composes the building's roofs (one roofscape, in absolute
        # height) -- only a change, since this runs at every floor switch
        elevations = {f.name: float(f.elevation_in) for f in self.floors}
        relifted = elevations != floor_elevations()
        set_floor_state(
            active=self.active_floor,
            reference={f.name for f in self.floors if f.reference},
            show_others=self.show_other_floors,
            elevations=elevations,
        )
        if relifted:
            sync_roof_clips(self.scene)
        apply_floor_visibility(self.scene)
        apply_roof_visibility(self.scene)   # R2c: layered on top, sec2
        sync_annotation_visibility(self.scene)   # 0263: the Show switches, on top
        self._apply_floor_stacking()
        self.scene.update()
        if hasattr(self, "floor_label"):
            self.floor_label.setText(f"Floor: {self.active_floor}")
        if hasattr(self, "m_floors"):
            self._rebuild_floor_menu()

    def _floor(self, name):
        return next((f for f in self.floors if f.name == name), None)

    def _settle_gesture(self):
        """R6.c: a gesture belongs to the level it began on, so it is settled
        BEFORE the level being edited changes -- a drag in progress is
        dropped, and a ridge released but still awaiting its eaves pick is
        completed against its own level's walls (`cancel_temp`, the same
        settling a tool switch gets). Measured before this: the pending
        ridge survived the switch and took its eaves from a wall of the
        level switched TO."""
        view = getattr(self, "view", None)
        if view is not None:
            view.cancel_temp()

    def _repair_floor_stack(self):
        """The display stack (bottom → top), kept in step with the roster:
        deleted floors drop out, new floors join at the TOP of the ghost
        pile."""
        names = [f.name for f in self.floors]
        stack = [n for n in getattr(self, "floor_stack", []) if n in names]
        stack += [n for n in names if n not in stack]
        self.floor_stack = stack
        return stack

    def _display_order(self):
        """Bottom → top for PAINTING: the user's stack with the ACTIVE floor
        forced topmost — you are editing it, and a grayed ghost must never
        occlude it. The stack order governs the ghosts beneath."""
        stack = [n for n in self._repair_floor_stack()
                 if n != self.active_floor]
        return stack + [self.active_floor]

    def _apply_floor_stacking(self):
        """Band every top-level item's z by its floor's display position
        (active = band 0, ghosts negative), preserving within-floor z by
        applying the band as a DELTA — raise_to_front etc. are untouched.

        ATMOSPHERIC DEPTH (P4.2, Patrick's refinement): each floor also
        gets an opacity from its depth in the display order — the active
        floor full-contrast, each ghost beneath it grayer as it drops back
        (the flat ghost paint fading toward the background reads as
        distance). Item opacity is view state, applied here alongside the
        band, restored to 1.0 the moment a floor becomes active."""
        order = self._display_order()
        n = len(order)
        band_of, fade_of = {}, {}
        for i, name in enumerate(order):
            depth = n - 1 - i                 # 0 = active (topmost)
            band_of[name] = -depth * self.FLOOR_Z_BAND
            fade_of[name] = (1.0 if depth == 0
                             else max(0.18, 0.60 * (0.65 ** (depth - 1))))
        for it in self.scene.items():
            if it.parentItem() is not None:
                continue
            floor = getattr(it, "floor", None)
            if floor is None or floor not in band_of:
                continue
            new = band_of[floor]
            old = getattr(it, "_floor_band", 0.0)
            if new != old:
                it.setZValue(it.zValue() - old + new)
                it._floor_band = new
            if it.opacity() != fade_of[floor]:
                it.setOpacity(fade_of[floor])

    def floor_display_front(self, name):
        """Floors ▸ <floor> ▸ Move to front (display): topmost of the
        GHOSTS — the active floor always paints above."""
        stack = self._repair_floor_stack()
        if name in stack:
            stack.remove(name)
            stack.append(name)
            self._sync_floor_state()

    def floor_display_back(self, name):
        """Floors ▸ <floor> ▸ Move to back (display)."""
        stack = self._repair_floor_stack()
        if name in stack:
            stack.remove(name)
            stack.insert(0, name)
            self._sync_floor_state()

    def default_floor_name(self) -> str:
        """The DEFAULT floor is the roster's FIRST — whatever it has been
        renamed to. Bare `^F` (and ENTER straight into the floor popup)
        targets it by position, not by the word 'default'."""
        return self.floors[0].name if self.floors else self.active_floor

    def _rebuild_floor_menu(self):
        """Repopulate &Floors per the P4.2 spec: Select… (^F), New… (^+F),
        separator, the floors (default first, marked), separator, the
        Show-other-floors toggle."""
        m = self.m_floors
        m.clear()
        if not hasattr(self, "a_select_floor"):
            # created ONCE (the menu is rebuilt often; the shortcuts must
            # not be re-registered each time). Ctrl+L (L for LEVEL) pops the
            # floor selector; Ctrl+Shift+L is New floor -- moved off Ctrl+F
            # on Patrick's word (2026-11-11) so Ctrl+F is free for Edit ▸
            # Find item. The MACRO token is unchanged: every switch, from any
            # route, still records as `^F "name"` via the switch_floor hook
            # (the token names the action, not the key).
            self.a_select_floor = QAction("&Select…", self)
            self.a_select_floor.setShortcut(QKeySequence("Ctrl+L"))
            self.a_select_floor.triggered.connect(
                lambda: self.select_floor_popup())
            self.a_new_floor = QAction("&New…", self)
            self.a_new_floor.setShortcut(QKeySequence("Ctrl+Shift+L"))
            self.a_new_floor.triggered.connect(self.new_floor)
            # quick flip (Patrick's refinement): cycle without the popup.
            # Recording stays deterministic for free -- the switch_floor
            # hook emits the RESULTING `^F "name"` token, never the cycle.
            self.a_floor_up = QAction("Next floor", self)
            self.a_floor_up.setShortcut(QKeySequence("Ctrl+PgDown"))
            self.a_floor_up.triggered.connect(lambda: self.cycle_floor(+1))
            self.a_floor_down = QAction("Previous floor", self)
            self.a_floor_down.setShortcut(QKeySequence("Ctrl+PgUp"))
            self.a_floor_down.triggered.connect(lambda: self.cycle_floor(-1))
        m.addAction(self.a_select_floor)
        m.addAction(self.a_new_floor)
        m.addAction(self.a_floor_up)
        m.addAction(self.a_floor_down)
        m.addSeparator()
        grp = QActionGroup(self)
        grp.setExclusive(True)
        default = self.default_floor_name()
        for f in self.floors:
            tag = f"{f.name}{'  (Default)' if f.name == default else ''}" \
                  f"{'  (R)' if f.reference else ''}" \
                  f"{'  ●' if f.name == self.active_floor else ''}"
            sub = m.addMenu(tag)
            a_edit = sub.addAction("Edit this floor")
            a_edit.setCheckable(True)
            a_edit.setChecked(f.name == self.active_floor)
            grp.addAction(a_edit)
            a_edit.triggered.connect(lambda _=False, n=f.name: self.switch_floor(n))
            a_ren = sub.addAction("Rename…")
            a_ren.triggered.connect(lambda _=False, n=f.name: self.rename_floor(n))
            a_lev = sub.addAction(f"Elevation and height…  "
                                  f"({fmt_in(f.elevation_in)} / {fmt_in(f.height_in)})")
            a_lev.triggered.connect(
                lambda _=False, n=f.name: self.edit_floor_levels(n))
            a_ref = sub.addAction("Reference floor")
            a_ref.setCheckable(True)
            a_ref.setChecked(f.reference)
            a_ref.triggered.connect(
                lambda _=False, n=f.name: self.toggle_reference_floor(n))
            a_del = sub.addAction("Delete floor")
            a_del.setEnabled(len(self.floors) > 1)
            a_del.triggered.connect(lambda _=False, n=f.name: self.delete_floor(n))
            sub.addSeparator()
            # display stacking (P4.2): the active floor always paints on
            # top; these arrange the GHOSTS beneath it
            a_fr = sub.addAction("Move to front (display)")
            a_fr.triggered.connect(
                lambda _=False, n=f.name: self.floor_display_front(n))
            a_bk = sub.addAction("Move to back (display)")
            a_bk.triggered.connect(
                lambda _=False, n=f.name: self.floor_display_back(n))
        m.addSeparator()
        a_show = m.addAction("Show other floors (ghosted)")
        a_show.setCheckable(True)
        a_show.setChecked(self.show_other_floors)
        a_show.triggered.connect(self.toggle_show_others)

    def _build_floor_popup(self) -> QMenu:
        """The ONE floor-selection surface (P4.2 spec): default floor first
        and PRE-HIGHLIGHTED, so ENTER with no arrows selects the default,
        DOWN walks the other floors, ESC cancels. Built separately from
        showing so tests can assert its shape headless."""
        menu = QMenu(self)
        default = self.default_floor_name()
        for f in self.floors:
            tag = f"{f.name}{'  (Default)' if f.name == default else ''}" \
                  f"{'  ●' if f.name == self.active_floor else ''}"
            a = menu.addAction(tag)
            a.triggered.connect(lambda _=False, n=f.name: self.switch_floor(n))
        if menu.actions():
            menu.setActiveAction(menu.actions()[0])
        return menu

    def select_floor_popup(self, global_pos=None, scene_menu=False):
        """Select… (^F) and the blank-canvas right-click both land here.

        `scene_menu=True` is the RIGHT-CLICK route only: it appends the
        scene-wide actions (3D view) below the floors. The keyboard route
        (^F) and the status-bar label stay a pure floor selector -- the P4.2
        spec's "one popup surface" is about floor selection having one
        surface, and a chord named "select a floor" should not offer a
        renderer."""
        menu = self._build_floor_popup()
        if scene_menu:
            menu.addSeparator()
            a_3d = menu.addAction("3D view…")
            a_3d.triggered.connect(self.show_3d_view)
            # 0410: single-floor, open-top companion to 3D view (active floor)
            a_dollhouse = menu.addAction("Dollhouse View…")
            a_dollhouse.triggered.connect(self.show_dollhouse_view)
        if global_pos is None:
            global_pos = self.view.mapToGlobal(
                self.view.viewport().rect().center())
        menu.exec(global_pos)

    def _popup_floor_menu(self):
        """Quick floor switch from the status-bar label."""
        self.select_floor_popup(
            self.floor_label.mapToGlobal(self.floor_label.rect().topLeft()))

    def cycle_floor(self, step):
        """Ctrl+PgDown / Ctrl+PgUp: flip to the next / previous floor in
        roster order, wrapping — the fast path between floors; ^F pops the
        selector when you want to aim."""
        names = [f.name for f in self.floors]
        if len(names) < 2:
            self.status("Only one floor.")
            return
        i = names.index(self.active_floor) if self.active_floor in names else 0
        self.switch_floor(names[(i + step) % len(names)])

    def switch_floor(self, name):
        """Make `name` the active (editable) floor.  View state only — no undo
        step, no dirty (serialize() is unchanged across a switch)."""
        if self._floor(name) is None or name == self.active_floor:
            return
        self._settle_gesture()
        self.active_floor = name
        self._sync_floor_state()
        self.status(f"Editing floor '{name}'.")
        rec = getattr(self, "_recorder", None)
        if rec is not None:              # macro recorder: any route to a
            rec.on_floor(name)           # floor switch, as one ^F token

    def new_floor(self):
        name, ok = QInputDialog.getText(self, "New floor", "Floor name:")
        name = name.strip()
        if not ok or not name:
            return
        if self._floor(name) is not None:
            QMessageBox.warning(self, "New floor",
                                f"A floor named '{name}' already exists.")
            return
        self.new_floor_named(name)
        rec = getattr(self, "_recorder", None)
        if rec is not None:              # macro recorder: New floor with its
            rec.on_new_floor(name)       # typed name, as one ^+F token

    def new_floor_named(self, name):
        """Add an EMPTY floor (Phase 1) and switch to it.  Non-interactive core
        of new_floor (also used by tests)."""
        if self._floor(name) is not None:
            return
        # R6.0 (0197-ruling.md sec2 item 3): a new level DEFAULTS to the level
        # below's elevation plus its height -- stored and written, never
        # derived on read (D50's own refusal of an invented number)
        self._settle_gesture()
        below = self.floors[-1] if self.floors else Floor(DEFAULT_FLOOR)
        self.floors.append(Floor(name,
                                 elevation_in=below.elevation_in + below.height_in,
                                 height_in=below.height_in))
        self.active_floor = name               # switch to it
        self._sync_floor_state()
        self._commit_floor_change()
        self.status(f"Added floor '{name}'.")

    def rename_floor(self, name):
        f = self._floor(name)
        if f is None:
            return
        new, ok = QInputDialog.getText(self, "Rename floor",
                                       "New name:", text=name)
        new = new.strip()
        if not ok or not new or new == name:
            return
        if self._floor(new) is not None:
            QMessageBox.warning(self, "Rename floor",
                                f"A floor named '{new}' already exists.")
            return
        for it in self.scene.items():          # retag this floor's items
            if getattr(it, "floor", None) == name:
                it.floor = new
        f.name = new
        self.floor_stack = [new if n == name else n
                            for n in getattr(self, "floor_stack", [])]
        if self.active_floor == name:
            self.active_floor = new
        self._sync_floor_state()
        self._commit_floor_change()

    def _floor_below_top(self, f):
        """The top (elevation + height) of the real storey directly below `f`
        by elevation -- the floor `f` sits on -- or None when `f` is the lowest.
        Reference floors (tracing overlays) do not count as a storey below."""
        below = [g for g in self.floors
                 if not g.reference and g is not f
                 and g.elevation_in < f.elevation_in - 1e-6]
        if not below:
            return None
        g = max(below, key=lambda g: g.elevation_in)
        return g.elevation_in + g.height_in

    def set_floor_levels(self, name, elevation_in, height_in):
        """R6.0 (D50): set a floor's storey elevation and height -- a roster
        edit, so an undo step and dirty like rename/reference. The
        non-interactive core of `edit_floor_levels` (also what a test
        drives). Returns False when the floor is unknown or the height is
        not positive.

        His word, 2026-11-05: a storey sits on the one below, so a change to a
        lower floor's height (or base) RE-DERIVES the stack above it -- every
        real storey whose base equalled the floor-below's top follows it up,
        bottom-up by elevation; a floor with a custom base is left where it is."""
        f = self._floor(name)
        if f is None or float(height_in) <= 0.0:
            return False
        storeys = sorted([g for g in self.floors if not g.reference],
                         key=lambda g: g.elevation_in)
        old_top = {id(g): g.elevation_in + g.height_in for g in storeys}
        sits_on = {id(storeys[i]): storeys[i - 1] for i in range(1, len(storeys))
                   if abs(storeys[i].elevation_in - old_top[id(storeys[i - 1])]) < 0.5}
        f.elevation_in = float(elevation_in)      # f is what was asked; never re-derived
        f.height_in = float(height_in)
        for i in range(1, len(storeys)):          # bottom-up: carry the stack ABOVE f
            g = storeys[i]
            if g is not f and sits_on.get(id(g)) is storeys[i - 1]:
                g.elevation_in = storeys[i - 1].elevation_in + storeys[i - 1].height_in
        self._sync_floor_state()
        self._commit_floor_change()
        self.status(f"Floor '{name}': elevation {fmt_in(f.elevation_in)}, "
                    f"height {fmt_in(f.height_in)}.")
        return True

    def edit_floor_levels(self, name):
        """Floors ▸ <floor> ▸ Elevation and height… -- the dialog door."""
        from floorplanner.dialogs import FloorLevelsDialog  # late: cycle guard
        f = self._floor(name)
        if f is None:
            return
        dlg = FloorLevelsDialog(f, self, below_top=self._floor_below_top(f))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.set_floor_levels(name, *dlg.values())

    def move_dormer_to_level(self, roof, name):
        """P3 (0293 §5 P3 ii, 0295 §1, 0296 §1): promote/demote a dormer to
        another LEGAL level -- its host's own level or the one directly above the
        host. An edit of `level` ALONE: under the host-datum rule (0293 §2c) the
        dormer's geometry does not move (a byte-identical `build_model`), only
        which floor's plan shows its grips and marker. It changes the document,
        so it is an undo step and dirty. Returns False when the move is not legal
        (not a dormer, the same level, or a level that is not one of the two)."""
        from floorplanner.roofs import legal_dormer_levels
        if roof is None or sip.isdeleted(roof) or not roof.is_dormer():
            return False
        if name == roof.floor or name not in legal_dormer_levels(roof):
            return False
        roof.setSelected(False)           # not editable from the level it leaves
        roof.floor = name
        # A roof's floor is a COMPOSE INPUT (`sync_roof_clips` reads
        # `floor_elevation(rf.floor)`), so changing a dormer's editing level
        # must re-clip the roofscape -- otherwise a host roof that gained a
        # penetration seam while the dormer was composed on its own level keeps
        # it after the dormer leaves (his report, 2026-11-08: brown "leftover
        # roof edge" lines on the roof/dormer seam, stuck after a level switch).
        # `_sync_floor_state` only re-clips on an ELEVATION change, which a
        # level move is not.
        sync_roof_clips(self.scene)
        self._sync_floor_state()          # re-applies apply_roof_visibility
        self._commit_if_changed()         # undo step + dirty (roof.level changed)
        self.status(f"Dormer moved to level '{name}'.")
        rec = getattr(self, "_recorder", None)
        if rec is not None and hasattr(rec, "on_move_dormer"):
            rec.on_move_dormer(roof, name)
        return True

    def toggle_reference_floor(self, name):
        f = self._floor(name)
        if f is None:
            return
        f.reference = not f.reference
        self._sync_floor_state()
        self._commit_floor_change()

    def toggle_show_others(self, checked):
        self.show_other_floors = bool(checked)
        self._sync_floor_state()             # view state only — not undoable

    def delete_floor(self, name):
        if len(self.floors) <= 1:            # never delete the last floor
            return
        f = self._floor(name)
        if f is None:
            return
        n_items = sum(1 for it in self.scene.items()
                      if getattr(it, "floor", None) == name)
        if self._confirm_floor_delete(name, n_items) is False:
            return
        self._settle_gesture()
        for it in list(self.scene.items()):  # remove this floor's items
            if getattr(it, "floor", None) == name and it.parentItem() is None:
                self.scene.removeItem(it)
        self.floors = [g for g in self.floors if g.name != name]
        if self.active_floor == name:        # land on a surviving floor
            self.active_floor = self.floors[0].name
        rebuild_all_walls(self.scene)
        self._sync_floor_state()
        self._commit_floor_change()
        self.status(f"Deleted floor '{name}'.")

    def _confirm_floor_delete(self, name, n_items) -> bool:
        if self._headless():
            return True
        msg = (f"Delete floor '{name}' and its {n_items} item(s)?"
               if n_items else f"Delete the empty floor '{name}'?")
        return QMessageBox.question(
            self, "Delete floor", msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes

    def _commit_floor_change(self):
        """Roster edits (add/rename/delete/reference) DO change serialize(), so
        capture an undo step + mark dirty — unlike a plain active-floor switch."""
        self._rebuild_floor_menu()
        self._commit_if_changed()
