"""The POST parametric kind (0492): its parameters, summary and plan symbol.
The geometry (styles, size, the 3D stack) is `post_geometry.py`.

A post is a COLUMN -- `fp3d` runs it from its level to the underside of the
roof over it -- so `height_in` is only its stand-alone height. Registered so a
double-click on a post opens the generic dialog and lets the user choose the
style (square timber, newel, fluted or round) and the size.
"""
from floorplanner.parametric import post_geometry as pog
from floorplanner.parametric.params import ENUM, FLOAT, ParamSpec
from floorplanner.parametric.registry import ParametricKind, register


def _fmt(x, places=1):
    return f"{x:.{places}f}".rstrip("0").rstrip(".")


class PostKind(ParametricKind):
    kind = "post"
    title = "Post Properties"

    def specs(self):
        d = pog.STATE_DEFAULTS
        return [
            ParamSpec("style", "Style", ENUM, d["style"],
                      choices=tuple(pog.STYLES),
                      tooltip="SQUARE TIMBER is a plain post; NEWEL adds a base "
                              "and a capped top; FLUTED is an eight-sided "
                              "classical column on a plinth; ROUND is a turned "
                              "cylindrical column."),
            ParamSpec("size_in", "Size", FLOAT, d["size_in"], unit="in",
                      minimum=pog.MIN_SIZE_IN, maximum=pog.MAX_SIZE_IN, step=0.5,
                      decimals=2,
                      tooltip="The square post's side, or the round column's "
                              "diameter."),
            ParamSpec("height_in", "Height", FLOAT, d["height_in"], unit="in",
                      minimum=pog.MIN_HEIGHT_IN, maximum=pog.MAX_HEIGHT_IN,
                      step=1.0,
                      tooltip="The height when NO roof stands over the post. A "
                              "roof above it wins -- the post then runs up to "
                              "its underside."),
        ]

    def normalize(self, state):
        return pog.normalize_state(state)

    def to_state(self, values):
        st = pog.normalize_state(values)
        return {k: st[k] for k in pog.STATE_DEFAULTS}

    def evaluate(self, values, context):
        st = pog.normalize_state(values)
        derived = {"state": st, "footprint": pog.footprint(st)}
        return derived, []

    def summary(self, values, derived, context):
        st = (derived or {}).get("state") or pog.normalize_state(values)
        label = dict(pog.STYLES).get(st["style"], st["style"])
        shape = ("a %s diameter" % _fmt(st["size_in"]) if pog.is_round(st["style"])
                 else "%s square" % _fmt(st["size_in"]))
        return [
            ("Style", label),
            ("Section", shape + " in"),
            ("Stand-alone height",
             f"{_fmt(st['height_in'])} in (a roof over it runs it to its "
             f"underside)"),
        ]

    def footprint(self, state):
        return pog.footprint(state)

    def plan_symbol(self, state):
        return {"prims": pog.plan_prims(state)}


POST = register(PostKind())
