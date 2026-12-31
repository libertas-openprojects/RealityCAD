"""Revision-linked results and explicit opt-in reruns of project-bound studies."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.cad.project import write
from src.cad.studies import attach, matches, revision
from src.provenance.manifest import validate

from .scenario import ScenarioEditor, ScenarioResults, highlights


class Studies(QDockWidget):
    def __init__(self, owner):
        super().__init__("Project studies", owner)
        self.owner = owner
        owner.addDockWidget(Qt.RightDockWidgetArea, self)
        self.setWidget(QWidget())
        layout = QVBoxLayout(self.widget())
        self.names = QComboBox()
        layout.addWidget(self.names)
        self.mapping = QLabel()
        self.mapping.setWordWrap(True)
        layout.addWidget(self.mapping)
        for label, slot in [
            ("New study", self.create),
            ("Edit / rebind", self.edit),
            ("Run study", self.start),
            ("View current results", self.results),
        ]:
            button = QPushButton(label)
            layout.addWidget(button)
            button.clicked.connect(slot)
        self.auto = QCheckBox("Rerun after edits")
        layout.addWidget(self.auto)
        self.state = QLabel()
        self.state.setWordWrap(True)
        layout.addWidget(self.state)
        self.comparison = QPlainTextEdit()
        self.comparison.setReadOnly(True)
        layout.addWidget(self.comparison)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        self.names.currentTextChanged.connect(self.update_status)
        self.auto.toggled.connect(self.update_status)
        self.job = None
        self.project = None
        self.hide()

    def index(self):
        if self.owner.path:
            key = revision(str(Path(self.owner.path).resolve()))
            return self.owner.folder / "studies" / (key + ".index.json")

    def remember(self):
        index = self.index()
        if index and self.records:
            index.parent.mkdir(parents=True, exist_ok=True)
            write(
                index,
                {
                    name: [[tag, path.name] for tag, path, _ in rows]
                    for name, rows in self.records.items()
                },
            )

    def recall(self):
        index = self.index()
        if not index or not index.is_file():
            return
        try:
            for name, rows in json.loads(index.read_text()).items():
                for tag, filename in rows[-2:]:
                    path = index.parent / Path(filename).name
                    if not path.is_file():
                        continue
                    record = json.loads(path.read_text())
                    validate(record)
                    prefix = f"Project study {name}, revision {tag},"
                    if any(line.startswith(prefix) for line in record["assumptions"]):
                        self.records.setdefault(name, []).append((tag, path, record))
        except Exception as exc:
            self.comparison.setPlaceholderText(f"Could not read study history · {exc}")

    def refresh(self):
        project = self.owner.project
        if self.project is not project:
            self.project = project
            self.records = {}
            self.recall()
            self.auto.setChecked(False)
        names = project.data.get("studies", {})
        self.mapping.setText(
            "\n".join(
                f"solid_{n} → {key}" for n, key in enumerate(project.model.outputs, 1)
            )
            or "Create a solid first."
        )
        previous = self.names.currentText()
        self.names.blockSignals(True)
        self.names.clear()
        self.names.addItems(list(names))
        self.names.setCurrentText(previous)
        self.names.blockSignals(False)
        self.update_status()

    def update_status(self):
        self.timer.stop()
        name = self.names.currentText()
        rows = self.records.get(name, [])
        current = revision(self.project.data)
        self.comparison.clear()
        self.comparison.setToolTip(
            "\n".join(str(path) for _, path, _ in reversed(rows))
        )
        for index, (tag, path, record) in enumerate(reversed(rows)):
            gate = record["gate"]
            title = "Previous" if index else "Latest"
            self.comparison.appendPlainText(f"{title} · {tag[:10]} · {gate['verdict']}")
            if "scenario" in record and gate["verdict"] != "ERROR":
                self.comparison.appendPlainText("\n".join(highlights(record)))
            else:
                self.comparison.appendPlainText("\n".join(gate["failures"]))
        self.comparison.verticalScrollBar().setValue(0)
        if self.job:
            self.state.setText("Running saved snapshot…")
        elif not name:
            self.state.setText("No study selected")
        elif rows and rows[-1][0] == current:
            self.state.setText("Current · " + rows[-1][2]["gate"]["verdict"])
        else:
            self.state.setText(
                "Outdated · rerun required" if rows else "No current result"
            )
            if self.auto.isChecked():
                self.timer.start(800)

    def create(self):
        name, ok = QInputDialog.getText(self, "Study", "Name")
        if ok and name.strip():
            if name in self.project.data.get("studies", {}):
                QMessageBox.warning(
                    self,
                    "Existing study",
                    "Choose another name or edit the existing study.",
                )
                return
            self.configure(name)

    def edit(self):
        if self.names.currentText():
            self.configure(self.names.currentText())

    def configure(self, name):
        bodies = list(self.project.model.outputs)
        if not bodies:
            return
        old = self.project.data.get("studies", {}).get(name, {})
        if old and not matches(self.project, old):
            self.auto.setChecked(False)
            if (
                QMessageBox.question(
                    self,
                    "Changed assignments",
                    f"Previous order {old['bodies']}\nCurrent order {bodies}\nReview and reassign all solid IDs?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
        self.digest = revision(self.project.data)
        self.compatible = False
        self.motion = SimpleNamespace(saved={})
        self.view = SimpleNamespace(
            parts=[{"id": f"solid_{i + 1}"} for i in range(len(bodies))], selected=0
        )
        self.scenarios = {
            self.digest: dict(
                old.get("scenario", {"version": 1}), model_sha256=self.digest
            )
        }
        dialog = ScenarioEditor(self)
        dialog.setWindowTitle("Study · " + name)
        dialog.findChild(QPushButton, "run").setText("Save study")
        dialog.layout().insertWidget(
            1,
            QLabel(
                self.mapping.text()
                + "\nFor part.fixed and part.loaded use @Face1 etc. to bind a picked end face."
            ),
        )
        if dialog.exec():
            try:
                attach(self.project, name, dialog.doc)
                self.owner.refresh()
                self.names.setCurrentText(name)
            except Exception as exc:
                QMessageBox.warning(self, "Study error", str(exc))
        dialog.deleteLater()

    def start(self):
        name = self.names.currentText()
        if self.job or not name:
            return
        self.timer.stop()
        self.tag = revision(self.project.data)
        self.running = name
        try:
            self.snapshot = self.owner.folder / (uuid4().hex + ".rcad")
            self.project.save(self.snapshot)
            self.job = QProcess(self)
            self.job.finished.connect(self.finished)
            self.job.errorOccurred.connect(self.error)
            self.state.setText("Running saved snapshot…")
            self.job.start(
                sys.executable,
                [
                    "-m",
                    "src.cad.studies",
                    "--output",
                    str(self.owner.folder / "studies"),
                    "--",
                    str(self.snapshot),
                    name,
                ],
            )
        except Exception as exc:
            self.failed(str(exc))

    def error(self, err):
        if err == QProcess.FailedToStart:
            self.failed(self.job.errorString())

    def failed(self, text):
        self.auto.setChecked(False)
        if self.job:
            self.job.deleteLater()
        self.job = None
        self.state.setText("Study incomplete · " + text[-400:])

    def finished(self, *args):
        try:
            lines = (
                bytes(self.job.readAllStandardOutput()).decode().strip().splitlines()
            )
            if not lines:
                raise ValueError(
                    bytes(self.job.readAllStandardError()).decode(errors="replace")
                )
            path = Path(lines[-1])
            record = json.loads(path.read_text())
            validate(record)
            history = self.records.setdefault(self.running, [])
            history.append((self.tag, path, record))
            del history[:-2]
            self.remember()
            self.snapshot.unlink(missing_ok=True)
            self.job.deleteLater()
            self.job = None
            self.update_status()
        except Exception as exc:
            self.failed(str(exc))

    def results(self):
        rows = self.records.get(self.names.currentText(), [])
        if not rows or rows[-1][0] != revision(self.project.data):
            self.state.setText("Run this revision first")
            return
        record = rows[-1][2]
        if "scenario" not in record or record["gate"]["verdict"] == "ERROR":
            return
        dialog = ScenarioResults(self, record)
        for button in dialog.findChildren(QPushButton):
            if button.text() == "Replay motion":
                button.hide()
        dialog.exec()
        dialog.deleteLater()
