# 0412 — the plan's geographic site: location + North, a document datum with an on-screen compass and a title-block arrow. MERGED.

2026-12-03, Code (Opus). His words: "a furnishing that sets the plan location and
heading … a city, state and zip, or a LAT/LON as a decimal value. Then a compass
spinner that sets North", with an eventual API connector that sets it from
outside. On his question — furnishing vs. a plan-level datum — we chose the
DATUM: it is the one that serves the connector. Report on `main`; the code rides
branch `site-location-0412` (`dd7ec5e`), merged locally.

## 1. A document datum, not a furnishing

The site is `doc["site"] = {lat, lon, north_deg}` — one block per plan, the
whole truth about where the plan sits and which way is North. A furnishing would
have made it a furniture record to hand-count for uniqueness and to HUNT for
from the renderer and the API; a document block is singular by construction, and
an external location API (or the coming sun study) writes / reads exactly one
field. It is carried on the window as `self._site` and round-trips through
`snapshot()` / `design_document()` and undo the same way the removal log does
(emitted in `design_from_scene`, restored in `planio` on load and in
`mainwindow._restore_state` on undo; a `site` field on the `Design` model and a
`$defs/site` in the schema, both OPTIONAL — a plan with no site carries no block
and never dirties over it). `north_deg` is the compass bearing, CLOCKWISE, of
plan-up: 0 = North up, 90 = North to the right.

## 2. The editor and the on-screen compass

`parametric/site_location.py` is the Qt-free editor logic — the lat/lon/North
parameters (clamped and wrapped), the unset-location advisory, the compass-rose
geometry — reused by, not registered as, a furnishing kind. It drives the
generic `ParametricDialog`, so the Site dialog is three fields for free. The
on-screen marker (`site_marker.py`) is a compass in the top-right of the VIEW,
painted in `PlanView.paintEvent` (screen-fixed, so it survives every
`scene.clear()` with none of the detach/reattach a scene item would need).
Double-clicking it opens the Site dialog; **View ▸ Show north arrow** toggles it.
The needle follows `north_deg` (in device pixels y is down, so the
screen-clockwise rotation of up is (sin, −cos) — the convention the 0411
near-wall cut and the plan symbol share).

## 3. The arrow in the exports

The on-screen compass is a view aid and does not print (the PDF renders the
scene, not the view). So the PDF title block grew its own North arrow
(`Sheet._title_north_arrow`), centre-bottom of the last cell, drawn ONLY when the
plan carries a site — a siteless export is byte-for-byte unchanged. On the sheet
(reportlab y up, drawn plan-up = sheet-up) the North direction is (sin, cos) from
up. This is the home he asked for: "render the North arrow as part of the title
block … an arrow should be a simple addition to that code."

## 4. Tests

`tests/test_site_location_0412.py` (13): the editor logic (normalize clamps
lat/lon and wraps north, the advisory fires only when unset, `to_state` keeps the
three keys, the cardinal reads the heading, the needle points up at 0 and right
at 90); the document round trip (site rides `design_document()`/`snapshot()`, no
block without a site, `load_data` restores it, the document validates against the
schema); the on-screen compass (its hit rect sits in the viewport, the draw
runs); and the title-block arrow draws. Gate: full, GREEN.

## 5. His check, and what is deferred

Open **View ▸ Show north arrow** (on by default), double-click the compass, set a
latitude / longitude (e.g. 43.07 / −89.40 for Madison) and a North heading, and
export a PDF — the title block should carry the arrow at that heading. The on-
screen convention is 0° = North up, clockwise; say if you would rather 0° meant
something else. DEFERRED by plan: the bundled OFFLINE city/state/ZIP → lat/lon
lookup (phase 2; it needs a text field in the shared dialog), and the
sun / time-of-day renderer that reads `doc["site"]` (phase 3). If you want the
arrow drawn on the plan BODY (a scene symbol that prints at a plan location, not
only in the title block), that is a small follow-on.
