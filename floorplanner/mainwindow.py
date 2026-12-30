"""The application main window: menus, toolbars, the scene<->model
serialization bridge, IO, and all edit orchestration."""
import copy
import importlib.util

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
from floorplanner.roofs import (
    RoofEndMarkerItem, RoofItem, camera_walk_held, eaves_spans_per_side, hold_camera_walk,
    hold_rooms, roof_clips_held, rooms_held,
)
from floorplanner.annotations import (  # 0263: annotations, measurements, callouts; 0270: leaders
    DatumItem, DimensionItem, LeaderItem, TextAnnotationItem, callout_colour,
    sync_annotation_visibility,
)
import warnings
from contextlib import contextmanager

from floorplanner.design.bridge import (  # 0264: the callouts' ids; 0283: undo by difference
    apply_design_difference, stamp_document_ids,
)
from floorplanner.items import *  # noqa: F401
from floorplanner.model import (  # serialization bridge (aliased)
    DEFAULT_FLOOR, Floor,
)
from floorplanner.design.validate import check   # defect 28 evidence
from floorplanner.design.verify import (  # P1.6 shadow mode
    BASELINE_ATTR as VERIFY_BASELINE_ATTR, DesignVerificationError, verify, verify_enabled,
)
from floorplanner.dialogs import *  # noqa: F401
from floorplanner.view import *  # noqa: F401
from floorplanner.macro import *  # noqa: F401
from floorplanner.macro2.parse import is_v2 as is_v2_macro
from floorplanner.macro2.player import run_v2 as run_v2_macro
from floorplanner.csvio import CsvIOMixin
from floorplanner.imageio import ImageIOMixin
from floorplanner.levels import LevelsMixin
from floorplanner.planio import PlanIOMixin


@contextmanager
def _busy_cursor():
    """0430: show the WAIT cursor while a 3D view builds. Opening a view runs
    `build_model` on the whole plan -- ~5 s on a big house -- which blocks the GUI
    thread with no visible sign anything is happening. Set the busy cursor around
    that span and restore it in a `finally`, so it comes back even if the build
    raises. A no-op if there is no running QApplication."""
    app = QApplication.instance()
    if app is None:
        yield
        return
    QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


class _CameraWalkEventFilter(QObject):
    """0328 (3D-camera Phase 2): the captured-walk key/focus guard on a camera
    3D dialog.

    C3 -- Esc must RELEASE the walk, not close the dialog. The Phase 1 window is
    a `QDialog`, which rejects (closes) on Esc. While a walk is captured this
    filter catches Esc, releases the walk, and CONSUMES the event so the dialog
    never sees it and stays open. C4 -- a walk left captured when the window
    loses focus would hold the undo record open; a deactivation / focus-out
    releases it (not consumed, so the deactivation itself proceeds)."""

    def __init__(self, win, dlg, body):
        super().__init__(dlg)                    # parented to the dialog: lives with it
        self._win, self._dlg, self._body = win, dlg, body

    def eventFilter(self, obj, ev):
        et = ev.type()
        captured = id(self._dlg) in self._win._camera_walk_captured
        if (captured and et == QEvent.Type.KeyPress
                and ev.key() == Qt.Key.Key_Escape):
            self._body.walk_bridge.release()
            return True                          # consume: do NOT let QDialog reject (C3)
        if captured and et in (QEvent.Type.WindowDeactivate,
                               QEvent.Type.FocusOut):
            self._body.walk_bridge.release()     # C4: never leave the hold stuck
        return False


class SunEnvControls(QWidget):
    """The shared sun-study + environment control bar for EVERY 3D view --
    the dollhouse, the plain 3D view and the first-person camera view.

    A date / time-of-day / UTC-offset row drives the sky from the plan's site
    (lat/lon on the plan, double-click the north arrow), and a row of feature
    switches turns the ground, the night stars, the clouds, the sun orb, the
    moon disc and the moon glitter on or off. The bar owns the LIVE push into
    whatever Qt Quick 3D body is current: the owner calls `set_body(body)`
    after each (re)build, then every control pushes `set_sun`/`set_sky`/
    `set_stars`/`set_env` with no mesh rebuild. Reads and writes the window's
    active scenario, exactly as the dollhouse's own row used to (so a time
    change in one view is the plan's sun state everywhere).

    One definition, three views: there is no second copy of the sun maths to
    drift. `build_kwargs()` gives a freshly built body its starting sun/sky/
    stars/env so it opens already lit and already honouring the switches."""

    #: the feature switches, in tuple order -- attribute, label, env-tuple slot.
    _FEATURES = (("cb_ground", "Ground"), ("cb_stars", "Stars"),
                 ("cb_clouds", "Clouds"), ("cb_sun", "Sun"),
                 ("cb_moon", "Moon"), ("cb_glitter", "Glitter"))

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self._win = win
        self._body = None
        self._syncing = False

        sun_row = QHBoxLayout()
        sun_row.setContentsMargins(0, 0, 0, 0)
        sun_row.addWidget(QLabel("Sun — date:"))
        self.sun_date = QDateEdit()
        self.sun_date.setCalendarPopup(True)
        self.sun_date.setDisplayFormat("yyyy-MM-dd")
        sun_row.addWidget(self.sun_date)
        sun_row.addWidget(QLabel("time:"))
        self.sun_time = QSlider(Qt.Orientation.Horizontal)
        self.sun_time.setRange(0, 24 * 60 - 1)
        self.sun_time.setMinimumWidth(200)
        sun_row.addWidget(self.sun_time, 1)
        self.sun_time_lbl = QLabel("12:00")
        self.sun_time_lbl.setMinimumWidth(42)
        sun_row.addWidget(self.sun_time_lbl)
        sun_row.addWidget(QLabel("UTC"))
        self.sun_tz = QDoubleSpinBox()
        self.sun_tz.setRange(-14.0, 14.0)
        self.sun_tz.setSingleStep(0.5)
        self.sun_tz.setDecimals(1)
        sun_row.addWidget(self.sun_tz)
        self.sun_readout = QLabel("")
        self.sun_readout.setMinimumWidth(180)
        sun_row.addWidget(self.sun_readout)

        env_row = QHBoxLayout()
        env_row.setContentsMargins(0, 0, 0, 0)
        env_row.addWidget(QLabel("Show:"))
        for attr, label in self._FEATURES:
            cb = QCheckBox(label)
            cb.setChecked(True)
            cb.toggled.connect(lambda _v: self._push_env())
            setattr(self, attr, cb)
            env_row.addWidget(cb)
        env_row.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addLayout(sun_row)
        root.addLayout(env_row)

        self.sun_date.dateChanged.connect(lambda _d: self._on_sun_changed())
        self.sun_time.valueChanged.connect(lambda _v: self._on_sun_changed())
        self.sun_tz.valueChanged.connect(lambda _v: self._on_sun_changed())
        self.sync()

    # ----- the live body ---------------------------------------------------
    def set_body(self, body):
        """Adopt the (re)built body as the live push target and light it now."""
        self._body = body
        self._update_enabled()
        self.apply_live()
        self._push_env()

    def build_kwargs(self):
        """The sun/sky/stars/env `Plan3DQuickWidget` kwargs for a FRESH body, so
        it opens already lit and already honouring the switches."""
        kw = {"env": self._env_tuple()}
        st = self._current_sky()
        if st is not None:
            kw["sun"] = st.as_sun()
            kw["sky"] = self._sky_tuple(st)
            kw["stars"] = self._star_dots()
        return kw

    # ----- the sun & night study (0417/0418, shared) -----------------------
    def _current_sky(self):
        """The full `SkyState` for the plan's site at the scenario's moment, or
        None when the site has no coordinates."""
        coords = self._win.site_coords()
        if coords is None:
            return None
        from floorplanner import sky as _sky
        scn = self._win.active_scenario()
        lat, lon, north = coords
        return _sky.sky_state(lat, lon, north, scn.local_datetime(),
                              scn.utc_offset_hours)

    def _star_dots(self):
        """3c: the night sky is a skybox light probe, so there are no discrete
        dots to place. Kept because the widget still takes a `stars=` list."""
        return []

    @staticmethod
    def _sky_tuple(st):
        """The `sky=` build kwarg / `set_sky` arguments from a `SkyState`."""
        return (st.sky_color, st.key_color, st.fill_brightness,
                st.star_brightness, st.moon_visible, st.moon_pitch,
                st.moon_yaw, st.moon_fraction, st.moon_limb_angle,
                st.dome_quat, st.sun_pitch, st.sun_yaw, st.sun_visible,
                st.sun_disc_color, st.snow)

    def _on_sun_changed(self):
        if self._syncing:
            return
        self._write_scenario()
        self._win._scenario_dirty = True
        self.apply_live()

    def _write_scenario(self):
        import datetime as _dt
        scn = self._win.active_scenario()
        qd = self.sun_date.date()
        scn.date = _dt.date(qd.year(), qd.month(), qd.day())
        scn.time_min = int(self.sun_time.value())
        scn.utc_offset_hours = float(self.sun_tz.value())

    def sync(self):
        """Set the sun controls FROM the scenario without writing back (so a load
        or New Scenario does not dirty it). Called at open and whenever the
        scenario changes under the window."""
        scn = self._win.active_scenario()
        self._syncing = True
        try:
            self.sun_date.setDate(QDate(scn.date.year, scn.date.month, scn.date.day))
            self.sun_time.setValue(int(scn.time_min))
            self.sun_tz.setValue(float(scn.utc_offset_hours))
        finally:
            self._syncing = False
        self._update_enabled()
        self.apply_live()

    def _update_enabled(self):
        has = self._win.site_coords() is not None
        for w in (self.sun_date, self.sun_time, self.sun_tz):
            w.setEnabled(has)
        if not has:
            self.sun_readout.setText("Set the site's lat/lon (double-click the "
                                     "north arrow) to study the sun")

    def apply_live(self):
        """Push the current sky into the live scene (no rebuild) and update the
        time label and the readout."""
        v = int(self.sun_time.value())
        self.sun_time_lbl.setText(f"{v // 60:02d}:{v % 60:02d}")
        st = self._current_sky()
        if st is None:
            return
        if st.is_day:
            self.sun_readout.setText(
                f"Sun: {st.sun_alt:.0f}° alt, {st.sun_az:.0f}° az")
        elif st.moon_alt > 0.0:
            self.sun_readout.setText(
                f"Night · Moon {st.moon_alt:.0f}° alt, "
                f"{st.moon_fraction * 100:.0f}% lit")
        else:
            self.sun_readout.setText(f"Night (sun {st.sun_alt:.0f}°, moon down)")
        body = self._body
        if body is None:
            return
        if hasattr(body, "set_sun"):
            body.set_sun(*st.as_sun())
        if hasattr(body, "set_sky"):
            body.set_sky(*self._sky_tuple(st))
        if hasattr(body, "set_stars"):
            body.set_stars(self._star_dots())

    # ----- the environment switches (env phase) ----------------------------
    def _env_tuple(self):
        """(ground, stars, clouds, sun, moon, glitter) from the checkboxes --
        the `env=` build kwarg / `set_env` arguments."""
        return tuple(getattr(self, attr).isChecked() for attr, _ in self._FEATURES)

    def _push_env(self):
        body = self._body
        if body is not None and hasattr(body, "set_env"):
            body.set_env(*self._env_tuple())


class Plan3DWindow(QDialog):
    """0410: a MODELESS 3D window with a floor selector, an open-top
    (dollhouse) toggle and a Refresh button. It re-renders the ACTIVE document
    on demand and, debounced, whenever the plan changes -- so the canvas stays
    editable beside it and the model keeps up.

    READ-ONLY by the same construction as `show_3d_view`: it only ever reads
    `design_document()`, holds no scene reference, writes no file and cannot
    move the dirty flag. One floor at a time (the selector's choice).

    0411: a "Cut near walls" toggle lowers the exterior walls facing the camera
    and re-cuts AS YOU ORBIT -- the live yaw comes back from QML (`on_yaw`) and
    the re-cut is an IN-PLACE mesh reload, so the camera is preserved. A
    STRUCTURAL change (floor, open-top, an auto-refresh after an edit) still
    rebuilds the widget and returns the orbit to the home view."""

    def __init__(self, win, dollhouse=True, floor_name=None):
        super().__init__(win)
        self._win = win
        self._body = None
        self._last_key = None
        self._building = False       # reentrancy guard for the widget swap
        self._yaw = 0.0              # 0411: the live orbit yaw, fed from QML
        self._cut_az = None          # the azimuth the near-wall cut last used
        self.setModal(False)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Floor:"))
        self.floor_combo = QComboBox()
        for f in getattr(win, "floors", []):
            self.floor_combo.addItem(f.name)
        start = floor_name or win.active_floor
        idx = self.floor_combo.findText(start)
        if idx >= 0:
            self.floor_combo.setCurrentIndex(idx)
        bar.addWidget(self.floor_combo)
        bar.addStretch(1)
        # 0411: cut the exterior walls facing the camera, re-cut as you orbit
        self.cut_near = QCheckBox("Cut near walls")
        bar.addWidget(self.cut_near)
        self.open_top = QCheckBox("Open top (dollhouse)")
        self.open_top.setChecked(dollhouse)
        bar.addWidget(self.open_top)
        self.refresh_btn = QPushButton("Refresh")
        bar.addWidget(self.refresh_btn)

        # 0417/0418 + env: the shared sun-study + environment control bar (a
        # date, a time-of-day slider, a UTC offset, and a switch per feature),
        # identical in every 3D view. It owns the live sky/env push and reads/
        # writes the scenario; it syncs itself from the scenario on construction.
        # Back-compat aliases keep the attribute names the window (and its tests)
        # reach for pointing at the bar's own widgets.
        self._sun = SunEnvControls(win, self)
        self.sun_date = self._sun.sun_date
        self.sun_time = self._sun.sun_time
        self.sun_time_lbl = self._sun.sun_time_lbl
        self.sun_tz = self._sun.sun_tz
        self.sun_readout = self._sun.sun_readout
        self.sync_sun_controls = self._sun.sync

        self._holder = QVBoxLayout()
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.addLayout(bar)
        root.addWidget(self._sun)
        root.addLayout(self._holder, 1)

        self.floor_combo.currentIndexChanged.connect(
            lambda _i: self._rebuild(force=True))
        self.open_top.toggled.connect(lambda _v: self._rebuild(force=True))
        self.cut_near.toggled.connect(lambda _v: self._rebuild(force=True))
        self.refresh_btn.clicked.connect(lambda: self._rebuild(force=True))

        # Auto-refresh: a burst of scene changes coalesces into ONE rebuild once
        # editing pauses (the same 180 ms dirty timer governs the undo walk; a
        # longer wait here keeps mesh rebuilds rare), and a rebuild is skipped
        # when the DOCUMENT is unchanged -- so selecting or panning, which never
        # touch `design_document()`, costs nothing.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self._rebuild)
        win.scene.changed.connect(self._on_scene_changed)

        # 0411: the live near-wall re-cut as the view turns. The yaw feed is
        # chatty, so it only arms this short throttle; the re-cut is IN PLACE
        # (reload, camera preserved), not a widget swap.
        self._recut_timer = QTimer(self)
        self._recut_timer.setSingleShot(True)
        self._recut_timer.setInterval(120)
        self._recut_timer.timeout.connect(self._recut_now)

        self.resize(1100, 820)
        self._rebuild(force=True)

    def _on_scene_changed(self, *args):
        # Never arm the auto-refresh while a rebuild is in flight -- a tick
        # firing into a half-swapped Quick3D scene is the re-entrancy that
        # crashes it (0xC0000409). It re-arms on the next change after.
        if self.isVisible() and not self._building:
            self._timer.start()

    def _doc(self):
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="design_from_scene:")
            return self._win.design_document()

    def _rebuild(self, force=False):
        # ONE rebuild at a time. The widget swap below pumps the event loop
        # (QML load, deferred delete), so without this guard the 700 ms timer
        # -- or a fast second click on the floor/toggle -- re-enters here and
        # tears a live Quick3D surface down under the one being built. Dropping
        # the re-entrant call is safe: the control that caused it (or the next
        # scene change) leaves the view current.
        if self._building:
            return
        self._timer.stop()
        try:
            from floorplanner.viewer.fp3d import build_model
        except ImportError:
            self._win.status(self._win.VIEWER_HINT)
            return
        doc = self._doc()
        name = self.floor_combo.currentText()
        lid = next((L["id"] for L in doc.get("levels", [])
                    if L.get("name") == name), None)
        dollhouse = self.open_top.isChecked()
        cut = self.cut_near.isChecked()
        import json
        key = (lid, dollhouse, cut,
               json.dumps(doc, sort_keys=True, default=str))
        if not force and key == self._last_key:
            return
        self._last_key = key
        self._cut_az = self._yaw if cut else None
        self._building = True
        try:
            with _busy_cursor():                 # 0430: ~5 s build blocks the GUI
                model = build_model(doc, levels=[lid] if lid else None,
                                    roofs=not dollhouse, ceilings=not dollhouse,
                                    cut_near_walls=cut, view_azimuth_deg=self._yaw)
                self._install_body(model)
                self.setWindowTitle(
                    f"{'Dollhouse' if dollhouse else '3D'} view — {name}")
        finally:
            self._building = False

    def _install_body(self, model):
        try:
            from floorplanner.viewer.fp3dq import Plan3DQuickWidget
        except ImportError:
            self._win.status(self._win.VIEWER_HINT)
            return
        # TEAR THE OLD SCENE DOWN FIRST, and finish it, before building the new
        # one -- there must never be two live Quick3D surfaces, and the old
        # scene graph must be gone before the new upload starts, or the render
        # thread can touch freed geometry (0xC0000409). `setSource(empty)`
        # releases the scene graph on the GUI thread; forcing the DeferredDelete
        # for THIS widget only (not a general processEvents) completes the C++
        # teardown now, without re-entering any other handler.
        old = self._body
        self._body = None
        if old is not None:
            self._holder.removeWidget(old)
            surf = getattr(old, "_surface", old)
            try:
                if hasattr(surf, "setSource"):
                    surf.setSource(QUrl())
            except RuntimeError:
                pass
            old.setParent(None)
            old.deleteLater()
            QApplication.sendPostedEvents(old, QEvent.Type.DeferredDelete)
        try:
            # the control bar supplies the sun/sky/stars/env kwargs, so a fresh
            # widget opens already lit and already honouring the switches.
            body = Plan3DQuickWidget(model, parent=self,
                                     on_yaw=self._on_orbit_yaw,
                                     on_toggle_room=self._toggle_room_lights,
                                     **self._sun.build_kwargs())
        except ImportError:
            self._win.status(self._win.VIEWER_HINT)
            return
        except RuntimeError as exc:
            self._win.status(f"3D view could not load its scene: {exc}")
            return
        self._holder.addWidget(body)
        self._body = body
        self._sun.set_body(body)

    def _on_orbit_yaw(self, yaw):
        """0411: the live orbit yaw, pushed from QML as the view turns. Store
        it; if the near-wall cut is on, arm the throttle to re-cut for the new
        camera direction."""
        self._yaw = float(yaw)
        if self.cut_near.isChecked():
            self._recut_timer.start()

    def _recut_now(self):
        """Re-cut the near walls for the current view IN PLACE (reload, so the
        camera is preserved -- the whole point of doing this on orbit). Only
        when the cut is on, a body exists, no widget swap is mid-flight, and the
        view actually turned enough to change which walls are near."""
        if (self._body is None or self._building
                or not self.cut_near.isChecked()):
            return
        reload_fn = getattr(self._body, "reload", None)
        if reload_fn is None:
            return
        if self._cut_az is not None:
            d = abs((self._yaw - self._cut_az + 180.0) % 360.0 - 180.0)
            if d < 6.0:                      # not worth a re-mesh yet
                return
        try:
            from floorplanner.viewer.fp3d import build_model
        except ImportError:
            return
        doc = self._doc()
        name = self.floor_combo.currentText()
        lid = next((L["id"] for L in doc.get("levels", [])
                    if L.get("name") == name), None)
        dollhouse = self.open_top.isChecked()
        self._cut_az = self._yaw
        model = build_model(doc, levels=[lid] if lid else None,
                            roofs=not dollhouse, ceilings=not dollhouse,
                            cut_near_walls=True, view_azimuth_deg=self._yaw)
        reload_fn(model)

    def _toggle_room_lights(self, plan_x, plan_y):
        """0426: a RIGHT-CLICK in the 3D view at plan (x, y) -- flip every light
        fixture of the room that holds that point, on the shown floor. One switch
        for the room: if anything in it is lit, switch the room OFF, else ON. The
        nearest-camera budget then re-picks which lit rooms the engine shows, so
        turning a near room on drops the FARTHEST from the render on its own.

        Reloads the mesh IN PLACE (camera preserved) rather than going through
        `_rebuild` (a widget swap that resets the orbit to the home view), and
        marks the new document current so the debounced auto-rebuild -- which the
        `apply_params` scene change arms -- short-circuits instead of resetting."""
        if self._body is None or self._building:
            return
        floor = self.floor_combo.currentText()
        if not self._win._flip_room_lights_at(plan_x, plan_y, floors={floor}):
            return
        try:
            from floorplanner.viewer.fp3d import build_model
        except ImportError:
            self._rebuild(force=True)
            return
        import json
        doc = self._doc()                        # re-walks the scene: reflects the flip
        name = self.floor_combo.currentText()
        lid = next((L["id"] for L in doc.get("levels", [])
                    if L.get("name") == name), None)
        dollhouse = self.open_top.isChecked()
        cut = self.cut_near.isChecked()
        # whichever update path runs, mark THIS document current so the debounced
        # auto-rebuild the apply_params change armed (a widget swap that resets
        # the orbit to the home view) short-circuits instead of firing.
        self._last_key = (lid, dollhouse, cut,
                          json.dumps(doc, sort_keys=True, default=str))
        relight = getattr(self._body, "relight", None)
        if relight is not None:                  # 0430: lights only, no re-mesh
            lm = build_model(doc, levels=[lid] if lid else None, furnishings=True,
                             floors=False, openings=False, roofs=False,
                             ceilings=False)
            relight(lm.lights)
            return
        reload_fn = getattr(self._body, "reload", None)
        if reload_fn is None:                    # no in-place path -- fall back
            self._rebuild(force=True)
            return
        model = build_model(doc, levels=[lid] if lid else None,
                            roofs=not dollhouse, ceilings=not dollhouse,
                            cut_near_walls=cut, view_azimuth_deg=self._yaw)
        reload_fn(model)

    def closeEvent(self, e):
        try:
            self._win.scene.changed.disconnect(self._on_scene_changed)
        except (TypeError, RuntimeError):
            pass
        if getattr(self._win, "_plan_3d_window", None) is self:
            self._win._plan_3d_window = None
        super().closeEvent(e)


class MainWindow(QMainWindow, PlanIOMixin, CsvIOMixin,
                 ImageIOMixin, LevelsMixin):
    HINTS = {
        TOOL_SELECT: ("Select: drag wall BODY to slide it sideways (it "
                      "lands on the grid) \u2022 drag wall ENDS to lengthen/shorten "
                      "(Shift = off the grid, any angle) \u2022 drag furnishings from the "
                      "right palette onto the plan \u2022 Ctrl+click toggles "
                      "items in the selection set, Ctrl+drag rubber-bands "
                      "more in, Ctrl+G groups, Ctrl+X/C/V cut-copy-paste "
                      "\u2022 drag empty space to pan \u2022 wheel zoom"),
        TOOL_WALL_EXT: "Exterior wall (6\"): click-drag to draw. Orthogonal "
                       "from the anchor (Shift = off the grid, any "
                       "angle; Ctrl = 15° steps). Esc cancels.",
        TOOL_WALL_INT: "Interior wall (4 1/2\"): click-drag to draw. "
                       "Orthogonal from the anchor (Shift = off the grid, "
                       "any angle; Ctrl = 15° steps). Esc cancels.",
        TOOL_DOOR: "Door: click on a wall, then enter the WWHH size "
                   "(e.g. 3280 = 32\" x 80\").",
        TOOL_WINDOW: "Window: click on a wall, then enter the WWHH size "
                     "(e.g. 3648 = 36\" x 48\").",
        TOOL_ROOM: "Room name: click inside an enclosed area to name a room, "
                   "then the tool reverts to Select. Ctrl+click the tool to "
                   "keep it active for several rooms.",
        TOOL_ROOF_RIDGE: "Roof ridge: click-drag to sketch the ridge line "
                         "(Shift = off the grid, any angle; Ctrl = 15° steps, same as a "
                         "wall). Release, then click the eaves wall this "
                         "roof spans over. Esc cancels.",
        TOOL_ROOF_DORMER: "Dormer: press on a roof plane (snaps to the orange "
                          "clip trace), drag along it to set the width "
                          "(Shift = free direction), release to set the "
                          "heights. Shift+click builds a full gable dormer "
                          "to the eaves at the roof's pitch. Esc cancels.",
        TOOL_TEXT: "Annotation: click where the text goes, then type it. "
                   "Drag a text to move it; double-click to edit it.",
        TOOL_MEASURE: "Measure: press on the first point and drag to the second "
                      "-- each end snaps to a corner, a wall, an opening's jamb "
                      "or the datum; both on one wall and the measure runs "
                      "along it. Drag a finished measure to set it off the "
                      "wall. Esc cancels.",
        TOOL_DATUM: "Datum: click to place this level's datum point; the Measure "
                    "tool snaps to it, so a run of measures can share one end.",
        TOOL_LEADER: "Leader: press on the thing to name (snaps to a corner, a wall, "
                     "a jamb or the datum), drag to where the text goes, release and "
                     "type the text. Drag a leader to move it; select it for its two "
                     "knobs; double-click to edit the text. Esc cancels.",
        TOOL_CAMERA: "Camera: click in a room or by a wall to drop a viewpoint, then "
                     "drag its round handle to aim it. Double-click the camera (or "
                     "right-click → Open elevation) for an elevation of the wall "
                     "it faces. View ▸ Show cameras hides them all.",
        TOOL_PAVING: "Paving: click the centreline point by point, then double-click "
                     "(or press Enter) to finish -- a driveway or sidewalk of the "
                     "chosen width, or a free-polygon apron. Esc clears the run.",
    }

    def __init__(self):
        super().__init__()
        self.tool = TOOL_SELECT
        self._room_sticky = False        # one-shot Room tool unless Ctrl-set
        self._cameras_visible = True     # 0313: View ▸ Show cameras toggle
        self._site = {}                  # 0412: doc["site"] -- lat/lon + north_deg
        self._site_visible = True        # 0412: View ▸ Show north arrow toggle
        self._exterior = None            # 0431 A1: doc["exterior"] -- art scheme
        self._north_item = None          # 0413: the on-plan North arrow (scene item)
        self._scenario = None            # 0417 (3a): the active sun-study scenario (lazy)
        self._scenario_path = None       # its file on disk, or None if never saved
        self._scenario_dirty = False     # its OWN unsaved flag, separate from the plan
        self.last_door = "3280"
        self.last_window = "3648"
        self.current_path = None
        self.room_clipboard = None
        self.item_clipboard = None        # cut/copied walls + furnishings
        self._recorder = None             # active MacroRecorderDialog (or None)
        self._recorder_dialog = None      # the (reused) recorder window
        # floors: the authoritative roster (model Floor dataclasses) lives here;
        # config's runtime cache mirrors it via _sync_floor_state.  active_floor
        # and show_other_floors are VIEW state (kept out of serialize/undo).
        # Set before _build_menus so the Floors menu can build from it.
        self.floors = [Floor(DEFAULT_FLOOR)]
        self.active_floor = DEFAULT_FLOOR
        self.show_other_floors = False
        self._update_title()

        self.scene = QGraphicsScene(self)
        self.scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self._apply_canvas()
        self.view = PlanView(self.scene, self)
        self.setCentralWidget(self.view)

        self._build_toolbar()
        self._build_menus()
        self._build_palette()

        self.coord_label = QLabel("")
        self.statusBar().addPermanentWidget(self.coord_label)
        # the selected wall's identity: id + its two vertices, cleared unless
        # exactly one wall is selected -- kept updated in _apply_edit_actions,
        # the existing debounced selectionChanged handler, rather than a
        # second listener
        self.wall_label = QLabel("")
        self.wall_label.setStyleSheet("QLabel { padding: 0 6px; }")
        self.statusBar().addPermanentWidget(self.wall_label)
        # active-floor indicator: click to pop a quick floor-switch menu
        self.floor_label = QLabel("Floor: default")
        self.floor_label.setToolTip("Active floor — click to switch")
        self.floor_label.setStyleSheet("QLabel { padding: 0 6px; }")
        self.floor_label.mousePressEvent = lambda e: self._popup_floor_menu()
        self.statusBar().addPermanentWidget(self.floor_label)
        # launch-time code identity (version · branch @ sha): the truthful
        # answer to "which code is this window running?" -- a process keeps
        # the code it imported, so restart after pulling to pick up changes
        ver_label = QLabel(code_version())
        ver_label.setToolTip("App version and the git branch/commit this "
                             "window was LAUNCHED from. If you pulled or "
                             "edited code since, restart to pick it up.")
        ver_label.setStyleSheet("QLabel { color: #888; padding: 0 6px; }")
        self.statusBar().addPermanentWidget(ver_label)
        self.status(self.HINTS[TOOL_SELECT])

        # keep the toolbar totals current -- debounced behind the 180 ms dirty
        # timer (set up below), not fired on every scene.changed (defect 15:
        # scene.changed emits per repaint region, so a drag ran _update_totals'
        # full room scan dozens of times a second)
        self._update_totals()

        self._z_top = 0                  # running max-z for bring-to-front
        self._sync_floor_state()         # populate the Floors menu + status label

        # undo / redo: full-document snapshots captured after each change
        # settles (debounced), so every canvas operation is reversible
        self._undo_stack = []
        self._redo_stack = []
        self._restoring = False
        # 0394 Phase C: the removal audit log -- what referenceable items have
        # left the plan. Side-state (its items are gone from the scene); it rides
        # snapshot() via design_from_scene, so undo rewinds it. Must exist before
        # the first snapshot() below reads it.
        self._removals = []
        self.refresh_site_marker()       # 0413: the on-plan North arrow at startup
        self._committed_state = self.snapshot()
        self._saved_state = self._committed_state   # last on-disk/new baseline
        self._conversion = None      # P2.1 report, set when a legacy file was
        self._provenance = None      # converted; provenance rides to P2.2's save
        self._doc_settings = {}      # document settings the walk does not model
        self._camera_3d_views = {}   # id(CameraItem) -> its live 3D view dialog
        self._plan_3d_window = None  # 0410: the single modeless Dollhouse window
        self._camera_walk_captured = set()   # 0328: id(dialog) of any CAPTURED walk
        self._dirty_timer = QTimer(self)
        self._dirty_timer.setSingleShot(True)
        self._dirty_timer.setInterval(180)
        self._dirty_timer.timeout.connect(self._settle)          # debounced
        self.scene.changed.connect(self._mark_dirty)
        self.scene.selectionChanged.connect(self._sync_template_action)
        self._update_undo_actions()

        self.resize(1280, 860)
        self.view.scale(1.1, 1.1)
        self.view.centerOn(QPointF(24 * FOOT, 16 * FOOT))

    # -- UI ------------------------------------------------------------------
    def _build_toolbar(self):
        tb = self.addToolBar("Tools")
        tb.setMovable(False)
        tb.setIconSize(QSize(26, 26))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        group = QActionGroup(self)
        group.setExclusive(True)
        self._tool_actions = {}

        defs = [
            (TOOL_SELECT, "Select", "S", "select"),
            (TOOL_WALL_EXT, "Exterior Wall", "E", "wall_ext"),
            (TOOL_WALL_INT, "Interior Wall", "I", "wall_int"),
            (TOOL_DOOR, "Door", "D", "door"),
            (TOOL_WINDOW, "Window", "W", "window"),
            (TOOL_ROOM, "Room Name", "R", "room"),
            (TOOL_ROOF_RIDGE, "Roof Ridge", "G", "roof"),
            (TOOL_ROOF_DORMER, "Roof Dormer", "H", "dormer"),
            (TOOL_TEXT, "Annotation", "T", "text"),
            (TOOL_MEASURE, "Measure", "L", "measure"),
            (TOOL_LEADER, "Leader", "N", "leader"),
        ]
        for tool, label, key, icon in defs:
            a = QAction(tool_icon(icon), label, self)
            a.setCheckable(True)
            a.setShortcut(key)
            a.setToolTip(f"{label}  [{key}]")
            a.triggered.connect(lambda _=False, t=tool: self.set_tool(t))
            group.addAction(a)
            tb.addAction(a)
            self._tool_actions[tool] = a
        # 0263: the Datum tool has no toolbar button (Show > Place datum), but
        # it is one of the exclusive group all the same, so choosing it
        # unchecks the others and `set_tool` has an action to check
        a = QAction("Datum", self)
        a.setCheckable(True)
        group.addAction(a)
        self._tool_actions[TOOL_DATUM] = a
        # 0313: the Camera tool has no toolbar button (View ▸ Place camera), but
        # it joins the exclusive group so choosing it unchecks the others
        a = QAction("Camera", self)
        a.setCheckable(True)
        group.addAction(a)
        self._tool_actions[TOOL_CAMERA] = a
        # 0397 R1: the Paving tool has no toolbar button (Draw ▸ Paving…), but
        # joins the exclusive group so choosing it unchecks the others
        a = QAction("Paving", self)
        a.setCheckable(True)
        group.addAction(a)
        self._tool_actions[TOOL_PAVING] = a
        self._tool_actions[TOOL_SELECT].setChecked(True)

        tb.addSeparator()
        a_del = QAction(tool_icon("delete"), "Delete", self)
        a_del.setShortcuts([QKeySequence(Qt.Key.Key_Delete),
                            QKeySequence(Qt.Key.Key_Backspace)])
        a_del.setToolTip("Delete selection  [Del]")
        a_del.triggered.connect(self.delete_selected)
        tb.addAction(a_del)

        a_fit = QAction(tool_icon("zoomfit"), "Zoom Fit", self)
        a_fit.setShortcut("F")
        a_fit.setToolTip("Zoom to fit the plan  [F]")
        a_fit.triggered.connect(self.zoom_fit)
        tb.addAction(a_fit)

        tb.addSeparator()
        # the shuffle-mode toggle (P4.3). Text-only on purpose: a mode reads
        # better as a word than as one more pictogram, and it saves an asset
        self.a_shuffle = QAction("Shuffle", self)
        self.a_shuffle.setCheckable(True)
        self.a_shuffle.setChecked(bool(SETTINGS.get("shuffle", False)))
        self.a_shuffle.setShortcut("Ctrl+H")     # row 37: the ruled chord
        self.a_shuffle.setToolTip(
            "Shuffle mode: drag rooms freely -- nothing merges, welds or "
            "binds until you join a room explicitly  [Ctrl+H]")
        self.a_shuffle.toggled.connect(self._set_shuffle)
        shuffle_btn = QToolButton()
        shuffle_btn.setDefaultAction(self.a_shuffle)
        shuffle_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        tb.addWidget(shuffle_btn)

        tb.addSeparator()
        self.a_undo = QAction(tool_icon("undo"), "Undo", self)
        self.a_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.a_undo.setToolTip("Undo  [Ctrl+Z]")
        self.a_undo.triggered.connect(self.undo)
        self.a_undo.setEnabled(False)
        tb.addAction(self.a_undo)
        self.a_redo = QAction(tool_icon("redo"), "Redo", self)
        self.a_redo.setShortcuts([QKeySequence.StandardKey.Redo,
                                  QKeySequence("Ctrl+Y")])
        self.a_redo.setToolTip("Redo  [Ctrl+Y]")
        self.a_redo.triggered.connect(self.redo)
        self.a_redo.setEnabled(False)
        tb.addAction(self.a_redo)

        tb.addSeparator()
        a_rec = QAction(tool_icon("record"), "Record macro", self)
        a_rec.setToolTip("Record / debug a macro…")
        a_rec.triggered.connect(self.open_macro_recorder)
        tb.addAction(a_rec)

        spacer = QWidget()                       # push the totals to the right
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding,
                             QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.totals_label = QLabel("Totals:  Cost-$0K   Sq. Feet-0")
        self.totals_label.setStyleSheet("padding: 0 12px; font-weight: 600;")
        self.totals_label.setToolTip(
            "Building total: the floor area of every room with “Include "
            "in total square footage” ticked (right-click a room name "
            "→ Properties…), priced at the cost per square foot set "
            "in File ▸ Settings….  Cost is shown in thousands of "
            "dollars.")
        tb.addWidget(self.totals_label)

        a_esc = QAction("select-esc", self)
        a_esc.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        a_esc.triggered.connect(lambda: self.set_tool(TOOL_SELECT))
        self.addAction(a_esc)

    def _build_palette(self):
        dock = QDockWidget("Furnishings", self)
        dock.setObjectName("furnishings")
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.furn_palette = FurnishingPalette(self)
        dock.setWidget(self.furn_palette)
        dock.setMinimumWidth(200)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

    def _build_menus(self):
        m_file = self.menuBar().addMenu("&File")
        a_new = QAction("&New plan", self)
        a_new.setShortcut(QKeySequence.StandardKey.New)
        a_new.triggered.connect(self.new_plan)
        m_file.addAction(a_new)
        a_open = QAction("&Open…", self)
        a_open.setShortcut(QKeySequence.StandardKey.Open)
        a_open.triggered.connect(self.open_plan)
        m_file.addAction(a_open)
        a_imp = QAction("&Import rooms from CSV…", self)
        a_imp.triggered.connect(self.import_rooms_csv)
        m_file.addAction(a_imp)
        a_img = QAction("Import from i&mage (PNG)…", self)
        a_img.triggered.connect(lambda: self.start_image_import())
        m_file.addAction(a_img)
        m_file.addSeparator()
        a_save = QAction("&Save", self)
        a_save.setShortcut(QKeySequence.StandardKey.Save)
        a_save.triggered.connect(self.save_plan)
        m_file.addAction(a_save)
        a_saveas = QAction("Save &As…", self)
        a_saveas.setShortcut(QKeySequence.StandardKey.SaveAs)
        a_saveas.triggered.connect(self.save_plan_as)
        m_file.addAction(a_saveas)
        m_file.addSeparator()
        # THE SUN-STUDY SCENARIO (0417, phase 3a): a small JSON sidecar to the
        # plan holding the day + time of day the sun is drawn for, with its own
        # unsaved flag. New/Open/Save/Save As, app-level per 0415 R15.
        m_scenario = m_file.addMenu("Sce&nario")
        a_scn_new = QAction("&New scenario", self)
        a_scn_new.triggered.connect(self.scenario_new)
        m_scenario.addAction(a_scn_new)
        a_scn_open = QAction("&Open scenario…", self)
        a_scn_open.triggered.connect(lambda: self.scenario_open())
        m_scenario.addAction(a_scn_open)
        a_scn_save = QAction("&Save scenario", self)
        a_scn_save.triggered.connect(self.scenario_save)
        m_scenario.addAction(a_scn_save)
        a_scn_saveas = QAction("Save scenario &as…", self)
        a_scn_saveas.triggered.connect(lambda: self.scenario_save_as())
        m_scenario.addAction(a_scn_saveas)
        m_file.addSeparator()
        # THE EXPORT SUBMENU (0072-ruling.md §4, unblocked by 0116-ruling.md):
        # a REAL `addMenu`, not a label containing "▸" -- the DXF action's own
        # label carried a literal "▸" as plain text (0050-report.md flagged it
        # against itself, never ruled, until Patrick asked for exactly this).
        # Four entries, every existing slot keeping its name (re-parent, not a
        # rewrite) -- the two Import actions above are untouched, he asked
        # about exports.
        m_export = m_file.addMenu("&Export")
        a_exp = QAction("&Rooms as CSV…", self)
        a_exp.triggered.connect(self.export_rooms_csv)
        m_export.addAction(a_exp)
        a_dxf = QAction("&Chief Architect (DXF)…", self)  # handoff 0038
        a_dxf.triggered.connect(self.export_dxf)
        m_export.addAction(a_dxf)
        # PDF PLAN SET (0072-ruling.md §5 / 0116-ruling.md §2). `reportlab`
        # missing -> DISABLED WITH A REASON, not a crash (D40) -- checked with
        # `find_spec`, which does not execute reportlab's own code, only the
        # cheap "is it on disk" question the menu needs.
        a_pdf = QAction("&PDF plan set…", self)
        a_pdf.triggered.connect(self.export_pdf)
        if importlib.util.find_spec("reportlab") is None:
            a_pdf.setEnabled(False)
            a_pdf.setToolTip("reportlab is not installed; PDF export is "
                             "unavailable (pip install reportlab)")
        m_export.addAction(a_pdf)
        a_v4 = QAction("&Legacy v4…", self)            # one release, so nobody
        a_v4.triggered.connect(self.export_legacy_v4)   # is stranded on v5
        m_export.addAction(a_v4)
        m_file.addSeparator()
        a_tload = QAction("&Load template room…", self)   # P4.4
        a_tload.triggered.connect(self.load_template_room)
        m_file.addAction(a_tload)
        self.a_save_template = QAction("Sa&ve template room…", self)
        self.a_save_template.triggered.connect(self.save_template_room)
        self.a_save_template.setEnabled(False)   # only with a floating room
        self.a_save_template.setToolTip(
            "Save the selected FLOATING room as a one-room template")
        m_file.addAction(self.a_save_template)
        m_edit = self.menuBar().addMenu("&Edit")
        m_edit.addAction(self.a_undo)    # same actions as the toolbar buttons
        m_edit.addAction(self.a_redo)
        m_edit.addSeparator()
        for label, keys, slot in [
                ("Cu&t", QKeySequence.StandardKey.Cut, self.cut_selected),
                ("&Copy", QKeySequence.StandardKey.Copy, self.copy_selected),
                ("&Paste", QKeySequence.StandardKey.Paste,
                 self.paste_clipboard)]:
            a = QAction(label, self)
            a.setShortcut(QKeySequence(keys))
            a.triggered.connect(slot)
            m_edit.addAction(a)
        # PASTE ROOM, beside Paste (D53). "Copy room" lives on the ROOM's own
        # context menu; its partner used to live ONLY on the blank-canvas menu,
        # so on a plan that fills the canvas there was nowhere to invoke it --
        # and A1b widening the room menu made copy easier to reach while paste
        # stayed put. It is here so both halves sit on surfaces a user already
        # associates with copy and paste.
        #
        # DELIBERATELY NOT MERGED WITH Ctrl+V. `item_clipboard` and
        # `room_clipboard` are separate stores and joining them is a design
        # question this pass does not own -- filed as its own record.
        self.a_paste_room = QAction("Paste &room", self)
        self.a_paste_room.setShortcut(QKeySequence("Ctrl+Shift+V"))
        self.a_paste_room.triggered.connect(self.paste_room_here)
        m_edit.addAction(self.a_paste_room)
        m_edit.addSeparator()
        self.a_group = QAction("&Group", self)
        self.a_group.setShortcut(QKeySequence("Ctrl+G"))
        self.a_group.triggered.connect(self.group_selected)
        m_edit.addAction(self.a_group)
        self.a_ungroup = QAction("&Ungroup", self)
        self.a_ungroup.setShortcut(QKeySequence("Ctrl+Shift+G"))
        self.a_ungroup.triggered.connect(self.ungroup_selected)
        m_edit.addAction(self.a_ungroup)
        m_edit.addSeparator()
        a_coalesce = QAction("Coalesce all walls now", self)
        a_coalesce.triggered.connect(self.coalesce_all_now)
        m_edit.addAction(a_coalesce)
        a_gaps = QAction("Review wall gaps…", self)
        a_gaps.triggered.connect(self.review_wall_gaps)
        m_edit.addAction(a_gaps)
        a_removed = QAction("Removed-item log…", self)      # 0394 Phase C
        a_removed.triggered.connect(self.show_removal_log)
        m_edit.addAction(a_removed)
        a_ortho = QAction("Wall orthogonality report…", self)  # 0055-ruling.md item B
        a_ortho.triggered.connect(self.review_wall_orthogonality)
        m_edit.addAction(a_ortho)
        a_ortho_repair = QAction("Repair wall orthogonality…", self)  # 0066/0082 item C
        a_ortho_repair.triggered.connect(self.repair_wall_orthogonality)
        m_edit.addAction(a_ortho_repair)
        # Check plan (2026-11): box every design problem on the active floor at
        # once -- the at-a-glance half of the unwelded-end console warning. Show
        # and Clear start disabled; a scan enables them (plancheck.py).
        m_edit.addSeparator()
        a_check = QAction("Check plan for problems", self)
        a_check.triggered.connect(lambda: self.check_plan_and_list())
        m_edit.addAction(a_check)
        self.a_plan_show = QAction("Show/hide plan problems", self)
        self.a_plan_show.setCheckable(True)
        self.a_plan_show.setChecked(False)
        self.a_plan_show.setEnabled(False)
        self.a_plan_show.toggled.connect(self.toggle_plan_problems)
        m_edit.addAction(self.a_plan_show)
        # 2026-12: Check plan opens the navigable list (check_plan_and_list);
        # this action REOPENS it without rescanning after it has been closed.
        # Enabled by a scan, alongside Show and Clear.
        self.a_plan_list = QAction("List plan problems…", self)
        self.a_plan_list.setEnabled(False)
        self.a_plan_list.triggered.connect(self.list_plan_problems)
        m_edit.addAction(self.a_plan_list)
        self.a_plan_clear = QAction("Clear plan problems", self)
        self.a_plan_clear.setEnabled(False)
        self.a_plan_clear.triggered.connect(self.clear_plan_problems)
        m_edit.addAction(self.a_plan_clear)
        m_edit.addSeparator()
        # 0316: Find item -- locate an annotated item by its W/O/... number (or
        # name) and zoom to it. Ctrl+F, freed by moving floor Select to Ctrl+L.
        self.a_find = QAction("&Find item…", self)
        self.a_find.setShortcut(QKeySequence("Ctrl+F"))
        self.a_find.triggered.connect(self.find_item)
        m_edit.addAction(self.a_find)

        # A VIEW MENU, and 3D view is its first item (D53). It had NO menu-bar
        # entry, no shortcut and no toolbar button: `show_3d_view`'s only two
        # call sites were blank-canvas right-clicks, so on a plan that fills
        # the canvas the renderer was unreachable. It is NOT hung under Floors
        # -- `select_floor_popup`'s docstring is right that "a chord named
        # 'select a floor' should not offer a renderer", and that reasoning
        # applies to a menu as much as to a chord. Putting a renderer wherever
        # there was space is how it came to live on blank canvas.
        m_view = self.menuBar().addMenu("&View")
        self.a_3d = QAction("&3D view…", self)
        self.a_3d.setShortcut(QKeySequence("Ctrl+3"))
        self.a_3d.triggered.connect(self.show_3d_view)
        m_view.addAction(self.a_3d)
        # 0410: Dollhouse view -- the active floor alone, open-top (no roof /
        # ceiling overhead). A single-floor companion to 3D view, offered in
        # the same two canvas popups that offer 3D view.
        self.a_dollhouse = QAction("&Dollhouse View…", self)
        self.a_dollhouse.triggered.connect(self.show_dollhouse_view)
        m_view.addAction(self.a_dollhouse)

        # 0313: plan CAMERAS -- a placeable viewpoint that opens an elevation of
        # the wall it faces. "Place camera" starts the tool; "Show cameras" is
        # the switch to hide them all.
        m_view.addSeparator()
        a_cam = QAction("Place &camera", self)
        a_cam.setShortcut(QKeySequence("C"))
        a_cam.triggered.connect(lambda: self.set_tool(TOOL_CAMERA))
        m_view.addAction(a_cam)
        # 0397 R1: the Paving tool -- a driveway / sidewalk / apron as a site room
        a_pave = QAction("Draw &paving…", self)
        a_pave.setShortcut(QKeySequence("P"))
        a_pave.triggered.connect(self.start_paving)
        m_view.addAction(a_pave)
        self.a_show_cameras = QAction("Show c&ameras", self)
        self.a_show_cameras.setCheckable(True)
        self.a_show_cameras.setChecked(self._cameras_visible)
        self.a_show_cameras.toggled.connect(self._set_cameras_visible)
        m_view.addAction(self.a_show_cameras)
        # 0412: the North arrow overlay -- the plan's site heading, double-click
        # to open the Site dialog (location + North).
        self.a_show_site = QAction("Show &north arrow", self)
        self.a_show_site.setCheckable(True)
        self.a_show_site.setChecked(self._site_visible)
        self.a_show_site.toggled.connect(self._set_site_visible)
        m_view.addAction(self.a_show_site)

        # 0263: the Show menu -- annotations, measurements and the items'
        # callouts, each its own switch; the measurement units; the callout
        # ink; the datum. All plan settings, saved with the file.
        m_show = self.menuBar().addMenu("S&how")
        self.a_show_annotations = QAction("&Annotations", self)
        self.a_show_dimensions = QAction("&Measurements", self)
        self.a_show_callouts = QAction("&Item callouts", self)
        for act, key in ((self.a_show_annotations, "show_annotations"),
                         (self.a_show_dimensions, "show_dimensions"),
                         (self.a_show_callouts, "show_callouts")):
            act.setCheckable(True)
            act.setChecked(bool(SETTINGS.get(key, True)))
            act.toggled.connect(lambda on, k=key: self._set_show_flag(k, on))
            m_show.addAction(act)
        m_show.addSeparator()
        self.a_dim_ftin = QAction("Measurements in &feet and inches", self)
        self.a_dim_ftin.setCheckable(True)
        self.a_dim_ftin.setChecked(SETTINGS.get("dimension_units", "ftin") != "in")
        self.a_dim_ftin.toggled.connect(self._set_dimension_units)
        m_show.addAction(self.a_dim_ftin)
        a_colour = QAction("Item callout &colour\u2026", self)
        a_colour.triggered.connect(self.pick_callout_colour)
        m_show.addAction(a_colour)
        m_show.addSeparator()
        a_datum = QAction("Place &datum", self)
        a_datum.triggered.connect(lambda: self.set_tool(TOOL_DATUM))
        m_show.addAction(a_datum)

        m_rooms = self.menuBar().addMenu("&Rooms")
        a_concept = QAction("&New concept room…", self)      # P4.4
        a_concept.triggered.connect(lambda: self.new_concept_room())
        m_rooms.addAction(a_concept)
        m_rooms.addSeparator()
        self._room_op_actions = []
        for label, op in [("&Combine (union)", "combine"),
                          ("&Fragment into pieces", "fragment"),
                          ("&Subtract (1st − 2nd)", "subtract"),
                          ("&Intersect (overlap only)", "intersect")]:
            a = QAction(label, self)
            a.triggered.connect(lambda _checked, o=op: self.room_boolean(o))
            m_rooms.addAction(a)
            self._room_op_actions.append(a)
        m_rooms.addSeparator()
        self.a_align = QAction("&Align to grid", self)
        self.a_align.triggered.connect(self.align_rooms_to_grid)
        m_rooms.addAction(self.a_align)
        self._distribute_actions = []
        for label, horiz in [("Distribute &horizontally", True),
                             ("Distribute &vertically", False)]:
            a = QAction(label, self)
            a.triggered.connect(lambda _c, h=horiz: self.distribute_rooms(h))
            m_rooms.addAction(a)
            self._distribute_actions.append(a)
        a_refresh = QAction("&Refresh rooms (drop unwalled)", self)
        a_refresh.triggered.connect(self.refresh_rooms_cmd)
        m_rooms.addAction(a_refresh)

        # 0139-ruling.md's roofline plan, R2 (menu + ridge sketch + eaves
        # pick + a minimal heights dialog -- 0140-ruling.md sec3)
        m_roof = self.menuBar().addMenu("R&oof")
        self.a_ridge = QAction("&Sketch ridge  [G]", self)   # "G": the toolbar's own shortcut
        self.a_ridge.triggered.connect(lambda: self.set_tool(TOOL_ROOF_RIDGE))
        m_roof.addAction(self.a_ridge)
        # R5b (0191-ruling.md sec2): its OWN tool, not an overloaded press
        # on the ridge tool -- a crossing ridge legitimately starts inside
        # another roof's region, and that press must stay a ridge
        self.a_dormer = QAction("Sketch &dormer  [H]", self)
        self.a_dormer.triggered.connect(lambda: self.set_tool(TOOL_ROOF_DORMER))
        m_roof.addAction(self.a_dormer)
        m_roof.addSeparator()
        # R2c (0145-ruling.md sec2): the pair, invariant Edit implies Show
        self.a_show_roofs = QAction("&Show roof", self)
        self.a_show_roofs.setCheckable(True)
        self.a_show_roofs.setChecked(bool(SETTINGS.get("show_roofs", True)))
        self.a_show_roofs.toggled.connect(self._set_show_roofs)
        m_roof.addAction(self.a_show_roofs)
        self.a_edit_roofs = QAction("&Edit roof", self)
        self.a_edit_roofs.setCheckable(True)
        self.a_edit_roofs.setChecked(bool(SETTINGS.get("edit_roofs", True)))
        self.a_edit_roofs.toggled.connect(self._set_edit_roofs)
        m_roof.addAction(self.a_edit_roofs)

        m_inv = self.menuBar().addMenu("In&ventory")
        for label, slot in [("&House (structure)…", self.inventory_house),
                            ("&Interior furnishings…",
                             self.inventory_interior),
                            ("&Yard items…", self.inventory_yard),
                            ("&Total…", self.inventory_total)]:
            a = QAction(label, self)
            a.triggered.connect(slot)
            m_inv.addAction(a)

        m_ai = self.menuBar().addMenu("&AI")
        a_prices = QAction("Update furnishing &prices…", self)
        a_prices.triggered.connect(self.update_furnishing_prices)
        m_ai.addAction(a_prices)

        m_macro = self.menuBar().addMenu("&Macro")
        a_record = QAction("&Record / Debug…", self)
        a_record.setToolTip("Open the non-modal macro recorder")
        a_record.triggered.connect(self.open_macro_recorder)
        m_macro.addAction(a_record)

        self.m_floors = self.menuBar().addMenu("&Floors")
        self._rebuild_floor_menu()

        m_help = self.menuBar().addMenu("&Help")
        a_about = QAction(f"&About {APP_NAME}…", self)
        a_about.triggered.connect(self.show_about)
        m_help.addAction(a_about)

        # A running-code identity badge in the menu bar's top-right corner:
        # branch @ shorthash (+'*' if the tree is dirty) and a content
        # fingerprint of the package .py files, so "which code am I running?"
        # is answerable at a glance. Best-effort -- never blocks startup.
        try:
            from floorplanner.version import version_label
            self._version_label = QLabel(version_label())
            self._version_label.setObjectName("version_badge")
            self._version_label.setStyleSheet(
                "QLabel#version_badge { color: palette(mid); padding: 0 10px; "
                "font-family: Consolas, monospace; font-size: 11px; }")
            self._version_label.setToolTip("Running code: git branch @ commit "
                                           "(* = uncommitted) · package fingerprint")
            self.menuBar().setCornerWidget(self._version_label,
                                           Qt.Corner.TopRightCorner)
        except Exception:
            self._version_label = None

        # coalesce action enable/disable: a burst of selection changes (rubber-
        # band, select-all before Ctrl+G) fires selectionChanged many times;
        # apply once on the next event loop, like wheelEvent -> _apply_zoom.
        self._edit_actions_timer = QTimer(self)
        self._edit_actions_timer.setSingleShot(True)
        self._edit_actions_timer.setInterval(0)
        self._edit_actions_timer.timeout.connect(self._apply_edit_actions)
        self.scene.selectionChanged.connect(self._update_edit_actions)
        self._apply_edit_actions()            # initial state, synchronously

        m_file.addSeparator()
        a_set = QAction("Se&ttings…", self)
        a_set.triggered.connect(self.edit_settings)
        m_file.addAction(a_set)
        m_file.addSeparator()
        a_quit = QAction("&Quit", self)
        a_quit.setShortcut(QKeySequence.StandardKey.Quit)
        a_quit.triggered.connect(self.close)
        m_file.addAction(a_quit)

    # -- actions ----------------------------------------------------------------
    def _update_totals(self, *args):
        """Refresh the toolbar Totals label: floor area of the rooms flagged
        for inclusion, and that area priced at the cost per square foot."""
        if not hasattr(self, "totals_label"):
            return
        # 0397 R4: a `site` room (paving) rolls into the site area only -- never
        # the finished square feet, never the cost per square foot
        sqft = sum(it.area_sqft for it in self.scene.items()
                   if isinstance(it, RoomItem)
                   and getattr(it, "category", None) != "site"
                   and it.properties.get("include_sqft", True))
        cost_k = sqft * float(SETTINGS.get("cost_per_sqft", 0.0)) / 1000.0
        self.totals_label.setText(
            f"Totals:  Cost-${cost_k:,.0f}K   Sq. Feet-{sqft:,.0f}")

    def edit_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        dlg.apply()
        self._apply_canvas()
        self._update_totals()            # cost per sq ft may have changed
        c = canvas_rect()
        self.status(f'Wall snap {SETTINGS["wall_snap_in"]:g}" · rotation '
                    f'snap {SETTINGS["rotate_snap_deg"]:g}° · canvas '
                    f"{fmt_ftin(c.width())} × {fmt_ftin(c.height())} · "
                    f'${SETTINGS["cost_per_sqft"]:g}/sq ft.')

    def update_furnishing_prices(self):
        """AI ▸ Update furnishing prices…: fetch current purchase prices for
        the whole catalog from the chosen AI system and store them in the
        manifest, refreshing palette tooltips and any placed items."""
        dlg = AIPricingDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_prices:
            return
        n = apply_furnishing_prices(dlg.result_prices)
        if hasattr(self, "furn_palette"):
            self.furn_palette.refresh_prices()
        for it in self.scene.items():
            if isinstance(it, FurnishingItem):
                spec = furnishing_spec(it.kind)
                if spec is not None:
                    it.price = float(spec.get("price", 0.0) or 0.0)
                    tip = (f"{it.name} — {fmt_ftin(it.w)} × {fmt_ftin(it.d)}")
                    if it.price > 0:
                        tip += f"  ·  ${it.price:,.0f}"
                    it.setToolTip(tip)
        self.status(f"Updated purchase prices for {n} furnishing(s) "
                    "from the AI.")

    def show_about(self):
        AboutDialog(self).exec()

    # -- inventories ----------------------------------------------------------
    def _show_inventory(self, title, headers, rows, note=None):
        InventoryDialog(title, headers, rows, parent=self, note=note).exec()

    def inventory_house(self):
        rows, sqft = house_inventory_rows(self.scene)
        self._show_inventory(
            "Inventory — House (structure)", HOUSE_INV_HEADERS, rows,
            note=f"Rooms, doors, windows and walls.  "
                 f"Total floor area {sqft:,.1f} sq ft.")

    def inventory_interior(self):
        interior, _ = classify_furnishings(self.scene)
        rows, qty, cost = furnishing_inventory_rows(interior)
        self._show_inventory(
            "Inventory — Interior furnishings", FURN_INV_HEADERS, rows,
            note=f"{qty} furnishing(s) inside rooms.  Prices come from the "
                 "AI ▸ Update furnishing prices… tool.")

    def inventory_yard(self):
        _, yard = classify_furnishings(self.scene)
        rows, qty, cost = furnishing_inventory_rows(yard)
        self._show_inventory(
            "Inventory — Yard items", FURN_INV_HEADERS, rows,
            note=f"{qty} item(s) outside any room (vehicles, yard "
                 "equipment, patio furniture…).")

    def inventory_total(self):
        rows = total_inventory_rows(self.scene)
        self._show_inventory(
            "Inventory — Total", TOTAL_INV_HEADERS, rows,
            note="Whole-plan summary.  Building cost uses File ▸ Settings ▸ "
                 "cost per sq ft; furnishing prices come from the AI menu.")

    def _apply_canvas(self):
        """Resize the scene around the configured canvas and refresh."""
        m = 30 * FOOT
        self.scene.setSceneRect(canvas_rect().adjusted(-m, -m, m, m))
        self.scene.update()
        self._update_title()
        self._sync_editing_ui()
        self._sync_roof_ui()
        self._sync_show_ui()

    # -- 0263: the Show menu -------------------------------------------------
    def _sync_show_ui(self):
        """Point the Show menu's checks at the document's flags (a load,
        New, an undo) and apply them to the scene."""
        pairs = ((getattr(self, "a_show_annotations", None), "show_annotations"),
                 (getattr(self, "a_show_dimensions", None), "show_dimensions"),
                 (getattr(self, "a_show_callouts", None), "show_callouts"))
        for act, key in pairs:
            if act is not None:
                act.blockSignals(True)
                act.setChecked(bool(SETTINGS.get(key, True)))
                act.blockSignals(False)
        act = getattr(self, "a_dim_ftin", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(SETTINGS.get("dimension_units", "ftin") != "in")
            act.blockSignals(False)
        sync_annotation_visibility(self.scene)
        self.scene.update()

    def _set_show_flag(self, key, on):
        on = bool(on)
        if bool(SETTINGS.get(key, True)) == on:
            return
        SETTINGS[key] = on
        if not on and key == "show_annotations" and self.tool in (TOOL_TEXT, TOOL_LEADER):
            self.set_tool(TOOL_SELECT)
        if not on and key == "show_dimensions" and self.tool in (TOOL_MEASURE, TOOL_DATUM):
            self.set_tool(TOOL_SELECT)
        sync_annotation_visibility(self.scene)
        self.scene.update()
        self._mark_dirty()
        what = {"show_annotations": "Annotations", "show_dimensions": "Measurements",
                "show_callouts": "Item callouts"}[key]
        self.status(f"{what} {'shown' if on else 'hidden'}.")

    def _set_dimension_units(self, ftin):
        units = "ftin" if ftin else "in"
        if SETTINGS.get("dimension_units", "ftin") == units:
            return
        SETTINGS["dimension_units"] = units
        self.scene.update()
        self._mark_dirty()
        self.status("Measurements in feet and inches." if ftin else "Measurements in inches.")

    def pick_callout_colour(self):
        c = QColorDialog.getColor(callout_colour(), self, "Item callout colour")
        if not c.isValid():
            return
        SETTINGS["callout_color"] = c.name()
        self.scene.update()
        self._mark_dirty()
        self.status(f"Item callouts in {c.name()}.")

    def _sync_editing_ui(self):
        """Point the toolbar's shuffle toggle at the document's flag. Called
        from `_apply_canvas` (legacy open / import / New) and from the bridge's
        v5 apply, which never reaches `_apply_canvas`; `_set_shuffle`'s
        same-value guard keeps the setChecked from echoing back into
        SETTINGS."""
        a = getattr(self, "a_shuffle", None)
        if a is not None:
            a.setChecked(bool(SETTINGS.get("shuffle", False)))

    def _set_shuffle(self, on):
        """The toolbar toggle -> the document's `settings.editing.shuffle`.
        Same-value guard: sync from a loaded document must not re-trigger."""
        on = bool(on)
        if bool(SETTINGS.get("shuffle", False)) == on:
            return
        SETTINGS["shuffle"] = on
        if on:
            # THE ONE RE-BASELINE EVENT (ruled 2026-08-03): entering shuffle
            # re-captures what each floating room holds -- what is inside it
            # NOW and unclaimed by a placed room is assigned to it; what it
            # already carried stays its own. Mid-shuffle a float never picks
            # up anything; only turning shuffle off and on again re-runs
            # this.
            from floorplanner.extract import (  # late: higher layer
                capture_floating_furnishings)
            for it in self.scene.items():
                if (isinstance(it, RoomItem)
                        and getattr(it, "placement_state", "placed")
                        == "floating"):
                    capture_floating_furnishings(self.scene, it)
        self._mark_dirty()               # settings are document state (saved)
        rec = getattr(self, "_recorder", None)
        if rec is not None:              # macro recorder: any route to a
            rec.on_shuffle(on)           # flip, as one absolute ^H token
        self.status("Shuffle mode ON: nothing merges, welds or binds -- "
                    "join rooms explicitly (right-click > Join room into "
                    "plan)." if on else
                    "Shuffle mode off: automatic joining passes re-enabled.")

    def _sync_roof_ui(self):
        """R2c (0145-ruling.md sec2): point the Roof menu's two checkboxes
        at the document's flags, and disable the ridge-sketch tool (menu
        action + toolbar button) whenever `edit_roofs` is off -- "the roof
        sketch tools and marker only operate with Edit ON." Called from
        `_apply_canvas` (legacy open/import/New) and the v5 bridge apply,
        same two call sites `_sync_editing_ui` already covers."""
        show = bool(SETTINGS.get("show_roofs", True))
        edit = bool(SETTINGS.get("edit_roofs", True))
        a = getattr(self, "a_show_roofs", None)
        if a is not None:
            a.setChecked(show)
        a = getattr(self, "a_edit_roofs", None)
        if a is not None:
            a.setChecked(edit)
        a = getattr(self, "a_ridge", None)
        if a is not None:
            a.setEnabled(edit)
        a = getattr(self, "a_dormer", None)
        if a is not None:
            a.setEnabled(edit)
        for tool in (TOOL_ROOF_RIDGE, TOOL_ROOF_DORMER):
            a = self._tool_actions.get(tool) if hasattr(
                self, "_tool_actions") else None
            if a is not None:
                a.setEnabled(edit)

    def _set_show_roofs(self, on):
        """Same-value guard, invariant Edit=>Show: unchecking Show forces
        Edit off too (a hidden roof cannot be the one being edited)."""
        on = bool(on)
        if bool(SETTINGS.get("show_roofs", True)) == on:
            return
        SETTINGS["show_roofs"] = on
        if not on:
            SETTINGS["edit_roofs"] = False
            if self.tool in (TOOL_ROOF_RIDGE, TOOL_ROOF_DORMER):
                self.set_tool(TOOL_SELECT)
        self._sync_roof_ui()
        self._sync_floor_state()          # re-applies apply_roof_visibility
        self._mark_dirty()
        self.status("Roofs hidden." if not on else "Roofs shown.")

    def _set_edit_roofs(self, on):
        """Same-value guard, invariant Edit=>Show: checking Edit forces
        Show on too."""
        on = bool(on)
        if bool(SETTINGS.get("edit_roofs", True)) == on:
            return
        SETTINGS["edit_roofs"] = on
        if on:
            SETTINGS["show_roofs"] = True
        elif self.tool in (TOOL_ROOF_RIDGE, TOOL_ROOF_DORMER):
            self.set_tool(TOOL_SELECT)
        self._sync_roof_ui()
        self._sync_floor_state()
        self._mark_dirty()
        self.status("Roofs are now read-only -- clicks and keys reach the "
                    "floor underneath." if not on else
                    "Roofs are editable again.")

    VIEWER_HINT = ("3D view needs pip install -r requirements-viewer.txt")

    def _flip_room_lights_at(self, plan_x, plan_y, floors=None):
        """0427: flip EVERY light fixture of the room that holds plan (x, y) --
        one switch for the room: if anything in it is lit, the room goes dark,
        else it lights. `floors` (a set of floor NAMES) limits the room search;
        None searches every floor (the whole-building views). Returns True if a
        room's lights were changed. Shared by all three 3D views; each one owns
        its own mesh refresh after. Edits the scene through the editor's own
        `apply_params`, so the change is undoable and dirties the plan -- toggling
        a light IS a plan edit, the one the user asked these views to make."""
        from PyQt6.QtCore import QPointF

        from floorplanner.items import FurnishingItem
        from floorplanner.parametric import cabinet_geometry as cg
        from floorplanner.rooms import RoomItem

        pt = QPointF(float(plan_x), float(plan_y))
        room, best = None, None
        for it in self.scene.items():            # smallest-area match (nested rooms)
            if (isinstance(it, RoomItem)
                    and (floors is None or getattr(it, "floor", None) in floors)
                    and it.path.contains(pt)):
                r = it.path.boundingRect()
                a = r.width() * r.height()
                if best is None or a < best:
                    best, room = a, it
        if room is None:
            return False                         # a wall edge / outside every room

        def _lit_kind(kind):
            try:
                p = cg.preset_for(kind)
            except Exception:                    # noqa: BLE001
                return False
            return bool(p) and (p.get("type") in ("light", "mirror")
                                or p.get("model") in ("ceiling_fan", "firepit"))

        def _emits(it):
            try:
                st = cg.normalize_state(it.params or {}, cg.preset_for(it.kind))
                return cg.light_source(st, 96.0) is not None
            except Exception:                    # noqa: BLE001
                return False

        # a fixture belongs to this room when it is its OWNING room (which already
        # matches on the fixture's own floor), so no separate floor filter here
        fixtures = [it for it in self.scene.items()
                    if isinstance(it, FurnishingItem)
                    and _lit_kind(it.kind) and it._owning_room() is room]
        if not fixtures:
            return False
        target_on = not any(_emits(it) for it in fixtures)
        for it in fixtures:
            st = it.draft_state()
            st["on"] = target_on
            it.apply_params(st)                  # rewrites params, fires scene.changed
        return True

    def _whole_plan_toggle(self, get_body, floors=None):
        """A right-click light toggle for a WHOLE-BUILDING 3D view (the modal 3D
        view and the camera view): flip the room, then update ONLY the light
        sources in place. `get_body` is a callable returning the live body
        (deferred, because the body is constructed AFTER this closure).

        0430: a light toggle is NOT geometric, so it goes through `relight` -- a
        lights-only re-push with no mesh rebuilt or re-uploaded. The model it
        feeds is built with the mesh passes OFF (`roofs/floors/ceilings/openings
        =False`), so even that build skips the ~790 ms roof clip. The old full
        `build_model(doc)` + `reload` stays only as a fallback."""
        def _toggle(plan_x, plan_y):
            if not self._flip_room_lights_at(plan_x, plan_y, floors=floors):
                return
            body = get_body()
            if body is None:
                return
            try:
                from floorplanner.viewer.fp3d import build_model
            except ImportError:
                return
            import warnings
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="design_from_scene:")
                doc = self.design_document()
            relight = getattr(body, "relight", None)
            if relight is not None:
                lm = build_model(doc, furnishings=True, floors=False,
                                 openings=False, roofs=False, ceilings=False)
                relight(lm.lights)
                return
            reload_fn = getattr(body, "reload", None)
            if reload_fn is not None:
                reload_fn(build_model(doc))
        return _toggle

    def show_3d_view(self):
        """The 3D popup: render the CURRENT plan, modal, without touching it.

        READ-ONLY BY CONSTRUCTION, and that is the whole discipline here:
        the document comes from `design_document()` -- the same producer the
        save path writes, so there is no second definition of "what this plan
        is" -- and nothing downstream of it holds a scene reference. No file
        is written, no item is touched, and the dirty flag cannot move because
        nothing changes.

        The walk's warning channel is silenced for this call ON PURPOSE: an
        unwelded-end report belongs to the edit that tore the network, and the
        180 ms debounce walk owns that channel and will say so within a frame.
        A viewer that opens is not an edit and must not speak in the edit
        channel -- the same reasoning that keeps `active_floor` out of undo.
        (In a live window the weld baseline is already set by the snapshot in
        `__init__`, so this call cannot establish one either.)
        """
        import warnings
        try:
            from floorplanner.viewer.fp3d import build_model
        except ImportError:
            self.status(self.VIEWER_HINT)
            return None
        with warnings.catch_warnings():
            # SCOPED TO THE ONE MESSAGE, not a blanket ignore. Silencing the
            # whole call would swallow any OTHER warning the walk raises --
            # `except ValueError: continue` wearing a different hat, and the
            # exact family defect 6 spent a phase removing. Only the
            # unwelded-ends line is suppressed, and only because it belongs
            # to the edit that tore the network: the debounce walk owns that
            # channel and will say so within a frame.
            warnings.filterwarnings("ignore", message="design_from_scene:")
            doc = self.design_document()
        # D68: THE ACTIVE FLOOR ONLY, and the floor is read from the WINDOW,
        # not from `doc`. `active_floor` is deliberately VIEW STATE -- kept out
        # of `serialize()` so switching floors is neither undoable nor dirtying
        # -- so the document does not carry it and looking there is the wrong
        # path a fixer would take.
        #
        # THIS REMOVES A REACHABLE CAPABILITY, and that is acceptable HERE and
        # only here, because the capability is BROKEN. D11's z collapse means
        # every floor currently renders at ONE HEIGHT, so "see the whole
        # building" has never actually worked -- it produced a pile, not a
        # building. **This removes a misleading view, not a working one**, which
        # is the distinction PARASITIC REACH exists to make: the rule says
        # budget for what rests on a fault, and what rested on this one was an
        # image that lied.
        #
        # THE ESCAPE EXISTS MEANWHILE: the `fp3d` and `fp3dq` CLIs keep
        # `--level` and can still render everything. D69's control panel is
        # what restores the choice in the UI, and it restores it as a
        # `build_model` parameter (VIEWER_NOTES.md section 1), never as a mesh
        # filter.
        #
        # AND THE ID IS NOT THE NAME. `build_model(levels=…)` filters by level
        # **id** (`L1`, `L2`); `active_floor` is the level **name**
        # (`default`, `second`). Passing the name straight through matches
        # nothing and `build_model` renders an EMPTY MODEL with a note nobody
        # reads -- a silent blank window, which is worse than the defect. The
        # mapping is done here, and a floor with no matching level falls back to
        # the whole document rather than to nothing.
        # R6.a (0197-ruling.md sec4): THE WHOLE BUILDING, by default. D68's
        # narrowing above rested on every level rendering at one height --
        # "an image that lied" -- and R6.0 (D50 closed, 0198-report.md)
        # is what stopped it lying: `elevation_in` now survives the round
        # trip and `build_model` stacks storeys by it. D68's boundary rule
        # still governs -- scope is a `build_model` parameter, never a
        # mesh filter -- and `levels=` stays for D69's panel to ask for
        # one floor again; this call site simply stops asking.
        with _busy_cursor():                     # 0430: ~5 s build blocks the GUI
            model = build_model(doc)
        return self._open_plan_3d(model, "3D view")

    def _open_plan_3d(self, model, title):
        """Show a built `Model` in a modal Qt Quick 3D dialog and return it
        (None when the viewer stack is unavailable -- the reason is on the
        status bar). Shared by the whole-plan `show_3d_view` and the
        single-floor `show_dollhouse_view`; the only differences between them
        are the model handed in and the window title.

        Carries the same sun-study + environment control bar as the dollhouse
        (the shared `SunEnvControls`): date/time/UTC drive the sky and a switch
        per feature toggles the ground, stars, clouds, sun, moon and glitter,
        all pushed live into this one body. Still read-only toward the document
        geometry -- the model is built once and never touched."""
        try:
            from floorplanner.viewer.fp3dq import Plan3DQuickWidget
        except ImportError:
            self.status(self.VIEWER_HINT)
            return None
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(6, 6, 6, 6)
        controls = SunEnvControls(self, dlg)
        # 0427: right-click a room to toggle its lights. Whole-building view, so
        # the search spans every floor; the `_hold` lets the toggle reach the
        # body that is built on the next line.
        _hold = {}
        try:
            with _busy_cursor():                 # 0430: QML load + mesh upload
                body = Plan3DQuickWidget(
                    model, parent=dlg,
                    on_toggle_room=self._whole_plan_toggle(
                        lambda: _hold.get("body")),
                    **controls.build_kwargs())
        except ImportError:          # Qt Quick 3D itself is the optional half
            dlg.deleteLater()
            self.status(self.VIEWER_HINT)
            return None
        except RuntimeError as exc:  # QML loaded but failed -- say which
            dlg.deleteLater()
            self.status(f"3D view could not load its scene: {exc}")
            return None
        lay.addWidget(controls)
        lay.addWidget(body, 1)
        controls.set_body(body)
        _hold["body"] = body                     # 0427: arm the right-click toggle
        dlg.resize(1100, 820)
        dlg.exec()
        return dlg

    def show_dollhouse_view(self):
        """Open (or focus) the modeless DOLLHOUSE window: one floor seen from
        above with an open top, plus a floor selector, an open-top toggle and a
        Refresh button, that follows canvas edits (debounced).

        Read-only by the same construction as `show_3d_view`. Only one such
        window exists at a time; a second call raises the open one rather than
        stacking another. The window maps the selected floor NAME to its level
        id against `design_document()` itself (the name-is-not-the-id care
        `build_model`'s `levels=` filter needs) and renders it with
        `roofs=False, ceilings=False`."""
        existing = self._plan_3d_window
        if existing is not None:
            try:
                existing.raise_()
                existing.activateWindow()
                return existing
            except RuntimeError:                 # the old window was torn down
                self._plan_3d_window = None
        try:
            from floorplanner.viewer.fp3d import build_model  # noqa: F401
        except ImportError:
            self.status(self.VIEWER_HINT)
            return None
        w = Plan3DWindow(self, dollhouse=True, floor_name=self.active_floor)
        self._plan_3d_window = w
        w.show()
        return w

    def _soundscape_doc(self):
        """A fresh plan document for the soundscape to (re)build its sources
        from (0420 R12), with the walk's unwelded-ends warning silenced exactly
        as the 3D views do. Read-only; builds no mesh and touches no scene."""
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="design_from_scene:")
            return self.design_document()

    def show_camera_3d_view(self, camera):
        """A LIVE first-person 3D view rendered from `camera`'s pose, that
        FOLLOWS the camera as it is moved or turned in the plan (the camera is
        the controller, the view its live follower -- Phase 1). Non-modal, one
        window per camera, raised if already open. Called from the camera's
        "3D view from here" switch (`CameraItem.set_show_3d`).

        Unlike `show_3d_view` (modal, read-only), this window stays open and the
        camera streams it a new pose on every move/turn -- a handful of property
        writes, no mesh rebuild (`Plan3DQuickWidget.set_camera_pose`). The plan
        is read ONCE here; a plan EDIT does not yet refresh an open view (a
        later step), so this stays as read-only toward the document as the modal
        viewer is -- only the camera pose is live."""
        reg = self._camera_3d_views
        existing = reg.get(id(camera))
        if existing is not None:
            existing.raise_()
            existing.activateWindow()
            return existing
        try:
            from floorplanner.viewer.fp3d import build_model
            from floorplanner.viewer.fp3dq import Plan3DQuickWidget
        except ImportError:
            self.status(self.VIEWER_HINT)
            return None
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="design_from_scene:")
            doc = self.design_document()
        with _busy_cursor():                     # 0430: ~5 s build blocks the GUI
            model = build_model(doc)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"3D view — {camera.name or 'camera'}")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(6, 6, 6, 6)
        # the same shared sun-study + environment control bar as the other 3D
        # views -- date/time/UTC and a switch per feature, pushed live into this
        # first-person body (the camera pose is live too, see below).
        controls = SunEnvControls(self, dlg)
        # 0427: right-click a room to toggle its lights. First-person on the
        # camera's floor, so the room search is confined to it; `_hold` lets the
        # toggle reach the body built on the next line.
        cam_floor = getattr(camera, "floor", None)
        _hold = {}
        try:
            with _busy_cursor():                 # 0430: QML load + mesh upload
                body = Plan3DQuickWidget(
                    model, parent=dlg, first_person=True,
                    cam_pose=camera.pose_3d(),
                    on_toggle_room=self._whole_plan_toggle(
                        lambda: _hold.get("body"),
                        floors={cam_floor} if cam_floor else None),
                    **controls.build_kwargs())
        except ImportError:
            dlg.deleteLater()
            self.status(self.VIEWER_HINT)
            return None
        except RuntimeError as exc:
            dlg.deleteLater()
            self.status(f"3D view could not load its scene: {exc}")
            return None
        lay.addWidget(controls)
        lay.addWidget(body, 1)
        controls.set_body(body)
        _hold["body"] = body                     # 0427: arm the right-click toggle
        dlg.resize(900, 760)
        # THE BINDING: the camera pushes its pose into this window on every
        # move/turn (`CameraItem._emit_pose` -> this sink). `body` keeps the
        # Pose/meshes alive; the lambda holds `body`, the dialog holds `body`.
        camera._pose_sink = lambda cam, w=body: w.set_camera_pose(*cam.pose_3d())
        # 0328 (Phase 2): the VIEW drives too. A captured walk (WASD + mouse-look)
        # moves the plan CameraItem -- the write-back -- which then re-feeds this
        # view through the sink above (the plan camera stays the one model). The
        # bridge applies the step DEFERRED, off the QML input handler (C2); the
        # capture/release take and drop the one-per-walk undo hold (C4).
        if hasattr(body, "set_walk_callbacks"):
            # 0432 (soundscape S1): spatial audio for the walk. Built LAZILY
            # (nothing until the first capture -- 0420 R2), wired to the walk's
            # own capture/release (the one on/off door, 0422 R3c) and the
            # DEFERRED step path (0420 R3). The listener is a pose and nothing
            # else (0422 R3a). Any trouble is one status line; the view is
            # untouched (0420 R4). Walk camera view only (0420 R12).
            soundscape = None
            try:
                from floorplanner.soundscape import Soundscape
                soundscape = Soundscape(status_cb=self.status)
                soundscape.set_holder("walk-camera")
                soundscape.rebuild(doc)
            except Exception:
                soundscape = None

            # 0438 (Patrick, 2026-12-13): the soundscape does NOT start with the
            # 3D walk. It stays OFF until the user turns it on from the Sound
            # palette, and every component (each furnishing kind + the outdoor
            # beds) is OFF by default -- the user switches on only what they want.
            sound_on = [False]            # master gate, shared with the callbacks

            def _sound_start(cam=camera):
                """Fade the engine up -- only while a walk is captured AND the
                master Sound switch is on."""
                if soundscape is None:
                    return
                soundscape.rebuild(self._soundscape_doc())   # R12: pick up edits
                soundscape.activate()
                # place the ears at the camera NOW, not only on the first walk
                # step -- else the listener sits at the origin, far from every
                # source.
                soundscape.set_listener(*cam.pose_3d(), pitch=0.0,
                                        level=getattr(cam, "floor", None))

            def _sound_stop():
                if soundscape is not None:
                    soundscape.deactivate()

            if soundscape is not None:
                # The Sound palette: a master "Sound" checkbox (OFF by default)
                # and a per-component menu (each entry OFF by default). The master
                # only starts the engine while the walk is captured; a component
                # tick un-mutes that clip, remembered across captures.
                try:
                    snd_bar = QWidget(dlg)
                    snd_lay = QHBoxLayout(snd_bar)
                    snd_lay.setContentsMargins(0, 0, 0, 0)
                    snd_cb = QCheckBox("Sound", snd_bar)
                    snd_cb.setChecked(False)                 # OFF by default
                    snd_cb.setToolTip("Turn the walk's spatial audio on. Off by "
                                      "default; it plays only while you walk the "
                                      "view, and only the components you tick.")

                    def _master_toggled(on):
                        sound_on[0] = bool(on)
                        if not on:
                            _sound_stop()
                        elif id(dlg) in self._camera_walk_captured:
                            _sound_start()

                    snd_cb.toggled.connect(_master_toggled)
                    snd_lay.addWidget(snd_cb)
                    snd_lay.addWidget(QLabel("components:"))
                    snd_btn = QToolButton(snd_bar)
                    snd_btn.setText("choose")
                    snd_btn.setPopupMode(
                        QToolButton.ToolButtonPopupMode.InstantPopup)
                    snd_menu = QMenu(snd_btn)
                    for _info in soundscape.planned_clips(doc):
                        cid = _info["clip_id"]
                        soundscape.set_clip_muted(cid, True)  # OFF by default
                        act = QAction(cid, snd_menu)
                        act.setCheckable(True)
                        act.setChecked(False)                 # unchecked = OFF
                        act.toggled.connect(
                            lambda on, c=cid, ss=soundscape:
                            ss.set_clip_muted(c, not on))
                        snd_menu.addAction(act)
                    snd_btn.setMenu(snd_menu)
                    snd_lay.addWidget(snd_btn)
                    snd_lay.addStretch(1)
                    lay.insertWidget(1, snd_bar)
                except Exception:
                    pass

            def _walk_step(fwd, strafe, dyaw, cam=camera, ss=soundscape):
                cam.apply_walk_step(fwd, strafe, dyaw)
                if ss is not None and sound_on[0]:
                    # pose_3d() -> (x, y, eye_z, aim); pitch stays 0 in S1
                    ss.set_listener(*cam.pose_3d(), pitch=0.0,
                                    level=getattr(cam, "floor", None))

            def _walk_capture(d=dlg):
                self._camera_walk_captured.add(id(d))
                hold_camera_walk(self.scene, True)
                if sound_on[0]:          # only once the user has turned Sound on
                    _sound_start()

            def _walk_release(d=dlg):
                self._release_camera_walk(d)
                _sound_stop()

            body.set_walk_callbacks(step_cb=_walk_step, capture_cb=_walk_capture,
                                    release_cb=_walk_release)
            filt = _CameraWalkEventFilter(self, dlg, body)   # parented to dlg; lives with it
            dlg.installEventFilter(filt)                     # Esc / focus-out (C3 / C4)
            if soundscape is not None:                       # hard stop on close
                dlg.finished.connect(
                    lambda _c, ss=soundscape: ss.close())
        reg[id(camera)] = dlg
        dlg.finished.connect(
            lambda _code, c=camera, d=dlg: self._on_camera_3d_closed(c, d))
        dlg.show()
        dlg.raise_()
        return dlg

    def _release_camera_walk(self, dlg):
        """0328 (Phase 2, C4): drop a dialog's walk capture and, once no walk is
        left captured, the scene-wide undo hold. The ONE place release, focus-out,
        close and reload all funnel through, so the hold can never be left stuck
        and stall the undo record."""
        self._camera_walk_captured.discard(id(dlg))
        if not self._camera_walk_captured:
            hold_camera_walk(self.scene, False)

    def close_camera_3d_view(self, camera):
        """Close the live 3D view bound to `camera`, if any (the camera's switch
        turned off, or the camera deleted)."""
        dlg = self._camera_3d_views.pop(id(camera), None)
        camera._pose_sink = None
        if dlg is not None:
            self._release_camera_walk(dlg)       # C4: drop any held walk first
            dlg.close()

    def _on_camera_3d_closed(self, camera, dlg=None):
        """The window was closed (its X, or `close_camera_3d_view`): unbind and
        drop the camera's 3D switch so the glyph's cube badge clears. Guarded:
        the camera may already be gone (a document reload deleted it)."""
        if dlg is not None:
            self._release_camera_walk(dlg)       # C4: a window closed mid-walk
        self._camera_3d_views.pop(id(camera), None)
        try:
            camera._pose_sink = None
            if getattr(camera, "show_3d", False):
                camera.prepareGeometryChange()
                camera.show_3d = False
                camera.update()
        except RuntimeError:
            pass

    def close_all_camera_3d_views(self):
        """Close every open camera 3D view -- called before the scene is
        reloaded/cleared, so no view is left bound to a camera about to be
        deleted (a stale binding firing into a torn-down item is exactly the
        re-entrancy class behind the 0xC0000409 crash)."""
        for dlg in list(self._camera_3d_views.values()):
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._camera_3d_views.clear()
        # 0328 (Phase 2, C4): a reload closes every view here -- make sure no
        # captured walk is left holding the undo record open.
        self._camera_walk_captured.clear()
        hold_camera_walk(self.scene, False)

    def new_concept_room(self, at=None):
        """Rooms ▸ New concept room… (and the Room tool's blank-canvas menu):
        type a size, get a wall-less FLOATING room there (P4.4)."""
        dlg = ConceptRoomDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        name, w, d = dlg.values()
        if at is None:
            at = self.view.mapToScene(self.view.viewport().rect().center())
        room = make_concept_room(self.scene, name, w, d, at,
                                 floor=self.active_floor)
        self.status(f"Concept room '{room.name}' "
                    f"({w / FOOT:g}' x {d / FOOT:g}') — floating and "
                    "wall-less; drag it by its name.")
        return room

    def finish_roof_ridge(self, item, eaves_wall):
        """Roof ▸ Sketch ridge…'s second half: the ridge is drawn, an eaves
        wall is picked (0139-ruling.md R2 / 0140-ruling.md). The picked wall
        sets ITS side of `item.span_in`; the other side is measured to the
        nearest parallel wall across the ridge, mirroring the picked side
        only when there is none (`eaves_spans_per_side` -- R4b, from
        Patrick's own check: a ridge sketched a few inches off-centre used
        to get one mirrored span and a lopsided footprint). The End-On
        dialog (0140-ruling.md's own "one dialog, two doors" -- this is the
        third: the ridge-sketch tool's own initial prompt) sets the two
        persisted heights. Cancelling drops the ridge entirely, same as an
        under-length wall drag."""
        item.span_in = eaves_spans_per_side(self.scene, item.p1, item.p2,
                                            item.floor, picked=eaves_wall)
        item.rebuild()
        dlg = RoofEndOnDialog(item, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.scene.removeItem(item)
            self.status("Roof ridge cancelled.")
            return None
        dlg.apply()
        self.status(f"Roof ridge added ({fmt_ftin(item.length())} long, "
                    f"ridge {fmt_in(item.ridge_h_in)}, "
                    f"eaves {fmt_in(item.eaves_h_in)}).")
        return item

    def finish_roof_dormer(self, item, auto=False):
        """Roof ▸ Sketch dormer…'s second half (R5b, 0191-ruling.md sec2):
        the face and width are set by the drag, the host by the press; the
        End-On dialog -- its fourth door -- sets the heights, seeded with
        the dormer defaults the tool already put on the item. The dialog
        REFUSES a ridge that cannot meet the host (above the host's own
        ridge): `apply` returns False and the dormer is dropped, exactly
        as a cancelled ridge is.

        `auto` is the Build-Dormer path (`view._build_dormer_auto`), which
        derives every value from one Shift+click: there is no dialog, so the
        finished item is validated by `dormer_stands()` and dropped if its
        ridge cannot meet the host. The status line and the macro record are
        the sketched dormer's, so a Build-Dormer plays back as one DORMER
        token like any other."""
        if auto:
            if not item.dormer_stands():
                self.scene.removeItem(item)
                self.status("Dormer dropped: its ridge cannot meet the host "
                            "roof here.")
                return None
        else:
            dlg = RoofEndOnDialog(item, self)
            if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.apply():
                self.scene.removeItem(item)
                self.status("Dormer cancelled." if dlg.result() != QDialog.DialogCode.Accepted
                            else "Dormer dropped: its ridge cannot meet the host roof "
                                 "(ridge height too high).")
                return None
        # 0445 slice 3: the finished dormer becomes PARAMETRIC -- its geometry
        # is read back into a dormer_geometry state so it carries the furnishing's
        # control surface and from now on edits through the parametric dialog
        # (double-click) and saves that state. The creation dialog above is
        # unchanged, and the conversion round-trips the geometry exactly.
        item.make_parametric_from_geometry()
        self.status(f"Dormer added ({fmt_ftin(item.span_in[0] + item.span_in[1])} "
                    f"wide, ridge {fmt_in(item.ridge_h_in)}, "
                    f"eaves {fmt_in(item.eaves_h_in)}).")
        if self._recorder is not None:
            # the dialog's values ride in one self-contained DORMER token
            self._recorder.on_dormer(item)
        return item

    def _sync_template_action(self):
        """File ▸ Save template room… is live only while exactly one FLOATING
        room is selected (P4.4's ruled rule -- and a structural one: only a
        floating room owns its walls outright, so only it can be cut out
        whole)."""
        a = getattr(self, "a_save_template", None)
        if a is not None:
            a.setEnabled(self.selected_floating_room() is not None)

    def toggle_shuffle(self):
        """Flip shuffle mode through the action, so the toolbar stays in
        sync -- the macro runner's ^H (bare) target."""
        self.a_shuffle.toggle()

    def set_shuffle_mode(self, on):
        """Set shuffle mode absolutely through the action -- the macro
        runner's '^H \"on\"/\"off\"' target."""
        self.a_shuffle.setChecked(bool(on))

    def set_tool(self, tool):
        self.tool = tool
        self.view.cancel_temp()
        self._tool_actions[tool].setChecked(True)
        self.status(self.HINTS[tool])
        if tool == TOOL_ROOM:
            # Ctrl held while choosing the tool keeps it active (sticky);
            # otherwise it reverts to Select after one room is named
            self._room_sticky = bool(QApplication.keyboardModifiers()
                                     & Qt.KeyboardModifier.ControlModifier)
        if self._recorder is not None:
            self._recorder.on_tool(tool)

    def start_paving(self):
        """0397 R1: ask for the paving kind (driveway / sidewalk / apron), then
        arm the Paving tool with that spec; the view collects the clicks."""
        from floorplanner.dialogs import PavingDialog
        dlg = PavingDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.set_tool(TOOL_PAVING)
        self.view.arm_paving(dlg.spec())
        self.status(self.HINTS[TOOL_PAVING])

    def _set_cameras_visible(self, on):
        """0313: View ▸ Show cameras -- hide or show every plan camera at once.
        Session UI state (a placed camera still saves with the plan); new
        cameras placed while hidden start hidden (view.py)."""
        from floorplanner.cameras import CameraItem
        self._cameras_visible = bool(on)
        for it in self.scene.items():
            if isinstance(it, CameraItem):
                it.setVisible(self._cameras_visible)

    def _set_site_visible(self, on):
        """0412/0413: View ▸ Show north arrow -- show or hide the on-plan North
        arrow. Rebuilds (or removes) the scene item."""
        self._site_visible = bool(on)
        self.refresh_site_marker()

    def refresh_site_marker(self):
        """0413: (re)create the on-plan North arrow from `_site`, or remove it.

        The arrow is NOT a serialized scene object -- its heading and position
        are the document datum `doc["site"]`. So it is rebuilt here after every
        scene rebuild (load, undo, new plan) and whenever the site changes. Safe
        to call with no scene yet. A plan never dirties from this: the item syncs
        from `_site` without writing back."""
        old = getattr(self, "_north_item", None)
        if old is not None:
            try:                         # scene.clear() may already have freed it
                sc = old.scene()
                if sc is not None:
                    sc.removeItem(old)
            except RuntimeError:
                pass
        self._north_item = None
        if not self._site_visible:
            return
        from floorplanner.site_marker import NorthArrowItem
        item = NorthArrowItem(self)
        self.scene.addItem(item)
        self._north_item = item

    def edit_site(self):
        """0412: open the Site dialog (location + North heading), editing
        doc["site"]. Also reachable by double-clicking the on-plan North arrow.
        An external location API would set `_site` the same way."""
        from floorplanner.site_dialog import open_site_dialog
        open_site_dialog(self)

    # ----- the sun-study scenario (0417, phase 3a) -------------------------
    def site_coords(self):
        """(lat, lon, north_deg) when the plan's site carries real coordinates,
        else None. Both-zero is treated as unset (no house sits at 0,0), the
        same rule the PDF title block uses."""
        site = self._site or {}
        try:
            lat, lon = float(site.get("lat")), float(site.get("lon"))
        except (TypeError, ValueError):
            return None
        if abs(lat) < 1e-6 and abs(lon) < 1e-6:
            return None
        return lat, lon, float(site.get("north_deg", 0.0) or 0.0)

    def active_scenario(self):
        """The current sun-study scenario, created with sensible defaults (today,
        noon, a UTC offset derived from the site longitude) the first time it is
        asked for."""
        from floorplanner import scenario as _sc
        from floorplanner.sun import utc_offset_for_longitude
        if self._scenario is None:
            coords = self.site_coords()
            offset = utc_offset_for_longitude(coords[1]) if coords else 0.0
            self._scenario = _sc.Scenario(utc_offset_hours=offset)
        return self._scenario

    def mark_scenario_dirty(self):
        self._scenario_dirty = True

    def _scenario_dir(self):
        import os
        for p in (self._scenario_path, self.current_path):
            if p:
                return os.path.dirname(p)
        return ""

    def _sync_sun_window(self):
        """Refresh the 3D window's sun controls from the scenario, if it is open."""
        win3d = getattr(self, "_plan_3d_window", None)
        if win3d is not None and hasattr(win3d, "sync_sun_controls"):
            win3d.sync_sun_controls()

    def scenario_new(self):
        from floorplanner import scenario as _sc
        from floorplanner.sun import utc_offset_for_longitude
        coords = self.site_coords()
        offset = utc_offset_for_longitude(coords[1]) if coords else 0.0
        self._scenario = _sc.Scenario(utc_offset_hours=offset)
        self._scenario_path = None
        self._scenario_dirty = False
        self._sync_sun_window()
        self.status("New sun-study scenario.")

    def scenario_open(self, path=None, interactive=True):
        """Open a scenario file. On a plan-match mismatch it warns but still
        opens (minimal R6; the full warn-what-no-longer-fits is 0415)."""
        import json
        from floorplanner import scenario as _sc
        if path is None:
            from PyQt6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(
                self, "Open Scenario", self._scenario_dir(),
                "Scenario files (*.scenario.json *.json)")
            if not path:
                return False
        try:
            sc = _sc.load(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self._scenario_note(f"Could not open scenario: {exc}", interactive, warn=True)
            return False
        self._scenario = sc
        self._scenario_path = path
        self._scenario_dirty = False
        if not sc.matches_plan(self.snapshot()):
            self._scenario_note(
                "This scenario was saved for a different plan; it still opens.",
                interactive, warn=False)
        self._sync_sun_window()
        self.status(f"Opened scenario: {path}")
        return True

    def scenario_save(self):
        if self._scenario_path is None:
            return self.scenario_save_as()
        return self._scenario_write(self._scenario_path)

    def scenario_save_as(self, path=None):
        if path is None:
            from PyQt6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getSaveFileName(
                self, "Save Scenario As", self._scenario_dir(),
                "Scenario files (*.scenario.json *.json)")
            if not path:
                return False
        return self._scenario_write(path)

    def _scenario_write(self, path):
        from floorplanner import scenario as _sc
        try:
            _sc.save(self.active_scenario(), path, snapshot=self.snapshot())
        except OSError as exc:
            self._scenario_note(f"Could not save scenario: {exc}", True, warn=True)
            return False
        self._scenario_path = path
        self._scenario_dirty = False
        self.status(f"Saved scenario: {path}")
        return True

    def _scenario_note(self, msg, interactive, warn):
        """A message box when interactive, else onto `_import_errors` (headless)."""
        if interactive:
            from PyQt6.QtWidgets import QMessageBox
            (QMessageBox.warning if warn else QMessageBox.information)(
                self, "Scenario", msg)
        elif hasattr(self, "_import_errors"):
            self._import_errors.append(msg)

    def find_item(self):
        """0316: Edit ▸ Find item (Ctrl+F) -- a non-modal dialog that finds an
        annotated item by its session label (W47, O3, R2, …) or its name and
        zooms the view to it. Rebuilt each time so its list reflects the plan as
        it now stands; one is kept open at a time."""
        from floorplanner.find import FindDialog
        dlg = getattr(self, "_find_dialog", None)
        if dlg is not None:
            dlg.close()
        self._find_dialog = FindDialog(self)
        self._find_dialog.show()
        self._find_dialog.raise_()
        self._find_dialog.activateWindow()

    def open_macro_recorder(self):
        """Open (or re-show) the non-modal macro recorder / debugger window."""
        if self._recorder_dialog is None:
            # v2 by default (0216-report.md): it records Shift and Alt on the
            # mouse, which the legacy format cannot say
            self._recorder_dialog = MacroRecorderDialog(self, fmt="v2")
        self._recorder_dialog.show()
        self._recorder_dialog.raise_()
        self._recorder_dialog.activateWindow()

    def status(self, msg):
        self.statusBar().showMessage(msg)

    def show_coords(self, sp: QPointF):
        self.coord_label.setText(
            f"x {fmt_ftin(sp.x())}   y {fmt_ftin(sp.y())}")

    def show_wall_readout(self, wall, end="p2"):
        """A6 (0207-report.md sec4.4): while a wall is drawn or an end is
        dragged, the readout is the SNAPPED end, the length and the heading
        -- where the wall will be, not where the cursor is."""
        p = wall.p1 if end == "p1" else wall.p2
        o = wall.p2 if end == "p1" else wall.p1
        self.show_coords(p)
        ang = heading_deg(o, p)
        self.status(f"Wall {fmt_ftin(wall.length())}"
                    + (f" at {ang:.1f}°" if ang is not None else "")
                    + f" -- end x {fmt_ftin(p.x())}, y {fmt_ftin(p.y())}")

    def _removal_kind(self, it):
        """0394 Phase C: the readable `kind` logged for a removed item, or None
        for an item that carries no reference (not logged)."""
        from floorplanner.cameras import CameraItem   # late: no module-level import
        if isinstance(it, FurnishingItem):
            return it.kind                       # the catalog kind (sofa, dormer)
        if isinstance(it, OpeningItem):
            return it.kind                       # door / window / gate
        if isinstance(it, WallItem):
            return "wall"
        if isinstance(it, RoomItem):
            return "room"
        if isinstance(it, RoofItem):
            return "roof"
        if isinstance(it, CameraItem):
            return "camera"
        return None

    def _log_removal(self, it, cause):
        """0394 Phase C: append what left to the removal audit log, by its stable
        session label. Logs only the REFERENCEABLE kinds (the ones a reference
        quotes); an item with no label or no category is skipped. Reading `.uid`
        mints a label if the item never had one, so the trail always has a
        handle. 0396: the File > Settings 'Log removals' switch turns it off."""
        if not SETTINGS.get("log_removals", True):
            return
        kind = self._removal_kind(it)
        if kind is None:
            return
        label = getattr(it, "uid", None)
        if not label:
            return
        # an opening has no floor of its own -- it belongs to its wall
        floor = getattr(it, "floor", None)
        if floor is None:
            floor = getattr(getattr(it, "wall", None), "floor", None)
        c = it.sceneBoundingRect().center()
        self._removals.append({
            "label": label, "kind": kind,
            **({"level": str(floor)} if floor is not None else {}),
            "pos": [round(c.x(), 2), round(c.y(), 2)], "cause": cause,
        })

    def show_removal_log(self):
        """0394 Phase C: report the removal audit log -- what referenceable
        items have left this plan, by their stable session label, so a reference
        that no longer resolves can be traced. The list reflects NET removals
        (undo rewinds it), so nothing here is currently on the plan."""
        if not self._removals:
            QMessageBox.information(
                self, "Removed-item log",
                "Nothing has been removed from this plan.\n\nWhen you delete a "
                "wall, room, furnishing, opening or roof, its stable label is "
                "recorded here so a reference to it has a trail.")
            return
        lines = []
        for e in self._removals:
            where = ""
            if e.get("level"):
                where = f"  ·  {e['level']}"
            if e.get("pos"):
                where += f"  ·  ({e['pos'][0]:g}, {e['pos'][1]:g})"
            lines.append(f"{e.get('label', '?')}   {e.get('kind', '?')}"
                         f"{where}   [{e.get('cause', '?')}]")
        text = (f"{len(self._removals)} item(s) removed from this plan "
                "(most recent last):\n\n" + "\n".join(lines))
        box = QMessageBox(self)
        box.setWindowTitle("Removed-item log")
        box.setText(text)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()

    def delete_selected(self):
        for it in list(self.scene.selectedItems()):
            if it.scene() is None:
                continue
            if isinstance(it, OpeningItem):
                self._log_removal(it, "delete")
                wall = it.wall
                if it in wall.openings:
                    wall.openings.remove(it)
                self.scene.removeItem(it)
                if wall.scene() is not None:
                    wall.rebuild()
            elif isinstance(it, WallItem):
                # a bordering room survives via its stored outline; the
                # vacated edge becomes an open edge (P4.1). Log the wall and any
                # openings that go down with it, each by its own label.
                for op in list(getattr(it, "openings", []) or []):
                    self._log_removal(op, "delete")
                self._log_removal(it, "delete")
                delete_wall(self.scene, it, settle=False)
            elif isinstance(it, (RoomItem, FurnishingItem, GroupItem, RoofItem,
                                 TextAnnotationItem, DimensionItem, DatumItem, LeaderItem)):
                self._log_removal(it, "delete")      # a no-op for the unlabelled kinds
                self.scene.removeItem(it)
            elif isinstance(it, RoofEndMarkerItem):
                # deleting the MARKER means deleting the roof it marks --
                # a roof always has exactly one, so there is no "just the
                # marker" to remove on its own
                if it.roof.scene() is not None:
                    self._log_removal(it.roof, "delete")
                    self.scene.removeItem(it.roof)
        rebuild_all_walls(self.scene)

    # -- group / ungroup / cut / copy / paste -------------------------------------
    def _update_edit_actions(self):
        """On every selection change: keep the click-order list for subtract
        (cheap, so it stays synchronous and accurate) and schedule the action
        enable/disable pass. A burst of N selection changes coalesces into one
        _apply_edit_actions instead of N (was the biggest measured cost in the
        group workflow -- P0.3b select ratio 27, O(R^2*W) path booleans)."""
        sel = self.scene.selectedItems()
        selset = set(sel)
        order = getattr(self, "_sel_order", [])
        order = [it for it in order if it in selset]
        for it in sel:
            if it not in order:
                order.append(it)
        self._sel_order = order
        if not self._edit_actions_timer.isActive():
            self._edit_actions_timer.start()

    def _apply_edit_actions(self):
        """Enable/disable Group / Ungroup / room-op / align / distribute from a
        cheap COUNT over the selection -- never by building shape specs. Group
        needs 2+ groupables; Ungroup a group; room ops exactly two shapes.

        A "shape" is a directly-selected room (with corners) or a selected group
        (which may enclose a room or be a wall-loop). Counting groups without
        resolving them can over-enable a room op when a selected group encloses
        nothing -- harmless, because every room op re-validates via
        _selected_room_shapes() when it actually fires and no-ops on a bad count.
        This replaces a per-change len(self._selected_room_shapes()) that ran
        bounding_walls() per room and group_room() per group just to take a length."""
        sel = self.scene.selectedItems()
        n = sum(1 for it in sel
                if isinstance(it, (WallItem, FurnishingItem, GroupItem)))
        self.a_group.setEnabled(n >= 2)
        self.a_ungroup.setEnabled(
            any(isinstance(it, GroupItem) for it in sel))
        n_shapes = sum(1 for it in sel
                       if (isinstance(it, RoomItem) and it.corners)
                       or isinstance(it, GroupItem))
        for a in getattr(self, "_room_op_actions", []):
            a.setEnabled(n_shapes == 2)
        if hasattr(self, "a_align"):
            self.a_align.setEnabled(n_shapes >= 1)
        for a in getattr(self, "_distribute_actions", []):
            a.setEnabled(n_shapes >= 3)
        walls = [it for it in sel if isinstance(it, WallItem)]
        if hasattr(self, "wall_label"):
            self.wall_label.setText(self._wall_label_text(walls))

    #: 0094-ruling.md sec3: below this, a deviation is float noise from the
    #: angle snap's own round trip (~4e-15deg, measured), not a real drift
    #: -- five orders of magnitude above the noise, five below the smallest
    #: real corpus drift on record (2.04e-4deg, 0066-ruling.md sec2). There
    #: is no value in that gap and nothing physical lands there.
    ANGLE_CLAUSE_TOL_DEG = 1e-9

    @staticmethod
    def _angle_snap_step_deg() -> float:
        """0093-ruling.md sec2: the wall label's intended-angle grid is
        `SETTINGS["rotate_snap_deg"]` -- the SAME increment `_angle_snapped_
        target` (walls.py) already snaps Ctrl-drags to, deliberately reused
        rather than a second setting meaning the same thing. Falls back to
        90 (cardinals only, today's behaviour) unless the configured step
        divides 90 exactly -- an arbitrary step (the spin box allows 1-90)
        would otherwise make every vertical wall in the plan report a false
        "6deg off axis" at, say, a 7deg step. Never fails, never warns: a
        furnishing-rotation setting must not make the wall label wrong."""
        step = SETTINGS.get("rotate_snap_deg", ROTATE_SNAP_DEFAULT)
        if step <= 0 or abs(round(90.0 / step) * step - 90.0) > 1e-9:
            return 90.0
        return step

    @staticmethod
    def _wall_label_text(walls) -> str:
        """The selected wall's id, its two vertices' id + (x, y) in decimal
        feet (fixed 2 decimals -- 0065-ruling.md sec4), its length, and its
        angle -- for the status bar. Empty unless exactly one wall is
        selected.

        THE ANGLE CLAUSE FIRES IFF THE WALL IS NOT ON AN INTENDED ANGLE
        (0093-ruling.md sec1) -- deviation from the nearest multiple of
        `_angle_snap_step_deg()`, not from the nearest cardinal, so a
        deliberate 45deg wall (itself a multiple of the default 15deg step)
        says nothing at all, heading included (0093 sec5). When it fires,
        BOTH numbers show (0092-ruling.md, closing 0068 sec4): the heading
        at fixed decimals (an absolute bearing, useful precision does not
        scale with size) and the deviation at significant figures (a small
        relative quantity) -- the pair is what makes it honest, since a
        fixed-decimal heading alone can still round to a false cardinal
        below `ANGLE_CLAUSE_TOL_DEG`, and the deviation beside it never
        reads as exactly zero for a real one."""
        if len(walls) != 1:
            return ""
        w = walls[0]
        p1, p2 = w.p1, w.p2
        text = (f"Wall {w.uid}: {w.v1}({fmt_ft2(p1.x())}, {fmt_ft2(p1.y())})ft"
                f" -> {w.v2}({fmt_ft2(p2.x())}, {fmt_ft2(p2.y())})ft"
                f"  len {fmt_ft2(w.length())}ft")
        heading = heading_deg(p1, p2)
        if heading is not None:
            step = MainWindow._angle_snap_step_deg()
            remainder = heading % step
            deviation = min(remainder, step - remainder)
            if deviation > MainWindow.ANGLE_CLAUSE_TOL_DEG:
                text += f"  angle {heading:.4f}deg ({deviation:.3g}deg off axis)"
        return text

    def nudge_selected(self, dx: int, dy: int, fine: bool = False) -> bool:
        """Arrow-key nudge of selected groups / ungrouped furnishings by one
        wall-snap step (a fine 1" step with Ctrl).  Returns True if anything
        moved."""
        step = SNAP_STEP if fine else SETTINGS["wall_snap_in"]
        moved = 0
        for it in self.scene.selectedItems():
            if isinstance(it, GroupItem):
                it.setPos(it.pos().x() + dx * step, it.pos().y() + dy * step)
                it.bake()                 # fold the move into the members
                moved += 1
            elif isinstance(it, FurnishingItem) and it.group() is None:
                it.setPos(it.pos().x() + dx * step, it.pos().y() + dy * step)
                moved += 1
        return moved > 0

    def align_rooms_to_grid(self):
        """Snap the walls of every selected room (or grouped wall-loop) to
        the wall-snap grid, so off-grid rooms line up.  Axis-aligned walls
        stay orthogonal because both endpoints share a coordinate that
        snaps to the same grid line."""
        shapes = self._selected_room_shapes()
        if not shapes:
            self.status("Select rooms (or grouped rooms) to align to the grid.")
            return
        step = SETTINGS["wall_snap_in"]
        walls = set()
        for s in shapes:
            walls.update(s["walls"])
        # RELOCATE the corners; do not assign coordinates. Assigning `p1`/`p2`
        # splits on write, so every wall end came away on a fresh vertex and
        # the outline was left holding the old ones -- measured at P4.5, all
        # four walls of a room snapped to the grid and its outline stayed
        # entirely off it. `relocate_corners` also widens the gather to every
        # room in the scene holding a corner being moved, which is what stops
        # the party-wall neighbour tearing (it deforms instead, ruling 2a).
        rooms = [s["room"] for s in shapes if s["room"] is not None]
        relocate_corners(walls, rooms,
                         lambda v: grid_snap(v.point(), step), self.scene)
        rebuild_all_walls(self.scene)
        self.status(f"Aligned {len(shapes)} room(s) to the "
                    f'{step:g}" grid.')

    def _translate_shape(self, shape, dx, dy):
        """Rigidly shift a room shape (its walls and, if any, its region).

        SAME CORRECTION AS `align_rooms_to_grid`, and it was the more damaging
        of the two: this used to assign `p1`/`p2` AND rebuild the room's corner
        list from fresh `QPointF`s, so the two agreed numerically and shared
        nothing. Measured at P4.5 on a row of three rooms, outline-to-wall
        corner sharing went 4-of-4 to 0-of-4 on EVERY room -- **while
        Distribute moved them by zero**, because assigning the same coordinate
        still mints a vertex. The room looked right and the next wall drag
        stranded it (defect 22's shape, arriving through a different door)."""
        r = shape["room"]
        relocate_corners(shape["walls"], [r] if r is not None else [],
                         lambda v: QPointF(v.x + dx, v.y + dy), self.scene)
        if r is not None:
            r.prepareGeometryChange()
            r.anchor = QPointF(r.anchor.x() + dx, r.anchor.y() + dy)
            if not r.outline:     # outline-less: the stored path IS the region
                r.set_region(QTransform.fromTranslate(dx, dy).map(r.path),
                             r.area_sqft, None)
            r.update()

    def distribute_rooms(self, horizontal: bool):
        """Space the selected rooms so the gaps between them are equal,
        keeping the two outermost rooms fixed (3+ rooms needed)."""
        shapes = self._selected_room_shapes()
        if len(shapes) < 3:
            self.status("Select at least three rooms to distribute evenly.")
            return
        items = [(s, QPolygonF(s["corners"]).boundingRect()) for s in shapes]
        if horizontal:
            items.sort(key=lambda t: t[1].left())
            free = ((items[-1][1].right() - items[0][1].left())
                    - sum(b.width() for _, b in items))
            gap = free / (len(items) - 1)
            cursor = items[0][1].left()
            for s, b in items:
                self._translate_shape(s, cursor - b.left(), 0.0)
                cursor += b.width() + gap
        else:
            items.sort(key=lambda t: t[1].top())
            free = ((items[-1][1].bottom() - items[0][1].top())
                    - sum(b.height() for _, b in items))
            gap = free / (len(items) - 1)
            cursor = items[0][1].top()
            for s, b in items:
                self._translate_shape(s, 0.0, cursor - b.top())
                cursor += b.height() + gap
        rebuild_all_walls(self.scene)
        self.status(f"Distributed {len(shapes)} rooms evenly "
                    f"{'horizontally' if horizontal else 'vertically'}.")

    def refresh_rooms_cmd(self):
        """Re-scan the canvas: delete any room whose region is no longer
        enclosed by walls (e.g. a gray area left behind after its walls
        were moved away), then re-attach the survivors to their walls.

        P3.5: the second half used to be a re-detection sweep (`refresh_rooms`)
        that this command merely triggered on demand. Regions now derive from
        their outlines, so there is nothing to re-detect -- what a user still
        wants from this menu item is the ORPHAN SWEEP above plus a re-bind, and
        that is what it does."""
        sc = self.scene
        removed = 0
        # only the active floor: room_walled tests against active-floor walls, so
        # a room parked on another floor would look unwalled and be wrongly
        # deleted (defect 2).
        rooms = [it for it in sc.items()
                 if isinstance(it, RoomItem) and it.floor == self.active_floor]
        for it in rooms:
            if not room_walled(sc, it):
                sc.removeItem(it)
                removed += 1
        for it in rooms:
            if it.scene() is not None:
                bind_room_walls(sc, it, settle=False)
        rebuild_all_walls(sc)
        self.status(f"Rooms refreshed — removed {removed} orphaned room(s)."
                    if removed else "Rooms refreshed — all rooms are walled.")

    def _selected_room_shapes(self):
        """Ordered list of room shapes from the selection.  Each is a dict
        {corners, name, props, walls, room, group}.  A shape comes from a
        directly selected room, the room a selected group encloses, or --
        when a group is just a closed wall-loop with no RoomItem -- the
        traced loop itself."""
        shapes, seen = [], set()
        for it in getattr(self, "_sel_order", []):
            shape = None
            if isinstance(it, RoomItem) and it.corners:
                # the room's OWN walls, off its outline -- not every wall
                # whose body touches its boundary band. `bounding_walls()` is a
                # proximity query with no floor filter, so it picks up the
                # neighbour's walls and other floors' walls too, and
                # `room_boolean` DELETES what it is handed (defect 8).
                shape = {"corners": [QPointF(c) for c in it.corners],
                         "name": it.name, "props": dict(it.properties),
                         "walls": room_walls(it),
                         "room": it, "group": None, "key": id(it)}
            elif isinstance(it, GroupItem):
                gw = [c for c in it.childItems() if isinstance(c, WallItem)]
                room = group_room(it)
                if room is not None and room.corners:
                    shape = {"corners": [QPointF(c) for c in room.corners],
                             "name": room.name, "props": dict(room.properties),
                             "walls": gw, "room": room, "group": it,
                             "key": id(room)}
                else:
                    loop = trace_wall_loop(gw)
                    if loop:
                        shape = {"corners": loop, "name": "Room", "props": {},
                                 "walls": gw, "room": None, "group": it,
                                 "key": id(it)}
            if shape is not None and shape["key"] not in seen:
                seen.add(shape["key"])
                shapes.append(shape)
        return shapes

    @staticmethod
    def _source_edge(a, b, sources, default_floor):
        """(wall_type, floor) for a result edge a->b, from whichever input wall
        runs along it -- exterior wins a tie, so a combine cannot downgrade an
        exterior wall to an interior one. `("interior", default_floor)` for an
        edge no input covers, which for a boolean result is a genuinely new
        edge and not a lost one."""
        L = QLineF(a, b).length()
        if L < 1e-6:
            return "interior", default_floor
        ux, uy = (b.x() - a.x()) / L, (b.y() - a.y()) / L
        best = None
        for p1, p2, kind, fl in sources:
            ss = []
            for p in (p1, p2):
                vx, vy = p.x() - a.x(), p.y() - a.y()
                if abs(vy * ux - vx * uy) > 1.5:
                    break
                ss.append(vx * ux + vy * uy)
            if len(ss) != 2:
                continue
            lo, hi = max(0.0, min(ss)), min(L, max(ss))
            if hi - lo < 1.0:
                continue
            key = (kind != "exterior", -(hi - lo))
            if best is None or key < best[0]:
                best = (key, kind, fl)
        return (best[1], best[2]) if best else ("interior", default_floor)

    def room_boolean(self, op: str):
        """Boolean op on the two selected rooms' OUTLINE polygons.

        combine = union, intersect = overlap only, subtract = first room
        minus second (selection order), fragment = the three pieces
        (first-only, second-only, overlap).  The two rooms may be selected
        directly, via their groups, or as grouped wall-loops.  The inputs
        and their walls are replaced by freshly walled result rooms.

        DEFECT 8, closed at P3.5, and it was two faults in one operation:

          * IT DELETED WALLS THAT WERE NOT ITS OWN. The inputs' walls came from
            `bounding_walls()`, a proximity query over the whole scene with no
            floor filter -- so a neighbouring room's shared wall, and any wall
            of any other floor whose body happened to touch the band, was
            removed along with the inputs. They now come from each room's
            outline (`room_walls`), which is the definition of "this room's
            walls", and a wall still bordering another room is kept.
          * IT FORCED EVERY RESULT WALL TO `"interior"`. An exterior wall came
            back as a 4.5" interior one after a combine. Each result edge now
            inherits the type (and floor) of whichever input wall runs along it,
            falling back to interior only for an edge no input wall covers --
            which, for a boolean, is a genuinely new edge.

        Both were possible because the operation worked from a re-traced
        boundary rather than from what the rooms said they were made of."""
        shapes = self._selected_room_shapes()
        if len(shapes) != 2:
            self.status("Select two rooms or grouped wall-loops first.")
            return
        s1, s2 = shapes
        sc = self.scene
        # free any grouped sources so their walls are normal scene walls
        for s in (s1, s2):
            g = s["group"]
            if g is not None and g.scene() is not None:
                g.bake()
                g.dissolve()
        p1, p2 = (room_path_from_corners(s1["corners"]),
                  room_path_from_corners(s2["corners"]))
        overlap = p1.intersected(p2)
        name1, name2 = s1["name"], s2["name"]
        if op in ("intersect", "subtract", "fragment") \
                and path_area_sqft(overlap) < 1.0:
            self.status(f"{name1} and {name2} do not overlap.")
            return

        if op == "combine":
            results = [(p1.united(p2), name1, s1["props"])]
        elif op == "subtract":
            results = [(p1.subtracted(p2), name1, s1["props"])]
        elif op == "intersect":
            results = [(overlap, "Overlap", {})]
        elif op == "fragment":
            results = [(p1.subtracted(p2), name1, s1["props"]),
                       (p2.subtracted(p1), name2, s2["props"]),
                       (overlap, "Overlap", {})]
        else:
            return

        # remember what the inputs were made of BEFORE removing them, so the
        # result walls can inherit type and floor per edge instead of being
        # forced to interior (defect 8, second half)
        sources = [(QPointF(w.p1), QPointF(w.p2), w.wall_type, w.floor)
                   for w in list(s1["walls"]) + list(s2["walls"])]
        src_room = s1["room"] or s2["room"]
        floor = src_room.floor if src_room is not None else self.active_floor

        # drop the input rooms and the walls that defined them
        old_walls = set(s1["walls"]) | set(s2["walls"])
        for s in (s1, s2):
            if s["room"] is not None and s["room"].scene() is not None:
                sc.removeItem(s["room"])
        for w in old_walls:
            # a wall still bordering a room that is NOT an input is that room's
            # too; deleting it would break a bystander open (defect 8)
            keep = [r for r in w.rooms
                    if r is not s1["room"] and r is not s2["room"]]
            if w.scene() is not None and not keep:
                sc.removeItem(w)

        # gather result sub-polygons
        regions = []
        for path, base, props in results:
            for poly in path.simplified().toSubpathPolygons():
                corners = simplify_corners(poly)
                if len(corners) >= 3 and poly_area_sqft(corners) >= 1.0:
                    regions.append((corners, base, props))
        # A COMPLETE WALL LOOP FOR EVERY REGION -- shared edges deliberately
        # get a wall per region, with no dedup. That was written to make each
        # fragment "own all its walls" and, on its own, it did not: ownership
        # is a binding question, and `bind_room_walls` binds by geometry, so a
        # room could end up bound to a neighbour's coincident copy (D47).
        #
        # It is KEPT, because it is exactly the shape `extract_room` wants. A
        # private loop per region means extraction finds nothing shared and
        # nothing over-long, so it keeps every wall whole and copies none --
        # the loops stop being duplicates the moment each one belongs to a
        # floating room that is the only thing referencing it.
        region_walls = []
        for corners, _, _ in regions:
            ws, n = [], len(corners)
            for j in range(n):
                a, b = corners[j], corners[(j + 1) % n]
                if QLineF(a, b).length() >= MIN_WALL_LEN:
                    kind, fl = self._source_edge(a, b, sources, floor)
                    w = WallItem(QPointF(a), QPointF(b), kind)
                    w.floor = fl
                    sc.addItem(w)
                    ws.append(w)
            region_walls.append(ws)
        rebuild_all_walls(sc)

        # detect + create the result rooms; for fragment, EXTRACT each piece
        # so it is a floating, self-contained unit (D47)
        from floorplanner.extract import extract_room   # late: higher layer
        sc.clearSelection()
        created = 0
        for (corners, base, props), ws in zip(regions, region_walls,
                                              strict=True):
            res = detect_room(sc, interior_point(QPolygonF(corners)))
            if res is None:
                continue
            room = RoomItem(unique_room_name(sc, base),
                            interior_point(QPolygonF(corners)),
                            res[0], res[1], corners=res[2], properties=props)
            sc.addItem(room)
            bind_room_walls(sc, room)
            if op == "fragment":
                self._claim_region_walls(room, ws)
            created += 1
            if op == "fragment":
                # D47: A FRAGMENT IS A FLOATING ROOM, NOT A GROUP OF WALLS.
                #
                # This used to build a `GroupItem` over the region's own walls
                # so the piece "moves as a self-contained, fully-enclosed
                # unit". That comment describes P4.2's floating room, and it
                # was written before `extract` existed -- so it named the right
                # property and reached for the only mechanism there was.
                #
                # The group could never deliver it. `bind_room_walls` binds by
                # GEOMETRY, and every shared edge here carries one wall per
                # region, so a room could be bound to a NEIGHBOUR's coincident
                # copy: `room_owns_walls` was false for all nine (group, room)
                # pairs, and dragging a piece moved 4 of 4 walls and 0 of 16
                # outline corners -- the room stranded whole, with dashed
                # "open" edges that each had a real wall lying on them.
                #
                # `extract_room` is the mechanism that was missing: it makes
                # every edge's wall the room's OWN (copy-trimming anything
                # shared), privatises the corners an outside wall still
                # touches, folds outline and walls onto one vertex per corner,
                # and flips the state. The result is I12 by construction -- a
                # unit that is self-contained because nothing else references
                # its geometry, rather than because a group says so.
                extract_room(sc, room)
            else:
                room.setSelected(True)
        self.status(f"{op.title()}: {name1} + {name2} -> {created} room(s).")

    @staticmethod
    def _claim_region_walls(room, ws):
        """Point every outline edge at the wall THIS region built for it.

        D47. `bind_room_walls` binds by GEOMETRY, and `fragment` deliberately
        builds one wall per region, so on a shared edge there are two or three
        coincident candidates and the room can be bound to a NEIGHBOUR's copy.
        That is the whole mechanism of the defect, and it survives extraction:
        `extract_room` then sees a wall it must copy-trim (another room is on
        it), mints a copy, and leaves the original bound to nobody -- measured,
        4 orphan walls on the two-room case.

        So the region's own loop is asserted here, before extraction, by
        matching each outline edge to the wall spanning it FROM THIS REGION'S
        LIST ONLY. Geometry still decides which wall covers which edge -- the
        candidate set is what narrows.
        """
        tol = 0.01
        for e, nxt in zip(room.outline, room.outline[1:] + room.outline[:1],
                          strict=True):
            a, b = e.p, nxt.p
            for w in ws:
                p1, p2 = w.p1, w.p2
                fwd = (QLineF(p1, a).length() < tol
                       and QLineF(p2, b).length() < tol)
                rev = (QLineF(p1, b).length() < tol
                       and QLineF(p2, a).length() < tol)
                if fwd or rev:
                    if e.wall is not w:
                        if e.wall is not None:
                            room.unbind_wall(e.wall)
                        e.wall = w
                        room.bind_wall(w)
                    break

    def group_selected(self):
        """Group the selected walls/furnishings (existing groups merge).  When a
        room is selected, its surrounding + interior walls are DUPLICATED into
        the group (the originals stay put) so the group is a movable/copyable
        copy of the room."""
        selected = list(self.scene.selectedItems())
        # walls the user selected directly ride into the group as themselves;
        # a room's walls are duplicated EXCEPT any already selected this way, so
        # selecting a room together with its walls doesn't make a coincident
        # copy of every edge (which bloated the wall count until ungroup).
        # P4.5: A GROUP NEVER COPIES ANYTHING. The schema says so in as many
        # words -- "moving it translates the vertices its members reference
        # plus its member furnishings; rooms are the durable unit" -- and
        # `duplicate_wall` is deleted. A selected room contributes its REAL
        # walls, so there is nothing to reconcile afterwards: no coincident
        # copies to merge on ungroup, no `room_owns_walls` reading false
        # against a group of clones, and no wall count that grows with every
        # group/move/ungroup cycle. `seen` now guards against adopting one
        # wall twice (two selected rooms share a party wall) rather than
        # against copying it twice.
        seen = {id(it) for it in selected if isinstance(it, WallItem)}
        members, old_groups = [], []
        for it in selected:
            if isinstance(it, GroupItem):
                old_groups.append(it)
            elif isinstance(it, (WallItem, FurnishingItem)):
                members.append(it)
            elif isinstance(it, RoomItem):
                for w in room_walls(it) + it.interior_walls():
                    if not isinstance(w, WallItem) or id(w) in seen:
                        continue
                    seen.add(id(w))
                    members.append(w)
        for g in old_groups:
            g.bake()
            members += g.dissolve()
        if len(members) < 2:
            self.status("Select at least two walls/furnishings to group "
                        "(Ctrl+click to multi-select).")
            return
        self.scene.clearSelection()
        group = GroupItem()
        self.scene.addItem(group)
        for it in members:
            group.adopt(it)
        group.setSelected(True)
        self.status(f"Grouped {len(members)} items — drag to move, "
                    "Ctrl+Shift+G to ungroup.")

    def ungroup_selected(self):
        groups = [it for it in self.scene.selectedItems()
                  if isinstance(it, GroupItem)]
        if not groups:
            self.status("Select a group to ungroup.")
            return
        for g in groups:
            g.bake()                      # members keep their moved spot
            for c in g.dissolve():
                c.setSelected(True)
        # REMOVED AT P4.5, exactly as the task line called for ("no
        # duplicate_wall, no coalesce_all on ungroup"). The merge existed to
        # clean up the COPIES grouping used to make; with nothing duplicated
        # there is nothing to clean.
        #
        # WHAT IT ACTUALLY COST, measured on the pre-P4.5 tree rather than
        # assumed: it is PLAN-WIDE, so it re-decomposed walls no gesture had
        # touched -- symmetricP1 80 -> 78 items, planc1TestV5 82 -> 78,
        # planc1.v5 83 -> 80. But the SAVED FILE is byte-identical across it
        # on all three -- measured on `design_document()`, the producer
        # `_write_plan` writes, and on the literal `json.dump` output, not
        # only on `snapshot()`: those are collinear same-type segments the
        # walk planarises to the same thing, and wall count is presentation
        # state (P2.3). So NO GEOMETRY WAS EVER LOST -- what was wrong is that a
        # local gesture silently reshaped the whole plan's item structure,
        # which breaks "the group moves and nothing else changes" and makes
        # undo steps that look bigger than the edit.
        rebuild_all_walls(self.scene)     # rooms re-derive region/outline
        self.status("Ungrouped — items left in place.")

    def coalesce_all_now(self, interactive=True):
        """Edit ▸ Coalesce all walls now: the explicit plan-wide normalization.

        The COMMAND outlives the implementation it was named after (P3.4 (iii)).
        Same menu item, same user intent -- tidy my walls -- new machinery:
        merge every collinear run, then weld the junctions into shared
        vertices. Still forced even when auto-coalesce is switched off."""
        merged, _moved, _shared, split = normalize_walls(self.scene)

        # THE OUTLINE HALF (D61 stage 2a). The wall pass above dissolves a
        # vertex and the ROOM OUTLINE goes on naming it -- measured on a real
        # plan, 103 walls / 26 collinear -> 81 / 3 while the outlines stayed at
        # 159 corners, 69 of them redundant, before and after. That is the half
        # the user sees as "a straight run carrying a dozen handles".
        #
        # DRY RUN FIRST, ALWAYS. The numbers are shown before anything is
        # touched; `interactive=False` takes the applied path without a modal,
        # for tests and macros.
        from floorplanner.rooms import coalesce_outline_corners   # late
        plan = coalesce_outline_corners(self.scene, dry_run=True)
        removed = 0
        if plan["removed"]:
            worst = sorted(((v["removable"], k) for k, v in plan["rooms"].items()
                            if v["removable"]), reverse=True)[:4]
            detail = ", ".join(f"{name} {n}" for n, name in worst)
            ok = True
            if interactive:
                ok = QMessageBox.question(
                    self, "Coalesce room outlines",
                    f"Remove {plan['removed']} redundant outline corner(s) "
                    f"from {len(worst)}+ room(s)?\n\n{detail}\n\n"
                    f"({plan['paths']['exact']} exact on the grid, "
                    f"{plan['paths']['tolerance']} by angle.)\n"
                    f"Largest area change: {plan['max_area_delta_sqft']:.4f} "
                    f"sq ft (bound {plan['area_bound_sqft']} — "
                    f"{plan['refused']['area_would_move']} refused for "
                    f"exceeding it).\nUndo restores the plan.",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes
                ) == QMessageBox.StandardButton.Yes
            if ok:
                removed = coalesce_outline_corners(
                    self.scene, dry_run=False)["removed"]

        rebuild_all_walls(self.scene)
        msg = (f"Coalesced {merged} overlapping wall(s) and welded junctions."
               if merged else "Welded wall junctions.")
        if split:
            msg += f" Split {split} wall(s) at junctions."
        if removed:
            msg += f" Dissolved {removed} redundant outline corner(s)."
        self.status(msg)

    def review_wall_gaps(self):
        """Edit ▸ Review wall gaps… -- defect 34's REVIEW, deliberately not a
        repair. Lists the document's near-vertex pairs in the (0.6", 9.0")
        band; the user closes chosen pairs one at a time. A deliberate 6"
        reveal left alone stays exactly as drawn.

        NON-MODAL (2026-11): so the user can zoom to a gap (a red box marks
        it), edit the walls by hand, and rescan without closing the dialog.
        A reference is kept so it is not garbage-collected while open."""
        old = getattr(self, "_gap_dialog", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:                 # already deleted on close
                pass
        self._gap_dialog = GapReviewDialog(self)
        self._gap_dialog.show()

    def review_wall_orthogonality(self):
        """Edit ▸ Wall orthogonality report… -- 0055-ruling.md item B, a
        REPORT, not a repair. Names every wall off axis and by how much;
        does not decide which are deliberate diagonals and which are drift,
        and nothing in it changes a wall's angle (item C, unruled)."""
        OrthogonalityReportDialog(self).exec()

    def repair_wall_orthogonality(self):
        """Edit ▸ Repair wall orthogonality… -- 0066-ruling.md item C,
        unblocked by 0082-ruling.md. Previews, applies as one undoable
        operation on Apply, never runs automatically (0066 sec5)."""
        OrthogonalityRepairDialog(self).exec()

    def check_plan(self, interactive=True):
        """Edit ▸ Check plan for problems -- box every placeable design problem
        on the ACTIVE floor in red (the fifteen invariants plus the near-vertex
        gaps). A re-run rescans; the status line reports anything on other
        floors or that could not be placed. Enables Show/hide and Clear.

        The boxes are the at-a-glance half; the navigable list opens alongside
        them. The MENU action is `check_plan_and_list`, which runs this scan and
        then `list_plan_problems`; `Edit ▸ List plan problems…` reopens that list
        without rescanning. This method ITSELF only scans and boxes -- it pops no
        window -- so a macro or test drives it headless. The scan's spots are
        kept on `self._plancheck_spots` so the list opens without rescanning.

        Returns the ProblemSpots boxed, so a test or macro reads the result
        without a modal (`interactive` is accepted for call-site symmetry; the
        method shows nothing modal)."""
        from floorplanner.plancheck import PlanCheckOverlay, problem_spots
        if getattr(self, "_plan_overlay", None) is None:
            self._plan_overlay = PlanCheckOverlay(self.scene)

        # DEFECT 26 CLASS. This is a Qt slot, and its scan walks the LIVE
        # scene via `design_from_scene` -- which during an edit can hold
        # transient geometry the validator was never handed on save. An
        # exception escaping here reaches `sys.excepthook` and then
        # `qFatal()` -> `abort()`, and on a Windows GUI session the user
        # loses unsaved work. Unlike `_verify_or_report`, whose job is to
        # SURFACE a named violation (narrow catch), a crash mid-scan is not
        # a finding -- it is a fault to report and survive. So the catch is
        # broad, but never silent: the status line names it and
        # `_persist_plancheck_corpse` writes the traceback and the exact
        # plan to disk, so the fault stays diagnosable (the pattern
        # `_persist_verify_corpse` set). The plan is untouched either way.
        try:
            spots, other, unplaceable, doc = problem_spots(self)
            self._plan_overlay.set_visible(True)
            self._plan_overlay.show_spots(spots)
        except Exception as exc:                 # noqa: BLE001 - must not abort
            path = self._persist_plancheck_corpse(exc)
            tail = f" Details saved to {path}." if path else ""
            self.status(f"Check plan could not run: {type(exc).__name__}: "
                        f"{exc}.{tail} Your plan is unchanged.")
            return []

        self.a_plan_show.blockSignals(True)      # reflect, don't re-toggle
        self.a_plan_show.setChecked(True)
        self.a_plan_show.blockSignals(False)
        self.a_plan_show.setEnabled(bool(spots))
        self.a_plan_clear.setEnabled(bool(spots))
        # keep the scan's spots AND the doc they were placed against, so List
        # plan problems can open the navigator (and box a problem's precise
        # vertex/wall) without rescanning. The boxes are only the active-floor
        # spots; the LIST also shows the off-floor and unplaceable ones, DIMMED,
        # so nothing the scan found disappears -- so List enables when there is
        # ANYTHING to list, Show/Clear only when something was boxed.
        self._plancheck_spots = list(spots)
        self._plancheck_other = list(other)
        self._plancheck_unplaceable = list(unplaceable)
        self._plancheck_doc = doc
        self.a_plan_list.setEnabled(bool(spots or other or unplaceable))

        if spots:
            msg = (f"{len(spots)} problem(s) boxed on floor "
                   f"'{self.active_floor}'")
        else:
            msg = f"No problems to box on floor '{self.active_floor}'"
        tail = []
        if other:
            tail.append(f"{len(other)} on other floor(s)")
        if unplaceable:
            tail.append(f"{len(unplaceable)} could not be placed on the design")
        if tail:
            msg += " (" + "; ".join(tail) + ")"
        self.status(msg + ".")
        return spots

    def check_plan_and_list(self):
        """Edit ▸ Check plan for problems (the menu action). Scan and box as
        `check_plan` does, then -- when the scan found anything -- open the
        NON-MODAL navigator so the problems are a CLICKABLE LIST, not only boxes
        and a status line. Selecting a row takes the view there and draws the
        heavy blue focus box on that problem's precise vertex/wall.

        The scan itself stays `check_plan` (box-only, headless-safe, returns the
        spots) so a macro or test drives it without a window; this thin slot is
        the interactive pairing the menu wants. Returns the boxed spots."""
        spots = self.check_plan()
        if spots:
            self.list_plan_problems()
        return spots

    def list_plan_problems(self):
        """Edit ▸ List plan problems… -- open the NON-MODAL navigator for EVERY
        problem the last Check plan found, selecting one takes the view there.
        The active-floor problems are the boxed ones (primary rows); the
        off-floor and unplaceable ones are listed too but GREYED, each with the
        reason it is not boxed here, so nothing the scan found disappears
        (Patrick, 2026-12). Each row carries the spot's own rectangle, so it
        needs no re-`locate` (a gap names no id and could not be placed from its
        message alone). Replaces any prior problems window, as `_report_problems`
        does. Does nothing until a scan has found something to list."""
        from floorplanner.design.locate import Spot
        from floorplanner.problems import DesignProblemsDialog   # late: UI, no cycle
        spots = getattr(self, "_plancheck_spots", None) or []
        other = getattr(self, "_plancheck_other", None) or []
        unplaceable = getattr(self, "_plancheck_unplaceable", None) or []
        if not (spots or other or unplaceable):
            self.status("Nothing to list -- run Check plan first.")
            return None

        def label_of(sp):
            if sp.kind == "gap" and sp.rect:     # gaps share a message: add where
                return f"{sp.label} at ({sp.rect[0]:.0f}, {sp.rect[1]:.0f})"
            return sp.label

        messages, lspots, dim = [], [], []
        for sp in spots:                         # primary: boxed, active floor
            messages.append(label_of(sp))
            lspots.append(Spot(sp.floor, tuple(sp.rect), (), ()))
            dim.append(None)
        for sp in other:                         # dimmed: on another floor
            messages.append(label_of(sp))
            lspots.append(Spot(sp.floor, tuple(sp.rect), (), ()))
            dim.append(f"on floor '{sp.floor}' -- switch to that floor to box it")
        for sp in unplaceable:                   # dimmed: nothing to place
            messages.append(label_of(sp))
            lspots.append(Spot(sp.floor, tuple(sp.rect), (), ()))
            dim.append("names nothing on the plan, so it cannot be located")

        old = getattr(self, "_problems_dialog", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:                 # already deleted on close
                pass
        boxed = len(spots)
        extra = len(other) + len(unplaceable)
        head = (f"{boxed} problem(s) boxed on floor '{self.active_floor}'"
                + (f"; {extra} more shown greyed (not on this floor)." if extra
                   else ". Select one to focus its vertex/wall."))
        # the plan already carries the red at-a-glance boxes; the list adds the
        # HEAVY BLUE focus box on the selected problem's precise point. `doc`
        # lets it tighten onto the vertex/wall a message names (not the room);
        # `spots` carries the gap rects, which name no id and could not be
        # placed from their message alone.
        dlg = DesignProblemsDialog(
            self, "Plan problems", head, messages,
            getattr(self, "_plancheck_doc", {}), spots=lspots, dim=dim)
        self._problems_dialog = dlg
        dlg.show()
        return dlg

    def toggle_plan_problems(self, on):
        """Edit ▸ Show/hide plan problems -- toggle the boxes' visibility
        without recomputing them."""
        ov = getattr(self, "_plan_overlay", None)
        if ov is not None:
            ov.set_visible(bool(on))

    def _reset_plan_problems(self):
        """Take the plan-check overlay and its navigator down and disable
        Show/List/Clear. Used by `clear_plan_problems` (the Edit action) AND,
        crucially, by New / Open / undo BEFORE they call `scene.clear()`.

        THE ORDER MATTERS. The overlay's red boxes are `QGraphicsRectItem`s the
        scene OWNS; once `scene.clear()` deletes them the overlay's Python
        wrappers dangle -- and because a `QGraphicsRectItem` is not a `QObject`,
        sip cannot mark a deleted one invalid, so the `try/except RuntimeError`
        in `PlanCheckOverlay.clear` never fires and a later `removeItem` touches
        freed memory and CORRUPTS THE HEAP (0xC0000374, seen on Check plan after
        reopening a file without saving). Clearing the overlay while its items
        are still live is the only safe order, so this runs before every scene
        clear, never after. Tolerant of early construction (guards each action),
        so a load during startup -- before the Edit menu exists -- is safe."""
        ov = getattr(self, "_plan_overlay", None)
        if ov is not None:
            ov.clear()                           # remove the boxes WHILE live
        dlg = getattr(self, "_problems_dialog", None)
        if dlg is not None:
            try:
                dlg.close()                      # its focus box clears here too
            except RuntimeError:                 # already deleted on close
                pass
            self._problems_dialog = None
        self._plancheck_spots = []
        self._plancheck_other = []
        self._plancheck_unplaceable = []
        show = getattr(self, "a_plan_show", None)
        if show is not None:
            show.blockSignals(True)
            show.setChecked(False)
            show.blockSignals(False)
            show.setEnabled(False)
        for name in ("a_plan_list", "a_plan_clear"):
            act = getattr(self, name, None)
            if act is not None:
                act.setEnabled(False)

    def clear_plan_problems(self):
        """Edit ▸ Clear plan problems -- take every box down and disable the
        Show/hide, List and Clear items until the next scan. Also closes the
        navigator list, which has nothing left to point at."""
        self._reset_plan_problems()
        self.status("Cleared the plan-check problems.")

    def _selection_spec(self):
        """Selected walls/furnishings (groups expand to their members)
        as a clipboard dict, or None when nothing usable is selected."""
        items = []
        for it in self.scene.selectedItems():
            if isinstance(it, GroupItem):
                it.bake()
                items += it.childItems()
            elif isinstance(it, (WallItem, FurnishingItem)):
                items.append(it)
        if not items:
            return None
        walls, furns = [], []
        xs, ys = [], []
        for it in items:
            if isinstance(it, WallItem):
                walls.append({
                    "type": it.wall_type,
                    "p1": [it.p1.x(), it.p1.y()],
                    "p2": [it.p2.x(), it.p2.y()],
                    "openings": [{
                        "kind": op.kind, "code": op.code, "s": op.s,
                        **op.data(),
                    } for op in it.openings],
                })
                xs += [it.p1.x(), it.p2.x()]
                ys += [it.p1.y(), it.p2.y()]
            else:
                p = it.scenePos()
                furns.append({"kind": it.kind, "pos": [p.x(), p.y()],
                              "rotation": it.rotation(), **it.extra_state()})
                xs.append(p.x())
                ys.append(p.y())
        ref = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2]
        return {"ref": ref, "walls": walls, "furnishings": furns,
                "grouped": len(items) > 1}

    # -- undo / redo ---------------------------------------------------------
    UNDO_LIMIT = 100

    def _settle(self):
        """The debounce timer's one slot: the undo snapshot and the totals,
        once a burst of changes has gone quiet. 0276 (0275-report.md sec5
        step 3): NOT while a roof gesture holds the clips -- a grip, a
        ridge or a dormer drag. 0275 measured the timer firing inside every
        move of a drag whose frames outlasted its 180 ms, adding a 79 ms
        document walk to each frame and filing a mid-gesture snapshot as
        an undo step; it now waits, and fires once the gesture releases."""
        if roof_clips_held(self.scene):
            self._dirty_timer.start()
            return
        # 0328 (3D-camera Phase 2): a captured first-person WALK writes the plan
        # camera every tick; the whole walk is ONE undo step, taken when it
        # releases. Wait for the hold to drop, exactly as for a roof gesture.
        # The hold can never stall the record -- it is dropped on release,
        # focus-out, close and reload (C4).
        if camera_walk_held(self.scene):
            self._dirty_timer.start()
            return
        # 0279: a canvas gesture in progress (a button held on the plan) is
        # snapshotted once, at its end -- a wall or room drag too; a hold
        # with no button actually down (a release that went to a modal
        # dialog) is let go here, so it can never stall the undo record
        if rooms_held(self.scene):
            if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
                self._dirty_timer.start()
                return
            hold_rooms(self.scene, False)
        self._commit_if_changed()
        self._update_totals()

    def _mark_dirty(self, *args):
        """A scene change happened: (re)start the debounce so a burst of
        changes (e.g. a drag) becomes one undo step once it settles."""
        if not self._restoring:
            self._dirty_timer.start()

    def _verify_or_report(self, where, **kw):
        """Run shadow mode, and REPORT a violation instead of dying of it.

        DEFECT 26. `verify()` raises by design, and that is right -- a genuine
        invariant violation must not pass silently. What is wrong is WHERE the
        raise lands: every one of this app's three `verify()` call sites is
        reachable from a Qt callback (the dirty timer, menu actions for
        undo/redo, image import, floor ops and save), and since PyQt 5.5 an
        exception escaping a C++ -> Python callback goes to `sys.excepthook` and
        then `qFatal()`, which calls `abort()`. So a violation found at a
        quiescent point KILLED THE PROCESS -- on Windows, in a GUI session, the
        user loses their work.

        The catch is deliberately narrow: `DesignVerificationError` ONLY. A
        blanket `except Exception` here would be the `except ValueError:
        continue` disease at application scale, hiding real faults behind the
        thing that was meant to surface them. Anything else still propagates.

        Said once, per the R5 wording standard: shadow mode fires at every
        quiescent point, so an unchanged message would repeat on every timer
        tick.

        Returns True when clean. The caller decides what a violation MEANS --
        the edit path carries on (the edit already happened), the save path
        still refuses to write. Only the fatality was the bug; the refusal is a
        deliberate data-integrity decision that predates this fix."""
        try:
            verify(self, where, **kw)
            return True
        except DesignVerificationError as exc:
            self._persist_verify_corpse(where, exc, kw)
            msg = f"Shadow mode: {exc}"
            if msg != getattr(self, "_last_verify_report", None):
                self._last_verify_report = msg
                self.status(msg)
            return False

    def _persist_verify_corpse(self, where, exc, kw):
        """Write everything about a caught violation to disk, then carry on.

        THE GUARD MAKES THIS NEARLY FREE, and that is the point. Before defect
        26's fix a violation ended the process and took its own evidence with
        it; now every catch can pay a permanent artifact instead. At a rate of
        ~2 deep runs in 10, each run is a lottery ticket, and one win yields the
        exact document, the exact rooms and the exact call path -- examinable
        offline, forever, instead of a race to re-observe.

        Recorded: the failing `Design`, the accepted baseline, the full
        violation list, and the PROVENANCE -- a real Python stack, because
        `where` only says "operation" or "save" and there are seven callback
        paths into three call sites (defect 26's audit). The stack says which.

        Never raises. Evidence-gathering that can itself fail the operation
        would be a second defect 26."""
        import datetime
        import json
        import os
        import tempfile
        import traceback
        try:
            root = os.environ.get("FP_VERIFY_DUMP") or os.path.join(
                tempfile.gettempdir(), "floorplanner-verify")
            os.makedirs(root, exist_ok=True)
            doc = kw.get("doc")
            if doc is None:
                doc = self.snapshot()
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            payload = {
                "when": stamp,
                "where": where,
                "error": str(exc),
                "baseline": getattr(self, VERIFY_BASELINE_ATTR, None),
                "violations": check(doc, deep=True),
                "provenance": traceback.format_stack()[-14:],
                # defect 28: is this window still the LIVE one, or a corpse of
                # an earlier test whose dirty timer never stopped?
                "window": {
                    "id": id(self),
                    "visible": bool(self.isVisible()),
                    "timer_active": bool(self._dirty_timer.isActive()),
                    "live_mainwindows": sum(
                        1 for w in QApplication.topLevelWidgets()
                        if type(w).__name__ == "MainWindow"),
                    "title": self.windowTitle(),
                },
                "document": doc,
            }
            path = os.path.join(root, f"verify-{stamp}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=1, default=str)
        except Exception:                     # evidence must never break the app
            pass

    def _persist_plancheck_corpse(self, exc):
        """Write a caught Check-plan failure to disk, then carry on. Returns
        the file path, or None if even the dump failed.

        SAME CONTRACT AS `_persist_verify_corpse` (defect 26). `check_plan`'s
        guard turns a mid-scan crash into a report; this keeps the fault
        diagnosable afterwards -- the exact traceback plus a snapshot of the
        plan that produced it, since the scan runs off the LIVE scene and the
        crashing state is otherwise lost the moment the user edits on.
        `snapshot()` is itself guarded: the scene may be exactly what is
        broken. Never raises -- evidence-gathering that could fail the
        operation would be a second defect 26."""
        import datetime
        import json
        import os
        import tempfile
        import traceback
        try:
            root = os.environ.get("FP_VERIFY_DUMP") or os.path.join(
                tempfile.gettempdir(), "floorplanner-verify")
            os.makedirs(root, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            try:
                doc = self.snapshot()
            except Exception:                # the scene itself may be broken
                doc = None
            payload = {
                "when": stamp,
                "where": "check_plan",
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(),
                "active_floor": getattr(self, "active_floor", None),
                "document": doc,
            }
            path = os.path.join(root, f"plancheck-{stamp}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=1, default=str)
            return path
        except Exception:                    # evidence must never break the app
            return None

    def _commit_if_changed(self):
        """Snapshot the plan as one undo step if it differs from the last
        committed state."""
        if self._restoring:
            return
        # R5, EDIT SURFACE: an opening an edit could not place is reported at
        # the quiescent point, naming the edit that dropped it, and SAID ONCE --
        # the 06c2145 wording standard. Eight sites used to swallow these with
        # `except ValueError: continue` (defect 6); they now file into one
        # vocabulary and this is where the edit half of it reaches a human.
        failed = drain_opening_failures(self.scene)
        if failed and failed != getattr(self, "_last_opening_report", None):
            self._last_opening_report = failed
            head = failed[0]
            more = f" (+{len(failed) - 1} more)" if len(failed) > 1 else ""
            self.status(f"Could not place {head}{more}")
        # Defect 25's gesture arm (P4.1b): the same discipline, its own head
        # -- nothing failed to be placed, so "Could not place" would misblame
        # a door that is fine. The filed sentence is complete on its own.
        # Drained after the opening report so the gesture the user just made
        # wins the status bar when both fire at one quiescent point.
        faults = drain_gesture_faults(self.scene)
        if faults and faults != getattr(self, "_last_gesture_report", None):
            self._last_gesture_report = faults
            more = f" (+{len(faults) - 1} more)" if len(faults) > 1 else ""
            self.status(f"{faults[0]}{more}")
        # ONE walk, shared: the snapshot and the shadow-mode check happen at
        # the same quiescent point, and walking the scene twice here would
        # double the per-edit cost for nothing.
        rep = {}
        ids = {}
        state = self.snapshot(report=rep, ids_out=ids)
        # 0264: the callouts write the ids this very walk minted -- the ids
        # the next save writes and the problem report names
        # 0276: repaint ONLY when an id changed -- the repaint emits
        # scene.changed, which re-arms this very timer; unconditional, it
        # walked and repainted the whole plan every ~280 ms, idle or not
        if stamp_document_ids(self.scene, ids) and SETTINGS.get("show_callouts", True):
            self.scene.update()
        self.verify_settled(doc=state, walk_report=rep)
        if state == self._committed_state:
            return
        self._undo_stack.append(self._committed_state)
        if len(self._undo_stack) > self.UNDO_LIMIT:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._committed_state = state
        self._update_undo_actions()

    def verify_settled(self, doc=None, walk_report=None):
        """P6.a — THE PER-MUTATION INVARIANT HOOK, ON ITS OWN NAME.

        **P1.6 shadow mode: a settled operation is exactly where the document
        must be consistent, so this is the per-mutation hook.** Cheap twelve
        only — an O(n^2) sweep per edit would make the app unusable.

        WHY IT IS A METHOD RATHER THAN THREE LINES INSIDE `_commit_if_changed`,
        which is where it lived until 2026‑08‑11. Read-back 0008 measured what
        `snapshot()`'s eight callers actually protect, and found that
        `_commit_if_changed` **is not an undo function**: it is this
        application's ONLY per-mutation invariant trigger, wearing undo's
        clothes. Phase 6 retires snapshot undo — and retiring it naively would
        have taken `FP_VERIFY_DESIGN` down with it, silently, because nothing in
        the plan said the two were the same call site.

        **So the hook is separated FIRST and ALONE, before any command exists.**
        It is the thing that dies quietly, and doing it first means the cutover
        cannot take it with it. The debounce still calls it — that is the
        settled-operation boundary and P6.b keeps it — but the dependency now
        runs the other way: shadow mode does not need undo to exist.

        `doc` and `walk_report` are passed when the caller has already walked
        the scene, so the shared-walk saving that motivated the original
        inlining is kept. A caller with nothing to share may pass neither.
        """
        return self._verify_or_report("operation", doc=doc,
                                      walk_report=walk_report)

    def _restore_state(self, state):
        self._dirty_timer.stop()
        self._restoring = True
        try:
            # 0283 (option A): rebuild only what differs between the plan on
            # screen and the state restored; anything it cannot apply with
            # certainty -- or any failure part-way -- reloads in full, as before
            done = False
            try:
                done = apply_design_difference(self, self._committed_state, state)
            except Exception as exc:                      # never a half-restore
                warnings.warn(f"restore by difference failed, reloading: {exc!r}",
                              stacklevel=2)
                done = False
            if done and verify_enabled() and self.snapshot() != state:
                warnings.warn("restore by difference disagreed with the state; "
                              "reloading", stacklevel=2)
                done = False
            if not done:
                self.load_data(state, keep_backdrop=True)   # undo keeps the backdrop
            # 0394 Phase C: the removal log is side-state, not a scene item, so
            # neither apply-by-difference nor load_data touches it. Restore it
            # authoritatively from the target snapshot, so undo/redo rewinds the
            # trail in step with the plan (whichever restore path above ran).
            self._removals = [dict(e) for e in (state.get("removals") or [])]
            # 0412: the site datum is side-state too; rewind it with the plan.
            self._site = dict(state.get("site") or {})
            # 0431 A1: the exterior-art scheme is side-state as well -- rewind
            # it with the plan so undo/redo steps the scheme in lock-step.
            self._exterior = copy.deepcopy(state.get("exterior"))
        finally:
            self._restoring = False
        self.refresh_site_marker()       # 0413: re-sync the on-plan North arrow
        # 0282: the restored state IS the committed state. `load_data` is a
        # faithful apply (its own docstring), and the round trip is exact --
        # snapshot(load(state)) == state, pinned on the corpus by
        # tests/test_undo_fast.py -- so walking the scene again here only
        # re-derived what was just applied: ~80 ms of every undo. Should a
        # plan ever round-trip inexactly, the next settle files one extra
        # step to an equivalent state, never a lost one.
        self._committed_state = state
        self._update_undo_actions()

    def _reset_undo(self):
        """Drop the history (after New / Open): the current plan becomes the
        baseline state."""
        self._dirty_timer.stop()
        self._z_top = 0
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._committed_state = self.snapshot()
        self._saved_state = self._committed_state    # fresh New/Open is clean
        self._update_undo_actions()

    def undo(self):
        # fold in any pending change first. 0282 tried to skip this walk when
        # the settle timer was quiet, and must not: `scene.changed` is
        # delivered on a LATER turn of the event loop, so an edit and a
        # Ctrl+Z in the same turn find the timer quiet with a change pending
        # (tests/test_undo.py edits and undoes exactly so) -- the walk stays
        self._commit_if_changed()
        if not self._undo_stack:
            self.status("Nothing to undo.")
            return
        self._redo_stack.append(self._committed_state)
        self._restore_state(self._undo_stack.pop())
        self.status("Undo.")

    def redo(self):
        self._commit_if_changed()
        if not self._redo_stack:
            self.status("Nothing to redo.")
            return
        self._undo_stack.append(self._committed_state)
        self._restore_state(self._redo_stack.pop())
        self.status("Redo.")

    def _update_undo_actions(self):
        if hasattr(self, "a_undo"):
            self.a_undo.setEnabled(bool(self._undo_stack))
            self.a_redo.setEnabled(bool(self._redo_stack))

    def cut_selected(self):
        spec = self._selection_spec()
        if spec is None:
            self.status("Select walls/furnishings (or a group) to cut.")
            return
        self.item_clipboard = spec
        for it in list(self.scene.selectedItems()):
            if isinstance(it, (GroupItem, WallItem, FurnishingItem)) \
                    and it.scene() is not None:
                self.scene.removeItem(it)
        rebuild_all_walls(self.scene)
        n = len(spec["walls"]) + len(spec["furnishings"])
        self.status(f"Cut {n} item(s) — Ctrl+V to paste at the mouse "
                    "position.")

    def copy_selected(self):
        spec = self._selection_spec()
        if spec is None:
            self.status("Select walls/furnishings (or a group) to copy.")
            return
        self.item_clipboard = spec
        n = len(spec["walls"]) + len(spec["furnishings"])
        self.status(f"Copied {n} item(s) — Ctrl+V to paste at the mouse "
                    "position.")

    def paste_clipboard(self):
        """Paste the cut/copied items centred on the mouse position,
        re-grouped when more than one item was taken."""
        spec = self.item_clipboard
        if not spec:
            self.status("Nothing to paste — cut or copy items first.")
            return
        target = self.view._last_scene
        if target is None:
            target = self.view.mapToScene(
                self.view.viewport().rect().center())
        dx, dy = target.x() - spec["ref"][0], target.y() - spec["ref"][1]
        if spec["walls"]:                 # keep walls on the on-centre grid
            dx, dy = wall_snap_len(dx), wall_snap_len(dy)
        else:
            dx, dy = round(dx), round(dy)
        pasted = []
        for wd in spec["walls"]:
            wall = WallItem(QPointF(wd["p1"][0] + dx, wd["p1"][1] + dy),
                            QPointF(wd["p2"][0] + dx, wd["p2"][1] + dy),
                            wd["type"])
            self.scene.addItem(wall)
            for od in wd["openings"]:
                try:
                    op = OpeningItem(wall, od["kind"], od["code"], od["s"])
                except ValueError as exc:
                    report_opening_failure(self.scene, wall, od["kind"],
                                           od["code"], od["s"],
                                           f"{exc} (pasting)")
                    continue
                op.adopt(od)
                wall.openings.append(op)
            wall.rebuild()
            pasted.append(wall)
        for fd in spec["furnishings"]:
            f = make_furnishing(
                fd["kind"], QPointF(fd["pos"][0] + dx, fd["pos"][1] + dy),
                fd["rotation"], fd)
            self.scene.addItem(f)
            pasted.append(f)
        rebuild_all_walls(self.scene)
        self.scene.clearSelection()
        if spec.get("grouped") and len(pasted) > 1:
            group = GroupItem()
            self.scene.addItem(group)
            for it in pasted:
                group.adopt(it)
            group.setSelected(True)
        else:
            for it in pasted:
                it.setSelected(True)
        self.status(f"Pasted {len(pasted)} item(s).")

    def zoom_fit(self):
        items = [it for it in self.scene.items() if isinstance(it, WallItem)]
        if items:
            rect = QRectF()
            for it in items:
                rect = rect.united(it.boundingRect())
            rect = rect.adjusted(-5 * FOOT, -5 * FOOT, 5 * FOOT, 5 * FOOT)
        else:
            rect = QRectF(-2 * FOOT, -2 * FOOT, 60 * FOOT, 44 * FOOT)
        self.view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)


    def _headless(self) -> bool:
        """True under the offscreen Qt platform (tests): skip modal dialogs."""
        return QApplication.platformName() == "offscreen"


    def closeEvent(self, e):
        # no prompt when there is no interactive UI (headless/offscreen tests),
        # otherwise the modal save dialog would block on close
        headless = QApplication.platformName() == "offscreen"
        if headless or self._confirm_discard_changes("Quit Floor Planner"):
            # DEFECT 29. A closed window went on walking the WHOLE document
            # every 180 ms -- snapshotting it, verifying it, and (before defect
            # 26's guard) able to abort the process from it. Close one plan
            # window with another still open and you paid that cost forever,
            # invisibly, for a window you believe is gone.
            #
            # Stopped only once the close is ACCEPTED: a close the user cancels
            # must leave the window exactly as it was, debounce included, or
            # the edit in flight when they hit the X never becomes an undo step.
            self._dirty_timer.stop()
            e.accept()
        else:
            e.ignore()


    # -- save / load -------------------------------------------------------------






    # -- floor operations -----------------------------------------------------

















    def paste_room_here(self):
        """Edit ▸ Paste room (Ctrl+Shift+V) -- paste at the mouse, or the centre.

        `paste_room` wants a LOCATION, which is why it lived on the canvas menu:
        a right-click carries a point and a menu-bar action does not. This
        resolves one the same way `paste_clipboard` does -- the last scene
        position the view saw, falling back to the viewport centre -- so the
        keyboard route lands where the user is looking.
        """
        if not self.room_clipboard:
            self.status("No room copied -- right-click a room and Copy room "
                        "first.")
            return
        at = self.view._last_scene
        if at is None:
            at = self.view.mapToScene(self.view.viewport().rect().center())
        self.paste_room(grid_snap(at))

    def paste_room(self, sp: QPointF):
        """Paste the copied room, centred on `sp`, as a FLOATING room.

        P4.4: the clipboard holds a one-room TEMPLATE DOCUMENT, so paste is
        `insert_room_template` -- the same operation File > Load template room
        performs, with a clipboard instead of a file in the middle. It arrives
        floating because it has joined nothing yet; right-click > Join room
        into plan (or drop it outside shuffle mode) places it.
        """
        if not self.room_clipboard:
            return
        room = self.insert_room_template(self.room_clipboard, at=sp)
        if room is None:
            self.status("Could not paste the room.")
            return
        self.status(f"Pasted room '{room.name}' -- it is FLOATING: drag it "
                    "by its name, then right-click it to join it in.")

    # -- CSV room import ----------------------------------------------------------



    # -- import a plan from a PNG image (preview -> accept) -------------------



    # -- interactive image backdrop: place, calibrate, extract ---------------










    # -- headless / macro hooks ----------------------------------------------
    # These let an external driver (fp_macro.py) load, edit, snapshot and save
    # a plan with no dialogs.  See docs/macro_language.md for the macro syntax.






    def prepare_headless(self, w: int = 1280, h: int = 860):
        """Size the window/view and fit the canvas so scene<->viewport
        mapping is valid for synthesized mouse events when running
        offscreen.  Call once before driving a macro that uses CLICK/DRAG."""
        self.resize(w, h)
        self.view.resize(w, max(200, h - 120))
        margin = 5 * FOOT
        self.view.setSceneRect(canvas_rect().adjusted(
            -margin, -margin, margin, margin))
        self.view.fitInView(self.view.sceneRect(),
                            Qt.AspectRatioMode.KeepAspectRatio)
        QApplication.processEvents()





    def scene_summary(self) -> dict:
        """A machine-readable description of the layout for an AI driver:
        the full serialized model plus item counts."""
        data = self.serialize()
        data["counts"] = {
            "walls": len(data["walls"]),
            "rooms": len(data["rooms"]),
            "furnishings": len(data["furnishings"]),
        }
        return data

    def run_macro(self, text: str) -> dict:
        """Execute a macro string against this window; returns a result dict
        {ok, steps, log, errors}.  See MacroRunner for the token grammar.

        TWO LANGUAGES, SIDE BY SIDE (Patrick's ruling, 0212-report.md sec3):
        a macro whose first non-blank line is `; fpmacro 2` is the v2 input
        language (docs/macro-spec/MACRO_SPEC.md) and runs on its own player;
        anything else is the language `MacroRunner` has always run, and
        reaches it exactly as before."""
        if is_v2_macro(text):
            return run_v2_macro(self, text)
        return MacroRunner(self).run(text)
