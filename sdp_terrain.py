"""The ground of a survey as a 3D mesh: built from the contour heights and spot heights, shown in a turnable preview and saved as OBJ or DXF 3DFACEs."""
import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import sdp_parking as sp


def build_mesh(under, poly, step=None, margin=12.0):
    """(vertices [(x, y, z)], faces [(a, b, c)]) of the ground over the stand and a margin around it, in world metres.
    Cells without a known height are left out, so the mesh never invents ground beyond the survey."""
    import numpy as np
    if under is None or not under.has_ground() or len(poly) < 3:
        return [], []
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    if step is None:
        step = max(1.0, max(x1 - x0, y1 - y0) / 110.0)
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    gx = x0 + np.arange(nx) * step
    gy = y0 + np.arange(ny) * step
    X, Y = np.meshgrid(gx, gy)
    Z = under.z_many(np.column_stack([X.ravel(), Y.ravel()])).reshape(ny, nx)
    ok = np.isfinite(Z)
    try:
        from shapely.geometry import Polygon
        big = Polygon(poly).buffer(margin)
        ring = list(big.exterior.coords) if big.geom_type == "Polygon" else list(poly)
    except Exception:
        ring = list(poly)
    vid, V, F = {}, [], []

    def vx(i, j):
        k = (i, j)
        if k not in vid:
            vid[k] = len(V)
            V.append((float(gx[i]), float(gy[j]), float(Z[j, i])))
        return vid[k]
    for j in range(ny - 1):
        for i in range(nx - 1):
            if not (ok[j, i] and ok[j, i + 1] and ok[j + 1, i] and ok[j + 1, i + 1]):
                continue
            if not sp.pip(((gx[i] + gx[i + 1]) / 2, (gy[j] + gy[j + 1]) / 2), ring):
                continue
            a, b, c, d = vx(i, j), vx(i + 1, j), vx(i + 1, j + 1), vx(i, j + 1)
            F += [(a, b, c), (a, c, d)]
    return V, F


def write_obj(path, V, F):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# terrain from the survey heights (metres, x east, y north, z up)\no terrain\n")
        for x, y, z in V:
            f.write("v %.3f %.3f %.3f\n" % (x, y, z))
        for a, b, c in F:
            f.write("f %d %d %d\n" % (a + 1, b + 1, c + 1))


def add_to_dxf(msp, V, F, layer="TERRAIN_MESH"):
    for a, b, c in F:
        msp.add_3dface([V[a], V[b], V[c], V[c]], dxfattribs={"layer": layer})


class TerrainDialog(QDialog):
    """A turnable view of the terrain: drag to turn, wheel to zoom, shaded by slope and coloured by height."""

    def __init__(self, parent, V, F, lines=(), title="3D terrain"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(900, 640)
        self.V, self.F, self.lines = V, F, list(lines)
        self.yaw, self.pitch, self.zoom, self.zx = -0.6, 0.9, 1.0, 2.0
        self._drag = None
        lay = QVBoxLayout(self)
        self.view = QWidget()
        self.view.setMinimumSize(600, 420)
        self.view.paintEvent = self._paint
        self.view.mousePressEvent = lambda e: setattr(self, "_drag", e.position())
        self.view.mouseMoveEvent = self._move
        self.view.wheelEvent = self._wheel
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.info = QLabel("")
        row.addWidget(self.info, 1)
        b = QPushButton("Exaggerate height x2")
        b.clicked.connect(self._exag)
        row.addWidget(b)
        c = QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        lay.addLayout(row)
        if V:
            zs = [v[2] for v in V]
            self.zmin, self.zmax = min(zs), max(zs)
            self.cx = sum(v[0] for v in V) / len(V)
            self.cy = sum(v[1] for v in V) / len(V)
            self.span = max(max(v[0] for v in V) - min(v[0] for v in V), max(v[1] for v in V) - min(v[1] for v in V), 1.0)
            self.info.setText("Ground from %.1f m to %.1f m, %d triangles. Drag to turn, wheel to zoom." % (self.zmin, self.zmax, len(F)))

    def _exag(self):
        self.zx = {2.0: 4.0, 4.0: 1.0}.get(self.zx, 2.0)
        self.view.update()

    def _move(self, e):
        if self._drag is not None:
            d = e.position() - self._drag
            self._drag = e.position()
            self.yaw += d.x() * 0.01
            self.pitch = min(1.55, max(0.1, self.pitch + d.y() * 0.01))
            self.view.update()

    def _wheel(self, e):
        self.zoom = min(8.0, max(0.2, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.view.update()

    def _proj(self, p):
        x, y, z = p[0] - self.cx, p[1] - self.cy, (p[2] - self.zmin) * self.zx
        cy_, sy_, cp, sp_ = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        x1, y1 = x * cy_ - y * sy_, x * sy_ + y * cy_
        sc = min(self.view.width(), self.view.height()) / (self.span * 1.25) * self.zoom
        return (self.view.width() / 2 + x1 * sc, self.view.height() / 2 - (z * cp + y1 * sp_) * sc, y1 * cp - z * sp_)

    def _paint(self, _e):
        q = QPainter(self.view)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.fillRect(self.view.rect(), QColor(245, 245, 242))
        if not self.V:
            q.drawText(20, 30, "This drawing has no heights to build a ground from.")
            q.end()
            return
        P = [self._proj(v) for v in self.V]
        tris = sorted(self.F, key=lambda f: -(P[f[0]][2] + P[f[1]][2] + P[f[2]][2]))
        rng = max(self.zmax - self.zmin, 0.01)
        for a, b, c in tris:
            za = (self.V[a][2] + self.V[b][2] + self.V[c][2]) / 3
            t = (za - self.zmin) / rng
            (ax, ay, _), (bx, by, _), (cx, cy, _) = P[a], P[b], P[c]
            nz = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            sh = 0.8 + 0.2 * min(1.0, abs(nz) / 400.0)
            col = QColor.fromRgbF(min(1, (0.55 + 0.4 * t) * sh), min(1, (0.75 - 0.15 * t) * sh), min(1, (0.45 + 0.05 * t) * sh))
            q.setPen(QPen(col, 0.6))
            q.setBrush(col)
            q.drawPolygon(QPolygonF([QPointF(ax, ay), QPointF(bx, by), QPointF(cx, cy)]))
        for pts, colr, w in self.lines:
            q.setPen(QPen(QColor(*colr), w))
            pp = [self._proj(p) for p in pts]
            for u, v in zip(pp, pp[1:]):
                q.drawLine(QPointF(u[0], u[1]), QPointF(v[0], v[1]))
        q.end()
