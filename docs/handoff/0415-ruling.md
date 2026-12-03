# 0415 — ruling: the avatar, stage 1. A sphere that walks a path of waypoints in the 3D view, and a scenario file that holds the path. AMBER. Code builds it.

2026-12-03 (16:25 local), reviewer session. Read: `main` at `5a4405e` (gate GREEN, 2988),
`fp3dq.py`, `scene.qml`, `cameras.py`, the packaged v6 schema, the venv's
PyQt6 6.11 modules. **Numbered 0415 because Code's tree already carries work
labelled 0414** (the site address fields, uncommitted when this was written).
Nothing here rules on 0412–0414.

## 1. What Patrick decided, 2026-12-03

The feature is his: an avatar that moves through the house in the 3D view,
which later makes and hears sounds, and later still is a first-person player.
Five stages, order approved (*"The suggested order looks good"*):
1 avatar visible and movable · 2 routes through doors, sit and stand ·
3 first sounds · 4 walls muffle, outdoors · 5 first person.

His four answers:

1. *"save the routes in a new scenario file. Make the scenario file use some
   existing open source format is possible and keep it in json format."*
2. Waypoints, *"entered by clicking on the plan point by point or by use the
   3D view from the camera where there is a button that logs a waypoint"*;
   then *"Save Scenario"* and *"Open Scenario"*; *"the scenario needs to be
   matched to the plan."*
3. *"the ears are on the avatar (eyes can be form above or from the avatar)."*
4. *"We can generate some initial clips but it should be held in a libray."*

**This ruling orders stage 1 only. Stages 2–5 are RED until ruled.** Answers 3
and 4 are recorded so they are not lost: the listener rides the avatar; clips
are generated and live in a library under `assets/`, built by a generator, as
everything under `assets/` is.

## 2. The scenario file

- **R1 A separate JSON file.** The plan file and the v6 schema are not
  touched. Nothing of the avatar or the path enters `design_document()`.
- **R2 The format is OGC Moving Features JSON, Prism encoding** (OGC
  19-045r3): a MovingFeatureCollection, one feature per avatar, a
  `temporalGeometry` of type `MovingPoint` with `coordinates` (the
  waypoints), `datetimes` and `interpolation: "Linear"`. Not the Trajectory
  encoding, which is fixed to WGS 84. **I read the standard through a
  summary. Code reads the standard itself** and reports against its clauses.
- **R3 Coordinates are plan inches, x right, y down**, as in the plan,
  declared in `crs` as a named local frame. Not latitude and longitude. (The
  0412 site datum makes a WGS 84 export possible later. Not now.)
- **R4 Times.** The standard wants a time for every point. Derive them from
  path length at one walking speed, stored in the file; the clock starts at
  zero. Code proposes the default speed (a constant, in one place). Report how
  a relative clock is declared (`trs`), or, if the standard has no way, say
  exactly what was written instead.
- **R5 One foreign member.** What the standard has no member for goes in one
  top-level `floorplanner` object: `format: "floorplanner-scenario"`,
  `version: 1`, the plan match (R6), the walking speed. Per-avatar facts
  (name, level, sphere size) go in the feature's `properties`. No other
  invented keys.
- **R6 Plan match.** Written at save: the plan's file name (no path) and a
  sha256 of the canonical `snapshot()`. At open: no plan open — refused, with
  a message. Hash equal — opens silently. Hash differs — opens, with ONE
  warning listing what no longer fits (a level gone, a waypoint off the
  canvas). **It never aborts.** Headless: `interactive=False`, findings on a
  list.
- **R7 A JSON Schema for the scenario file**, packaged beside the design
  schema, and a test that every committed scenario validates. I found none
  published by the standard; ours is the check.
- **R8 Round trip.** Save, open, save: the same bytes.
- **R9 Where it lives.** A user's scenario follows the plan-file tiers
  (Working agreement, "WHERE A PLAN FILE GOES") and is never committed. One
  fixture pair, plan and scenario, is committed for the tests.

## 3. The avatar and the path

- **R10 On the plan.** A Waypoint tool: click by click on the active floor;
  a waypoint can be dragged and deleted. The path draws as a numbered
  polyline, the avatar as a circle with a heading tick. Stage 1 is one
  avatar and one level per path; a click on another floor is refused with a
  status line. (The file already allows several avatars.)
- **R11 From the 3D camera view.** A "Log waypoint" button appends the
  camera's current plan position to the same list.
- **R12 In 3D.** A sphere, in the Qt Quick 3D view only (`fp3dq.py`,
  `scene.qml`), in both the orbit popup and the camera view. Not in the
  pyqtgraph viewer. Size and height are constants: start at 24 in across,
  centre 48 in above the floor. Patrick's look decides.
- **R13 Play, Pause, Stop.** Straight lines between waypoints. **No collision
  and no route finding: it passes through a wall if the path does.** That is
  stage 2.
- **R14 Moving the avatar must not rebuild the 3D model.** Measure the cost
  of one tick on his Wiscaway plan.
- **R15 Commands.** New Scenario, Open Scenario…, Save Scenario, Save
  Scenario As…. The scenario has its own unsaved flag and never dirties the
  plan.
- **R16 Exports.** The scenario is in no PDF, DXF or OBJ export.

## 4. Receipts wanted in the report

1. The committed example scenario, and a table of each member against the
   standard's clause — **and every place the standard was bent, named.**
2. R1 and R8 as named tests: the plan document identical before and after a
   scenario is built, played and saved; the scenario byte-identical on
   re-save.
3. Position: for three plan points, the sphere's QML position against
   `plan_to_qml_pose` — the numbers.
4. Timing: a path of known length plays in length ÷ speed, on a fake clock.
5. R14's numbers, with the plan named.
6. R16: a test for PDF; a sentence each for DXF and OBJ.

## 5. Tier and Patrick's checks (one sitting)

AMBER — a new tool, new commands, a new file. On a branch; gate; report at
the next free number; stop. Opus. His checks are the merge condition:

1. On his own plan, click a path through three rooms and Play; watch it from
   the orbit view.
2. Open a camera view, walk, log three waypoints, Play.
3. Save Scenario, close the app, open the plan, Open Scenario: the path is
   back.
4. Change the plan and save it, then Open Scenario: one warning, and the
   scenario still opens.
