"""Progressive playback of completed STEP samples in the shared drawing views."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

from PySide6.QtCore import QProcess, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QSlider, QTextBrowser, QSpinBox, QVBoxLayout)

from .theme import COLORS, icon


class Timeline(QSlider):
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setAccessibleName("Motion frame")
        self.markers = []

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        for index in self.markers:
            x = round(7 + (self.width()-14)*index/max(1, self.maximum()))
            painter.fillRect(x-2, 0, 4, 5, QColor(COLORS["collision"]))
        painter.end()


class MotionPanel(QFrame):
    def __init__(self, owner):
        super().__init__(objectName="motion")
        self.owner = owner
        self.results = QFrame(objectName="panel")
        report = QVBoxLayout(self.results)
        report.setContentsMargins(7, 5, 7, 6)
        self.verdict = QLabel("Motion test", objectName="heading")
        report.addWidget(self.verdict)
        self.details = QTextBrowser()
        report.addWidget(self.details)
        self.export = QPushButton(icon("Download"), "Export motion manifest…")
        self.export.clicked.connect(self.save)
        report.addWidget(self.export)
        self.hide()
        self.process = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)

        def line():
            row = QHBoxLayout()
            layout.addLayout(row)
            return row

        def button(row, text, callback):
            item = QPushButton(text)
            item.clicked.connect(callback)
            row.addWidget(item)
            return item

        setup = line()
        setup.addWidget(QLabel("Motion test", objectName="heading"))
        self.part = QComboBox()
        self.part.setAccessibleName("Moving part")
        setup.addWidget(self.part, 1)
        self.axis = QComboBox()
        self.axis.addItems(list("XYZ"))
        self.axis.setAccessibleName("Travel axis")
        setup.addWidget(self.axis)
        self.travel = QDoubleSpinBox()
        self.travel.setAccessibleName("Signed travel")
        self.travel.setDecimals(4)
        self.travel.setRange(-1e6, 1e6)
        self.travel.setSuffix(" mm")
        self.travel.setValue(20)
        setup.addWidget(self.travel)
        self.steps = QSpinBox()
        self.steps.setRange(1, 1000)
        self.steps.setValue(20)
        self.steps.setSuffix(" steps")
        self.steps.setAccessibleName("Travel intervals")
        setup.addWidget(self.steps)
        self.run = button(setup, "Test motion", self.start)
        self.run.setIcon(icon("Play"))
        self.run.setObjectName("run")
        self.close_btn = button(setup, "Exit", self.leave)
        self.inputs = [self.part, self.axis, self.travel, self.steps]
        for widget in self.inputs:
            signal = widget.currentIndexChanged if isinstance(widget, QComboBox) else widget.valueChanged
            signal.connect(self.reset)

        controls = line()
        self.back = button(controls, "Prev", lambda: self.seek(self.slider.value()-1))
        self.back.setToolTip("Previous frame")
        self.play = button(controls, "Play", self.toggle)
        self.next = button(controls, "Next", lambda: self.seek(self.slider.value()+1))
        self.next.setToolTip("Next frame")
        self.slider = Timeline()
        self.slider.valueChanged.connect(self.show_frame)
        self.slider.sliderPressed.connect(self.pause)
        self.slider.actionTriggered.connect(self.pause)
        controls.addWidget(self.slider, 1)
        self.position = QLabel()
        controls.addWidget(self.position)
        self.speed = QComboBox()
        for speed in (.25, .5, 1, 2):
            self.speed.addItem(f"{speed:g}×", speed)
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(self.rate)
        self.rate()
        controls.addWidget(self.speed)
        self.jump = button(controls, "First overlap", lambda: self.seek(self.slider.markers[0]))
        self.isolate = button(controls, "Isolate", self.focus)
        self.restore = button(controls, "Show all", lambda: owner.actions_by_id["all"].trigger())
        info = line()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        info.addWidget(self.summary, 1)
        self.progress = QLabel()
        info.addWidget(self.progress)
        self.reset()

    def open(self):
        w = self.owner
        w.mode("select")
        self.original = list(w.view.visible)
        with QSignalBlocker(self.part):
            self.part.clear()
            self.part.addItems([p["id"] for p in w.view.parts])
            self.part.setCurrentIndex(max(0, w.view.selected))
        self.reset()
        w.reports.setCurrentWidget(self.results)
        self.show()
        w.controls()

    def leave(self):
        if self.process:
            return
        self.reset()
        self.hide()
        self.owner.reports.setCurrentIndex(0)
        self.owner.show_only(self.original)
        self.owner.controls()

    def pose(self, state):
        for view in self.owner.space.views.values():
            view.motion = state
            view.redraw()

    def reset(self):
        self.pause()
        self.frames = []
        self.slider.markers.clear()
        self.slider.setRange(0, 0)
        self.slider.update()
        self.position.setText("—")
        self.verdict.setText("Motion test")
        self.verdict.setStyleSheet("")
        self.details.setPlainText("The orange part follows the specified path. Red parts overlap it. "
                                  "Dashed boxes show projected overlap bounds.\n\n"
                                  "Kinematic samples only. No impact forces or physical response.")
        self.export.setEnabled(False)
        self.summary.setToolTip("")
        self.progress.clear()
        self.progress.setToolTip("")
        self.summary.setText("Signed linear travel · All other parts fixed, including hidden parts · Sampled positions only")
        for control in (self.play, self.back, self.next, self.jump, self.isolate, self.slider):
            control.setEnabled(False)
        self.pose(None)

    def start(self):
        if self.process:
            self.stop.touch()
            self.run.setEnabled(False)
            self.progress.setText("Stopping…")
            return
        w = self.owner
        if not self.travel.value():
            self.summary.setText("Enter a nonzero travel distance.")
            return
        self.reset()
        w.show_only(range(len(w.items)))
        options = dict(moving=self.part.currentText(), axis=self.axis.currentText(),
                       travel=self.travel.value(), steps=self.steps.value(), expected_hash=w.digest)
        offset = [0., 0., 0.]
        offset[self.axis.currentIndex()] = self.travel.value()
        for view in w.space.views.values():
            view.fit(travel=(self.part.currentIndex(), offset))
        self.work = tempfile.TemporaryDirectory(dir="build/gui")
        self.stop = Path(self.work.name)/"cancel"
        self.buffer = b""
        self.result = {}
        self.process = w.job = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.receive)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        for widget in [*self.inputs, self.close_btn]:
            widget.setEnabled(False)
        self.verdict.setText("Motion test · Running")
        self.run.setText("Stop")
        self.progress.setText("Reading STEP…")
        w.controls()
        self.follow = True
        self.process.start(sys.executable, ["-m", "src.sim.motion", w.model, json.dumps(options), str(self.stop)])

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.result = {"error": self.process.errorString()}
            self.finish(1)

    def receive(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if not line.startswith(b"MOTION "):
                continue
            data = json.loads(line[7:])
            if "frame" not in data:
                self.result = data
                continue
            frame = data["frame"]
            self.frames.append(frame)
            index = frame["index"]
            self.slider.setMaximum(index)
            if frame["hits"]:
                self.slider.markers.append(index)
                self.jump.setEnabled(True)
            self.progress.setText(f"Testing {index} / {self.steps.value()}")
            if not index:
                self.play.setEnabled(True)
                self.slider.setEnabled(True)
                self.show_frame()
                if self.follow:
                    self.resume()
            self.next.setEnabled(self.slider.value() < index)

    def finish(self, code):
        self.receive()
        self.work.cleanup()
        self.process.deleteLater()
        self.process = self.owner.job = None
        for widget in [*self.inputs, self.close_btn, self.run]:
            widget.setEnabled(True)
        self.run.setText("Test motion")
        self.owner.controls()
        if code or "verdict" not in self.result or len(self.frames) != self.steps.value()+1:
            self.pause()
            self.verdict.setText("Motion test · Incomplete")
            self.progress.setText("Incomplete")
            self.summary.setText(self.result.get("error", "Motion worker failed. Only received frames available."))
        else:
            verdict = self.result["verdict"]
            summary = {"FAIL": f"Overlap in {len(self.slider.markers)} frames",
                       "REVIEW_REQUIRED": "Review gaps between samples",
                       "ERROR": "Unresolved intersections", "PASS": "Swept bounds separated"}
            self.progress.setText(summary[verdict])
            color = {"PASS": "good", "REVIEW_REQUIRED": "gold"}.get(verdict, "bad")
            self.verdict.setStyleSheet(f"color:{COLORS[color]}")
            self.verdict.setText("Motion test · " + verdict.replace("_", " "))
            self.manifest = Path("manifests/runs") / (self.result["run_id"] + ".json")
            self.progress.setToolTip(str(self.manifest))
            self.export.setEnabled(True)

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export motion manifest", self.manifest.name)
        if path:
            try:
                shutil.copyfile(self.manifest, path)
            except OSError as exc:
                QMessageBox.warning(self, "Export failed", str(exc))

    def rate(self):
        self.timer.setInterval(round(100/self.speed.currentData()))

    def pause(self):
        self.follow = False
        self.timer.stop()
        self.play.setText("Play")

    def resume(self):
        self.follow = True
        self.timer.start()
        self.play.setText("Pause")

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        else:
            if not self.process and self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.resume()

    def advance(self):
        if self.slider.value() < self.slider.maximum():
            self.slider.setValue(self.slider.value()+1)
        elif not self.process:
            self.pause()

    def seek(self, index):
        self.pause()
        self.slider.setValue(index)

    def show_frame(self):
        if not self.frames:
            return
        index = self.slider.value()
        frame = self.frames[index]
        moving = self.part.currentIndex()
        obstacles = [self.part.findText(hit["parts"][1]) for hit in frame["hits"]]
        self.pose((moving, frame, obstacles))
        self.back.setEnabled(index > 0)
        self.next.setEnabled(index < self.slider.maximum())
        self.isolate.setEnabled(bool(obstacles))
        value = frame["offset_mm"][self.axis.currentIndex()]
        self.position.setText(f"{index}/{self.steps.value()}   ·   {value:+.5g} mm")
        details = [hit["message"] for hit in frame["hits"]+frame["errors"]]
        if obstacles:
            if index == self.slider.markers[0]:
                self.pause()
            names = ", ".join(dict.fromkeys(hit["parts"][1] for hit in frame["hits"]))
            text = f"Overlap with {names} · Dashed bounds · Prescribed motion continues through solids"
        elif frame["errors"]:
            text = "Intersection unresolved"
        else:
            text = "No overlap at this sample"
            if frame["possible_since_previous"]:
                text += " · Preceding interval uncertain"
        if frame["errors"] and obstacles:
            text += " · Some pairs unresolved"
        self.summary.setText(text)
        self.summary.setToolTip("\n".join(details))
        report = [f"Frame {index}  ·  {self.part.currentText()}  ·  {self.axis.currentText()} {value:+.5g} mm"]
        report.extend(details or ["No overlap at this sample."])
        if frame["possible_since_previous"]:
            report.append("Overlap between this sample and the previous one cannot be excluded.")
        report.append("Dashed boxes show overlap bounds. No impact response or deformation calculated.")
        self.details.setPlainText("\n\n".join(report))

    def focus(self):
        moving, _, obstacles = self.owner.view.motion
        self.owner.show_only([moving, *obstacles])
