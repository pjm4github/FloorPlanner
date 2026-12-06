# 0426 — a per-fixture light ON/OFF switch, and a nearest-camera light budget so overhead lights actually illuminate. LANDED.

2026-12-05, Code (Opus). His report, with app screenshots: "fix the lighting so
that each fixture has an ON/OFF capability. The table lamps and the bathroom
vanity mirrors have the capability but the overhead lighting doesnt seem to turn
on -- its always dark." Diagnosis: the overheads are not broken; the house has
**48 light emitters** and Qt Quick 3D renders **at most ~15 lights at once**
(minus our three directional lights ≈ 12 slots), so most overheads were silently
dropped by the renderer. He chose **"light the room you view"** for the cap. On
`main`, single commit; builds on [`0425`](0425-report.md). **AMBER -- his check
below.** NEXT: a 3D right-click that toggles the clicked room's lights (§5).

## 1. The ON/OFF switch (every light-bearing fixture)

A master **`on`** flag (default True) in the parametric state, honoured by EVERY
light-bearing kind -- flush/recessed/pendant/linear/sconce lights, lit mirrors,
the ceiling-fan light kit, the under-cabinet strip, the firepit. `cabinet_geometry`:
- `light_source` returns None at the top when `not on` -- no illumination.
- `resolve_materials` turns the lens into a pale unlit diffuser (`sheen_matte#d8d8d2`)
  and the firepit flame to `fp_firebox` when off, so a switched-off fixture does
  NOT glow.

It is separate from `lumens` (which survives a switch-off, so turning back on is
a flip, not a re-type) and from the per-kind feature controls (`light_style`,
`light`, `lit`). An **On** checkbox rides the light, mirror and fan editors
(`cabinets.py`), the fixture summaries read "(off)", and it is declared in the v6
schema (`$defs/cabinet_state.on`; written only when off, so a clean plan is
byte-identical). Regression tests in `tests/test_island_and_lights.py` (the
master switch drops the source and the glow across the light kinds, the mirror
and the fan kit).

## 2. The nearest-camera light budget (the real fix for "always dark")

`fp3dq` now keeps, when a plan overruns the cap, only the **`LIGHT_BUDGET` (12)**
fixtures NEAREST THE CAMERA, re-picked live as the view moves -- so the room you
look at is the one that lights. `select_nearest_lights(point, spot, eye, budget)`
is a pure function (the <=budget case returns every light, so a small plan is
unchanged and nothing is dropped); it is unit-tested in `tests/test_viewer_lights.py`.

The live wiring, modelled on the walk/orbit bridges: `scene.qml` reports the
ACTIVE camera's `scenePosition` (quantised to ~4 ft cells, so only a real move
fires -- no per-frame churn) through a new `LightBudget` bridge; Python re-selects
and re-pushes `planPointLights`/`planSpotLights` through the SAME live-update path
`reload()` uses, and skips the push when the chosen set is unchanged. `reload()`
(the near-wall-cut re-cut) re-applies the budget against the last eye, so an
orbit re-mesh does not re-flood the cap. A plan UNDER budget never arms the
bridge (`on_eye=None`), so it behaves EXACTLY as before.

Verified on his actual plan (48 lights): at night the facade lights its rooms,
and turning to the garage end lights THAT wing instead -- the lit set follows the
camera.

## 3. Why this and not more lights

Qt Quick 3D's light cap is a shader constant, not a runtime knob -- 48 real-time
lights is impossible. Nearest-camera keeps the light you can SEE the effect of,
and the new `on` switch lets him curate besides. The far side of the house staying
dark is BY DESIGN (the budget follows the viewpoint); a whole-house-lit-from-outside
look would need emissive room-glow instead, offered but not chosen.

## 4. Tests + gate

`tests/test_island_and_lights.py` (the master switch), `tests/test_viewer_lights.py`
(the budget selection: under budget keeps all, over budget keeps the nearest
across both kinds, the set follows the eye). The env/crash and zoom guards still
pass (a small scene is under budget, so the bridge is inert and teardown is
unchanged). Full gate GREEN.

## 5. His check, and what is next

Open a 3D view at night and orbit: the rooms you face light up, and turning lights
a different wing. Open a light fixture's editor and toggle **On** -- it stops
lighting and its lens goes dark. NEXT (his ask): a **right-click on a room in the
3D view toggles that room's lights** (3D pick -> the room -> flip its fixtures'
`on`), and when turning a room on would overrun the cap, the FARTHEST lit room is
switched off to make room (his rule).

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
