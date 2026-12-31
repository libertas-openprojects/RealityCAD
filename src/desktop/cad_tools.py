"""Interactive tools shared by the feature preview and reference repair dialogs."""

import build123d as b
import numpy as np
from PySide6.QtCore import QPointF, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from src.cad.topology import pick, resolve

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


def preview(dialog, layout, inputs, values, build):
    view = View()
    view.setMinimumSize(360, 220)
    message = QLabel()
    message.setWordWrap(True)
    layout.addRow(view)
    layout.addRow(message)
    timer = QTimer(dialog)
    timer.setSingleShot(True)

    def refresh():
        try:
            model = build(values())
            view.load(meshes(model.outputs))
            message.setText(
                f"Preview   ·   {sum(s.volume for s in model.outputs.values()):.6g} mm³"
            )
        except Exception as exc:
            view.load([])
            message.setText(str(exc))

    timer.timeout.connect(refresh)
    for widget in inputs:
        signal = getattr(widget, "textChanged", None) or getattr(
            widget, "currentTextChanged", None
        )
        if signal is not None:
            signal.connect(lambda *_: timer.start(250))
    timer.start(0)
    dialog.finished.connect(timer.stop)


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
    status = QLabel(f"Rotate the model and click a replacement {kind}.")
    layout.addWidget(status)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    ok = buttons.button(QDialogButtonBox.Ok)
    ok.setEnabled(False)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    result = None

    def select(index, ray):
        nonlocal result
        try:
            result = pick(solid, kind, ray, 12 / view.scale())
            view.mark(resolve(solid, result))
            status.setText(
                f"{kind} · {result['geometry']} · relative centre "
                + ", ".join(f"{n:.4g}" for n in result["center"])
            )
            ok.setEnabled(True)
        except Exception as exc:
            ok.setEnabled(False)
            status.setText(str(exc))

    view.hit.connect(select)
    if dialog.exec():
        return result
