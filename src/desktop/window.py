"""Native Qt shell. Only the isolated CAD worker opens STEP and runs the gate."""
import gzip
from html import escape
import json
from pathlib import Path
import shutil
import sys
import tempfile
from uuid import uuid4

import numpy as np
from PySide6.QtCore import Qt, QProcess, QSignalBlocker
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QComboBox, QDockWidget, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QSizePolicy, QTextBrowser,
    QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui.worker import VARIANTS, PROFILES
from .view import View, VIEWS

HERE = Path(__file__).parent
FILES = Path("build/gui")
GROUPS = {"ll": "Load lock", "rie": "RIE chamber", "ma": "Mask aligner"}
CHECKS = {"check_zero": "Process constraints", "assembly": "Geometry validity",
          "seating": "Module seating", "envelope": "Envelope and gaps",
          "mounting": "Mount alignment", "transfer": "Transfer planes", "access": "Access clearance"}


def title(key):
    return key.replace("_", " ").capitalize()


def caption(text):
    label = QLabel(text)
    label.setObjectName("caption")
    return label


def section(name, body):
    return f'<h4 style="color:#9bb5cf">{name}</h4>{body}'


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        FILES.mkdir(parents=True, exist_ok=True)
        self.resize(1420, 880)
        self.setWindowIcon(QIcon(str(HERE/"realitycad.svg")))
        self.setStyleSheet((HERE/"style.qss").read_text())
        self.view = View()
        self.setCentralWidget(self.view)
        self.output = None
        self.job = None
        self.compatible = False
        self.items = []
        self.file_menu = self.menuBar().addMenu("&File")
        self.examples = self.menuBar().addMenu("&Examples")
        self.view_menu = self.menuBar().addMenu("&View")
        panels = self.menuBar().addMenu("&Panels")
        self.bar = QToolBar()
        self.bar.setMovable(False)
        self.addToolBar(self.bar)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(30, 30))
        self.bar.addWidget(logo)
        brand = QLabel("RealityCAD")
        brand.setObjectName("brand")
        self.bar.addWidget(brand)
        self.open_file = self.action(self.file_menu, "Open STEP…", self.browse, "Ctrl+O")
        self.action(self.file_menu, "Save viewport…", self.save_image, "Ctrl+Shift+S", False)
        self.action(self.file_menu, "Quit", self.close, "Ctrl+Q", False)
        for key in ["baseline", *VARIANTS]:
            name = "Machine assembly" if key == "baseline" else title(key)
            self.examples.addAction(name, lambda checked=False, k=key: self.load(k))
        self.bar.addSeparator()
        self.action(self.view_menu, "Fit", self.view.fit, "F")
        self.camera = QComboBox()
        self.camera.addItems(VIEWS)
        self.camera.activated.connect(lambda: self.view.orient(self.camera.currentText()))
        self.bar.addWidget(self.camera)
        for name in ("Grid", "Edges"):
            toggle = self.action(self.view_menu, name, lambda on, n=name.lower(): self.toggle(n, on), name[0])
            toggle.setCheckable(True)
            toggle.setChecked(True)
        self.bar.addSeparator()
        self.isolate = self.action(self.view_menu, "Isolate", self.isolate_selected, "I")
        self.isolate.setEnabled(False)
        self.action(self.view_menu, "Show all", lambda: self.show_only(range(len(self.items))), "A")
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.bar.addWidget(spacer)
        self.profile = QComboBox()
        self.profile.addItems(["Assembly checks", "Assembly + systems", "Chamber buckling · FINAL"])
        self.bar.addWidget(self.profile)
        self.run = QPushButton("Run gate")
        self.run.setObjectName("run")
        self.run.clicked.connect(self.check)
        self.bar.addWidget(self.run)

        left = self.panel("Assembly", panels, Qt.LeftDockWidgetArea, 240)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a part…")
        self.search.textChanged.connect(self.filter)
        left.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemChanged.connect(self.visibility)
        self.tree.currentItemChanged.connect(self.select)
        self.view.picked.connect(self.pick)
        left.addWidget(self.tree, 1)
        left.addWidget(caption("PROPERTIES"))
        self.props = QTextBrowser()
        self.props.setFixedHeight(154)
        left.addWidget(self.props)
        right = self.panel("Gate report", panels, Qt.RightDockWidgetArea, 290)
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        right.addWidget(self.badge)
        self.report = QTextBrowser()
        self.report.setOpenLinks(False)
        self.report.anchorClicked.connect(self.focus_pair)
        right.addWidget(self.report, 1)
        self.note = QPushButton("Save V&&V note…")
        self.note.clicked.connect(lambda: self.export(True))
        right.addWidget(self.note)
        self.save = QPushButton("Export manifest…")
        self.save.clicked.connect(lambda: self.export(False))
        right.addWidget(self.save)
        self.count = QLabel()
        self.statusBar().addPermanentWidget(self.count)
        self.statusBar().addWidget(QLabel("Drag to orbit    ·    Right-drag to pan    ·    Scroll to zoom    ·    F to fit"))
        self.controls()

    def panel(self, name, menu, area, width):
        dock = QDockWidget(name, self)
        content = QWidget()
        content.setMinimumWidth(width)
        layout = QVBoxLayout(content)
        dock.setWidget(content)
        self.addDockWidget(area, dock)
        menu.addAction(dock.toggleViewAction())
        return layout

    def action(self, menu, name, callback, shortcut, toolbar=True):
        action = QAction(name, self)
        action.setShortcut(shortcut)
        action.triggered.connect(callback)
        menu.addAction(action)
        if toolbar:
            self.bar.addAction(action)
        return action

    def toggle(self, name, on):
        setattr(self.view, name, on)
        self.view.redraw()

    def pick(self, i):
        self.search.clear()
        self.tree.setCurrentItem(self.items[i] if i >= 0 else None)
        if i >= 0:
            self.tree.scrollToItem(self.items[i])

    def select(self, item):
        i = item.data(0, Qt.UserRole) if item else None
        self.view.selected = i if i is not None else -1
        self.view.redraw()
        self.isolate.setEnabled(i is not None)
        if i is None:
            self.props.setPlainText("Select a part to inspect its original STEP dimensions.")
            return
        p = self.view.parts[i]
        dims = np.subtract(p["max"], p["min"])
        self.props.setHtml(f'<b>{escape(p["id"])}</b><p>' + "<br>".join(
            f"{axis} &nbsp; {v:,.3f} mm" for axis, v in zip("XYZ", dims)
        ) + f'</p>Volume &nbsp; {p["volume"]:,.2f} mm³')

    def populate(self, parts):
        self.search.clear()
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self.items = []
            groups = {}
            for i, p in enumerate(parts):
                key, _, name = p["id"].partition("_")
                if key in GROUPS and key not in groups:
                    groups[key] = QTreeWidgetItem(self.tree, [GROUPS[key]])
                item = QTreeWidgetItem(groups.get(key, self.tree), [title(name if key in GROUPS else p["id"])])
                item.setToolTip(0, p["id"])
                item.setData(0, Qt.UserRole, i)
                item.setCheckState(0, Qt.Checked)
                self.items.append(item)
            self.tree.expandAll()
        self.select(None)
        self.visibility()

    def filter(self, text):
        for item, p in zip(self.items, self.view.parts):
            item.setHidden(text.lower() not in p["id"] and text.lower() not in item.text(0).lower())
            if text and item.parent():
                item.parent().setExpanded(True)

    def visibility(self):
        self.view.set_visible(i for i, item in enumerate(self.items) if item.checkState(0) == Qt.Checked)
        self.count.setText(f"{len(self.view.visible)} / {len(self.items)} parts visible     ·     mm     ")

    def show_only(self, indices):
        with QSignalBlocker(self.tree):
            for i, item in enumerate(self.items):
                item.setCheckState(0, Qt.Checked if i in indices else Qt.Unchecked)
        self.visibility()
        self.view.fit()

    def isolate_selected(self):
        self.show_only([self.view.selected])

    def focus_pair(self, url):
        pair = self.output["record"]["findings"][int(url.path())]["parts"]
        self.show_only([i for i, p in enumerate(self.view.parts) if p["id"] in pair])

    def browse(self):
        name, _ = QFileDialog.getOpenFileName(self, "Open STEP", "", "STEP files (*.step *.stp *.STEP *.STP)")
        if name:
            self.load(Path(name))

    def load(self, source):
        if isinstance(source, Path):
            dest = FILES/(uuid4().hex+".step")
            try:
                shutil.copyfile(source, dest)
            except OSError as exc:
                QMessageBox.warning(self, "Open failed", str(exc))
                return
            model, label = str(dest), source.name
        else:
            model = source
            label = "OL-000-001   /   " + ("Machine assembly" if source == "baseline" else title(source))
        self.start("open", model, label)

    def check(self):
        self.start("gate", self.model, self.label)

    def controls(self):
        idle = self.job is None
        self.examples.setEnabled(idle)
        self.open_file.setEnabled(idle)
        self.run.setEnabled(idle and self.compatible)
        self.profile.setEnabled(idle and self.compatible)
        self.save.setEnabled(bool(self.output))
        self.note.setVisible(bool(self.output and self.output["note"]))

    def status(self, text, color="#a6c8ef"):
        self.badge.setStyleSheet(f"background:#24374a;color:{color}")
        self.badge.setText(text)
        self.report.clear()

    def start(self, action, model, label):
        self.output = None
        self.status("Reading STEP…" if action == "open" else "Running checks…")
        self.statusBar().showMessage(self.badge.text()+"    "+label)
        self.work = tempfile.TemporaryDirectory(dir=FILES)
        dest = str(Path(self.work.name)/"result.gz")
        self.job = QProcess(self)
        self.job.finished.connect(lambda code, status: self.finish(code, action, model, label, dest))
        self.controls()
        self.job.start(sys.executable, ["-m", "src.gui.worker", action, model,
                                       PROFILES[self.profile.currentIndex()], dest])

    def finish(self, code, action, model, label, dest):
        job, self.job = self.job, None
        job.deleteLater()
        self.statusBar().clearMessage()
        try:
            if code:
                raise ValueError(bytes(job.readAllStandardError()).decode(errors="replace")[-800:])
            result = json.loads(gzip.decompress(Path(dest).read_bytes()))
        except (ValueError, OSError) as exc:
            self.status("Could not complete", "#ff9d87")
            self.report.setPlainText(f"{label}\n{exc}")
            self.controls()
            return
        finally:
            self.work.cleanup()
        if action == "open":
            self.model, self.label = model, label
            self.setWindowTitle(f"{label}   —   RealityCAD")
            self.compatible = result["compatible"]
            self.profile.setCurrentIndex(0)
            self.profile.model().item(2).setEnabled(model == "baseline")
            self.camera.setCurrentIndex(0)
            self.view.load(result["parts"])
            self.populate(result["parts"])
            if self.compatible:
                self.check()
                return
            self.status("View only")
            self.report.setPlainText("Outside the OL-000-001 assembly contract. No engineering checks ran.")
        else:
            self.output = result
            self.display(result["record"])
        self.controls()

    def display(self, record):
        gate = record["gate"]
        verdict = gate["verdict"]
        self.status(verdict.replace("_", " "), "#62ebca" if verdict == "PASS" else "#ffac8f")
        html = f"<b>{escape(self.profile.currentText())}</b>"
        for failure in gate["failures"]:
            html += f'<p style="color:#ffb89f">{escape(str(failure))}</p>'
        for i, finding in enumerate(record.get("findings", [])):
            if finding.get("check") == "interference" and finding.get("parts"):
                html += f'<p><a style="color:#64ead5" href="{i}">Isolate {escape(" + ".join(finding["parts"]))}</a></p>'
        html += section("CHECKS RUN", "".join(
            f'<p>• &nbsp; {escape(CHECKS.get(k, title(k)))}</p>' for k in gate["checks_run"]))
        html += section("RUN DETAILS", "<br>".join(
            f"{title(k)} &nbsp; {v}" for k, v in record["counts"].items()))
        html += section("SKIPPED", "".join(
            f"<p><b>{escape(k)}</b> · {escape(str(v))}</p>" for k, v in gate["skipped"].items()))
        html += section("LIMITS", "".join(f"<p>{escape(str(v))}</p>" for v in gate["limits"]))
        self.report.setHtml(html)

    def save_image(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save viewport", "assembly.png", "PNG image (*.png)")
        if path and not self.view.grab().save(path, "PNG"):
            QMessageBox.warning(self, "Save failed", path)

    def export(self, note):
        name = self.output["record"]["run_id"] + (".md" if note else ".json")
        path, _ = QFileDialog.getSaveFileName(self, "Save report", name)
        if path:
            try:
                data = self.output["note"] if note else json.dumps(self.output["record"], indent=2)
                Path(path).write_text(data)
            except OSError as exc:
                QMessageBox.warning(self, "Save failed", str(exc))

    def closeEvent(self, event):
        if self.job:
            event.ignore()
            self.statusBar().showMessage("Wait for the current operation to finish before closing.")
        else:
            super().closeEvent(event)
