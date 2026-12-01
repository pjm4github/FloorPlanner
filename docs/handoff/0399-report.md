# 0399 — Outdoor furnishings: pergola, gas grill, ceiling fan. AMBER.

2026-12-01, Code (Opus). Builds 0397 §2 (the grill and the fan) and 0398 §3.5
(the pergola) — the one furnishings branch the two rulings asked for. AMBER:
Patrick's look at the 3D view is the merge condition (0397 §4).

The report and this plan are on `main`; the code rides branch
`outdoor-furnishings-0397` (0084-ruling §4). Evidence:
`docs/evidence/outdoor-furnishings-3d.png`.

## 1. What landed on the branch

Three parametric **fixture** kinds, built exactly as 0376's were — each a PRESET
in `cabinet_geometry.py` plus a builder in `_FIXTURE_BUILDERS` and a
`_fixture_specs` branch; `CabinetKind` stays the only `ParametricKind`. A new
**Outdoor** palette group (grill, pergola, and the umbrella table); the fan
joins **Lighting**. The catalog pin goes **127 → 130**; prices are set by
comparison (pergola $2800, grill $820, fan $220).

- **`pergola`** (Outdoor). Posts, doubled side beams, rafters on
  `rafter_spacing_in` centres, purlins, and an optional `lattice`
  (none / back / back_and_sides). `attached` drops the two back posts for a
  ledger fixed to the wall. 72–288 × 72–240, 84–120 tall. All upright blocks —
  no new part type, as the ruling said.
- **`gas_grill`** (Outdoor). A firebox sized by `burners` (2–6, ~9 in each), a
  domed lid that stands up when `lid: open`, a knob per burner, a cart (two
  casters, two legs) or a `built_in` base, side shelves that extend the
  footprint, and a side burner that needs a shelf. Stainless or black; the
  footprint and height are derived.
- **`ceiling_fan`** (Lighting). The subtle one — see §2.

## 2. The ceiling fan — three things the plain fixture path does not do

1. **It hangs from the room ceiling.** The fixture dispatch does not pass
   `ceiling_in` to a builder; the fan is special-cased in `cabinet_parts` to
   receive it, and `is_mounted` returns True for it so nothing is expected on
   the floor.
2. **Its footprint is span × span for any blade count.** Radial blades (odd
   counts especially) never bound a clean square, so a very thin **sweep disc**
   at the blade plane, rim at exactly `span/2`, pins the footprint; the blades
   stand proud of it and are what the eye reads.
3. **With the light kit it IS a light.** A `light_source` branch returns a
   downward source at the hub when `light: kit`, so it answers the walk view's
   light switch exactly as a table lamp does; `light: none` returns None and the
   fixture stays. The **one** blade-clearance **advisory** (< 84 in above the
   floor, naming the downrod that cures it) lives in `cabinets.evaluate` and
   never blocks OK.

`_gen_assets`' preset/catalog stand-check now skips the fan, for the same reason
it skips a light or a ceiling cabinet: its elevation is the room's ceiling, not
a constant.

## 3. Your 3D check (the merge condition)

0397 §4.1: the grill at 2 and 6 burners, cart and built-in, lid open; the fan at
36 and 72 in, with and without the light kit, and the advisory on a long
downrod. The evidence PNG shows the pergola with a back-and-sides lattice, a
4-burner cart grill and a 6-burner black built-in with the lid open, and a 52 in
white fan with its light kit beside a 36 in bronze fan with wood blades. In the
flat-lit evidence shot the stainless and dark bodies read dark; in a lit plan
the stainless shows as brushed grey.

## 4. Notes

- Only the three new svgs + `manifest.json` + `groups.json` are committed; the
  generator's LF/CRLF churn on every other asset and the gallery is reverted.
- Tests: `tests/test_furnishings_0397.py` (Qt-free geometry) and
  `tests/test_furnishings_item_0397.py` (the editor round-trip); 466 furnishings
  tests pass, gate GREEN (2833 OFF+ON).
- Next in 0398's order: the stage-1 tapered/tilted furnishing part (GREEN), then
  the landscape kinds; the pergola was allowed to ride this branch ahead of them.
