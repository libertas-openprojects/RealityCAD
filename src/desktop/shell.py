"""Qt layout builders. Application behavior lives in Window and its shared actions."""

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenuBar,
    QStackedWidget,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from .commands import PHASES, TOOLBAR
from .theme import icon, COLORS, SIZE


def row(parent, margin=0, spacing=4):
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(margin, 0, margin, 0)
    layout.setSpacing(spacing)
    return layout


def tool(symbol, tip, callback):
    button = QToolButton()
    button.setIcon(icon(symbol))
    button.setToolTip(tip)
    button.clicked.connect(callback)
    return button


def header(w):
    container = QWidget(objectName="header")
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    title = QFrame(objectName="title")
    line = row(title, 12, 9)
    logo = QLabel()
    logo.setPixmap(w.windowIcon().pixmap(26, 26))
    line.addWidget(logo)
    line.addWidget(QLabel("RealityCAD", objectName="brand"))
    w.menus = QMenuBar()
    w.menus.setNativeMenuBar(False)
    line.addWidget(w.menus, 1)
    w.title_line = line
    w.collapse = tool("ChevronUp", "Collapse or expand toolbar", w.toggle_toolbar)
    line.addWidget(w.collapse)
    layout.addWidget(title)
    w.strip = QFrame(objectName="strip")
    tools = row(w.strip, 8)
    w.bar = QToolBar()
    w.bar.setIconSize(QSize(SIZE["tool"], SIZE["tool"]))
    w.bar.setToolButtonStyle(Qt.ToolButtonIconOnly)
    tools.addWidget(w.bar, 1)
    w.profile = QComboBox()
    w.profile.addItems(
        ["Assembly checks", "Assembly + systems", "Chamber buckling · FINAL"]
    )
    w.profile.setToolTip("Gate profile")
    tools.addWidget(w.profile)
    w.run = QPushButton(icon("Play"), " Run gate", objectName="run")
    w.run.clicked.connect(w.check)
    tools.addWidget(w.run)
    layout.addWidget(w.strip)
    w.setMenuWidget(container)


def toolbar(w):
    for i, group in enumerate(TOOLBAR):
        if i:
            w.bar.addSeparator()
        for key in group:
            w.bar.addAction(w.actions_by_id[key])


class Rail(QFrame):
    def __init__(self, owner):
        super().__init__(objectName="rail")
        self.setFixedWidth(SIZE["rail"])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 7, 5, 6)
        layout.setSpacing(0)
        self.buttons = []
        for i, (name, image, target) in enumerate(PHASES):
            button = QToolButton(objectName="phase")
            button.setFixedHeight(SIZE["phaseHeight"] - 8)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            button.setText(f"  {i + 1}")
            button.setIcon(icon(image))
            button.setIconSize(QSize(26, 26))
            button.setCheckable(True)
            button.setStatusTip(name)
            button.setAccessibleName(name)
            button.clicked.connect(lambda checked=False, t=target: owner.phase(t))
            layout.addWidget(button)
            layout.addSpacing(8)
            self.buttons.append(button)
        layout.addStretch()
        settings = tool(
            "Settings", "Display tools", lambda: owner.open_finder(group="Display")
        )
        settings.setIconSize(QSize(24, 24))
        layout.addWidget(settings, alignment=Qt.AlignHCenter)
        self.mark("measure")

    def mark(self, target):
        self.target = target
        for (_, _, key), button in zip(PHASES, self.buttons):
            button.setChecked(key == target)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(COLORS["muted"]), 1))
        centers = [b.geometry().center().y() for b in self.buttons]
        painter.drawLine(13, centers[0], 13, centers[-1])
        for y, button in zip(centers, self.buttons):
            active = button.isChecked()
            painter.setBrush(QColor(COLORS["text"]))
            painter.setPen(QPen(QColor(COLORS["accent" if active else "line"]), 2))
            r = 6 if active else 4
            painter.drawEllipse(13 - r, y - r, r * 2, r * 2)
        painter.end()


def inspector(w):
    w.dock = QDockWidget("Assembly", w)
    w.dock.setMinimumWidth(264)
    w.dock.setFeatures(
        QDockWidget.DockWidgetClosable
        | QDockWidget.DockWidgetMovable
        | QDockWidget.DockWidgetFloatable
    )
    w.dock.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
    w.addDockWidget(Qt.RightDockWidgetArea, w.dock)
    split = w.split = QSplitter(Qt.Vertical)
    split.setChildrenCollapsible(False)
    w.dock.setWidget(split)

    def panel():
        content = QFrame(objectName="panel")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(7, 5, 7, 6)
        layout.setSpacing(4)
        split.addWidget(content)
        return layout

    tree = panel()
    w.search = QLineEdit(placeholderText="Find a part…")
    w.search.addAction(icon("Search", "muted"), QLineEdit.LeadingPosition)
    w.search.setClearButtonEnabled(True)
    w.search.textChanged.connect(w.filter)
    tree.addWidget(w.search)
    w.tree = QTreeWidget()
    w.tree.setHeaderHidden(True)
    w.tree.setIndentation(16)
    w.tree.setUniformRowHeights(True)
    w.tree.itemChanged.connect(w.visibility)
    w.tree.currentItemChanged.connect(w.select)
    tree.addWidget(w.tree)
    w.tabs = QTabWidget()
    w.tabs.setDocumentMode(True)
    w.tabs.setElideMode(Qt.ElideRight)
    w.props = QTextBrowser()
    w.details = QTextBrowser()
    w.details.setOpenLinks(False)
    w.details.anchorClicked.connect(w.focus_pair)
    w.measure_panel = QWidget()
    measure = QVBoxLayout(w.measure_panel)
    measure.setContentsMargins(5, 5, 5, 5)
    buttons = QHBoxLayout()
    for key in ("distance", "angle", "radius", "area", "select"):
        button = QToolButton()
        button.setDefaultAction(w.actions_by_id[key])
        buttons.addWidget(button)
    measure.addLayout(buttons)
    w.measure_info = QTextBrowser()
    w.measure_info.setPlainText(
        "Pick a tool above or right-click a drawing for Finder."
    )
    measure.addWidget(w.measure_info)
    for widget, symbol, label in (
        (w.props, "SlidersHorizontal", "Properties"),
        (w.details, "CircleCheck", "Checks"),
        (w.measure_panel, "Ruler", "Measure"),
    ):
        w.tabs.addTab(widget, icon(symbol), label)
    split.addWidget(w.tabs)
    reports = w.reports = QStackedWidget()
    split.addWidget(reports)
    static = QFrame(objectName="panel")
    reports.addWidget(static)
    reports.addWidget(w.motion.results)
    gate = QVBoxLayout(static)
    gate.setContentsMargins(7, 5, 7, 6)
    gate.setSpacing(4)
    heading = QHBoxLayout()
    heading.addWidget(QLabel("Gate report", objectName="heading"), 1)
    w.badge = QLabel(objectName="badge")
    heading.addWidget(w.badge)
    gate.addLayout(heading)
    w.report = QTextBrowser()
    w.report.setOpenLinks(False)
    w.report.anchorClicked.connect(w.focus_pair)
    gate.addWidget(w.report)
    w.note = QPushButton(icon("FileText"), "Save V&&V note…")
    w.note.clicked.connect(lambda: w.export(True))
    gate.addWidget(w.note)
    w.save = QPushButton(icon("Download"), "Export manifest…")
    w.save.clicked.connect(lambda: w.export(False))
    gate.addWidget(w.save)
    split.setSizes([360, 185, 255])
    w.resizeDocks([w.dock], [SIZE["inspector"]], Qt.Horizontal)
