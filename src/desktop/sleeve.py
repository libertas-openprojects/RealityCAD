"""Annular cell readings synchronized with the shared results timeline."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QLabel,
    QSlider,
    QComboBox,
    QPushButton,
    QHBoxLayout,
    QHeaderView,
)

from .theme import COLORS


class SleeveView(QWidget):
    signals = {
        "Current density (A/m²)": "eddy_density_A_m2",
        "Peak |density|, previous interval (A/m²)": "eddy_peak_density_A_m2",
        "Mean loss, previous interval (W)": "eddy_previous_loss_W",
        "Current (A)": "eddy_current_A",
        "Motion EMF (V)": "eddy_induced_V",
    }

    def __init__(self, scenario, clock):
        super().__init__()
        meta = scenario["studies"]["magnetic"]["eddy_sleeve"]
        spec = scenario["request"]["magnetic"]["eddy_sleeve"]
        self.nr, self.nz = spec["radial_cells"], spec["axial_cells"]
        self.samples = scenario["timeline"]
        self.rows = scenario["studies"]["mechanism"]["history"]
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.signal = QComboBox()
        self.signal.addItems(list(self.signals))
        self.peak = QPushButton("Peak magnitude")
        controls.addWidget(self.signal, 1)
        controls.addWidget(self.peak)
        layout.addLayout(controls)
        self.table = QTableWidget(self.nz, self.nr)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        cells = meta["cells_rz_m"]
        self.table.setHorizontalHeaderLabels(
            [f"r {r * 1000:.5g} mm" for r, z in cells[: self.nr]]
        )
        self.table.setVerticalHeaderLabels(
            [f"z {z * 1000:.5g} mm" for r, z in reversed(cells[:: self.nr])]
        )
        for header in (self.table.horizontalHeader(), self.table.verticalHeader()):
            header.setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        self.stamp = QLabel()
        layout.addWidget(self.stamp)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, clock.maximum())
        layout.addWidget(self.slider)
        layout.addWidget(
            QLabel(
                "Cell centers relative to the sleeve. Blue is positive, orange negative. Color scale spans the run."
            )
        )
        self.slider.setValue(clock.value())
        self.slider.valueChanged.connect(clock.setValue)
        clock.valueChanged.connect(self.slider.setValue)
        self.slider.valueChanged.connect(self.refresh)
        self.signal.currentIndexChanged.connect(self.select)
        self.peak.clicked.connect(self.jump)
        self.select()

    def select(self):
        key = self.signals[self.signal.currentText()]
        self.data = [row["electrical"][key] for row in self.rows]
        self.maximum, self.index, self.cell = max(
            (abs(v), i, k) for i, row in enumerate(self.data) for k, v in enumerate(row)
        )
        self.refresh()

    def jump(self):
        for i, sample in enumerate(self.samples):
            if sample["samples"].get("mechanism") == self.index:
                self.slider.setValue(i)
                self.table.scrollToItem(self.table.item(*self.location(self.cell)))
                break

    def location(self, k):
        return self.nz - 1 - k // self.nr, k % self.nr

    def refresh(self):
        index = self.samples[self.slider.value()]["samples"].get("mechanism")
        if index is None:
            self.table.clearContents()
            self.stamp.setText("No motion sample at this time.")
            return
        for k, value in enumerate(self.data[index]):
            color = QColor(COLORS["focus" if value >= 0 else "moving"])
            color.setAlphaF(0.55 * abs(value) / self.maximum if self.maximum else 0)
            item = QTableWidgetItem(f"{k + 1} · {value:.5g}")
            item.setTextAlignment(Qt.AlignCenter)
            item.setBackground(color)
            item.setToolTip(f"Cell {k + 1} · {value:.10g}")
            self.table.setItem(*self.location(k), item)
        self.stamp.setText(
            f"{self.rows[index]['time_s']:.7g} s   ·   Peak magnitude {self.maximum:.6g} in cell {self.cell + 1}"
        )
