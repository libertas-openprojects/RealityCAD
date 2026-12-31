"""Interactive tools shared by the feature preview and reference repair dialogs."""

from threading import Event

import build123d as b
import numpy as np
from PySide6.QtCore import (
    QPointF,
    QTimer,
    QObject,
    Signal,
    Slot,
    QRunnable,
    QThreadPool,
    Qt,
)
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from src.cad.topology import items, pick, resolve, signature

from .theme import COLORS
from .view import View


class PickView(View):
    """Outline the exact picked subshape, including its hidden edges."""

    outlines = ()

    def load(self, parts):
        self.outlines = ()
        super().load(parts)

    def mark(self, item):
        if isinstance(item, b.Vertex):
            self.outlines = [np.array([tuple(item.center())])]
        else:
            self.outlines = [
                np.array(
                    [tuple(x) for x in edge.positions(np.linspace(0, 1, 65).tolist())]
                )
                for edge in item.edges()
            ]
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.outlines or not self.visible:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(COLORS["accent"]), 3))
        for xyz in self.outlines:
            pts = (
                (xyz - self.center) @ self.basis()[:2].T * self.scale()
                + self.pan
                + [self.width() / 2, self.height() / 2]
            )
            if len(pts) == 1:
                painter.drawEllipse(QPointF(*pts[0]), 6, 6)
            else:
                painter.drawPolyline(QPolygonF([QPointF(*pt) for pt in pts]))
        painter.end()


def meshes(bodies):
    result = []
    for key, solid in bodies.items():
        vertices, triangles = solid.tessellate(0.05)
        result.append(dict(id=key, xyz=[tuple(v) for v in vertices], indices=triangles))
    return result


class PreviewResult(QObject):
    ready = Signal(object, object, str)


class PreviewTask(QRunnable):
    """Own all preview geometry. Never tessellate the committed model in a worker."""

    def __init__(self, build, values):
        super().__init__()
        self.build = build
        self.values = values
        self.stop = Event()
        self.result = PreviewResult()

    def run(self):
        if self.stop.is_set():
            return
        try:
            model = self.build(self.values)
            if self.stop.is_set():
                return
            parts = meshes(model.outputs)
            message = (
                f"Preview   ·   {sum(s.volume for s in model.outputs.values()):.6g} mm³"
            )
        except Exception as exc:
            parts, message = [], str(exc)
        if not self.stop.is_set():
            self.result.ready.emit(self.stop, parts, message)


class Preview(QObject):
    def __init__(self, dialog, layout, inputs, values, build):
        super().__init__(dialog)
        self.values, self.build = values, build
        self.task = None
        self.view = View()
        self.view.setMinimumSize(360, 220)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addRow(self.view)
        layout.addRow(self.message)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        for widget in inputs:
            signal = (
                getattr(widget, "textChanged", None)
                or getattr(widget, "currentTextChanged", None)
                or getattr(widget, "toggled", None)
            )
            if signal is not None:
                signal.connect(self.changed)
        dialog.finished.connect(self.cancel)
        self.timer.start(0)

    @Slot()
    def cancel(self):
        self.timer.stop()
        if self.task:
            self.task.stop.set()
            self.task = None

    @Slot()
    def changed(self):
        self.cancel()
        self.message.setText("Updating preview…")
        self.timer.start(250)

    def start(self):
        self.task = PreviewTask(self.build, self.values())
        self.task.result.ready.connect(self.display, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(self.task)

    @Slot(object, object, str)
    def display(self, token, parts, message):
        if self.task and token is self.task.stop and not token.is_set():
            self.view.load(parts)
            self.message.setText(message)


def preview(dialog, layout, inputs, values, build):
    dialog.preview_worker = Preview(dialog, layout, inputs, values, build)


def repick(owner, body, solid, kind, context=None):
    dialog = QDialog(owner)
    dialog.resize(780, 600)
    dialog.setWindowTitle(f"Repair reference · {body}")
    layout = QVBoxLayout(dialog)
    if context:
        label = QLabel("Affected · " + context)
        label.setWordWrap(True)
        layout.addWidget(label)
    view = PickView()
    view.load(meshes({body: solid}))
    layout.addWidget(view)
    candidates = list(items(solid, kind))
    choices = QComboBox()
    choices.addItem(f"Click a {kind} or choose one by centre (mm)…")
    for i, item in enumerate(candidates, 1):
        centre = item.center() if kind == "vertex" else item.center(b.CenterOf.MASS)
        geometry = "Point" if kind == "vertex" else item.geom_type.name
        choices.addItem(f"{i} · {geometry} · " + ", ".join(f"{n:.6g}" for n in centre))
    layout.addWidget(choices)
    status = QLabel(
        "Confirm the highlighted replacement. Hidden edges are outlined too."
    )
    layout.addWidget(status)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    ok = buttons.button(QDialogButtonBox.Ok)
    ok.setEnabled(False)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    result = None

    def highlight(index):
        nonlocal result
        result = None
        ok.setEnabled(False)
        view.outlines = ()
        view.update()
        if not index:
            status.setText(f"Choose a replacement {kind}.")
            return
        try:
            item = candidates[index - 1]
            view.mark(item)
            ref = signature(solid, kind, item)
            if not resolve(solid, ref).is_same(item):
                raise ValueError("Unstable pick")
            result = ref
            status.setText("Check the highlighted replacement before confirming.")
            ok.setEnabled(True)
        except Exception as exc:
            status.setText(str(exc))

    def select(index, ray):
        try:
            ref = pick(solid, kind, ray, 12 / view.scale())
            item = resolve(solid, ref)
            choices.setCurrentIndex(
                next(i for i, c in enumerate(candidates, 1) if c.is_same(item))
            )
        except Exception as exc:
            choices.setCurrentIndex(0)
            status.setText(str(exc))

    choices.currentIndexChanged.connect(highlight)
    view.hit.connect(select)
    if dialog.exec():
        return result
