"""0372 item B2 -- highlight the two §8.4 floor tabs that hang past the hips.

Builds the committed lean-to fixture (`tests/data/dormer_lean_to_face_base_0383.json`)
with `rf4` given the 0382 HIPPED ends (ridge x 833-911.5, hip_run 36, gable
[False, False]), then paints the `dormer_floor` mesh BRIGHT RED over the faint
house + brown roofs. The two front-corner tabs (x 784.8-791 and 953.5-959.2,
y 810-816, z 133-134) then read clearly: the overhang floor standing in the air
past the hips, whose surface falls to ~120 beneath them.

    python docs/evidence/0372-dialog-e-b2/highlight_tabs.py <out.png> [azim elev]
"""
import importlib.util
import json
import math
import os
import pathlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QPointF  # noqa: E402
from PyQt6.QtGui import (QColor, QGuiApplication, QImage, QPainter, QPen,  # noqa: E402
                         QPolygonF)

REPO = pathlib.Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "fp3d_b2hl", REPO / "floorplanner" / "viewer" / "fp3d.py")
fp3d = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fp3d
spec.loader.exec_module(fp3d)

app = QGuiApplication([])
out = sys.argv[1]
azim, elev = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (-35.0, 22.0)

doc = json.loads((REPO / "tests/data/dormer_lean_to_face_base_0383.json")
                 .read_text(encoding="utf-8"))
for r in doc["roofs"]:
    if r["id"] == "rf4":                       # the 0382 hipped ends
        r["ridge"] = [[833.0, 804.0], [911.5, 804.0]]
        r["gable"] = [False, False]
        r["hip_run_in"] = [36.0, 36.0]
model = fp3d.build_model(doc, furnishings=True, floors=True)
print("meshes:", [(m.name, len(m.faces)) for m in model.meshes])

ca, sa = math.cos(math.radians(azim)), math.sin(math.radians(azim))
ce, se = math.cos(math.radians(elev)), math.sin(math.radians(elev))


def project(x, y, z):
    rx, ry = x * ca - y * sa, x * sa + y * ca
    return rx, ry * se + z * ce, -ry * ce + z * se


tris = []
for mesh in model.meshes:
    if mesh.name == "dormer_floor":
        base, hot = (225, 30, 30), True
    elif mesh.name == "roofs":
        base, hot = (196, 170, 140), False
    elif mesh.name.startswith("walls"):
        base, hot = (214, 214, 218), False
    else:
        continue
    v = mesh.verts
    for tri in mesh.faces:
        pts = [(float(v[k, 0]), float(v[k, 1]), float(v[k, 2])) for k in tri]
        (ax_, ay, az), (bx, by, bz), (cx, cy, cz) = pts
        nx, ny, nz = ((by - ay) * (cz - az) - (bz - az) * (cy - ay),
                      (bz - az) * (cx - ax_) - (bx - ax_) * (cz - az),
                      (bx - ax_) * (cy - ay) - (by - ay) * (cx - ax_))
        ln = math.hypot(nx, ny, nz) or 1.0
        shade = 0.6 + 0.4 * (abs(0.3 * nx + 0.5 * ny + 0.81 * nz) / ln)
        proj = [project(*p) for p in pts]
        depth = sum(p[2] for p in proj) / 3.0
        col = tuple(min(255, int(c * shade)) for c in base)
        tris.append((depth, [(p[0], p[1]) for p in proj], col, hot))

tris.sort(key=lambda t: t[0])
us = [p[0] for t in tris for p in t[1]]
vs = [p[1] for t in tris for p in t[1]]
W, H, margin = 1500, 1000, 30
s = min((W - 2 * margin) / max(1e-6, max(us) - min(us)),
        (H - 2 * margin) / max(1e-6, max(vs) - min(vs)))
img = QImage(W, H, QImage.Format.Format_RGB32)
img.fill(QColor(255, 255, 255))
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
for _, poly, col, hot in tris:
    qp = QPolygonF([QPointF(margin + (u - min(us)) * s, H - margin - (v - min(vs)) * s)
                    for u, v in poly])
    p.setBrush(QColor(*col))
    p.setPen(QPen(QColor(120, 0, 0) if hot else QColor(40, 40, 40, 45),
                  1.2 if hot else 0.5))
    p.drawPolygon(qp)
p.end()
img.save(out)
print("wrote", out)
