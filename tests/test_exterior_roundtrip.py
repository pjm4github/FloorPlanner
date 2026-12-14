"""0431 A1 app-level receipts (receipt 2 / R7, receipt 6): the exterior-art
scheme is document side-state carried on the window, and flows through
design_document() (the file) and snapshot() (undo/dirty) via design_from_scene.
A plan with no scheme carries no block anywhere, so a round-trip is unchanged
(R7). The pure DATA-layer receipts are in test_exterior_data.py; this one needs
a live MainWindow for the scene<->design bridge.
"""
import json
from pathlib import Path

import pytest

BASE = Path(__file__).parent / "data" / "dormer_lean_to_face_base_0383.json"
EXT = Path(__file__).parent / "fixtures" / "exterior" / "farmhouse.exterior.json"


@pytest.fixture
def base_doc():
    return json.loads(BASE.read_text(encoding="utf-8"))


@pytest.fixture
def scheme():
    return json.loads(EXT.read_text(encoding="utf-8"))


def test_r7_plan_without_scheme_carries_no_block(win, base_doc):
    win.load_data(base_doc)
    assert win._exterior is None
    assert "exterior" not in win.design_document()
    assert "exterior" not in win.snapshot()


def test_scheme_rides_design_document_and_snapshot(win, base_doc, scheme):
    doc = dict(base_doc)
    doc["exterior"] = scheme
    win.load_data(doc)
    assert win._exterior == scheme                      # carried onto the window
    assert win.design_document()["exterior"] == scheme  # rides the file
    assert win.snapshot().get("exterior") == scheme     # rides undo/dirty
    # a fixed point: produced twice, the block is the same
    assert win.design_document()["exterior"] == scheme


def test_emitted_scheme_is_independent_of_the_window(win, base_doc, scheme):
    doc = dict(base_doc)
    doc["exterior"] = scheme
    win.load_data(doc)
    out = win.design_document()
    out["exterior"]["active_palette"] = "MUTATED"       # poke the emitted doc
    assert win._exterior["active_palette"] != "MUTATED"  # window copy untouched


def test_r7_scheme_does_not_perturb_the_scene(win, base_doc, scheme):
    """R7 / receipt 2b: a plan WITH a scheme walks to the SAME canonical scene
    as one without -- the block is pure document side-state the normal walk
    ignores, so normal 3D / Dollhouse / camera (which read the walk, never the
    block) render identically. The pixel compare proper rides A2, where a
    renderer that actually reads the block will exist to compare against; for
    A1 the block has no consumer, so scene-invariance is the honest proof."""
    win.load_data(base_doc)
    without = win.snapshot()
    doc = dict(base_doc)
    doc["exterior"] = scheme
    win.load_data(doc)
    with_ = win.snapshot()
    assert with_.pop("exterior", None) == scheme   # the only added content...
    assert with_ == without                        # ...everything else identical


def test_loading_a_schemeless_plan_clears_the_scheme(win, base_doc, scheme):
    doc = dict(base_doc)
    doc["exterior"] = scheme
    win.load_data(doc)
    assert win._exterior is not None
    win.load_data(base_doc)             # a plan that carries no block
    assert win._exterior is None
    assert "exterior" not in win.design_document()
