"""Model-bound motion documents and a graphical editor for prescribed moves."""

import json
from pathlib import Path

from PySide6.QtCore import QIODevice, QRect, QSaveFile, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from src.sim.program import Move, Program
from .theme import COLORS, icon


class Tracks(QWidget):
    """Select a clip, drag its body to retime it or drag the end to stretch it."""

    left = 165
    height_per_part = 34

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.clips = []
        self.drag = None
        self.setMouseTracking(True)
        self.setMinimumHeight(96)
        self.setToolTip(
            "Drag a block to change its start. Drag its right edge to change duration."
        )

    def paintEvent(self, event):
        moves = self.editor.moves()
        names = list(dict.fromkeys(m.part for m in moves))
        end = max((m.start_s + m.duration_s for m in moves), default=1)
        if self.drag:
            end = self.drag[-1]
        self.end = end
        self.scale = (self.width() - self.left - 20) / end
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(COLORS["base"]))
        for tick in range(6):
            x = round(self.left + end * self.scale * tick / 5)
            p.setPen(QColor(COLORS["line"]))
            p.drawLine(x, 24, x, self.height())
            p.setPen(QColor(COLORS["muted"]))
            pos = min(x + 48, self.width()) - 96
            p.drawText(QRect(pos, 0, 96, 24), Qt.AlignCenter, f"{end * tick / 5:g}s")
        for i, part in enumerate(names):
            p.drawText(
                QRect(8, 24 + i * self.height_per_part, self.left - 12, 34),
                Qt.AlignVCenter,
                p.fontMetrics().elidedText(part, Qt.ElideRight, self.left - 12),
            )
        self.clips = []
        for i, m in enumerate(moves):
            rect = QRect(
                round(self.left + m.start_s * self.scale),
                28 + names.index(m.part) * self.height_per_part,
                max(4, round(m.duration_s * self.scale) - 2),
                26,
            )
            self.clips.append(rect)
            active = i == self.editor.table.currentRow()
            p.setPen(QColor(COLORS["text"]) if active else Qt.NoPen)
            p.setBrush(QColor(COLORS["accent" if active else "raised"]))
            p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 4, 4)
            p.setPen(QColor(COLORS["text"]))
            unit = "mm" if m.kind == "Translate" else "°"
            p.drawText(
                rect.adjusted(6, 0, -8, 0),
                Qt.AlignVCenter,
                f"{m.axis} {m.amount:+g}{unit}",
            )
            p.drawLine(
                rect.right() - 4, rect.top() + 6, rect.right() - 4, rect.bottom() - 6
            )
        p.end()

    def hit(self, pos):
        for i, rect in enumerate(self.clips):
            if rect.contains(pos):
                return i, rect.right() - pos.x() < 9
        return None

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        hit = self.hit(pos)
        if hit and event.button() == Qt.LeftButton:
            row, resize = hit
            self.editor.table.selectRow(row)
            field = self.editor.table.cellWidget(row, 5 if resize else 4)
            self.drag = field, field.value(), pos.x(), self.scale, self.end

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self.drag:
            field, initial, x, scale, _ = self.drag
            field.setValue(initial + (pos.x() - x) / scale)
        else:
            hit = self.hit(pos)
            self.setCursor(
                Qt.SizeHorCursor
                if hit and hit[1]
                else Qt.OpenHandCursor
                if hit
                else Qt.ArrowCursor
            )

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.update()


class ProgramEditor(QDialog):
    def __init__(self, parent, parts, digest, moves):
        super().__init__(parent, objectName="program")
        self.setWindowTitle("Motion program")
        self.resize(1060, 610)
        self.parts = parts
        self.digest = digest
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        def button(row, text, callback, symbol=None):
            btn = QPushButton(text)
            if symbol:
                btn.setIcon(icon(symbol))
            btn.setAutoDefault(False)
            btn.clicked.connect(callback)
            row.addWidget(btn)
            return btn

        header = QHBoxLayout()
        layout.addLayout(header)
        header.addWidget(QLabel("Motion program", objectName="heading"))
        header.addStretch()
        button(header, "Open…", self.load, "FolderOpen")
        self.save_button = button(header, "Save as…", self.save, "Save")
        layout.addWidget(
            QLabel(
                "Drag blocks to set start times. Drag a right edge to stretch a move. Gaps hold the last pose."
            )
        )
        self.tracks = Tracks(self)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.tracks)
        layout.addWidget(area, 2)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        button(tools, "Add move", self.append_move)
        button(tools, "Remove", self.remove)
        tools.addStretch()
        self.total = QLabel()
        tools.addWidget(self.total)
        self.table = QTableWidget(0, 10)
        self.table.setAccessibleName("Motion instructions")
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setHorizontalHeaderLabels(
            [
                "Part",
                "Motion",
                "Axis",
                "Distance / angle",
                "Start (s)",
                "Duration (s)",
                "Steps",
                "Pivot X",
                "Pivot Y",
                "Pivot Z",
            ]
        )
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((120, 110, 64, 140, 94, 103, 70, 88, 88, 88)):
            self.table.setColumnWidth(i, width)
        self.table.currentCellChanged.connect(lambda *_: self.tracks.update())
        layout.addWidget(self.table, 3)
        layout.addWidget(
            QLabel(
                "Relative moves along model axes · Rotation uses a fixed world pivot in mm and the right-hand rule."
            )
        )
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.error = QLabel(objectName="shortcutError")
        self.error.setWordWrap(True)
        footer.addWidget(self.error, 1)
        button(footer, "Cancel", self.reject)
        self.apply = button(footer, "Use program", self.accept)
        self.apply.setObjectName("run")
        self.populate(moves)

    def moves(self):
        rows = []
        for i in range(self.table.rowCount()):
            part, kind, axis, amount, start, duration, steps, *pivot = (
                self.table.cellWidget(i, j) for j in range(10)
            )
            rows.append(
                Move(
                    part.currentText(),
                    axis.currentText(),
                    amount.value(),
                    start.value(),
                    duration.value(),
                    steps.value(),
                    kind.currentText(),
                    tuple(v.value() for v in pivot),
                )
            )
        return rows

    def populate(self, moves):
        self.table.setRowCount(0)
        for m in moves:
            self.add(m)
        self.refresh()

    def add(self, move):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, (choices, value) in enumerate(
            (
                (self.parts, move.part),
                (["Translate", "Rotate"], move.kind),
                (list("XYZ"), move.axis),
            )
        ):
            field = QComboBox()
            field.addItems(choices)
            field.setCurrentText(value)
            field.setAccessibleName(self.table.horizontalHeaderItem(column).text())
            self.table.setCellWidget(row, column, field)
            field.currentIndexChanged.connect(self.refresh)
        for column, value in enumerate(
            (move.amount, move.start_s, move.duration_s, move.steps, *move.pivot_mm), 3
        ):
            if column == 6:
                field = QSpinBox()
                field.setRange(1, 1000)
            else:
                field = QDoubleSpinBox()
                field.setDecimals(4)
                field.setRange({4: 0, 5: 0.0001}.get(column, -1e6), 1e6)
            field.setValue(value)
            field.setAccessibleName(self.table.horizontalHeaderItem(column).text())
            self.table.setCellWidget(row, column, field)
            field.valueChanged.connect(self.refresh)
        self.table.selectRow(row)

    def append_move(self):
        moves = self.moves()
        part = moves[self.table.currentRow()].part if moves else self.parts[0]
        start = max((m.end for m in moves if m.part == part), default=0)
        self.add(Move(part, "X", 10, float(start), 1, 10))
        self.refresh()

    def remove(self):
        self.table.removeRow(self.table.currentRow())
        self.refresh()

    def refresh(self):
        moves = self.moves()
        for row, move in enumerate(moves):
            rotate = move.kind == "Rotate"
            self.table.cellWidget(row, 3).setSuffix("°" if rotate else " mm")
            for column in range(7, 10):
                self.table.cellWidget(row, column).setEnabled(rotate)
        self.tracks.setMinimumHeight(
            32 + self.tracks.height_per_part * len({m.part for m in moves})
        )
        self.tracks.update()
        try:
            self.program = Program(moves)
        except ValueError as exc:
            self.program = None
            self.error.setText(str(exc))
            self.total.clear()
        else:
            self.error.clear()
            self.total.setText(
                f"{float(self.program.times[-1]):g} s   ·   {len(self.program.times)} samples"
            )
        self.apply.setEnabled(not self.error.text())
        self.save_button.setEnabled(not self.error.text())

    def save(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Save motion program", "motion.json", "JSON (*.json)"
        )
        if not name:
            return
        data = json.dumps(
            dict(self.program.encode(), model_sha256=self.digest), indent=2
        ).encode()
        file = QSaveFile(name)
        if (
            not file.open(QIODevice.WriteOnly)
            or file.write(data) != len(data)
            or not file.commit()
        ):
            QMessageBox.warning(self, "Save failed", file.errorString())

    def load(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Open motion program", "", "JSON (*.json)"
        )
        if not name:
            return
        try:
            data = json.loads(Path(name).read_text(encoding="utf-8"))
            program = Program.decode(data)
            if data.get(
                "model_sha256"
            ) != self.digest or not program.tracks.keys() <= set(self.parts):
                raise ValueError("This program belongs to another STEP model.")
            for m in program.moves:
                values = (m.amount, m.start_s, m.duration_s, *m.pivot_mm)
                if m.steps > 1000 or any(
                    abs(v) > 1e6 or round(v, 4) != v for v in values
                ):
                    raise ValueError("Values exceed editor range or precision.")
        except (ValueError, OverflowError, OSError) as exc:
            QMessageBox.warning(self, "Open failed", str(exc))
            return
        self.populate(program.moves)
