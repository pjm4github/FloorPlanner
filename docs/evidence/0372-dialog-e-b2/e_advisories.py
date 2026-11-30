"""0372 item E -- print the two dormer-dialog advisories on representative
states, so the numbers and the curing values can be read without the GUI.

    python docs/evidence/0372-dialog-e-b2/e_advisories.py

E1 (dormer.second_cheek.{side}): a side wall drawn INSIDE the eaves line -- the
app builds its own cheek on the eaves line, N in outside the wall. Patrick's BR3
(half-width 96, side walls 75.25 from the ridge) -> 20.75 in.
E2 (dormer.anchor_off_host): an ANCHORED dormer whose ridge does not sit on the
host's surface at its anchor.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../../..")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from floorplanner.parametric.dormers import DormerKind  # noqa: E402

K = DormerKind()


def advisories(values, context):
    _derived, findings = K.evaluate(values, context)
    return [f for f in findings
            if f.rule_id.startswith(("dormer.second_cheek", "dormer.anchor_off_host"))]


def show(label, values, context):
    print(f"\n=== {label} ===")
    got = advisories(values, context)
    if not got:
        print("  (no advisory)")
    for f in got:
        print(f"  [{f.rule_id}] {f.message}")


# E1 -- BR3 as Patrick had it: half-width 96, side walls at the 75.25 guide
show("E1  BR3-like: half-width 96, side walls 75.25 from the ridge",
     {"form": "gable", "symmetric": True, "span_left_in": 96.0,
      "guide_left_in": 75.25, "eaves_h_in": 96.0, "pitch_12": 10.0,
      "depth_in": 96.0},
     {"host_z_face_in": 100.0, "host_slope": 0.5,
      "side_walls": {"left": (0.0, 96.0), "right": (0.0, 96.0)}})

# E2 -- an anchored gable whose ridge stands above the host at the anchor.
# host_anchor_in is the host roof's ACTUAL height at the anchor (DormerItem
# passes it; the face-frame host_z_face_in is derived and cannot show the gap).
show("E2  anchored gable: ridge 146 vs host 136 at the anchor",
     {"form": "gable", "anchored": True, "symmetric": True,
      "span_left_in": 60.0, "eaves_h_in": 96.0, "pitch_12": 10.0,
      "depth_in": 72.0},
     {"host_z_face_in": 100.0, "host_slope": 0.5, "host_anchor_in": 136.0})
