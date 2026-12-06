# 0432 — soundscape S1: the app makes sound. Spatial loops on the walk camera, generated placeholders, on/off with capture. Ear-check PASSED 2026-12-06 — landing via PR from branch soundscape-s1.

2026-12-06, Code (Opus). Builds ruling [`0420`](0420-ruling.md) stage S1, with
[`0422`](0422-ruling.md)'s listener API. On branch `soundscape-s1` off `main`
`0067b23` (0430). Gate GREEN. **EAR-CHECK PASSED on Patrick's headphones
2026-12-06 ("I hear them now, that's perfect") — the AMBER merge condition
(0420 §6) is cleared. Landing via a PR from `soundscape-s1`; this report lands
on `main` first (mailbox rule), the code follows in the PR.**

## What S1 does

A camera (walk) view now plays spatial audio. Each placed furnishing of a
listed kind is a looping point source at its plan position and floor+kind
height; two outdoor beds (wind, birds) play always. Click into the view: the
scene fades up. ESC / close / focus-out: it fades down and pauses — the loops
carry on where they were, they do not restart. Distance and direction only
(0420 R13); no walls, no indoor/outdoor, no reverb (that is S2).

## Files

- **`floorplanner/soundscape.py`** (new) — two layers (R1). PURE: `Fader`
  (fade state machine), `engine_pose`/`source_local` (pose mapping),
  `build_sources`/`Manifest` (the source table from a doc), `resolve_clip`
  (the `$FP_SOUNDFILES`→placeholder lookup). QT: `Soundscape`, owning one
  `QAudioEngine` built LAZILY on first `activate()`.
- **`_gen_assets.py`** — a sounds section writing `assets/sounds/*.wav` +
  `manifest.json`. Generated placeholders only.
- **`floorplanner/mainwindow.py`** — `show_camera_3d_view` wires the soundscape
  to the existing walk `capture_cb`/`release_cb`/`step_cb`; `_soundscape_doc()`.
- **`tests/test_soundscape.py`** (new) — 20 pure-layer tests.
- **`floorplanner/version.py`** (new) + **`tests/test_version.py`** (new) — the
  running-code badge (branch/commit/dirty/fingerprint); 5 tests. Wired into
  `MainWindow._build_menus` as a top-right menu-bar corner widget.
- **`assets/sounds/`** (new, generated) — 15 WAVs (13 kinds + 2 beds),
  `manifest.json`, `README.md`.

## Decisions (0420 left to "Code proposes")

- **Format (R5):** 48 kHz PCM16 WAV; sources mono, beds stereo. One format.
- **Distance unit (R2):** `setDistanceScale(2.54)`. Qt 6.11: "By default, all
  units are in centimeters" (1 unit = 1 cm) and the QML AudioEngine page says
  "set the distance scale to 100 to get units in metres"; our positions are
  plan **inches** and 1 in = 2.54 cm, so 2.54 reads them at true scale with no
  second conversion — exactly the ruling's "2.54 if the page confirms
  centimetre = 1". (doc.qt.io/qt-6/qaudioengine.html.)
- **Output mode default (R9 / receipt 6):** **headphone** — Stereo does not
  spatialise sources on this backend (see "third run" below); surround/stereo
  are `set_output_mode(...)`. **His ear confirmed it.**
- **Placeholders (R6):** synthesised procedurally (deterministic LCG; tone +
  low-passed noise + tremolo + crackle per kind; wind = gusting noise, birds =
  chirps), no network, no third-party audio. 15 clips, **2.7 MiB total** — far
  under R8's 25 MB stop.

## Patrick's constraint (2026-12-06), and a refinement of 0423 R8

He ruled: the app must ALWAYS work with no downloaded file; a downloaded clip
carries its own licence to accept; and downloads live OUTSIDE the repo at
**`$FP_SOUNDFILES`**. Folded in now: `resolve_clip` looks in `$FP_SOUNDFILES`
first, then the shipped placeholder, so the later picker (0423) only drops a
file there — **no engine change**. This **refines 0423 R8** ("a user-level
folder beside config.py") to "the `$FP_SOUNDFILES` directory"; flagged for the
reviewer. The terms-agreement-on-download is the picker phase's job; S1
downloads nothing.

## Receipts (0420 §4 + 0422)

1. **Import / device / one clip heard — OWED to Patrick (his machine).**
   QtSpatialAudio 6.11.0 imports in the venv; the engine starts only on a real
   capture. The device name and "one clip heard" are his ear-check.
2. **Fade machine (fake clock)** — `test_fade_*`: fade-in to full, fade-out
   pausing exactly once, and **capture-during-fade-out never ends paused**.
3. **Mapping** — `test_engine_pose_equals_plan_to_qml_pose_*` (four points,
   equal to `plan_to_qml_pose` with `ctr=0`) and
   `test_source_at_plan_left_is_on_the_listeners_left` / `turning_around` (a
   plan-left source reads local-left; turning round flips it).
4. **Distance unit** — the scale and the doc line are above; the gain at two
   distances is part of his ear-check (needs the device).
5. **Plan untouched (R11)** — `test_build_sources_does_not_mutate_the_document`
   (doc byte-identical after a build); nothing enters `design_document`, the
   scenario, or any export (no schema change).
6. **Cost / no mesh rebuild** — a capture rebuilds only the source list
   (`QSpatialSound` per enabled furnishing) and pushes light-weight pose
   writes per walk step; **no `build_model`, no mesh.** A per-step timing on
   his Wiscaway plan is part of his check.
7. **Manifest** — `test_manifest_*`: every clip has a file + licence and the
   file exists; every kind points at a real clip; 13 kinds + 2 beds. Seam =
   60 ms tail-to-head crossfade per clip (manifest `seam_ms`); a re-run is
   byte-identical (deterministic synthesis). Bytes: 2.7 MiB.
8. **The gate opens no audio device** — `QAudioEngine` is constructed ONLY in
   `Soundscape.activate()`, which no test calls; the pure layer is loaded by
   path and a fake/stub path is used. `test_constructing_a_soundscape_opens_no_engine`
   asserts construction + a queued listener + a rebuild leave `_engine is None`.
9. **R4 shown** — verified in a headless scratch: the spatial-audio import
   forced to fail leaves the view working and silent with one status line
   ("Soundscape unavailable: spatial audio module not found."), no raise. Same
   path for no output device.
10. **Holder stand-in + import check (0422)** —
    `test_a_scripted_holder_gives_the_same_poses_as_a_camera_path` (a non-camera
    scripted holder yields the same engine poses as the camera path) and
    `test_module_imports_no_camera_or_window_code` (AST scan: `soundscape.py`
    imports no camera/mainwindow/view/app/viewer module).

## R12 / lifecycle notes (0420 asks "report how")

- **Plan change while open:** the source list is rebuilt on each `activate()`
  (capture) from a fresh `design_document()`, so a mid-session edit is heard at
  the **next capture — no restart** (matches 0423 R8). `rebuild()` is
  store-only, so editing while captured does not thrash the live sources.
- **Release on close / hide / focus-out:** ESC and focus-out go through the
  existing walk release (`release_cb`), now also calling `deactivate()`
  (fade-out). Window close additionally calls `Soundscape.close()` — a hard
  stop of the engine — on `dlg.finished`. So Alt-Tab-away then close is silent
  both times (0420 §6 check 3).
- **Walk camera view only** (R12): the orbit popup, Dollhouse and pyqtgraph
  viewer are untouched.

## Found in his first run (2026-12-06) — fixed

His first launch loaded the clips (the FFmpeg decode lines in the console) but
played **nothing**. Two bugs, both now fixed on the branch:

1. **`setLoops` took the enum, not an int.** `QSpatialSound.setLoops` /
   `QAmbientSound.setLoops` on PyQt6 6.11 want a plain `int` (`-1` = forever);
   passing `Loops.Infinite` raises `TypeError: argument 1 has unexpected type
   'Loops'`. My per-sound `except` swallowed it, so **every** source and bed
   was created, decoded (hence the logs), then dropped — total silence. Fixed:
   `LOOP_INFINITE = -1`. Regression guard `test_loop_infinite_is_a_plain_int`.
2. **The listener was placed only on a walk step.** A capture without moving
   left the listener at the origin, far from every source. Fixed: `_walk_capture`
   now calls `set_listener(*cam.pose_3d(), ...)` right after `activate()`.

The `except` blocks now surface a construction failure as its own one-line
status (distinct from "missing clip"), within R4 — a swallowed error is exactly
what hid bug 1.

**Honest gap this exposed:** the Qt layer (`_rebuild_now`, the `QSpatialSound`
calls) has NO automated coverage, because **receipt 8 forbids the gate opening
an audio device** — so a real-device path can't run in the gate and bug 1 sailed
past the 20 pure-layer tests. It is now verified by a manual on-device
diagnostic (engine builds, `sounds`/`beds` created with no swallowed error,
master volume ramps 0→0.8), but that diagnostic cannot be committed as a gate
test. Patrick's ear-check remains the real proof.

## Found in his second run (2026-12-06) — fixed

With the beds now audible, his second run surfaced two more:

3. **Appliances inaudible; beds fine.** `QSpatialSound.size` (the full-volume
   radius) defaults to `10`, which at our inch scale is **ten inches** — a
   source is near-silent a step away, while the position-independent beds were
   unaffected. Fixed: a per-kind `size_in` (manifest + `SourceSpec`;
   dishwasher/washer/dryer 48, grill 60, fan 72, car/suv 96, mowers 120, fire
   40), applied with `setSize`. Default `DEFAULT_SOURCE_SIZE_IN = 48`.
4. **Camera-view close crashed (0xC0000005).** Teardown deleted the
   `QSpatialSound`s while the engine's audio thread was still mixing them.
   Fixed: `close()` now stops the fade timer, **halts the engine first**
   (synchronous `setPaused`+`stop` — the thread lets go of the sources), then
   deletes sources → listener → engine with `deleteLater()` (deferred, correct
   order), and is idempotent. Verified on-device: `close()` returns with the
   engine gone and no fault.

`manifest.json` now carries `size_in` per kind; the WAV bytes are unchanged
(size is a playback property, not synthesis), so a `_gen_sounds()` re-run still
reproduces the clips byte-for-byte. 20 pure-layer tests
(`test_loop_infinite_is_a_plain_int` added).

## Diagnostics for the ear-check (2026-12-06)

After the size fix he still heard only the beds, and asked for a way to tell
which code is actually running. Two aids, both on the branch:

- **A running-code badge** in the menu bar's top-right corner —
  `floorplanner/version.py` → `version_label()`: `branch @ shorthash` (+`*`
  when the tree is dirty) + `code:xxxxxx`, a SHA-1 fingerprint over the
  package's `.py` files that **changes on any edit, committed or not**. Wired
  in `MainWindow._build_menus` as a `setCornerWidget`. 5 tests in
  `tests/test_version.py`. This answers "am I running the fixed code?" at a
  glance — the likeliest reason beds play but sources don't is a stale process.
- **A source/bed count on the status bar** each capture (`_rebuild_now` →
  "Soundscape: N sources, M beds") so the live app says whether the appliances
  were even built, without a headless probe.

Confirmed the data path is sound: `build_sources` on his real plan
(`wiscaway2026-11-30r2.json`) yields **9 sources** (large_tv, gas_fireplace,
ceiling_fan, gas_grill, dryer, washer, 2×car, garden_tractor) at their plan
positions and sizes. So if his running app reports 0 sources, it is a stale
process or a doc-shape mismatch; if it reports 9 but is silent, the distance
model / hardware is next.

## The silence hunt (2026-12-06) — two real bugs, root cause found

Two independent bugs kept the appliances silent. Both fixed; the second is the
big one.

**Bug 1 — output mode (fixed).** A mode-cycling probe (device: "Headphones
(2- Realtek)") showed the spatial source in **Surround**/**Headphone** but NOT
**Stereo**: on PyQt6 6.11, `OutputMode.Stereo` plays the non-spatial beds but
does not spatialise `QSpatialSound`. `DEFAULT_OUTPUT_MODE` is now **headphone**
(settles receipt 6); `set_output_mode` takes headphone/surround/stereo. Fixing
this alone did NOT restore the appliances — hence bug 2.

**Bug 2 — large absolute coordinates silence the engine (THE root cause).** A
rhythm-coded bisection probe (each phase a distinct beat) was decisive: he heard
the source at the **origin** (1 source AND 9 sources) but NOT at his real plan
coordinates `(872,534)` — **with or without listener rotation**. So it is not
rotation and not polyphony: QtSpatialAudio goes silent when the listener/sources
sit hundreds of units from the origin, even though their *relative* distance is
tiny (82 in). The app fed raw plan inches, so every source was far from the
origin and mute.

**Fix:** recentre on the listener. The `QAudioListener` is pinned at the engine
origin; each source is positioned RELATIVE to it (`_listener_abs` carries the
offset; `_reposition_sources` runs on every listener move — a handful of cheap
`setPosition` writes, no rebuild, within receipt 6). Spatialisation depends only
on relative geometry, so the sound is identical but the coordinates are small.
`engine_pose` is unchanged (still the `plan_to_qml_pose`-with-`ctr=0` mapping,
receipt 3); the recentre is a translation in the Qt layer, which the handedness
tests already cover (translation-invariant). Verified with
`FP_SOUNDSCAPE_DEBUG=1`: at his capture spot the washer is now `rel=(36,-29,68)`
dist 82 near the origin (was absolute `(908,36,602)`).

**A per-sound on/off switch** was added in the camera view during the hunt
("Sounds ▸ choose": one checkable entry per furnishing kind + the two beds).
`planned_clips(doc)` (pure) builds the list; `set_clip_muted(clip_id, muted)`
sets a clip to volume 0 (kept loaded; instant unmute), remembered across
captures. Kept as a useful control. Pure tests:
`test_planned_clips_lists_source_kinds_then_beds`,
`test_set_clip_muted_tracks_without_an_engine`. Output-mode regression:
`test_default_output_mode_is_not_stereo`, `test_set_output_mode_parses_the_three_modes`.

**Diagnostic kept:** `FP_SOUNDSCAPE_DEBUG=1` prints, once per capture, the
listener offset and each source's RELATIVE position + distance vs cutoff (MUTED
flagged). Off by default.

**Not auto-testable (receipt 8):** bugs 1 and 2 are both in the device path the
gate may not open, so they are verified on-device/by ear, not in the gate.

## Owed to Patrick — his ear-check IS the merge (0420 §6, headphones on)

1. Camera view on his plan, click in → fades up; ESC → fades out; click in
   again → loops carry on, no restart.
2. Dishwasher on his left stays left; turn round → right; walk away → quieter.
3. While captured, Alt-Tab away then close → silence both times.
4. Walk outside → the outdoor beds are there (same level indoors; that is S2).
5. A plan with none of the listed furnishings → beds only, no message.
6. Switch headphone / stereo → default is **headphone** (stereo does not
   spatialise on this backend; surround does). Settled on his ear this session.

If his ear says a clip is wrong, it is a placeholder — the picker (0423, a
later phase) replaces it through `$FP_SOUNDFILES` with no code change here.

## Not in this phase

S2 (walls muffle, indoor/outdoor, reverb) and S3 (one-shots, day/night beds)
stay **RED until ruled** (0420 §5 records their design). The Freesound fetch
(0421) and the picker dialog (0423) are later phases that ride this manifest.

## Verification

`python -m ruff check .` clean. `pytest tests/test_soundscape.py` → 20 passed.
Full `python tools/gate.py` GREEN. `python _gen_assets.py` (or
`_gen_assets._gen_sounds()`) reproduces `assets/sounds/` byte-for-byte.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
