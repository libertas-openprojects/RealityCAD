"""A single model and selection, with a separate camera for each drawing."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import SIZE, icon
from .view import View

PANES = (
    ("Top", "Top (XY)"),
    ("Front", "Front (XZ)"),
    ("Right", "Right (YZ)"),
    ("Isometric", "Isometric"),
)


class Workspace(QWidget):
    picked = Signal(int)
    finder = Signal(object)
    hit = Signal(int, object)

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(SIZE["gutter"])
        self.views = {}
        self.buttons = {}
        self.single = False
        for n, (name, title) in enumerate(PANES):
            pane = QFrame(objectName="pane")
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            header = QFrame(objectName="paneHeader")
            row = QHBoxLayout(header)
            row.setContentsMargins(7, 0, 2, 0)
            symbol = QLabel()
            symbol.setPixmap(
                icon("Box" if name == "Isometric" else "PanelTop", "ink").pixmap(16, 16)
            )
            row.addWidget(symbol)
            row.addWidget(QLabel(title), 1)
            button = QToolButton(objectName="expand")
            button.setIcon(icon("Expand", "ink"))
            button.setToolTip("Maximize " + name)
            self.buttons[name] = button
            row.addWidget(button)
            layout.addWidget(header)
            view = self.views[name] = View(name)
            view.activated.connect(self.activate)
            view.picked.connect(self.picked)
            view.hit.connect(self.hit)
            view.finder.connect(self.finder)
            button.clicked.connect(
                lambda checked=False, v=view: self.focus_view(
                    None if self.single else v
                )
            )
            layout.addWidget(view, 1)
            grid.addWidget(pane, n // 2, n % 2)
        self.iso = self.active = self.views["Isometric"]

    def activate(self, view):
        self.active = view

    def focus_view(self, target=None):
        self.single = target is not None
        if target:
            self.active = target
        for name, view in self.views.items():
            view.parentWidget().setVisible(not self.single or target is view)
            self.buttons[name].setIcon(
                icon("Minimize" if self.single else "Expand", "ink")
            )
            self.buttons[name].setToolTip(
                "Restore four views" if self.single else "Maximize " + name
            )

    def load(self, parts):
        self.iso.load(parts)
        for view in self.views.values():
            if view is not self.iso:
                view.parts = parts
                view.selected = -1
                view.share_geometry(self.iso)
                view.orient(view.name)

    def set_visible(self, indices):
        self.iso.set_visible(indices)
        for view in self.views.values():
            if view is not self.iso:
                view.share_geometry(self.iso)

    def select(self, index):
        for view in self.views.values():
            view.selected = index
            view.redraw()

    def fit(self):
        for view in self.views.values():
            view.fit()

    def toggle(self, attribute, on):
        for view in self.views.values():
            setattr(view, attribute, on)
            view.redraw()
