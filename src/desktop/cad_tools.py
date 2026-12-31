"""Interactive tools shared by the feature preview and reference repair dialogs."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QDialogButtonBox, QLabel
from src.cad.topology import pick
from .view import View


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


def repick(owner, body, solid, kind):
    dialog = QDialog(owner)
    dialog.resize(780, 600)
    dialog.setWindowTitle(f"Repair reference · {body}")
    layout = QVBoxLayout(dialog)
    view = View()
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
