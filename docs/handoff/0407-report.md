# 0407 — stairs in the PDF: arrow drawn the right way, and shown on the level above. MERGED.

2026-12-02, Code (Opus). Two things on the stair furnishing's PDF:
1. **Bug** — the travel arrow printed BACKWARDS (the canvas has it right).
2. **Feature** — a stair should show on both floors: on the level above, a DOWN
   arrow over a dashed stairwell cutout (his sketch).

Scope, confirmed with him: **PDF export only** (the on-screen canvas is
unchanged), and the upper-level view is **auto-drawn** — he places one stair and
both sheets show it. Report on `main`; the code rides branch `stairs-pdf-0407`
(`7dbe66a`), merged locally.

## 1. Why the arrow was backwards, and the fix

0405 drew every furnishing as its static catalog SVG symbol. `stairs.svg` has a
FIXED arrow, so it couldn't follow the stair's `direction`, and the SVG's y-axis
came out flipped against the plan frame — the arrow pointed the wrong way.

Now a stair is drawn from its **real geometry** instead: `fp2pdf` loads
`parametric/stair_geometry.py` by path (it imports only `math` + `dataclass`, so
the export stays Qt-free and imports no `floorplanner` package) and uses the SAME
`geometry_from_state` → `plan()` the editor and the 3D viewer use. It draws the
flights, the tread lines, and the travel arrow through the identical `(x, −y)`
plan flip that walls and rooms already use — so the arrow points the way it does
on the canvas. UP / DN follows the stair's `direction` (reversed, like the
canvas `_paint_arrow`). A stair whose state makes no drawable stair falls back to
the old catalog symbol.

## 2. The level above

After drawing a sheet's own furnishings, the export finds the level immediately
below (nearest lower `elevation_in`) and draws each stair there a second time, on
THIS sheet, as a DOWN arrow over a dashed footprint plus the **stairwell cutout**
— the floor opening, from `stair_geometry.stairwell()`, the same quads the 3D
viewer cuts out of the floor above. So one stair placed on the lower floor reads
on both floors; the bottom floor shows no projection, and a single-level plan
none. The per-item **Print-in-PDF** flag (0406) governs both views — switch a
stair off and it prints on neither floor.

Legacy (pre-0323) stairs that store only flight/turn/direction are mapped to a
minimal parametric state (`_legacy_stair_state`: a turning half flight → an L,
else straight) so the one code path draws them too.

## 3. Tests

`tests/test_stairs_pdf_0407.py` (9, green), with a canvas that records line
coordinates and drawn strings: a stair draws from real geometry (no SVG path)
labelled UP; up vs down reverses the arrowhead; it projects onto the level above
as DN with the cutout; the bottom level and a single-level plan get no
projection; an off stair prints on neither level; a legacy stair (and a legacy
down half-flight) still draws; an undrawable state falls back to the symbol.
Gate: full, GREEN.

## 4. His check (the arrow direction is his to confirm visually)

I can't rasterize a PDF here, so please eyeball it: export a two-storey plan with
furnishings on. On the lower sheet the stair's UP arrow should point the way the
canvas shows it (no longer backwards); on the upper sheet the same stair should
appear as a DOWN arrow with a dashed stairwell opening. If the upper-level
linework wants tuning — a break line across the run, heavier/lighter dashes, or
the cutout drawn differently — say so; each is a small change.
