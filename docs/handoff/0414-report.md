# 0414 — online geocoding of the site address (phase 2): look up lat/lon from a street address, and the N stands upright. MERGED.

2026-12-03, Code (Opus). His words: "for phase 2 I will enter the street
address and the lat/lon manually with an online option that does the lookup
from a street address. Don't build an offline catalogue," then "Start phase 2,
Nominatim is fine, fold in the N." Report on `main`; the code rides branch
`site-location-0414` (`20d5bae`), merged locally. Builds on the 0412/0413 site
datum.

## 1. A bespoke Site dialog with an online lookup

0413's double-click opened a numeric dialog; phase 2 adds the plan's postal
address and an opt-in online lookup. `site_dialog.SiteDialog` is a hand-built
`QDialog` (the generic `ParametricDialog` has no free-text widget): Street /
City / State / ZIP line edits, decimal lat/lon spinboxes, a wrapping
North-heading spinbox, and a **Look up online** button. The button geocodes the
typed address into lat/lon with a status line; lat/lon and North can still be
set by hand (or North by dragging the on-plan arrow). On OK the fields merge
into `_site` (the arrow's `pos` kept, empty address lines dropped), the arrow
re-syncs, and the plan dirties.

## 2. The geocoder — real, keyless, privacy-respecting

`floorplanner/geocode.py` calls OpenStreetMap **Nominatim**
(`/search?format=json&limit=1`): no API key, a generic `FloorPlanner/1.0`
User-Agent (no personal data in it), and ONLY the typed address is sent —
opt-in, on the button press, never automatically. Every failure (empty address,
no network, no match, a malformed response) collapses to one `GeocodeError` the
dialog shows in its status line. This is a TRUE lookup, not a stub: confirmed
live ("1600 Pennsylvania Ave NW" → 38.898, −77.037). NO offline catalogue, per
his instruction.

## 3. The schema carries the address; the N stands upright

`$defs/site` gains `street` / `city` / `state` / `zip` (all optional), and the
description is corrected from an "offline catalogue" to the online lookup. The
on-plan "N" is now counter-rotated against the item's heading so it stays
UPRIGHT at any bearing (0413 left it rotating with the arrow; he asked for
upright).

## 4. Tests

`tests/test_site_geocode_0414.py` (9): the geocoder parses a match and sends
only a generic User-Agent, and raises on an empty address / no match / a network
error (urlopen mocked — no real network); the dialog writes all fields on accept
and fills lat/lon from a monkeypatched lookup; `open_site_dialog` merges and
keeps the arrow `pos`; empty address lines are dropped; the address round-trips
through the document and validates. Gate: full, GREEN.

## 5. His check

Double-click the north arrow, type a street address (or just "City, State"), hit
**Look up online** — the lat/lon fill from OpenStreetMap; or type the lat/lon by
hand. The address + coordinates ride the plan and round-trip on save/load. The
"N" now reads upright at any heading. Still deferred: the sun / time-of-day
renderer (phase 3) that will read `doc["site"]`, and the external location API
that will set `doc["site"]` programmatically.
