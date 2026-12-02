# 0401 — report: the SITE-ROOM census (0397 §3, "census first"). GREEN.

2026-12-01, Code (Opus). Answers the four questions 0397-ruling §3 ordered
before any paving is built. No code changed. The schema already carries the
place (`room.category: "site"`, `properties.surface`, `level.kind: "site"`);
this report measures what the app actually does with it today, so the paving
build (R1–R7) is scoped against fact, not the schema's promise.

**Headline: the schema is wired for site rooms, but almost nothing READS the
site-specific fields, and there is no way to MAKE a site room in the app.** The
build is mostly new UI + two small readers, not a new record type. Schema stays
at 6 — no key needs adding (see Q2).

## Q1 — Can a `site` room be made in the app today? Which tool; walls first?

**No — not without editing the JSON.**

- Rooms are born from `detect_room` walking a CLOSED wall loop (`rooms.py`): you
  draw walls, the walk finds the enclosure. `category` then defaults to `None`
  → derived (interior/exterior by heuristic); `concept` is the one category a
  user can set, through `ConceptRoomDialog`.
- `RoomPropertiesDialog` (`dialogs.py:712`) exposes name, room type, ceiling
  height/type, floor/wall finish, totals-include — **no category control and no
  surface control.** So `category: "site"` can only be set by hand in the file.
- Open edges (`wall: null`) ARE modelled (`RoomItem.open_edges` /
  `open_edge_segments` / `_paint_open_edges`), but they only ARISE when a
  detected loop's edge has no spanning wall. There is **no free-polygon /
  open-outline room tool**, so R1's "a site room with every edge open" has no
  draw path today.
- A `site`-kind LEVEL is the same story: `new_floor` / `new_floor_named`
  (`levels.py`) take only a name and make a `storey` level; `level.kind: "site"`
  is a schema value with no UI.

→ **R1 (the paving Draw tool) is genuinely new.** It is the enabling piece:
nothing today sets `category`/`surface`, draws an open-outline room, or makes a
site level.

## Q2 — Where is `properties.surface` read: 2D fill, 3D, PDF, DXF, totals?

**Nowhere.** `properties.surface` — and the sibling schedule keys
`plant_palette` / `irrigation` / `edging` — are schema-described but read by NO
code (every `surface` hit in `rooms.py`/`fp3d.py`/the exporters is *roof* surface;
room `properties` reads are only `ceiling_height_in`, `room_type`, `notes`,
`perimeter_corners`).

- **2D fill:** `RoomItem.paint` fills with a FIXED colour
  (`QColor(90,120,170)`, `rooms.py:636`) — not by category, not by surface.
- **3D:** coloured by `category` through `FLOOR_C` (`fp3d.py:182`; `site` is a
  green `(0.52,0.70,0.42)`), NOT by surface.
- **PDF / DXF:** both handle site LEVELS (`fp2pdf.py:1202` drops a `site`-kind
  level from the per-storey sheets; `fp2dxf.py:702` gates a site level under
  `only_levels`), but neither reads `surface`.
- **Totals:** rollup is by category (`validate.py:608`): interior→conditioned,
  exterior→unconditioned, **site→site**, concept→excluded; `rollup` may be set
  explicitly. So site area already lands in a "site" bucket.

→ **R2** (surface told apart in 2D fill + 3D colour) needs NEW reading of
`surface` in exactly two places: the 2D `RoomItem.paint` fill and the 3D
`FLOOR_C` lookup. **No schema key is needed:** `surface` is a free
`type: string`, so `asphalt` / `concrete` store fine today — only the schema's
*described vocabulary* (lawn/mulch/gravel/pavers/dg/water/soil) should grow to
name them. **R4** is largely already satisfied by the category→site rollup.

## Q3 — What does a site room build in 3D: slab, height, ceiling, walls?

- **A floor SLAB, yes.** Every placed room emits a floor slab (`fp3d.py` ~3764:
  `col = FLOOR_C.get(cat, FLOOR_C["interior"])`), `SLAB_T = 1.0`″ thick, drawn
  below z0 so its TOP sits at the level's elevation (`base(level)`), coloured by
  category (site = green).
- **No ceiling.** The `"ceilings"` mesh is built only for
  `cat == "interior" and not floating` (`fp3d.py:3799` — "a porch/site/concept
  room is open above"). A site room gets none.
- **No walls rise from it.** Walls are independent `WallItem`s; a room emits no
  walls, and an open-edge paving outline has none.

→ **R3** (a 4″ slab, top at the level elevation, no ceiling, no walls, caps
nothing above) is ALMOST today's behaviour. The one delta is **thickness**: the
slab is `SLAB_T = 1.0`″ now vs R3's 4″ (either bump `SLAB_T` for site, or carry
a per-slab thickness). "Caps nothing above it" already holds.

## Q4 — Overlap: one site room over another, or passing under a porch (I11)?

I11 (`validate.py:348`, DEEP pass only) forbids two PLACED rooms **of the same
overlap class** from overlapping. The class function:
`oclass(r)` → `"site"` for site, `"concept"` (exempt) for concept, else
`"building"` (interior + exterior together).

- **Site under a porch/deck is FINE** — site is its own class, a porch is
  "building"; different classes are never compared. R5 ("walls, rooms,
  furnishings may stand on it or cross it") holds for anything building-on-site.
- **But two SITE rooms that overlap DO trip I11** — e.g. a driveway and a
  sidewalk meeting at an apron, or a turnaround crossing the drive, are both
  `site` and would be flagged "rooms 'DRIVEWAY' and 'SIDEWALK' overlap".
- I11 is DEEP-only, so it never blocks a live edit; it surfaces in the deep
  validator / the Malformed-design report.

→ **Gap for R1/R5:** paving pieces are expected to meet and cross. Either the
paving tool must avoid overlapping site outlines (mitre/merge at junctions), or
I11 must exempt within-`site` overlap (the way it already exempts `concept`).
Recommend the latter as the rule, decided before R1 — a drive and a walk sharing
an apron is normal, not a corruption.

## Summary for the build ruling

| R | Today | What the build adds |
|---|---|---|
| R1 Draw | no way to make a site room/level/open-outline in-app | NEW tool (centreline+width, free polygon), sets category/surface, optional site level |
| R2 Surface | `surface` read nowhere; 2D fill fixed, 3D by category | read `surface` in `RoomItem.paint` + `FLOOR_C`; extend the surface vocabulary (no new key) |
| R3 3D slab | 1″ slab, top at level elev, no ceiling/walls | bump slab to 4″ for site; rest already holds |
| R4 Totals | category→**site** rollup already exists | nothing, or confirm the paving area lands in "site" |
| R5 Blocks nothing | site is its own I11 class (crosses building freely) | **decide I11 within-site overlap** (recommend: exempt, like concept) |
| R6 Exports | site LEVELS handled; `surface` unread | say what PDF/DXF draw for a site room; neither may fail |
| R7 Tests/fixture | — | committed fixture with one driveway + one sidewalk |

**One schema note, per §3's "say so before adding a key": no key is needed.**
`surface` is a free string; `category`/`level.kind`/`rollup` all already carry
`site`. The only schema touch worth making is widening the `surface`
*description's* vocabulary to include `asphalt` and `concrete`.
