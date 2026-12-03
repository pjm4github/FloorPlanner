"""The SITE-LOCATION editor logic (0412): the parameters, validation and
compass geometry for the plan's geographic site -- its decimal latitude /
longitude and the heading of North.

The site is a DOCUMENT-LEVEL datum (`doc["site"]`), not a furnishing: one per
plan by construction, written as one block an external location API can set and
the sun renderer can read. This module is the pure, Qt-free logic behind the
North-arrow overlay's properties dialog and the compass needle it draws; it is
reused, not registered as a furnishing kind. The decimal lat/lon is the whole of
phase 1; an OFFLINE city / state / ZIP lookup (bundled, no network) is a later
phase, and the sun / time-of-day renderer that reads the site is the phase after
that.

`north_deg` is the compass bearing, CLOCKWISE, of plan-up (the top of the
canvas): 0 = North is up, 90 = North points to the right. It is what maps a
solar azimuth (a true-north compass bearing) into the plan's own frame.
"""
import math

from floorplanner.parametric.findings import ADVISORY, Finding
from floorplanner.parametric.params import FLOAT, ParamSpec, resolve
from floorplanner.parametric.registry import ParametricKind

# The plan symbol is drawn into the catalog footprint, a 24 x 24 in compass.
SYMBOL_IN = 24.0


def _fmt(x, places=5):
    return f"{x:.{places}f}".rstrip("0").rstrip(".")


def _cardinal(deg):
    """The nearest of the eight compass points for a heading in degrees."""
    names = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return names[int((float(deg) % 360.0) / 45.0 + 0.5) % 8]


def _lat_txt(lat):
    h = "N" if lat >= 0 else "S"
    return f"{_fmt(abs(lat))}° {h}"


def _lon_txt(lon):
    h = "E" if lon >= 0 else "W"
    return f"{_fmt(abs(lon))}° {h}"


class SiteLocationKind(ParametricKind):
    kind = "site_location"
    title = "Site Location"

    def specs(self):
        return [
            ParamSpec("lat", "Latitude", FLOAT, 0.0, unit="deg",
                      minimum=-90.0, maximum=90.0, step=0.1, decimals=5,
                      tooltip="Latitude in decimal degrees, positive north "
                              "(e.g. 43.07 for Madison, WI)."),
            ParamSpec("lon", "Longitude", FLOAT, 0.0, unit="deg",
                      minimum=-180.0, maximum=180.0, step=0.1, decimals=5,
                      tooltip="Longitude in decimal degrees, positive east "
                              "(e.g. -89.40 for Madison, WI)."),
            ParamSpec("north_deg", "North heading", FLOAT, 0.0, unit="deg",
                      minimum=0.0, maximum=360.0, step=1.0, decimals=1,
                      tooltip="The compass bearing, clockwise, of plan-up (the "
                              "top of the canvas). 0 = North is up; 90 = North "
                              "points to the right. The compass needle follows "
                              "it."),
        ]

    def normalize(self, state):
        v = resolve(self.specs(), state)
        return {
            "lat": max(-90.0, min(90.0, float(v["lat"]))),
            "lon": max(-180.0, min(180.0, float(v["lon"]))),
            "north_deg": float(v["north_deg"]) % 360.0,
        }

    def to_state(self, values):
        return self.normalize(values)

    def evaluate(self, values, context):
        st = self.normalize(values)
        findings = []
        if abs(st["lat"]) < 1e-9 and abs(st["lon"]) < 1e-9:
            findings.append(Finding(
                "site.unset", ADVISORY,
                "No location set yet. Enter the latitude and longitude in "
                "decimal degrees; a sun study needs them.", field="lat"))
        derived = {"state": st, "cardinal": _cardinal(st["north_deg"]), **st}
        return derived, findings

    def summary(self, values, derived, context):
        if derived is None:
            return [("Result", "cannot be read")]
        st = derived["state"]
        return [
            ("Latitude", _lat_txt(st["lat"])),
            ("Longitude", _lon_txt(st["lon"])),
            ("North heading", f"{_fmt(st['north_deg'], 1)}° "
                              f"({derived['cardinal']}) from plan-up, clockwise"),
        ]

    def plan_symbol(self, state):
        """A compass rose in the item's frame (x across, f DOWN from the top
        edge): the outer ring, a needle to North and its arrowhead, and the hub.
        The needle direction follows `north_deg` -- 0 points up the screen, and
        a clockwise heading turns it clockwise on screen (f is down, so the
        screen-clockwise rotation of the up vector is (sin, -cos))."""
        st = self.normalize(state)
        th = math.radians(st["north_deg"])
        cx, cf, r = 0.0, SYMBOL_IN / 2.0, SYMBOL_IN / 2.0 - 2.0
        tipx, tipf = cx + r * math.sin(th), cf - r * math.cos(th)
        # the two arrowhead barbs: the tip-to-centre unit vector turned +/- 28 deg
        ux, uf = cx - tipx, cf - tipf
        ulen = math.hypot(ux, uf) or 1.0
        ux, uf = ux / ulen, uf / ulen
        barb = 3.6
        prims = [("dot", cx, cf, r)]  # the outer ring (outline circle)
        for sgn in (+1.0, -1.0):
            a = math.radians(28.0) * sgn
            bx = tipx + barb * (ux * math.cos(a) - uf * math.sin(a))
            bf = tipf + barb * (ux * math.sin(a) + uf * math.cos(a))
            prims.append(("line", tipx, tipf, bx, bf))
        prims.append(("line", cx, cf, tipx, tipf))   # the needle
        prims.append(("dot", cx, cf, 1.2))           # the hub
        return {"prims": prims}


# NOT registered in the furnishing registry: the site is a document-level datum
# (doc["site"]), not a placeable furnishing. This single instance drives the
# North-arrow overlay's dialog and compass geometry; the generic
# `ParametricDialog` takes the definition object directly, no registry needed.
SITE_LOCATION = SiteLocationKind()
