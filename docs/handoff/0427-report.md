# 0427 — right-click a room in the 3D view to toggle its lights. AMBER (his live check).

2026-12-05, Code (Opus). His ask, after [`0426`](0426-report.md): "put up a right
click feature on the 3D view that turns on/off lights," scope = **"the room you
click,"** plus: "when the user clicks a room and there are no more spots left in
the rendering engine, the farthest room lights should be shut off." On `main`,
single commit, built on 0426's `on` flag. **AMBER -- needs his LIVE check (a real
right-click + GPU pick can't be driven headless; the Python path, the coordinate
inverse and the room flip ARE unit-tested).**

## What it does

RIGHT-CLICK a room in any 3D view -> every light fixture in that room toggles.
One switch for the room: if anything in it is lit, the room goes dark; else it
lights. Right button only, so the orbit controller (left-drag + wheel) and the
walk capture (left-click) are untouched.

## The path (all existing seams)

1. `scene.qml`: the plan meshes are now `pickable`; a `MouseArea` (RightButton)
   over the view calls `view.pick(x, y)` -> the nearest surface's world
   `scenePosition`, handed to a new `roomLights` bridge. Guarded by `typeof`, so
   a view the app did not wire (CLI, a shot) just ignores the click.
2. `fp3dq.RoomLightToggle`: inverts the recentre + z-up->y-up remap back to a
   plan point (`px = qx + ctr[0]`, `py = qz - ctr[1]`, the exact inverse of
   `_light_to_qml`) and hands `(px, py)` to the app. Inert without a callback.
3. `mainwindow.MainWindow._flip_room_lights_at(px, py, floors)`: the SHARED core
   -- finds the room holding the point (smallest-area match, the `_owning_room`
   rule; `floors` limits the floor search), collects its light-bearing fixtures
   (`preset_for(kind)["type"]` in light/mirror, or model ceiling_fan/firepit) and
   flips each with the editor's own path -- `st = it.draft_state();
   st["on"] = target; it.apply_params(st)`. Returns whether anything changed.

### All THREE 3D views, not just the dollhouse

He reported it working in the Dollhouse view and asked for the other two. All
three now wire `on_toggle_room`; each owns its own refresh after the shared flip:
- **Dollhouse** (`Plan3DWindow`, modeless, one floor): `floors={shown floor}`;
  reloads in place and marks `_last_key` current so the debounced auto-rebuild
  (which the edit arms) short-circuits instead of resetting the orbit.
- **3D view** (`_open_plan_3d`, modal, whole building): `floors=None` (searches
  every floor); `_whole_plan_toggle` rebuilds `build_model(doc)` and reloads in
  place. This view WAS read-only by construction; a light toggle is now the one
  edit it makes (the dirty flag moving is correct -- the plan changed).
- **3D view from here** (`show_camera_3d_view`, first-person, follows a camera):
  `floors={camera's floor}`; same whole-plan toggle + in-place reload, so the
  live pose is kept.

A deferred `_hold`/`get_body` closure lets each toggle reach the body built on
the next line. CAVEAT (whole-building views): with no pick height the room lookup
is by (x, y) alone, so in the rare case of rooms stacked across floors the modal
view can resolve to the wrong floor's room; the camera view avoids it by confining
to the camera's floor. A height-aware floor pick is a small follow-up if needed.

### Reload, not rebuild -- the camera is preserved

`apply_params` fires `scene.changed`, which normally arms the 700 ms auto-rebuild
-- a WIDGET SWAP that resets the orbit to the home view, jarring for a light
click. Instead the toggle reloads the mesh IN PLACE (`body.reload(model)`, the
near-wall-cut path) and sets `_last_key` to the new document, so the debounced
rebuild short-circuits rather than resetting. The orbit stays where he left it.

## The "farthest room shut off" rule -- handled by 0426's budget

I did NOT add a second eviction mechanism. 0426's nearest-camera budget already
IS the farthest-first eviction: you right-click a room you are LOOKING at (so it
is near the camera), lighting it puts it in the nearest-12, and the farthest lit
room drops out of the render on its own -- NON-destructively (it re-lights when he
turns to face it, rather than being permanently switched off). After the in-place
reload the budget re-picks against the live camera eye, so the clicked room is in
and the far one is out. **If he would rather the farthest room's `on` actually
flip off (persistent), that is a small follow-up -- flagged for his call.**

## Tests

- `tests/test_viewer_lights.py`: the `RoomLightToggle` coordinate inverse
  (forward-through-`_to_qt3d`-then-back round-trips to the plan point), and the
  bridge is inert without a callback.
- `tests/test_room_light_toggle_0426.py` (new): with the Qt Quick 3D body
  stubbed -- a right-click at a room centre switches its light off then on and
  reloads IN PLACE each time; a click outside every room changes nothing and does
  not reload; a non-light furnishing in the room is left alone (no `on` key). Plus
  the shared `_flip_room_lights_at` (whole-building search, miss returns False) and
  the `_whole_plan_toggle` closure (flips then reloads; a miss does neither).

Full gate GREEN. `scene.qml` still loads + renders the real plan (smoke-checked);
the camera/modal view construction tests (`test_camera_phase2`, `test_viewer_popup`,
`test_selection`, `test_load_path`) all still pass with the new wiring.

## His check

In EACH 3D view -- Dollhouse, 3D view, and 3D view from here -- RIGHT-CLICK a room:
its ceiling lights go dark (or come on) and the view should NOT jump. Across the
house, lighting a near room drops the far one from the render (the budget). The
dollhouse path he has already confirmed; this adds the other two. If a click lands
in the wrong room (stacked floors in the modal view), or he wants the far room's
`on` to flip off persistently, say so and I will adjust before this lands.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
