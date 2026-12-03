# 0411 — the camera-facing near-wall cut in the Dollhouse view, following the orbit. MERGED.

2026-12-03, Code (Opus). His words: "cut the near walls in half like the picture
I submitted — that should be a switch in the 3d viewer", the camera-facing walls
only, re-meshing as the view orbits (the scoping calls). Report on `main`; the
code rides branch `near-walls-0411` (`f7abaf3`), merged locally.

## 1. The cut — a `build_model` flag that lowers the walls facing the camera

`fp3d.build_model` grew `cut_near_walls=False`, `view_azimuth_deg=0.0` and
`near_cut_in=42.0`. With the cut on, every EXTERIOR wall whose OUTWARD normal
faces the camera is lowered to `near_cut_in` inches, so the view looks over it
into the rooms; interior walls, and the exterior walls facing away, keep full
height, and the lowered head clips the openings under it. "Facing the camera" is
a dot product: the wall's outward normal (the left normal flipped to point away
from the view centroid) against the camera-position direction, cut when within
~72° of it (cos > 0.30). It rides the Dollhouse open-top single floor.

## 2. The camera direction — read from the tested yaw convention, not guessed

`view_azimuth_deg` is the orbit yaw — the QML `origin` node's `eulerRotation.y`,
which `fp3dq` pushes back to Python live. The near walls are the ones between the
camera and the rooms, so their outward normals point toward where the camera
SITS. At yaw θ the orbit camera's forward in QML is `(-sinθ, 0, -cosθ)` — the
convention `fp3dq.plan_to_qml_pose` is built on and the first-person walk relies
on — so the camera sits opposite, which maps to the fp3d world frame `(x, -y)`
as `(sinθ, -cosθ)`. A first cut used `(cosθ, sinθ)` and lowered the FAR wall
(his report: "the wall that is cut is not at the near side — it's on the back
side … 180 degrees off"); corrected to `(sinθ, -cosθ)`. Verified WITHOUT
eyeballing which wall is which: a box room rendered at yaw 0, full-height vs
cut, differs ONLY in the foreground (lower) half of the frame — the near wall,
not the back one.

## 3. Following the orbit — an in-place mesh reload, the camera preserved

As the view orbits, which walls face the camera changes, so the cut must
re-mesh. Rebuilding the widget would reset the camera, so `fp3dq`'s
`Plan3DQuickWidget` grew `reload(model)`: it swaps only the `planMeshes` context
property (the new geometry), leaving the camera / `origin` node untouched, and
keeps the last three geometry generations alive so the render thread never reads
freed geometry (the `0xC0000409` hazard the floor-switch swap warned about).
QML pushes the live yaw through a new `OrbitBridge` (`scene.qml`'s
`origin.onEulerRotationChanged`); `mainwindow.Plan3DWindow` adds a **Cut near
walls** checkbox and re-cuts in place, throttled (120 ms) and only once the yaw
has moved past ~6°, so a drag does not thrash the mesh.

## 4. Tests

`tests/test_near_walls_0411.py` (8): no cut leaves every wall full height; each
azimuth cuts the wall NEAREST the camera (the four box sides, keyed to the
tested yaw convention — az 0 cuts the world-y=−240 wall, 90 the x=240 wall, and
so on); a custom cut height; interior walls never cut; and through
`Plan3DWindow` — the checkbox rebuilds with and without the cut, an orbit yaw
re-cuts in place at the new azimuth (an in-place reload, not a widget swap), a
sub-threshold nudge does not re-mesh, and nothing re-meshes with the cut off.
Gate: full, GREEN.

## 5. His check

Open **View ▸ Dollhouse View…**, tick **Cut near walls**, and orbit: the
exterior walls between you and the room should drop so you see in, and the cut
should FOLLOW the camera as you turn (the near walls always the short ones),
holding through floor switches and the open-top toggle. Say if the 42″ cut depth
wants to be a knob. Still queued from the same ask, not built: the **Site
Location** furnishing (lat/lon or an offline city/ZIP, plus a North compass) and
the **sun / time-of-day** renderer that would ride it.
