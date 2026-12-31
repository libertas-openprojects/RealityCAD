"""Parametric modelling workspace. Keep authored data independent of Qt widgets."""

import re
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import build123d as b
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
)

from src.cad import history, imported, topology
from src.cad.features import SIDES, Model, side
from src.cad.project import Project
from src.cad.revisions import Archive, export_snapshot
from src.cad.sketch import RULES, modify

from . import cad_tools
from .drafting import Canvas
from .finder import Finder
from .shortcuts import Bindings, ShortcutDialog
from .theme import COLORS, icon, stylesheet

GROUPS = (
    (
        "Sketch",
        "DraftingCompass",
        "S",
        (
            ("sketch", "N"),
            ("draft", "D"),
            ("applyDraft", "Y"),
            ("cancelDraft", "X"),
            ("line", "L"),
            ("rectangle", "R"),
            ("circle", "C"),
            ("arc", "A"),
            ("polygon", "P"),
            ("slot", "S"),
            ("trim", "T"),
            ("extend", "E"),
            ("offset", "O"),
            ("mirrorSketch", "M"),
        ),
    ),
    (
        "Solid",
        "Box",
        "B",
        (
            ("extrude", "E"),
            ("revolve", "R"),
            ("sweep", "S"),
            ("loft", "L"),
            ("hole", "H"),
            ("pocket", "P"),
        ),
    ),
    (
        "Finish",
        "Radius",
        "F",
        (
            ("fillet", "F"),
            ("chamfer", "C"),
            ("shell", "S"),
            ("offsetFace", "O"),
            ("rotateFace", "T"),
            ("replaceFace", "P"),
            ("removeCylinder", "D"),
            ("reconstruct", "R"),
        ),
    ),
    (
        "Boolean",
        "Boxes",
        "O",
        (
            ("union", "U"),
            ("cut", "C"),
            ("intersect", "I"),
            ("linear", "L"),
            ("circular", "P"),
            ("mirror", "M"),
        ),
    ),
    (
        "Edit",
        "SlidersHorizontal",
        "E",
        (
            ("parameter", "P"),
            ("edit", "E"),
            ("delete", "D"),
            ("undo", "U"),
            ("redo", "R"),
            ("suppress", "S"),
            ("rollback", "B"),
            ("restore", "T"),
            ("insert", "I"),
            ("earlier", "A"),
            ("later", "L"),
        ),
    ),
    (
        "Reference",
        "Axis3d",
        "R",
        (
            ("plane", "P"),
            ("constraint", "C"),
            ("construction", "G"),
            ("snap", "S"),
            ("point", "D"),
            ("axis", "A"),
            ("frame", "F"),
            ("project", "J"),
        ),
    ),
    (
        "View",
        "View",
        "V",
        (
            ("select", "S"),
            ("fit", "F"),
            ("finder", "T"),
            ("keys", "K"),
            ("studies", "U"),
            ("face", "A"),
            ("edge", "E"),
            ("vertex", "V"),
        ),
    ),
    (
        "File",
        "FolderOpen",
        "D",
        (
            ("open", "O"),
            ("imported", "M"),
            ("save", "S"),
            ("saveAs", "A"),
            ("checkpoint", "C"),
            ("restoreRevision", "R"),
            ("export", "E"),
            ("inspect", "I"),
        ),
    ),
)
NAMES = {
    "mirrorSketch": "Mirror entity",
    "checkpoint": "Name current revision…",
    "restoreRevision": "Restore revision…",
    "insert": "Insert after selected",
    "earlier": "Move earlier",
    "later": "Move later",
    "draft": "Edit sketch in draft",
    "applyDraft": "Apply draft",
    "cancelDraft": "Cancel draft",
    "studies": "Project studies",
    "face": "Pick face",
    "edge": "Pick edge",
    "vertex": "Pick vertex",
    "offsetFace": "Offset planar face",
    "rotateFace": "Rotate end face",
    "replaceFace": "Replace end face",
    "removeCylinder": "Remove bore / boss",
    "point": "Datum point",
    "axis": "Datum axis",
    "frame": "Coordinate frame",
    "project": "Project point",
    "imported": "Import STEP solid…",
    "reconstruct": "Recognize stock and bores",
    "suppress": "Suppress / resume",
    "rollback": "View history here",
    "restore": "Show final model",
    "linear": "Linear pattern",
    "circular": "Circular pattern",
    "sketch": "New sketch",
    "parameter": "Add parameter",
    "constraint": "Add constraint",
    "keys": "Keyboard shortcuts…",
    "saveAs": "Save as…",
    "inspect": "Send to inspection",
    "export": "Export STEP…",
    "delete": "Delete selected",
    "edit": "Edit selected",
    "snap": "Snap to 1 mm",
    "select": "Select / cancel",
    "open": "Open RealityCAD project…",
}
SHORTCUTS = {
    "open": "Ctrl+O",
    "save": "Ctrl+S",
    "saveAs": "Ctrl+Shift+S",
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Shift+Z",
    "select": "Esc",
    "finder": "Space",
    "line": "L",
    "rectangle": "R",
    "circle": "C",
    "extrude": "E",
    "fit": "F",
    "delete": "Del",
    "edit": "Return",
}
DRAW = ("line", "rectangle", "arc", "circle", "polygon", "slot")


def ask(owner, title, fields, hint="", build=None):
    """String defaults, checkboxes and (options, selected) combos."""
    dialog = QDialog(owner)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(360)
    layout = QFormLayout(dialog)
    reads = {}
    inputs = []
    for key, value in fields.items():
        if isinstance(value, tuple):
            options, selected = value
            w = QComboBox()
            w.addItems(list(options))
            w.setCurrentText(selected)
            reads[key] = w.currentText
        elif isinstance(value, bool):
            w = QCheckBox()
            w.setChecked(value)
            reads[key] = w.isChecked
        else:
            w = QLineEdit(str(value))
            reads[key] = lambda edit=w: edit.text().strip()
        inputs.append(w)
        w.setObjectName(key)
        layout.addRow(key.replace("_", " ").capitalize(), w)
    if hint:
        label = QLabel(hint)
        label.setWordWrap(True)
        layout.addRow(label)
    if build:
        cad_tools.preview(
            dialog, layout, inputs, lambda: {k: v() for k, v in reads.items()}, build
        )
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addRow(box)
    if dialog.exec():
        return {key: read() for key, read in reads.items()}


def unique(names, prefix):
    i = 1
    while prefix + str(i) in names:
        i += 1
    return prefix + str(i)


def feature_form(owner, kind, old=None):
    m = owner.working.model
    keys = list(m.solids)
    bodies = list(reversed(m.outputs)) + [k for k in keys if k not in m.outputs]
    sketches = list(m.sketches)
    planes = list(m.planes)
    faces = [
        k
        for k, (_, a) in m.anchors.items()
        if isinstance(a, b.Face) and a.geom_type == b.GeomType.PLANE
    ]
    planes.extend(faces)
    if kind in ("plane", "sketch", "hole", "mirror", "extrude"):
        for key in bodies:
            for name in SIDES:
                try:
                    side(m.solids[key], name)
                except ValueError:
                    continue
                planes.append(key + ":" + name)
    sk = (sketches, owner.active or "")
    body = (bodies, "")
    fields = {
        "point": dict(xyz="0 0 0"),
        "axis": dict(start=(m.points, ""), end=(m.points, "")),
        "frame": dict(origin=(m.points, ""), axis=(m.axes, "Z"), xpoint=(m.points, "")),
        "stock": dict(origin="0 0 0", size="10 10 10"),
        "hole": dict(
            body=body,
            plane=(planes, bodies[0] + ":Z+" if bodies else "XY"),
            x="0",
            y="0",
            diameter="5",
            depth="10",
            through_all=False,
        ),
        "pocket": dict(body=body, sketch=sk, depth="1", through_all=False, region=""),
        "linear": dict(
            seed=(m.tools, ""),
            axis=(m.axes, "X"),
            count="2",
            pitch="10",
            axis2=(m.axes, "Y"),
            count2="1",
            pitch2="10",
        ),
        "circular": dict(seed=(m.tools, ""), axis=(m.axes, "Z"), count="4", angle="90"),
        "mirror": dict(seed=(m.tools, ""), plane=(planes, "YZ")),
        "offsetFace": dict(body=body, face=(faces, ""), distance="1"),
        "rotateFace": dict(body=body, face=(faces, ""), axis=(m.axes, "X"), angle="5"),
        "replaceFace": dict(body=body, face=(faces, ""), plane=(planes, "XY")),
        "removeCylinder": dict(
            body=body,
            face=(
                [
                    k
                    for k, (_, a) in m.anchors.items()
                    if isinstance(a, b.Face) and a.geom_type == b.GeomType.CYLINDER
                ],
                "",
            ),
        ),
        "sketch": dict(plane=(planes, "XY")),
        "plane": dict(base=(planes, "XY"), offset="10", rotation="0 0 0"),
        "extrude": dict(
            sketch=sk,
            depth="10",
            extent=(["Distance", "Symmetric", "Up to plane"], "Distance"),
            target=(planes, "XY"),
            region="",
        ),
        "revolve": dict(sketch=sk, axis=(m.axes, "Z"), angle="360"),
        "sweep": dict(sketch=sk, path=(sketches, "")),
        "loft": dict(sections=" ".join(sketches)),
        "shell": dict(body=body, opening=([*SIDES, *faces], "Z+"), thickness="1"),
        "fillet": dict(body=body, edges="Z+", size="1"),
        "chamfer": dict(body=body, edges="Z+", size="1"),
    }.get(kind, dict(body=body, tool=(bodies, bodies[1] if len(bodies) > 1 else "")))
    if kind in ("linear", "circular", "mirror"):
        fields["group"] = ""
    if kind in ("fillet", "chamfer"):
        picked = (
            [
                k
                for k, (owner_id, a) in m.anchors.items()
                if owner_id == bodies[0] and isinstance(a, b.Edge)
            ]
            if bodies
            else []
        )
        if picked:
            fields["edges"] = picked[-1]
    if old:
        for key, v in fields.items():
            value = old.get(key, v[1] if isinstance(v, tuple) else v)
            fields[key] = (
                (v[0], value)
                if isinstance(v, tuple)
                else " ".join(map(str, value))
                if isinstance(value, list)
                else value
            )
    else:
        fields = {
            "id": unique(
                [
                    f["id"]
                    for f in owner.working.data["features"]
                    + (owner.tail if owner.draft else [])
                ],
                kind.capitalize(),
            ),
            **fields,
        }
    for v in fields.values():
        if isinstance(v, tuple) and not v[0]:
            raise ValueError("Create the required sketch or solid first")
    hint = "Lengths in mm. Enter a number, parameter or expression."
    if "edges" in fields:
        hint += " Enter space-separated edge pick IDs, a face such as Z+ for its perimeter or two faces such as Z+ X+ for their shared edge."
    if kind == "extrude":
        hint += " Symmetric uses total depth. Up to plane uses a parallel datum or face. Optional region is an interior sketch point ID."
    if kind == "pocket":
        hint += " Optional region is an interior sketch point ID."
    if kind == "plane":
        hint += (
            " Rotation uses three space-separated angles in degrees about local X Y Z."
        )
    if kind == "loft":
        hint = "Enter sketch IDs separated by spaces, in loft order."
    if kind == "revolve":
        hint = "Choose a global or datum axis and an angle in degrees."
    if kind in ("hole", "pocket"):
        hint += " Depth goes opposite the plane normal."
    if kind == "circular":
        hint = "Count includes the seed. Angle is the step between copies."

    if kind in ("linear", "circular", "mirror"):
        hint += " Optional group lists earlier tool IDs in body order, ending just before the seed."
    if kind == "linear":
        hint += " Count2 of 1 disables the second direction."

    def make(values):
        for key in ("sections", "rotation", "xyz", "size", "origin", "group"):
            if key in values and (key not in ("size", "origin") or kind == "stock"):
                values[key] = values[key].split()
        if kind == "plane" and len(values["rotation"]) != 3:
            raise ValueError("Enter three rotation angles")
        if kind == "sketch" and not old:
            values.update(points={}, entities=[], constraints=[], free=[])
        spec = dict(old or {"kind": kind}, **values)
        if kind == "extrude" and spec.get("extent") != "Up to plane":
            spec.pop("target", None)
        return spec

    snapshot = owner.working.data

    def preview(values):
        data = deepcopy(snapshot)
        item = make(values)
        if old:
            data["features"] = [
                item if f["id"] == old["id"] else f for f in data["features"]
            ]
        else:
            data["features"].append(item)
        return Model(data)

    values = ask(
        owner,
        kind.capitalize(),
        fields,
        hint,
        None if kind in ("sketch", "axis", "point", "plane", "frame") else preview,
    )
    if values:
        return make(values)


class Modeller(QMainWindow):
    inspectRequested = Signal(object)
    closed = Signal()

    def __init__(self, owner, folder, path=None):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        if owner is not None:
            self.setWindowFlags(Qt.Widget)
        self.menus = QMenuBar(self) if owner is not None else self.menuBar()
        self.menus.setNativeMenuBar(False)
        self.bars = []
        self.setStyleSheet(stylesheet())
        self.resize(1240, 820)
        self.folder = folder
        self.recovery = folder / "autosave.rcad"
        self.path = path
        self.active = None
        self.project = (
            Project.open(path, self.recovery)
            if path
            else Project(recovery=self.recovery)
        )
        self.draft = None
        self.saved = self.project.data
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["History", "Value / type"])
        self.tree.setColumnWidth(0, 126)
        self.tree.setMinimumWidth(255)
        self.tree.itemDoubleClicked.connect(lambda *_: self.run("edit"))
        self.tree.itemClicked.connect(self.focus_item)
        self.canvas = Canvas()
        self.canvas.drawn.connect(self.draw)
        self.canvas.selected.connect(self.select_point)
        self.canvas.edit_rule.connect(self.edit_rule)
        self.canvas.moved.connect(self.move_point)
        self.preview = cad_tools.PickView()
        self.pick_kind = None
        self.preview.hit.connect(self.capture)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.canvas, "Sketch")
        self.tabs.addTab(self.preview, "3D model")
        split = QSplitter()
        split.addWidget(self.tree)
        split.addWidget(self.tabs)
        split.setSizes([300, 940])
        self.setCentralWidget(split)
        self.coords = QLabel()
        self.canvas.position.connect(self.coords.setText)
        self.statusBar().addPermanentWidget(self.coords)
        self.actions = {}
        for name, symbol, _, commands in sorted(GROUPS, key=lambda g: g[0] != "File"):
            menu = self.menus.addMenu(name)
            if name == "File":
                self.file_menu = menu
            for key, _ in commands:
                action = QAction(icon(symbol), NAMES.get(key, key.capitalize()), self)
                action.setProperty("section", name)
                action.setShortcut(SHORTCUTS.get(key, ""))
                action.setCheckable(key in ("snap", "construction"))
                action.setChecked(key == "snap")
                action.triggered.connect(lambda checked=False, k=key: self.run(k))
                menu.addAction(action)
                self.actions[key] = action
        for title, keys in [
            (
                "Project",
                [
                    "save",
                    "undo",
                    "redo",
                    "parameter",
                    "plane",
                    "sketch",
                    "draft",
                    "constraint",
                    "fit",
                    "inspect",
                    "studies",
                ],
            ),
            (
                "Tools",
                [
                    *DRAW,
                    "construction",
                    "extrude",
                    "revolve",
                    "sweep",
                    "loft",
                    "fillet",
                    "chamfer",
                    "shell",
                    "face",
                    "edge",
                    "vertex",
                ],
            ),
        ]:
            bar = self.addToolBar(title)
            self.bars.append(bar)
            bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
            for key in keys:
                bar.addAction(self.actions[key])
            self.addToolBarBreak()
        self.draft_bar = self.addToolBar("Draft")
        for key in ("applyDraft", "cancelDraft"):
            self.draft_bar.addAction(self.actions[key])
        self.draft_label = QLabel()
        self.draft_bar.addWidget(self.draft_label)
        self.finder = Finder(self, self.actions, GROUPS)
        self.canvas.finder.connect(self.finder.popup)
        self.preview.finder.connect(self.finder.popup)
        self.bindings = Bindings(self.actions, self.menus, GROUPS)
        self.bindings.path = self.bindings.path.with_name("modelling-shortcuts.json")
        try:
            self.bindings.load()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Using default shortcuts", str(exc))
        from .project_studies import Studies

        self.studies = Studies(self)
        self.shortcuts()
        self.refresh()
        if self.project.model.outputs:
            self.tabs.setCurrentIndex(1)

    def replace_project(self, path=None):
        if path and Path(path).resolve() == self.recovery.resolve():
            raise ValueError(
                "This is the live recovery file. Open a saved project instead."
            )
        other = (
            Project.open(path, self.recovery)
            if path
            else Project(recovery=self.recovery)
        )
        if not self.leave():
            return False
        self.path = Path(path) if path else None
        self.project = other
        self.saved = other.data
        self.active = None
        self.canvas.choose("")
        self.refresh()
        self.canvas.fit()
        self.tabs.setCurrentIndex(int(bool(other.model.outputs)))
        return True

    def shortcuts(self):
        for key, action in self.actions.items():
            action.setShortcut(self.bindings.current[key])
        self.finder.set_shortcuts(self.bindings.current)

    def row(self, parent, label, value, *identity):
        item = QTreeWidgetItem(parent, [label, str(value)])
        item.setData(0, Qt.UserRole, identity)
        return item

    @property
    def working(self):
        return self.draft or self.project

    blocked_in_draft = frozenset(
        {
            "face",
            "edge",
            "vertex",
            "draft",
            "checkpoint",
            "restoreRevision",
            "insert",
            "save",
            "saveAs",
            "open",
            "studies",
            "inspect",
            "export",
            "rollback",
            "restore",
        }
    )

    def begin_draft(self, key, insert=False):
        if self.studies.job:
            raise ValueError("Wait for the study to finish.")
        data = self.project.data
        rows = data["features"]
        stop = next(i + 1 for i, f in enumerate(rows) if f["id"] == key)
        self.insert_after = key if insert else None
        self.tail = rows[stop:]
        self.draft = Project(dict(data, features=rows[:stop]))
        self.studies.timer.stop()
        self.studies.hide()
        self.canvas.choose("")
        self.tabs.setCurrentIndex(int(insert and bool(self.draft.model.outputs)))
        self.refresh()

    def draft_data(self):
        data = self.draft.data
        tail = deepcopy(self.tail)
        if self.insert_after:
            # Follow an unbranched replacement of the selected output only.
            body = self.insert_after
            for f in data["features"]:
                if (
                    body in (f.get("body"), f.get("seed"))
                    and f["id"] in self.draft.model.solids
                ):
                    body = f["id"]
            if body != self.insert_after:
                if any(
                    f.get(field) == self.insert_after
                    for f in tail
                    for field in ("tool", "seed")
                ):
                    raise ValueError(
                        "Cannot automatically replace a tool or pattern seed."
                    )
                candidates = [
                    f
                    for f in tail
                    if f.get("body") == self.insert_after and f["kind"] != "anchor"
                ]
                if len(candidates) > 1:
                    raise ValueError(
                        "Multiple downstream branches. Edit their body inputs explicitly."
                    )
                if candidates:
                    candidates[0]["body"] = body
        data["features"].extend(tail)
        return data

    def refresh(self):
        editing = self.draft is not None
        self.draft_bar.setVisible(editing)
        for k in ("applyDraft", "cancelDraft"):
            self.actions[k].setEnabled(editing)
        for k in self.blocked_in_draft:
            self.actions[k].setEnabled(not editing)
        if not editing:
            self.studies.refresh()
        m = self.working.model
        data = self.working.data
        self.setWindowTitle(
            ("* " if data != self.saved else "")
            + (self.path.name if self.path else "Untitled")
            + "   ·   RealityCAD Modeller"
        )
        self.actions["undo"].setEnabled(bool(self.working.past))
        self.actions["redo"].setEnabled(bool(self.working.future))
        for k in ("export", "inspect"):
            self.actions[k].setEnabled(bool(m.outputs) and not editing)
        links = history.graph(data, m)
        self.tree.clear()
        group = self.row(self.tree, "Parameters", "mm / degrees")
        for k, expr in data["parameters"].items():
            row = self.row(group, k, f"{expr} = {m.number.values[k]:g}", "parameter", k)
            row.setToolTip(
                0,
                "Used by · " + (", ".join(history.affected(links, "$" + k)) or "None"),
            )
        group.setExpanded(True)
        if self.active not in m.sketches:
            self.active = next(reversed(m.sketches), None)
        for f in data["features"]:
            key = f["id"]
            node = self.row(self.tree, key, f["kind"], "feature", key)
            node.setToolTip(
                0,
                "Inputs · "
                + (", ".join(sorted(links[key])) or "None")
                + "\nUsed by · "
                + (", ".join(history.affected(links, key)) or "None"),
            )
            if f.get("suppressed"):
                node.setText(1, "Suppressed")
            if key not in m.sketches:
                continue
            profile = m.sketches[key]
            node.setText(1, f"{f['plane']} · {profile.dof} free DOF")
            for pt, xy in profile.points.items():
                self.row(node, pt, ", ".join(f"{n:.5g}" for n in xy), "point", key, pt)
            for section in ("entities", "constraints"):
                for i, e in enumerate(f.get(section, [])):
                    rule_item = self.row(
                        node,
                        ("↳ " if e.get("construction") else "") + e["kind"],
                        " ".join(e["points"]) + " " + str(e.get("value", "")),
                        section,
                        key,
                        i,
                    )
                    if section == "constraints":
                        rule_item.setText(
                            0,
                            f"#{i + 1} {e['kind']}"
                            + (
                                " · dependent"
                                if i in profile.diagnostics["redundant"]
                                else ""
                            ),
                        )
            node.setExpanded(key == self.active)
        self.load_sketch()
        display = m
        if editing:
            try:
                display = Model(self.draft_data(), m)
                self.draft_label.setText(
                    "Draft preview · unsaved"
                    if not self.insert_after
                    else f"Inserting after {self.insert_after} · unsaved"
                )
            except ValueError as exc:
                display = self.project.model
                self.draft_label.setText(f"Last committed solid · {exc}")
        self.tabs.setTabText(1, "3D model" if not editing else "Draft · see status")
        meshes = cad_tools.meshes(display.outputs)
        self.preview.load(meshes)
        self.rolled = False
        self.pick_kind = None
        self.statusBar().showMessage(
            f"{self.canvas.tool.capitalize()} active   ·   Esc to select or drag points"
            if self.canvas.tool
            else "Double-click history to edit   ·   Right-click for tools   ·   Middle-drag to pan"
            if self.active or meshes
            else "Choose New sketch to start drawing"
        )
        self.coords.setText(
            f"{len(meshes)} {'solid' if len(meshes) == 1 else 'solids'}   ·   {sum(s.volume for s in display.outputs.values()):.6g} mm³"
        )

    def current(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) if item else ()

    def focus_item(self, item, *_):
        ids = item.data(0, Qt.UserRole)
        if len(ids) < 2 or ids[0] == "parameter":
            return
        if ids[1] in self.working.model.sketches:
            self.active = ids[1]
            self.load_sketch()
            self.tabs.setCurrentIndex(0)
        elif ids[1] in self.working.model.anchors and not self.rolled:
            model = self.working.model
            candidates = [
                model.tracked[key][ids[1]]
                for key in model.outputs
                if ids[1] in model.tracked[key]
            ]
            self.preview.outlines = ()
            if len(candidates) == 1:
                self.preview.mark(candidates[0])
            else:
                self.statusBar().showMessage(
                    "No unique surviving pick on the current outputs"
                )
            self.preview.update()
            self.tabs.setCurrentIndex(1)
        elif ids[1] in self.working.model.solids:
            self.tabs.setCurrentIndex(1)

    def edit_rule(self, index):
        for i in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(i)
            for j in range(node.childCount()):
                row = node.child(j)
                if row.data(0, Qt.UserRole) == ("constraints", self.active, index):
                    self.tree.setCurrentItem(row)
                    self.run("edit")
                    return

    def select_point(self, key):
        for item in self.tree.findItems(key, Qt.MatchExactly | Qt.MatchRecursive):
            if item.data(0, Qt.UserRole) == ("point", self.active, key):
                self.tree.setCurrentItem(item)
                return

    def load_sketch(self):
        spec = next(
            (f for f in self.working.data["features"] if f["id"] == self.active), None
        )
        self.canvas.load(spec, self.working.model.sketches.get(self.active))
        self.tabs.setTabText(0, "Sketch   ·   " + (self.active or "New"))

    def capture(self, index, ray):
        if not self.pick_kind:
            return
        try:
            body = self.preview.parts[index]["id"]
            solid = self.working.model.solids[body]
            ref = topology.pick(solid, self.pick_kind, ray, 12 / self.preview.scale())
            name = unique(
                [f["id"] for f in self.working.data["features"]],
                self.pick_kind.capitalize(),
            )
            pose = self.preview.angle, self.preview.zoom, self.preview.pan.copy()
            self.working.add("anchor", name, body=body, reference=ref)
            self.refresh()
            self.preview.angle, self.preview.zoom, self.preview.pan = pose
            self.preview.mark(self.working.model.anchors[name][1])
            self.statusBar().showMessage(f"Saved {name} on {body} · {ref['geometry']}")
        except Exception as exc:
            self.statusBar().showMessage(str(exc))

    def apply_edit(self, data, target=None):
        target = target or self.working
        rows = data["features"]
        while True:
            try:
                target.apply(data)
                return
            except ValueError as exc:
                lost = exc.__cause__
                if isinstance(lost, topology.LostReference):
                    key, body, kind = lost.consumer, lost.body, lost.kind
                elif isinstance(lost, topology.UnresolvedPick):
                    key = lost.consumer
                    anchor = next(f for f in rows if f["id"] == key)
                    body, kind = anchor["body"], anchor["reference"]["kind"]
                else:
                    raise
            i = next(i for i, f in enumerate(rows) if f["id"] == key)
            prefix = Model(dict(data, features=rows[:i]), target.model)
            feature = rows[i]
            deps = {f["id"]: history.inputs(f) for f in rows}
            deps.update(
                {
                    "Study · " + n: set(s["bindings"])
                    for n, s in data.get("studies", {}).items()
                }
            )
            context = ", ".join([key, *history.affected(deps, key)])
            replacement = cad_tools.repick(
                self, body, prefix.solids[body], kind, context
            )
            if not replacement:
                raise ValueError("Reference repair cancelled. No changes applied.")
            topology.resolve(prefix.solids[body], replacement)
            if isinstance(lost, topology.LostReference):
                name = unique(deps, "Repair")
                field = next(
                    k
                    for k in ("face", "edges", "opening")
                    if lost.name in feature.get(k, "").split()
                )
                feature[field] = " ".join(
                    name if x == lost.name else x for x in feature[field].split()
                )
                rows.insert(
                    i, dict(kind="anchor", id=name, body=body, reference=replacement)
                )
            else:
                feature["reference"] = replacement
                if "binding_id" in feature:
                    feature["binding_id"] = uuid4().hex

    def move_point(self, key, xy):
        if self.rolled:
            return
        data = self.working.data
        sketch = next(f for f in data["features"] if f["id"] == self.active)
        if key in sketch.get("derived", {}) or key in sketch.get("projections", {}):
            return
        try:
            for value in sketch["points"][key]:
                float(value)
        except (ValueError, TypeError):
            self.statusBar().showMessage(
                "This point follows an expression. Edit its coordinates in History."
            )
            return
        sketch["points"][key] = list(xy)
        try:
            self.apply_edit(data)
            self.refresh()
        except Exception as exc:
            self.statusBar().showMessage(f"Point unchanged · {exc}")

    def draw(self, kind, points):
        try:
            data = self.working.data
            s = next(f for f in data["features"] if f["id"] == self.active)
            ids = []
            for key, xy in points:
                if key is None:
                    key = unique(s["points"], "p")
                    s["points"][key] = list(xy)
                ids.append(key)
            s["entities"].append(
                dict(
                    kind=kind,
                    points=ids,
                    construction=self.actions["construction"].isChecked(),
                )
            )
            self.apply_edit(data)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Could not draw", str(exc))

    def run(self, key):
        try:
            self.command(key)
        except Exception as exc:
            if "Unsatisfied sketch constraints" in str(exc):
                for i in range(self.tree.topLevelItemCount()):
                    node = self.tree.topLevelItem(i)
                    if str(exc).startswith(node.text(0) + " (sketch)"):
                        node.setExpanded(True)
                        failed = re.findall(r"#(\d+) ", str(exc))
                        for j in range(node.childCount()):
                            child = node.child(j)
                            identity = child.data(0, Qt.UserRole)
                            if (
                                identity[0] == "constraints"
                                and str(identity[-1] + 1) in failed
                            ):
                                child.setForeground(0, QColor(COLORS["bad"]))
            QMessageBox.warning(self, "Modelling command failed", str(exc))

    def command(self, key):
        p = self.working
        if self.draft and key in self.blocked_in_draft:
            raise ValueError("Apply or cancel the draft first.")
        if key in ("applyDraft", "cancelDraft"):
            if not self.draft:
                return
            if key == "applyDraft":
                self.apply_edit(self.draft_data(), self.project)
            self.draft = None
            self.tail = []
            self.canvas.choose("")
            self.refresh()
            return
        if key == "studies":
            self.studies.show()
            return
        if key == "restore":
            self.refresh()
            return
        if self.rolled and key not in ("fit", "finder", "rollback", "insert"):
            raise ValueError(
                "Viewing an earlier feature. Choose Edit → Show final model first."
            )
        if key in ("insert", "earlier", "later"):
            ids = self.current()
            if not ids or ids[0] != "feature":
                raise ValueError("Select a history feature")
            if key == "insert":
                return self.begin_draft(ids[1], True)
            p.move(ids[1], 1 if key == "later" else -1)
            self.refresh()
            return
        if key == "draft":
            if not self.active:
                raise ValueError("Select a sketch first")
            return self.begin_draft(self.active)
        if key in ("face", "edge", "vertex"):
            self.pick_kind = key
            self.tabs.setCurrentIndex(1)
            self.statusBar().showMessage(
                f"Click a {key} to save a reference. Esc cancels."
            )
            return
        if key == "imported":
            path, _ = QFileDialog.getOpenFileName(
                self, "Import STEP solid", "", "STEP (*.step *.stp *.STEP *.STP)"
            )
            if not path:
                return
            values = ask(
                self,
                "Import solid",
                dict(
                    id=unique([f["id"] for f in p.data["features"]], "Imported"),
                    index="1",
                ),
                "Choose the STEP solid number, starting at 1.",
            )
            if values:
                p.add(
                    "imported",
                    values["id"],
                    index=int(values["index"]),
                    content=imported.embed(path),
                )
                self.refresh()
                self.tabs.setCurrentIndex(1)
            return
        if key in ("suppress", "rollback", "reconstruct"):
            ids = self.current()
            if not ids or ids[0] != "feature":
                raise ValueError("Select a history feature")
            if key == "rollback":
                self.preview.load(cad_tools.meshes(p.rollback(ids[1]).outputs))
                self.tabs.setCurrentIndex(1)
                self.canvas.choose("")
                self.pick_kind = None
                self.rolled = True
                self.statusBar().showMessage(
                    "History at " + ids[1] + " · Edit → Show final model to resume"
                )
                return
            if key == "suppress":
                p.toggle(ids[1])
            else:
                imported.reconstruct(p, ids[1])
            self.refresh()
            return
        if key == "project":
            if not self.active or not p.model.points:
                raise ValueError(
                    "Choose a sketch and create a datum point or vertex pick first"
                )
            segments = {
                name: (".centre", ".rim")
                if name + ".centre" in p.model.points
                else (".start", ".mid", ".end")
                if name + ".mid" in p.model.points
                else (".start", ".end")
                for name, (body, item) in p.model.anchors.items()
                if isinstance(item, b.Edge)
                and item.geom_type in (b.GeomType.LINE, b.GeomType.CIRCLE)
            }
            values = ask(
                self,
                "Project point or edge",
                dict(source=([*p.model.points, *segments], "")),
                "Choose a picked line, circle or arc for linked construction geometry.",
            )
            if values:
                data = p.data
                sketch = next(f for f in data["features"] if f["id"] == self.active)
                source = values["source"]
                projected = sketch.setdefault("projections", {})
                names = []
                for suffix in segments.get(source, ("",)):
                    name = unique(set(sketch["points"]) | set(projected), "ref")
                    names.append(name)
                    projected[name] = source + suffix
                if source in segments:
                    sketch["entities"].append(
                        dict(
                            kind="arc"
                            if len(names) == 3
                            else "circle"
                            if ".centre" in segments[source]
                            else "line",
                            points=names,
                            construction=True,
                        )
                    )
                p.apply(data)
                self.refresh()
                self.tabs.setCurrentIndex(0)
            return
        if key == "finder":
            return self.finder.popup(QCursor.pos())
        if key == "keys":
            if ShortcutDialog(self, self.bindings).exec():
                self.shortcuts()
            return
        if key == "fit":
            return self.tabs.currentWidget().fit()
        if key == "snap":
            self.canvas.snap = self.actions[key].isChecked()
            self.canvas.update()
            return
        if key == "construction":
            return
        if key == "select":
            self.pick_kind = None
            self.canvas.choose("")
            self.statusBar().showMessage(
                "Select a point or double-click history to edit"
            )
            return
        if key in DRAW:
            if not self.active:
                self.command("sketch")
                if not self.active:
                    return
            self.tabs.setCurrentIndex(0)
            self.canvas.choose(key)
            self.statusBar().showMessage(
                key.capitalize()
                + "   ·   "
                + {
                    "circle": "Centre then rim",
                    "slot": "Start centre, end centre, then rim at end",
                    "arc": "Start, through point, end",
                    "polygon": "Click the first point to close",
                    "rectangle": "Opposite corners",
                    "line": "Start and end",
                }[key]
                + "   ·   Esc to finish"
            )
            return
        if key in ("undo", "redo"):
            getattr(p, key)()
            self.refresh()
            return
        if key in ("save", "saveAs"):
            return self.save(key == "saveAs")
        if key == "open":
            name, _ = QFileDialog.getOpenFileName(
                self, "Open project", "", "RealityCAD (*.rcad)"
            )
            if name:
                self.replace_project(name)
            return
        if key == "export":
            name, _ = QFileDialog.getSaveFileName(
                self, "Export", "part.step", "STEP (*.step *.stp)"
            )
            if name:
                p.export(
                    name if name.lower().endswith((".step", ".stp")) else name + ".step"
                )
            return
        if key in ("checkpoint", "restoreRevision"):
            if not self.path and not self.save():
                return
            archive = Archive(self.path)
            if key == "checkpoint":
                name, ok = QInputDialog.getText(self, "Name revision", "Revision name")
                if ok:
                    archive.capture(name, p.data)
                    self.statusBar().showMessage("Revision saved · " + name)
            else:
                labels = list(archive.labels())
                if not labels:
                    raise ValueError("No named revisions for this file")
                name, ok = QInputDialog.getItem(
                    self,
                    "Restore revision",
                    "Replace current model (undoable)",
                    labels,
                    len(labels) - 1,
                    False,
                )
                if ok:
                    archive.restore(name, p)
                    self.refresh()
            return
        if key == "inspect":
            dest = export_snapshot(p, self.folder)
            self.inspectRequested.emit(dest)
            return
        data = p.data
        items = data["features"]
        ids = self.current()
        focus = None
        if key in ("trim", "extend", "mirrorSketch", "offset"):
            if not ids or ids[0] != "entities":
                raise ValueError("Select an entity under the sketch in History")
            sketch = next(f for f in items if f["id"] == ids[1])
            if key in ("trim", "extend"):
                choices = {
                    f"{i + 1} · " + " ".join(e["points"]): i
                    for i, e in enumerate(sketch["entities"])
                    if i != ids[2] and e["kind"] == "line"
                }
                if not choices:
                    raise ValueError("Draw another line to define the boundary")
                options = ask(
                    self,
                    key.capitalize(),
                    dict(boundary=(choices, ""), end=(["Start", "End"], "End")),
                    "Use the intersection with the infinite boundary line.",
                )
                if options:
                    options["boundary"] = choices[options["boundary"]]
            elif key == "offset":
                options = ask(
                    self,
                    "Offset line or circle",
                    dict(distance="1"),
                    "Positive offsets go left along a line or outward from a circle.",
                )
            else:
                options = ask(self, "Mirror entity", dict(axis=(["X", "Y"], "X")))
            if options:
                modify(
                    sketch,
                    ids[2],
                    "mirror" if key == "mirrorSketch" else key,
                    **options,
                )
                self.apply_edit(data)
                self.refresh()
            return
        if key in ("edit", "delete") and not ids:
            raise ValueError("Select an item in the history first")
        if key == "parameter" or (key in ("edit", "delete") and ids[0] == "parameter"):
            if key == "delete":
                p.check_removal("$" + ids[1])
                del data["parameters"][ids[1]]
            else:
                fields = (
                    dict(name="width", expression="10")
                    if key == "parameter"
                    else dict(expression=data["parameters"][ids[1]])
                )
                values = ask(
                    self,
                    "Parameter",
                    fields,
                    "Use named dimensions, arithmetic, pi, sqrt and trigonometric functions.",
                )
                if not values:
                    return
                if key == "parameter" and values["name"] in data["parameters"]:
                    raise ValueError("Parameter already exists")
                data["parameters"][values["name"] if key == "parameter" else ids[1]] = (
                    values["expression"]
                )
        elif key in ("edit", "delete", "constraint"):
            section, name, *indices = (
                ids if key != "constraint" else ("constraints", self.active)
            )
            if name is None:
                raise ValueError("Select a sketch first")
            f = next(f for f in items if f["id"] == name)
            idx = indices[0] if indices else None
            if section == "feature":
                if key == "delete":
                    p.check_removal(name)
                    items.remove(f)
                else:
                    if f["kind"] == "anchor":
                        ref = cad_tools.repick(
                            self,
                            f["body"],
                            p.model.solids[f["body"]],
                            f["reference"]["kind"],
                        )
                        if ref:
                            f["reference"] = ref
                            if "binding_id" in f:
                                f["binding_id"] = uuid4().hex
                            self.apply_edit(data)
                            self.refresh()
                        return
                    if f["kind"] == "imported":
                        raise ValueError(
                            "Choose Finish → Recognize stock and bores or pick a face to offset."
                        )
                    values = feature_form(self, f["kind"], f)
                    if not values:
                        return
                    f.update(values)
            elif section == "point":
                if idx in f.get("derived", {}):
                    if key != "delete":
                        raise ValueError("Edit the source points of this linked point")
                    del f["derived"][idx]
                    self.apply_edit(data)
                    self.refresh()
                    return
                if idx in f.get("projections", {}):
                    if key != "delete":
                        raise ValueError("Edit the projected source in History")
                    del f["projections"][idx]
                    p.apply(data)
                    self.refresh()
                    return
                free = f.setdefault("free", [])
                if key == "delete":
                    del f["points"][idx]
                    if idx in free:
                        free.remove(idx)
                else:
                    x, y = f["points"][idx]
                    values = ask(
                        self,
                        idx,
                        dict(x=x, y=y, free=idx in free),
                        "Free points use X and Y as starting values. Fixed points follow their expressions.",
                    )
                    if not values:
                        return
                    f["points"][idx] = [values["x"], values["y"]]
                    if values["free"] and idx not in free:
                        free.append(idx)
                    elif not values["free"] and idx in free:
                        free.remove(idx)
            elif key == "delete":
                del f[section][idx]
            elif section == "constraints":
                rules = f.setdefault(section, [])
                old = rules[idx] if indices else {}
                values = ask(
                    self,
                    "Constraint",
                    dict(
                        kind=(RULES, old.get("kind", "distance")),
                        points=" ".join(
                            old.get(
                                "points", self.canvas.picked or list(f["points"])[:2]
                            )
                        ),
                        value=old.get("value", "10"),
                        release_last_point=not indices,
                    ),
                    "Pick points before opening this dialog or enter their IDs. Tangent uses line then centre and rim. Symmetry uses point pair then axis. Concentric uses two centres. Angle is in degrees.",
                )
                if not values:
                    return
                names = values["points"].split()
                rule = dict(kind=values["kind"], points=names)
                if RULES[rule["kind"]][1]:
                    rule["value"] = values["value"]
                if (
                    values["release_last_point"]
                    and names
                    and names[-1] not in f.get("derived", {})
                    and names[-1] not in f.get("projections", {})
                    and names[-1] not in f.setdefault("free", [])
                ):
                    f["free"].append(names[-1])
                if indices:
                    rules[idx] = rule
                else:
                    rules.append(rule)
            else:
                e = f[section][idx]
                values = ask(
                    self,
                    e["kind"],
                    dict(
                        points=" ".join(e["points"]),
                        construction=e.get("construction", False),
                    ),
                )
                if not values:
                    return
                e.update(
                    points=values["points"].split(), construction=values["construction"]
                )
        else:
            feature = feature_form(self, key)
            if not feature:
                return
            items.append(feature)
            focus = feature
        self.apply_edit(data)
        if focus:
            self.canvas.choose("")
            if key == "sketch":
                self.active = focus["id"]
            self.tabs.setCurrentIndex(int(key not in ("sketch", "plane")))
        self.refresh()

    def save(self, choose=False):
        if self.draft:
            raise ValueError("Apply or cancel the draft first.")
        path = self.path
        if choose or path is None:
            name, _ = QFileDialog.getSaveFileName(
                self, "Save project", str(path or "part.rcad"), "RealityCAD (*.rcad)"
            )
            if not name:
                return False
            path = Path(name if name.endswith(".rcad") else name + ".rcad")
        if path.resolve() == self.recovery.resolve():
            raise ValueError("Choose a permanent project location")
        self.project.save(path)
        self.path = path
        self.studies.remember()
        self.saved = self.project.data
        self.recovery.unlink(missing_ok=True)
        self.refresh()
        return True

    def leave(self):
        if self.draft:
            if (
                QMessageBox.question(
                    self.window(),
                    "Unsaved draft",
                    "Discard the current draft?",
                    QMessageBox.Discard | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Discard
            ):
                return False
            self.command("cancelDraft")
        if self.studies.job:
            QMessageBox.warning(
                self.window(),
                "Study running",
                "Wait for the running study to finish before closing the project.",
            )
            return False
        if self.project.data != self.saved:
            result = QMessageBox.question(
                self.window(),
                "Unsaved project",
                "Save changes before leaving?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Save,
            )
            if result == QMessageBox.Cancel:
                return False
            if result == QMessageBox.Save and not self.save():
                return False
        self.recovery.unlink(missing_ok=True)
        return True

    def closeEvent(self, event):
        try:
            if self.leave():
                if hasattr(self, "recovery_lock"):
                    self.recovery_lock.unlock()
                self.closed.emit()
                event.accept()
                return
        except Exception as exc:
            QMessageBox.warning(self, "Save failed", str(exc))
        event.ignore()
