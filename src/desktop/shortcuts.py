"""One editable key combination per command, scoped to the workspace or Finder."""

import json
from pathlib import Path
import re

from PySide6.QtCore import QIODevice, QSaveFile, QSignalBlocker, QStandardPaths, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from .commands import GROUPS
from .theme import icon


def preferences_path():
    root = QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation)
    return Path(root) / "RealityCAD" / "shortcuts.json"


class Bindings:
    def __init__(self, actions, menus, groups=GROUPS):
        self.path = preferences_path()
        self.reserved = {
            QKeySequence.mnemonic(a.text()).toString() for a in menus.actions()
        }
        self.defaults = {}
        self.labels = {}
        for key, action in actions.items():
            self.defaults[key] = action.shortcut().toString()
            self.labels[key] = (
                action.text().replace("&&", "&"),
                action.property("section"),
            )
        for group, _, letter, tools in groups:
            self.defaults[f"tile.{group}"] = "Alt+Shift+" + letter
            self.labels[f"tile.{group}"] = (group, "Finder tiles")
            for key, hint in tools:
                name = f"tool.{group}.{key}"
                self.defaults[name] = hint
                self.labels[name] = (self.labels[key][0], "Finder › " + group)
        self.current = self.defaults.copy()

    def validate(self, values):
        seen = {}
        for key, (title, section) in self.labels.items():
            value = values[key]
            if value == "":
                continue
            if not isinstance(value, str):
                raise ValueError(f"Invalid shortcut for {title}")
            seq = QKeySequence(value)
            if seq.count() != 1 or seq.toString() != value:
                raise ValueError(f"Invalid shortcut for {title}")
            if key.startswith("tile."):
                if not re.fullmatch(r"Alt\+Shift\+[A-Z]", value):
                    raise ValueError(f"{title} needs Alt+Shift plus a letter.")
                scope = section
            elif key.startswith("tool."):
                if not re.fullmatch("[A-Z]", value):
                    raise ValueError(f"{section} needs a single letter for {title}.")
                scope = section
            else:
                if value in self.reserved:
                    raise ValueError(
                        f"{value} opens a menu. Choose another shortcut for {title}."
                    )
                scope = "workspace"
            if (scope, value) in seen:
                raise ValueError(
                    f"{value} is assigned to both {seen[scope, value]} and {title} ({section})."
                )
            seen[scope, value] = f"{title} ({section})"

    def load(self):
        if self.path.exists():
            overrides = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(overrides, dict):
                raise ValueError("Invalid shortcut file")
            values = {k: overrides.get(k, v) for k, v in self.defaults.items()}
            # Previously tile bindings shared Alt with the result keys.
            for key, value in values.items():
                if (
                    key.startswith("tile.")
                    and isinstance(value, str)
                    and re.fullmatch(r"Alt\+[A-Z]", value)
                ):
                    values[key] = "Alt+Shift+" + value[-1]
            self.validate(values)
            self.current = values

    def save(self, values):
        self.validate(values)
        data = json.dumps(
            {k: v for k, v in values.items() if self.defaults[k] != v}, indent=2
        ).encode()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = QSaveFile(str(self.path))
        if (
            not file.open(QIODevice.WriteOnly)
            or file.write(data) != len(data)
            or not file.commit()
        ):
            raise OSError(file.errorString())
        self.current = values.copy()


class ShortcutDialog(QDialog):
    def __init__(self, parent, bindings):
        super().__init__(parent, objectName="shortcuts")
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(690, 590)
        self.bindings = bindings
        self.draft = bindings.current.copy()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        self.search = QLineEdit(placeholderText="Find a command, context or shortcut…")
        self.search.addAction(icon("Search"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.listing = QTreeWidget()
        self.listing.setRootIsDecorated(False)
        self.listing.setHeaderLabels(["Command", "Context", "Shortcut"])
        self.listing.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.listing.setColumnWidth(1, 175)
        self.listing.setColumnWidth(2, 160)
        self.rows = {}
        for key, (name, section) in bindings.labels.items():
            row = QTreeWidgetItem(self.listing, [name, section])
            row.setData(0, Qt.UserRole, key)
            self.rows[key] = row
        layout.addWidget(self.listing, 1)
        self.prompt = QLabel()
        layout.addWidget(self.prompt)
        line = QHBoxLayout()
        layout.addLayout(line)
        self.capture = QKeySequenceEdit()
        self.capture.setMaximumSequenceLength(1)
        self.capture.setAccessibleName("New shortcut")
        line.addWidget(self.capture, 1)

        def button(line, label, callback):
            control = QPushButton(label)
            control.setAutoDefault(False)
            control.clicked.connect(callback)
            line.addWidget(control)
            return control

        self.clear = button(line, "Clear", lambda: self.change(""))
        self.restore = button(
            line, "Restore default", lambda: self.change(bindings.defaults[self.key])
        )
        self.error = QLabel(objectName="shortcutError")
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.PlainText)
        layout.addWidget(self.error)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        button(footer, "Reset all", self.reset_all)
        footer.addStretch()
        button(footer, "Cancel", self.reject)
        self.save = button(footer, "Save", self.accept)
        self.save.setObjectName("run")
        self.search.textChanged.connect(self.filter)
        self.listing.currentItemChanged.connect(self.select)
        self.listing.itemDoubleClicked.connect(lambda *_: self.capture.setFocus())
        self.capture.keySequenceChanged.connect(lambda seq: self.change(seq.toString()))
        self.listing.setCurrentItem(self.listing.topLevelItem(0))
        self.refresh()

    def filter(self, text):
        first = None
        for row in self.rows.values():
            match = (
                text.strip().casefold()
                in " ".join(row.text(i) for i in range(3)).casefold()
            )
            row.setHidden(not match)
            if match and first is None:
                first = row
        self.listing.setCurrentItem(first)

    def select(self, row, previous):
        self.key = row.data(0, Qt.UserRole) if row else None
        for widget in (self.capture, self.clear, self.restore):
            widget.setEnabled(row is not None)
        if row:
            kind = (
                "Alt + Shift + a letter"
                if self.key.startswith("tile.")
                else "one letter (use Left Alt in Finder)"
                if self.key.startswith("tool.")
                else "a key combination"
            )
            self.prompt.setText(f"{row.text(0)}   ·   Click below and press {kind}")
        else:
            self.prompt.setText("No matching commands")
        with QSignalBlocker(self.capture):
            self.capture.setKeySequence(QKeySequence(self.draft.get(self.key, "")))

    def change(self, value):
        self.draft[self.key] = value
        self.refresh()

    def reset_all(self):
        self.draft = self.bindings.defaults.copy()
        self.refresh()

    def refresh(self):
        for key, row in self.rows.items():
            row.setText(2, self.draft[key] or "—")
        self.select(self.listing.currentItem(), None)
        try:
            self.bindings.validate(self.draft)
        except ValueError as exc:
            self.error.setText(str(exc))
        else:
            self.error.clear()
        self.save.setEnabled(not self.error.text())

    def accept(self):
        try:
            self.bindings.save(self.draft)
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))
            return
        super().accept()
