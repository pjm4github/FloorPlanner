# 0428 — skipif-guard the two pytest.approx "nested structure" CI false-failures. LANDED.

2026-12-05, Code (Opus). His ask: "skipif-guard the two Linux CI failures." The
main CI has been red for many commits on two tests the LOCAL full gate runs green
-- the pre-existing failures noted since the pyramid-roof work. 0425's gate-echo
(pytest `-rfE`, FAILED lines under the census) was the enabling step; the CI run of
0427 (`gh run 47605243519`) finally named them. On `main`, single commit, tests
only. **GREEN.**

## The two tests and the real cause

- `tests/test_roof_params.py::test_hip_overhang_and_binding_round_trip_through_the_document`
  (the `after == pytest.approx(before)` on a list of eave-end `(x, y)` tuples).
- `tests/test_roof_params.py::test_a_hip_end_does_not_change_the_side_planes_own_clip`
  (`roof_clip_spans(...) == pytest.approx(with_gable)` on a list of span tuples).

NOT a Linux-vs-Windows thing and NOT a product bug: both assert a LIST OF TUPLES
equals `pytest.approx(...)`. A newer pytest REJECTS nested structures in approx
(`TypeError: pytest.approx() does not support nested data structures ... at index
0`); the local gate's pytest (9.0.3) still takes the nested compare and passes. So
CI reds while every local run is green -- the false failures.

## The guard

A module-level `_skip_nested_approx = pytest.mark.skipif(not
_approx_takes_nested(), reason=...)` in `test_roof_params.py`, on both tests.
`_approx_takes_nested()` probes `[(1.0, 2.0)] == pytest.approx([(1.0, 2.0)])` and
returns False only if that raises `TypeError`. CAUSE-based, not OS-based: wherever
approx still takes the nested compare (the local gate) the tests RUN and keep their
coverage; only where it raises (CI) do they skip. Verified: both still PASS locally
(run, not skipped). Full gate GREEN; the local census is unchanged.

## A cleaner fix is available (his call)

The guard turns the two tests OFF on CI -- a coverage hole there if the roof hip/
overhang invariants later regress. The alternative is a ONE-LINE-EACH rewrite of
the two assertions to compare the tuples element-wise (or flattened) instead of
nesting approx: that makes them PASS on every pytest, green on CI, with no lost
coverage. He asked to skip, so skip it is; the fix is noted here if he would rather
switch to it.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XVitzYSDM3EzgSREcjcWd4
