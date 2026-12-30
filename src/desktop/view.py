"""Orthographic display only. Pixel depth and picking never feed the engineering gate."""

import numpy as np
from numba import njit
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QLinearGradient
from PySide6.QtWidgets import QWidget

from .theme import COLORS, SIZE


@njit(cache=True)
def raster(
    points,
    faces,
    ids,
    colors,
    width,
    height,
    edges,
    shaded=True,
    ink=0xFF121926,
    stroke=0,
):
    """Keep the closest triangle and its part ID at each display sample."""
    depth = np.full((height, width), -np.inf)
    pick = np.full((height, width), -1, np.int32)
    pixels = np.zeros((height, width), np.uint32)
    normals = np.zeros((len(faces) + 1, 3))
    surface = np.full((height, width), -1, np.int32)
    for i, face in enumerate(faces):
        a, b, c = points[face[0]], points[face[1]], points[face[2]]
        u, v = b - a, c - a
        nx, ny, nz = np.cross(u, v)
        if nz == 0:
            continue
        normals[i] = np.array([nx, ny, nz]) / np.sqrt(nx * nx + ny * ny + nz * nz)
        light = (-0.18 * nx - 0.58 * ny + 0.78 * nz) / np.sqrt(
            nx * nx + ny * ny + nz * nz
        )
        shade = 0.78 + 0.29 * (light if nz > 0 else -light)
        if not shaded:
            shade = 1.0
        r, g, blue = colors[ids[i]]
        color = (
            0xFF000000
            | min(255, int(r * shade)) << 16
            | min(255, int(g * shade)) << 8
            | min(255, int(blue * shade))
        )
        left = max(0, int(np.ceil(min(a[0], b[0], c[0]))))
        right = min(width - 1, int(max(a[0], b[0], c[0])))
        top = max(0, int(np.ceil(min(a[1], b[1], c[1]))))
        bottom = min(height - 1, int(max(a[1], b[1], c[1])))
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                s = ((x - a[0]) * v[1] - (y - a[1]) * v[0]) / nz
                t = (u[0] * (y - a[1]) - u[1] * (x - a[0])) / nz
                if s >= -1e-9 and t >= -1e-9 and s + t <= 1.000000001:
                    z = a[2] + s * u[2] + t * v[2]
                    if z > depth[y, x]:
                        surface[y, x] = i
                        depth[y, x], pixels[y, x], pick[y, x] = z, color, ids[i]
    if edges:
        for y in range(max(stroke, 1), height - max(stroke, 1)):
            for x in range(max(stroke, 1), width - max(stroke, 1)):
                if pick[y, x] < 0:
                    continue
                for dy, dx in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    f, g = surface[y, x], surface[y + dy, x + dx]
                    if f == g:
                        continue
                    if (
                        pick[y, x] != pick[y + dy, x + dx]
                        or depth[y, x] - depth[y + dy, x + dx] > 8
                        or abs(np.dot(normals[f], normals[g])) < 0.85
                    ):
                        for oy in range(-stroke, stroke + 1):
                            for ox in range(-stroke, stroke + 1):
                                if abs(oy) + abs(ox) <= stroke:
                                    pixels[y + oy, x + ox] = ink
                        break
    return pixels, pick


def rgb(key):
    return QColor(COLORS[key]).getRgb()[:3]


VIEWS = {"Isometric": (30, 28), "Top": (0, 90), "Front": (0, 0), "Right": (90, 0)}


class View(QWidget):
    picked = Signal(int)

    finder = Signal(object)
    activated = Signal(object)
    hit = Signal(int, object)

    def __init__(self, name="Isometric"):
        super().__init__()
        self.setMinimumSize(140, 110)
        self.name = name
        self.shaded = name == "Isometric"
        self.visible = []
        self.motion = None
        self.mode = "select"
        self.start = None
        self.parts = []
        self.selected = -1
        self.grid = self.edges = True
        self.image = None
        self.angle = VIEWS[name]
        self.pan = np.zeros(2)
        self.zoom = 1.0

    def load(self, parts):
        self.parts = parts
        self.selected = -1
        self.meshes = [
            (np.array(p["xyz"]).reshape(-1, 3), np.array(p["indices"]).reshape(-1, 3))
            for p in parts
        ]
        self.set_visible(range(len(parts)))
        self.orient(self.name)

    def share_geometry(self, source):
        self.visible = source.visible
        if self.visible:
            self.points, self.faces, self.ids = source.points, source.faces, source.ids
            self.slices = source.slices
        self.redraw()

    def set_visible(self, indices):
        self.visible = list(indices)
        self.image = None
        if self.visible:
            points, faces, ids, offset = [], [], [], 0
            self.slices = {}
            for i in self.visible:
                xyz, tris = self.meshes[i]
                self.slices[i] = slice(offset, offset + len(xyz))
                points.append(xyz)
                faces.append(tris + offset)
                ids.append(np.full(len(tris), i))
                offset += len(xyz)
            self.points, self.faces, self.ids = map(
                np.concatenate, (points, faces, ids)
            )
        self.update()

    def posed_points(self):
        if not self.motion:
            return self.points
        moving, frame, _ = self.motion
        points = self.points.astype(float, copy=True)
        for part, matrix in moving.items():
            if part in self.slices:
                vertices = points[self.slices[part]]
                vertices[:] = vertices @ matrix[:, :3].T + matrix[:, 3]
        return points

    def basis(self):
        a, e = np.radians(self.angle)
        right = np.array([np.cos(a), np.sin(a), 0])
        toward = np.array([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)])
        return np.array([right, np.cross(right, toward), toward])

    def orient(self, name):
        self.angle = VIEWS[name]
        self.fit()

    def fit(self, *, travel=None):
        if self.parts and self.visible:
            points = self.posed_points()
            if travel is not None:
                points = np.vstack((points, travel))
            proj = points @ self.basis().T
            self.center = ((proj.min(0) + proj.max(0)) / 2) @ self.basis()
            self.extent = np.maximum(np.ptp(proj[:, :2], axis=0), 1e-8)
        self.zoom = 1.0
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
        bg.setColorAt(0, QColor(COLORS["paper"]))
        bg.setColorAt(1, QColor(COLORS["paperBottom"]))
        painter.fillRect(self.rect(), bg)
        if not self.parts or not self.visible:
            painter.setPen(QColor(COLORS["ink"]))
            painter.drawText(
                self.rect(),
                Qt.AlignCenter,
                "All parts hidden" if self.parts else "RealityCAD",
            )
            painter.end()
            return
        basis = self.basis()
        origin = np.array([w / 2, h / 2]) + self.pan
        scale = self.scale()
        if self.grid:
            painter.setRenderHint(QPainter.Antialiasing)
            # Visual reference grid, independent of geometry and measurement.
            for spacing, token in ((10, "minor"), (50, "grid")):
                painter.setPen(QPen(QColor(COLORS[token]), 0.8))
                if self.shaded:
                    if spacing == 10:
                        continue
                    for slope in (-0.5, 0.5):
                        shift = (origin[1] - slope * origin[0]) % spacing
                        for y in range(-w, h + w, spacing):
                            painter.drawLine(
                                QPointF(0, y + shift), QPointF(w, y + shift + slope * w)
                            )
                else:
                    for x in range(int(origin[0]) % spacing, w, spacing):
                        painter.drawLine(x, 0, x, h)
                    for y in range(int(origin[1]) % spacing, h, spacing):
                        painter.drawLine(0, y, w, y)
        if self.image is None:
            colors = np.array(
                [
                    rgb(key if key in ("ll", "rie", "ma") else "metal")
                    for key in (p["id"].split("_")[0] for p in self.parts)
                ]
            )
            if not self.shaded:
                colors[:] = rgb("projection")
            if self.selected >= 0:
                colors[self.selected] = rgb("selected")
            if self.motion:
                moving, frame, obstacles = self.motion
                colors[list(moving)] = rgb("moving")
                for i in obstacles:
                    colors[i] = rgb("collision")
            xyz = (self.posed_points() - self.center) @ basis.T * scale
            xyz[:, :2] += origin
            pixels, hits = raster(
                xyz * 2,
                self.faces,
                self.ids,
                colors,
                w * 2,
                h * 2,
                self.edges or not self.shaded,
                self.shaded,
                QColor(COLORS["ink"]).rgba(),
                SIZE["outline"],
            )
            self.pick = hits[1::2, 1::2].copy()
            self.image = QImage(pixels.data, w * 2, h * 2, QImage.Format_ARGB32).scaled(
                w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
        painter.drawImage(0, 0, self.image)
        painter.setRenderHint(QPainter.Antialiasing)
        if self.motion:
            # Project the exact overlap bounds, even if occluded in this view.
            moving, frame, obstacles = self.motion
            painter.setPen(QPen(QColor(COLORS["collision"]), 2, Qt.DashLine))
            visible_names = {self.parts[i]["id"] for i in self.visible}
            for hit in frame["hits"]:
                if all(name in visible_names for name in hit["parts"]):
                    low, high = np.array(hit["min_mm"]), np.array(hit["max_mm"])
                    center = (
                        origin + basis[:2] @ ((high + low) / 2 - self.center) * scale
                    )
                    half = np.maximum(5, np.abs(basis[:2]) @ (high - low) * scale / 2)
                    painter.drawRect(
                        QRectF(QPointF(*(center - half)), QPointF(*(center + half)))
                    )
        size = SIZE["axis"]
        anchor = QPointF(size + 12, h - size - 12)
        for label, direction, color in zip(
            "XYZ", basis[:2].T, [COLORS["axis" + k] for k in "XYZ"]
        ):
            if np.linalg.norm(direction) > 0.05:
                painter.setPen(QPen(QColor(color), 2))
                painter.drawLine(anchor, anchor + QPointF(*(direction * size)))
                painter.drawText(
                    anchor + QPointF(*(direction * (size + 10))) + QPointF(-4, 4), label
                )
        painter.end()

    def scale(self):
        return (
            0.84
            * self.zoom
            * min(np.array([self.width(), self.height()]) / self.extent)
        )

    def ray(self, pos):
        """Unproject the pixel onto an axis starting in front of the entire model."""
        offset = np.array(
            [pos.x() + 0.5 - self.width() / 2, pos.y() + 0.5 - self.height() / 2]
        )
        right, down, toward = self.basis()
        x, y = (offset - self.pan) / self.scale()
        front = np.max((self.points - self.center) @ toward) + 1.0
        return [
            (self.center + x * right + y * down + front * toward).tolist(),
            (-toward).tolist(),
        ]

    def mousePressEvent(self, e):
        self.activated.emit(self)
        self.start = e.position()
        self.initial = self.angle, self.pan.copy()

    def mouseMoveEvent(self, e):
        if self.start is None:
            return
        delta = e.position() - self.start
        if delta.manhattanLength() < 4:
            return
        (a, b), pan = self.initial
        if self.shaded and e.buttons() & Qt.LeftButton and self.mode != "pan":
            self.angle = (
                (a - delta.x() * 0.4) % 360,
                np.clip(b + delta.y() * 0.4, -90, 90),
            )
        else:
            self.pan = pan + [delta.x(), delta.y()]
        self.redraw()

    def mouseReleaseEvent(self, e):
        start, self.start = self.start, None
        if start is None or (e.position() - start).manhattanLength() >= 4:
            return
        if e.button() == Qt.RightButton:
            self.finder.emit(e.globalPosition().toPoint())
            return
        pos = e.position().toPoint()
        if (
            e.button() == Qt.LeftButton
            and self.image is not None
            and self.rect().contains(pos)
        ):
            i = int(self.pick[pos.y(), pos.x()])
            self.picked.emit(i)
            if i >= 0:
                self.hit.emit(i, self.ray(pos))

    def magnify(self, factor, offset=None):
        zoom = np.clip(self.zoom * factor, 0.03, 100)
        offset = np.zeros(2) if offset is None else offset
        self.pan = offset + (self.pan - offset) * zoom / self.zoom
        self.zoom = zoom
        self.redraw()

    def wheelEvent(self, e):
        self.activated.emit(self)
        offset = np.array(
            [e.position().x() - self.width() / 2, e.position().y() - self.height() / 2]
        )
        self.magnify(1.18 ** (e.angleDelta().y() / 120), offset)
