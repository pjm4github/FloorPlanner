"""The soundscape (ruling 0420 S1, amended by 0422): spatial audio for the
walk camera.

Two layers, as 0420 R1 orders:

* a PURE layer -- no PyQt import at module load, and (0422 receipt 10) no
  import of any camera or window module. It owns the clip manifest, the source
  table built from a plan document, the pose mapping, the clip resolver and the
  fade state machine, and is tested with a fake engine.
* a thin QT layer, `Soundscape`, that owns one `QAudioEngine`. It is built
  LAZILY -- on the first `activate()`, never at import or app start (0420 R2) --
  which is also what guarantees the gate opens no audio device (0420 receipt 8):
  nothing here constructs `QAudioEngine` unless a real walk view calls
  `activate()`.

Coordinates. The engine frame is the `plan_to_qml_pose` frame with the centre
at the origin: plan inches in, y up, no second unit conversion (0420 R2). The
mapping is re-implemented here as `engine_pose` rather than imported from the
viewer, so this module pulls in no viewer code (receipt 10); a test pins the two
together on several points (receipt 3). Translation drops out of every
listener-to-source direction, so the audio left/right matches what the eye sees
regardless of the viewer's recentring.

Clip lookup (Patrick, 2026-12-06). The app must ALWAYS work with no downloaded
file. A clip id resolves in this order: the user's file under `$FP_SOUNDFILES`
(downloaded with its own licence agreed -- the picker's job, a later phase),
then the generated placeholder shipped under `assets/sounds/`. So a picked clip
replaces its placeholder with no code change here (0421 R8 / 0423 R8).

S1 scope: distance and direction only. No wall/floor/room effect (0420 R13);
walls muffling, indoor/outdoor and reverb are S2, one-shots and day/night beds
are S3 -- both RED until ruled.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

__all__ = [
    "FADE_MS", "DEFAULT_OUTPUT_MODE", "SourceSpec", "Manifest", "Fader",
    "engine_pose", "source_local", "build_sources", "resolve_clip",
    "soundfiles_dir", "assets_sounds_dir", "manifest_path", "Soundscape",
]

# One fade length for up and down (0420 R2). Milliseconds.
FADE_MS = 400.0

# QSpatialSound/QAmbientSound setLoops() wants a plain int; -1 loops forever.
# The Loops ENUM is rejected on PyQt6 6.11 (TypeError), so use the int.
LOOP_INFINITE = -1

# QSpatialSound "size" is the full-volume radius in SCENE UNITS (inches here);
# the logarithmic rolloff starts beyond it. Qt's default is 10 -- ten INCHES at
# our scale, so a source is near-inaudible a step away. A furnishing should
# carry across a room, so default to a few feet and let the manifest override
# per kind (a mower carries further than a dishwasher).
DEFAULT_SOURCE_SIZE_IN = 48.0

# 0420 R9 / receipt 6: Code proposes, Patrick's ear decides. Headphone is the
# default: on the PyQt6 6.11 backend, "stereo" output plays the ambient beds
# but leaves every positioned QSpatialSound SILENT (confirmed on Patrick's
# Realtek headphones, 2026-12-06), so stereo is never the default. Headphone
# (HRTF) and surround both spatialise; headphone suits his headphones.
DEFAULT_OUTPUT_MODE = "headphone"

# The master volume the scene fades UP to. A notch below unity so several loops
# summing do not clip before Patrick sets per-clip gains by ear.
MASTER_GAIN = 0.8


# --------------------------------------------------------------------------- #
# Pure layer: paths and the clip resolver
# --------------------------------------------------------------------------- #

def assets_sounds_dir() -> Path:
    """The shipped placeholder library, `<repo>/assets/sounds/`."""
    return Path(__file__).resolve().parent.parent / "assets" / "sounds"


def manifest_path() -> Path:
    """The generated `assets/sounds/manifest.json`."""
    return assets_sounds_dir() / "manifest.json"


def soundfiles_dir() -> Path | None:
    """The user's downloaded-clip directory from `$FP_SOUNDFILES`, or None when
    the variable is unset or empty. Never created here -- the picker (a later
    phase) owns writing into it; S1 only reads."""
    raw = os.environ.get("FP_SOUNDFILES", "").strip()
    return Path(raw) if raw else None


def resolve_clip(file_name, fp_dir=None, assets_dir=None):
    """Resolve a clip file name to an on-disk path, or None if neither exists.

    Order (Patrick, 2026-12-06): the user's `$FP_SOUNDFILES/<file>` first, then
    the shipped placeholder `assets/sounds/<file>`. `None` means silence for
    that clip -- never an error (0420 R4)."""
    if fp_dir is None:
        fp_dir = soundfiles_dir()
    if assets_dir is None:
        assets_dir = assets_sounds_dir()
    if fp_dir is not None:
        user = Path(fp_dir) / file_name
        if user.is_file():
            return user
    shipped = Path(assets_dir) / file_name
    return shipped if shipped.is_file() else None


# --------------------------------------------------------------------------- #
# Pure layer: the pose mapping (receipt 3 pins this to plan_to_qml_pose)
# --------------------------------------------------------------------------- #

def engine_pose(px, py, wz, rot_deg, pitch_deg=0.0):
    """Plan (x, y inches, y-DOWN) + world eye/source height `wz` + plan aim
    `rot_deg` (0 = +x, as `CameraItem.rotation()`) -> the engine frame.

    This is exactly `viewer.plan_to_qml_pose` with `ctr=(0, 0, 0)`: a z-up ->
    y-up remap and `yaw = -rot - 90`, no recentring. Re-implemented here so the
    module imports no viewer code (0422 receipt 10); a test asserts it equals
    `plan_to_qml_pose` on several points (0420 receipt 3). Returns
    `(ex, ey, ez, yaw_deg, pitch_deg)`."""
    ex = float(px)
    ey = float(wz)
    ez = float(py)
    yaw = -float(rot_deg) - 90.0
    return ex, ey, ez, yaw, float(pitch_deg)


def source_local(listener_pose, src_xyz):
    """A source's position in the listener's LOCAL frame: `(right, up, back)`,
    x to the listener's right, y up, z behind. Pure; used by the handedness
    receipt (0420 receipt 3 / check 2) and for reasoning -- the Qt engine does
    its own panning from the listener and source it is given.

    `listener_pose` is an `engine_pose` 5-tuple; `src_xyz` is an engine-frame
    `(x, y, z)` (the first three of a source's `engine_pose`). The listener
    faces -z at yaw 0 (Qt's convention) and yaws about +y."""
    lx, ly, lz, yaw, _pitch = listener_pose
    dx, dy, dz = src_xyz[0] - lx, src_xyz[1] - ly, src_xyz[2] - lz
    t = math.radians(yaw)
    cos_t, sin_t = math.cos(t), math.sin(t)
    # inverse of a +y rotation by `yaw` (x' = x cos + z sin ; z' = -x sin + z cos)
    right = dx * cos_t - dz * sin_t
    back = dx * sin_t + dz * cos_t
    return right, dy, back


# --------------------------------------------------------------------------- #
# Pure layer: the manifest and the source table
# --------------------------------------------------------------------------- #

class SourceSpec:
    """One positioned looping source: a clip at a plan point and a world height.
    `x, y` are plan inches (y-down, raw -- the same convention the camera pose
    feeds); `wz` is the world height. Direction/distance only in S1."""

    __slots__ = ("clip_id", "file", "x", "y", "wz", "gain", "cutoff_in",
                 "size_in", "loop")

    def __init__(self, clip_id, file, x, y, wz, gain=1.0, cutoff_in=0.0,
                 size_in=DEFAULT_SOURCE_SIZE_IN, loop=True):
        self.clip_id = clip_id
        self.file = file
        self.x = float(x)
        self.y = float(y)
        self.wz = float(wz)
        self.gain = float(gain)
        self.cutoff_in = float(cutoff_in)
        self.size_in = float(size_in)
        self.loop = bool(loop)

    def __repr__(self):
        return (f"SourceSpec({self.clip_id!r} @ ({self.x:.0f},{self.y:.0f},"
                f"{self.wz:.0f}) gain={self.gain})")


class Manifest:
    """The `assets/sounds/manifest.json`, parsed. `clips` maps a clip id to its
    row (`file`, `role`, `loop`, `gain`, `cutoff_distance`, `origin`,
    `licence`). `kinds` maps a furnishing kind to `{clip, enabled, height_in,
    gain, cutoff_in}` (0420 R9). Beds are the `role == "bed"` clips (0420 R10)."""

    def __init__(self, clips=None, kinds=None):
        self.clips = dict(clips or {})
        self.kinds = dict(kinds or {})

    @classmethod
    def load(cls, path=None):
        """Parse the manifest. A missing or malformed file yields an EMPTY
        manifest (beds and sources both empty) -- never an error, so the view
        stays silent but alive (0420 R4). The caller may log one status line."""
        if path is None:
            path = manifest_path()
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        clips = {row["id"]: row for row in data.get("clips", [])
                 if isinstance(row, dict) and row.get("id")}
        return cls(clips=clips, kinds=data.get("kinds", {}))

    def beds(self):
        """The always-on stereo ambience clips (0420 R10)."""
        return [row for row in self.clips.values() if row.get("role") == "bed"]


def build_sources(doc, manifest):
    """The positioned sources for a plan document (0420 R9). One looping source
    per placed furnishing whose kind is enabled in the manifest, at its plan
    position and its level's floor height plus the kind's height. A kind not in
    the table is silent. Pure: reads the document, builds nothing, touches no
    Qt and no scene (0420 R11)."""
    levels = {lv.get("id"): lv for lv in doc.get("levels", [])}
    out = []
    for fu in doc.get("furnishings", []):
        kind = fu.get("kind", "")
        row = manifest.kinds.get(kind)
        if not row or not row.get("enabled", True):
            continue
        lvl = fu.get("level")
        if lvl not in levels:
            continue
        clip_id = row.get("clip")
        clip = manifest.clips.get(clip_id)
        if not clip:
            continue
        pos = fu.get("pos") or [0.0, 0.0]
        floor_h = float(levels[lvl].get("elevation_in", 0.0) or 0.0)
        wz = floor_h + float(row.get("height_in", 36.0))
        out.append(SourceSpec(
            clip_id=clip_id, file=clip.get("file", ""),
            x=float(pos[0]), y=float(pos[1]), wz=wz,
            gain=float(row.get("gain", clip.get("gain", 1.0))),
            cutoff_in=float(row.get("cutoff_in", clip.get("cutoff_distance", 0.0))),
            size_in=float(row.get("size_in", DEFAULT_SOURCE_SIZE_IN)),
            loop=bool(clip.get("loop", True)),
        ))
    return out


# --------------------------------------------------------------------------- #
# Pure layer: the fade state machine (receipt 2)
# --------------------------------------------------------------------------- #

class Fader:
    """The master-volume fade, as a pure state machine on a supplied clock
    (0420 R2). States: PAUSED -> FADING_IN -> ON -> FADING_OUT -> PAUSED.

    `activate()` and `deactivate()` set the target; `advance(dt_ms)` moves the
    volume toward it and returns the new volume. The invariant 0420 R2 names:
    an `activate()` DURING a fade-out resumes the fade-in from the CURRENT
    volume, so a capture during the fade can never end paused. Fully faded out
    (`just_paused`) is the one moment the Qt engine pauses."""

    PAUSED = "paused"
    FADING_IN = "fading_in"
    ON = "on"
    FADING_OUT = "fading_out"

    def __init__(self, fade_ms=FADE_MS):
        self.fade_ms = float(fade_ms)
        self.state = self.PAUSED
        self.volume = 0.0

    @property
    def is_paused(self):
        return self.state == self.PAUSED

    @property
    def wants_sound(self):
        """True whenever the engine should be unpaused -- i.e. not fully down."""
        return self.state != self.PAUSED

    def activate(self):
        """Capture: head for full volume from wherever the volume is now."""
        if self.state in (self.PAUSED, self.FADING_OUT):
            self.state = self.FADING_IN
        elif self.state == self.ON:
            pass
        # already FADING_IN: keep going

    def deactivate(self):
        """Release: head for silence from wherever the volume is now."""
        if self.state in (self.ON, self.FADING_IN):
            self.state = self.FADING_OUT
        # already PAUSED or FADING_OUT: keep going

    def advance(self, dt_ms):
        """Step the clock by `dt_ms`. Returns `(volume, just_paused)`."""
        step = (float(dt_ms) / self.fade_ms) if self.fade_ms > 0 else 1.0
        just_paused = False
        if self.state == self.FADING_IN:
            self.volume = min(1.0, self.volume + step)
            if self.volume >= 1.0:
                self.volume = 1.0
                self.state = self.ON
        elif self.state == self.FADING_OUT:
            self.volume = max(0.0, self.volume - step)
            if self.volume <= 0.0:
                self.volume = 0.0
                self.state = self.PAUSED
                just_paused = True
        elif self.state == self.ON:
            self.volume = 1.0
        else:  # PAUSED
            self.volume = 0.0
        return self.volume, just_paused


# --------------------------------------------------------------------------- #
# Qt layer: the engine. Imported lazily; never built at module load.
# --------------------------------------------------------------------------- #

class Soundscape:
    """The thin Qt owner of one `QAudioEngine` (0420 R1). Public surface:

    * `set_holder(name)` -- who holds the ears (0422 R3b); S1: the walk camera.
    * `activate()` / `deactivate()` -- the one on/off door (0422 R3c).
    * `set_listener(x, y, ear_height, heading, pitch, level)` -- pose only, no
      camera/window import (0422 R3a).
    * `rebuild(doc)` -- (re)build the sources/beds from a plan (0420 R12).
    * `set_output_mode("stereo" | "headphone")` -- 0420 R9.
    * `close()` -- tear down.

    Fail-safe (0420 R4): any failure -- no output device, QtSpatialAudio absent,
    a clip missing -- leaves the view working and silent, with at most ONE
    status line through `status_cb`. Never a dialog, never an abort. The engine
    is created on the first `activate()`, never before (0420 R2 / receipt 8)."""

    # 0420 R2: QAudioEngine.setDistanceScale is centimetres PER SCENE UNIT --
    # "By default, all units are in centimeters" (1 unit = 1 cm) and the QML
    # AudioEngine page says "set the distance scale to 100 to get units in
    # metres" (100 cm = 1 m). Our positions are in plan INCHES, and 1 inch =
    # 2.54 cm, so 2.54 makes the engine read them at true scale with no second
    # conversion -- exactly 0420 R2's "2.54 if the page confirms centimetre = 1".
    # (doc.qt.io/qt-6/qaudioengine.html; qml-qtquick3d-spatialaudio-audioengine.)
    DISTANCE_SCALE_CM_PER_INCH = 2.54

    def __init__(self, assets_dir=None, status_cb=None, manifest=None):
        self._assets_dir = Path(assets_dir) if assets_dir else assets_sounds_dir()
        self._status_cb = status_cb
        self._manifest = manifest if manifest is not None else Manifest.load()
        self._holder = None
        self._output_mode = DEFAULT_OUTPUT_MODE
        self._fader = Fader()
        # Qt objects, all None until the first activate() builds them:
        self._engine = None
        self._listener = None
        self._sounds = []          # list of (clip_id, QSpatialSound, base_gain)
        self._beds = []            # list of (clip_id, QAmbientSound, base_gain)
        self._timer = None
        self._available = None     # tri-state: None untried, True/False after
        self._said = set()         # status lines already emitted (say once)
        self._pending_doc = None   # a rebuild requested before the engine exists
        self._pending_listener = None
        self._muted_clips = set()  # clip ids the user has switched off (per view)
        # QtSpatialAudio goes silent when the listener/sources sit at large
        # ABSOLUTE coordinates (confirmed on Patrick's box: a source 82in away
        # is heard at the origin but silent at plan (872,534)). So we keep the
        # LISTENER at the engine origin and position every source RELATIVE to
        # it -- spatialisation depends only on relative geometry, so this is
        # identical sound but small coordinates. This is the recentre offset.
        self._listener_abs = (0.0, 0.0, 0.0)

    # -- status (say each distinct line once) --------------------------------
    def _say(self, msg):
        if msg in self._said:
            return
        self._said.add(msg)
        if self._status_cb is not None:
            try:
                self._status_cb(msg)
            except Exception:
                pass

    # -- holder (0422 R3b) ---------------------------------------------------
    def set_holder(self, name):
        self._holder = name

    @property
    def holder(self):
        return self._holder

    # -- output mode (0420 R9) ----------------------------------------------
    def set_output_mode(self, mode):
        m = str(mode).lower()
        if m.startswith("head"):
            self._output_mode = "headphone"
        elif m.startswith("sur"):
            self._output_mode = "surround"
        else:
            self._output_mode = "stereo"
        if self._engine is not None:
            self._apply_output_mode()

    def _apply_output_mode(self):
        # NOTE: on the PyQt6 6.11 backend, OutputMode.Stereo plays the ambient
        # beds but does NOT spatialise QSpatialSound sources -- they go silent.
        # Surround and Headphone both render them. So "stereo" is never the
        # default (see DEFAULT_OUTPUT_MODE); it stays selectable only because a
        # user may explicitly want a flat mix.
        try:
            from PyQt6.QtSpatialAudio import QAudioEngine
            om = {
                "headphone": QAudioEngine.OutputMode.Headphone,
                "surround": QAudioEngine.OutputMode.Surround,
                "stereo": QAudioEngine.OutputMode.Stereo,
            }.get(self._output_mode, QAudioEngine.OutputMode.Headphone)
            self._engine.setOutputMode(om)
        except Exception:
            pass

    # -- the engine, built lazily (0420 R2, receipt 8) -----------------------
    def _ensure_engine(self):
        """Build the QAudioEngine on first need. Returns True on success. Any
        failure is caught, said once, and remembered so we do not retry every
        step (0420 R4)."""
        if self._available is False:
            return False
        if self._engine is not None:
            return True
        try:
            from PyQt6.QtCore import QTimer
            from PyQt6.QtSpatialAudio import QAudioEngine, QAudioListener
        except Exception:
            self._available = False
            self._say("Soundscape unavailable: spatial audio module not found.")
            return False
        try:
            eng = QAudioEngine()
            eng.setDistanceScale(self.DISTANCE_SCALE_CM_PER_INCH)
            eng.setMasterVolume(0.0)       # fader drives it up
            listener = QAudioListener(eng)
            eng.setPaused(True)            # persistent scene, paused (0420 R2)
            eng.start()
            self._engine = eng
            self._listener = listener
            self._available = True
            self._apply_output_mode()
            self._timer = QTimer()
            self._timer.setInterval(33)    # ~30 Hz fade ticks
            self._timer.timeout.connect(self._tick)
            # the clips/beds for whatever rebuild was asked before we existed:
            self._rebuild_now(self._pending_doc)
            if self._pending_listener is not None:
                self.set_listener(*self._pending_listener)
            return True
        except Exception as exc:               # device missing, driver, etc.
            self._available = False
            self._engine = None
            self._say(f"Soundscape off: audio engine could not start ({exc}).")
            return False

    # -- on / off (0422 R3c) -------------------------------------------------
    def activate(self):
        if not self._ensure_engine():
            return
        try:
            self._dumped = False               # dump once on the next listener set
            self._engine.setPaused(False)
            self._rebuild_now(self._pending_doc)   # R12: pick up plan edits
            self._fader.activate()
            if self._timer is not None and not self._timer.isActive():
                self._timer.start()
        except Exception as exc:
            self._say(f"Soundscape could not start ({exc}).")

    def deactivate(self):
        if self._engine is None:
            self._fader.deactivate()
            return
        try:
            self._fader.deactivate()
            if self._timer is not None and not self._timer.isActive():
                self._timer.start()           # run the fade-out to completion
        except Exception:
            pass

    def _tick(self):
        vol, just_paused = self._fader.advance(self._timer.interval()
                                               if self._timer else FADE_MS)
        if self._engine is not None:
            try:
                self._engine.setMasterVolume(MASTER_GAIN * vol)
                if just_paused:
                    self._engine.setPaused(True)
                    if self._timer is not None:
                        self._timer.stop()
            except Exception:
                pass

    # -- listener pose (0422 R3a): pose only, no camera import ----------------
    def set_listener(self, x, y, ear_height, heading, pitch=0.0, level=None):
        if self._engine is None or self._listener is None:
            self._pending_listener = (x, y, ear_height, heading, pitch, level)
            return
        try:
            from PyQt6.QtGui import QQuaternion, QVector3D
            ex, ey, ez, yaw, pit = engine_pose(x, y, ear_height, heading, pitch)
            # Recentre: the listener stays at the engine ORIGIN (large absolute
            # coordinates silence the engine); its position is carried as the
            # offset every source is placed relative to.
            self._listener_abs = (ex, ey, ez)
            self._listener.setPosition(QVector3D(0.0, 0.0, 0.0))
            rot = QQuaternion.fromEulerAngles(float(pit), float(yaw), 0.0)
            self._listener.setRotation(rot)
            self._reposition_sources()
            self._maybe_dump()
        except Exception:
            pass

    def _reposition_sources(self):
        """Place every source relative to the listener (which sits at the engine
        origin). Called on each listener move -- a handful of cheap property
        writes, no rebuild (0420 receipt 6)."""
        lx, ly, lz = self._listener_abs
        try:
            from PyQt6.QtGui import QVector3D
        except Exception:
            return
        for _cid, snd, _g, sx, sy, sz in self._sounds:
            try:
                snd.setPosition(QVector3D(sx - lx, sy - ly, sz - lz))
            except Exception:
                pass

    def _maybe_dump(self):
        """Once per capture, when FP_SOUNDSCAPE_DEBUG is set, print the listener
        position and every source's distance + in/out-of-cutoff to the console.
        The one way to see, from the live app, WHY a source is silent: at the
        origin every furnishing is beyond its cutoff."""
        if self._dumped or not os.environ.get("FP_SOUNDSCAPE_DEBUG"):
            return
        self._dumped = True
        try:
            lx, ly, lz = self._listener_abs
            print(f"[soundscape] output={self._output_mode} "
                  f"listener_abs=({lx:.0f},{ly:.0f},{lz:.0f}) at engine-origin, "
                  f"sources={len(self._sounds)} beds={len(self._beds)}")
            for cid, snd, _g, _sx, _sy, _sz in self._sounds:
                sp = snd.position()         # already relative to the listener
                d = (sp.x() ** 2 + sp.y() ** 2 + sp.z() ** 2) ** 0.5
                cut = snd.distanceCutoff()
                mark = "AUDIBLE" if d <= cut else "beyond-cutoff(silent)"
                if cid in self._muted_clips:
                    mark = "MUTED"
                print(f"[soundscape]   {cid} rel=({sp.x():.0f},{sp.y():.0f},"
                      f"{sp.z():.0f}) dist={d:.0f}in cutoff={cut:.0f} {mark}")
        except Exception:
            pass

    # -- the sources (0420 R9/R10/R12) ---------------------------------------
    def rebuild(self, doc):
        """Record the plan to (re)build sources from. The actual build happens
        in `activate()`, so a mid-session edit is heard at the NEXT capture --
        no restart (0420 R12, matching 0423 R8). Store-only, so calling this
        while captured does not thrash the live sources."""
        self._pending_doc = doc

    # -- per-clip on/off switch (diagnostic + control) -----------------------
    def planned_clips(self, doc):
        """The distinct clips a doc would play -- sources first (by kind), then
        the always-on beds -- as `[{clip_id, is_bed, muted}]`, in a stable
        order. PURE (no engine): the camera view calls it to build a toggle per
        sound before the engine is even lazily built."""
        out, seen = [], set()
        for spec in build_sources(doc, self._manifest):
            if spec.clip_id not in seen:
                seen.add(spec.clip_id)
                out.append({"clip_id": spec.clip_id, "is_bed": False,
                            "muted": spec.clip_id in self._muted_clips})
        for row in self._manifest.beds():
            cid = row.get("id", row.get("file", ""))
            if cid and cid not in seen:
                seen.add(cid)
                out.append({"clip_id": cid, "is_bed": True,
                            "muted": cid in self._muted_clips})
        return out

    def set_clip_muted(self, clip_id, muted):
        """Switch one clip (a furnishing kind, or a bed id) off/on. Remembered
        across rebuilds, and applied to the live sounds now if the engine is up
        -- a muted clip is set to volume 0 (kept loaded, so unmuting is instant;
        no reposition, no restart)."""
        if muted:
            self._muted_clips.add(clip_id)
        else:
            self._muted_clips.discard(clip_id)
        for item in list(self._sounds) + list(self._beds):
            cid, obj, gain = item[0], item[1], item[2]
            if cid == clip_id:
                try:
                    obj.setVolume(0.0 if muted else gain)
                except Exception:
                    pass

    def _rebuild_now(self, doc):
        if self._engine is None:
            return
        try:
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QVector3D
            from PyQt6.QtSpatialAudio import QAmbientSound, QSpatialSound
        except Exception:
            return
        # drop the old generation
        for item in self._sounds:
            try:
                item[1].stop()
                item[1].setParent(None)
            except Exception:
                pass
        for item in self._beds:
            try:
                item[1].stop()
                item[1].setParent(None)
            except Exception:
                pass
        self._sounds = []
        self._beds = []
        if doc is None:
            return
        missing = False
        failed = None            # first construction error, surfaced once
        # positioned furnishing sources
        for spec in build_sources(doc, self._manifest):
            path = resolve_clip(spec.file, assets_dir=self._assets_dir)
            if path is None:
                missing = True
                continue
            try:
                snd = QSpatialSound(self._engine)
                snd.setSource(QUrl.fromLocalFile(str(path)))
                ex, ey, ez, _yaw, _p = engine_pose(spec.x, spec.y, spec.wz, 0.0)
                # position is set RELATIVE to the listener below (recentre);
                # store the absolute engine coords to recompute on each move.
                lx, ly, lz = self._listener_abs
                snd.setPosition(QVector3D(ex - lx, ey - ly, ez - lz))
                muted = spec.clip_id in self._muted_clips
                snd.setVolume(0.0 if muted else spec.gain)
                # full-volume radius: Qt's default 10 is ten INCHES at our
                # scale, inaudible a step away -- a furnishing must carry across
                # a room (the appliances were silent until this).
                snd.setSize(spec.size_in)
                # setLoops wants a plain int (-1 = infinite); the Loops ENUM
                # raises TypeError on PyQt6 6.11 ("argument 1 has unexpected
                # type 'Loops'"), which would silently drop every source.
                snd.setLoops(LOOP_INFINITE if spec.loop else 1)
                if spec.cutoff_in > 0:
                    snd.setDistanceCutoff(spec.cutoff_in)
                self._sounds.append((spec.clip_id, snd, spec.gain, ex, ey, ez))
            except Exception as exc:
                failed = failed or exc
        # outdoor beds: position-independent stereo, one level everywhere (R10)
        for row in self._manifest.beds():
            path = resolve_clip(row.get("file", ""), assets_dir=self._assets_dir)
            if path is None:
                missing = True
                continue
            try:
                bed = QAmbientSound(self._engine)
                bed.setSource(QUrl.fromLocalFile(str(path)))
                cid = row.get("id", row.get("file", ""))
                gain = float(row.get("gain", 1.0))
                bed.setVolume(0.0 if cid in self._muted_clips else gain)
                bed.setLoops(LOOP_INFINITE)
                self._beds.append((cid, bed, gain))
            except Exception as exc:
                failed = failed or exc
        # Report the two failure kinds DISTINCTLY and once each -- a swallowed
        # construction error (not a missing file) is exactly what hid the
        # setLoops bug, so it must surface, within R4's one-line rule.
        if failed is not None:
            self._say(f"Soundscape: a sound could not start ({failed}).")
        if missing:
            self._say("Some sounds are missing their clips; those play silent.")
        # A plain runtime readout so "are the appliances even loaded?" is
        # answerable from the status bar in the live app, not only headless.
        self._say(f"Soundscape: {len(self._sounds)} sources, "
                  f"{len(self._beds)} beds.")

    def close(self):
        """Tear the engine down in a CRASH-SAFE order. Deleting a `QSpatialSound`
        while the engine's audio thread is still mixing it is an access
        violation (0xC0000005) on camera-view close -- so: stop the fade timer,
        HALT the engine first (synchronous; the audio thread stops touching the
        sources), only THEN delete the sources, and defer every Qt deletion
        with `deleteLater()` so nothing is freed from under C++. Idempotent."""
        # 1. no more fade ticks
        if self._timer is not None:
            try:
                self._timer.stop()
                self._timer.timeout.disconnect()
            except Exception:
                pass
            try:
                self._timer.deleteLater()
            except Exception:
                pass
            self._timer = None
        # 2. HALT the audio thread BEFORE any source is deleted
        if self._engine is not None:
            try:
                self._engine.setPaused(True)
                self._engine.stop()
            except Exception:
                pass
        # 3. now the sources are inert -- delete them (deferred), then the engine
        for item in list(self._sounds) + list(self._beds):
            try:
                item[1].stop()
                item[1].deleteLater()
            except Exception:
                pass
        self._sounds = []
        self._beds = []
        if self._listener is not None:
            try:
                self._listener.deleteLater()
            except Exception:
                pass
            self._listener = None
        if self._engine is not None:
            try:
                self._engine.deleteLater()
            except Exception:
                pass
            self._engine = None
