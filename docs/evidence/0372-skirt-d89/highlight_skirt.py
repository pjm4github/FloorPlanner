"""0372 item D / D89 — highlight the W09 roof-skirt mesh alone.

The standard painter (`docs/evidence/render3d.py`) colours every 'roofs' mesh
the same brown, so the skirt is indistinguishable from the host roof. This one
builds the W09 model, finds the SKIRT (the small low 'roofs' mesh, the one
ramping host-fascia -> attic floor, zmax ~108, ~12 faces, as opposed to the host
roof's zmax ~252), paints the host roof + walls faint and the skirt bright, and
shows it from a 3/4 angle -- so the skirt's own surface is unmistakable and its
place in the eave pocket under the dormer is visible.

    python docs/evidence/0372-skirt-d89/highlight_skirt.py <out.png> [azim elev]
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
    "fp3d_hl", REPO / "floorplanner" / "viewer" / "fp3d.py")
fp3d = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fp3d
spec.loader.exec_module(fp3d)

app = QGuiApplication([])
out = sys.argv[1]
azim, elev = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (-55.0, 18.0)

W09 = REPO / "docs" / "evidence" / "0360-dormer-orderings" / "W09.json"
doc = json.loads(W09.read_text(encoding="utf-8"))
model = fp3d.build_model(doc, furnishings=True)

# the skirt: the 'roofs' mesh with the lowest top (host roof tops ~252)
roofs = [(i, m) for i, m in enumerate(model.meshes) if m.name == "roofs" and len(m.verts)]
skirt_i = min(roofs, key=lambda im: im[1].verts[:, 2].max())[0]
print(f"skirt is mesh #{skirt_i} (top z="
      f"{model.meshes[skirt_i].verts[:, 2].max():.0f}, faces={len(model.meshes[skirt_i].faces)})")

ca, sa = math.cos(math.radians(azim)), math.sin(math.radians(azim))
ce, se = math.cos(math.radians(elev)), math.sin(math.radians(elev))


def project(x, y, z):
    rx, ry = x * ca - y * sa, x * sa + y * ca
    return rx, ry * se + z * ce, -ry * ce + z * se


tris = []
for i, mesh in enumerate(model.meshes):
    if i == skirt_i:
        base, is_skirt = (220, 30, 30), True
    elif mesh.name == "roofs":
        base, is_skirt = (210, 180, 150), False      # host roof, faint
    elif mesh.name.startswith("walls"):
        base, is_skirt = (210, 210, 214), False      # walls, faint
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
        tris.append((depth, [(p[0], p[1]) for p in proj], col, is_skirt))

tris.sort(key=lambda t: t[0])
us = [p[0] for t in tris for p in t[1]]
vs = [p[1] for t in tris for p in t[1]]
W, H, margin = 1400, 1000, 30
s = min((W - 2 * margin) / max(1e-6, max(us) - min(us)),
        (H - 2 * margin) / max(1e-6, max(vs) - min(vs)))
img = QImage(W, H, QImage.Format.Format_RGB32)
img.fill(QColor(255, 255, 255))
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
for _, poly, col, is_skirt in tris:
    qp = QPolygonF([QPointF(margin + (u - min(us)) * s, H - margin - (v - min(vs)) * s)
                    for u, v in poly])
    p.setBrush(QColor(*col))
    p.setPen(QPen(QColor(120, 0, 0) if is_skirt else QColor(40, 40, 40, 45),
                  1.0 if is_skirt else 0.5))
    p.drawPolygon(qp)
p.end()
img.save(out)
print("wrote", out)
