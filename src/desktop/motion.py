"""Progressive playback of completed STEP samples in the shared drawing views."""

from itertools import product
import json
from pathlib import Path
import shutil
import sys
import tempfile

import numpy as np
from PySide6.QtCore import QProcess, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QTextBrowser,
    QSpinBox,
    QVBoxLayout,
)

from .theme import COLORS, icon
from .program import ProgramEditor
from src.sim.program import Move, Program


class Timeline(QSlider):
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setAccessibleName("Motion frame")
        self.markers = []

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        for index in self.markers:
            x = round(7 + (self.width() - 14) * index / max(1, self.maximum()))
            painter.fillRect(x - 2, 0, 4, 5, QColor(COLORS["collision"]))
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
        self.program = None
        self.saved = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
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
        self.edit = button(setup, "Program…", self.edit_program)
        self.description = QLabel(objectName="heading")
        setup.addWidget(self.description, 1)
        self.quick = button(setup, "Single move", lambda: self.use(None))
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
            signal = (
                widget.currentIndexChanged
                if isinstance(widget, QComboBox)
                else widget.valueChanged
            )
            signal.connect(self.reset)

        controls = line()
        self.back = button(controls, "Prev", lambda: self.seek(self.slider.value() - 1))
        self.back.setToolTip("Previous frame")
        self.play = button(controls, "Play", self.toggle)
        self.next = button(controls, "Next", lambda: self.seek(self.slider.value() + 1))
        self.next.setToolTip("Next frame")
        self.slider = Timeline()
        self.slider.valueChanged.connect(self.show_frame)
        self.slider.sliderPressed.connect(self.pause)
        self.slider.actionTriggered.connect(self.pause)
        controls.addWidget(self.slider, 1)
        self.position = QLabel()
        controls.addWidget(self.position)
        self.speed = QComboBox()
        for speed in (0.25, 0.5, 1, 2):
            self.speed.addItem(f"{speed:g}×", speed)
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(self.rate)
        controls.addWidget(self.speed)
        self.jump = button(
            controls, "First overlap", lambda: self.seek(self.slider.markers[0])
        )
        self.isolate = button(controls, "Isolate", self.focus)
        self.restore = button(
            controls, "Show all", lambda: owner.actions_by_id["all"].trigger()
        )
        info = line()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        info.addWidget(self.summary, 1)
        self.progress = QLabel()
        info.addWidget(self.progress)
        self.reset()

    def open_program(self):
        self.open()
        if not self.edit_program():
            self.leave()

    def edit_program(self):
        self.pause()
        w = self.owner
        source = self.program or self.saved.get(w.digest)
        moves = source.moves if source else [self.single()]
        dialog = ProgramEditor(w, [p["id"] for p in w.view.parts], w.digest, moves)
        accepted = dialog.exec()
        if accepted:
            self.saved[w.digest] = dialog.program
            self.use(dialog.program)
        dialog.deleteLater()
        return accepted

    def single(self):
        return Move(
            self.part.currentText(),
            self.axis.currentText(),
            self.travel.value(),
            0,
            self.steps.value() / 10,
            self.steps.value(),
        )

    def use(self, program):
        self.program = program
        for widget in self.inputs:
            widget.setVisible(program is None)
        self.quick.setVisible(program is not None)
        self.description.setVisible(program is not None)
        if program:
            self.description.setText(
                f"{len(program.moves)} moves   ·   {len(program.tracks)} parts"
                f"   ·   {float(program.times[-1]):g} s"
            )
        self.reset()

    def open(self):
        w = self.owner
        w.mode("select")
        self.original = list(w.view.visible)
        with QSignalBlocker(self.part):
            self.part.clear()
            self.part.addItems([p["id"] for p in w.view.parts])
            self.part.setCurrentIndex(max(0, w.view.selected))
        self.use(None)
        w.reports.setCurrentWidget(self.results)
        self.show()
        w.controls()

    def replay(self, record):
        self.open()
        self.owner.show_only(range(len(self.owner.items)))
        self.replaying = True
        self.indices = {p["id"]: i for i, p in enumerate(self.owner.view.parts)}
        from .timeline import channels

        self.readings = dict(channels(record["scenario"]))
        self.frames = record["results"]["frames"]
        self.history = (
            record["scenario"]["studies"].get("mechanism", {}).get("history", [])
        )
        self.last = len(self.frames) - 1
        self.slider.setMaximum(self.last)
        self.slider.markers = [f["index"] for f in self.frames if f["hits"]]
        self.jump.setEnabled(bool(self.slider.markers))
        for widget in [*self.inputs, self.run, self.edit, self.quick]:
            widget.hide()
        self.description.setText("Scenario playback")
        self.description.show()
        self.verdict.setText("Combined gate · " + record["gate"]["verdict"])
        self.export.setEnabled(True)
        self.manifest = Path("manifests/runs") / (record["run_id"] + ".json")
        self.play.setEnabled(True)
        self.slider.setEnabled(True)
        self.show_frame()

    def leave(self):
        if self.process:
            return
        self.reset()
        self.run.show()
        self.edit.show()
        self.hide()
        self.owner.reports.setCurrentIndex(0)
        self.owner.show_only(self.original)
        self.owner.controls()

    def pose(self, state):
        for view in self.owner.space.views.values():
            view.motion = state
            view.redraw()

    def reset(self):
        self.replaying = False
        self.history = []
        self.readings = {}
        self.pause()
        self.frames = []
        self.slider.markers.clear()
        self.slider.setRange(0, 0)
        self.slider.update()
        self.position.setText("—")
        self.verdict.setText("Motion test")
        self.verdict.setStyleSheet("")
        self.details.setPlainText(
            "Orange parts follow their paths. Overlap partners turn red. "
            "Dashed boxes show projected overlap bounds.\n\n"
            "Kinematic samples only. No impact forces or physical response."
        )
        self.export.setEnabled(False)
        self.summary.setToolTip("")
        self.progress.clear()
        self.progress.setToolTip("")
        self.summary.setText(
            "Signed linear travel · All other parts fixed, including hidden parts · Sampled positions only"
        )
        for control in (
            self.play,
            self.back,
            self.next,
            self.jump,
            self.isolate,
            self.slider,
        ):
            control.setEnabled(False)
        if self.program:
            self.summary.setText(
                "Programmed motion · All parts checked against moving parts · Sampled positions only"
            )
        self.pose(None)

    def start(self):
        if self.process:
            self.stop.touch()
            self.run.setEnabled(False)
            self.progress.setText("Stopping…")
            return
        w = self.owner
        if not self.program and not self.travel.value():
            self.summary.setText("Enter a nonzero travel distance.")
            return
        self.reset()
        w.show_only(range(len(w.items)))
        self.source = self.program or Program([self.single()])
        self.last = len(self.source.times) - 1
        self.indices = {p["id"]: i for i, p in enumerate(w.view.parts)}
        # Bound each displayed pose with transformed original box corners.
        corners = {
            p["id"]: np.array([(*v, 1) for v in product(*zip(p["min"], p["max"]))])
            for p in w.view.parts
            if p["id"] in self.source.tracks
        }
        span = np.vstack(
            [
                corners[name] @ np.asarray(matrix).T
                for sample in self.source.samples()
                for name, matrix in sample.poses.items()
            ]
        )
        for view in w.space.views.values():
            view.fit(travel=span)
        self.work = tempfile.TemporaryDirectory(dir="build/gui")
        options = Path(self.work.name) / "program.json"
        request = (
            dict(program=self.source.encode())
            if self.program
            else dict(
                moving=self.part.currentText(),
                axis=self.axis.currentText(),
                travel=self.travel.value(),
                steps=self.steps.value(),
            )
        )
        options.write_text(json.dumps(dict(request, expected_hash=w.digest)))
        self.stop = Path(self.work.name) / "cancel"
        self.buffer = b""
        self.result = {}
        self.process = w.job = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.receive)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        for widget in [*self.inputs, self.edit, self.quick, self.close_btn]:
            widget.setEnabled(False)
        self.verdict.setText("Motion test · Running")
        self.run.setText("Stop")
        self.progress.setText("Reading STEP…")
        w.controls()
        self.follow = True
        self.process.start(
            sys.executable,
            ["-m", "src.sim.motion", w.model, str(options), str(self.stop)],
        )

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
            self.progress.setText(f"Testing frame {index}")
            if not index:
                self.play.setEnabled(True)
                self.slider.setEnabled(True)
                self.show_frame()
            if self.follow and not self.timer.isActive():
                self.resume()
            self.next.setEnabled(self.slider.value() < index)

    def finish(self, code):
        self.receive()
        self.work.cleanup()
        self.process.deleteLater()
        self.process = self.owner.job = None
        for widget in [*self.inputs, self.edit, self.quick, self.close_btn, self.run]:
            widget.setEnabled(True)
        self.run.setText("Test motion")
        self.owner.controls()
        if self.result.get("frame_count", 0) >= self.last + 1:
            self.last = self.result["frame_count"] - 1
        if code or "verdict" not in self.result or len(self.frames) != self.last + 1:
            self.pause()
            self.verdict.setText("Motion test · Incomplete")
            self.progress.setText("Incomplete")
            self.summary.setText(
                self.result.get(
                    "error", "Motion worker failed. Only received frames available."
                )
            )
        else:
            verdict = self.result["verdict"]
            summary = {
                "FAIL": f"Overlap in {len(self.slider.markers)} frames",
                "REVIEW_REQUIRED": "Review gaps between samples",
                "ERROR": "Unresolved intersections",
                "PASS": "Swept bounds separated",
            }
            self.progress.setText(summary[verdict])
            color = {"PASS": "good", "REVIEW_REQUIRED": "gold"}.get(verdict, "bad")
            self.verdict.setStyleSheet(f"color:{COLORS[color]}")
            self.verdict.setText("Motion test · " + verdict.replace("_", " "))
            self.manifest = Path("manifests/runs") / (self.result["run_id"] + ".json")
            self.progress.setToolTip(str(self.manifest))
            self.export.setEnabled(True)
            if self.slider.value() == self.last:
                self.pause()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export motion manifest", self.manifest.name
        )
        if path:
            try:
                shutil.copyfile(self.manifest, path)
            except OSError as exc:
                QMessageBox.warning(self, "Export failed", str(exc))

    def rate(self):
        if self.follow:
            self.resume()

    def pause(self):
        self.follow = False
        self.timer.stop()
        self.play.setText("Play")

    def resume(self):
        self.follow = True
        index = self.slider.value()
        if index < self.slider.maximum():
            dt = self.frames[index + 1]["time_s"] - self.frames[index]["time_s"]
            self.delay(max(1, round(float(dt) * 1000 / self.speed.currentData())))
        elif not self.process:
            self.pause()
            return
        self.play.setText("Pause")

    def delay(self, ms):
        # QTimer accepts a signed 32-bit millisecond interval.
        chunk = min(ms, 2**31 - 1)
        self.remaining = ms - chunk
        self.timer.start(chunk)

    def toggle(self):
        if self.follow:
            self.pause()
        else:
            if not self.process and self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.resume()

    def advance(self):
        if self.remaining:
            self.delay(self.remaining)
            return
        if self.slider.value() < self.slider.maximum():
            self.slider.setValue(self.slider.value() + 1)
        if self.follow:
            self.resume()

    def seek(self, index):
        self.pause()
        self.slider.setValue(index)

    def show_frame(self):
        if not self.frames:
            return
        index = self.slider.value()
        frame = self.frames[index]
        moving = {
            self.indices[name]: np.array(matrix)
            for name, matrix in frame["poses"].items()
        }
        obstacles = [self.indices[hit["parts"][1]] for hit in frame["hits"]]
        self.pose((moving, frame, obstacles))
        self.back.setEnabled(index > 0)
        self.next.setEnabled(index < self.slider.maximum())
        self.isolate.setEnabled(bool(obstacles))
        time = frame["time_s"]
        position = f"{time:.5g} s"
        if not self.program and not self.replaying:
            value = moving[self.part.currentIndex()][self.axis.currentIndex(), 3]
            position += f"  ·  {value:+.5g} mm"
        self.position.setText(position)
        details = [hit["message"] for hit in frame["hits"] + frame["errors"]]
        if obstacles:
            if index == self.slider.markers[0]:
                self.pause()
            names = ", ".join(dict.fromkeys(hit["parts"][1] for hit in frame["hits"]))
            text = f"Overlap with {names} · Dashed bounds"
            if not self.history:
                text += " · Prescribed motion continues through solids"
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
        report = [f"Frame {index}/{self.last}  ·  {position}"]
        report.extend(details or ["No overlap at this sample."])
        if self.replaying:
            for key, value in self.readings.get(time, {}).items():
                if key.startswith(("heat", "vacuum", "transient", "Peak speed")):
                    report.append(f"{key} · {value:.6g}")
        if self.history:
            sample = self.history[index]
            report.append(
                f"Joint coordinates (SI) {sample['q']}\nDrive effort {sample['drive']}"
            )
            if "electrical" in sample:
                e = sample["electrical"]
                state = (
                    f"Back EMF {e['back_emf_V']:.5g} V"
                    if e["powered"]
                    else "Drive disconnected"
                )
                report.append(f"Motor current {e['current_A']:.5g} A · {state}")
            for contact in sample["contacts"]:
                report.append(
                    f"{' + '.join(contact['parts'])} · normal force {contact['normal_N']:.5g} N"
                )
        for move in () if self.replaying else self.source.moves:
            if move.start_s <= time <= float(move.end):
                unit = "mm" if move.kind == "Translate" else "°"
                amount = move.amount * (time - move.start_s) / move.duration_s
                report.append(
                    f"{move.part}  ·  {move.axis} {amount:+.5g} / {move.amount:+g} {unit}"
                )
        if frame["possible_since_previous"]:
            report.append(
                "Overlap between this sample and the previous one cannot be excluded."
            )
        report.append(
            "MuJoCo soft contact · no deformation"
            if self.history
            else "Dashed boxes show overlap bounds. No impact response or deformation calculated."
        )
        self.details.setPlainText("\n\n".join(report))

    def focus(self):
        hits = self.frames[self.slider.value()]["hits"]
        self.owner.show_only(
            {self.indices[name] for hit in hits for name in hit["parts"]}
        )
