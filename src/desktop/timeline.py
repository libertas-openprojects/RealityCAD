"""Simultaneous readings indexed by solver time, without filling missing samples."""
import numpy as np
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import (QWidget, QComboBox, QVBoxLayout, QHBoxLayout, QLabel,
                               QSlider, QTableWidget, QTableWidgetItem)
from .theme import COLORS


def channels(scenario):
    studies = scenario["studies"]
    for entry in scenario.get("timeline", []):
        values = {}
        for name, i in entry["samples"].items():
            study = studies[name]
            sample = study["history"][i]
            if name == "mechanism":
                for key in ("q", "velocity", "drive"):
                    for axis, value in enumerate(sample[key]):
                        values[f"{key} {axis+1} (SI)"] = value
                for joint, readings in sample.get("joints", {}).items():
                    values[f"{joint} damping (W)"] = readings["damping_W"]
                    if "dry_friction_W" in readings:
                        values[f"{joint} dry friction (W)"] = readings["dry_friction_W"]
                    if "tension_N" in readings:
                        values[f"{joint} tension (N)"] = readings["tension_N"]
                for key,value in sample.get("piston",{}).items():
                    values["Piston · "+key] = value
                for bond, state in sample.get("bonds", {}).items():
                    values[f"{bond} reaction (N)"] = state["reaction_N"]
                    values[f"{bond} trial force (N)"] = state["trial_N"]
                    values[f"{bond} broken"] = int(state["broken"])
                for link, state in sample.get("links", {}).items():
                    values[f"{link} length (mm)"] = state["length_mm"]
                    values[f"{link} tension (N)"] = state["tension_N"]
                    values[f"{link} broken"] = int(state["broken"])
                for key, value in sample.get("signals", {}).items():
                    unit = scenario["signal_units"][key]
                    values[f"Signal · {key} ({unit})"] = value
                if "magnetic" in studies and "magnetic_N_Nm" in sample:
                    for axis, value in zip(("Fx (N)","Fy (N)","Fz (N)","Tx (Nm)","Ty (Nm)","Tz (Nm)"),
                                           sample["magnetic_N_Nm"],strict=True):
                        values["Magnetic "+axis] = value
                if "coupled_field" in sample:
                    field = sample["coupled_field"]
                    if "core_peak_T" in field:
                        values["Coupled core peak (T)"] = field["core_peak_T"]
                    values["Coupled probe peak (T)"] = field["peak_T"]
                    for n, excitation in enumerate(field["ampere_turns"],1):
                        values[f"Coil {n} (A·turn)"] = excitation
                values["Contacts"] = len(sample["contacts"])
                for key, value in sample.get("electrical", {}).items():
                    if type(value) in (float, int):
                        title = {"induced_V": "Induced voltage (V)", "converted_W": "Converted power (W)",
                                 "ring_current_A": "Ring current (A)", "ring_induced_V": "Ring motion EMF (V)",
                                 "ring_previous_loss_W": "Ring loss, previous interval (W)",
                                 "ring_effort": "Ring force (N)" if scenario.get("exchange",{}).get("position_unit")=="m"
                                                else "Ring torque (Nm)",
                                 "field_gain_SI": "Force per ampere (N/A)" if scenario.get("exchange",{}).get("position_unit")=="m"
                                                  else "Torque per ampere (Nm/A)",
                                 "bearing_C": "Bearing temperature (°C)", "clearance_um": "Bearing clearance (µm)",
                                 "bearing_loss_W": "Bearing drag loss (W)", "damping_SI": "Bearing damping (SI)",
                                 "winding_to_bearing_W": "Winding to bearing (W)"}.get(key, "Motor "+key)
                        values[title] = value
            elif name == "fmi":
                for key, unit in study["port_units"].items():
                    values[f"FMI · {key} ({unit})"] = sample[key]
            elif name == "flex":
                values["Peak displacement (mm)"] = sample["peak_mm"]
                if "normal_load_N" in sample:
                    values["Total normal load (N)"] = sample["normal_load_N"]
                    for axis,v in zip("XYZ", sample["striker_velocity_m_s"],strict=True):
                        values[f"Striker {axis} velocity (m/s)"] = v
            elif name == "flow":
                if "peak_k_m2_s2" in sample:
                    values["Peak turbulent kinetic energy (m²/s²)"] = sample["peak_k_m2_s2"]
                values["Peak speed (m/s)"] = float(np.linalg.norm(sample["velocity_m_s"], axis=1).max())
            else:
                for valve, series in enumerate(study.get("valves_m3_s", []), 1):
                    values[f"Valve {valve} (m³/s)"] = series[i]
                for key, value in sample.items():
                    if key != "time_s" and type(value) in (float, int):
                        values[f"{name} · {key} {study.get('units', '')}".strip()] = value
        yield entry["time_s"], values


class Trace(QWidget):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.setMinimumHeight(155)
        self.index = 0
        self.key = ""

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(COLORS["base"]))
        points = [(t, values[self.key]) for t, values in self.rows if self.key in values]
        if points:
            low, high = min(y for _,y in points), max(y for _,y in points)
            start, end = self.rows[0][0], self.rows[-1][0]
            x = lambda t: 90+(self.width()-110)*(t-start)/((end-start) or 1)
            y = lambda v: 18+(self.height()-42)*(high-v)/((high-low) or 1)
            p.setPen(QColor(COLORS["text"]))
            p.drawText(6, 20, f"{high:.5g}")
            p.drawText(6, self.height()-20, f"{low:.5g}")
            cursor = x(self.rows[self.index][0])
            p.drawLine(QPointF(cursor, 0), QPointF(cursor, self.height()))
            p.setPen(QColor(COLORS["good"]))
            last = None
            for t, values in self.rows:
                if self.key not in values:
                    last = None
                    continue
                point = QPointF(x(t), y(values[self.key]))
                if last is not None:
                    p.drawLine(last, point)
                p.drawEllipse(point, 2, 2)
                last = point
        p.end()


class Timeline(QWidget):
    def __init__(self, scenario):
        super().__init__()
        self.rows = list(channels(scenario))
        layout = QVBoxLayout(self)
        self.signal = QComboBox()
        self.keys = sorted({key for _, values in self.rows for key in values})
        self.signal.addItems(self.keys)
        layout.addWidget(self.signal)
        self.plot = Trace(self.rows)
        layout.addWidget(self.plot)
        bar = QHBoxLayout()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, len(self.rows)-1)
        self.time = QLabel()
        bar.addWidget(self.slider)
        bar.addWidget(self.time)
        layout.addLayout(bar)
        self.readings = QTableWidget(len(self.keys), 2)
        self.readings.setHorizontalHeaderLabels(["Signal", "At selected time"])
        self.readings.setEditTriggers(QTableWidget.NoEditTriggers)
        self.readings.horizontalHeader().setStretchLastSection(True)
        for i, key in enumerate(self.keys):
            self.readings.setItem(i, 0, QTableWidgetItem(key))
        self.readings.resizeColumnToContents(0)
        layout.addWidget(self.readings)
        layout.addWidget(QLabel("Drag to inspect computed samples. A dash means no sample at this time."))
        self.slider.valueChanged.connect(self.refresh)
        self.signal.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.plot.index = self.slider.value()
        self.plot.key = self.signal.currentText()
        t, readings = self.rows[self.plot.index]
        self.time.setText(f"{t:.7g} s")
        for i, key in enumerate(self.keys):
            value = f"{readings[key]:.8g}" if key in readings else "—"
            self.readings.setItem(i, 1, QTableWidgetItem(value))
        self.plot.update()
