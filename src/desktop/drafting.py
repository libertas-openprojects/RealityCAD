"""Model-plane drawing. Screen tessellation is exclusively for the sketch preview."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .theme import COLORS


class Canvas(QWidget):
    drawn = Signal(str, list)
    selected = Signal(str)
    edit_rule = Signal(int)
    moved = Signal(str, object)
    finder = Signal(object)
    position = Signal(str)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(320, 260)
        self.scale = 8.0
        self.pan = QPointF()
        self.snap = True
        self.drag = None
        self.moving = None
        self.tool = ""
        self.pending = []
        self.cursor_xy = None
        self.picked = []
        self.labels = []
        self.rules = []
        self.guides = []
        self.mobile = set()
        self.points = {}
        self.lines = []

    def load(self, sketch, profile):
        self.pending = []
        self.picked = []
        self.rules = sketch.get("constraints", []) if profile else []
        self.labels = []
        self.mobile = profile.diagnostics["moving"] if profile else set()
        self.points = profile.points if profile else {}
        self.moving = None
        self.lines = []
        if profile:
            for e, curve in zip(sketch["entities"], profile.curves, strict=True):
                local = profile.plane.to_local_coords(curve)
                for edge in local.edges():
                    self.lines.append(
                        (
                            e.get("construction", False),
                            [
                                (v.X, v.Y)
                                for v in edge.positions(
                                    [i / 96 for i in range(97)]
                                    if edge.geom_type.name != "LINE"
                                    else [0, 1]
                                )
                            ],
                        )
                    )
        segments = [line for _, line in self.lines if len(line) == 2]
        self.guides = []
        for i, ((x, y), (u, v)) in enumerate(segments):
            self.guides.append(((x + u) / 2, (y + v) / 2))
            dx, dy = u - x, v - y
            for (a, b), (c, d) in segments[:i]:
                ex, ey = c - a, d - b
                det = dx * ey - dy * ex
                if det:
                    t = ((a - x) * ey - (b - y) * ex) / det
                    q = ((a - x) * dy - (b - y) * dx) / det
                    if 0 <= t <= 1 and 0 <= q <= 1:
                        self.guides.append((x + t * dx, y + t * dy))
        self.update()

    def choose(self, tool):
        self.moving = None
        self.picked = []
        self.tool = tool
        self.pending = []
        self.setCursor(Qt.CrossCursor if tool else Qt.ArrowCursor)
        self.update()

    def origin(self):
        return QPointF(self.width() / 2, self.height() / 2) + self.pan

    def screen(self, xy):
        x, y = xy
        return self.origin() + QPointF(x, -y) * self.scale

    def fit(self):
        coords = [p for _, line in self.lines for p in line]
        self.pan = QPointF()
        self.scale = 8.0
        if coords:
            xs, ys = zip(*coords)
            self.scale = (
                min(
                    self.width() / max(1, max(xs) - min(xs)),
                    self.height() / max(1, max(ys) - min(ys)),
                )
                * 0.8
            )
            self.pan = QPointF(-max(xs) - min(xs), max(ys) + min(ys)) * self.scale / 2
        self.update()

    def wheelEvent(self, event):
        before = self.scale
        self.scale = min(
            1e5, max(0.001, before * 1.2 ** (event.angleDelta().y() / 120))
        )
        self.pan += (event.position() - self.origin()) * (1 - self.scale / before)
        self.update()

    def locate(self, pos):
        delta = pos - self.origin()
        for key, p in self.points.items():
            if (self.screen(p) - pos).manhattanLength() < 8:
                return key, p
        if (
            self.pending
            and (self.screen(self.pending[0][1]) - pos).manhattanLength() < 8
        ):
            return self.pending[0]
        if self.snap and (self.tool or self.moving):
            for point in self.guides:
                if (self.screen(point) - pos).manhattanLength() < 8:
                    return None, point
        x, y = delta.x() / self.scale, -delta.y() / self.scale
        return None, (round(x), round(y)) if self.snap else (x, y)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += event.position() - self.drag
            self.drag = event.position()
        name, self.cursor_xy = self.locate(event.position())
        x, y = self.cursor_xy
        self.position.emit(f"{name or ''}   X {x:.5g}    Y {y:.5g} mm")
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        if self.moving and event.button() == Qt.LeftButton:
            key, self.moving = self.moving, None
            _, xy = self.locate(event.position())
            if xy != self.points[key]:
                self.moved.emit(key, xy)
            self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and not self.tool:
            for index, box in enumerate(self.labels):
                if box.contains(event.position()):
                    self.moving = None
                    self.edit_rule.emit(index)
                    return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.finder.emit(event.globalPosition().toPoint())
            return
        if event.button() == Qt.MiddleButton:
            self.drag = event.position()
            return
        point = self.locate(event.position())
        if not self.tool:
            if point[0]:
                self.picked = (self.picked + [point[0]])[-4:]
                self.moving = point[0]
                self.selected.emit(point[0])
            else:
                self.picked = []
            self.update()
            return
        if (
            self.tool == "polygon"
            and len(self.pending) >= 3
            and point == self.pending[0]
        ):
            self.drawn.emit(self.tool, self.pending)
            self.pending = []
        else:
            self.pending.append(point)
            if len(self.pending) == {"arc": 3, "slot": 3, "polygon": -1}.get(
                self.tool, 2
            ):
                self.drawn.emit(self.tool, self.pending)
                self.pending = []
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(COLORS["paper"]))
        p.setRenderHint(QPainter.Antialiasing)
        origin = self.origin()
        spacing = self.scale * 10 ** math.ceil(math.log10(20 / self.scale))
        p.setPen(QColor(COLORS["grid"]))
        for i in range(int(self.width() / spacing) + 1):
            x = int(origin.x() % spacing + spacing * i)
            p.drawLine(x, 0, x, self.height())
        for i in range(int(self.height() / spacing) + 1):
            y = int(origin.y() % spacing + spacing * i)
            p.drawLine(0, y, self.width(), y)
        p.setPen(QColor(COLORS["axisX"]))
        p.drawLine(0, int(origin.y()), self.width(), int(origin.y()))
        p.setPen(QColor(COLORS["axisY"]))
        p.drawLine(int(origin.x()), 0, int(origin.x()), self.height())
        for construction, line in self.lines:
            p.setPen(
                QPen(
                    QColor(COLORS["axisZ" if construction else "ink"]),
                    2,
                    Qt.DashLine if construction else Qt.SolidLine,
                )
            )
            p.drawPolyline(QPolygonF([self.screen(x) for x in line]))
        p.setPen(QColor(COLORS["accent"]))
        for key, point in self.points.items():
            pos = self.screen(point)
            if key in self.mobile:
                p.drawEllipse(pos, 6, 6)
            if key in self.picked:
                p.drawEllipse(pos, 9, 9)
            p.drawEllipse(pos, 3, 3)
            p.drawText(pos + QPointF(5, -6), key)
        self.labels = []
        for i, rule in enumerate(self.rules):
            a, b = (self.screen(self.points[key]) for key in rule["points"][:2])
            label = f"#{i + 1} {rule['kind']} " + str(rule.get("value", ""))
            box = QRectF(
                (a.x() + b.x()) / 2 + 6,
                (a.y() + b.y()) / 2 + 6,
                p.fontMetrics().horizontalAdvance(label) + 10,
                p.fontMetrics().height() + 4,
            )
            while any(box.intersects(prev) for prev in self.labels):
                box.translate(0, box.height())
            self.labels.append(box)
            p.fillRect(box, QColor(COLORS["paper"]))
            p.drawText(box, Qt.AlignCenter, label)
        if self.moving and self.cursor_xy:
            p.drawLine(
                self.screen(self.points[self.moving]), self.screen(self.cursor_xy)
            )
            p.drawEllipse(self.screen(self.cursor_xy), 5, 5)
        if self.pending and self.cursor_xy:
            coords = [self.screen(x) for _, x in self.pending] + [
                self.screen(self.cursor_xy)
            ]
            p.setPen(QPen(QColor(COLORS["accent"]), 2, Qt.DashLine))
            if self.tool == "rectangle":
                p.drawRect(QRectF(*coords).normalized())
            elif self.tool == "circle":
                d = coords[1] - coords[0]
                r = math.hypot(d.x(), d.y())
                p.drawEllipse(coords[0], r, r)
            else:
                p.drawPolyline(QPolygonF(coords))
        p.setPen(QColor(COLORS["ink"]))
        p.drawText(
            14,
            24,
            f"Grid {spacing / self.scale:g} mm   ·   "
            + ("Snap 1 mm" if self.snap else "Free placement"),
        )
        p.end()
