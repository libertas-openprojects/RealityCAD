"""Orthographic display only. Pixel depth and picking never feed the engineering gate."""
import numpy as np
from numba import njit
from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QLinearGradient
from PySide6.QtWidgets import QWidget


@njit(cache=True)
def raster(points, faces, ids, colors, width, height, edges):
    """Keep the closest triangle and its part ID at each display sample."""
    depth = np.full((height, width), -np.inf)
    pick = np.full((height, width), -1, np.int32)
    pixels = np.zeros((height, width), np.uint32)
    normals = np.zeros((len(faces)+1, 3))
    surface = np.full((height, width), -1, np.int32)
    for i, face in enumerate(faces):
        a, b, c = points[face[0]], points[face[1]], points[face[2]]
        u, v = b - a, c - a
        nx, ny, nz = np.cross(u, v)
        if nz == 0:
            continue
        normals[i] = np.array([nx, ny, nz]) / np.sqrt(nx*nx + ny*ny + nz*nz)
        light = (0.25*nx + 0.6*ny + 0.76*nz) / np.sqrt(nx*nx + ny*ny + nz*nz)
        shade = 0.73 + 0.33 * (light if nz > 0 else -light)
        r, g, blue = colors[ids[i]]
        color = (0xff000000 | min(255, int(r*shade)) << 16 |
                 min(255, int(g*shade)) << 8 | min(255, int(blue*shade)))
        left = max(0, int(np.ceil(min(a[0], b[0], c[0]))))
        right = min(width-1, int(max(a[0], b[0], c[0])))
        top = max(0, int(np.ceil(min(a[1], b[1], c[1]))))
        bottom = min(height-1, int(max(a[1], b[1], c[1])))
        for y in range(top, bottom+1):
            for x in range(left, right+1):
                s = ((x-a[0])*v[1] - (y-a[1])*v[0])/nz
                t = (u[0]*(y-a[1]) - u[1]*(x-a[0]))/nz
                if s >= -1e-9 and t >= -1e-9 and s+t <= 1.000000001:
                    z = a[2] + s*u[2] + t*v[2]
                    if z > depth[y, x]:
                        surface[y, x] = i
                        depth[y, x], pixels[y, x], pick[y, x] = z, color, ids[i]
    if edges:
        for y in range(1, height-1):
            for x in range(1, width-1):
                if pick[y, x] < 0:
                    continue
                for dy, dx in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    f, g = surface[y, x], surface[y+dy, x+dx]
                    if f == g:
                        continue
                    if (pick[y, x] != pick[y+dy, x+dx] or depth[y, x]-depth[y+dy, x+dx] > 8
                            or abs(np.dot(normals[f], normals[g])) < .85):
                        pixels[y, x] = 0xff293a50
                        break
    return pixels, pick


PALETTE = dict(ll=(93, 220, 207), rie=(159, 189, 255), ma=(255, 195, 106))
VIEWS = {"Isometric": (30, 28), "Top": (0, 90), "Front": (0, 0), "Right": (90, 0)}


class View(QWidget):
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(260, 240)
        self.parts = []
        self.selected = -1
        self.grid = self.edges = True
        self.image = None
        self.angle = VIEWS["Isometric"]
        self.pan = np.zeros(2)
        self.zoom = 1.

    def load(self, parts):
        self.parts = parts
        self.selected = -1
        self.meshes = [(np.array(p["xyz"]).reshape(-1, 3),
                        np.array(p["indices"]).reshape(-1, 3)) for p in parts]
        self.set_visible(range(len(parts)))
        self.orient("Isometric")

    def set_visible(self, indices):
        self.visible = list(indices)
        self.image = None
        if self.visible:
            points, faces, ids, offset = [], [], [], 0
            for i in self.visible:
                xyz, tris = self.meshes[i]
                points.append(xyz)
                faces.append(tris+offset)
                ids.append(np.full(len(tris), i))
                offset += len(xyz)
            self.points, self.faces, self.ids = map(np.concatenate, (points, faces, ids))
        self.update()

    def basis(self):
        a, e = np.radians(self.angle)
        right = np.array([np.cos(a), np.sin(a), 0])
        toward = np.array([np.sin(a)*np.cos(e), -np.cos(a)*np.cos(e), np.sin(e)])
        return np.array([right, np.cross(right, toward), toward])

    def orient(self, name):
        self.angle = VIEWS[name]
        self.fit()

    def fit(self):
        if self.parts and self.visible:
            proj = self.points @ self.basis().T
            self.center = ((proj.min(0)+proj.max(0))/2) @ self.basis()
            self.extent = np.maximum(np.ptp(proj[:, :2], axis=0), 1e-8)
        self.zoom = 1.
        self.pan[:] = 0
        self.redraw()

    def redraw(self):
        self.image = None
        self.update()

    def resizeEvent(self, event):
        self.redraw()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        painter = QPainter(self)
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0, QColor("#172439"))
        bg.setColorAt(1, QColor("#354861"))
        painter.fillRect(self.rect(), bg)
        if not self.parts or not self.visible:
            painter.setPen(QColor("#aebdd0"))
            painter.drawText(self.rect(), Qt.AlignCenter, "All parts hidden" if self.parts else "RealityCAD")
            painter.end()
            return
        basis = self.basis()
        origin = np.array([w/2, h/2]) + self.pan
        scale = .86 * self.zoom * min(np.array([w, h])/self.extent)
        if self.grid:
            painter.setPen(QColor("#35465d"))
            step = 10**np.round(np.log10(42/scale))
            radius = int(np.hypot(w, h)/(scale*step))+2
            # A visual workplane through the lowest visible point.
            plane = self.points[:, 2].min() - self.center[2]
            for i in range(-radius, radius+1):
                for axis in (0, 1):
                    line = np.array([[i*step, -radius*step, plane], [i*step, radius*step, plane]])
                    if axis:
                        line[:, [0, 1]] = line[:, [1, 0]]
                    p, q = (line @ basis[:2].T) * scale + origin
                    painter.drawLine(QPointF(*p), QPointF(*q))
        if self.image is None:
            colors = np.array([PALETTE.get(p["id"].split("_")[0], (194, 212, 233))
                               for p in self.parts])
            if self.selected >= 0:
                colors[self.selected] = (255, 115, 91)
            xyz = (self.points - self.center) @ basis.T * scale
            xyz[:, :2] += origin
            pixels, hits = raster(xyz*2, self.faces, self.ids, colors, w*2, h*2, self.edges)
            self.pick = hits[1::2, 1::2].copy()
            self.image = QImage(pixels.data, w*2, h*2, QImage.Format_ARGB32).scaled(
                w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        painter.drawImage(0, 0, self.image)
        painter.setRenderHint(QPainter.Antialiasing)
        anchor = QPointF(58, h-58)
        for label, direction, color in zip("XYZ", basis[:2].T, ["#ff887b", "#70efc0", "#78bcff"]):
            if np.linalg.norm(direction) > .05:
                painter.setPen(QPen(QColor(color), 2))
                painter.drawLine(anchor, anchor+QPointF(*(direction*30)))
                painter.drawText(anchor+QPointF(*(direction*42))+QPointF(-4, 4), label)
        painter.end()

    def mousePressEvent(self, e):
        self.start = e.position()
        self.initial = self.angle, self.pan.copy()

    def mouseMoveEvent(self, e):
        delta = e.position()-self.start
        (a, b), pan = self.initial
        if e.buttons() & Qt.LeftButton:
            self.angle = ((a-delta.x()*.4) % 360, np.clip(b+delta.y()*.4, -90, 90))
        else:
            self.pan = pan + [delta.x(), delta.y()]
        self.redraw()

    def mouseReleaseEvent(self, e):
        if (e.button() == Qt.LeftButton and self.image is not None
                and (e.position()-self.start).manhattanLength() < 4 and self.rect().contains(e.position().toPoint())):
            self.picked.emit(int(self.pick[e.position().toPoint().y(), e.position().toPoint().x()]))

    def wheelEvent(self, e):
        zoom = np.clip(self.zoom * 1.18**(e.angleDelta().y()/120), .03, 100)
        offset = np.array([e.position().x()-self.width()/2, e.position().y()-self.height()/2])
        self.pan = offset + (self.pan-offset)*zoom/self.zoom
        self.zoom = zoom
        self.redraw()
