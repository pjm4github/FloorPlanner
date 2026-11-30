# 0389 — roll in the Claude Cowork fixtures; re-baseline their regression tests. AMBER.

2026-11-29, Code (Opus). Rolls in four test fixtures that Claude Cowork built
on a parallel path (kept off Claude Code's tree so the two did not collide);
some became parameterised. On Patrick's word ("roll in the fixtures … the
fixtures are the intended change from Claude Cowork") and his two rulings below.
Branch `rollin-cowork-fixtures`. Tier **AMBER**: the fixtures are now the
committed truth; the geometry rests on Cowork's work, so a look in the app
confirms it.

## 1. The fixtures

| fixture | change | tests touched |
|---|---|---|
| `d74-wall-decoration.json` | +3 walls | none |
| `shower-glance-check.json` | property changes | none |
| `dormer-gable-check.json` | +1 window opening, host roof moved | `test_roof_dormer`, `test_roofclip_cost` |
| `threeRidgeShortRidgeFloorplan.json` | re-laid out (vertices moved, rooms reassigned) | `test_roof_intersection` ×2, `test_roof_overhang_3d`, `test_roofclip_cost` |

`d74` and `shower-glance` are consumed by no test and roll in untouched.

## 2. Re-baselined, trusting the new geometry (Patrick's ruling #1)

- **`roofclip_ground_0260.json`** — regenerated the `threeRidgeShortRidgeFloorplan`
  and `dormer-gable-check` entries from the new arrangement. The construction's
  own invariant still holds and is still asserted live: the starting cells are
  pairwise disjoint (worst overlap 0.000 sq in on both). The regenerated entries
  are a fresh snapshot of a stable ground, so future drift in the clip still
  trips the test.
- **`test_roof_dormer::test_the_promoted_fixture_loads_with_its_dormer`** — the
  dormer still meets its host; the moved host drops the meet-point from the
  synthetic `MEET_Y` 125.926 to a measured 107.407. One constant updated.

## 3. The open-gable-end scenario preserved (Patrick's ruling #2)

Cowork's `threeRidgeShortRidgeFloorplan` re-layout flips rf2's short ridge end
from OPEN (standing in the air over rf1 — `ext == (0.0, 0.0)`) to JOINED
(`ext == (0.0, 1688.06)`). That is exactly the case Patrick's own fixture was
built to pin ([`0184-report.md`](0184-report.md)) and that
`test_roof_overhang_3d`'s notch measures. Blindly re-baselining would make tests
named "open gable end" assert the opposite. His ruling: **keep both.** The old
open-end geometry is frozen as **`fixtures/threeRidgeShortRidge-openend.json`**,
and the three tests (`test_0184_a_ridge_end_in_the_air_over_its_host_is_an_open_gable_end`,
`test_0184_the_open_end_draws_its_end_line_and_the_pinch_is_unchanged`,
`test_the_three_ridge_fixtures_gain_only_rf1s_eave_strip_under_rf3_at_the_notch`)
point at it. Cowork's version keeps the original name as the committed fixture.

## 4. Verification

`python -m ruff check .` clean; the previously-failing six tests plus the full
roof-dormer / roof-intersection / roof-overhang / roofclip-cost / shed-form /
dormer-openings files — 124 passed. Full gate GREEN on the branch.

## 5. Scope

Fixtures + their tests only; no app code. Owed elsewhere unchanged: 0367 stage 4
docs + E3 evidence.
