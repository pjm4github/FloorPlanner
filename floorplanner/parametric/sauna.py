"""The SAUNA parametric kind (0493): its parameters, summary and plan symbol.
The geometry (the box, the teak boards, the L-bench, the stove + glowing rocks,
the door cut-out) is `sauna_geometry.py`.

Registered so a double-click on a sauna opens the generic dialog: the size, the
bench, the door, and the two LEFT/RIGHT swaps -- the bench corner (`layout_hand`)
and the door side (`door_side`). The catalog spec / price / SVG icon are kept so
saunas saved before this load and still resolve.
"""
from floorplanner.parametric import sauna_geometry as sg
from floorplanner.parametric.params import ENUM, FLOAT, ParamSpec
from floorplanner.parametric.registry import ParametricKind, register


def _fmt(x, places=1):
    return f"{x:.{places}f}".rstrip("0").rstrip(".")


class SaunaKind(ParametricKind):
    kind = "sauna"
    title = "Sauna Properties"

    def specs(self):
        d = sg.STATE_DEFAULTS
        return [
            ParamSpec("width_in", "Width", FLOAT, d["width_in"], unit="in",
                      minimum=sg.MIN_W_IN, maximum=sg.MAX_W_IN, step=1.0,
                      tooltip="The sauna box width (left-right)."),
            ParamSpec("depth_in", "Depth", FLOAT, d["depth_in"], unit="in",
                      minimum=sg.MIN_D_IN, maximum=sg.MAX_D_IN, step=1.0,
                      tooltip="The sauna box depth (front-back)."),
            ParamSpec("height_in", "Height", FLOAT, d["height_in"], unit="in",
                      minimum=sg.MIN_H_IN, maximum=sg.MAX_H_IN, step=1.0,
                      tooltip="The wall height."),
            ParamSpec("bench_height_in", "Bench height", FLOAT,
                      d["bench_height_in"], unit="in",
                      minimum=12.0, maximum=36.0, step=1.0,
                      tooltip="The backless bench seat height (24\" default)."),
            ParamSpec("bench_depth_in", "Bench depth", FLOAT,
                      d["bench_depth_in"], unit="in",
                      minimum=10.0, maximum=30.0, step=1.0,
                      tooltip="The seat depth of the L-bench."),
            ParamSpec("door_width_in", "Door width", FLOAT, d["door_width_in"],
                      unit="in", minimum=sg.MIN_DOOR_IN, maximum=96.0, step=1.0,
                      tooltip="The door opening, in the wall opposite the "
                              "bench (48\" default)."),
            ParamSpec("layout_hand", "Bench side", ENUM, d["layout_hand"],
                      choices=tuple(sg.HANDS),
                      tooltip="Which corner the L-bench occupies -- the "
                              "left/right swap of the LAYOUT."),
            ParamSpec("door_side", "Door side", ENUM, d["door_side"],
                      choices=tuple(sg.DOOR_SIDES),
                      tooltip="Which side of the front wall the door opening "
                              "sits on -- the left/right swap of the DOOR."),
        ]

    def normalize(self, state):
        return sg.normalize_state(state)

    def to_state(self, values):
        st = sg.normalize_state(values)
        return {k: st[k] for k in sg.STATE_DEFAULTS}

    def evaluate(self, values, context):
        st = sg.normalize_state(values)
        return {"state": st, "footprint": sg.footprint(st)}, []

    def summary(self, values, derived, context):
        st = (derived or {}).get("state") or sg.normalize_state(values)
        hand = dict(sg.HANDS).get(st["layout_hand"], st["layout_hand"])
        side = dict(sg.DOOR_SIDES).get(st["door_side"], st["door_side"])
        return [
            ("Box", "%s x %s x %s in"
             % (_fmt(st["width_in"]), _fmt(st["depth_in"]),
                _fmt(st["height_in"]))),
            ("Bench", "%s in high, %s in deep, backless"
             % (_fmt(st["bench_height_in"]), _fmt(st["bench_depth_in"]))),
            ("Door", "%s in -- %s" % (_fmt(st["door_width_in"]), side)),
            ("Layout", hand),
        ]

    def footprint(self, state):
        return sg.footprint(state)

    def plan_symbol(self, state):
        return {"prims": sg.plan_prims(state)}


SAUNA = register(SaunaKind())
