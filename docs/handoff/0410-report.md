# 0410 — a Dollhouse 3D view: one floor, open top, in a live control window. MERGED.

2026-12-03, Code (Opus). His words: a Dollhouse mode in the 3D viewer that
shows **a single floor without a ceiling / roof overhead**, reachable both from
the **View** menu and the canvas right-click popups (label **"Dollhouse
View…"**), one floor at a time. Then: put **buttons in the 3D window** to
**switch floors** and **refresh** after an edit. Report on `main`; the code
rides branch `dollhouse-0410` (`bb198dd`), merged locally.

## 1. The open top — a `build_model` flag, not a mesh filter

`fp3d.build_model` grew a `ceilings=True` parameter beside the existing
`roofs=True`. A ceiling (a level's attic floor) was gated only on `floors`, so
`roofs=False` alone still left a lid; the two flags are now independent, and a
dollhouse is `build_model(doc, levels=[lid], roofs=False, ceilings=False)` —
one storey, nothing overhead. Walls build to their level top as before. The
same options are on both CLIs (`--no-ceilings`, and `--dollhouse` =
`--no-roofs --no-ceilings`) on `fp3d` and `fp3dq`.

## 2. The window — modeless, with a floor selector, an open-top toggle, Refresh

`mainwindow.Plan3DWindow` is a MODELESS dialog over the same Qt Quick 3D widget
the 3D popup embeds, with a thin control bar: a **Floor** selector (one floor at
a time), an **Open top (dollhouse)** toggle (full floor *with* its roof vs.
open-top, same window) and a **Refresh** button. Because it is modeless the
canvas stays editable beside it, and it **auto-refreshes** ~0.7 s after an edit
settles — debounced, and **skipped when `design_document()` is unchanged**, so
selecting, panning or orbiting never re-mesh. `show_dollhouse_view` opens or
focuses the single instance (a second call raises the open one). The
whole-building `show_3d_view` (Ctrl+3, modal) is unchanged; the two share one
dialog helper, `_open_plan_3d`. Read-only by the same construction as
`show_3d_view` (reads `design_document()`, holds no scene reference, writes
nothing, cannot move the dirty flag). A rebuild returns the orbit to the home
view — the live camera pose is not read back from QML (a known limitation; the
reset lands right after an edit, when you are on the canvas, not orbiting).

## 3. The crash — the floor-switch widget swap, hardened

He hit an app crash switching L1→L2→L1 then toggling the roof off. `build_model`
is clean on his plan for that exact sequence (finite geometry, no notes), so the
fault was the **Qt Quick 3D widget swap**: the first draft built the new surface
*before* destroying the old (two live surfaces) and leaned on async
`deleteLater`, and a 700 ms auto-refresh tick or a fast second click could
re-enter the swap mid-teardown — the `0xC0000409` re-entrancy class the camera
3D views already warn about. Fixed two ways: a **reentrancy guard** (one rebuild
at a time; the auto-timer is stopped during a build and never armed while
building) and a **deterministic teardown** (`setSource(empty)` releases the old
scene graph on the GUI thread, then its DeferredDelete is forced to complete
before the new widget is built — never two live surfaces, never the render
thread on freed geometry). It could not be reproduced in a script (the native
race needs real interactive render timing — even hammering his plan survived),
so this hardens the matching unsafe mechanism; his retest is the confirmation.

## 4. Tests

`tests/test_dollhouse_view_0410.py` (12): the open-top model, `ceilings`
independent of `roofs`, the single-level filter, roof + ceiling both dropped on
a real roofed plan (`wiscaway-2level-stacked-floor`), the View-menu action, the
modeless window + its floor selector + the open-top toggle rebuilding with the
roof back on + the singleton, the reentrancy guard (a re-entrant rebuild is
dropped, the timer is not armed while building), one body after repeated
rebuilds, and the doc-unchanged refresh skip. Gate: full, GREEN.

## 5. His check

Open **View ▸ Dollhouse View…** (or right-click blank canvas). Switch floors
from the dropdown, flip **Open top** on/off, and edit the canvas beside it — it
should follow the edits. Above all, **re-run the crash sequence** (L1→L2→L1,
then uncheck Open top) and confirm it no longer crashes; if it still does, the
console output or the Windows Event Viewer exception code pins the next step.
The camera returning to the home view on each refresh is the one known rough
edge — say if it wants the QML pose-preservation follow-up.
