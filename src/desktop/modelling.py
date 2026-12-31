"""Parametric modelling workspace. Keep authored data independent of Qt widgets."""

from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
)

from src.cad.features import SIDES, side
from src.cad.project import Project
from src.cad.sketch import RULES

from .drafting import Canvas
from .finder import Finder
from .shortcuts import Bindings, ShortcutDialog
from .theme import icon, stylesheet
from .view import View

GROUPS = (
    (
        "Sketch",
        "DraftingCompass",
        "S",
        (
            ("sketch", "N"),
            ("line", "L"),
            ("rectangle", "R"),
            ("circle", "C"),
            ("arc", "A"),
            ("polygon", "P"),
        ),
    ),
    (
        "Solid",
        "Box",
        "B",
        (("extrude", "E"), ("revolve", "R"), ("sweep", "S"), ("loft", "L")),
    ),
    ("Finish", "Radius", "F", (("fillet", "F"), ("chamfer", "C"), ("shell", "S"))),
    ("Boolean", "Boxes", "O", (("union", "U"), ("cut", "C"), ("intersect", "I"))),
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
        ),
    ),
    (
        "Reference",
        "Axis3d",
        "R",
        (("plane", "P"), ("constraint", "C"), ("construction", "G"), ("snap", "S")),
    ),
    (
        "View",
        "View",
        "V",
        (("select", "S"), ("fit", "F"), ("finder", "T"), ("keys", "K")),
    ),
    (
        "File",
        "FolderOpen",
        "D",
        (
            ("open", "O"),
            ("save", "S"),
            ("saveAs", "A"),
            ("export", "E"),
            ("inspect", "I"),
        ),
    ),
)
NAMES = {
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
    "open": "Open project…",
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
DRAW = ("line", "rectangle", "arc", "circle", "polygon")


def ask(owner, title, fields, hint=""):
    """String defaults, checkboxes and (options, selected) combos."""
    dialog = QDialog(owner)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(360)
    layout = QFormLayout(dialog)
    reads = {}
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
        w.setObjectName(key)
        layout.addRow(key.replace("_", " ").capitalize(), w)
    if hint:
        label = QLabel(hint)
        label.setWordWrap(True)
        layout.addRow(label)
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
    m = owner.project.model
    keys = list(m.solids)
    bodies = list(reversed(m.outputs)) + [k for k in keys if k not in m.outputs]
    sketches = list(m.sketches)
    planes = list(m.planes)
    if kind in ("plane", "sketch"):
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
        "sketch": dict(plane=(planes, "XY")),
        "plane": dict(base=(planes, "XY"), offset="10", rotation="0 0 0"),
        "extrude": dict(sketch=sk, depth="10"),
        "revolve": dict(sketch=sk, axis=("XYZ", "Z"), angle="360"),
        "sweep": dict(sketch=sk, path=(sketches, "")),
        "loft": dict(sections=" ".join(sketches)),
        "shell": dict(body=body, opening=(SIDES, "Z+"), thickness="1"),
        "fillet": dict(body=body, edges="Z+", size="1"),
        "chamfer": dict(body=body, edges="Z+", size="1"),
    }.get(kind, dict(body=body, tool=(bodies, bodies[1] if len(bodies) > 1 else "")))
    if old:
        for key, v in fields.items():
            value = old.get(key, v)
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
                [f["id"] for f in owner.project.data["features"]], kind.capitalize()
            ),
            **fields,
        }
    for v in fields.values():
        if isinstance(v, tuple) and not v[0]:
            raise ValueError("Create the required sketch or solid first")
    hint = "Lengths in mm. Enter a number, parameter or expression."
    if "edges" in fields:
        hint += " Enter a face such as Z+ for its perimeter or two faces such as Z+ X+ for their shared edge."
    if kind == "plane":
        hint += (
            " Rotation uses three space-separated angles in degrees about local X Y Z."
        )
    if kind == "loft":
        hint = "Enter sketch IDs separated by spaces, in loft order."
    if kind == "revolve":
        hint = "Choose a global axis and angle in degrees."
    values = ask(owner, kind.capitalize(), fields, hint)
    if values:
        for key in ("sections", "rotation"):
            if key in values:
                values[key] = values[key].split()
        if kind == "plane" and len(values["rotation"]) != 3:
            raise ValueError("Enter three rotation angles")
        if kind == "sketch" and not old:
            values.update(points={}, entities=[], constraints=[], free=[])
        return dict(old or {"kind": kind}, **values)


class Modeller(QMainWindow):
    def __init__(self, owner, folder, path=None):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowModality(Qt.WindowModal)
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
        self.saved = self.project.data
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["History", "Value / type"])
        self.tree.setColumnWidth(0, 156)
        self.tree.itemDoubleClicked.connect(lambda *_: self.run("edit"))
        self.tree.itemClicked.connect(self.focus_item)
        self.canvas = Canvas()
        self.canvas.drawn.connect(self.draw)
        self.canvas.selected.connect(self.select_point)
        self.canvas.moved.connect(self.move_point)
        self.preview = View()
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
            menu = self.menuBar().addMenu(name)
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
                    "constraint",
                    "fit",
                    "inspect",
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
                ],
            ),
        ]:
            bar = self.addToolBar(title)
            bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
            for key in keys:
                bar.addAction(self.actions[key])
            self.addToolBarBreak()
        self.finder = Finder(self, self.actions, GROUPS)
        self.canvas.finder.connect(self.finder.popup)
        self.preview.finder.connect(self.finder.popup)
        self.bindings = Bindings(self.actions, self.menuBar(), GROUPS)
        self.bindings.path = self.bindings.path.with_name("modelling-shortcuts.json")
        try:
            self.bindings.load()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Using default shortcuts", str(exc))
        self.shortcuts()
        self.refresh()
        if self.project.model.outputs:
            self.tabs.setCurrentIndex(1)

    def shortcuts(self):
        for key, action in self.actions.items():
            action.setShortcut(self.bindings.current[key])
        self.finder.set_shortcuts(self.bindings.current)

    def row(self, parent, label, value, *identity):
        item = QTreeWidgetItem(parent, [label, str(value)])
        item.setData(0, Qt.UserRole, identity)
        return item

    def refresh(self):
        m = self.project.model
        data = self.project.data
        self.setWindowTitle(
            ("* " if data != self.saved else "")
            + (self.path.name if self.path else "Untitled")
            + "   ·   RealityCAD Modeller"
        )
        self.actions["undo"].setEnabled(bool(self.project.past))
        self.actions["redo"].setEnabled(bool(self.project.future))
        for k in ("export", "inspect"):
            self.actions[k].setEnabled(bool(m.outputs))
        self.tree.clear()
        group = self.row(self.tree, "Parameters", "mm / degrees")
        for k, expr in data["parameters"].items():
            self.row(group, k, f"{expr} = {m.number.values[k]:g}", "parameter", k)
        group.setExpanded(True)
        if self.active not in m.sketches:
            self.active = next(reversed(m.sketches), None)
        for f in data["features"]:
            key = f["id"]
            node = self.row(self.tree, key, f["kind"], "feature", key)
            if key not in m.sketches:
                continue
            profile = m.sketches[key]
            node.setText(1, f"{f['plane']} · {profile.dof} free DOF")
            for pt, xy in profile.points.items():
                self.row(node, pt, ", ".join(f"{n:.5g}" for n in xy), "point", key, pt)
            for section in ("entities", "constraints"):
                for i, e in enumerate(f.get(section, [])):
                    self.row(
                        node,
                        ("↳ " if e.get("construction") else "") + e["kind"],
                        " ".join(e["points"]) + " " + str(e.get("value", "")),
                        section,
                        key,
                        i,
                    )
            node.setExpanded(key == self.active)
        self.load_sketch()
        meshes = []
        for key, solid in m.outputs.items():
            vertices, triangles = solid.tessellate(0.05)
            meshes.append(
                dict(id=key, xyz=[tuple(v) for v in vertices], indices=triangles)
            )
        self.preview.load(meshes)
        self.statusBar().showMessage(
            f"{self.canvas.tool.capitalize()} active   ·   Esc to select or drag points"
            if self.canvas.tool
            else "Double-click history to edit   ·   Right-click for tools   ·   Middle-drag to pan"
            if self.active
            else "Choose New sketch to start drawing"
        )
        self.coords.setText(
            f"{len(meshes)} solids   ·   {sum(s.volume for s in m.outputs.values()):.6g} mm³"
        )

    def current(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) if item else ()

    def focus_item(self, item, *_):
        ids = item.data(0, Qt.UserRole)
        if len(ids) < 2 or ids[0] == "parameter":
            return
        if ids[1] in self.project.model.sketches:
            self.active = ids[1]
            self.load_sketch()
            self.tabs.setCurrentIndex(0)
        elif ids[1] in self.project.model.solids:
            self.tabs.setCurrentIndex(1)

    def select_point(self, key):
        for item in self.tree.findItems(key, Qt.MatchExactly | Qt.MatchRecursive):
            if item.data(0, Qt.UserRole) == ("point", self.active, key):
                self.tree.setCurrentItem(item)
                return

    def load_sketch(self):
        spec = next(
            (f for f in self.project.data["features"] if f["id"] == self.active), None
        )
        self.canvas.load(spec, self.project.model.sketches.get(self.active))
        self.tabs.setTabText(0, "Sketch   ·   " + (self.active or "New"))

    def move_point(self, key, xy):
        data = self.project.data
        sketch = next(f for f in data["features"] if f["id"] == self.active)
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
            self.project.apply(data)
            self.refresh()
        except Exception as exc:
            self.statusBar().showMessage(f"Point unchanged · {exc}")

    def draw(self, kind, points):
        try:
            data = self.project.data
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
            self.project.apply(data)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Could not draw", str(exc))

    def run(self, key):
        try:
            self.command(key)
        except Exception as exc:
            QMessageBox.warning(self, "Modelling command failed", str(exc))

    def command(self, key):
        p = self.project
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
                if Path(name).resolve() == self.recovery.resolve():
                    raise ValueError(
                        "This is the live recovery file. Open a saved project instead."
                    )
                other = Project.open(name, self.recovery)
                if self.leave():
                    self.path = Path(name)
                    self.project = other
                    self.saved = other.data
                    self.canvas.choose("")
                    self.refresh()
                    self.tabs.setCurrentIndex(int(bool(other.model.outputs)))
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
        if key == "inspect":
            dest = self.folder / (uuid4().hex + ".step")
            p.export(dest)
            owner = self.parent()
            if self.close():
                owner.load(dest)
            return
        data = p.data
        items = data["features"]
        ids = self.current()
        focus = None
        if key in ("edit", "delete") and not ids:
            raise ValueError("Select an item in the history first")
        if key == "parameter" or (key in ("edit", "delete") and ids[0] == "parameter"):
            if key == "delete":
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
                    items.remove(f)
                else:
                    values = feature_form(self, f["kind"], f)
                    if not values:
                        return
                    f.update(values)
            elif section == "point":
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
                        points=" ".join(old.get("points", list(f["points"])[:2])),
                        value=old.get("value", "10"),
                        release_last_point=not indices,
                    ),
                    "Enter two point IDs or two pairs for parallel, perpendicular and equal. Angle uses degrees from +X. Distance, dx and dy use mm.",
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
        p.apply(data)
        if focus:
            self.canvas.choose("")
            if key == "sketch":
                self.active = focus["id"]
            self.tabs.setCurrentIndex(int(key not in ("sketch", "plane")))
        self.refresh()

    def save(self, choose=False):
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
        self.saved = self.project.data
        self.recovery.unlink(missing_ok=True)
        self.refresh()
        return True

    def leave(self):
        if self.project.data != self.saved:
            result = QMessageBox.question(
                self,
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
                event.accept()
                return
        except Exception as exc:
            QMessageBox.warning(self, "Save failed", str(exc))
        event.ignore()
