# 0430 — right-click light toggle relights in place (no whole-model rebuild); wait cursor on 3D-view open. LANDED.

2026-12-06, Code (Opus). His report: the right-click toggle in the 3D view and
camera view "works but it is slow"; and opening a 3D view has "a 4 to 5 second
delay before anything happens." On `main`, single commit, Qt-side perf. **GREEN.**

## What was slow, and why

A light toggle changes only WHICH fixtures emit — nothing geometric — yet every
one of the three 3D views rebuilt the entire model per right-click:
`_whole_plan_toggle` (modal 3D view + camera view) and `Plan3DWindow._toggle_room_lights`
(dollhouse) both called `reload_fn(build_model(doc))`.

Measured on the Wiscaway plan (`build_model(doc)`, warm, 3-run mean):

| path | time | note |
|---|---|---|
| full `build_model(doc)` (old toggle) | **~5195 ms** | + a full ~91k-triangle re-upload on top |
| roof clip alone | ~800 ms | one line of the above |
| lights-only build (mesh passes off) | **~80 ms** | same 42 lights |

So the "slow toggle" and the "4–5 s to open a view" are the **same cost** —
`build_model` on the whole plan — hit once per toggle and once per view open.

## The fix

**Toggle → relight, not rebuild.** New `fp3dq` body method `relight(lights)`:
rebuilds just the point/spot `LightEntry` lists from a fresh `model.lights`,
re-applies the nearest-camera budget (`select_nearest_lights` against the last
reported eye), and re-pushes `planPointLights`/`planSpotLights` via
`setContextProperty` — touching **no mesh**: no roof clip, no re-upload. This is
the same instant path the light budget already used on orbit (`_apply_light_eye`).

The toggle feeds it a lights-only model:
`build_model(doc, furnishings=True, floors=False, openings=False, roofs=False, ceilings=False)`
— identical lights (42 == 42 vs the full build), but skips the roof clip and the
floor/ceiling/opening meshes. End-to-end toggle (build + push + settle+render)
measured **~0.12 s**, down from ~5 s + the mesh upload.

All three views use it (`relight` preferred, old `reload(build_model(doc))` kept
as a fallback when a body has no `relight`). The dollhouse still sets
`self._last_key` so the 700 ms debounced auto-rebuild the `apply_params` change
arms — a widget swap that **resets the orbit to the home view** — short-circuits.

**KNOWN LIMIT (documented in `relight`'s docstring and the snapshot row).** A
toggled fixture's lens-glow is a MATERIAL (`light_emit` when on, `sheen_matte`
when off, per 0426) baked into the furnishing mesh, which `relight` does not
rebuild. So after toggling a room OFF, its ceiling lens discs keep whatever glow
they had at the last FULL build until the next full rebuild; the room light
(the point/spot source) itself goes dark instantly. The source is the thing the
user is toggling; the lens is a small cosmetic lag. A lens-accurate update would
need the furnishing meshes re-uploaded (they live in the merged `planMeshes`,
which also carries the roofs a lights-only build drops) — deferred unless the
disc-in-a-dark-room reads wrong to him.

**Startup → wait cursor.** The ~5 s is `build_model` on the GUI thread with no
visible sign. New module-level `_busy_cursor()` context manager (WAIT cursor,
restored in `finally`, no-op without a QApplication) now wraps every 3D-view
build: `Plan3DWindow._rebuild`, `show_3d_view` + the body build in `_open_plan_3d`,
and `show_camera_3d_view` + its body build. (It does NOT wrap the modal `exec()`
or the camera `show()`, so the cursor is normal once the view is up.)

## Files

- `floorplanner/viewer/fp3dq.py` — `relight(lights)` body method (`w.relight`).
- `floorplanner/mainwindow.py` — `_busy_cursor()` CM; `_whole_plan_toggle` and
  `Plan3DWindow._toggle_room_lights` go through `relight`; wait cursor on the
  three view builds.
- `tests/test_room_light_toggle_0426.py` — stub gains `relight` (+ `_fake_model`
  with `.lights`); 5 tests re-aimed from counting `reload` to counting `relight`.

ruff clean; full gate GREEN.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
