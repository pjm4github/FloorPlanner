"""Dormer / roof torture bench (0456) -- a repro harness.

Loads a plan and, for EVERY dormer in it, exercises the interaction surface a
user drives by hand -- rebuild, every control knob, the elevation, the plan
paint (selected and not), a save/reload round-trip, and the 3D build -- catching
whatever throws and reporting WHICH dormer and WHICH interaction broke.

    python tools/dormer_bench.py [plan.json] [--drag N] [--quiet]

Default plan: fixtures/incoming/dormer-torture.json. Exit code is the number of
failures (0 = all clean), so it can gate once it is hardened into a pytest.

Headless: console is cp1252, so output stays ASCII; progress is flushed after
every step, so if a hard Qt abort (0xC0000409) ever kills the process you still
see which dormer/step it died on.
"""
import os
import sys
import math
import argparse

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication, QStyleOptionGraphicsItem  # noqa: E402
from PyQt6.QtCore import QPointF  # noqa: E402
from PyQt6.QtGui import QImage, QPainter  # noqa: E402

_APP = QApplication.instance() or QApplication([])

import FloorPlanner as fp  # noqa: E402
from floorplanner.roofs import RoofItem  # noqa: E402
from floorplanner.viewer.fp3d import build_model  # noqa: E402


def _say(msg):
    print(msg, flush=True)


def _dormers(win):
    return [it for it in win.scene.items()
            if isinstance(it, RoofItem) and it.is_dormer()]


def _geo(d):
    """The numbers the camera/3D read -- for stability + round-trip checks."""
    return (round(d.p1.x(), 3), round(d.p1.y(), 3),
            round(d.p2.x(), 3), round(d.p2.y(), 3),
            round(float(d.eaves_h_in), 3), round(float(d.ridge_h_in), 3),
            tuple(round(x, 3) for x in d.span_in),
            tuple(round(x, 3) for x in d.overhang_in))


def _finite(d):
    for v in (d.p1.x(), d.p1.y(), d.p2.x(), d.p2.y(), d.eaves_h_in, d.ridge_h_in):
        if not math.isfinite(float(v)):
            return False
    return True


class Bench:
    def __init__(self, quiet):
        self.quiet = quiet
        self.fails = []        # (dormer_index, step, detail)

    def check(self, idx, step, fn):
        """Run `fn`, record a failure if it throws or leaves the dormer in a
        non-finite state (fn may return False to flag a soft failure)."""
        try:
            ok = fn()
            if ok is False:
                self.fails.append((idx, step, "returned a bad result"))
                _say(f"  [D{idx}] {step}: FAIL (bad result)")
                return
            if not self.quiet:
                _say(f"  [D{idx}] {step}: ok")
        except Exception as exc:  # noqa: BLE001 -- the bench reports everything
            self.fails.append((idx, step, f"{type(exc).__name__}: {exc}"))
            _say(f"  [D{idx}] {step}: FAIL -- {type(exc).__name__}: {exc}")


def _paint(d, selected):
    d.setSelected(selected)
    img = QImage(256, 256, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    try:
        d.paint(p, QStyleOptionGraphicsItem(), None)
    finally:
        p.end()
        d.setSelected(False)


def _drag_knob(d, grip, delta):
    """Drag one control knob by `delta` (scene inches) from its current spot,
    then rebuild. Returns False if the dormer goes non-finite."""
    base = grip.scenePos()
    grip.apply_drag(QPointF(base.x() + delta[0], base.y() + delta[1]))
    d.rebuild()
    return _finite(d)


def _param_sweep(d):
    """For a parametric dormer, push the dialog's parameters around (the twin of
    editing each field and hitting OK) -- each apply re-derives the geometry and
    must leave it finite and rebuild-stable."""
    if not d.is_parametric_dormer():
        return True
    base = dict(d.dormer_params)
    perturbations = [
        {"eaves_h_in": base["eaves_h_in"] + 24.0},
        {"eaves_h_in": max(1.0, base["eaves_h_in"] - 48.0)},
        {"pitch_12": 3.0}, {"pitch_12": 18.0},
        {"depth_in": base["depth_in"] + 60.0},
        {"depth_in": max(1.0, base["depth_in"] * 0.25)},
        {"span_left_in": base["span_left_in"] + 48.0},
        {"span_left_in": max(1.0, base["span_left_in"] - 48.0), "symmetric": False},
        {"eave_overhang_left_in": 24.0}, {"face_overhang_in": 36.0},
        {"box_left_in": base["span_left_in"] + 24.0},
        {"guide_left_in": max(1.0, base["span_left_in"] * 0.5)},
    ]
    ok = True
    for patch in perturbations:
        st = dict(base)
        st.update(patch)
        d.apply_dormer_params(st)
        if not _finite(d):
            ok = False
            break
        d.rebuild()
        if not _finite(d):
            ok = False
            break
    d.apply_dormer_params(base)             # restore
    return ok


def run(plan_path, drag_steps, quiet):
    bench = Bench(quiet)
    win = fp.MainWindow()
    win.load_path(plan_path)
    errs = getattr(win, "_import_errors", None)
    if errs:
        _say(f"import errors on load: {errs}")
    dormers = _dormers(win)
    _say(f"loaded {plan_path}: {len(dormers)} dormer(s)")

    # a gentle nudge AND a hard shove each way -- breakages often hide at the
    # limits (a span driven to zero, a knob dragged past the host)
    deltas = [(20.0, 0.0), (-20.0, 0.0), (0.0, 20.0), (0.0, -20.0),
              (160.0, 0.0), (-160.0, 0.0), (0.0, 160.0), (0.0, -160.0)]
    deltas = deltas[:drag_steps] + deltas[4:4 + drag_steps]

    for idx, d in enumerate(dormers):
        _say(f"dormer D{idx}  floor={d.floor} host="
             f"{d.host.floor if d.host else None} form={getattr(d, 'form', '?')} "
             f"eaves={d.eaves_h_in:.1f}")

        # 1. rebuild stability (no drift, stays finite)
        def _rebuild(d=d):
            g0 = _geo(d)
            for _ in range(3):
                d.rebuild()
            return _finite(d) and _geo(d) == g0
        bench.check(idx, "rebuild x3 (stable)", _rebuild)

        # 2. every control knob, dragged a few ways, each followed by a rebuild
        for grip in list(getattr(d, "grips", [])):
            for delta in deltas:
                bench.check(idx, f"knob {grip.kind} drag {delta}",
                            lambda d=d, g=grip, dl=delta: _drag_knob(d, g, dl))
            d.rebuild()                      # settle before the next knob

        # 3. the dialog's parameters, pushed around (parametric dormers)
        bench.check(idx, "param sweep (dialog apply)",
                    lambda d=d: _param_sweep(d))

        # 4. elevation
        bench.check(idx, "gable_elevation()",
                    lambda d=d: (d.gable_elevation() or True) and True)

        # 4. plan paint, unselected and selected (the new wall colours)
        bench.check(idx, "paint (unselected)", lambda d=d: _paint(d, False))
        bench.check(idx, "paint (selected)", lambda d=d: _paint(d, True))

    # 5. whole-plan save -> reload round-trip, dormer geometry identical
    def _roundtrip():
        from floorplanner.design.bridge import design_from_scene
        doc = design_from_scene(win, full_labels=True).to_dict()
        before = [_geo(d) for d in dormers]
        win2 = fp.MainWindow()
        from floorplanner.design.bridge import apply_design_to_scene
        from floorplanner.design.model import Design
        apply_design_to_scene(win2, Design.from_dict(doc))
        after = [_geo(d) for d in _dormers(win2)]
        return before == after
    bench.check("-", "round-trip (save/reload)", _roundtrip)

    # 6. the 3D build (pure numpy; errors are catchable here)
    def _build3d():
        from floorplanner.design.bridge import design_from_scene
        doc = design_from_scene(win, full_labels=True).to_dict()
        build_model(doc)
        return True
    bench.check("-", "3D build_model(doc)", _build3d)

    _say("")
    if bench.fails:
        _say(f"FAILURES: {len(bench.fails)}")
        for idx, step, detail in bench.fails:
            _say(f"  D{idx} :: {step} :: {detail}")
    else:
        _say("ALL CLEAN -- no dormer interaction broke")
    return len(bench.fails)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", nargs="?",
                    default="fixtures/incoming/dormer-torture.json")
    ap.add_argument("--drag", type=int, default=4,
                    help="how many directions to drag each knob (1-4)")
    ap.add_argument("--quiet", action="store_true",
                    help="print only failures")
    args = ap.parse_args(argv)
    return run(args.plan, max(1, min(4, args.drag)), args.quiet)


if __name__ == "__main__":
    sys.exit(main())
