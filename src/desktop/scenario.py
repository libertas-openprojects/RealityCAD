"""Desktop authoring for model-bound simulations. The JSON is the saved document."""

import json
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QPointF, QIODevice, QSaveFile
from PySide6.QtGui import QColor, QPainter, QLinearGradient
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSlider,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS


def button(layout, text, slot):
    control = QPushButton(text)
    control.setAutoDefault(False)
    control.clicked.connect(slot)
    layout.addWidget(control)
    return control


def combo(layout, labels):
    field = QComboBox()
    field.addItems(labels)
    layout.addWidget(field)
    return field


class ScenarioEditor(QDialog):
    def __init__(self, owner):
        super().__init__(owner, objectName="scenario")
        self.setWindowTitle("Simulation scenario")
        self.resize(960, 680)
        self.digest = owner.digest
        self.saved = owner.motion.saved.get(self.digest)
        self.doc = owner.scenarios.get(
            self.digest, dict(version=1, model_sha256=self.digest)
        )
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        layout.addLayout(header)
        header.addWidget(QLabel("Simulation scenario", objectName="heading"))
        header.addStretch()
        button(header, "Parameters…", self.parameters)
        button(header, "Open JSON…", self.load)
        button(header, "Import readings…", self.import_readings)
        button(header, "Save as…", self.save)
        layout.addWidget(
            QLabel(
                "Static checks include all solids. Add studies below. Solver results require independent review."
            )
        )
        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        left = QVBoxLayout()
        columns.addLayout(left)
        self.part = combo(left, [p["id"] for p in owner.view.parts])
        self.part.setCurrentIndex(max(0, owner.view.selected))
        self.inputs = {}
        form = QFormLayout()
        left.addLayout(form)
        for key, label in (
            ("name", "Material"),
            ("source", "Data source"),
            ("density_kg_m3", "Density · kg/m³"),
            ("E_MPa", "Young’s modulus · MPa"),
            ("nu", "Poisson ratio"),
            ("allowable_MPa", "Stress limit · MPa"),
            ("conductivity_W_mK", "Conductivity · W/(m·K)"),
            ("expansion_per_K", "Expansion · 1/K"),
        ):
            field = self.inputs[key] = QLineEdit()
            form.addRow(label, field)
        button(left, "Assign material", self.assign)
        self.current = button(left, "Include current motion program", self.include)
        self.current.setEnabled(self.saved is not None)
        left.addSpacing(10)
        left.addWidget(QLabel("Add a study with editable example values"))
        self.kind = combo(
            left,
            [
                "Pressure and heat",
                "DC circuit",
                "Driven joint",
                "Magnetic loop",
                "Lid-driven flow",
                "Photon transmission",
                "Crack growth",
                "Recipe evidence",
                "Photon transport",
                "Failure paths",
                "Natural frequencies",
                "Electric potential",
                "Transient circuit",
                "Thermal network",
                "Vacuum network",
                "Pressure channel",
                "Fatigue",
                "Pump fault sweep",
                "Transient heat field",
                "Assembly interfaces",
                "Motor with feedback",
                "Bearing tolerance sweep",
                "Encoder fault scan",
                "Combined fault scan",
                "FMI slide",
                "Separable contact",
                "Axial tension",
                "Forced vibration",
                "Transient coil",
                "STEP flow channel",
                "Gas exposure",
                "Beam clearance",
                "Joint wear",
                "Aperture diffraction",
                "Flexible rotor",
                "Turbulent channel",
                "Sealed argon",
                "Open argon",
                "Argon reservoirs",
                "Saturable core",
                "Sectioned core",
                "Spatial core",
                "Calibration sweep",
                "Surface crack",
                "Edge crack",
                "Plate separation",
                "Breakable link",
                "Breakable bond",
                "Flexible impact",
                "PWM motor",
                "As-built fit",
                "Gas piston",
                "Magnet and core",
                "Air-core drive",
                "Shorted ring",
                "Eddy-current sleeve",
                "MOSFET bridge",
                "Electrothermal bridge",
                "Shared heat sink",
                "Spatial die bridge",
                "Nonlinear switching bridge",
                "3D electromagnetic",
                "Spatial hysteresis",
                "Hysteretic core",
                "Nonlinear core drive",
                "Double pulse",
                "Inductive turn-off",
            ],
        )
        button(left, "Insert study", self.insert)
        left.addStretch()
        right = QVBoxLayout()
        columns.addLayout(right, 1)
        right.addWidget(
            QLabel("Run inputs · Edit values here before running", objectName="heading")
        )
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName("Scenario document")
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        right.addWidget(self.editor)
        self.error = QLabel(objectName="shortcutError")
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.PlainText)
        layout.addWidget(self.error)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        footer.addWidget(
            QLabel(
                "Reference fit + scenario"
                if owner.compatible
                else "Generic STEP interference + scenario"
            )
        )
        footer.addStretch()
        button(footer, "Cancel", self.reject)
        button(footer, "Run scenario", self.accept).setObjectName("run")
        self.part.currentTextChanged.connect(self.fill)
        self.write(self.doc)
        self.fill()

    def write(self, data):
        self.editor.setPlainText(json.dumps(data, indent=2, allow_nan=False))
        self.error.clear()

    def read(self, text=None):
        data = json.loads(self.editor.toPlainText() if text is None else text)
        if (
            not isinstance(data, dict)
            or data.get("model_sha256") != self.digest
            or data.get("version") != 1
        ):
            raise ValueError(
                "Choose a version 1 scenario or program for this STEP file."
            )
        if "moves" in data:
            data = dict(version=1, model_sha256=self.digest, program=data)
        if not data.keys() - {"version", "model_sha256"}:
            data["static"] = True
        if "materials" in data and not isinstance(data["materials"], dict):
            raise ValueError("Material assignments must map solid IDs to properties.")
        json.dumps(data, allow_nan=False)
        return data

    def fill(self):
        try:
            values = self.read().get("materials", {}).get(self.part.currentText(), {})
            for key, field in self.inputs.items():
                field.setText(str(values.get(key, "")))
        except (ValueError, AttributeError) as exc:
            self.error.setText(str(exc))

    def assign(self):
        try:
            doc = self.read()
            mat = {
                k: f.text().strip() for k, f in self.inputs.items() if f.text().strip()
            }
            if not {"source", "name", "density_kg_m3"} <= mat.keys():
                raise ValueError("Enter material, data source, and density.")
            for key in mat.keys() - {"source", "name"}:
                mat[key] = float(mat[key])
            previous = doc.setdefault("materials", {}).get(self.part.currentText(), {})
            if "mass_inputs" in previous:
                mat["mass_inputs"] = previous["mass_inputs"]
            doc["materials"][self.part.currentText()] = mat
            self.write(doc)
        except (TypeError, ValueError) as exc:
            self.error.setText(str(exc))

    def include(self):
        self.add("program", self.saved.encode())

    def add(self, name, spec):
        try:
            doc = self.read()
            if name in doc:
                raise ValueError(f"{name} already present. Edit the existing section.")
            doc[name] = spec
            self.write(doc)
            self.editor.verticalScrollBar().setValue(
                self.editor.verticalScrollBar().maximum()
            )
        except ValueError as exc:
            self.error.setText(str(exc))

    def insert(self):
        part = self.part.currentText()
        other = next(
            (
                self.part.itemText(i)
                for i in range(self.part.count())
                if self.part.itemText(i) != part
            ),
            "",
        )
        edge = [other, part, "electrical"]
        inventory = dict(
            source="Synthetic example only",
            physical={"feed": edge},
            agent={"feed": edge},
            simulation={"feed": edge},
        )
        kind = self.kind.currentText()
        if kind in ("3D electromagnetic", "Spatial hysteresis"):
            filename = (
                "maxwell.json" if kind == "3D electromagnetic" else "cell-loops.json"
            )
            path = Path(__file__).resolve().parents[2] / "docs/examples" / filename
            try:
                study = json.loads(path.read_text())["electromagnetic"]
                study["part"] = part
                self.add("electromagnetic", study)
            except (OSError, ValueError, KeyError) as exc:
                self.error.setText(str(exc))
            return
        if kind == "Aperture diffraction":
            return self.add(
                "diffraction",
                dict(
                    source="synthetic",
                    wavelength_nm=500,
                    diameter_mm=0.2,
                    distance_mm=50,
                    window_mm=2,
                    samples=128,
                    detector_radius_mm=0.1,
                ),
            )
        if kind == "Gas piston":
            return self.add(
                "mechanism",
                dict(
                    steps=6,
                    dt_s=0.0001,
                    gravity_m_s2=[0, 0, 0],
                    friction=0,
                    joints=[dict(part=part, kind="slide", axis="Y")],
                    piston=dict(
                        joint=part,
                        area_m2=1e-6,
                        initial_m3=1e-9,
                        initial_Pa=1000,
                        outside_Pa=0,
                        pump_m3_s=1e-6,
                        source="synthetic",
                    ),
                ),
            )
        if kind == "As-built fit":
            if not other:
                return self.error.setText("Select two parts for the clearance check.")
            return self.add(
                "fit",
                dict(
                    source="synthetic",
                    adjustments={part: dict(offset_mm=[0.5, 0, 0])},
                    clearances=[dict(parts=[part, other], minimum_mm=0.6)],
                ),
            )
        if kind == "Flexible impact":
            spec = dict(
                part=part,
                cells=[2, 2, 2],
                fixed="X-",
                gravity_m_s2=[0, 0, 0],
                source="synthetic",
                steps=250,
                dt_s=1e-6,
            )
            if other:
                spec["striker"] = dict(part=other, velocity_m_s=[-10, 0, 0])
            else:
                spec["gravity_m_s2"] = [0, 0, -10]
            return self.add("flex", spec)
        if kind == "Breakable bond":
            if not other:
                return self.error.setText("Select a model with two parts for the bond.")
            return self.add(
                "mechanism",
                dict(
                    dt_s=0.0001,
                    steps=10,
                    gravity_m_s2=[0, 0, 0],
                    friction=0,
                    joints=[dict(part=part, kind="slide", axis="X", effort=-0.01)],
                    bonds=[
                        dict(parts=[part, other], break_N=0.001, source="synthetic")
                    ],
                ),
            )
        if kind == "Breakable link":
            if not other:
                return self.error.setText("Select a model with two parts for the link.")
            return self.add(
                "mechanism",
                dict(
                    dt_s=0.00001,
                    steps=40,
                    gravity_m_s2=[0, 0, 0],
                    friction=0,
                    joints=[
                        dict(part=part, kind="slide", axis="X", effort=-0.01),
                        dict(part=other, kind="slide", axis="X"),
                    ],
                    links=[
                        dict(
                            parts=[part, other],
                            rest_mm=4,
                            stiffness_N_m=10,
                            break_N=0.0002,
                            source="synthetic",
                        )
                    ],
                ),
            )
        if kind == "Flexible rotor":
            return self.add(
                "rotor",
                dict(
                    part=part,
                    source="synthetic",
                    segments=4,
                    speed_rad_s=100,
                    unbalance=dict(station=2, kg_m=0.001, phase_rad=0),
                    disks=[dict(station=2, mass_kg=1, Id_kg_m2=0.01, Ip_kg_m2=0.02)],
                    journal=dict(
                        length_mm=30,
                        clearance_um=100,
                        eccentricity_um=40,
                        angle_rad=0.5,
                        viscosity_Pa_s=0.01,
                        density_kg_m3=860,
                        nz=8,
                        ntheta=32,
                    ),
                ),
            )
        if kind == "Turbulent channel":
            return self.add(
                "flow",
                dict(
                    part=part,
                    cells=[6, 6, 6],
                    dt_s=1e-6,
                    steps=4,
                    viscosity_m2_s=1e-6,
                    pressure_drop_Pa=100,
                    density_kg_m3=1000,
                    turbulence=dict(
                        k_m2_s2=0.01, epsilon_m2_s3=0.1, source="synthetic"
                    ),
                ),
            )
        if kind in ("Sealed argon", "Open argon", "Argon reservoirs"):
            gas = dict(
                part=part,
                cells=[2, 2, 2],
                dt_s=1e-7,
                steps=4,
                density_per_m3=1e18,
                molecules_per_parcel=1e7,
                drift_m_s=[10, 0, 0],
                temperature_K=300,
                wall_K=300,
                source="synthetic",
            )
            if kind == "Open argon":
                gas["reservoir"] = dict(
                    face="X+",
                    density_per_m3=0,
                    temperature_K=300,
                    drift_m_s=[0, 0, 0],
                    source="synthetic",
                )
            elif kind == "Argon reservoirs":
                gas["reservoirs"] = [
                    dict(
                        face=face,
                        density_per_m3=1e18,
                        temperature_K=temp,
                        drift_m_s=[10, 0, 0],
                        source="synthetic",
                    )
                    for face, temp in [("X-", 300), ("X+", 350)]
                ]
            return self.add("rarefied", gas)
        if kind == "Spatial core":
            core = dict(
                part=part,
                cells=[2, 2, 2],
                source="synthetic",
                max_T=0.001,
                bh=[[0, 0], [100, 0.02], [10000, 0.04], [100000, 0.16]],
            )
            return self.add(
                "magnetic",
                dict(
                    center_mm=[0, 0, -2],
                    diameter_mm=6,
                    current_A=100,
                    probes_mm=[[0, 0, 2]],
                    core=core,
                ),
            )
        if kind in ("Saturable core", "Sectioned core"):
            core = dict(
                nodes=[2, 0],
                turns=100,
                area_m2=0.0001,
                path_m=0.1,
                bh=[[0, 0], [100, 0.1], [2000, 0.29]],
                source="synthetic",
            )
            if kind == "Sectioned core":
                wide = dict(
                    area_m2=0.0001,
                    path_m=0.05,
                    bh=[[0, 0], [100, 0.1], [2000, 2]],
                    source="synthetic",
                )
                narrow = dict(wide, area_m2=0.00005, bh=core["bh"], max_T=0.15)
                core = dict(nodes=[2, 0], turns=100, sections=[wide, narrow])
            return self.add(
                "transient",
                dict(
                    voltage_V=1,
                    resistors=[[1, 2, 1]],
                    waveform=[[0, 0], [0.0001, 1]],
                    steps=50,
                    dt_s=0.0001,
                    cores=[core],
                ),
            )
        if kind == "Plate separation":
            return self.add(
                "fracture",
                dict(
                    part=part,
                    width_axis="Y",
                    half_crack_mm=0.1,
                    C=1e-10,
                    m=3,
                    critical_MPa_sqrt_mm=1,
                    loads=[[0, 10, 100]],
                    source="synthetic",
                    separation=dict(
                        normal="X", fraction=0.5, source="synthetic failure plane"
                    ),
                ),
            )
        if kind in ("Surface crack", "Edge crack"):
            shape = (
                dict(geometry="edge", length_mm=0.1)
                if kind == "Edge crack"
                else dict(
                    geometry="surface",
                    thickness_axis="Z",
                    depth_mm=0.1,
                    half_crack_mm=0.2,
                )
            )
            return self.add(
                "fracture",
                dict(
                    part=part,
                    width_axis="X",
                    C=1e-10,
                    m=3,
                    critical_MPa_sqrt_mm=1000,
                    loads=[[0, 10, 100]],
                    source="synthetic",
                    **shape,
                ),
            )
        if kind in (
            "Calibration sweep",
            "Forced vibration",
            "Transient coil",
            "Gas exposure",
            "Magnet and core",
            "Hysteretic core",
            "Double pulse",
            "Inductive turn-off",
        ):
            try:
                doc = self.read()
                filename, keys = {
                    "Calibration sweep": ("calibration", ("transient", "campaign")),
                    "Forced vibration": ("vibration", ("clock", "part", "fatigue")),
                    "Transient coil": (
                        "coil",
                        ("clock", "transient", "magnetic", "mechanism"),
                    ),
                    "Double pulse": ("double-pulse", ("transient",)),
                    "Inductive turn-off": ("turn-off", ("transient",)),
                    "Hysteretic core": ("hysteresis", ("transient",)),
                    "Magnet and core": (
                        "magnet-slide",
                        ("clock", "magnetic", "mechanism"),
                    ),
                    "Gas exposure": ("gas-exposure", ("vacuum",)),
                }[kind]
                if doc.keys() & set(keys) or "mechanism" in keys and "program" in doc:
                    raise ValueError(
                        "This preset overlaps existing studies. Edit or remove them first."
                    )
                path = (
                    Path(__file__).resolve().parents[2]
                    / "docs/examples"
                    / (filename + ".json")
                )
                template = json.loads(path.read_text())
                for key in keys:
                    doc[key] = template[key]
                if kind == "Forced vibration":
                    doc["part"]["part"] = doc["fatigue"]["part"] = part
                elif kind in ("Transient coil", "Magnet and core"):
                    if kind == "Magnet and core":
                        if not other:
                            raise ValueError(
                                "Select a model with a separate fixed core."
                            )
                        doc["magnetic"]["core"]["part"] = other
                    doc["mechanism"]["joints"][0]["part"] = doc["magnetic"]["target"][
                        "part"
                    ] = part
                elif kind == "Gas exposure":
                    nodes = doc["vacuum"]["nodes"]
                    nodes[part] = nodes.pop("solid_1")
                self.write(doc)
                self.error.setText(
                    "Replace the synthetic core parameters, source waveform and flux tolerance."
                    if kind == "Hysteretic core"
                    else "Replace synthetic switching data and set device limits before assessing a part."
                    if kind in ("Double pulse", "Inductive turn-off")
                    else "Replace synthetic inputs. Assign material properties for mechanical studies."
                )
            except (OSError, ValueError, KeyError) as exc:
                self.error.setText(str(exc))
            return
        if kind == "STEP flow channel":
            self.add(
                "flow",
                dict(
                    part=part,
                    mesh_mm=0.5,
                    steps=3,
                    dt_s=1e-5,
                    viscosity_m2_s=1e-6,
                    pressure_drop_Pa=1,
                    density_kg_m3=1000,
                ),
            )
            return
        if kind == "Beam clearance":
            self.add(
                "beam",
                dict(
                    start_mm=[2, -2, 0],
                    end_mm=[2, 2, 0],
                    radius_mm=0.1,
                    source="Synthetic beam",
                ),
            )
            return
        if kind == "Joint wear":
            self.add(
                "wear",
                dict(
                    part=part,
                    source="Synthetic wear data",
                    curve_m_um=[[0, 0], [0.001, 10]],
                    limit_um=1,
                ),
            )
            return
        if kind == "Separable contact":
            if not other:
                self.error.setText("Contact needs two solids.")
                return
            self.add(
                "part",
                dict(
                    part=part,
                    mesh_mm=1,
                    fixed="X-",
                    loaded="X+",
                    contact=dict(
                        other=other,
                        closure_mm=0.004,
                        penalty_MPa_mm=100000,
                        max_reaction_N=3,
                        source="Synthetic compression test",
                    ),
                ),
            )
            return
        if kind == "Axial tension":
            self.add(
                "part", dict(part=part, mesh_mm=1, fixed="X-", loaded="X+", tension_N=4)
            )
            return
        if kind == "FMI slide":
            try:
                doc = self.read()
                if doc.keys() & {"clock", "mechanism", "program", "fmi"}:
                    raise ValueError(
                        "This preset needs an empty clock, motion and FMI setup."
                    )
                path = (
                    Path(__file__).resolve().parents[2] / "docs/examples/fmi-slide.json"
                )
                template = json.loads(path.read_text())
                for key in ("clock", "mechanism", "fmi"):
                    doc[key] = template[key]
                doc["mechanism"]["joints"][0]["part"] = part
                doc["mechanism"]["signals"]["routes"] = {
                    part + ".effort": "fmi.Spring.force"
                }
                self.write(doc)
                self.error.setText(
                    "Assign density. The bundled thermal and spring models are synthetic."
                )
            except (OSError, ValueError, KeyError) as exc:
                self.error.setText(str(exc))
            return
        if kind in (
            "Nonlinear core drive",
            "MOSFET bridge",
            "Electrothermal bridge",
            "Shared heat sink",
            "Spatial die bridge",
            "Nonlinear switching bridge",
            "Shorted ring",
            "Eddy-current sleeve",
            "Air-core drive",
            "PWM motor",
            "Assembly interfaces",
            "Motor with feedback",
            "Bearing tolerance sweep",
            "Encoder fault scan",
            "Combined fault scan",
        ):
            if not other:
                self.error.setText("Choose a model with at least two solids.")
                return
            if self.kind.currentText() == "Assembly interfaces":
                self.add("interfaces", inventory)
                return
            try:
                doc = self.read()
                if doc.keys() & {
                    "interfaces",
                    "circuit",
                    "mechanism",
                    "program",
                    "magnetic",
                }:
                    raise ValueError(
                        "This template needs an empty circuit, motion and interface setup."
                    )
                encoder = kind in (
                    "Encoder fault scan",
                    "Combined fault scan",
                    "PWM motor",
                )
                spatial = kind in (
                    "Air-core drive",
                    "Shorted ring",
                    "Eddy-current sleeve",
                    "MOSFET bridge",
                    "Electrothermal bridge",
                    "Shared heat sink",
                    "Spatial die bridge",
                    "Nonlinear switching bridge",
                    "Nonlinear core drive",
                )
                if encoder or spatial or kind == "Bearing tolerance sweep":
                    if (
                        kind
                        in (
                            "Shorted ring",
                            "Eddy-current sleeve",
                            "MOSFET bridge",
                            "Electrothermal bridge",
                        )
                        and "heat" in doc
                    ):
                        raise ValueError("This preset needs an empty heat study.")
                    if doc.keys() & {"clock", "campaign"}:
                        raise ValueError(
                            "This preset needs an empty clock and campaign."
                        )
                    filename = {
                        "Nonlinear core drive": "core-drive.json",
                        "MOSFET bridge": "bridge.json",
                        "Electrothermal bridge": "electrothermal-bridge.json",
                        "Shared heat sink": "shared-sink.json",
                        "Spatial die bridge": "die-bridge.json",
                        "Nonlinear switching bridge": "nonlinear-bridge.json",
                        "Shorted ring": "shorted-ring.json",
                        "Eddy-current sleeve": "eddy-sleeve.json",
                        "Air-core drive": "field-drive.json",
                        "PWM motor": "pwm.json",
                        "Encoder fault scan": "encoder.json",
                        "Combined fault scan": "combined-faults.json",
                    }
                    path = (
                        Path(__file__).resolve().parents[2]
                        / "docs/examples"
                        / filename.get(kind, "bearing.json")
                    )
                    template = json.loads(path.read_text())
                    for key in (
                        "mechanism",
                        "clock",
                        "campaign",
                        "circuit",
                        "magnetic",
                    ):
                        if key in template:
                            doc[key] = template[key]
                    if spatial:
                        doc["magnetic"]["target"]["part"] = part
                        if kind == "Spatial die bridge":
                            doc["mechanism"]["inductive"]["bridge"]["junctions"]["die"][
                                "part"
                            ] = other
                        if "core" in doc["magnetic"]:
                            doc["magnetic"]["core"]["part"] = other
                        if "heat" in template:
                            doc["heat"] = template["heat"]
                            nodes = doc["heat"]["nodes"]
                            nodes[other] = nodes.pop("solid_2")
                    if encoder:
                        for target in doc["mechanism"].get("targets", []):
                            target["part"] = part
                        for block in doc["mechanism"]["signals"]["blocks"].values():
                            if block["input"] == "solid_1.position":
                                block["input"] = part + ".position"
                    doc["mechanism"]["joints"][0]["part"] = part
                    doc["interfaces"] = inventory
                    self.write(doc)
                    if kind == "Nonlinear core drive":
                        self.error.setText(
                            "Assign density. Check the fixed core, B–H data, air inductance and coil geometry."
                        )
                        return
                    if kind == "Spatial die bridge":
                        self.error.setText(
                            f"Using {other} as the die shape for each transistor. Check die geometry, source axis and cooling data."
                        )
                        return
                    if kind == "Nonlinear switching bridge":
                        self.error.setText(
                            "Replace synthetic MOSFET, recovery and breakdown data. Verify the feedback ramp and replay tolerance."
                        )
                        return
                    if kind == "Shared heat sink":
                        self.error.setText(
                            "Assign density. Check junction-to-sink and sink-to-ambient resistances, heat capacities, links and drive data."
                        )
                        return
                    if kind == "Electrothermal bridge":
                        self.error.setText(
                            "Assign density. Check driver resistance, effective gate capacitance, junction data, wiring and heat destination."
                        )
                        return
                    if kind == "MOSFET bridge":
                        self.error.setText(
                            "Assign density. Check device parameters, switching times, coil geometry and heat node."
                        )
                        return
                    if spatial:
                        self.error.setText(
                            "Assign density. Check sleeve dimensions, resistivity, winding axis, grid and heat node."
                            if kind == "Eddy-current sleeve"
                            else "Assign density. Check the ring path, coupling, heat node and winding."
                            if kind == "Shorted ring"
                            else "Assign density. Check coil location, magnet polarization, joint axis and supply."
                        )
                        return
                    self.error.setText(
                        "Assign density and check the wiring, controller and travel limits."
                        if encoder
                        else "Assign density and replace the synthetic dimensions, drag curve and heat inputs."
                    )
                    return
                doc.update(
                    interfaces=inventory,
                    circuit=dict(
                        voltage_V=4, supply_class="SELV", resistors=[[1, 0, 4]]
                    ),
                    mechanism=dict(
                        steps=12,
                        dt_s=0.0001,
                        gravity_m_s2=[0, 0, 0],
                        friction=0.3,
                        motor_interface="feed",
                        refine=True,
                        joints=[dict(part=part, kind="slide", axis="Y", per_amp=0.2)],
                    ),
                )
                self.write(doc)
                self.error.setText(
                    "Check the supply and driven part IDs, assign density and replace example values."
                )
            except (ValueError, OSError, KeyError) as exc:
                self.error.setText(str(exc))
            return
        choices = [
            (
                "part",
                dict(
                    part=part,
                    mesh_mm=2,
                    fixed="X-",
                    loaded="X+",
                    pressure_MPa=1,
                    temperatures_C=[20, 40],
                ),
            ),
            ("circuit", dict(voltage_V=4, resistors=[[1, 0, 4]])),
            (
                "mechanism",
                dict(
                    dt_s=0.001,
                    steps=50,
                    gravity_m_s2=[0, 0, 0],
                    friction=0.3,
                    joints=[dict(part=part, kind="slide", axis="X", effort=0.001)],
                ),
            ),
            (
                "magnetic",
                dict(
                    center_mm=[0, 0, 0],
                    diameter_mm=10,
                    current_A=1,
                    probes_mm=[[0, 0, -2], [0, 0, 0], [0, 0, 2]],
                ),
            ),
            (
                "flow",
                dict(
                    part=part,
                    cells=[8, 8, 8],
                    dt_s=0.001,
                    steps=10,
                    viscosity_m2_s=1e-6,
                    lid_m_s=0.001,
                ),
            ),
            ("transmission", dict(part=part, axis="X", energy_keV=50, compound="Al")),
            (
                "transport",
                dict(
                    part=part,
                    axis="X",
                    nist="G4_Al",
                    energy_keV=20,
                    events=1000,
                    seed=123,
                    cut_mm=0.01,
                ),
            ),
            (
                "fracture",
                dict(
                    part=part,
                    width_axis="Y",
                    half_crack_mm=0.1,
                    C=1e-10,
                    m=3,
                    critical_MPa_sqrt_mm=1000,
                    loads=[[0, 10, 100]],
                    source="",
                ),
            ),
            (
                "recipe",
                dict(
                    id="",
                    conditions={"setting": 1},
                    metric="",
                    unit="",
                    bounds=[0, 1],
                    samples=[
                        dict(
                            conditions={"setting": 1}, value=0, uncertainty=0, source=""
                        )
                    ],
                    substances=[],
                    processes=[],
                ),
            ),
            (
                "dependencies",
                dict(
                    links=[
                        dict(
                            id="link",
                            source=part,
                            target=other,
                            domain="mechanical",
                            effect="lost travel",
                        )
                    ],
                    top_events={other: "transfer blocked"},
                ),
            ),
            ("part", dict(part=part, mesh_mm=1, fixed="X-", loaded="X+", modes=4)),
            (
                "part",
                dict(part=part, mesh_mm=1, fixed="X-", loaded="X+", potential_V=4),
            ),
            (
                "transient",
                dict(
                    dt_s=0.001,
                    steps=10,
                    voltage_V=4,
                    resistors=[[1, 2, 1000]],
                    capacitors=[[2, 0, 0.000001]],
                    waveform=[[0, 0], [0.001, 4]],
                ),
            ),
            (
                "heat",
                dict(
                    dt_s=0.001,
                    steps=10,
                    source="Synthetic example",
                    ambient_C=20,
                    links=[],
                    nodes={
                        part: dict(
                            initial_C=20, capacity_J_K=0.1, loss_W_K=0.1, watts=1
                        )
                    },
                ),
            ),
            (
                "vacuum",
                dict(
                    dt_s=0.001,
                    steps=10,
                    source="Synthetic example",
                    links=[],
                    nodes={
                        part: dict(
                            initial_Pa=100,
                            pump_m3_s=8e-7,
                            pump_off_step=10,
                            max_final_Pa=60,
                        )
                    },
                ),
            ),
            (
                "flow",
                dict(
                    part=part,
                    cells=[8, 8, 8],
                    dt_s=0.0001,
                    steps=10,
                    viscosity_m2_s=1e-6,
                    pressure_drop_Pa=1,
                    density_kg_m3=1000,
                ),
            ),
            (
                "fatigue",
                dict(
                    part=part,
                    slope=3,
                    intercept=6,
                    damage_limit=1,
                    source="Synthetic example",
                    blocks=[[10, 500], [10, 600]],
                ),
            ),
            (
                "campaign",
                dict(
                    source="Synthetic example",
                    axes=[
                        dict(
                            path=["vacuum", "nodes", part, "pump_off_step"],
                            values=[0, 5, 10],
                        )
                    ],
                    observe=["vacuum", "history", 10, part],
                ),
            ),
            (
                "part",
                dict(
                    part=part,
                    mesh_mm=1,
                    fixed="X-",
                    loaded="X+",
                    transient_heat=dict(
                        steps=4,
                        dt_s=0.01,
                        initial_C=20,
                        specific_heat_J_kgK=1000,
                        watts=0.8,
                        ambient_C=10,
                        film_W_m2K=100,
                    ),
                ),
            ),
        ]
        self.add(*choices[self.kind.currentIndex()])

    def parameters(self):
        from .parameters import Parameters

        try:
            dialog = Parameters(self, self.read())
            if dialog.exec():
                self.write(dialog.doc)
                self.fill()
        except ValueError as exc:
            self.error.setText(str(exc))

    def import_readings(self):
        from src.sim.readings import embed

        try:
            doc = self.read()
            campaign = doc.get("campaign")
            if not isinstance(campaign, dict) or "transient" not in doc:
                raise ValueError(
                    "Add a transient circuit and campaign or insert Calibration sweep first."
                )
            if campaign.keys() & {"measurement", "holdout"}:
                raise ValueError(
                    "Remove the single measurement and holdout before importing readings."
                )
            path, _ = QFileDialog.getOpenFileName(
                self, "Replace calibration readings", "", "CSV (*.csv)"
            )
            if path:
                campaign["calibration"] = embed(Path(path))
                self.write(doc)
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))

    def load(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load scenario or program", "", "JSON (*.json)"
        )
        if path:
            try:
                self.write(self.read(Path(path).read_text()))
                self.fill()
            except (ValueError, OSError) as exc:
                self.error.setText(str(exc))

    def save(self):
        try:
            data = json.dumps(self.read(), indent=2).encode()
            path, _ = QFileDialog.getSaveFileName(
                self, "Save scenario", "scenario.json", "JSON (*.json)"
            )
            if path:
                file = QSaveFile(path)
                if (
                    not file.open(QIODevice.WriteOnly)
                    or file.write(data) != len(data)
                    or not file.commit()
                ):
                    raise OSError(file.errorString())
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))

    def accept(self):
        try:
            self.doc = self.read()
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        super().accept()


class FieldView(QWidget):
    """Sample points only. No interpolation between solver nodes or cell centers."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 300)
        self.angles = np.array([-0.55, 0.4])
        self.field = None
        self.scale = 1

    def mousePressEvent(self, e):
        self.anchor = e.position()

    def mouseMoveEvent(self, e):
        delta = e.position() - self.anchor
        self.anchor = e.position()
        self.angles += np.array([delta.x(), delta.y()]) * 0.01
        self.update()

    def paintEvent(self, event):
        if self.field is None:
            return
        points, values, shift = self.field
        if shift is not None:
            points = points + shift * self.scale
        a, b = self.angles
        x = np.array([np.cos(a), np.sin(a), 0])
        z = np.array([np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), np.sin(b)])
        xyz = points @ np.array([x, np.cross(x, z), z]).T
        xyz -= (xyz.min(0) + xyz.max(0)) / 2
        w, h = self.width(), self.height() - 50
        xyz *= 0.85 * min(
            np.array([w, h]) / np.maximum(np.ptp(xyz[:, :2], axis=0), 1e-12)
        )
        low, high = float(values.min()), float(values.max())
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(COLORS["base"]))
        p.setPen(Qt.NoPen)
        grad = QLinearGradient(80, 0, w - 80, 0)
        palette = [QColor.fromHsv(220 - i, 195, 255) for i in range(221)]
        for i, color in enumerate(palette):
            grad.setColorAt(i / 220, color)
        for i in np.argsort(xyz[:, 2]):
            t = (values[i] - low) / (high - low) if high > low else 0
            p.setBrush(palette[round(220 * t)])
            p.drawEllipse(QPointF(xyz[i, 0] + w / 2, xyz[i, 1] + h / 2), 3, 3)
        p.fillRect(80, h + 6, w - 160, 10, grad)
        p.setPen(QColor(COLORS["text"]))
        p.drawText(80, h + 36, f"{low:.5g}")
        p.drawText(w - 150, h + 36, f"{high:.5g}")
        p.end()


def cell_centers(data, counts):
    axes = [
        a + (np.arange(n) + 0.5) * (b - a) / n
        for a, b, n in zip(data["min_mm"], data["max_mm"], counts)
    ]
    return np.array(np.meshgrid(*axes, indexing="ij")).reshape(3, -1, order="F").T


def fields(record):
    spec = record["scenario"]["request"]
    studies = record["scenario"]["studies"]
    if "electromagnetic" in studies:
        em = studies["electromagnetic"]
        xyz = np.asarray(em["centers_mm"])
        yield (
            "Eddy current density · A/m² RMS",
            (xyz, np.array(em["current_rms_A_m2"]), None),
        )
        yield (
            "Eddy heating · W/m³",
            (xyz, np.array(em["eddy_W"]) / em["volume_m3"], None),
        )
        for key, title in (
            ("E_V_m", "Electric field · V/m"),
            ("B_T", "Magnetic flux density · T"),
            ("H_A_m", "Magnetic field · A/m"),
            ("J_A_m2", "Current density · A/m²"),
        ):
            phasor = em[key]
            yield (
                title + " · phasor norm",
                (
                    xyz,
                    np.linalg.norm(
                        np.array(phasor["real"]) + 1j * np.array(phasor["imag"]), axis=1
                    ),
                    None,
                ),
            )
        if "hysteresis" in em:
            yield (
                "Hysteresis heating · W/m³",
                (xyz, np.array(em["hysteresis"]["loss_W"]) / em["volume_m3"], None),
            )
        if "heat" in em:
            yield (
                "Conductor temperature · °C",
                (
                    np.array(em["heat"]["xyz_mm"]),
                    np.array(em["heat"]["temperature_C"]),
                    None,
                ),
            )
    if "die_mesh" in studies.get("mechanism", {}):
        motion = studies["mechanism"]
        xyz = np.array(motion["die_mesh"]["xyz_mm"])
        for name, values in motion["history"][-1]["electrical"][
            "die_temperature_C"
        ].items():
            yield f"Die {name} temperature · °C", (xyz, np.asarray(values), None)
    if "flex" in studies:
        data = studies["flex"]
        shift = np.array(data["history"][-1]["displacement_mm"])
        yield (
            "Flexible displacement · mm",
            (np.array(data["xyz_mm"]), np.linalg.norm(shift, axis=1), shift),
        )
    if "part" in studies:
        data = studies["part"]
        xyz = np.array(data["xyz_mm"])
        for i, mode in enumerate(data.get("modes", []), 1):
            shape = np.array(mode["relative_shape"])
            yield (
                f"Mode {i} · {mode['frequency_Hz']:.6g} Hz · relative",
                (xyz, np.linalg.norm(shape, axis=1), shape),
            )
        if "potential_V" in data:
            yield "Potential · V", (xyz, np.array(data["potential_V"]), None)
            yield (
                "Peak electric field · V/mm",
                (
                    np.array(data["element_center_mm"]),
                    np.array(data["element_field_peak_V_mm"]),
                    None,
                ),
            )
        if "temperature_C" in data:
            yield "Nodal temperature · °C", (xyz, np.array(data["temperature_C"]), None)
        if "displacement_mm" in data:
            shift = np.array(data["displacement_mm"])
            yield "Nodal displacement · mm", (xyz, np.linalg.norm(shift, axis=1), shift)
            yield (
                "Element peak stress · MPa",
                (
                    np.array(data["element_center_mm"]),
                    np.array(data["element_peak_MPa"]),
                    None,
                ),
            )
    if "flow" in studies:
        f = studies["flow"]
        if "centers_mm" in f:
            points = np.array(f["centers_mm"])
        else:
            points = cell_centers(f, spec["flow"]["cells"])
        if "k_m2_s2" in f:
            yield (
                "Turbulent kinetic energy · m²/s²",
                (points, np.array(f["k_m2_s2"]), None),
            )
        yield (
            "Flow speed · m/s",
            (points, np.linalg.norm(f["velocity_m_s"], axis=1), None),
        )
        yield (
            "Kinematic pressure · m²/s²",
            (points, np.array(f["pressure_m2_s2"]), None),
        )
    if "rarefied" in studies:
        gas = studies["rarefied"]
        points = cell_centers(gas, gas["cells"])
        yield (
            "Argon number density · m⁻³",
            (points, np.array(gas["history"][-1]["number_density_m3"]), None),
        )
    if "diffraction" in studies:
        light = studies["diffraction"]
        x, y = np.meshgrid(light["axis_mm"], light["axis_mm"])
        points = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
        yield (
            "Diffraction · relative intensity",
            (points, np.array(light["relative_intensity"]).ravel(), None),
        )
    escapes = studies.get("transport", {}).get("escaped", [])
    if escapes:
        yield (
            "World exits · keV",
            (
                np.array([e["xyz_mm"] for e in escapes]),
                np.array([e["energy_keV"] for e in escapes]),
                None,
            ),
        )
    if "magnetic" in studies:
        rows = studies.get("mechanism", {}).get("history", [])
        if rows and "coupled_field" in rows[0]:
            field = rows[0]["coupled_field"]
            if "core_B_T" in field:
                yield (
                    "Coupled core · T",
                    (
                        np.array(studies["magnetic"]["core_xyz_mm"]),
                        np.linalg.norm(field["core_B_T"], axis=1),
                        None,
                    ),
                )
            yield (
                "Coupled probes · T",
                (
                    np.array(spec["magnetic"]["probes_mm"]),
                    np.linalg.norm(field["B_T"], axis=1),
                    None,
                ),
            )
        reference = " (reference)" if studies["magnetic"].get("reference_only") else ""
        if "core_xyz_mm" in studies["magnetic"]:
            source = studies["magnetic"]
            yield (
                "Core flux density · T" + reference,
                (
                    np.array(source["core_xyz_mm"]),
                    np.linalg.norm(source["core_B_T"], axis=1),
                    None,
                ),
            )
        yield (
            "Flux density · T" + reference,
            (
                np.array(spec["magnetic"]["probes_mm"], dtype=float),
                np.linalg.norm(studies["magnetic"]["B_T"], axis=1),
                None,
            ),
        )


def highlights(record):
    """Show scalar readings and actionable events before long arrays."""
    studies = record["scenario"]["studies"]
    if "electromagnetic" in studies:
        em = studies["electromagnetic"]
        yield f"3D electromagnetic · {len(em['volume_m3'])} cells · eddy loss {em['eddy_total_W']:.6g} W · total {em['total_W']:.6g} W"
        if "hysteresis" in em:
            yield f"Local hysteresis · {em['hysteresis']['total_W']:.6g} W · maximum loop gap {max(em['hysteresis']['closure_T']):.5g} T"
        if "heat" in em:
            yield f"Peak conductor temperature · {em['heat']['peak_C']:.6g} °C"
    device = studies.get("transient", {}).get("device")
    if device:
        yield f"Peak drain voltage · {device['peak_vds_V']:.6g} V · peak supply current {device['peak_supply_A']:.6g} A"
        yield f"Positive gate charge · {device['positive_gate_charge_C'] * 1e9:.6g} nC · reverse branch energy {device['reverse_branch_J']:.6g} J"
        if "reverse_charge_C" in device:
            yield f"Second pulse · peak reverse current {device['peak_recovery_A']:.6g} A · reverse charge {device['reverse_charge_C'] * 1e9:.6g} nC"
    for key, loop in studies.get("transient", {}).get("hysteresis", {}).items():
        yield f"{key} path work · {loop['path_work_J']:.6g} J · peak flux mismatch {loop['peak_flux_residual_Wb']:.5g} Wb"
    if "flex" in studies:
        flex = studies["flex"]
        yield f"Peak flexible displacement · {flex['max_displacement_mm']:.6g} mm at {flex['peak_time_s']:.6g} s"
    if "rotor" in studies:
        rotor = studies["rotor"]
        yield f"Peak orbit · {rotor['peak_orbit_um']:.6g} µm · minimum film bound {rotor['minimum_film_bound_um']:.6g} µm"
    if "rarefied" in studies:
        yield f"Argon · {studies['rarefied']['initial_parcels']} initial parcels"
    if "captured_fraction" in studies.get("diffraction", {}):
        yield f"Detector capture · {studies['diffraction']['captured_fraction']:.3%}"
    if "fit" in studies:
        for pair in studies["fit"]["pairs"]:
            yield f"{' ↔ '.join(pair['parts'])} · gap {pair['gap_mm']:.6g} mm · overlap {pair['overlap_mm3']:.6g} mm³"
    if "modes" in studies:
        modes = studies["modes"]
        yield f"Operating modes · {len(modes['visited'])} observed · {modes['unobserved_combinations']} unseen"
        for change in modes["transitions"]:
            yield f"  {change['time_s']:g} s · mode {change['origin']} → {change['destination']}"
    if "calibration" in studies.get("campaign", {}):
        fit = studies["campaign"]["calibration"]
        yield f"Best cases · {fit['best_cases']} · normalized fit RMS {fit['normalized_rms']:.6g}"
    if "fmi" in studies:
        yield f"FMI exchange converged in {studies['fmi']['iterations']} passes"
    if "interfaces" in studies:
        inventory = studies["interfaces"]
        yield f"Interfaces · {len(inventory['matched'])} matched · {len(inventory['observed'])} STEP contacts"
    refined = record["scenario"].get("refinement", {})
    if refined.get("samples"):
        end = refined["samples"][-1]
        low, high = end["position"]
        yield (
            f"Final position on two time grids · {low:.6g} to {high:.6g} {refined['position_unit']} "
            "· numerical spread only"
        )
    for part, item in studies.get("materials", {}).items():
        yield f"{part} · {item['name']} · {item['mass_kg']:.6g} kg"
        if "mass_range_kg" in item:
            low, high = item["mass_range_kg"]
            yield f"  Supplied input range · {low:.6g} to {high:.6g} kg"
    for name in ("program", "mechanism"):
        if name in studies:
            motion = studies[name]
            counts = motion["counts"]
            yield (
                f"Motion · {counts['frames']} poses · {counts['collisions']} overlaps · "
                f"{counts['uncertain_intervals']} unresolved intervals"
            )
            trace = motion.get("switching_history")
            if trace and "AH_junction_C" in trace[0]:
                temperature, device, time = max(
                    (row[key], key.split("_")[0], row["time_s"])
                    for row in trace
                    for key in (
                        "AH_junction_C",
                        "AL_junction_C",
                        "BH_junction_C",
                        "BL_junction_C",
                    )
                )
                yield f"Hottest junction · {device} reached {temperature:.6g} °C at {time:.6g} s"
            if trace and "AH_breakdown_W" in trace[0]:
                last = motion["history"][-1]["electrical"]
                for key in last["breakdown_J"]:
                    yield f"{key} · reverse branch {last['breakdown_J'][key]:.6g} J · reverse diode charge {last['reverse_charge_C'][key]:.6g} C · positive gate charge {last['positive_gate_charge_C'][key]:.6g} C"
            if trace and "sink_C" in trace[0]:
                peak = max(trace, key=lambda row: row["sink_C"])
                yield f"Shared heat sink · peak {peak['sink_C']:.6g} °C at {peak['time_s']:.6g} s"
                rows = motion["history"]
                rejected = sum(
                    row["electrical"].get("previous_rejected_J", 0.0) for row in rows
                )
                stored = rows[-1]["electrical"]["thermal_stored_J"]
                yield f"Bridge heat · {stored:.6g} J stored in junctions and sink · {rejected:.6g} J released to ambient"
            if "minimum_clearance_um" in motion:
                yield (
                    f"Minimum bearing clearance · {motion['minimum_clearance_um']:.6g} µm "
                    f"at {motion['minimum_clearance_time_s']:.6g} s"
                )
            for event in motion.get("events", []):
                yield f"  {event['time_s']:g} s · {event['cause']} → {event['effect']}"
            for target in motion.get("targets", []):
                status = "reached" if target["reached"] else "missed"
                yield f"  Step {target['step']} · {target['part']} · target {status}"
            forces = [
                c["normal_N"] for h in motion.get("history", []) for c in h["contacts"]
            ]
            if forces:
                yield f"  Peak normal force at one contact · {max(forces):.6g} N"
    if "circuit" in studies:
        c = studies["circuit"]
        yield f"Initial DC supply · {c['current_A']:.6g} A · {c['supply_W']:.6g} W"
    if "part" in studies:
        part = studies["part"]
        if "temperature_C" in part:
            t = part["temperature_C"]
            yield f"Temperature · {min(t):.6g} to {max(t):.6g} °C"
        if "reaction_N" in part:
            yield f"Contact reaction · {part['reaction_N']:.6g} N"
            for name, value in part["peak_by_part_MPa"].items():
                yield f"{name} peak stress · {value:.6g} MPa"
        if "tension_N" in part:
            yield f"Axial tension · {part['tension_N']:.6g} N"
        if "peak_von_mises_MPa" in part:
            yield f"Peak stress · {part['peak_von_mises_MPa']:.6g} MPa"
            yield f"Maximum displacement · {part['max_displacement_mm']:.6g} mm"
    if "magnetic" in studies:
        b = np.linalg.norm(studies["magnetic"]["B_T"], axis=1)
        peak = max(
            (row["peak_T"] for row in studies["magnetic"].get("history", [])),
            default=max(b),
        )
        if studies["magnetic"].get("reference_only"):
            current = studies["magnetic"].get("reference_current_A")
            label = f"{current:g} A reference" if current is not None else "Reference"
            yield f"{label} probe peak without target · {peak:.6g} T"
            rows = studies.get("mechanism", {}).get("history", [])
            if rows and "core_peak_T" in rows[0]["coupled_field"]:
                peak = max(row["coupled_field"]["core_peak_T"] for row in rows)
                yield f"Core peak with moving magnet · {peak:.6g} T"
                if "differential_H" in rows[0].get("electrical", {}):
                    values = [row["electrical"]["differential_H"] for row in rows]
                    residual = max(
                        row["electrical"]["flux_residual_Wb"] for row in rows
                    )
                    yield f"Differential inductance · {min(values):.8g} to {max(values):.8g} H"
                    yield f"Peak winding flux mismatch · {residual:.6g} Wb"
            elif rows:
                emf = max(abs(row["electrical"]["induced_V"]) for row in rows)
                yield f"Peak induced voltage magnitude · {emf:.6g} V"
        else:
            yield f"Highest field at a probe · {peak:.6g} T"
    if "wear" in studies:
        yield f"Final wear · {studies['wear']['final_wear_um']:.6g} µm"
    if "beam" in studies:
        yield f"Minimum beam clearance · {studies['beam']['minimum_clearance_mm']:.6g} mm"
    for part, exposure in studies.get("vacuum", {}).get("exposure_Pa_s", {}).items():
        yield f"{part} · gas exposure {exposure:.6g} Pa·s"
    for part, margin in studies.get("heat", {}).get("dew_margin_C", {}).items():
        yield f"{part} · minimum dew-point margin {margin:.6g} °C"
    if "flow" in studies:
        yield f"Peak cell speed · {studies['flow']['max_speed_m_s']:.6g} m/s"
    if "fracture" in studies:
        crack = studies["fracture"]
        yield "Crack growth · " + crack["termination"].replace("_", " ")
        if "separation" in crack:
            cut = crack["separation"]
            yield f"  Assumed separation at {cut['normal']} = {cut['coordinate_mm']:g} mm · {cut['path']}"
        if crack["history"]:
            last = crack["history"][-1]
            labels = {"edge": ["length"], "surface": ["depth", "half-length"]}.get(
                crack.get("geometry"), ["half-length"]
            )
            sizes = ", ".join(
                f"{key} {size:.6g} mm" for key, size in zip(labels, last["sizes"])
            )
            yield f"  Last {sizes} at {last['cycles']:g} cycles"
    if "recipe" in studies:
        rows = studies["recipe"]["matched"]
        yield f"Recipe · {len(rows)} matching samples · {sum(r['outside'] for r in rows)} outside limits"
    if "transmission" in studies:
        yield f"Unscattered primary fraction · {studies['transmission']['primary_fraction']:.6g}"
    if "transport" in studies:
        t = studies["transport"]
        yield (
            f"Mean deposited energy · {t['mean_keV']:.6g} keV per photon · "
            f"standard error {t['standard_error_keV']:.6g} keV"
        )
    for name in ("heat", "vacuum"):
        if name in studies:
            data = studies[name]
            for part, value in data["history"][-1].items():
                if part != "time_s":
                    yield f"{name} · {part} · final {value:.6g} {data['units']}"
    if "fatigue" in studies:
        yield f"Cumulative fatigue damage · {studies['fatigue']['cumulative_damage'][-1]:.6g}"
    if "campaign" in studies:
        sweep = studies["campaign"]
        campaign = record["scenario"].get("request", {}).get("campaign", {})
        if campaign:
            paths = sweep.get("paths") or [
                axis["path"] for axis in campaign.get("axes", [])
            ]
            axes = [".".join(map(str, path)) for path in paths]
            yield "Case inputs in order · " + ", ".join(axes)
            yield "Observation · " + ".".join(map(str, sweep["observed"]))
        yield f"Observed range · {sweep.get('observed_range', 'unavailable')}"
        for name, metric in sweep.get("envelopes", {}).items():
            low, high = metric["observed"]
            yield f"{name} · {low:.6g} to {high:.6g} {metric['unit']} · low cases {metric['low_cases']} · high cases {metric['high_cases']}"
        if "holdout" in sweep:
            test = sweep["holdout"]
            status = (
                "within interval" if test["within_measurement"] else "outside interval"
            )
            yield f"Holdout · case {test['case']} · residual {test['residual']:.6g} · {status}"
        if "distribution" in sweep:
            stats = sweep["distribution"]
            yield f"Weighted mean · {stats['mean']:.6g} · standard deviation {stats['standard_deviation']:.6g}"
            for verdict, probability in stats["verdict_probability"].items():
                yield f"Model verdict · {verdict} · {probability:.3%}"
        for failure in sweep.get("minimal_failures", []):
            yield f"Minimal failure · case {failure['case']} compared with case {sweep['baseline_case']}"
            for change in failure["changes"]:
                field = ".".join(map(str, change["path"]))
                yield f"  {field} · {change['before']} → {change['after']}"
        for case in sweep["cases"]:
            yield f"Case {case['index']} · {case['inputs']} → {case.get('value', 'unavailable')} · {case['verdict']}"
            for event in case.get("events", []):
                yield f"  Step {event['step']} · {event['cause']} → {event['effect']}"
    yield from record["gate"].get("failures", [])


class CaseTimeline(QWidget):
    """Load one verified child at a time without copying all histories into the parent."""

    def __init__(self, cases):
        super().__init__()
        self.cases = cases
        self.chart = None
        self.group = QVBoxLayout(self)
        self.selector = combo(
            self.group,
            [f"Case {c['index']} · {c['inputs']} · {c['verdict']}" for c in cases],
        )
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.group.addWidget(self.message)
        self.selector.currentIndexChanged.connect(self.select)
        self.select(0)

    def select(self, index):
        from hashlib import sha256
        from jsonschema import ValidationError
        from src.provenance.manifest import validate
        from .timeline import Timeline

        if self.chart:
            self.group.removeWidget(self.chart)
            self.chart.hide()
            self.chart.deleteLater()
            self.chart = None
        case = self.cases[index]
        try:
            raw = Path(case["manifest"]).read_bytes()
            if sha256(raw).hexdigest() != case["sha256"]:
                raise ValueError("Child manifest changed since the campaign")
            record = json.loads(raw)
            validate(record)
            if record["run_id"] != case["run_id"] or not record["scenario"].get(
                "timeline"
            ):
                raise ValueError("No matching time history")
            self.chart = Timeline(record["scenario"])
            self.group.addWidget(self.chart)
            self.message.setText(
                "   →   ".join(e["cause"] for e in case.get("events", []))
            )
        except (OSError, KeyError, ValueError, ValidationError) as exc:
            self.message.setText(f"Case timeline unavailable · {exc}")


class ScenarioResults(QDialog):
    def __init__(self, owner, record):
        super().__init__(owner)
        self.resize(800, 620)
        self.setWindowTitle("Scenario results")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Exploratory results   ·   " + record["gate"]["verdict"],
                objectName="heading",
            )
        )
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        studies = record["scenario"]["studies"]
        datasets = dict(fields(record))
        if datasets:
            tab = QWidget()
            group = QVBoxLayout(tab)
            row = QHBoxLayout()
            group.addLayout(row)
            choices = combo(row, list(datasets))
            row.addStretch()
            row.addWidget(QLabel("Deformation scale"))
            scale = QSpinBox()
            scale.setRange(0, 100000)
            scale.setValue(1)
            scale.setSuffix(" ×")
            row.addWidget(scale)
            timeline = QHBoxLayout()
            group.addLayout(timeline)
            slider = QSlider(Qt.Horizontal)
            stamp = QLabel()
            timeline.addWidget(slider)
            timeline.addWidget(stamp)
            samples = record["scenario"].get("timeline", [])
            slider.setRange(0, max(0, len(samples) - 1))
            slider.setValue(slider.maximum())
            plot = FieldView()
            group.addWidget(plot)
            group.addWidget(
                QLabel(
                    "Drag to rotate. Points show individual solver samples. Colors use the displayed range."
                )
            )

            def update():
                name = choices.currentText()
                plot.field = datasets[name]
                is_heat = name.startswith("Nodal temperature")
                if name.startswith(("Flux density", "Core flux density")):
                    track = "magnetic"
                elif name.startswith(("Coupled ", "Die ")):
                    track = "mechanism"
                elif name.startswith("Flexible displacement"):
                    track = "flex"
                elif name.startswith("Argon"):
                    track = "rarefied"
                elif name.startswith(
                    ("Flow speed", "Kinematic pressure", "Turbulent kinetic")
                ):
                    track = "flow"
                elif name.startswith(("Nodal", "Element peak stress")):
                    track = "part"
                else:
                    track = None
                history = studies.get(track, {}).get("history", [])
                is_dynamic = track == "part" and not is_heat
                timed = bool(history) and (
                    not is_dynamic or "displacement_mm" in history[0]
                )
                slider.setVisible(timed)
                stamp.setVisible(timed)
                if timed:
                    if not samples:
                        reset = slider.maximum() != len(history) - 1
                        slider.setMaximum(len(history) - 1)
                        if reset:
                            slider.setValue(slider.maximum())
                    pos = (
                        samples[slider.value()]["samples"].get(track)
                        if samples
                        else slider.value()
                    )
                    if pos is None:
                        plot.field = None
                        plot.update()
                        scale.setEnabled(False)
                        stamp.setText("No field sample")
                        return
                    sample = history[pos]
                    stamp.setText(f"{sample['time_s']:.6g} s")
                    shift = None
                    if track == "rarefied":
                        values = np.array(sample["number_density_m3"])
                    elif name.startswith("Turbulent kinetic"):
                        values = np.array(sample["k_m2_s2"])
                    elif name.startswith("Die "):
                        values = np.array(
                            sample["electrical"]["die_temperature_C"][name.split()[1]]
                        )
                    elif track == "mechanism":
                        key = "core_B_T" if name.startswith("Coupled core") else "B_T"
                        values = np.linalg.norm(sample["coupled_field"][key], axis=1)
                    elif track == "magnetic":
                        key = "core_B_T" if name.startswith("Core flux") else "B_T"
                        values = np.linalg.norm(sample[key], axis=1)
                    elif track == "flex" or (is_dynamic and name.startswith("Nodal")):
                        shift = np.array(sample["displacement_mm"])
                        values = np.linalg.norm(shift, axis=1)
                    elif is_dynamic:
                        values = np.array(sample["element_peak_MPa"])
                    elif is_heat:
                        values = np.array(sample["temperature_C"])
                    elif name.startswith("Flow"):
                        values = np.linalg.norm(sample["velocity_m_s"], axis=1)
                    else:
                        values = np.array(sample["pressure_m2_s2"])
                    plot.field = (plot.field[0], values, shift)
                plot.scale = scale.value()
                scale.setEnabled(plot.field[2] is not None)
                plot.update()

            choices.currentTextChanged.connect(update)
            scale.valueChanged.connect(update)
            slider.valueChanged.connect(update)
            update()
            self.tabs.addTab(tab, "Fields")
        if record["scenario"].get("timeline"):
            from .timeline import Timeline

            traces = Timeline(record["scenario"])
            self.tabs.addTab(traces, "Timeline")
            if studies.get("magnetic", {}).get("eddy_sleeve") and studies.get(
                "mechanism", {}
            ).get("history"):
                from .sleeve import SleeveView

                self.tabs.addTab(
                    SleeveView(record["scenario"], traces.slider), "Sleeve"
                )
            if datasets and samples:
                traces.slider.valueChanged.connect(slider.setValue)
                slider.valueChanged.connect(traces.slider.setValue)
                traces.slider.setValue(slider.value())
        if studies.get("electromagnetic", {}).get("hysteresis"):
            from .hysteresis import CellLoops

            self.tabs.addTab(CellLoops(studies["electromagnetic"]), "Cell B–H loops")
        if studies.get("transient", {}).get("device"):
            from .timeline import PulseTrace

            self.tabs.addTab(PulseTrace(studies["transient"]), "Device pulses")
        if studies.get("transient", {}).get("hysteresis"):
            from .hysteresis import CoreLoop

            self.tabs.addTab(CoreLoop(studies["transient"]), "B–H loop")
        if studies.get("mechanism", {}).get("switching_history"):
            from .timeline import Switching

            self.tabs.addTab(Switching(studies["mechanism"]), "Switching")
        summary = QPlainTextEdit()
        summary.setReadOnly(True)
        summary.setPlainText(
            "\n\n".join(highlights(record))
            or "Static checks completed. See Checks and limits."
        )
        self.tabs.addTab(summary, "Summary")
        cases = record["scenario"]["studies"].get("campaign", {}).get("cases")
        if cases and record["scenario"].get("timeline"):
            self.tabs.addTab(CaseTimeline(cases), "Case timelines")
        comparison = record["scenario"].get("refinement", {})
        if comparison.get("samples"):
            panel = QWidget()
            group = QVBoxLayout(panel)
            note = QLabel(
                "Ranges show the two time grids at the same instant. "
                "They exclude input and model error."
            )
            note.setWordWrap(True)
            group.addWidget(note)
            columns = {
                "current_A": "Current (A)",
                "position": f"Position ({comparison['position_unit']})",
            }
            for key, title in (
                ("winding_C", "Winding (°C)"),
                ("hottest_junction_C", "Hottest junction (°C)"),
                ("sink_C", "Shared sink (°C)"),
                ("thermal_stored_J", "Stored heat (J)"),
                ("gate_stored_J", "Stored gate energy (J)"),
                ("bearing_C", "Bearing (°C)"),
                ("clearance_um", "Clearance (µm)"),
                ("damping_SI", "Damping (SI)"),
            ):
                if key in comparison["samples"][0]:
                    columns[key] = title
            table = QTableWidget(len(comparison["samples"]), len(columns) + 2)
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setHorizontalHeaderLabels(
                ["Time (s)", *columns.values(), "Power agrees"]
            )
            for index, row in enumerate(comparison["samples"]):
                readings = [f"{row['time_s']:.6g}"]
                for key in columns:
                    lo, hi = row[key]
                    readings.append(f"{lo:.7g} – {hi:.7g}")
                readings.append("Yes" if row["power_agrees"] else "No")
                for col, value in enumerate(readings):
                    table.setItem(index, col, QTableWidgetItem(value))
            table.resizeColumnsToContents()
            table.horizontalHeader().setStretchLastSection(True)
            group.addWidget(table)
            self.tabs.addTab(panel, "Time-step comparison")
        for title, data in (
            ("Raw data", record["scenario"]["studies"]),
            ("Checks and limits", record["gate"]),
            ("Inputs", record["scenario"]["request"]),
        ):
            text = QPlainTextEdit()
            text.setReadOnly(True)
            text.setPlainText(json.dumps(data, indent=2))
            self.tabs.addTab(text, title)
        if record["results"].get("frames"):
            button(layout, "Replay motion", self.accept)
        button(layout, "Close", self.reject)
