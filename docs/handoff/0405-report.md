# 0405 — export fixes: PDF furnishings as their real symbol, no partitions, no furnishing annotations; DXF survives a dormer wall. AMBER.

2026-12-01, Code (Opus). Four things he asked for: the PDF furnishing option
should draw the furnishings **as the canvas shows them**, the PDF should print
**no partitions** and **no furnishing annotations**, and the **Chief Architect
(DXF) export crash** must be found and fixed. AMBER on the PDF look: I could not
rasterize a PDF here (no poppler / pypdfium2, and `pip install` is
classifier-blocked), so the furnishing APPEARANCE is his to confirm in the app;
everything is verified programmatically and by test.

Report on `main`; the code rides branch `export-fixes-0405` (`124bbf8`).

## 1. The DXF crash (found + fixed)

`fp2dxf.emit_wall` did `WALL_LAYER[wall["type"]]`, and `WALL_LAYER` had no
`dormer` key — so any plan with a **dormer** (whose face/cheeks are minted as
`dormer`-type walls, 0296) raised `KeyError: 'dormer'` and took the whole export
down. Reproduced on `wiscaway2026-11-15R1.json`. `beam` was missing too. Fixed:
`WALL_LAYER` gains `dormer` (→ FP-WALLS) and `beam` (→ FP-X-BEAM), and the lookup
is now `WALL_LAYER.get(type, ("FP-WALLS", True))` with a warning — so **no wall
type can ever crash the export again**, only land on FP-WALLS with a note.

## 2. PDF furnishings print as their REAL symbol

Before, an opted-in furnishing drew a dashed reference BOX with a name/size
label. Now it prints its **actual catalog SVG symbol** — the same top-view the
canvas renders (`assets/furnishings/<kind>.svg`, whose viewBox is in inches, so
real scale) — at its `pos` and `rotation`, matching the plan frame's y-flip and
rotation exactly (`Sheet._draw_symbol`). The module stays **Qt-free**: it parses
the SVG itself with a small renderer (`_svg_loops` / `_svg_path_loops` / `_bez`)
covering rect / circle / ellipse / line / polygon / polyline and the common path
commands (M/L/H/V/C/Q/Z), filling and stroking in the SVG's own colours
(`HexColor`). A kind with no SVG, or an unparseable one, falls back to a plain
dashed footprint box.

Limitation: a few symbols (13 of 143) use path curves — sampled coarsely; a path
with S/T/A or an arc leaves that one path to the box, drawing the rest. A
parametric furnishing whose symbol is generated live (not a static asset) prints
the static catalog symbol for its kind, as the footprint box did before.

## 3. No partitions, no furnishing annotations

- **Partitions** are skipped entirely in `draw_walls` (a non-structural divider,
  like a beam; the plan set is structure). They were drawn faint-dashed before.
- **Furnishing annotations** are gone: `draw_furnishings` no longer draws the
  name or the W×D size — the symbol speaks for itself.

## 4. Tests

`tests/test_export_furnishings_0405.py` (new) + four rewritten `test_fp2pdf.py`
cases (they asserted the old box/annotation/drawn-partition behaviour he asked to
change): the SVG shape/path helpers; a furnishing draws its symbol (≥ 4 shapes,
via a recording canvas) with NO annotation text; furnishings-off draws nothing;
a partition adds nothing to the drawing; the DXF export runs on a dormer-wall doc
and lands it on FP-WALLS. Gate: full, GREEN (2915 collected, 128 export tests).

## 5. Your check

Export a plan with furnishings on (and a dormer, and a partition) to PDF and to
Chief DXF: the furnishings should read as their real top-view symbols, partitions
and furniture labels should be absent, and the DXF must open without the crash.
If the symbols want a different line weight, a lighter fill, or to sit under the
walls rather than over, say so — all easy tweaks.
