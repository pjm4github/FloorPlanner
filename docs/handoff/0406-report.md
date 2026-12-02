# 0406 — a per-furnishing "Print in PDF" toggle. MERGED.

2026-12-02, Code (Opus). After 0405 (furnishings print as their real symbol) he
found the framing furnishings — the dormer and the pyramid roof especially —
crowd a given plan's PDF. So: a switch on each furnishing that ENABLES its PDF
printing, ON for everything by default, and the PDF export skips any item whose
switch is off. He unchecks the ones he doesn't want on a particular sheet.

Report on `main`; the code rides branch `print-pdf-toggle-0406` (`c03624a`),
merged locally. (0405 and this both sit unpushed on local `main` — the push was
classifier-blocked last turn; his `git push origin main` sends both.)

## 1. The flag

Every `FurnishingItem` gets `print_pdf` (items.py, `__init__`), **True by
default** — so nothing changes until he turns one off, and every existing plan
keeps printing exactly as before. It governs the PDF only; the canvas and the 3D
view ignore it entirely.

## 2. The switch (UI)

A checkable **"Print in PDF"** action on the furnishing's right-click menu,
checked when the item prints. Added through two shared helpers in `geometry.py`
(`add_print_pdf_action` / `handle_print_pdf`, mirroring the existing
`add_front_back_actions` pair) so it drops into all three furnishing menus with
one line each: the plain `FurnishingItem` menu (which also serves the pyramid
roof), the `StairItem` menu, and the `DormerItem` menu — i.e. the framing items
he called out all have it. Toggling flips the flag and calls `update()`, which
marks the document dirty, so the choice saves like any other edit.

## 3. The export check

`fp2pdf.draw_furnishings` skips an item at the top of the loop when
`f.get("print_pdf", True)` is false (default-true so old docs and un-toggled
items print). One line; the symbol drawing below is untouched.

## 4. Persistence (v6 design)

- `design/bridge.py`: emits `print_pdf: false` on a furnishing record only when
  it's off (omitted when printing — docs stay sparse, like `name`/`uid`), and
  reads it back as `bool(fd.get("print_pdf", True))`.
- `design/model.py`: `Furnishing.FIELDS` gains `("print_pdf", RAW)` so the
  dataclass round-trip preserves it (absent stays absent).
- `design-schema.v6.json`: the `furnishing` object (which is
  `additionalProperties: false`) now lists `print_pdf` as an optional boolean —
  without this a doc carrying the key would fail validation. Schema version
  unchanged (6); an old file with no key validates and loads as True.

## 5. Tests

`tests/test_furnishing_print_pdf_0406.py` (9, all green): the export skips an
off item (and doesn't even draw the fallback box), prints an on/absent/explicit-
true item, and skips only the off one of a pair; the schema accepts the key
true/false/absent; the flag round-trips through the live design (off survives
save+load, a default item omits the key and loads True); a new furnishing starts
on; and the menu action reflects the flag and flips it both ways. Gate: full,
GREEN.

## 6. His check

Right-click a dormer (or pyramid roof, or any furnishing) → uncheck **Print in
PDF** → export the PDF with furnishings on: that item should be gone from the
sheet while still on the canvas, and the rest unchanged. Re-checking restores
it, and the choice persists across save/load.
