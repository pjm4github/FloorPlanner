# 0420 — ruling: the soundscape, stage S1. Looping sounds placed on the plan, heard from the walk camera, on while the view is captured. AMBER. Code builds it.

2026-12-05 (15:10 local), reviewer session. Read: `main` at `9d28aac` (0418
merged), `viewer/fp3dq.py` (`plan_to_qml_pose`, `WalkBridge`,
`set_walk_callbacks`), `mainwindow.py:1511-1523`, the furnishing ids, the
venv's PyQt6 6.11.0 files. **Numbered 0420 because Code's tree carries
uncommitted 3c work that already names 0419.** Nothing here rules on 3c.
**Start after 3c lands**; do not mix the two on one branch.

## 1. What Patrick brought, and what it changes

A design note from another session of his (2026-12-05): use Qt's own spatial
audio module, one persistent audio scene, paused and resumed with the camera.
He asked for it to go into the soundscape plan. It is adopted, with the
corrections in §2.

Against 0415: this is that ruling's stage 3 ("first sounds"), brought forward.
**It does not wait for the avatar** (0415 stage 1 is ruled and not built).
0415 recorded *"the ears are on the avatar"*. Here the ears are on the walk
camera, because the walk camera is what exists and is where he asked for it.
**R3 keeps one listener-pose entry point so the avatar can drive it later.
If Patrick wants the ears held for the avatar, he says so and S1 waits.**

Stages: **S1** engine, clip library, sources, outdoor beds, on/off with
capture. **S2** walls muffle, indoors against outdoors, room reverb.
**S3** random one-shots (thunder, voices, a dog), day/night beds from the
0418 sky. **This ruling orders S1 only. S2 and S3 are RED until ruled**; §5
records their design so it is not lost.

## 2. The note, checked against this repository

I ran nothing. These are from the files.

| The note says | Here |
|---|---|
| "Confirm the PyQt6 import works" | `QtSpatialAudio.pyd` and `Qt6SpatialAudio.dll` are in the venv at the pinned 6.11.0. Every call in the sketch is in `QtSpatialAudio.pyi`. **No new dependency.** Not imported or played by me: receipt 1. |
| Listener "moved with the camera every frame" | Not from QML and not per frame. From the deferred walk path (`WalkBridge._flush` → the step callback), the 0328 C2 rule. |
| Positions in centimetres, converted at a boundary | No second conversion. Listener and sources use the **`plan_to_qml_pose` frame**: plan inches, recentred, y up. The engine is told the unit once (`setDistanceScale`; 2.54 if the Qt 6.11 page confirms centimetre = 1. **Code reads the page and cites it**). |
| "Check handedness with a test source to your left" | A named headless test (receipt 3), then Patrick's ear (check 2). |
| `activate()` on click, `deactivate()` on ESC, close, focus-out, hide | Capture and release already exist: `capture_cb` / `release_cb` at `mainwindow.py:1511`. Hook those. Report whether release already fires on window close, hide and focus loss; where it does not, make it. |
| Engine built in `__init__`, `Headphone` mode fixed | Built on first capture, never at app start. Output mode is a setting (R9). |
| WAVs "prepared offline" | The library and its manifest, R5–R7. |

## 3. The rules

**The engine**

- **R1 One module**, `floorplanner/soundscape.py`, in two layers. Pure and
  Qt-free: the source table from a plan, the pose mapping, the fade state
  machine. A thin Qt layer that owns `QAudioEngine`. The pure layer is tested
  with a fake engine.
- **R2 One persistent scene, paused, not stopped.** Capture: unpause, fade
  the master volume up. Release: fade down, then pause. A capture during the
  fade-out must not end paused. Fade length is one constant; start at 400 ms.
- **R3 One listener-pose function**, plan (x, y, eye height, heading, pitch)
  in, engine pose out, through `plan_to_qml_pose`. S1 calls it from the walk
  step only.
- **R4 It can never break the view.** No output device, the module fails to
  import, a clip is missing: the camera view works, silent, with ONE status
  line. Never a dialog, never an abort.

**The clip library**

- **R5 `assets/sounds/`, with a manifest** (`manifest.json`): id, file, role
  (`source` | `bed` | `oneshot`), loop, gain, cutoff distance, **origin and
  licence**. Sources are mono; beds are stereo. One sample rate, one format;
  Code proposes and says why.
- **R6 Where clips come from.** 0415 answer 4 stands: generated is allowed,
  and held in a library. A downloaded clip is allowed only with a licence
  that permits redistribution in this repository, recorded in its manifest
  row, with the author and the URL. **The clip-source list from Patrick's
  other session was not in what he pasted; Code does not guess one.** S1
  ships generated placeholders unless he supplies files.
- **R7 Loop seams.** A looped clip is prepared by a committed tool, not by
  hand, with a tail-to-head crossfade. Report the seam step per clip.
- **R8 Size.** Report the bytes added to the repository and to the package.
  Over 25 MB: stop and report before committing.

**What sounds**

- **R9 A table, kind → clip id**, in the manifest, each row with an
  `enabled` flag. Start with: `dishwasher`, `washer`, `dryer`, `car`, `suv`,
  `lawnmower`, `garden_tractor`, `riding_mower_snow`, `gas_fireplace`,
  `firepit`, `large_tv`, `ceiling_fan`, `gas_grill`. A kind not in the table
  is silent. Each placed furnishing of a listed kind is one looping source at
  its plan position, on its level's floor height plus a per-kind height.
  Output mode (headphone | stereo) is an app setting beside the walk
  controls; Code proposes the default, Patrick's ear decides.
- **R10 Beds.** Outdoor ambience as position-independent stereo beds. In S1
  they play at one level everywhere. **They are not yet quieter indoors.**
  Say so in the report.
- **R11 Nothing enters the plan.** No schema change, nothing in
  `design_document()`, nothing in the scenario file, nothing in any export.
  A per-furnishing on/off is not now.
- **R12 The walk camera view only.** Not the orbit popup, not the Dollhouse,
  not the pyqtgraph viewer. A plan change while the view is open rebuilds the
  source list; report how.
- **R13 No wall, floor or room effect in S1.** A dryer is heard through a
  wall as if the wall were not there. Distance and direction only.

## 4. Receipts wanted in the report

1. On his machine: the import, the engine started, the Qt and PyQt versions,
   the output device name, one clip heard.
2. The fade state machine on a fake clock and fake engine: capture, release,
   and capture-during-fade-out.
3. The mapping, as numbers: a source at plan-left of a listener facing
   plan-up lands on the listener's left; three points against
   `plan_to_qml_pose`.
4. Distance: the unit setting, the documentation line it rests on, and the
   gain measured at two distances.
5. R11 as a named test: the plan document identical before and after a
   captured, walked and released session.
6. Cost: one walk step with the sources live, on his Wiscaway plan, against
   the same step without. No mesh rebuild.
7. The manifest test (every file has a row, every row a file and a licence),
   R7's seam numbers, R8's bytes.
8. **The gate opens no audio device.** Name what guarantees it.
9. R4 shown: the view with the device absent or the module import forced to
   fail.

## 5. S2 and S3, recorded, not ordered

- Walls: count wall segments crossed in plan between listener and source and
  feed the source's occlusion setting; a level between them counts too.
  Whether a door or window opening counts is undecided.
- Indoors against outdoors: point-in-polygon of the camera against the
  footprint; beds crossfade down and duller inside.
- Reverb: one `QAudioRoom`, moved to the bounding box of the room the camera
  is in. The Qt room is a rectangle; an L-shaped room is approximated.
- One-shots: a timer with a random interval, a small pool per kind.
- Day and night beds from the 0418 `SkyState`.

## 6. Tier and Patrick's checks (one sitting, headphones on)

AMBER — the app makes sound for the first time. On a branch; gate; report at
the next free number; stop. Opus for the engine and the state machine, Sonnet
for the manifest, the table and the tests. His checks are the merge
condition:

1. Open a camera view on his plan and click in: the sound fades up. ESC: it
   fades out. Click in again: the loops carry on where they were, they do not
   restart together.
2. Stand with the dishwasher on his left: it is on the left. Turn round: it
   is on the right. Walk away: it gets quieter.
3. While captured, Alt-Tab away, then close the window: silence both times.
4. Walk outside: the outdoor bed is there. (Indoors it is the same level;
   that is S2.)
5. Open a plan with none of the listed furnishings: beds only, no message.
6. Switch headphone / stereo: say which should be the default.
