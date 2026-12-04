# 0416 — the plan's location (address + lat/lon) in the PDF title block. MERGED.

2026-12-03, Code (Opus). His words (with a picture of a bare title block):
"When creating the PDF the location (address, LAT/LON) should be put in the
title block." Report on `main`; the code rides branch `pdf-site-title-0416`
(`152da5a`), merged locally. A small addition to the 0413 title block, which
already draws the site's North arrow.

## 1. The location rides the title cell

`Sheet.title_block` now draws, under the subtitle in the project (left) cell,
the postal address and the decimal lat/lon, taken from `doc["site"]` (the
0412/0414 datum). Two helpers build the strings: `_site_address_line` joins
whatever of street / city / state / zip is present ("123 Main St, Madison, WI
53703", or just "Madison, WI"); `_site_latlon_line` formats
"LAT/LON  nn.nnnnn, nn.nnnnn" and treats both-zero as unset (a house is never at
0,0), so a site carrying only a North heading shows no coordinates. The North
arrow stays at the cell's bottom-right.

## 2. A siteless export is unchanged

The location lines appear only when the site yields an address or real
coordinates; when it does, the title and the reference note shift to their
compact baselines to make room. With no site (or a coordinate-less one) the
title block keeps its original baselines and draws neither line — a siteless
export is byte-for-byte as before, the invariant the block has always held.

## 3. Tests

`tests/test_pdf_site_title_0416.py` (4): the two helpers (full, partial,
north-only, zero); and, by capturing every `Canvas.drawString` the render makes
(no PDF rasterizer is available headless), that a sited export draws both lines
in top-to-bottom order below the subtitle, and a siteless export draws neither
and keeps the title at its original baseline. Gate: full, GREEN.

## 4. His check

Export a PDF of a plan whose site has an address and/or a lat/lon: the title
cell's left column carries both, under the subtitle, with the North arrow at
bottom-right. A plan with no site looks exactly as it did.
