"""0367 evidence E3 (ruling sec7): THE NOOK.

The ruling asked for a copy of Patrick's `wiscaway-c03-roofA-garage.json` with
the NOOK reshaped to the bay and an eight-sided pyramid over it. His plans are
gitignored (kept out of the repo by policy; the 0383 reduced fixture is the
precedent), so this is a committable DEMONSTRATION of the same scenario: the
ruling's exact bay polygon and pyramid, with a plain main roof standing in for
the house, so the weld can be seen.

Bay (ruling): (144,402)(132,390)(132,330)(174,288)(234,288)(246,300). Pyramid:
centre (204,360), sides 8, inradius 72, eaves 128, pitch 12, rotation 0 -- which
lands three facet wall-lines on x=132, on the diagonal x+y=462, and on y=288, the
three outer bay walls. Those three carry windows and stand open under three
facets; the house-side facets weld into the main roof.

Run: python docs/evidence/0367-pyramid-roof/make_e3.py
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
CENTRE = (204.0, 360.0)
PST = {"sides": 8, "inradius_in": 72.0, "eaves_bind": "manual",
       "eaves_h_in": 128.0, "pitch_12": 12.0, "overhang_in": 8.0, "weld": "auto"}

# the bay, clockwise; the three WINDOW walls are the facet-aligned ones
BAY = [(144.0, 402.0), (132.0, 390.0), (132.0, 330.0),
       (174.0, 288.0), (234.0, 288.0), (246.0, 300.0)]
WINDOW_EDGES = {((132.0, 390.0), (132.0, 330.0)),      # x = 132
                ((132.0, 330.0), (174.0, 288.0)),      # x + y = 462
                ((174.0, 288.0), (234.0, 288.0))}      # y = 288
# a plain house block east/south, with a tall main roof the pyramid welds into
HOUSE = [(246.0, 300.0), (540.0, 300.0), (540.0, 600.0), (156.0, 600.0),
         (144.0, 402.0)]


def vid(reg, x, y):
    key = (round(x, 3), round(y, 3))
    if key not in reg:
        reg[key] = f"v{len(reg)}"
    return reg[key]


def ring_walls(reg, pts, closed=True):
    out = []
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        out.append((a, b))
    return out


def build_doc():
    reg = {}
    walls = []
    for a, b in ring_walls(reg, BAY) + ring_walls(reg, HOUSE):
        w = {"id": f"w{len(walls)}", "level": "L1",
             "v1": vid(reg, *a), "v2": vid(reg, *b), "type": "exterior",
             "left": None, "right": None, "openings": []}
        if (a, b) in WINDOW_EDGES or (b, a) in WINDOW_EDGES:
            w["openings"] = [{"id": f"{w['id']}o", "kind": "window",
                              "code": "3040",
                              "anchor": {"from": "v1", "offset_in": 12.0},
                              "sill_in": 20.0}]
        walls.append(w)
    verts = [{"id": v, "level": "L1", "x": x, "y": y} for (x, y), v in reg.items()]
    place = {"state": "placed", "rotation": 0.0, "extracted_from": None}
    bay_room = {"id": "nook", "level": "L1", "name": "NOOK", "category": "interior",
                "outline": [{"v": vid(reg, *p)} for p in BAY], "placement": place}
    house_room = {"id": "house", "level": "L1", "name": "HOUSE", "category": "interior",
                  "outline": [{"v": vid(reg, *p)} for p in HOUSE], "placement": place}
    pyramid = {"id": "pyr", "level": "L1", "kind": "pyramid_roof",
               "pos": [CENTRE[0], CENTRE[1]], "rotation": 0.0, "state": PST}
    # the main roof: a gable ridge E-W at y=360, high at the bay and falling
    # south/north, so the house-side facets of the pyramid sit under it
    # the house main roof: a gable with its ridge running N-S well east of the
    # bay, so only the pyramid's house-side (east) facets reach under it and weld;
    # the three window facets (west/north/diagonal) stand clear
    main = {"id": "rfmain", "level": "L1",
            "ridge": [[396.0, 300.0], [396.0, 588.0]],
            "eaves_h_in": 120.0, "ridge_h_in": 200.0,
            "span_in": [150.0, 150.0], "overhang_in": [15.0, 15.0],
            "eaves_bind": "manual", "gable": [True, True], "marker_end": 1}
    return {"format": "floorplanner-design", "version": 6, "units": "inches",
            "levels": [{"id": "L1", "name": "Main", "elevation_in": 0.0,
                        "height_in": 120.0}],
            "vertices": verts, "walls": walls,
            "rooms": [bay_room, house_room],
            "furnishings": [pyramid], "roofs": [main]}


def main():
    doc = build_doc()
    try:
        import jsonschema
        schema = json.loads((ROOT / "floorplanner" / "design"
                             / "design-schema.v6.json").read_text(encoding="utf-8"))
        jsonschema.validate(doc, schema)
        print("schema: valid v6")
    except ImportError:
        print("schema: jsonschema not installed -- skipped")
    except Exception as e:
        print("schema INVALID:", str(e)[:300])
    out = HERE / "E3-nook.json"
    out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print("wrote", out.name)
    shot = HERE / "E3-nook.png"
    r = subprocess.run(
        [sys.executable, str(ROOT / "floorplanner" / "viewer" / "fp3d.py"),
         str(out), "--shot", str(shot), "--azimuth", "135", "--elevation", "22"],
        capture_output=True, text=True, cwd=ROOT)
    print((r.stdout or "").strip() or (r.stderr or "").strip()[:400])
    print("shot:", "ok " + shot.name if shot.exists() else "NOT rendered")


if __name__ == "__main__":
    main()
