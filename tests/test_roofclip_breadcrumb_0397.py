"""0397 §1 / 0395 §3.1 — the roof-compose breadcrumb.

A field hang (D91) died inside a roof recompute that could not be reproduced.
`compute_roof_clips` is the single compose both the live 2D clip
(`compose_building`, reached only on a sync_roof_clips memo MISS) and the 3D
clip (`fp3d`) funnel through. Before each compose the roofs being composed are
written to one scratch file OUTSIDE the repo; it is removed when the compose
returns. A compose that HANGS never returns, so the file stays on disk as the
reproduction. These pin that: the file is present DURING a compose and carries
the roofs' records and elevations, it is gone after a compose returns, the cost
is recorded, and the memo-hit path never composes (so never writes it).
"""
import json
import os

import pytest
from PyQt6.QtCore import QPointF

import floorplanner.roofclip as rc
from floorplanner.roofs import sync_roof_clips

pytestmark = pytest.mark.io


def _two_roofs(fp, win):
    win.scene.addItem(fp.RoofItem(QPointF(0, 0), QPointF(200, 0), span_in=100.0))
    win.scene.addItem(fp.RoofItem(QPointF(50, -40), QPointF(50, 120), span_in=80.0))
    win.scene._compose_memo = None             # force the next sync to be a MISS


def test_the_breadcrumb_is_present_during_a_compose_and_gone_after(fp, win, monkeypatch):
    _two_roofs(fp, win)
    seen = {}
    real = rc._compute_roof_clips

    def spy(roofs, diag=None):
        # mid-compose: a hang here would leave this very file on disk
        seen["existed"] = os.path.exists(rc._BREADCRUMB_PATH)
        with open(rc._BREADCRUMB_PATH, encoding="utf-8") as f:
            seen["payload"] = json.load(f)
        return real(roofs, diag=diag)

    monkeypatch.setattr(rc, "_compute_roof_clips", spy)
    if os.path.exists(rc._BREADCRUMB_PATH):
        os.remove(rc._BREADCRUMB_PATH)
    sync_roof_clips(win.scene)

    assert seen.get("existed") is True, "the breadcrumb was not on disk during the compose"
    roofs = seen["payload"]["roofs"]
    assert len(roofs) == 2, "the breadcrumb did not list the roofs being composed"
    assert all("record" in r and "elevation_in" in r for r in roofs), \
        "a breadcrumb roof is missing its record or elevation"
    assert all(r["record"].get("p1") and r["record"].get("p2") for r in roofs), \
        "a breadcrumb roof record lost its ridge points"
    assert not os.path.exists(rc._BREADCRUMB_PATH), \
        "the breadcrumb was not removed after the compose returned"


def test_the_compose_cost_is_recorded_on_a_miss(fp, win):
    _two_roofs(fp, win)
    rc.LAST_COMPOSE_MS = None
    sync_roof_clips(win.scene)
    assert rc.LAST_COMPOSE_MS is not None, "the compose cost was not recorded"
    n, ms = rc.LAST_COMPOSE_MS
    assert n == 2 and ms >= 0.0


def test_the_memo_hit_path_does_not_compose_or_breadcrumb(fp, win):
    _two_roofs(fp, win)
    sync_roof_clips(win.scene)                  # MISS: fills the memo
    rc.LAST_COMPOSE_MS = None
    if os.path.exists(rc._BREADCRUMB_PATH):
        os.remove(rc._BREADCRUMB_PATH)
    sync_roof_clips(win.scene)                  # HIT: no geometry changed
    assert rc.LAST_COMPOSE_MS is None, "the memo-hit path composed (breadcrumb must not)"
    assert not os.path.exists(rc._BREADCRUMB_PATH), "the memo-hit path wrote a breadcrumb"


def test_a_breadcrumb_roof_record_carries_the_geometry(fp, win, monkeypatch):
    # the record must be enough to reproduce: ridge, spans, heights.
    _two_roofs(fp, win)
    captured = {}
    real = rc._compute_roof_clips

    def spy(roofs, diag=None):
        captured["recs"] = rc._compose_payload(roofs)
        return real(roofs, diag=diag)

    monkeypatch.setattr(rc, "_compute_roof_clips", spy)
    sync_roof_clips(win.scene)
    r0 = captured["recs"][0]["record"]
    assert {"p1", "p2", "span_in", "ridge_h_in", "eaves_h_in"} <= set(r0), \
        f"a breadcrumb record is too thin to reproduce: {sorted(r0)}"
