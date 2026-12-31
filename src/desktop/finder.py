"""Cursor-local command groups, keyboard navigation and global tool search."""

from math import ceil, cos, pi, sin, sqrt
from string import ascii_uppercase

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .commands import GROUPS
from .theme import COLORS, SIZE, icon


def shadow(widget):
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(16)
    effect.setOffset(0, 4)
    widget.setGraphicsEffect(effect)


class Finder(QWidget):
    def __init__(self, owner, actions, groups=GROUPS):
        super().__init__(owner, objectName="overlay")
        self.hide()
        self.actions = actions
        self.tiles = []
        self.right_alt = False
        self.row_keys = {}
        self.catalogue = groups
        self.group = next((i for i, g in enumerate(groups) if g[0] == "Measure"), 0)
        self.setFocusPolicy(Qt.StrongFocus)
        self.pool = []
        self.focus_label = QLabel(self, objectName="ringTitle")
        self.focus_label.setAlignment(Qt.AlignCenter)
        self.focus_label.setWordWrap(True)
        self.focus_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.focus_label.hide()
        self.panel = QFrame(self, objectName="flyout")
        shadow(self.panel)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(10, 9, 10, 9)
        self.heading = QLabel()
        self.search = QLineEdit(placeholderText="Search tools…")
        self.search.setAccessibleName("Search tools")
        self.search.addAction(icon("Search"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.results = QListWidget()
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setMouseTracking(True)
        self.results.itemEntered.connect(self.hover)
        self.results.itemClicked.connect(self.execute)
        self.search.textChanged.connect(self.filter)
        for item in (self.heading, self.search, self.results):
            layout.addWidget(item)
        for item in (self, self.search, self.results):
            item.installEventFilter(self)

    def set_shortcuts(self, keys):
        self.groups = []
        for name, symbol, _, tools in self.catalogue:
            letter = keys[f"tile.{name}"].split("+")[-1]
            entries = [(key, keys[f"tool.{name}.{key}"]) for key, _ in tools]
            self.groups.append((name, symbol, letter, entries))
        if self.isVisible():
            self.filter(self.search.text())

    def make_tile(self, index):
        tile = QToolButton(self, objectName="tile")
        tile.setFocusPolicy(Qt.NoFocus)
        tile.clicked.connect(lambda checked=False: self.activate_tile(index))
        tile.installEventFilter(self)
        for label in (
            QLabel(tile, objectName="key"),
            QLabel(tile, objectName="ringCaption"),
        ):
            label.setAlignment(Qt.AlignCenter)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        size = SIZE["tile"]
        tile.findChild(QLabel, "ringCaption").setGeometry(2, size - 21, size - 4, 17)
        shadow(tile)
        return tile

    def populate_ring(self, tools):
        searching = bool(self.search.text())
        count = len(tools) if searching else len(self.groups)
        while len(self.pool) < count:
            self.pool.append(self.make_tile(len(self.pool)))
        for tile in self.pool[count:]:
            tile.hide()
        self.tiles = self.pool[:count]
        self.focus_label.hide()
        for i, tile in enumerate(self.tiles):
            if searching:
                key, letter = tools[i]
                action = self.actions[key]
                name = action.text().replace("&&", "&")
                image = action.icon()
                enabled = action.isEnabled()
                shortcut = "Left Alt + " + letter if enabled and letter else ""
            else:
                name, symbol, letter, _ = self.groups[i]
                image = icon(symbol)
                enabled = True
                shortcut = "Alt+Shift+" + letter if letter else ""
            tile.setAccessibleName(name)
            tile.setToolTip(f"{name}  ·  {shortcut}" if shortcut else name)
            tile.setIcon(image)
            tile.setIconSize(QSize(21, 21) if searching else QSize(26, 26))
            tile.setCheckable(not searching)
            tile.setChecked(not searching and i == self.group)
            tile.setEnabled(enabled)
            label = tile.findChild(QLabel, "key")
            width = 17 if searching else 32
            label.setGeometry(SIZE["tile"] - width - 3, 3, width, 16)
            label.setText(letter if searching else "⇧" + letter)
            label.setVisible(bool(shortcut))
            caption = tile.findChild(QLabel, "ringCaption")
            caption.setText(
                caption.fontMetrics().elidedText(name, Qt.ElideRight, caption.width())
            )
            caption.setVisible(searching)
            tile.show()
        self.position()

    def activate_tile(self, index):
        if self.search.text():
            self.execute(self.results.item(index))
        else:
            self.choose(index)

    def popup(self, point):
        self.setGeometry(self.parent().rect())
        self.right_alt = False
        self.anchor = self.mapFromGlobal(point)
        self.show()
        self.raise_()
        self.choose(self.group)

    def position(self):
        tile, radius, width = SIZE["tile"], SIZE["radius"], SIZE["flyout"]
        # Inscribe each square button in a circle for larger result sets.
        count = len(self.tiles)
        if count > 8:
            radius = max(radius, ceil((sqrt(2) * tile + 4) / (2 * sin(pi / count))))
        self.radius = radius
        reach = radius + tile // 2
        height = 88 + 34 * min(6, max(1, self.results.count()))
        # Flip the flyout on the right half of the canvas before clamping the hub.
        right = self.anchor.x() < self.width() / 2
        extra = 12 + width
        x = max(
            reach + 10 + (0 if right else extra),
            min(self.anchor.x(), self.width() - reach - 10 - (extra if right else 0)),
        )
        y = max(reach + 12, min(self.anchor.y(), self.height() - reach - 12))
        self.hub = QPoint(x, y)
        self.focus_label.setGeometry(x - 58, y - 32, 116, 64)
        self.update()
        for i, button in enumerate(self.tiles):
            angle = 2 * pi * i / len(self.tiles)
            button.setGeometry(
                round(x + radius * sin(angle)) - tile // 2,
                round(y - radius * cos(angle)) - tile // 2,
                tile,
                tile,
            )
        self.panel.setGeometry(
            x + reach + 12 if right else x - reach - extra,
            max(6, min(y - height // 2, self.height() - height - 6)),
            width,
            height,
        )

    def paintEvent(self, event):
        if not hasattr(self, "hub"):
            return
        painter = QPainter(self)
        radius = self.radius + SIZE["tile"] * 0.8
        wash = QRadialGradient(self.hub, radius)
        tint = QColor(COLORS["panel"])
        tint.setAlpha(25)
        wash.setColorAt(0, tint)
        tint.setAlpha(65)
        wash.setColorAt(0.65, tint)
        wash.setColorAt(1, Qt.transparent)
        painter.fillRect(self.rect(), wash)
        painter.end()

    def choose(self, index):
        self.group = index
        if self.search.text():
            self.search.clear()
        else:
            self.filter("")
        self.search.setFocus()

    def matches(self, query):
        # Prefer the active group's bindings. Reserve them before allocating
        # temporary letters for collisions and actions without a tile.
        preferred = {}
        for group in [self.groups[self.group], *self.groups]:
            for key, hint in group[3]:
                preferred.setdefault(key, hint)
        keys = sorted(
            (
                key
                for key, action in self.actions.items()
                if key != "finder"
                and action.text().replace("&&", "&").casefold().startswith(query)
            ),
            key=lambda key: self.actions[key].text().casefold(),
        )
        assigned = {}
        available = set(ascii_uppercase)
        active = dict(self.groups[self.group][3])
        for key in sorted(keys, key=lambda key: key not in active):
            hint = preferred.get(key)
            if hint in available and self.actions[key].isEnabled():
                assigned[key] = hint
                available.remove(hint)
        for key in keys:
            if (
                key not in assigned
                and preferred.get(key) != ""
                and self.actions[key].isEnabled()
            ):
                for letter in self.actions[key].text().upper() + ascii_uppercase:
                    if letter in available:
                        assigned[key] = letter
                        available.remove(letter)
                        break
        return [(key, assigned.get(key, "")) for key in keys]

    def filter(self, text):
        query = text.casefold()
        name, _, _, tools = self.groups[self.group]
        if query:
            tools = self.matches(query)
        title = "Search" if query else name
        self.heading.setText(f"{title}    ·    Left Alt + key")
        self.row_keys.clear()
        self.results.clear()
        for key, hint in tools:
            action = self.actions[key]
            row = QListWidgetItem(action.icon(), action.text(), self.results)
            row.setData(Qt.UserRole, key)
            row.setToolTip(action.toolTip())
            if hint and action.isEnabled():
                self.row_keys[hint] = row
                tag = QLabel(hint, objectName="key")
                tag.setAlignment(Qt.AlignCenter)
                tag.setAttribute(Qt.WA_TransparentForMouseEvents)
                tag.setFixedSize(21, 19)
                wrapper = QWidget()
                layout = QVBoxLayout(wrapper)
                layout.setContentsMargins(0, 0, 7, 0)
                layout.addWidget(tag, alignment=Qt.AlignRight | Qt.AlignVCenter)
                wrapper.setAttribute(Qt.WA_TransparentForMouseEvents)
                self.results.setItemWidget(row, wrapper)
            if not action.isEnabled():
                row.setFlags(Qt.NoItemFlags)
            elif not self.results.currentItem():
                self.results.setCurrentItem(row)
        if not tools:
            row = QListWidgetItem("No matching tools", self.results)
            row.setFlags(Qt.NoItemFlags)
        self.populate_ring(tools)

    def hover(self, row):
        if row.flags() & Qt.ItemIsEnabled:
            self.results.setCurrentItem(row)

    def execute(self, row):
        if row and row.flags() & Qt.ItemIsEnabled:
            action = self.actions[row.data(Qt.UserRole)]
            self.dismiss()
            QTimer.singleShot(0, action.trigger)

    def highlight_keys(self, held):
        for label in self.findChildren(QLabel, "key"):
            if not held or (
                label.isVisible()
                and (self.search.text() or label.parentWidget() not in self.tiles)
            ):
                label.setProperty("altHeld", held)
                label.style().unpolish(label)
                label.style().polish(label)
                label.update()

    def dismiss(self):
        self.highlight_keys(False)
        self.hide()
        self.parent().setFocus()

    def mousePressEvent(self, event):
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.dismiss()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Enter and obj in self.tiles:
            self.focus_label.setText(obj.accessibleName())
            self.focus_label.show()
            if self.search.text():
                self.hover(self.results.item(self.tiles.index(obj)))
        elif event.type() == QEvent.Leave and obj in self.tiles:
            self.focus_label.hide()
        if event.type() == QEvent.ShortcutOverride:
            event.accept()
            return True
        if event.type() in (QEvent.KeyPress, QEvent.KeyRelease) and event.key() in (
            Qt.Key_Alt,
            Qt.Key_AltGr,
        ):
            # Qt usually reports both Alt keys as AltModifier. Exclude AltGr
            # and native right Alt where the platform identifies the side.
            self.right_alt = event.type() == QEvent.KeyPress and (
                event.key() == Qt.Key_AltGr
                or event.nativeVirtualKey() in (0xFFEA, 0xA5, 0x3D)
            )
            self.highlight_keys(event.type() == QEvent.KeyPress and not self.right_alt)
            return True
        if event.type() != QEvent.KeyPress:
            return False
        key = event.key()
        letter = chr(key) if Qt.Key_A <= key <= Qt.Key_Z else ""
        if key == Qt.Key_Escape:
            self.dismiss()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.execute(self.results.currentItem())
        elif key in (Qt.Key_Down, Qt.Key_Up):
            delta = 1 if key == Qt.Key_Down else -1
            for i in range(1, self.results.count() + 1):
                n = (self.results.currentRow() + i * delta) % self.results.count()
                if self.results.item(n).flags() & Qt.ItemIsEnabled:
                    self.results.setCurrentRow(n)
                    break
        elif event.modifiers() & Qt.AltModifier:
            if self.right_alt or event.modifiers() & (
                Qt.ControlModifier | Qt.GroupSwitchModifier | Qt.MetaModifier
            ):
                return False
            if event.isAutoRepeat():
                return True
            category = bool(event.modifiers() & Qt.ShiftModifier)
            if not category and letter in self.row_keys:
                self.execute(self.row_keys[letter])
            elif category:
                for i, (_, _, hint, _) in enumerate(self.groups):
                    if hint and hint == letter:
                        self.choose(i)
                        break
        elif key in (Qt.Key_Tab, Qt.Key_Backtab):
            self.choose(
                (self.group + (1 if key == Qt.Key_Tab else -1)) % len(self.catalogue)
            )
        elif key == Qt.Key_Slash and not self.search.text():
            self.search.setFocus()
        elif obj is self.search:
            return False
        elif key in (Qt.Key_Left, Qt.Key_Right):
            self.choose(
                (self.group + (1 if key == Qt.Key_Right else -1)) % len(self.catalogue)
            )
        elif key == Qt.Key_Backspace:
            self.search.setFocus()
            self.search.backspace()
        elif event.text() and event.text().isprintable():
            self.search.setFocus()
            self.search.insert(event.text())
        else:
            return False
        return True
