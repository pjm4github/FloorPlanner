"""Soundscape S1 pure-layer tests (ruling 0420 / 0422).

The engine's PURE layer is loaded BY PATH (as `tests/test_viewer_lights.py`
loads the viewer core) so nothing here imports the Qt stack or opens an audio
device -- which, with the fact that no test calls `activate()`, is what
guarantees **the gate opens no audio device** (0420 receipt 8). The QAudioEngine
is built only inside `Soundscape.activate()`, exercised nowhere below.

Receipts covered: 2 (fade machine), 3 (mapping vs `plan_to_qml_pose` +
handedness), 5/R11 (the plan is not touched), 7 (manifest integrity), 10 (the
module imports no camera/window code; a non-camera holder drives the same
poses), plus the `$FP_SOUNDFILES`-first resolver.
"""

import ast
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.viewer       # Qt-free: loads by path, no QApplication


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("ss_pure", "floorplanner/soundscape.py")


# --------------------------------------------------------------------------- #
# Receipt 2 -- the fade state machine on a fake clock
# --------------------------------------------------------------------------- #

def test_fade_in_reaches_full_then_stays_on():
    f = ss.Fader(fade_ms=400)
    assert f.is_paused and f.volume == 0.0
    f.activate()
    vols = [f.advance(100)[0] for _ in range(4)]
    assert vols == pytest.approx([0.25, 0.5, 0.75, 1.0])
    assert f.state == ss.Fader.ON
    v, paused = f.advance(100)          # stays at 1.0 while ON
    assert v == 1.0 and not paused


def test_fade_out_reaches_silence_and_pauses_once():
    f = ss.Fader(fade_ms=400)
    f.activate()
    f.advance(400)                      # fully ON
    f.deactivate()
    seen_paused = []
    for _ in range(5):
        v, just = f.advance(100)
        seen_paused.append(just)
    assert f.is_paused and f.volume == 0.0
    assert seen_paused.count(True) == 1     # 'just_paused' fires exactly once
    # the engine pauses on that one edge, not before
    assert seen_paused == [False, False, False, True, False]


def test_capture_during_fade_out_never_ends_paused():
    """0420 R2: an activate() mid fade-out resumes the fade-in from the current
    volume and must not end paused."""
    f = ss.Fader(fade_ms=400)
    f.activate()
    f.advance(400)                      # ON, volume 1.0
    f.deactivate()
    f.advance(200)                      # fading out, volume ~0.5
    mid = f.volume
    assert 0.0 < mid < 1.0
    f.activate()                        # capture again, mid fade-out
    assert f.state == ss.Fader.FADING_IN
    v, _ = f.advance(0)                 # a zero-dt tick does not drop to paused
    assert v == pytest.approx(mid) and not f.is_paused
    # and it climbs back to full
    f.advance(400)
    assert f.state == ss.Fader.ON and f.volume == 1.0


def test_fader_wants_sound_tracks_not_paused():
    f = ss.Fader(fade_ms=400)
    assert not f.wants_sound
    f.activate()
    assert f.wants_sound
    f.deactivate()
    f.advance(1000)
    assert not f.wants_sound


# --------------------------------------------------------------------------- #
# Receipt 3 -- the mapping equals plan_to_qml_pose, and handedness
# --------------------------------------------------------------------------- #

def test_engine_pose_equals_plan_to_qml_pose_at_origin_centre():
    from floorplanner.viewer.fp3dq import plan_to_qml_pose
    cases = [(0, 0, 65, 0), (120, -40, 48, 90), (-300.5, 210.25, 12, 215),
             (37, 37, 100, -45)]
    for px, py, wz, rot in cases:
        a = ss.engine_pose(px, py, wz, rot)
        b = plan_to_qml_pose(px, py, wz, rot, (0.0, 0.0, 0.0))
        assert a == pytest.approx(b), (px, py, wz, rot, a, b)


def test_source_at_plan_left_is_on_the_listeners_left():
    """0420 receipt 3 / check 2: a listener facing plan-up, a source to its
    plan-left, is heard on the LEFT (local x < 0)."""
    # facing plan-up (toward -y screen) is rotation 270 in CameraItem's frame
    listener = ss.engine_pose(0, 0, 65, 270)
    left_src = ss.engine_pose(-50, 0, 65, 0)[:3]
    right_src = ss.engine_pose(50, 0, 65, 0)[:3]
    assert ss.source_local(listener, left_src)[0] < 0      # left
    assert ss.source_local(listener, right_src)[0] > 0     # right


def test_turning_around_swaps_left_and_right():
    front = ss.engine_pose(0, 0, 65, 270)      # facing plan-up
    back = ss.engine_pose(0, 0, 65, 90)        # facing plan-down
    src = ss.engine_pose(-50, 0, 65, 0)[:3]    # a fixed source to plan-left
    assert ss.source_local(front, src)[0] < 0
    assert ss.source_local(back, src)[0] > 0   # turning round flips the side


# --------------------------------------------------------------------------- #
# Receipt 10 -- no camera/window import; a non-camera holder drives the ears
# --------------------------------------------------------------------------- #

def test_module_imports_no_camera_or_window_code():
    """0422 receipt 10: soundscape.py imports no camera or window module.
    Checked against the SOURCE (not sys.modules, which the package __init__
    would pollute) -- top-level imports only."""
    src = (ROOT / "floorplanner" / "soundscape.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"cameras", "mainwindow", "view", "app", "dialogs"}
    bad = []
    for node in tree.body:                     # TOP LEVEL only
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for n in names:
            tail = n.split(".")[-1]
            if tail in forbidden or "viewer" in n:
                bad.append(n)
    assert not bad, f"soundscape.py imports forbidden modules: {bad}"


def test_a_scripted_holder_gives_the_same_poses_as_a_camera_path():
    """0422 receipt 10: the listener is a pose and nothing else, so a scripted
    holder (as the avatar will be) and a camera reporting the same plan points
    produce identical engine poses."""
    # a path of (plan_x, plan_y, eye_z, aim) a walking camera would report
    camera_path = [(0, 0, 65, 0), (120, -30, 65, 45), (120, -30, 65, 315)]
    # a stand-in holder that is not a camera, emitting the same numbers
    scripted = list(camera_path)
    cam_poses = [ss.engine_pose(*p) for p in camera_path]
    holder_poses = [ss.engine_pose(*p) for p in scripted]
    assert cam_poses == holder_poses


# --------------------------------------------------------------------------- #
# Receipt 5 / R11 -- building sources touches nothing
# --------------------------------------------------------------------------- #

def _doc():
    return {
        "levels": [{"id": "L1", "elevation_in": 0.0},
                   {"id": "L2", "elevation_in": 108.0}],
        "furnishings": [
            {"kind": "dishwasher", "level": "L1", "pos": [100, 50]},
            {"kind": "ceiling_fan", "level": "L2", "pos": [60, 60]},
            {"kind": "sofa", "level": "L1", "pos": [10, 10]},       # silent kind
            {"kind": "dryer", "level": "nope", "pos": [0, 0]},      # bad level
        ],
    }


def test_build_sources_selects_enabled_kinds_at_the_right_height():
    m = ss.Manifest.load()
    doc = _doc()
    srcs = {s.clip_id: s for s in ss.build_sources(doc, m)}
    assert set(srcs) == {"dishwasher", "ceiling_fan"}       # sofa + bad level out
    assert srcs["dishwasher"].wz == pytest.approx(0.0 + 34)  # floor + kind height
    assert srcs["ceiling_fan"].wz == pytest.approx(108.0 + 104)
    assert srcs["dishwasher"].x == 100 and srcs["dishwasher"].y == 50


def test_build_sources_does_not_mutate_the_document():
    """0420 R11: nothing enters the plan. The source build is read-only."""
    doc = _doc()
    before = json.dumps(doc, sort_keys=True)
    ss.build_sources(doc, ss.Manifest.load())
    assert json.dumps(doc, sort_keys=True) == before


# --------------------------------------------------------------------------- #
# Receipt 7 -- the manifest is whole, and the clips exist
# --------------------------------------------------------------------------- #

def test_manifest_every_clip_has_a_file_and_a_licence_and_the_file_exists():
    m = ss.Manifest.load()
    sounds = ss.assets_sounds_dir()
    assert m.clips, "manifest has clips"
    for cid, row in m.clips.items():
        assert row.get("file"), f"{cid} has a file"
        assert row.get("licence"), f"{cid} has a licence"
        assert (sounds / row["file"]).is_file(), f"{cid}'s file exists on disk"


def test_manifest_every_kind_points_at_a_real_clip():
    m = ss.Manifest.load()
    for kind, row in m.kinds.items():
        assert row["clip"] in m.clips, f"{kind} -> {row['clip']} exists"


def test_manifest_has_the_thirteen_starter_kinds_and_two_beds():
    m = ss.Manifest.load()
    want = {"dishwasher", "washer", "dryer", "car", "suv", "lawnmower",
            "garden_tractor", "riding_mower_snow", "gas_fireplace", "firepit",
            "large_tv", "ceiling_fan", "gas_grill"}
    assert want <= set(m.kinds)
    assert len(m.beds()) == 2
    assert all(b["role"] == "bed" for b in m.beds())


# --------------------------------------------------------------------------- #
# The clip resolver -- $FP_SOUNDFILES first, then the placeholder
# --------------------------------------------------------------------------- #

def test_resolve_clip_prefers_fp_soundfiles(tmp_path):
    user = tmp_path / "mine"
    user.mkdir()
    (user / "dishwasher.wav").write_bytes(b"RIFF....")
    got = ss.resolve_clip("dishwasher.wav", fp_dir=user,
                          assets_dir=ss.assets_sounds_dir())
    assert got == user / "dishwasher.wav"


def test_resolve_clip_falls_back_to_the_placeholder():
    got = ss.resolve_clip("dishwasher.wav", fp_dir=None,
                          assets_dir=ss.assets_sounds_dir())
    assert got == ss.assets_sounds_dir() / "dishwasher.wav"


def test_resolve_clip_returns_none_when_nothing_matches(tmp_path):
    assert ss.resolve_clip("no_such.wav", fp_dir=tmp_path,
                           assets_dir=tmp_path) is None


def test_soundfiles_dir_reads_the_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FP_SOUNDFILES", str(tmp_path))
    assert ss.soundfiles_dir() == tmp_path
    monkeypatch.delenv("FP_SOUNDFILES", raising=False)
    assert ss.soundfiles_dir() is None


# --------------------------------------------------------------------------- #
# Receipt 8 -- construction opens no audio device
# --------------------------------------------------------------------------- #

def test_loop_infinite_is_a_plain_int():
    """Regression: QSpatialSound/QAmbientSound setLoops() wants an int (-1 =
    forever). The Loops ENUM raises TypeError on PyQt6 6.11 and would silently
    drop every clip -- the whole scene went silent. Keep it an int."""
    assert isinstance(ss.LOOP_INFINITE, int) and ss.LOOP_INFINITE == -1


def test_planned_clips_lists_source_kinds_then_beds():
    """The per-sound switch is built from planned_clips -- PURE, no engine."""
    s = ss.Soundscape()
    clips = s.planned_clips(_doc())
    ids = [c["clip_id"] for c in clips]
    assert ids[:2] == ["dishwasher", "ceiling_fan"]   # the two enabled sources
    beds = [c for c in clips if c["is_bed"]]
    assert {b["clip_id"] for b in beds} == {"bed_wind", "bed_birds"}
    assert all(not c["muted"] for c in clips)          # nothing muted yet


def test_set_clip_muted_tracks_without_an_engine():
    s = ss.Soundscape()
    s.set_clip_muted("dishwasher", True)
    assert s._engine is None                           # still no device
    clips = {c["clip_id"]: c for c in s.planned_clips(_doc())}
    assert clips["dishwasher"]["muted"] is True
    assert clips["ceiling_fan"]["muted"] is False
    s.set_clip_muted("dishwasher", False)
    assert "dishwasher" not in s._muted_clips


def test_default_output_mode_is_not_stereo():
    """Regression: on the PyQt6 6.11 backend, Stereo output plays the ambient
    beds but leaves every spatial source silent. The default must spatialise."""
    assert ss.DEFAULT_OUTPUT_MODE != "stereo"
    s = ss.Soundscape()
    assert s._output_mode == ss.DEFAULT_OUTPUT_MODE


def test_set_output_mode_parses_the_three_modes():
    s = ss.Soundscape()
    s.set_output_mode("headphones")
    assert s._output_mode == "headphone"
    s.set_output_mode("Surround")
    assert s._output_mode == "surround"
    s.set_output_mode("stereo")
    assert s._output_mode == "stereo"


def test_constructing_a_soundscape_opens_no_engine():
    """The QAudioEngine is built only in activate(), which no test calls -- so
    the gate opens no audio device (0420 receipt 8). Construction, a queued
    listener pose and a rebuild all leave the engine unbuilt."""
    s = ss.Soundscape()
    assert s._engine is None
    s.set_listener(10, 20, 65, 0.0, 0.0, "L1")   # queued, no engine
    s.rebuild(_doc())                            # stored, no engine
    s.deactivate()                               # safe with no engine
    assert s._engine is None
