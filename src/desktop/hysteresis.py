"""Show the original circuit samples in acquisition order, including reversals."""

import numpy as np
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QLabel, QSlider, QVBoxLayout, QWidget

from .theme import COLORS


class LoopPlot(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 240)
        self.index = 0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(COLORS["base"]))
        cx, cy = self.width() / 2, self.height() / 2
        dx, dy = cx - 78, cy - 42
        p.setPen(QColor(COLORS["line"]))
        p.drawLine(QPointF(cx - dx, cy), QPointF(cx + dx, cy))
        p.drawLine(QPointF(cx, cy - dy), QPointF(cx, cy + dy))
        p.setPen(QColor(COLORS["text"]))
        p.drawText(14, 22, "Flux density B (T)")
        p.drawText(int(cx) - 78, self.height() - 12, "Field strength H (A/m)")
        p.drawText(int(cx) + 8, 31, f"{self.bmax:.4g}")
        p.drawText(int(cx) + 8, self.height() - 28, f"{-self.bmax:.4g}")
        for sign in (-1, 1):
            text = f"{sign * self.hmax:.4g}"
            x = cx + sign * dx - p.fontMetrics().horizontalAdvance(text) / 2
            p.drawText(int(x), int(cy) + 20, text)

        def point(i):
            return QPointF(
                cx + dx * self.h[i] / (self.hmax or 1),
                cy - dy * self.b[i] / (self.bmax or 1),
            )

        for lo, hi, color in (
            (self.index, len(self.h), "muted"),
            (0, self.index + 1, "good"),
        ):
            path = QPainterPath(point(lo))
            for i in range(lo + 1, hi):
                path.lineTo(point(i))
            p.setPen(QPen(QColor(COLORS[color]), 2))
            p.drawPath(path)
        p.setBrush(QColor(COLORS["gold"]))
        p.setPen(Qt.NoPen)
        p.drawEllipse(point(self.index), 5, 5)
        p.end()


class CoreLoop(QWidget):
    def __init__(self, transient):
        super().__init__()
        self.study = transient
        self.core = QComboBox()
        self.core.addItems(list(transient["hysteresis"]))
        self.plot = LoopPlot()
        self.reading = QLabel()
        self.audit = QLabel()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, len(transient["raw_time_s"]) - 1)
        self.slider.setValue(self.slider.maximum())
        layout = QVBoxLayout(self)
        for widget in (self.core, self.plot, self.reading, self.slider, self.audit):
            layout.addWidget(widget)
        self.core.currentTextChanged.connect(self.select)
        self.slider.valueChanged.connect(self.seek)
        self.select(self.core.currentText())

    def select(self, name):
        raw = self.study["raw"]
        plot = self.plot
        plot.h = np.asarray(raw[name + "_H_A_m"])
        plot.b = np.asarray(raw[name + "_T"])
        plot.hmax, plot.bmax = max(abs(plot.h)), max(abs(plot.b))
        audit = self.study["hysteresis"][name]
        self.audit.setText(
            f"Path work  {audit['path_work_J']:.6g} J     "
            f"Peak flux mismatch  {audit['peak_flux_residual_Wb']:.5g} Wb"
        )
        self.seek(self.slider.value())

    def seek(self, i):
        time = self.study["raw_time_s"][i]
        self.reading.setText(
            f"{time:.7g} s     H  {self.plot.h[i]:.6g} A/m     B  {self.plot.b[i]:.6g} T"
        )
        self.plot.index = i
        self.plot.update()


class CellLoops(QWidget):
    """Select a finite element by its center, preserving the computed phase order."""

    def __init__(self, em):
        super().__init__()
        self.data = em["hysteresis"]
        self.core = QComboBox()
        for i, (x, y, z) in enumerate(em["centers_mm"]):
            self.core.addItem(f"Cell {i + 1} · ({x:.5g}, {y:.5g}, {z:.5g}) mm")
        self.plot = LoopPlot()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, len(self.data["B_T"][0]) - 1)
        self.slider.setValue(self.slider.maximum())
        self.reading = QLabel()
        layout = QVBoxLayout(self)
        for widget in (self.core, self.plot, self.slider, self.reading):
            layout.addWidget(widget)
        self.core.currentIndexChanged.connect(self.select)
        self.slider.valueChanged.connect(self.refresh)
        self.core.setCurrentIndex(int(np.argmax(self.data["loss_W"])))
        self.select(self.core.currentIndex())

    def select(self, index):
        self.plot.h = np.asarray(self.data["H_A_m"][index])
        self.plot.b = np.asarray(self.data["B_T"][index])
        self.plot.hmax = max(abs(self.plot.h))
        self.plot.bmax = max(abs(self.plot.b))
        self.refresh()

    def refresh(self):
        i = self.plot.index = self.slider.value()
        watts = self.data["loss_W"][self.core.currentIndex()]
        self.reading.setText(
            f"{360 * i / self.slider.maximum():.5g}° · H {self.plot.h[i]:.6g} A/m · B {self.plot.b[i]:.6g} T · {watts:.6g} W"
        )
        self.plot.update()
