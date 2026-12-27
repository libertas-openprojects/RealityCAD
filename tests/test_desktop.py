"""Install requirements-desktop.txt for native GUI coverage."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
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


def test_desktop_workflow(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QFileDialog
    from PySide6.QtCore import QElapsedTimer, QUrl, Qt, QPoint
    from PySide6.QtTest import QTest
    from src.desktop.window import Window
    from src.provenance.manifest import validate
    import json

    app = QApplication.instance() or QApplication([])
    window = Window()
    window.show()

    def wait():
        timer = QElapsedTimer()
        timer.start()
        while window.job and timer.elapsed() < 90000:
            QTest.qWait(50)
        assert not window.job, "CAD worker timed out"
        app.processEvents()

    window.load("baseline")
    wait()
    assert window.badge.text() == "PASS", window.report.toPlainText()
    view = window.view
    y, x = np.argwhere(view.pick == 0)[100]
    QTest.mouseClick(view, Qt.LeftButton, pos=QPoint(int(x), int(y)))
    assert view.selected == 0
    assert view.parts[0]["id"] in window.props.toPlainText()
    window.isolate.trigger()
    assert view.visible == [0]
    QTest.keyClick(window, Qt.Key_A)
    assert len(view.visible) == len(view.parts)
    window.load("cross_module_interference")
    wait()
    assert window.badge.text() == "FAIL"
    assert "Isolate ll_chamber + rie_vessel" in window.report.toPlainText()
    window.report.anchorClicked.emit(QUrl("0"))
    assert {view.parts[i]["id"] for i in view.visible} == {"ll_chamber", "rie_vessel"}
    out = tmp_path/"report.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(out), ""))
    window.save.click()
    record = json.loads(out.read_text())
    validate(record)
    assert record["gate"]["verdict"] == "FAIL"
    window.close()


def test_workspace_shared_geometry_and_projection():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QPoint
    from src.desktop.panes import Workspace

    app = QApplication.instance() or QApplication([])
    workspace = Workspace()
    workspace.resize(960, 600)
    workspace.load([dict(id="test", xyz=[0, 0, 0, 10, 0, 0, 0, 10, 0], indices=[0, 1, 2])])
    workspace.show()
    app.processEvents()
    top = workspace.views["Top"]
    assert top.points is workspace.iso.points
    assert np.allclose(top.ray(QPoint(10, 10))[1], [0, 0, -1])
    workspace.select(0)
    assert all(v.selected == 0 for v in workspace.views.values())
    workspace.buttons["Top"].click()
    assert top.isVisible() and not workspace.iso.isVisible()
    workspace.buttons["Top"].click()
    assert all(v.isVisible() for v in workspace.views.values())
    workspace.set_visible([])
    assert all(not v.visible for v in workspace.views.values())
    workspace.close()
