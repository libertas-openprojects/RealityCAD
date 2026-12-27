"""Install requirements-desktop.txt for native GUI coverage."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("numba")
from src.desktop.view import raster


@pytest.mark.parametrize("order", [[0, 1], [1, 0]])
def test_nearest_part_picked_regardless_of_draw_order(order):
    triangle = np.array([[0., 0., 0.], [6., 0., 0.], [0., 6., 0.]])
    points = np.vstack([triangle, triangle + [0., 0., 2.]])
    faces = np.array([[0, 1, 2], [5, 4, 3]])
    colors = np.array([[255, 0, 0], [0, 255, 0]])
    pixels, pick = raster(points, faces[order], np.array(order), colors, 8, 8, True)
    assert pick[1, 1] == 1
    assert pixels[1, 1] & 0x00ff00
    assert pick[7, 7] == -1
    assert pixels[7, 7] == 0
