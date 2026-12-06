#!/usr/bin/env python3
"""
fp3dq.py -- the SAME viewer, on Qt Quick 3D instead of pyqtgraph.

    python fp3dq.py examples/symmetricP1.json
    python fp3dq.py examples/symmetricP1.json --no-ao --no-shadows
    python fp3dq.py --check          # just report whether the stack resolves

A spike, for comparing the two back ends.  It deliberately reuses `fp3d`'s
`build_model()` untouched: the point of the exercise is to find out whether the
geometry / presentation seam really holds when the renderer is replaced.

*** NOT YET RUN ANYWHERE.  Written without a PyQt6 install to test against. ***
Treat first-run failures as expected; `--check` reports what resolved.

What this buys over the pyqtgraph version
-----------------------------------------
Ambient occlusion, real-time shadow maps, physically-based materials, MSAA and
tone mapping are all properties of `SceneEnvironment` / `PrincipledMaterial` --
declarative settings rather than shaders we write.  That is the entire argument
for this path: the things fp3d.py cannot reach without hand-written GLSL are
configuration here.

What it costs
-------------
* Qt Quick 3D is QML.  The scene graph is declared in a .qml document, so the
  app grows a second language and a QML runtime alongside the widget tree.
* Geometry must be handed over as an interleaved vertex buffer through a
  QQuick3DGeometry subclass -- more ceremony than pyqtgraph's `vertexes=`/
  `faces=` numpy arrays, and non-indexed, so vertices are duplicated per face.
* Coordinates change hands: Qt Quick 3D is Y-up, so the model is rotated on the
  way in (see `_to_qt3d`).
* QQuickWidget composites through an offscreen texture.  It works from Qt 6.4,
  but a QQuickView in a window container is the more reliable embedding if it
  misbehaves -- hence `--container`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

# PyQt6.QtCore is base PyQt6 (a hard dependency of the app), NOT the OPTIONAL
# Qt Quick 3D stack the module-level comment on Plan3DQuickWidget guards -- so
# the walk bridge (0328, Phase 2), which needs only QtCore, lives at module
# scope where it can be unit-tested, while every QtQuick3D / QtQuickWidgets
# import stays inside Plan3DQuickWidget.
from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

try:                                  # imported as part of the package
    from .fp3d import build_model, load_catalog   # (same geometry core)
except ImportError:                   # ...or run as a loose script
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fp3d import build_model, load_catalog  # noqa: E402

# --------------------------------------------------------------------------
# QML scene.  A real document beside the module (packaged as package-data),
# not an inline string written to a temp file: the spike's one-file
# constraint is gone now that this is imported by the app, and a .qml on
# disk is what an editor, a linter and a stack trace can all see.
# --------------------------------------------------------------------------

QML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "scene.qml")


# --------------------------------------------------------------------------
# geometry hand-off
# --------------------------------------------------------------------------

def _to_qt3d(v):
    """z-up (ours) -> y-up (Qt Quick 3D).  (x, y, z) -> (x, z, -y)."""
    out = np.empty_like(v)
    out[:, 0] = v[:, 0]
    out[:, 1] = v[:, 2]
    out[:, 2] = -v[:, 1]
    return out


def plan_to_qml_pose(px, py, wz, rot_deg, ctr, pitch_deg=0.0):
    """A FIRST-PERSON camera pose, from the plan to Qt Quick 3D.

    A plan point is (x, y-DOWN) in inches; `build_model` carries it to the
    fp3d world frame (x, -y, z-up); the widget then recentres every vertex by
    `- ctr` (the model's world-frame bbox centre) and `_to_qt3d` rotates z-up
    -> y-up as (x, y, z) -> (x, z, -y). The camera eye must ride the SAME two
    steps or it will not sit in the room:

        eye_world = (px, -py, wz)
        recentred = eye_world - ctr
        eye_qml   = (recentred.x, recentred.z, -recentred.y)
                  = (px - ctr[0], wz - ctr[2], py + ctr[1])

    AIM. A plan aim `rot_deg` is 0 = +x, measured in the y-down plane (the same
    convention CameraItem.rotation() uses). A Qt Quick 3D PerspectiveCamera at
    eulerRotation.y = 0 looks down -Z; rotating -Z about +Y by yaw gives the
    forward (-sin yaw, 0, -cos yaw). Requiring that equal the plan aim mapped
    into QML, (cos rot, 0, sin rot), solves to yaw = -rot - 90 (deg). Checked:
    rot 0 (+x) -> yaw -90 -> forward (1,0,0); rot 90 (plan +y / south) ->
    yaw 180 -> forward (0,0,1). `pitch_deg` is eulerRotation.x (0 = level).

    Returns (eyeX, eyeY, eyeZ, yaw_deg, pitch_deg), all floats, QML y-up."""
    ex = float(px) - float(ctr[0])
    ey = float(wz) - float(ctr[2])
    ez = float(py) + float(ctr[1])
    yaw_q = -float(rot_deg) - 90.0
    return ex, ey, ez, yaw_q, float(pitch_deg)


# --------------------------------------------------------------------------
# light sources (0333 §3) -- pure, Qt-free, so they test without a display
# --------------------------------------------------------------------------

# 800 lm -> brightness 1.0 AT THE SOURCE. With Qt Quick 3D's default point-light
# attenuation (constant 1, quadratic 1, distance scaled by 0.0001), an 800 lm
# point delivers ~0.52 at 8 ft (96 in): 1 / (1 + 96**2 * 1e-4) = 1 / 1.9216.
# That sits just above the fill light (0.35) and well below the key (1.15) --
# a soft pool, not a flood. The factor is derived, not guessed (0333 §3.1);
# 0334 §1 carries the arithmetic and it is the one knob Patrick tunes by eye.
LUMENS_PER_BRIGHTNESS = 800.0


def _light_to_qml(light, ctr):
    """One `model.lights` entry -> the QML-frame fields a scene light needs.

    A light rides the SAME two steps the meshes do (this module's geometry
    hand-off): recentre by `- ctr`, then z-up -> y-up as (x, y, z) -> (x, z, -y)
    -- `_to_qt3d` on a single point. Brightness scales from lumens by
    `LUMENS_PER_BRIGHTNESS`. Returns
    (pos_xyz, (r, g, b), brightness, kind, cone_deg)."""
    wx, wy, wz = light["pos"]
    pos = (float(wx) - float(ctr[0]),
           float(wz) - float(ctr[2]),
           -(float(wy) - float(ctr[1])))
    r, g, b = light["colour"]
    brightness = float(light["lumens"]) / LUMENS_PER_BRIGHTNESS
    return (pos, (float(r), float(g), float(b)), brightness,
            str(light.get("kind", "point")), float(light.get("cone_deg", 180.0)))


# Qt Quick 3D renders at most ~15 lights at once; with the three directional
# lights (key + two fill) that leaves this many slots for the plan's own
# fixtures. A big house has far more (a 34-room plan ran ~46), so beyond the
# budget we keep the ones NEAREST THE CAMERA -- the room you are looking at is
# the one that lights -- and re-pick as the view moves (0425+). Under budget,
# every light is kept and nothing is dropped, so a small plan is unchanged.
LIGHT_BUDGET = 12


def select_nearest_lights(point_lights, spot_lights, eye, budget=LIGHT_BUDGET):
    """The <= `budget` LightEntry objects nearest `eye` (an (x, y, z) in the
    QML frame) across BOTH kinds, split back into (point, spot). At or under
    budget the full lists come back unchanged -- so the cap only bites a plan
    that overruns it, and the selection is a pure function of the positions
    (testable without a running scene)."""
    combined = ([(e, False) for e in point_lights]
                + [(e, True) for e in spot_lights])
    if len(combined) <= budget:
        return list(point_lights), list(spot_lights)
    ex, ey, ez = eye

    def _d2(entry):
        p = entry.position                       # QVector3D, already QML-frame
        dx, dy, dz = p.x() - ex, p.y() - ey, p.z() - ez
        return dx * dx + dy * dy + dz * dz

    combined.sort(key=lambda t: _d2(t[0]))
    chosen = combined[:budget]
    return ([e for e, spot in chosen if not spot],
            [e for e, spot in chosen if spot])


def _emissive_rgb(name):
    """The glow colour of a light's LENS mesh, or None for every other mesh.

    fp3d names the lens `furnishings:light_emit#rrggbb` (0333 §2); the hex rides
    in the name. A lens must read as LIT whatever the scene lighting does
    (0333 §3.4), so the viewer gives it an `emissiveFactor` of this colour and
    leaves every other mesh un-emissive."""
    part = name.split(":", 1)[-1]
    if not part.startswith("light_emit"):
        return None
    h = part.split("#", 1)[1] if "#" in part else "ffffff"
    try:
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (1.0, 1.0, 1.0)


def qml_pose_to_plan(ex, ez, yaw_q, ctr):
    """The INVERSE of `plan_to_qml_pose` (0328, 3D-camera Phase 2): a QML camera
    eye/aim read back to the plan the view EDITS.

    `plan_to_qml_pose` is a pure rigid remap -- `ex = px - ctr[0]`,
    `ez = py + ctr[1]`, `yaw = -rot - 90` -- so it inverts exactly:

        px  = ex + ctr[0]
        py  = ez - ctr[1]
        rot = (-yaw - 90) mod 360

    `ey` (the eye's QML height) and pitch are NOT read back: eye height is fixed
    (Phase 2 walks in the plan XY plane, C1) and pitch stays view-local (the plan
    camera owns no pitch). As ARITHMETIC this round-trips to the identity; THROUGH
    a `CameraItem` it is only within the grid snap step, because `itemChange`
    snaps `setPos` to the 1-inch grid. Returns `(px, py, rot_deg)`."""
    px = float(ex) + float(ctr[0])
    py = float(ez) - float(ctr[1])
    rot = (-float(yaw_q) - 90.0) % 360.0
    return px, py, rot


class WalkBridge(QObject):
    """0328 (3D-camera Phase 2, Option B): the QML walk input, handed to Python.

    The ruling adopted Option B -- Python integrates the key/mouse deltas and
    `fpCamera` stays bound to `pose`; moving in the plan XY plane keeps the eye
    at 65in BY CONSTRUCTION (C1). QML calls `step(forward, strafe, dyaw, dpitch)`
    each input tick and `capture()` / `release()` on the capture gesture.

    C2 -- THE WRITE-BACK LEAVES QML FIRST. `step` only ACCUMULATES the deltas and
    arms a single `QTimer.singleShot(0)`; the CameraItem is moved (and the
    view-local pitch applied to `pose`) in `_flush`, on the next event-loop turn,
    OUTSIDE the QML signal handler. A synchronous move there would re-emit
    `pose.changed` and re-evaluate the QML camera bindings from inside the QML
    call that triggered it -- the 0xC0000409 re-entrancy shape. The pending
    deltas coalesce a burst of ticks into one move.

    `forward`/`strafe` are plan inches, `dyaw`/`dpitch` degrees. Yaw writes back
    to the plan camera (heading); pitch is VIEW-LOCAL (the plan camera has no
    pitch field) and only touches `pose`. The callbacks are wired by the widget
    (`set_walk_callbacks` / `set_view_pitch`)."""

    capturedChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._walk_cb = None          # (forward, strafe, dyaw) -> move CameraItem
        self._capture_cb = None
        self._release_cb = None
        self._pitch_cb = None         # (pitch_deg) -> apply to pose (view-local)
        self._pitch = 0.0
        self._captured = False
        self._pending = None          # [forward, strafe, dyaw, dpitch]
        self._scheduled = False

    @pyqtProperty(bool, notify=capturedChanged)
    def captured(self):
        return self._captured

    @pyqtSlot(float, float, float, float)
    def step(self, forward, strafe, dyaw, dpitch):
        if self._pending is None:
            self._pending = [0.0, 0.0, 0.0, 0.0]
        self._pending[0] += float(forward)
        self._pending[1] += float(strafe)
        self._pending[2] += float(dyaw)
        self._pending[3] += float(dpitch)
        if not self._scheduled:
            self._scheduled = True
            QTimer.singleShot(0, self._flush)

    def _flush(self):
        self._scheduled = False
        pend, self._pending = self._pending, None
        if pend is None:
            return
        forward, strafe, dyaw, dpitch = pend
        if dpitch and self._pitch_cb is not None:
            self._pitch = max(-89.0, min(89.0, self._pitch + dpitch))
            try:
                self._pitch_cb(self._pitch)
            except RuntimeError:
                self._pitch_cb = None
        if (forward or strafe or dyaw) and self._walk_cb is not None:
            try:
                self._walk_cb(forward, strafe, dyaw)
            except RuntimeError:
                self._walk_cb = None

    @pyqtSlot()
    def capture(self):
        if not self._captured:
            self._captured = True
            self.capturedChanged.emit()
        if self._capture_cb is not None:
            self._capture_cb()

    @pyqtSlot()
    def release(self):
        was = self._captured
        if was:
            self._captured = False
            self.capturedChanged.emit()
        self._pending = None          # drop the half-tick of a pending step
        if was and self._release_cb is not None:
            self._release_cb()


def _interleaved(verts, faces, rgba):
    """Non-indexed float32 buffer: pos(3) + normal(3) + colour(4), 40B stride.

    Qt Quick 3D lights the scene itself, so the colour written here is the
    material's BASE colour, not the pre-lit colour fp3d bakes.  That difference
    is the comparison in one line.
    """
    tri = verts[faces]                                   # (M, 3, 3)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    n = n / ln
    pos = _to_qt3d(tri.reshape(-1, 3)).astype(np.float32)
    nrm = _to_qt3d(np.repeat(n, 3, axis=0)).astype(np.float32)
    col = np.tile(np.asarray(rgba, dtype=np.float32), (len(pos), 1))
    buf = np.hstack([pos, nrm, col]).astype(np.float32)
    return buf, pos.min(axis=0), pos.max(axis=0)


def _make_geometry(QQuick3DGeometry, QByteArray, QVector3D, verts, faces, rgba):
    buf, lo, hi = _interleaved(verts, faces, rgba)
    A = QQuick3DGeometry.Attribute
    g = QQuick3DGeometry()
    g.setStride(40)
    g.setVertexData(QByteArray(buf.tobytes()))
    g.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
    g.addAttribute(A.Semantic.PositionSemantic, 0, A.ComponentType.F32Type)
    g.addAttribute(A.Semantic.NormalSemantic, 12, A.ComponentType.F32Type)
    g.addAttribute(A.Semantic.ColorSemantic, 24, A.ComponentType.F32Type)
    g.setBounds(QVector3D(*map(float, lo)), QVector3D(*map(float, hi)))
    g.update()
    return g


# Wall and floor surfaces are typed by the DOCUMENT, not by the catalog, so
# these two are viewer defaults and are NOT duplication of anything: no other
# file states them.  Driving them from the document's own finish strings is
# VIEWER_NOTES.md section 5 item 3, deliberately reserved until finishes
# actually vary.  They are not folded into assets/furnishings/materials.json
# because a wall surface is not a furnishing, and filing it under one would be
# a worse error than the duplication it would remove.
WALL_PBR = (0.92, 0.0)                      # roughness, metalness
FLOOR_PBR = (0.72, 0.0)
FURN_PBR_DEFAULT = (0.85, 0.0)


def _pbr(name, materials=None):
    """(roughness, metalness) for a mesh, from the CATALOG where it owns it.

    fp3d names each furnishing mesh `furnishings:<material>`, and the material
    is a catalog name whose properties live once in materials.json.  This
    function used to restate them by sniffing the mesh name for 'metal',
    'glass', 'porcelain', 'vehicle' -- a second definition of catalog data,
    and one that could not be corrected without editing the viewer."""
    if name.startswith("walls"):
        return WALL_PBR
    if name.startswith("floors"):
        return FLOOR_PBR
    # The finish name may carry a colour: `sheen_gloss#f2f2ee`, `light_emit#...`
    # (0329 §4.1 / 0333 §3.5). The colour rides in the name; the MATERIAL
    # (roughness/metalness) is the part BEFORE the `#`. Strip it, or every such
    # finish misses the catalog and gets the default sheen -- the laundry now
    # uses a sheen by default, so every washer was getting it.
    mat = (materials or {}).get(name.split(":", 1)[-1].split("#", 1)[0])
    if isinstance(mat, dict):
        return (float(mat.get("roughness", FURN_PBR_DEFAULT[0])),
                float(mat.get("metalness", FURN_PBR_DEFAULT[1])))
    return FURN_PBR_DEFAULT


# --------------------------------------------------------------------------
# check / build
# --------------------------------------------------------------------------

def check():
    """Report whether the stack resolves, without opening a window."""
    ok = True
    try:
        import PyQt6.QtQuick3D as q3d
        print(f"  PyQt6.QtQuick3D          OK  ({q3d.__name__})")
        for n in ("QQuick3D", "QQuick3DGeometry"):
            print(f"    {n:22} {'OK' if hasattr(q3d, n) else 'MISSING'}")
            ok &= hasattr(q3d, n)
    except Exception as e:
        print(f"  PyQt6.QtQuick3D          MISSING -- {e}")
        ok = False
    try:
        from PyQt6.QtQuickWidgets import QQuickWidget  # noqa: F401
        print("  PyQt6.QtQuickWidgets     OK")
    except Exception as e:
        print(f"  PyQt6.QtQuickWidgets     MISSING -- {e}")
        ok = False
    try:
        from PyQt6.QtCore import QLibraryInfo, QLibraryInfo as LI
        qml = QLibraryInfo.path(LI.LibraryPath.QmlImportsPath)
        print(f"  QML imports path         {qml}")
        for mod in ("QtQuick3D", os.path.join("QtQuick3D", "Helpers")):
            p = os.path.join(qml, mod)
            print(f"    {mod:22} {'OK' if os.path.isdir(p) else 'MISSING'}")
            ok &= os.path.isdir(p)
    except Exception as e:
        print(f"  QML imports path         unknown -- {e}")
        ok = False
    print("\n  " + ("stack looks complete" if ok else
                    "incomplete -- pip install PyQt6 (full wheel includes "
                    "QtQuick3D); a minimal/stripped Qt may omit the QML "
                    "plugins even when the Python module imports"))
    return 0 if ok else 1


def model_status(model):
    """The one-line summary both entry points print / show."""
    s = model.stats
    return (f" {s['rooms']} rooms · {s['walls']} walls · "
            f"{s['openings']} openings · {s['triangles']:,} triangles"
            + (f" · !{len(model.notes)}" if model.notes else ""))


class OrbitBridge(QObject):
    """0411: QML pushes the live orbit yaw here (the `origin` node's
    `eulerRotation.y`) on every change, so the app can recompute which exterior
    walls face the camera. `on_yaw` is an optional Python callback; with none
    (the CLI, a shot, the camera view) the bridge is inert -- the scene behaves
    exactly as before."""

    def __init__(self, on_yaw=None):
        super().__init__()
        self._on_yaw = on_yaw

    @pyqtSlot(float)
    def yaw_changed(self, y):
        if self._on_yaw is None:
            return
        try:
            self._on_yaw(float(y))
        except Exception:                       # noqa: BLE001 -- never raise into QML
            pass


class LightBudget(QObject):
    """0425+: QML reports the active camera's world position here (quantised, so
    only a MEANINGFUL move fires) and the app re-picks the light fixtures
    nearest it -- the room you look at lights, within Qt Quick 3D's ~15-light
    cap. `on_eye` is an optional callback; with none (a plan under budget, the
    CLI, a shot) the bridge is inert and every light stays, exactly as before."""

    def __init__(self, on_eye=None):
        super().__init__()
        self._on_eye = on_eye

    @pyqtSlot(float, float, float)
    def eye(self, x, y, z):
        if self._on_eye is None:
            return
        try:
            self._on_eye((float(x), float(y), float(z)))
        except Exception:                       # noqa: BLE001 -- never raise into QML
            pass


class RoomLightToggle(QObject):
    """0426+: a RIGHT-CLICK in the 3D view picks a point on the plan; QML passes
    its world position here and the app flips the lights of the room that holds
    it. This bridge only inverts the recentre+remap back to a plan point (the
    exact inverse of `_light_to_qml`/`plan_to_qml_pose`: `px = qx + ctr[0]`,
    `py = qz - ctr[1]`) and hands (px, py) to `on_toggle`. `on_toggle` is an
    optional callback; with none (the CLI, a shot, a view the app did not wire)
    the bridge is inert."""

    def __init__(self, ctr, on_toggle=None):
        super().__init__()
        self._cx = float(ctr[0])
        self._cy = float(ctr[1])
        self._on_toggle = on_toggle

    @pyqtSlot(float, float, float)
    def toggle_at(self, qx, qy, qz):
        if self._on_toggle is None:
            return
        try:
            self._on_toggle(float(qx) + self._cx, float(qz) - self._cy)
        except Exception:                       # noqa: BLE001 -- never raise into QML
            pass


#: the key light's default aim and brightness -- a SW afternoon sun. A view with
#: no sun study drives nothing and the scene looks exactly as it always has.
KEY_LIGHT_DEFAULT = (-42.0, -35.0, 1.15)

#: the sky's default (phase 3b): a white background, full fill, no stars, the
#: moon hidden, a white key light. A view with no study looks EXACTLY as it did
#: before 3b -- every night effect multiplies out to the old scene.
#: (sky_color, key_color, fill, star, moon_visible, m_pitch, m_yaw, m_frac, m_limb)
SKY_DEFAULT = ("#ffffff", "#ffffff", 1.0, 0.0, False, 0.0, 0.0, 0.0, 0.0,
               (1.0, 0.0, 0.0, 0.0), 0.0, 0.0, False, "#ffffff", False)

#: the environment feature toggles (env phase): which of the ground, the night
#: stars/Milky Way, the clouds, the sun orb, the moon disc and the moon glitter
#: are shown. All on by default. The 3D views expose a checkbox per flag, pushed
#: live through `set_env`; a feature is off only where its own state would show
#: it AND its toggle is on.
#: (ground, stars, clouds, sun, moon, glitter)
ENV_DEFAULT = (True, True, True, True, True, True)


def Plan3DQuickWidget(model, ao=True, shadows=True, container=False,
                      parent=None, yaw=0.0, pitch=0.0, zoom=1.0, fov=60.0,
                      first_person=False, cam_pose=None, on_yaw=None, sun=None,
                      sky=None, stars=None, env=None, on_toggle_room=None):
    """The Qt Quick 3D scene for `model`, as a plain QWidget.

    Extracted from `main()` so the app can embed the same view it ships as a
    command-line tool -- one renderer, one QML document, no second
    implementation to drift.

    **Every Qt Quick 3D import is INSIDE this function, deliberately.** The
    stack is an optional dependency (`pip install -r requirements-viewer.txt`),
    so importing this module must stay free of it: `build_model`, `--dump`
    and `--obj` all run with none of it installed, and the editor must launch
    without it. A missing piece therefore raises `ImportError` from HERE,
    where a caller can catch it and say so, rather than at import time where
    it would take the whole app down.

    Raises `ImportError` if Qt Quick 3D is unavailable, and `RuntimeError` if
    the QML document fails to load (the caller reports either)."""
    from PyQt6.QtCore import QByteArray, QUrl
    from PyQt6.QtGui import QColor, QQuaternion, QVector3D
    from PyQt6.QtQuick3D import QQuick3DGeometry
    from PyQt6.QtWidgets import QVBoxLayout, QWidget

    if model.bbox is not None:
        lo, hi = model.bbox
        ctr = (lo + hi) / 2.0
        span = float(max(hi - lo)) or 100.0
    else:
        ctr, span = np.zeros(3), 100.0

    class MeshEntry(QObject):
        """One mesh, as QML sees it."""

        def __init__(self, geom, color, alpha, rough, metal, emissive=None):
            super().__init__()
            self._g, self._c = geom, color
            self._a, self._r, self._m = alpha, rough, metal
            self._e = QVector3D(*emissive) if emissive else QVector3D(0.0, 0.0, 0.0)

        @pyqtProperty(QQuick3DGeometry, constant=True)
        def geom(self):
            return self._g

        @pyqtProperty(QColor, constant=True)
        def color(self):
            return self._c

        @pyqtProperty(float, constant=True)
        def alpha(self):
            return self._a

        @pyqtProperty(float, constant=True)
        def roughness(self):
            return self._r

        @pyqtProperty(float, constant=True)
        def metalness(self):
            return self._m

        @pyqtProperty(QVector3D, constant=True)
        def emissive(self):
            # (0,0,0) for an ordinary mesh (no emission); the lens colour for a
            # light's `light_emit` mesh, so it reads as lit (0333 §3.4).
            return self._e

    class LightEntry(QObject):
        """One scene light, as QML sees it -- already recentred and remapped to
        the y-up frame (`_light_to_qml`), brightness scaled from lumens. A point
        light is omnidirectional; a spot aims straight down and carries a cone
        (0333 §3)."""

        def __init__(self, pos, color, brightness, cone_deg):
            super().__init__()
            self._p = QVector3D(*pos)
            self._c = color
            self._b = float(brightness)
            self._cone = float(cone_deg)

        @pyqtProperty(QVector3D, constant=True)
        def position(self):
            return self._p

        @pyqtProperty(QColor, constant=True)
        def color(self):
            return self._c

        @pyqtProperty(float, constant=True)
        def brightness(self):
            return self._b

        @pyqtProperty(float, constant=True)
        def coneDeg(self):
            return self._cone

    class StarEntry(QObject):
        """One catalog star on the sky dome (phase 3b), already placed in the
        y-up QML frame (`sky.star_scene`). `size`/`bright` come from the star's
        magnitude -- brighter stars are bigger and whiter."""

        def __init__(self, x, y, z, size, bright):
            super().__init__()
            self._p = QVector3D(float(x), float(y), float(z))
            self._s = float(size)
            self._b = float(bright)

        @pyqtProperty(QVector3D, constant=True)
        def position(self):
            return self._p

        @pyqtProperty(float, constant=True)
        def size(self):
            return self._s

        @pyqtProperty(float, constant=True)
        def bright(self):
            return self._b

    class Cfg(QObject):
        """Scalars QML reads at load."""

        def __init__(self, distance, ao, shadows, status, yaw=0.0, pitch=0.0, zoom=1.0,
                     fov=60.0, first_person=False, ground_y=-8.0):
            super().__init__()
            self._d, self._ao = distance, ao
            self._s, self._t = shadows, status
            self._yaw, self._pitch, self._zoom = float(yaw), float(pitch), float(zoom)
            self._fov = float(fov)
            self._fp = bool(first_person)
            self._gy = float(ground_y)

        @pyqtProperty(float, constant=True)
        def groundY(self):
            """env: the QML y the ground plane sits at -- 8in below the plan's
            first-level floor (plan elevation 0, which centring puts at -ctr[2]),
            so the floor stands 8in proud of the terrain."""
            return self._gy

        @pyqtProperty(float, constant=True)
        def distance(self):
            return self._d

        # the viewpoint (0252-report.md): the orbit node's two angles and a
        # zoom factor, 0 / 0 / 1 for the home view
        @pyqtProperty(float, constant=True)
        def yaw(self):
            return self._yaw

        @pyqtProperty(float, constant=True)
        def pitch(self):
            return self._pitch

        @pyqtProperty(float, constant=True)
        def zoom(self):
            return self._zoom

        @pyqtProperty(float, constant=True)
        def fov(self):
            # the camera's vertical field of view: 60 (Qt's default, the
            # interactive view) or a shot's own -- a long lens, 25-30,
            # with the camera farther back, for a less distorted picture
            return self._fov

        @pyqtProperty(bool, constant=True)
        def ao(self):
            return self._ao

        @pyqtProperty(bool, constant=True)
        def shadows(self):
            return self._s

        @pyqtProperty(str, constant=True)
        def status(self):
            return self._t

        @pyqtProperty(bool, constant=True)
        def firstPerson(self):
            # the mode is fixed when the window opens: a first-person view
            # bound to a plan camera, or the orbit view. The POSE moves live
            # (see Pose); the MODE does not.
            return self._fp

        @pyqtProperty(bool, constant=True)
        def walk(self):
            # 0328 (Phase 2): this first-person view can be WALKED -- captured
            # for WASD + mouse-look, each step written back to the plan camera.
            # Tied to first-person mode; the orbit view never walks. The LIVE
            # capture state is `walkBridge.captured`, which the QML binds to.
            return self._fp

    class Pose(QObject):
        """The first-person camera pose in QML coordinates, pushed LIVE as the
        plan camera moves -- unlike Cfg's load-once scalars, every field has a
        NOTIFY so scene.qml re-renders on a set with no mesh rebuild. The
        first-person camera binds its position/eulerRotation to these."""

        changed = pyqtSignal()

        def __init__(self, ex=0.0, ey=0.0, ez=0.0, yaw=0.0, pitch=0.0):
            super().__init__()
            self._ex, self._ey, self._ez = float(ex), float(ey), float(ez)
            self._yaw, self._pitch = float(yaw), float(pitch)

        def _set(self, ex, ey, ez, yaw, pitch):
            self._ex, self._ey, self._ez = float(ex), float(ey), float(ez)
            self._yaw, self._pitch = float(yaw), float(pitch)
            self.changed.emit()

        @pyqtProperty(float, notify=changed)
        def eyeX(self):
            return self._ex

        @pyqtProperty(float, notify=changed)
        def eyeY(self):
            return self._ey

        @pyqtProperty(float, notify=changed)
        def eyeZ(self):
            return self._ez

        @pyqtProperty(float, notify=changed)
        def yaw(self):
            return self._yaw

        @pyqtProperty(float, notify=changed)
        def pitch(self):
            return self._pitch

    class Sun(QObject):
        """The key light's aim and brightness, pushed LIVE (phase 3a) as the sun
        study's time of day moves -- like Pose, every field has a NOTIFY so the
        key `DirectionalLight` re-aims with no mesh rebuild. `pitch`/`yaw` are its
        `eulerRotation.x`/`.y` (from `sun.key_light_euler`); `brightness` drops
        to ~0 when the sun is below the horizon (night)."""

        changed = pyqtSignal()

        def __init__(self, pitch, yaw, brightness):
            super().__init__()
            self._p, self._y, self._b = float(pitch), float(yaw), float(brightness)

        def set_sun(self, pitch, yaw, brightness):
            self._p, self._y, self._b = float(pitch), float(yaw), float(brightness)
            self.changed.emit()

        @pyqtProperty(float, notify=changed)
        def pitch(self):
            return self._p

        @pyqtProperty(float, notify=changed)
        def yaw(self):
            return self._y

        @pyqtProperty(float, notify=changed)
        def brightness(self):
            return self._b

    class Sky(QObject):
        """The NIGHT state (phase 3b), pushed live beside the key light (`Sun`):
        the background colour, the fill level, how bright the stars are, and the
        moon disc's visibility/aim/phase. Every field has a NOTIFY, so the sky
        darkens, the stars fade in and the moon re-aims with no mesh rebuild as
        the time slider moves. The defaults (`SKY_DEFAULT`) reproduce the old
        daytime scene exactly."""

        changed = pyqtSignal()

        def __init__(self, sky_color, key_color, fill, star, moon_visible,
                     moon_pitch, moon_yaw, moon_fraction, moon_limb,
                     dome_quat=(1.0, 0.0, 0.0, 0.0),
                     sun_pitch=0.0, sun_yaw=0.0, sun_visible=False,
                     sun_disc_color="#ffffff", snow=False):
            super().__init__()
            self._apply(sky_color, key_color, fill, star, moon_visible,
                        moon_pitch, moon_yaw, moon_fraction, moon_limb,
                        dome_quat, sun_pitch, sun_yaw, sun_visible,
                        sun_disc_color, snow)

        def _apply(self, sky_color, key_color, fill, star, moon_visible,
                   moon_pitch, moon_yaw, moon_fraction, moon_limb, dome_quat,
                   sun_pitch, sun_yaw, sun_visible, sun_disc_color, snow):
            self._sky = QColor(sky_color)
            self._key = QColor(key_color)
            self._fill = float(fill)
            self._star = float(star)
            self._mv = bool(moon_visible)
            self._mp, self._my = float(moon_pitch), float(moon_yaw)
            self._mf, self._ml = float(moon_fraction), float(moon_limb)
            self._dq = QQuaternion(*(float(c) for c in dome_quat))
            self._sp, self._sy = float(sun_pitch), float(sun_yaw)
            self._sv = bool(sun_visible)
            self._sc = QColor(sun_disc_color)
            self._snow = bool(snow)

        def set_sky(self, sky_color, key_color, fill, star, moon_visible,
                    moon_pitch, moon_yaw, moon_fraction, moon_limb,
                    dome_quat=(1.0, 0.0, 0.0, 0.0),
                    sun_pitch=0.0, sun_yaw=0.0, sun_visible=False,
                    sun_disc_color="#ffffff", snow=False):
            self._apply(sky_color, key_color, fill, star, moon_visible,
                        moon_pitch, moon_yaw, moon_fraction, moon_limb,
                        dome_quat, sun_pitch, sun_yaw, sun_visible,
                        sun_disc_color, snow)
            self.changed.emit()

        @pyqtProperty(QColor, notify=changed)
        def skyColor(self):
            return self._sky

        @pyqtProperty(QColor, notify=changed)
        def keyColor(self):
            return self._key

        @pyqtProperty(float, notify=changed)
        def fillBrightness(self):
            return self._fill

        @pyqtProperty(float, notify=changed)
        def starBrightness(self):
            return self._star

        @pyqtProperty(bool, notify=changed)
        def moonVisible(self):
            return self._mv

        @pyqtProperty(float, notify=changed)
        def moonPitch(self):
            return self._mp

        @pyqtProperty(float, notify=changed)
        def moonYaw(self):
            return self._my

        @pyqtProperty(float, notify=changed)
        def moonFraction(self):
            return self._mf

        @pyqtProperty(float, notify=changed)
        def moonLimb(self):
            return self._ml

        @pyqtProperty(QQuaternion, notify=changed)
        def domeQuat(self):
            return self._dq

        @pyqtProperty(QVector3D, notify=changed)
        def domeEuler(self):
            # the skybox light probe is oriented by EULER angles, not a
            # quaternion; derive them from the dome orientation.
            return self._dq.conjugated().toEulerAngles()

        @pyqtProperty(float, notify=changed)
        def sunPitch(self):
            return self._sp

        @pyqtProperty(float, notify=changed)
        def sunYaw(self):
            return self._sy

        @pyqtProperty(bool, notify=changed)
        def sunVisible(self):
            return self._sv

        @pyqtProperty(QColor, notify=changed)
        def sunColor(self):
            return self._sc

        @pyqtProperty(bool, notify=changed)
        def snow(self):
            return self._snow

    class Env(QObject):
        """Live on/off switches for the environment features (env phase). One
        bool per feature, each with a NOTIFY, so a checkbox in any 3D view hides
        or shows the ground, the night stars, the clouds, the sun orb, the moon
        disc or the moon glitter with no mesh rebuild. scene.qml ANDs each flag
        with the feature's own state (e.g. the sun orb shows only when it is up
        AND `showSun`). `ENV_DEFAULT` is all-on -- the old scene exactly."""

        changed = pyqtSignal()

        def __init__(self, ground=True, stars=True, clouds=True, sun=True,
                     moon=True, glitter=True):
            super().__init__()
            self._apply(ground, stars, clouds, sun, moon, glitter)

        def _apply(self, ground, stars, clouds, sun, moon, glitter):
            self._ground = bool(ground)
            self._stars = bool(stars)
            self._clouds = bool(clouds)
            self._sun = bool(sun)
            self._moon = bool(moon)
            self._glitter = bool(glitter)

        def set_env(self, ground=True, stars=True, clouds=True, sun=True,
                    moon=True, glitter=True):
            self._apply(ground, stars, clouds, sun, moon, glitter)
            self.changed.emit()

        @pyqtProperty(bool, notify=changed)
        def showGround(self):
            return self._ground

        @pyqtProperty(bool, notify=changed)
        def showStars(self):
            return self._stars

        @pyqtProperty(bool, notify=changed)
        def showClouds(self):
            return self._clouds

        @pyqtProperty(bool, notify=changed)
        def showSun(self):
            return self._sun

        @pyqtProperty(bool, notify=changed)
        def showMoon(self):
            return self._moon

        @pyqtProperty(bool, notify=changed)
        def showGlitter(self):
            return self._glitter

    # The catalog's materials, read the same way build_model reads them --
    # data files, no floorplanner import.
    _materials = load_catalog()[1]

    def _build_scene(model):
        """The MeshEntry list and the split light lists for one model, centred
        on the ORIGINAL `ctr` so a reload keeps the same framing. 0411: factored
        out so `reload(model)` can rebuild the geometry in place -- new meshes
        into the SAME widget, leaving the camera (the `origin` node) untouched,
        which the dollhouse floor-switch widget swap cannot do."""
        ents = []
        for m in model.meshes:
            if not len(m.faces):
                continue
            rough, metal = _pbr(m.name, _materials)
            rgba = (m.color[0], m.color[1], m.color[2], 1.0)
            g = _make_geometry(QQuick3DGeometry, QByteArray, QVector3D,
                               m.verts - ctr, m.faces, rgba)
            col = QColor.fromRgbF(*m.color[:3])
            alpha = m.color[3] if len(m.color) > 3 else 1.0
            ents.append(MeshEntry(g, col, float(alpha), rough, metal,
                                  _emissive_rgb(m.name)))
        # The plan's own light sources (0333 §3), split by kind so scene.qml
        # builds the right node for each with a plain Repeater3D. Empty lists
        # leave the scene the three directional lights, exactly as before.
        pls, sls = [], []
        for lt in getattr(model, "lights", []):
            pos, rgb, brightness, kind, cone = _light_to_qml(lt, ctr)
            (sls if kind == "spot" else pls).append(
                LightEntry(pos, QColor.fromRgbF(*rgb), brightness, cone))
        return ents, pls, sls

    entries, point_lights, spot_lights = _build_scene(model)

    pose = Pose(*plan_to_qml_pose(*cam_pose, ctr)) if cam_pose is not None else Pose()
    walk_bridge = WalkBridge()
    orbit_bridge = OrbitBridge(on_yaw)

    # 0425+: when a plan overruns Qt Quick 3D's ~15-light cap, keep only the
    # fixtures nearest the camera, re-picked live as the view moves (QML reports
    # the eye through `light_budget`). `_lb` is the mutable state that callback
    # drives; `surface` is filled in once the view exists. A plan UNDER budget
    # never sets `on_eye`, so the bridge stays inert and nothing is dropped.
    _lb = {"surface": None, "point": point_lights, "spot": spot_lights,
           "eye": None, "last": None}

    def _apply_light_eye(eye):
        surf = _lb["surface"]
        if surf is None:
            return
        _lb["eye"] = eye
        npl, nsl = select_nearest_lights(_lb["point"], _lb["spot"], eye)
        mark = (tuple(id(e) for e in npl), tuple(id(e) for e in nsl))
        if mark == _lb["last"]:
            return                               # same set -- no re-push, no churn
        _lb["last"] = mark
        rc = surf.rootContext()
        rc.setContextProperty("planPointLights", npl)
        rc.setContextProperty("planSpotLights", nsl)
        w._keep_lit = (npl, nsl)                 # hold the chosen subset alive

    _over_budget = len(point_lights) + len(spot_lights) > LIGHT_BUDGET
    light_budget = LightBudget(_apply_light_eye if _over_budget else None)

    # 0426+: a right-click in the 3D view toggles the clicked room's lights.
    # The bridge inverts the mesh remap to a plan point; the app owns the room
    # lookup + the furnishing toggle (passed as `on_toggle_room`).
    room_toggle = RoomLightToggle(ctr, on_toggle_room)

    # the plan's first-level floor (elevation 0, world z 0) sits at QML y
    # -ctr[2] after centring; the ground goes 8in below it.
    cfg = Cfg(span * 1.25, ao, shadows, model_status(model), yaw, pitch, zoom, fov,
              first_person=first_person, ground_y=float(-ctr[2]) - 8.0)
    sun_bridge = Sun(*(sun if sun is not None else KEY_LIGHT_DEFAULT))
    sky_bridge = Sky(*(sky if sky is not None else SKY_DEFAULT))
    env_bridge = Env(*(env if env is not None else ENV_DEFAULT))
    star_entries = [StarEntry(*s) for s in (stars or [])]
    url = QUrl.fromLocalFile(QML_PATH)

    if container:
        from PyQt6.QtQuick import QQuickView
        view = QQuickView()
        view.rootContext().setContextProperty("planMeshes", entries)
        view.rootContext().setContextProperty("planPointLights", point_lights)
        view.rootContext().setContextProperty("planSpotLights", spot_lights)
        view.rootContext().setContextProperty("cfg", cfg)
        view.rootContext().setContextProperty("pose", pose)
        view.rootContext().setContextProperty("sun", sun_bridge)
        view.rootContext().setContextProperty("sky", sky_bridge)
        view.rootContext().setContextProperty("env", env_bridge)
        view.rootContext().setContextProperty("skyStars", star_entries)
        view.rootContext().setContextProperty("walkBridge", walk_bridge)
        view.rootContext().setContextProperty("orbitBridge", orbit_bridge)
        view.rootContext().setContextProperty("lightBudget", light_budget)
        view.rootContext().setContextProperty("roomLights", room_toggle)
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        _lb["surface"] = view
        view.setSource(url)
        holder = QWidget.createWindowContainer(view, parent)
        w = QWidget(parent)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        surface = view
    else:
        from PyQt6.QtQuickWidgets import QQuickWidget
        w = QQuickWidget(parent)
        w.rootContext().setContextProperty("planMeshes", entries)
        w.rootContext().setContextProperty("planPointLights", point_lights)
        w.rootContext().setContextProperty("planSpotLights", spot_lights)
        w.rootContext().setContextProperty("cfg", cfg)
        w.rootContext().setContextProperty("pose", pose)
        w.rootContext().setContextProperty("sun", sun_bridge)
        w.rootContext().setContextProperty("sky", sky_bridge)
        w.rootContext().setContextProperty("env", env_bridge)
        w.rootContext().setContextProperty("skyStars", star_entries)
        w.rootContext().setContextProperty("walkBridge", walk_bridge)
        w.rootContext().setContextProperty("orbitBridge", orbit_bridge)
        w.rootContext().setContextProperty("lightBudget", light_budget)
        w.rootContext().setContextProperty("roomLights", room_toggle)
        _lb["surface"] = w
        w.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        w.setSource(url)
        surface = w

    errs = surface.errors() if hasattr(surface, "errors") else []
    if errs:
        raise RuntimeError("; ".join(e.toString() for e in errs))

    # KEEP THE PYTHON SIDE ALIVE. QML holds no Python reference to any of
    # this: the geometry, the mesh entries and the config object are reachable
    # only from here, so without this attribute they are collected out from
    # under a live scene and the view goes black (or takes the process with
    # it). The widget owns them for exactly as long as it exists.
    w._keep = (entries, point_lights, spot_lights, cfg, pose, walk_bridge,
               orbit_bridge, sun_bridge, sky_bridge, env_bridge, star_entries,
               light_budget, room_toggle)
    w._pose = pose
    w.walk_bridge = walk_bridge
    w.sun_bridge = sun_bridge
    w.sky_bridge = sky_bridge
    w.env_bridge = env_bridge
    w._star_entries = star_entries
    w._star_gens = []                       # hold a few generations past teardown
    w._surface = surface                    # what a shot grabs (QQuickWidget or QQuickView)

    def set_sun(pitch, yaw, brightness):
        """Push a new key-light aim + brightness into the live scene (phase 3a)
        -- three property writes, no mesh rebuild. Safe (no-op) after teardown."""
        try:
            sun_bridge.set_sun(pitch, yaw, brightness)
        except RuntimeError:
            pass

    w.set_sun = set_sun

    def set_sky(*args):
        """Push the day/night sky state into the live scene (3b/3c/env) --
        background, fill, stars, the moon disc, the dome orientation and the sun
        orb, all property writes, no mesh rebuild. Safe (no-op) after teardown.

        FORWARDS `*args` so a NEW sky field never breaks this with a TypeError:
        `mainwindow._sky_tuple` grows over time, and a fixed param list here once
        raised a TypeError inside the live-update slot that PyQt turned into a
        HARD ABORT (exit 0xC0000409 -- not a GPU crash, D-0419). The `Sky` bridge
        (defaulted params) still validates the count; its regression test pushes
        the full tuple through the REAL widget."""
        try:
            sky_bridge.set_sky(*args)
        except RuntimeError:
            pass

    w.set_sky = set_sky

    def set_env(*args):
        """Push the environment feature toggles into the live scene (env phase)
        -- one bool per feature, property writes, no mesh rebuild. Safe (no-op)
        after teardown. Forwards `*args` like `set_sky`, so adding a feature
        never raises the arity TypeError-in-a-slot that aborts the process."""
        try:
            env_bridge.set_env(*args)
        except RuntimeError:
            pass

    w.set_env = set_env

    def set_stars(star_list):
        """Replace the star dome (phase 3b): the sky rotates with the clock, so
        each time change re-places the dots. A Repeater3D rebuild of a few dozen
        points; a few old generations are held alive so the render thread is
        done with them before Python drops them (the freed-node hazard)."""
        try:
            ne = [StarEntry(*s) for s in (star_list or [])]
            surface.rootContext().setContextProperty("skyStars", ne)
            w._star_gens.append(w._star_entries)
            del w._star_gens[:-3]
            w._star_entries = ne
        except RuntimeError:
            pass

    w.set_stars = set_stars

    def reload(new_model):
        """0411: rebuild the MESHES in place from `new_model`, into the same
        widget -- the `planMeshes` / light context properties are reset and the
        Repeater3D rebinds, while the camera (`origin`) is left exactly where
        the user orbited it. Framing (`ctr`/`span`/`cfg`) is unchanged, so this
        is for a SAME-FOOTPRINT re-mesh (the near-wall cut as the view turns, a
        refresh after an edit) -- a different floor still wants a fresh widget.

        A few recent generations of the OLD geometry are held alive
        (`_keep_old`, bounded) so the render thread is done with the old meshes
        before Python drops them -- the freed-geometry hazard the floor-switch
        teardown also guards against, here across back-to-back live re-cuts."""
        ne, npl, nsl = _build_scene(new_model)
        # the re-mesh gives the FULL light lists again; keep the budget by
        # re-picking against the last camera eye before pushing (0425+), else a
        # near-wall-cut re-cut on orbit would flood the ~15-light cap once more.
        _lb["point"], _lb["spot"], _lb["last"] = npl, nsl, None
        lit_p, lit_s = (select_nearest_lights(npl, nsl, _lb["eye"])
                        if _lb["eye"] is not None else (npl, nsl))
        rc = surface.rootContext()
        rc.setContextProperty("planMeshes", ne)
        rc.setContextProperty("planPointLights", lit_p)
        rc.setContextProperty("planSpotLights", lit_s)
        w._keep_lit = (lit_p, lit_s)
        w._keep_old.append(w._keep)
        del w._keep_old[:-3]                 # keep the last 3 generations
        w._keep = (ne, npl, nsl, cfg, pose, walk_bridge, orbit_bridge,
                   sun_bridge, sky_bridge, w._star_entries, light_budget,
                   room_toggle)

    w._keep_old = []
    w.reload = reload

    def relight(new_lights):
        """0430: update ONLY the plan's light sources, in place. A right-click
        light toggle changes WHICH fixtures emit -- nothing geometric -- so this
        rebuilds just the point/spot `LightEntry` lists from a fresh
        `model.lights` and re-pushes them (through the nearest-camera budget),
        touching NOT ONE mesh: no roof clip, no re-upload of the 91k-triangle
        shell. The caller builds `new_lights` with the mesh passes off, so even
        that build skips the roof composition. The lens MATERIAL of a toggled
        fixture is baked into the (unchanged) furnishing mesh, so its glow
        updates only on the next full rebuild -- the light itself is instant."""
        try:
            rc = surface.rootContext()
        except RuntimeError:
            return
        npl, nsl = [], []
        for lt in new_lights or []:
            pos, rgb, brightness, kind, cone = _light_to_qml(lt, ctr)
            (nsl if kind == "spot" else npl).append(
                LightEntry(pos, QColor.fromRgbF(*rgb), brightness, cone))
        _lb["point"], _lb["spot"], _lb["last"] = npl, nsl, None
        lit_p, lit_s = (select_nearest_lights(npl, nsl, _lb["eye"])
                        if _lb["eye"] is not None else (npl, nsl))
        rc.setContextProperty("planPointLights", lit_p)
        rc.setContextProperty("planSpotLights", lit_s)
        w._keep_lit = (npl, nsl, lit_p, lit_s)

    w.relight = relight

    def set_camera_pose(px, py, wz, rot_deg, pitch_deg=None):
        """Push a new plan pose into the live first-person camera -- a handful
        of property writes, no mesh rebuild. `(px, py)` plan inches, `wz` the
        eye's world height, `rot_deg` the plan aim (0 = +x). Safe (no-op) on an
        orbit-mode widget, and after the window is torn down (a deferred push
        can land late, when the Pose is already gone).

        0328: `pitch_deg=None` PRESERVES the current view-local pitch -- the
        plan camera owns no pitch (Phase 2 keeps it view-local), so a plan-side
        feed (Phase 1's follow, or a walk's write-back echo) must not reset the
        angle the user is looking up/down at."""
        try:
            keep = pose.pitch if pitch_deg is None else pitch_deg
            pose._set(*plan_to_qml_pose(px, py, wz, rot_deg, ctr, keep))
        except RuntimeError:
            pass

    def set_view_pitch(pitch_deg):
        """0328 (Phase 2): set the VIEW-LOCAL pitch on `pose` alone, leaving eye
        and yaw. The walk's mouse-look writes pitch here (never to the plan
        camera). Safe (no-op) after teardown."""
        try:
            pose._set(pose.eyeX, pose.eyeY, pose.eyeZ, pose.yaw, float(pitch_deg))
        except RuntimeError:
            pass

    def set_walk_callbacks(step_cb=None, capture_cb=None, release_cb=None):
        """0328 (Phase 2): wire the walk bridge to the app. `step_cb(forward,
        strafe, dyaw)` moves the plan CameraItem (called DEFERRED, off the QML
        stack -- C2); `capture_cb`/`release_cb` take and drop the undo hold."""
        walk_bridge._walk_cb = step_cb
        walk_bridge._capture_cb = capture_cb
        walk_bridge._release_cb = release_cb
        walk_bridge._pitch_cb = set_view_pitch

    w.set_camera_pose = set_camera_pose
    w.set_view_pitch = set_view_pitch
    w.set_walk_callbacks = set_walk_callbacks
    return w


def grab_quick_view(widget):
    """The rendered image of a `Plan3DQuickWidget`: `grabFramebuffer()` on a
    QQuickWidget, `grabWindow()` on a container's QQuickView. Both need the
    scene to have rendered at least once -- the caller waits a few frames.
    Needs a real display (D77): under the offscreen platform the image
    comes back null, as the pyqtgraph viewer's does."""
    surface = getattr(widget, "_surface", widget)
    if hasattr(surface, "grabWindow"):
        return surface.grabWindow()
    return surface.grabFramebuffer()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("design", nargs="?", help="a v5 design JSON file")
    ap.add_argument("--check", action="store_true",
                    help="report whether Qt Quick 3D resolves, then exit")
    ap.add_argument("--container", action="store_true",
                    help="embed a QQuickView via createWindowContainer instead "
                         "of QQuickWidget (more reliable on some drivers)")
    ap.add_argument("--no-ao", action="store_true")
    ap.add_argument("--no-shadows", action="store_true")
    ap.add_argument("--no-furnishings", action="store_true")
    ap.add_argument("--no-roofs", action="store_true")
    ap.add_argument("--no-ceilings", action="store_true",
                    help="omit room ceilings / attic floors (open top)")
    ap.add_argument("--dollhouse", action="store_true",
                    help="open-top single floor: implies --no-roofs and "
                         "--no-ceilings (pair with --level to pick the floor)")
    ap.add_argument("--cut-near-walls", action="store_true",
                    help="lower the exterior walls facing the camera (0411)")
    ap.add_argument("--view-azimuth", type=float, default=0.0,
                    help="compass direction (deg) the camera looks FROM, for "
                         "--cut-near-walls")
    ap.add_argument("--level", action="append", default=None)
    ap.add_argument("--shot", metavar="PATH",
                    help="render to PNG and exit (needs a real display; 0252-report.md)")
    ap.add_argument("--yaw", type=float, default=0.0,
                    help="orbit the view this many degrees about the vertical (0: the home view)")
    ap.add_argument("--pitch", type=float, default=0.0,
                    help="tilt the orbit this many degrees (0: the home view, -24 deg down)")
    ap.add_argument("--zoom", type=float, default=1.0,
                    help="camera distance as a multiple of the home distance")
    ap.add_argument("--fov", type=float, default=60.0,
                    help="camera field of view in degrees for --shot (60: the view's own; "
                         "25-30 with --zoom 1 or more for a less distorted picture)")
    ap.add_argument("--shot-delay", type=int, default=600,
                    help="milliseconds to let the scene render before the shot")
    a = ap.parse_args(argv)

    if a.check:
        print("Qt Quick 3D availability:")
        return check()
    if not a.design:
        ap.error("a design file is required (or use --check)")

    # ---- geometry: identical call to the pyqtgraph viewer's ---------------
    with open(a.design) as fh:
        doc = json.load(fh)
    model = build_model(doc, levels=a.level,
                        furnishings=not a.no_furnishings,
                        roofs=not (a.no_roofs or a.dollhouse),
                        ceilings=not (a.no_ceilings or a.dollhouse),
                        cut_near_walls=a.cut_near_walls,
                        view_azimuth_deg=a.view_azimuth)
    print(f"{a.design}:{model_status(model)}")
    for n in model.notes:
        print(f"    - {n}")

    # ---- Qt: the SAME widget the app's 3D popup embeds --------------------
    from PyQt6.QtGui import QSurfaceFormat
    from PyQt6.QtQuick3D import QQuick3D
    from PyQt6.QtWidgets import QApplication, QMainWindow

    # must precede the QApplication, so it cannot move into the widget
    QSurfaceFormat.setDefaultFormat(QQuick3D.idealSurfaceFormat(4))
    app = QApplication(sys.argv[:1])

    win = QMainWindow()
    win.setWindowTitle(f"FloorPlanner 3D (Qt Quick 3D) - {a.design}")
    try:
        body = Plan3DQuickWidget(model, ao=not a.no_ao,
                                 shadows=not a.no_shadows,
                                 container=a.container, parent=win,
                                 yaw=a.yaw, pitch=a.pitch, zoom=a.zoom, fov=a.fov)
    except RuntimeError as exc:
        print("")
        print("QML did not load:")
        print(f"    {exc}")
        print("")
        print("Run with --check to see which pieces resolved.")
        return 2
    win.setCentralWidget(body)
    win.resize(1200, 820)
    win.show()
    if a.shot:
        # let the scene render (AO and shadows take a frame or two), grab,
        # report, and leave the event loop
        from PyQt6.QtCore import QTimer
        result = {}

        def shoot():
            img = grab_quick_view(body)
            result["ok"] = (not img.isNull()) and img.save(a.shot)
            app.quit()

        QTimer.singleShot(a.shot_delay, shoot)
        app.exec()
        if result.get("ok"):
            print(f"  wrote {a.shot}")
            return 0
        print(f"  could not write {a.shot}: the scene rendered no image "
              f"(a real display is needed; see D77)")
        return 3
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
