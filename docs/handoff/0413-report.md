# 0413 — the North arrow on the plan: a surveyor's arrow you drag to turn North, and in the title block. MERGED.

2026-12-03, Code (Opus). His words: "lets use this as the north symbol" (a
surveyor's north arrow — a slim needle, a filled flag by the tip, an "N"), and
"we also need a drag handle that lets me change the north direction on the plan
itself." Report on `main`; the code rides branch `site-location-0413`
(`78657cf`), merged locally. Builds directly on the 0412 site datum.

## 1. The arrow is now a scene item on the plan

0412 drew North as a corner HUD compass; he wants it ON the plan, draggable, and
printing. So `site_marker.NorthArrowItem` is a real `QGraphicsItem`: the
surveyor glyph (a thin cosmetic needle, a filled flag from the tip down its
left, an "N" beside the tip). Drag the body to move it (`ItemIsMovable`), drag
the round grip above the tip to turn North (the furnishing rotate-handle
pattern; Ctrl snaps to `rotate_snap_deg`), double-click to open the Site dialog.
The item's `rotation` IS `north_deg` — the glyph points up at 0, Qt rotates
clockwise in the y-down scene, so the needle points along the bearing.

## 2. Still one datum — the item is rebuilt from it, never serialized

The arrow owns no document record of its own: its heading and position are the
0412 datum `doc["site"]` (`north_deg`, and a new OPTIONAL `pos` = [x, y],
presentation only). It is not a serialized scene object — `MainWindow`
`refresh_site_marker()` rebuilds the single item from `_site` at startup and
after every scene rebuild (load, undo, new plan — the load paths set `_site`
BEFORE the apply, and `apply_design_to_scene` rebuilds the arrow at its end), so
there is no detach/reattach dance at the four `scene.clear()` sites. Turning or
moving it writes back to `_site` (`north_deg` / `pos`) and dirties the plan, so
it rides snapshot and undo; a programmatic sync never writes back (no spurious
dirty on load). **View ▸ Show north arrow** shows or hides it. This keeps the
external location API clean: set `doc["site"]` and the arrow follows.

## 3. The title block gets the same glyph

`Sheet._title_north_arrow` was redrawn from the 0412 compass disk to the
surveyor needle + flag + "N" (reportlab, y up; North is (sin, cos) from sheet-up
at the bearing), so the printed arrow matches the on-plan one. Still drawn only
when the plan carries a site, so a siteless export is byte-for-byte unchanged.

## 4. Tests

`tests/test_north_arrow_0413.py` (10): the window builds the arrow at startup;
`sync_from_site` sets position and heading and the default position when none is
stored; a sync does not write back; rotating writes `north_deg`; moving writes
`pos`; the Show toggle removes and restores it; `pos` round-trips through the
document and validates; the arrow is rebuilt after a load; and the title-block
surveyor arrow draws at several headings. `tests/test_site_location_0412.py`
lost its two HUD-overlay tests (the functions are gone). Gate: full, GREEN.

## 5. His check, and one choice

Open a plan: the arrow sits near the top-left. Drag it onto the plan where you
want it, grab the grip to spin North, or double-click to type a lat/lon +
heading; export a PDF and the title block carries the same arrow. The one choice
baked in: the **"N" rotates with the arrow** (it always labels the tip); his
reference shows an upright N — say the word and I will counter-rotate it to stay
upright. Still deferred: the offline city/ZIP lookup (phase 2) and the
sun / time-of-day renderer (phase 3).
