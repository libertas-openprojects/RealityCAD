"""Edit scalar scenario inputs without changing keys, structure or imported evidence."""

from copy import deepcopy
from math import isfinite

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)


def inputs(data, path=()):
    if isinstance(data, dict):
        for key, value in data.items():
            if key in {"sha256", "model_sha256", "csv"} or (
                not path and key in {"version", "static"}
            ):
                continue
            yield from inputs(value, path + (key,))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            yield from inputs(value, path + (i,))
    elif type(data) in (str, int, float, bool):
        yield path, data


def parse(value, original):
    if type(original) is bool:
        if value.lower() not in ("true", "false"):
            raise ValueError("Enter true or false")
        return value.lower() == "true"
    if type(original) is str:
        return value
    try:
        # Many real-valued template parameters happen to have integer literals.
        if type(original) is int:
            try:
                return int(value)
            except ValueError:
                pass
        result = float(value)
        if isfinite(result):
            return result
    except (ValueError, OverflowError):
        pass
    raise ValueError("Enter a finite number")


class Parameters(QDialog):
    def __init__(self, parent, doc):
        super().__init__(parent)
        self.doc = deepcopy(doc)
        self.rows = list(inputs(doc))
        self.setWindowTitle("Scenario parameters")
        self.resize(820, 550)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by study, part or parameter")
        layout.addWidget(self.search)
        self.table = QTableWidget(len(self.rows), 3)
        self.table.setHorizontalHeaderLabels(["Study and group", "Parameter", "Value"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setAlternatingRowColors(True)
        for i, (path, value) in enumerate(self.rows):
            j = len(path) - 1
            while j and isinstance(path[j], int):
                j -= 1
            group = " › ".join(map(str, path[:j]))
            key = str(path[j]) + "".join(f"[{n}]" for n in path[j + 1 :])
            for k, text in enumerate((group, key, str(value))):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if k != 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(i, k, item)
        layout.addWidget(self.table)
        self.message = QLabel(
            "Double-click a value to edit it. Run the scenario to check units and limits."
            if self.rows
            else "Insert a study or open a scenario to edit its parameters."
        )
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.search.textChanged.connect(self.filter)

    def filter(self, text):
        for row, (path, _) in enumerate(self.rows):
            self.table.setRowHidden(
                row, text.casefold() not in " ".join(map(str, path)).casefold()
            )

    def accept(self):
        candidate = deepcopy(self.doc)
        for i, (path, original) in enumerate(self.rows):
            text = self.table.item(i, 2).text()
            if text == str(original):
                continue
            node = candidate
            for key in path[:-1]:
                node = node[key]
            try:
                node[path[-1]] = parse(text, original)
            except ValueError as exc:
                self.search.clear()
                self.table.setCurrentCell(i, 2)
                self.message.setText(str(exc))
                return
        self.doc = candidate
        super().accept()
