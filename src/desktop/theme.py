"""Shared visual tokens for the Qt stylesheet, icon library and CAD drawing."""

import json
from functools import lru_cache
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt, QByteArray
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).parent
THEME = json.loads((HERE / "theme.json").read_text())
COLORS, SIZE = THEME["colors"], THEME["sizes"]
ICONS = json.loads((HERE / "icons.json").read_text())


def stylesheet():
    return Template((HERE / "style.qss").read_text()).substitute(**COLORS, **SIZE)


@lru_cache(None)
def icon(name, color="text"):
    """Render the bundled Lucide subset at high DPI without a Node dependency."""
    svg = ICONS[name].replace("currentColor", COLORS[color])
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pix)
