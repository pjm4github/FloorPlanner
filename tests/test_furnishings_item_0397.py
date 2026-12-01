"""0397 §2 / 0398 §3.5 -- the outdoor furnishings in the editor (Qt side): each
places as a FurnishingItem, opens its properties dialog, and round-trips its
state through the item and the saved document. The Qt-free geometry is in
tests/test_furnishings_0397.py. A dialog is never exec()-ed headless;
try_accept() is what OK calls. This file grows with the grill and the fan.
"""
import pytest
from PyQt6.QtCore import QPointF

pytestmark = pytest.mark.furnishings

KINDS = ["pergola", "gas_grill", "ceiling_fan"]

# a primary widget each kind's dialog offers, to drive a real edit
REP_KEY = {"pergola": "rafter_spacing_in", "gas_grill": "burners",
           "ceiling_fan": "span_in"}


def _bump(widget):
    """Move a dialog widget off its current value, staying in range."""
    if hasattr(widget, "currentIndex"):                  # a combo (ENUM)
        n = widget.count()
        assert n > 1, "enum has nothing else to pick"
        widget.setCurrentIndex((widget.currentIndex() + 1) % n)
    elif hasattr(widget, "value"):                       # a spin box
        step = widget.singleStep() or 1
        if widget.value() + step <= widget.maximum():
            widget.setValue(widget.value() + step)
        else:
            widget.setValue(widget.value() - step)
    elif hasattr(widget, "setChecked"):                  # a BOOL check
        widget.setChecked(not widget.isChecked())
    else:
        raise AssertionError(f"unknown widget type: {widget!r}")


@pytest.mark.parametrize("kind", KINDS)
def test_kind_places_opens_a_dialog_and_round_trips(fp, qapp, scene, kind):
    it = fp.make_furnishing(kind, QPointF(0, 0))
    scene.addItem(it)
    assert it.is_parametric()
    assert it.extra_state() == {}                        # untouched: its preset
    dlg = it.make_properties_dialog()
    assert dlg is not None and dlg._derived["parts"]
    key = REP_KEY[kind]
    assert key in dlg._widgets, (kind, key)
    _bump(dlg._widgets[key])
    assert dlg.try_accept()                              # advisories never block
    it.apply_params(dlg.result_state())
    state = it.extra_state()
    assert state, f"{kind}: an edit must record state"
    again = fp.make_furnishing(kind, QPointF(0, 0), 0.0, state)
    assert again.extra_state() == state                  # saves and loads
    assert (again.w, again.d) == (it.w, it.d)            # footprint reproduces
    dlg.deleteLater()


@pytest.mark.io
def test_pergola_state_reaches_the_document(fp, qapp, win):
    it = fp.make_furnishing("pergola", QPointF(60, 60))
    win.scene.addItem(it)
    dlg = it.make_properties_dialog()
    dlg._widgets["lattice"].setCurrentIndex(2)           # back_and_sides
    dlg.try_accept()
    it.apply_params(dlg.result_state())
    dlg.deleteLater()
    rec = next(f for f in win.snapshot()["furnishings"] if f["kind"] == "pergola")
    assert rec["state"].get("lattice") == "back_and_sides"


def test_attached_pergola_turns_its_plan_symbol(fp, qapp):
    """Dropping the back posts removes their panels from the plan symbol."""
    from floorplanner.parametric import registry
    k = registry.get("pergola")

    def posts(state):
        return sum(1 for p in k.plan_symbol(state)["prims"] if p[0] == "panel")

    assert posts({"attached": False}) == 4
    assert posts({"attached": True}) == 2
