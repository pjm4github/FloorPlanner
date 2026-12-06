# 0429 — replace 0428's skip with an element-wise fix: the two roof approx tests RUN on CI again. LANDED.

2026-12-06, Code (Opus). His call: "do the element-wise rewrite instead of skip."
Supersedes [`0428`](0428-report.md), which skipif-guarded two
`tests/test_roof_params.py` tests on the environments where `pytest.approx` rejects
a nested (list-of-tuple) compare. On `main`, single commit, tests only. **GREEN.**

## The change

Both assertions compared a LIST OF (x, y) TUPLES with `pytest.approx(...)` -- the
nested form a newer pytest refuses. Now they FLATTEN first, via a module helper
`_flat(points) -> [c for p in points for c in p]`, and compare the flat numeric
lists, which `pytest.approx` takes on every pytest:

- `test_hip_overhang_and_binding_round_trip_through_the_document`:
  `_flat(after) == pytest.approx(_flat(before))` (the eave-end points round-trip).
- `test_a_hip_end_does_not_change_the_side_planes_own_clip`:
  `with_gable and _flat(roof_clip_spans(...)) == pytest.approx(_flat(with_gable))`.

The 0428 skip (`_skip_nested_approx` + `_approx_takes_nested`) and both decorators
are REMOVED. Unlike the skip, these now RUN on CI too -- no coverage hole. `_flat`'s
docstring warns against folding the compare back onto the tuples (that was the
original CI red). Both tests pass locally; ruff clean; full gate GREEN. Main CI,
green since 0428, stays green with the tests actually exercised.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
