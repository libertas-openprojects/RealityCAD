"""Desktop controller. Layout, style, command placement and CAD run separately."""

import gzip
from html import escape
import json
from pathlib import Path
import shutil
import sys
import tempfile
from uuid import uuid4

import numpy as np
from PySide6.QtCore import Qt, QProcess, QSignalBlocker, QUrl
from PySide6.QtGui import QAction, QCursor, QTextDocument
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QPushButton,
    QMainWindow,
    QStackedWidget,
    QMessageBox,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.gui.worker import VARIANTS, PROFILES
from . import shell
from .commands import GROUPS, PHASES
from .finder import Finder
from .shortcuts import Bindings, ShortcutDialog
from .measure import TOOLS
from .motion import MotionPanel
from .scenario import ScenarioEditor, ScenarioResults
from .panes import Workspace
from .theme import COLORS, SIZE, stylesheet, icon

FILES = Path("build/gui")
GROUPS_BY_ID = {"ll": "Load lock", "rie": "RIE chamber", "ma": "Mask aligner"}
CHECKS = {
    "check_zero": "Process constraints",
    "assembly": "Geometry validity",
    "seating": "Module seating",
    "envelope": "Envelope and gaps",
    "mounting": "Mount alignment",
    "transfer": "Transfer planes",
    "access": "Access clearance",
}


def title(key):
    return key.replace("_", " ").capitalize()


def section(name, body):
    return f'<h4 style="color:{COLORS["muted"]}">{name}</h4>{body}'


def table(rows):
    cells = "".join(
        f'<tr><td bgcolor="{COLORS["raised"]}">{escape(k)}</td>'
        f'<td bgcolor="{COLORS["base"]}">{escape(str(v))}</td></tr>'
        for k, v in rows
    )
    return f'<table width="100%" cellspacing="1" cellpadding="4">{cells}</table>'


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        FILES.mkdir(parents=True, exist_ok=True)
        self.resize(1500, 940)
        self.setWindowIcon(icon("Box", "good"))
        self.setStyleSheet(stylesheet())
        self.output = self.job = self.measuring = None
        self.compatible = False
        self.items = []
        self.scenarios = {}
        self.actions_by_id = {}
        self.editor = None
        self.inspection_title = "RealityCAD"
        self.cad_toolbar = True
        shell.header(self)
        self.space = Workspace()
        self.view = self.space.iso
        body = QWidget()
        layout = shell.row(body, 3, SIZE["gutter"])
        self.rail = shell.Rail(self)
        layout.addWidget(self.rail)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.inspection = QWidget()
        self.pages.addWidget(self.inspection)
        center = QVBoxLayout(self.inspection)
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(SIZE["gutter"])
        center.addWidget(self.space, 1)
        self.motion = MotionPanel(self)
        center.addWidget(self.motion)
        self.setCentralWidget(body)
        self.bind_actions()
        self.shared_commands = {
            "modelNew",
            "quit",
            *("phase." + target for _, _, target in PHASES),
        }
        for key in self.shared_commands:
            self.addAction(self.actions_by_id[key])
        shell.toolbar(self)
        shell.inspector(self)
        self.dock.visibilityChanged.connect(self.actions_by_id["inspector"].setChecked)
        self.space.picked.connect(self.pick)
        self.space.hit.connect(self.measure_hit)
        self.space.finder.connect(self.open_finder)
        self.finder = Finder(self, self.actions_by_id)
        self.source_revision = None
        self.snapshot_status = QPushButton()
        self.snapshot_status.hide()
        self.snapshot_status.clicked.connect(self.refresh_snapshot)
        self.statusBar().addPermanentWidget(self.snapshot_status)
        self.count = QLabel()
        self.statusBar().addPermanentWidget(self.count)
        self.hints = QLabel()
        self.statusBar().addWidget(self.hints)
        self.bindings = Bindings(self.actions_by_id, self.menus)
        try:
            self.bindings.load()
        except (ValueError, OSError) as exc:
            self.statusBar().showMessage(f"Using default shortcuts. {exc}", 10000)
        self.apply_shortcuts()
        self.controls()

    def bind_actions(self):
        def add(key, name, symbol, callback, shortcut="", color="text", checked=None):
            action = QAction(icon(symbol, color), name, self)
            action.setProperty("section", menu.title().replace("&", ""))
            if shortcut:
                action.setShortcut(shortcut)
            if checked is not None:
                action.setCheckable(True)
                action.setChecked(checked)
            action.triggered.connect(callback)
            menu.addAction(action)
            self.actions_by_id[key] = action
            return action

        menu = self.menus.addMenu("&File")
        add(
            "modelNew",
            "New parametric model…",
            "Box",
            lambda: self.modeller(),
            "Ctrl+N",
        )
        add("modelOpen", "Open RealityCAD project…", "FolderOpen", self.open_project)
        self.open_file = add(
            "open", "Open STEP…", "FolderOpen", self.browse, "Ctrl+O", "gold"
        )
        add("baseline", "Reference assembly", "FileBox", lambda: self.load("baseline"))
        self.examples = menu.addMenu("Examples")
        file_menu, menu = menu, self.examples
        for key in ["baseline", *VARIANTS]:
            name = "Machine assembly" if key == "baseline" else title(key)
            add(
                "example." + key,
                name,
                "FileBox",
                lambda checked=False, k=key: self.load(k),
            )
        menu = file_menu
        menu.addSeparator()
        add(
            "image",
            "Save viewport…",
            "FileImage",
            self.save_image,
            "Ctrl+Shift+S",
            "focus",
        )
        add("export", "Export manifest…", "Download", lambda: self.export(False))
        add("note", "Save V&&V note…", "FileText", lambda: self.export(True))
        add("quit", "Quit", "X", self.close, "Ctrl+Q")

        menu = self.menus.addMenu("&View")
        add(
            "quad",
            "Four views",
            "Grid2X2",
            lambda: self.space.focus_view(),
            "4",
            "focus",
        )
        for name, key, symbol in (
            ("Top", "top", "PanelTop"),
            ("Front", "front", "Square"),
            ("Right", "right", "PanelRight"),
            ("Isometric", "iso", "Box"),
        ):
            add(
                key,
                name,
                symbol,
                lambda checked=False, n=name: self.maximize(n),
                color="focus",
            )
        menu.addSeparator()
        add("fit", "Fit all views", "Maximize", self.space.fit, "F")
        add("reset", "Reset cameras", "Rotate3d", self.reset_views)
        add(
            "pan",
            "Pan with left drag",
            "Move",
            lambda on: self.mode("pan" if on else "select"),
            "P",
            checked=False,
        )
        add("zoomIn", "Zoom in", "ZoomIn", lambda: self.space.active.magnify(1.25), "+")
        add(
            "zoomOut",
            "Zoom out",
            "ZoomOut",
            lambda: self.space.active.magnify(0.8),
            "-",
        )
        for name, symbol in (("Grid", "Grid3X3"), ("Edges", "Cuboid")):
            add(
                name.lower(),
                name,
                symbol,
                lambda on, n=name.lower(): self.space.toggle(n, on),
                name[0],
                checked=True,
            )
        add("toolbar", "Toolbar", "Layers", self.toggle_toolbar, checked=True)
        add(
            "inspector",
            "Inspector",
            "SlidersHorizontal",
            lambda on: self.dock.setVisible(on),
            checked=True,
        )

        menu = self.menus.addMenu("&Assembly")
        add(
            "select",
            "Select",
            "MousePointer2",
            lambda: self.mode("select"),
            "Esc",
            checked=True,
        )
        add("find", "Find a part", "Search", lambda: self.phase("find"), "Ctrl+F")
        self.isolate = add(
            "isolate", "Isolate selection", "Focus", self.isolate_selected, "I", "gold"
        )
        self.isolate.setEnabled(False)
        add(
            "all",
            "Show all",
            "Eye",
            lambda: self.show_only(range(len(self.items))),
            "A",
        )
        menu = self.menus.addMenu("&Inspect")
        add("finder", "Tool Finder", "LayoutGrid", self.open_finder, "Space", "violet")
        for key, symbol in zip(
            TOOLS, ("Ruler", "DraftingCompass", "Radius", "SquareDashed")
        ):
            add(key, title(key), symbol, lambda checked=False, k=key: self.mode(k))
        menu = self.menus.addMenu("Va&lidate")
        add("scenario", "Simulation scenario…", "Settings", self.scenario, color="gold")
        add(
            "scenarioResults", "Scenario results…", "ChartColumn", self.scenario_results
        )
        menu.addSeparator()
        add(
            "program",
            "Motion program…",
            "ListChecks",
            self.motion.open_program,
            color="gold",
        )
        add("motion", "Motion test…", "Move", self.motion.open, color="gold")
        add("gate", "Run gate", "Play", self.check, "Ctrl+Return")
        add(
            "checks",
            "Check details",
            "ClipboardCheck",
            lambda: self.phase("checks"),
            color="good",
        )
        add(
            "profile",
            "Choose gate profile",
            "ChartColumn",
            lambda: self.phase("profile"),
        )
        menu = self.menus.addMenu("&Window")
        for i, (name, symbol, target) in enumerate(PHASES):
            add(
                "phase." + target,
                name + " phase",
                symbol,
                lambda checked=False, t=target: self.phase(t),
                f"Alt+{i + 1}",
            )
        menu.addSeparator()
        add("shortcuts", "Keyboard Shortcuts…", "Keyboard", self.edit_shortcuts)
        add("reload", "Reload stylesheet", "RefreshCcw", self.reload_stylesheet)
        menu = self.menus.addMenu("&Help")
        add("help", "Workspace controls", "CircleHelp", self.help)

    def edit_shortcuts(self):
        dialog = ShortcutDialog(self, self.bindings)
        if dialog.exec():
            self.apply_shortcuts()
        dialog.deleteLater()

    def apply_shortcuts(self):
        keys = self.bindings.current
        for key, action in self.actions_by_id.items():
            action.setShortcut(keys[key])
            name = self.bindings.labels[key][0]
            action.setToolTip(name + (f"  ({keys[key]})" if keys[key] else ""))
        for (_, _, target), button in zip(PHASES, self.rail.buttons):
            button.setToolTip(self.actions_by_id["phase." + target].toolTip())
        self.finder.set_shortcuts(keys)
        self.hints.setText(
            "  Click to select     ·     Drag to orbit     ·     Right-drag to pan"
            "     ·     Right Alt or right-click for Finder     ·     Scroll to zoom"
            + (f"     ·     {keys['fit']} to fit" if keys["fit"] else "")
        )
        if self.measuring and not self.job:
            self.measure_hint()

    def measure_hint(self):
        cancel = self.bindings.current["select"] or "Select"
        prompt = "Pick the second surface" if self.picks else TOOLS[self.measuring][1]
        self.statusBar().showMessage(f"{prompt}    ·    {cancel} to cancel")

    def reload_stylesheet(self):
        try:
            self.setStyleSheet(stylesheet())
        except (OSError, KeyError, ValueError) as exc:
            QMessageBox.warning(self, "Stylesheet error", str(exc))

    def help(self):
        key = self.bindings.current["finder"]
        alternative = f" or press {key}" if key else ""
        QMessageBox.information(
            self,
            "RealityCAD",
            f"Tap Right Alt to open or close Finder. You can also right-click a view{alternative}. "
            "Type the start of a tool name to replace the categories around the cursor. Click a tool, use arrows and Enter, "
            "or hold Right Alt and press its displayed letter. Esc closes Finder.\n\n"
            "Drag the shaded view to orbit. Right-drag to pan. Double-check measurements "
            "on the original geometry. Use the Checks tab for skipped checks and limits.",
        )

    @property
    def in_modelling(self):
        return self.editor is not None and self.pages.currentWidget() is self.editor

    def toggle_toolbar(self):
        if self.in_modelling:
            self.cad_toolbar = not self.cad_toolbar
            for bar in self.editor.bars:
                bar.setVisible(self.cad_toolbar)
            self.collapse.setIcon(
                icon("ChevronUp" if self.cad_toolbar else "ChevronDown")
            )
            return
        expand = self.strip.isHidden()
        self.strip.setVisible(expand)
        self.collapse.setIcon(icon("ChevronUp" if expand else "ChevronDown"))
        self.actions_by_id["toolbar"].setChecked(expand)

    def open_finder(self, point=None, group=None):
        if self.in_modelling:
            self.editor.finder.popup(
                self.editor.mapToGlobal(self.editor.rect().center())
            )
            return
        if not point or isinstance(point, bool):
            point = QCursor.pos()
            if not self.space.rect().contains(self.space.mapFromGlobal(point)):
                point = self.space.mapToGlobal(self.space.rect().center())
        if group:
            self.finder.group = next(i for i, g in enumerate(GROUPS) if g[0] == group)
        self.finder.popup(point)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "finder") and self.finder.isVisible():
            self.finder.dismiss()

    def maximize(self, name):
        view = self.space.views[name]
        view.orient(name)
        self.space.focus_view(view)

    def reset_views(self):
        for view in self.space.views.values():
            view.orient(view.name)

    def phase(self, target):
        if target == "modelling":
            if self.editor is None:
                self.modeller()
            else:
                self.show_editor()
            if not self.in_modelling:
                self.rail.mark(self.rail.target)
            return
        if self.in_modelling:
            self.show_inspection()
        self.rail.mark(target)
        self.dock.show()
        self.dock.raise_()
        self.split.setSizes([220, 180, 445] if target == "report" else [360, 185, 255])
        if target == "find":
            self.search.setFocus()
            self.search.selectAll()
        elif target == "profile":
            if self.strip.isHidden():
                self.toggle_toolbar()
            if self.profile.isEnabled():
                self.profile.showPopup()
            else:
                self.statusBar().showMessage(
                    "Gate profiles require a compatible assembly and an idle worker.",
                    4000,
                )
        elif target == "report":
            self.report.verticalScrollBar().setValue(0)
            self.report.setFocus()
        else:
            self.tabs.setCurrentWidget(
                {
                    "properties": self.props,
                    "checks": self.details,
                    "measure": self.measure_panel,
                }[target]
            )

    def mode(self, name):
        if self.measuring and name not in TOOLS and self.job is None:
            self.measure_info.setPlainText(
                "Measurement cancelled. Select a tool to start again."
            )
        self.measuring = name if name in TOOLS else None
        self.picks = []
        for key in ("pan", "select"):
            self.actions_by_id[key].setChecked(key == name)
        for view in self.space.views.values():
            view.mode = name
            view.setCursor(
                Qt.CrossCursor
                if self.measuring
                else Qt.OpenHandCursor
                if name == "pan"
                else Qt.ArrowCursor
            )
        if self.measuring:
            self.phase("measure")
            self.measure_info.setPlainText(TOOLS[name][1] + ".")
            self.measure_hint()
        else:
            self.statusBar().clearMessage()

    def measure_hit(self, index, ray):
        if not self.measuring or self.job:
            return
        self.picks.append([self.view.parts[index]["id"], ray])
        count, help_text, _ = TOOLS[self.measuring]
        if len(self.picks) < count:
            self.measure_info.setPlainText("First pick recorded. " + help_text + ".")
            self.measure_hint()
            return
        self.measure_info.setPlainText("Measuring the original STEP…")
        self.start("measure", self.model, self.label)

    def pick(self, i):
        self.search.clear()
        self.tree.setCurrentItem(self.items[i] if i >= 0 else None)
        if i >= 0:
            self.tree.scrollToItem(self.items[i])

    def select(self, item):
        i = item.data(0, Qt.UserRole) if item else None
        self.space.select(i if i is not None else -1)
        self.isolate.setEnabled(i is not None)
        if i is None:
            self.props.setHtml(
                table(
                    [
                        ("Name", self.label),
                        ("Parts", len(self.items)),
                        ("Bodies", sum(p["solids"] for p in self.view.parts)),
                        ("Units", "mm"),
                    ]
                )
            )
            return
        part = self.view.parts[i]
        dims = np.subtract(part["max"], part["min"])
        self.props.setHtml(
            table(
                [("Part", part["id"])]
                + [(axis, f"{v:,.3f} mm") for axis, v in zip("XYZ", dims)]
                + [("Volume", f"{part['volume']:,.2f} mm³")]
            )
        )

    def populate(self, parts):
        self.search.clear()
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self.items = []
            root = QTreeWidgetItem(self.tree, [self.label])
            root.setIcon(0, icon("Box"))
            groups = {}
            for i, p in enumerate(parts):
                key, _, name = p["id"].partition("_")
                if key in GROUPS_BY_ID and key not in groups:
                    groups[key] = QTreeWidgetItem(root, [GROUPS_BY_ID[key]])
                    groups[key].setIcon(0, icon("Boxes"))
                item = QTreeWidgetItem(
                    groups.get(key, root),
                    [title(name if key in GROUPS_BY_ID else p["id"])],
                )
                item.setToolTip(0, p["id"])
                item.setData(0, Qt.UserRole, i)
                item.setCheckState(0, Qt.Checked)
                self.items.append(item)
            self.tree.expandAll()
            self.tree.setCurrentItem(root)
        self.select(None)
        self.visibility()

    def filter(self, text):
        for item, part in zip(self.items, self.view.parts):
            parent = item.parent()
            names = (part["id"], item.text(0), parent.text(0))
            item.setHidden(text.casefold() not in " ".join(names).casefold())
            if text:
                while parent:
                    parent.setExpanded(True)
                    parent = parent.parent()

    def visibility(self):
        self.space.set_visible(
            i for i, item in enumerate(self.items) if item.checkState(0) == Qt.Checked
        )
        self.count.setText(
            f"{len(self.view.visible)} / {len(self.items)} parts visible     ·     mm     "
        )

    def show_only(self, indices):
        with QSignalBlocker(self.tree):
            for i, item in enumerate(self.items):
                item.setCheckState(0, Qt.Checked if i in indices else Qt.Unchecked)
        self.visibility()
        self.space.fit()

    def isolate_selected(self):
        self.show_only([self.view.selected])

    def focus_pair(self, url):
        if url.path() == "scenario":
            self.scenario_results()
            return
        if url.path() == "details":
            self.phase("checks")
            self.split.setSizes([205, 400, 205])
            return
        pair = self.output["record"]["findings"][int(url.path())]["parts"]
        self.show_only([i for i, p in enumerate(self.view.parts) if p["id"] in pair])

    def open_project(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Open project", "", "RealityCAD (*.rcad)"
        )
        if name:
            self.modeller(Path(name))

    def show_editor(self):
        self.rail.mark("modelling")
        if self.in_modelling:
            return
        self.finder.dismiss()
        self.inspection_toolbar = not self.strip.isHidden()
        self.strip.hide()
        self.dock.hide()
        self.statusBar().hide()
        self.menus.hide()
        for key, action in self.actions_by_id.items():
            if key not in self.shared_commands:
                action.setShortcut("")
        self.pages.setCurrentWidget(self.editor)
        self.editor.menus.show()
        self.editor.shortcuts()
        for bar in self.editor.bars:
            bar.setVisible(self.cad_toolbar)
        self.collapse.setIcon(icon("ChevronUp" if self.cad_toolbar else "ChevronDown"))
        self.setWindowTitle(self.editor.windowTitle())
        self.editor.tabs.currentWidget().setFocus()

    def show_inspection(self):
        self.editor.finder.dismiss()
        self.editor.menus.hide()
        for action in self.editor.actions.values():
            action.setShortcut("")
        self.pages.setCurrentWidget(self.inspection)
        self.menus.show()
        self.strip.setVisible(self.inspection_toolbar)
        self.collapse.setIcon(
            icon("ChevronUp" if self.inspection_toolbar else "ChevronDown")
        )
        self.statusBar().show()
        self.update_snapshot()
        self.apply_shortcuts()
        self.setWindowTitle(self.inspection_title)

    def editor_closed(self):
        if self.in_modelling:
            self.phase("properties")
        self.editor.menus.deleteLater()
        self.pages.removeWidget(self.editor)
        self.editor = None
        self.update_snapshot()

    def update_snapshot(self):
        if not self.source_revision:
            self.snapshot_status.hide()
            return
        from src.cad.studies import revision

        available = self.editor is not None
        current = available and self.source_revision == revision(
            self.editor.project.data
        )
        state = (
            "Current"
            if current
            else "Outdated · Refresh from open project"
            if available
            else "Source closed"
        )
        self.snapshot_status.setText(f"{state} · {self.source_revision[:10]}")
        self.snapshot_status.setToolTip(
            "Inspection source revision " + self.source_revision
        )
        self.snapshot_status.setEnabled(available and not current and not self.job)
        self.snapshot_status.show()

    def refresh_snapshot(self):
        if self.editor and not self.job:
            self.editor.run("inspect")

    def inspect_snapshot(self, path):
        if self.job or not self.motion.isHidden():
            QMessageBox.information(
                self,
                "Inspection busy",
                "Finish the current operation or leave motion playback before sending a snapshot.",
            )
            return
        self.phase("measure")
        self.load(path)

    def modeller(self, path=None):
        from PySide6.QtCore import QLockFile

        recovery = FILES / "autosave.rcad"
        try:
            if self.editor is not None:
                if self.editor.replace_project(path):
                    self.show_editor()
                return
            lock = QLockFile(str(FILES / "modeller.lock"))
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                raise RuntimeError(
                    "The recovery folder is locked. Close the other RealityCAD instance first."
                )
            from .modelling import Modeller

            if recovery.exists():
                choice = QMessageBox.question(
                    self,
                    "Recover model",
                    "Open the autosaved model? No discards the recovery copy.",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                    QMessageBox.Yes,
                )
                if choice == QMessageBox.Cancel:
                    return
                if choice == QMessageBox.Yes:
                    path = recovery
                else:
                    recovery.unlink()
            editor = Modeller(self, FILES, path)
            editor.recovery_lock = lock
            if path == recovery:
                editor.path = None
                editor.saved = None
                editor.refresh()
            self.editor = editor
            self.pages.addWidget(editor)
            self.title_line.insertWidget(
                self.title_line.indexOf(self.collapse), editor.menus, 1
            )
            file_menu = editor.file_menu
            file_menu.insertAction(
                file_menu.actions()[0], self.actions_by_id["modelNew"]
            )
            file_menu.addSeparator()
            file_menu.addAction("Close project", editor.close)
            file_menu.addAction(self.actions_by_id["quit"])
            phases = editor.menus.addMenu("Window")
            for _, _, target in PHASES:
                phases.addAction(self.actions_by_id["phase." + target])
            editor.inspectRequested.connect(self.inspect_snapshot)
            editor.closed.connect(self.editor_closed)
            editor.windowTitleChanged.connect(self.editor_title)
            self.show_editor()
        except Exception as exc:
            QMessageBox.warning(self, "Open project failed", str(exc))

    def editor_title(self, title):
        if self.in_modelling:
            self.setWindowTitle(title)

    def browse(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Open STEP", "", "STEP files (*.step *.stp *.STEP *.STP)"
        )
        if name:
            self.load(Path(name))

    def load(self, source):
        if isinstance(source, Path) and source.suffix.lower() == ".rcad":
            return self.modeller(source)
        if (
            isinstance(source, Path)
            and source.parent == FILES
            and source.with_suffix(".source.json").exists()
        ):
            return self.start("open", str(source), source.name)
        if isinstance(source, Path):
            dest = FILES / (uuid4().hex + ".step")
            try:
                shutil.copyfile(source, dest)
            except OSError as exc:
                QMessageBox.warning(self, "Open failed", str(exc))
                return
            model, label = str(dest), source.name
        else:
            model = source
            label = "OL-000-001   /   " + (
                "Machine assembly" if source == "baseline" else title(source)
            )
        self.start("open", model, label)

    def scenario(self):
        dialog = ScenarioEditor(self)
        if dialog.exec():
            self.scenarios[self.digest] = dialog.doc
            self.start("scenario", self.model, self.label)
        dialog.deleteLater()

    def scenario_results(self):
        record = self.output["record"]
        dialog = ScenarioResults(self, record)
        if dialog.exec():
            self.motion.replay(record)
        dialog.deleteLater()

    def check(self):
        self.start("gate", self.model, self.label)

    def controls(self):
        self.update_snapshot()
        editing = self.motion.isHidden()
        idle = self.job is None and editing
        self.actions_by_id["scenario"].setEnabled(idle and bool(self.items))
        self.actions_by_id["scenarioResults"].setEnabled(
            bool(idle and self.output and "scenario" in self.output["record"])
        )
        self.actions_by_id["program"].setEnabled(idle and len(self.items) > 1)
        self.actions_by_id["motion"].setEnabled(idle and len(self.items) > 1)
        self.examples.setEnabled(idle)
        for action in self.examples.actions():
            action.setEnabled(idle)
        self.open_file.setEnabled(idle)
        for key in ("modelNew", "modelOpen"):
            self.actions_by_id[key].setEnabled(idle)
        self.run.setEnabled(idle and self.compatible)
        self.profile.setEnabled(idle and self.compatible)
        self.save.setEnabled(bool(self.output))
        self.note.setVisible(bool(self.output and self.output["note"]))
        for key, enabled in dict(
            baseline=idle,
            gate=self.run.isEnabled(),
            export=editing and bool(self.output),
            note=editing and bool(self.output and self.output["note"]),
        ).items():
            self.actions_by_id[key].setEnabled(enabled)
        for key in TOOLS:
            self.actions_by_id[key].setEnabled(idle and bool(self.items))

    def status(self, text, color="muted"):
        self.badge.setStyleSheet(f"background:{COLORS[color]};color:{COLORS['ink']}")
        self.badge.setText(text)
        self.report.clear()
        self.details.clear()

    def start(self, action, model, label):
        if self.job:
            return
        if action != "measure":
            self.mode("select")
            self.output = None
            self.status("Reading STEP…" if action == "open" else "Running checks…")
            self.statusBar().showMessage(self.badge.text() + "    " + label)
        self.work = tempfile.TemporaryDirectory(dir=FILES)
        dest = str(Path(self.work.name) / "result.gz")
        self.job = QProcess(self)
        self.job.finished.connect(
            lambda code, status: self.finish(code, action, model, label, dest)
        )
        self.controls()
        if action == "measure":
            args = [
                "src.desktop.measure",
                model,
                self.measuring,
                json.dumps(self.picks),
                dest,
            ]
            self.mode("select")
        elif action == "scenario":
            spec = Path(self.work.name) / "scenario.json"
            spec.write_text(json.dumps(self.scenarios[self.digest], allow_nan=False))
            contract = "ol-000-001" if self.compatible else "generic"
            self.live_buffer = b""
            self.live_indices = {
                part["id"]: i for i, part in enumerate(self.view.parts)
            }
            self.live_hit = None
            self.job.readyReadStandardOutput.connect(self.preview_scenario)
            args = ["src.desktop.scenario_job", model, contract, str(spec), dest]
        else:
            args = [
                "src.gui.worker",
                action,
                model,
                PROFILES[self.profile.currentIndex()],
                dest,
            ]
        self.job.start(sys.executable, ["-m", *args])

    def preview_scenario(self):
        """Show incoming computed poses. Keep the first overlap visible while checks continue."""
        self.live_buffer += bytes(self.job.readAllStandardOutput())
        lines = self.live_buffer.split(b"\n")
        self.live_buffer = lines.pop()
        for line in lines:
            if not line.startswith(b"SCENARIO_FRAME "):
                continue
            frame = json.loads(line.split(b" ", 1)[1])
            status = f"Computing motion · {frame['time_s']:.6g} s"
            if self.live_hit is None:
                moving = {
                    self.live_indices[key]: np.asarray(pose)
                    for key, pose in frame["poses"].items()
                }
                obstacles = [
                    self.live_indices[hit["parts"][1]] for hit in frame["hits"]
                ]
                self.motion.pose((moving, frame, obstacles))
                if obstacles:
                    self.live_hit = frame["time_s"]
            if self.live_hit is not None:
                status += f" · Showing first overlap at {self.live_hit:.6g} s"
            self.statusBar().showMessage(status)

    def finish(self, code, action, model, label, dest):
        if action == "scenario":
            self.preview_scenario()
            self.motion.pose(None)
        job, self.job = self.job, None
        job.deleteLater()
        self.statusBar().clearMessage()
        try:
            if code:
                raise ValueError(
                    bytes(job.readAllStandardError()).decode(errors="replace")[-800:]
                )
            if action == "measure":
                result = json.loads(Path(dest).read_text())
                if "error" in result:
                    self.measure_info.setPlainText(result["error"])
                else:
                    value = f"{result['value']:,.5f} {result['unit']}"
                    self.measure_info.setHtml(
                        f"<b>{title(result['tool'])} &nbsp; {value}</b><br>STEP surface picks · display rounded"
                    )
                    self.statusBar().showMessage(
                        title(result["tool"]) + "    " + value, 8000
                    )
                self.controls()
                return
            result = json.loads(gzip.decompress(Path(dest).read_bytes()))
        except (ValueError, OSError) as exc:
            if action == "measure":
                self.measure_info.setPlainText(str(exc))
                self.controls()
                return
            self.status("Could not complete", "bad")
            self.report.setPlainText(f"{label}\n{exc}")
            self.controls()
            return
        finally:
            self.work.cleanup()
        if action == "open":
            self.model, self.label = model, label
            self.inspection_title = f"{label}   —   RealityCAD"
            if not self.in_modelling:
                self.setWindowTitle(self.inspection_title)
            self.source_revision = result.get("source_revision")
            self.update_snapshot()
            self.digest = result["sha256"]
            self.compatible = result["compatible"]
            self.profile.setCurrentIndex(0)
            self.profile.model().item(2).setEnabled(model == "baseline")
            self.measure_info.setPlainText(
                "Choose a measurement tool, then pick the original surfaces."
            )
            self.space.load(result["parts"])
            self.populate(result["parts"])
            if self.compatible:
                self.check()
                return
            self.status("View only")
            self.report.setPlainText(
                "For general STEP checks choose Validate → Simulation scenario. No automatic checks ran."
            )
        else:
            self.output = result
            self.display(result["record"])
        self.controls()

    def display(self, record):
        gate = record["gate"]
        verdict = gate["verdict"]
        self.status(verdict.replace("_", " "), "good" if verdict == "PASS" else "bad")
        label = (
            self.output.get("profile", self.profile.currentText())
            if self.output
            else self.profile.currentText()
        )
        html = f"<b>{escape(label)}</b>"
        if "scenario" in record:
            html += f'<p><a style="color:{COLORS["good"]}" href="scenario">Scenario results and playback</a></p>'
        for failure in gate["failures"]:
            html += f'<p style="color:{COLORS["bad"]}">{escape(str(failure))}</p>'
        for i, finding in enumerate(record.get("findings", [])):
            if finding.get("check") == "interference" and finding.get("parts"):
                html += f'<p><a style="color:{COLORS["good"]}" href="{i}">Isolate {escape(" + ".join(finding["parts"]))}</a></p>'
        # Status belongs to the whole gate. A failed gate does not imply each
        # executed check failed or passed individually.
        checks = [escape(CHECKS.get(k, title(k))) for k in gate["checks_run"]]
        marker = ""
        if verdict == "PASS":
            marker = '<img src="check" width="15" height="15"> &nbsp;'
            for report in (self.report, self.details):
                report.document().addResource(
                    QTextDocument.ImageResource,
                    QUrl("check"),
                    icon("CircleCheck", "good").pixmap(30, 30).toImage(),
                )
        rows = "".join(
            f'<tr><td bgcolor="{COLORS["raised"]}">{marker}{k}</td></tr>'
            for k in checks
        )
        html += f'<table width="100%" cellspacing="1" cellpadding="3">{rows}</table>'
        summary = html
        html += section(
            "RUN DETAILS",
            "<br>".join(f"{title(k)} &nbsp; {v}" for k, v in record["counts"].items()),
        )
        for entry in gate.get("feedback", []):
            html += section(
                escape(entry["cause"]),
                escape(entry["consequence"]) + "<br>" + escape(entry["action"]),
            )
        html += section(
            "SKIPPED",
            "".join(
                f"<p><b>{escape(k)}</b> · {escape(str(v))}</p>"
                for k, v in gate["skipped"].items()
            ),
        )
        html += section(
            "LIMITS", "".join(f"<p>{escape(str(v))}</p>" for v in gate["limits"])
        )
        self.report.setHtml(
            summary
            + f'<p><a style="color:{COLORS["good"]}" href="details">Run details, skipped checks and limits</a></p>'
        )
        self.details.setHtml(html)

    def save_image(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save viewport", "assembly.png", "PNG image (*.png)"
        )
        if path and not self.space.grab().save(path, "PNG"):
            QMessageBox.warning(self, "Save failed", path)

    def export(self, note):
        name = self.output["record"]["run_id"] + (".md" if note else ".json")
        path, _ = QFileDialog.getSaveFileName(self, "Save report", name)
        if path:
            try:
                data = (
                    self.output["note"]
                    if note
                    else json.dumps(self.output["record"], indent=2)
                )
                Path(path).write_text(data)
            except OSError as exc:
                QMessageBox.warning(self, "Save failed", str(exc))

    def closeEvent(self, event):
        if self.job:
            event.ignore()
            status = self.editor.statusBar() if self.in_modelling else self.statusBar()
            status.showMessage(
                "Wait for the current operation to finish before closing."
            )
        elif self.editor is not None and not self.editor.close():
            event.ignore()
        else:
            super().closeEvent(event)
