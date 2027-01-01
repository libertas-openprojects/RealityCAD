"""Install requirements-desktop.txt for native GUI coverage."""

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
pytest.importorskip("numba")
from src.desktop.view import raster


@pytest.fixture(autouse=True)
def isolated_shortcuts(tmp_path, monkeypatch):
    from src.desktop import shortcuts

    monkeypatch.setattr(
        shortcuts, "preferences_path", lambda: tmp_path / "shortcuts.json"
    )


@pytest.mark.parametrize("order", [[0, 1], [1, 0]])
def test_nearest_part_picked_regardless_of_draw_order(order):
    triangle = np.array([[0.0, 0.0, 0.0], [6.0, 0.0, 0.0], [0.0, 6.0, 0.0]])
    points = np.vstack([triangle, triangle + [0.0, 0.0, 2.0]])
    faces = np.array([[0, 1, 2], [5, 4, 3]])
    colors = np.array([[255, 0, 0], [0, 255, 0]])
    pixels, pick = raster(points, faces[order], np.array(order), colors, 8, 8, True)
    assert pick[1, 1] == 1
    assert pixels[1, 1] & 0x00FF00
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
    out = tmp_path / "report.json"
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
    workspace.load(
        [dict(id="test", xyz=[0, 0, 0, 10, 0, 0, 0, 10, 0], indices=[0, 1, 2])]
    )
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


def right_alt(widget, pressed, *, altgr=False):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    event = QKeyEvent(
        QEvent.KeyPress if pressed else QEvent.KeyRelease,
        Qt.Key_AltGr if altgr else Qt.Key_Alt,
        Qt.NoModifier,
        108,
        0xFE03 if altgr else 0xFFEA,
        0,
    )
    QApplication.sendEvent(widget, event)


def right_alt_click(widget, key):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    right_alt(widget, True)
    try:
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(widget, QKeyEvent(kind, key, Qt.AltModifier))
    finally:
        right_alt(widget, False)


def test_finder_and_toolbar():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from src.desktop.window import Window
    from src.desktop.commands import GROUPS, TOOLBAR

    app = QApplication.instance() or QApplication([])
    window = Window()
    window.resize(1150, 740)
    window.show()
    app.processEvents()
    assert all(key in window.actions_by_id for group in TOOLBAR for key in group)
    finder = window.finder
    window.collapse.click()
    assert window.strip.isHidden()
    window.collapse.click()
    assert window.strip.isVisible()
    QTest.mouseClick(window.view, Qt.RightButton, pos=QPoint(50, 50))
    assert finder.isVisible()
    for i, (name, _, _, commands) in enumerate(GROUPS):
        finder.tiles[i].click()
        assert name in finder.heading.text()
        assert finder.results.count() == len(commands)
        assert finder.rect().contains(finder.panel.geometry())
    QTest.keyClick(finder, Qt.Key_Slash)
    QTest.keyClicks(finder.search, "dist")
    assert finder.results.count() == 1
    assert finder.results.item(0).text() == "Distance"
    finder.search.clear()
    QTest.keyClicks(finder.search, "top")
    QTest.keyClick(finder.search, Qt.Key_Return)
    app.processEvents()
    assert window.space.single and window.space.active.name == "Top"
    window.actions_by_id["quad"].trigger()
    assert all(v.isVisible() for v in window.space.views.values())
    window.rail.buttons[5].click()
    assert window.tabs.currentWidget() == window.details
    window.open_finder(group="Display")
    right_alt_click(finder, Qt.Key_G)
    app.processEvents()
    assert not finder.isVisible()
    assert all(not v.grid for v in window.space.views.values())
    window.open_finder()
    QTest.keyClick(finder, Qt.Key_Escape)
    assert not finder.isVisible()
    window.close()


def test_finder_mouse_measurement(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.desktop.window import Window
    from build123d import Cylinder
    from src.cad.kernel import save_step

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "cylinder.step"
    save_step(Cylinder(5, 10), path)
    window = Window()
    window.show()
    window.load(path)

    def wait():
        for _ in range(1200):
            if window.job is None:
                app.processEvents()
                return
            QTest.qWait(50)
        pytest.fail("Desktop worker timed out")

    wait()
    view = window.space.views["Front"]
    QTest.mouseClick(view, Qt.RightButton, pos=view.rect().center())
    finder = window.finder
    results = finder.results
    radius = results.visualItemRect(results.item(2))
    QTest.mouseClick(results.viewport(), Qt.LeftButton, pos=radius.center())
    app.processEvents()
    assert window.measuring == "radius"
    QTest.mouseClick(view, Qt.LeftButton, pos=view.rect().center())
    wait()
    assert "5.00000 mm" in window.measure_info.toPlainText()
    assert window.badge.text() == "View only"
    window.close()


def test_reordering_phases_preserves_command_targets(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from src.desktop import shell, window

    app = QApplication.instance() or QApplication([])
    order = tuple(reversed(shell.PHASES))
    for module in (shell, window):
        monkeypatch.setattr(module, "PHASES", order)
    desktop = window.Window()
    desktop.show()
    app.processEvents()
    desktop.actions_by_id["checks"].trigger()
    assert desktop.tabs.currentWidget() == desktop.details
    index = next(i for i, phase in enumerate(order) if phase[2] == "checks")
    assert desktop.rail.buttons[index].isChecked()
    index = next(i for i, phase in enumerate(order) if phase[2] == "properties")
    desktop.rail.buttons[index].click()
    assert desktop.tabs.currentWidget() == desktop.props
    desktop.close()


def test_shortcuts_menu_and_restart(tmp_path):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMenu
    from src.desktop.window import Window, ShortcutDialog

    app = QApplication.instance() or QApplication([])
    window = Window()
    window.show()
    app.processEvents()
    menu = next(m for m in window.menus.findChildren(QMenu) if m.title() == "&Window")
    action = next(a for a in menu.actions() if a.text() == "Keyboard Shortcuts…")
    seen = []

    def edit():
        dialog = app.activeModalWidget()
        try:
            assert isinstance(dialog, ShortcutDialog)
            dialog.search.setText("Grid")
            dialog.capture.setFocus()
            QTest.keyClick(dialog.capture, Qt.Key_F)
            seen.append((dialog.save.isEnabled(), dialog.error.text()))
            QTest.keyClick(dialog.capture, Qt.Key_J, Qt.ControlModifier)
            dialog.save.click()
        finally:
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, edit)
    action.trigger()
    assert seen and not seen[0][0] and "Fit all views" in seen[0][1]
    assert "Ctrl+J" in window.actions_by_id["grid"].toolTip()
    assert window.bindings.path.is_relative_to(tmp_path)
    window.close()
    window = Window()
    window.show()
    app.processEvents()
    grid = window.actions_by_id["grid"]
    QTest.keyClick(window, Qt.Key_G)
    assert grid.isChecked()
    QTest.keyClick(window, Qt.Key_J, Qt.ControlModifier)
    assert not grid.isChecked()
    dialog = ShortcutDialog(window, window.bindings)
    dialog.listing.setCurrentItem(dialog.rows["grid"])
    dialog.clear.click()
    assert dialog.draft["grid"] == ""
    dialog.restore.click()
    assert dialog.draft["grid"] == "G"
    dialog.reject()
    assert window.bindings.current["grid"] == "Ctrl+J"
    window.close()


def test_finder_shortcut_scopes_and_reset():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src.desktop.window import Window, ShortcutDialog

    app = QApplication.instance() or QApplication([])
    window = Window()
    window.show()
    app.processEvents()
    dialog = ShortcutDialog(window, window.bindings)
    dialog.listing.setCurrentItem(dialog.rows["tile.Display"])
    dialog.change("Alt+Shift+M")
    assert not dialog.save.isEnabled()
    dialog.change("Alt+Shift+K")
    dialog.listing.setCurrentItem(dialog.rows["tool.Display.grid"])
    dialog.change("Ctrl+D")
    assert not dialog.save.isEnabled()
    dialog.change("E")
    assert not dialog.save.isEnabled()
    dialog.change("D")  # also used by Measure
    dialog.listing.setCurrentItem(dialog.rows["fit"])
    dialog.clear.click()
    dialog.save.click()
    window.apply_shortcuts()
    assert window.actions_by_id["fit"].shortcut().isEmpty()
    window.open_finder()
    QTest.keyClick(window.finder, Qt.Key_K, Qt.AltModifier | Qt.ShiftModifier)
    assert "Display" in window.finder.heading.text()
    QTest.keyClicks(window.finder.search, "gr")
    assert window.finder.row_keys["D"].data(Qt.UserRole) == "grid"
    right_alt_click(window.finder.search, Qt.Key_D)
    app.processEvents()
    assert not window.actions_by_id["grid"].isChecked()
    dialog = ShortcutDialog(window, window.bindings)
    dialog.reset_all()
    dialog.accept()
    assert window.bindings.current == window.bindings.defaults
    assert window.bindings.path.read_text() == "{}"
    window.bindings.path.write_text('{"tile.Display":"Alt+K"}')
    window.bindings.load()
    assert window.bindings.current["tile.Display"] == "Alt+Shift+K"
    window.bindings.path.write_text('{"grid": "F"}')
    window.close()
    reopened = Window()
    assert reopened.bindings.current == reopened.bindings.defaults
    assert "default shortcuts" in reopened.statusBar().currentMessage()
    reopened.close()


def test_motion_playback(tmp_path, monkeypatch):
    import json
    from PySide6.QtWidgets import QFileDialog
    from src.provenance.manifest import validate
    from build123d import Box, Pos, Compound
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from src.cad.kernel import save_step
    from src.desktop.window import Window

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "linear.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0) * Box(2, 2, 2)]), path)
    window = Window()
    window.show()

    def wait():
        for _ in range(1200):
            QTest.qWait(50)
            if not window.job:
                return
        pytest.fail("Desktop worker timed out")

    window.load(path)
    wait()
    window.show_only([0])
    window.actions_by_id["motion"].trigger()
    panel = window.motion
    assert panel.isVisible()
    assert not window.actions_by_id["distance"].isEnabled()
    panel.travel.setValue(8)
    panel.steps.setValue(8)
    panel.run.click()
    wait()
    assert panel.result["verdict"] == "FAIL"
    assert panel.results.isVisible() and not window.report.isVisible()
    out = tmp_path / "study.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(out), ""))
    panel.export.click()
    saved = json.loads(out.read_text())
    validate(saved)
    assert saved["results"]["frames"] == panel.frames
    assert panel.slider.markers == [3, 4, 5]
    for _ in range(80):
        if not panel.timer.isActive():
            break
        QTest.qWait(50)
    assert panel.slider.value() == 3
    panel.next.click()
    for view in window.space.views.values():
        np.testing.assert_allclose(
            view.posed_points()[view.slices[0]], view.points[view.slices[0]] + [4, 0, 0]
        )
        assert view.motion[2] == [1]
    panel.isolate.click()
    assert window.view.visible == [0, 1]
    panel.back.click()
    panel.seek(8)
    panel.jump.click()
    assert panel.slider.value() == 3
    panel.steps.setValue(1)
    panel.run.click()
    wait()
    assert panel.result["verdict"] == "FAIL"
    assert panel.last == panel.slider.maximum() == 2
    assert panel.slider.markers == [1]
    panel.close_btn.click()
    assert window.view.visible == [0]
    assert window.view.motion is None
    assert window.report.isVisible()
    assert window.actions_by_id["distance"].isEnabled()
    window.close()


def test_program_editor_drag_validation_and_files(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from src.desktop.program import ProgramEditor
    from src.sim.program import Move

    app = QApplication.instance() or QApplication([])
    dlg = ProgramEditor(None, ["base", "arm"], "model", [Move("arm", "Y", 3, 0, 2, 4)])
    dlg.show()
    app.processEvents()
    tracks = dlg.tracks
    center = tracks.clips[0].center()
    QTest.mousePress(tracks, Qt.LeftButton, pos=center)
    QTest.mouseMove(tracks, center + QPoint(40, 0))
    QTest.mouseRelease(tracks, Qt.LeftButton, pos=center + QPoint(40, 0))
    assert dlg.moves()[0].start_s > 0
    app.processEvents()
    edge = tracks.clips[0].topRight() + QPoint(-2, 10)
    QTest.mousePress(tracks, Qt.LeftButton, pos=edge)
    QTest.mouseMove(tracks, edge - QPoint(40, 0))
    QTest.mouseRelease(tracks, Qt.LeftButton, pos=edge - QPoint(40, 0))
    assert dlg.moves()[0].duration_s < 2
    dlg.append_move()
    dlg.table.cellWidget(1, 4).setValue(0)
    assert not dlg.apply.isEnabled() and "Overlapping" in dlg.error.text()
    dlg.table.cellWidget(1, 0).setCurrentText("base")
    dlg.table.cellWidget(1, 1).setCurrentText("Rotate")
    dlg.table.cellWidget(1, 7).setValue(8)
    assert dlg.apply.isEnabled()
    original = dlg.moves()
    path = str(tmp_path / "program.json")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (path, ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (path, ""))
    dlg.save()
    dlg.remove()
    dlg.load()
    assert dlg.moves() == original
    dlg.digest = "different"
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: messages.append(args[-1]))
    dlg.load()
    assert "another STEP" in messages[0]
    dlg.close()


def test_program_menu_to_playback(tmp_path):
    from build123d import Box, Pos, Compound
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from src.cad.kernel import save_step
    from src.desktop.window import Window
    from src.sim.program import Move

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "rig.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0) * Box(2, 2, 2)]), path)
    w = Window()
    w.show()

    def wait():
        for _ in range(1200):
            QTest.qWait(50)
            if not w.job:
                return
        pytest.fail("Desktop worker timed out")

    w.load(path)
    wait()

    def configure():
        dialog = app.activeModalWidget()
        dialog.populate(
            [
                Move("solid_1", "Y", 1, 0, 2, 2),
                Move("solid_2", "Z", 180, 0, 2, 2, "Rotate", (2, 0, 0)),
            ]
        )
        dialog.apply.click()

    QTimer.singleShot(0, configure)
    w.actions_by_id["program"].trigger()
    p = w.motion
    assert p.program and p.quick.isVisible()
    p.run.click()
    wait()
    assert p.result["verdict"] == "FAIL"
    p.seek(0)
    p.speed.setCurrentIndex(3)
    p.play.click()
    assert p.timer.interval() == 500
    p.seek(1)
    assert p.position.text() == "1 s"
    for view in w.space.views.values():
        points = view.posed_points()
        for index, expected in enumerate(([0, 0.5, 0], [2, 2, 0])):
            verts = points[view.slices[index]]
            np.testing.assert_allclose(
                (verts.max(0) + verts.min(0)) / 2, expected, atol=1e-10
            )
    p.jump.click()
    assert p.slider.value() == 2
    p.close_btn.click()
    assert w.actions_by_id["program"].isEnabled()
    w.close()


def test_scenario_desktop_combined_report_and_replay(tmp_path):
    from build123d import Box, Pos, Compound
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from src.cad.kernel import save_step
    from src.desktop.window import Window
    from src.sim.program import Move, Program

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "study.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0) * Box(2, 2, 2)]), path)
    w = Window()
    w.show()

    def wait():
        for _ in range(1200):
            QTest.qWait(50)
            if not w.job:
                return
        pytest.fail("Desktop worker timed out")

    w.load(path)
    wait()
    w.motion.saved[w.digest] = Program([Move("solid_1", "X", 4, 0, 1, 4)])
    shown = []
    pose = w.motion.pose

    def track(state):
        if state is not None:
            shown.append(state[1]["index"])
        pose(state)

    w.motion.pose = track

    def configure():
        dialog = app.activeModalWidget()
        for key, value in dict(
            name="Test", source="Synthetic example", density_kg_m3="1000"
        ).items():
            dialog.inputs[key].setText(value)
        dialog.assign()
        dialog.include()
        dialog.accept()

    QTimer.singleShot(0, configure)
    w.actions_by_id["scenario"].trigger()
    wait()
    assert w.badge.text() == "FAIL", w.report.toPlainText()
    assert "Simulation scenario" in w.report.toPlainText()
    assert shown == [0, 1, 2, 3]
    assert w.live_hit == 0.75 and w.view.motion is None
    assert len(w.output["record"]["results"]["frames"]) == 5
    assert "Inspect the named pair" in w.details.toPlainText()
    assert (
        w.output["record"]["scenario"]["studies"]["materials"]["solid_1"]["mass_kg"] > 0
    )
    QTimer.singleShot(0, lambda: app.activeModalWidget().accept())
    w.actions_by_id["scenarioResults"].trigger()
    assert w.motion.replaying
    w.motion.jump.click()
    assert w.motion.slider.value() == 3
    w.motion.close_btn.click()
    assert w.badge.text() == "FAIL" and not w.motion.replaying
    w.actions_by_id["motion"].trigger()
    assert w.motion.run.isVisible()
    w.close()


def test_field_points_and_deformation():
    from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox
    from src.desktop.scenario import ScenarioResults, fields

    app = QApplication.instance() or QApplication([])
    data = dict(
        xyz_mm=[[0, 0, 0], [1, 1, 1]],
        temperature_C=[10, 11],
        displacement_mm=[[0, 0, 0], [0.1, 0, 0]],
        element_peak_MPa=[1],
        element_center_mm=[[0, 0, 0]],
    )
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario={"request": {}, "studies": {"part": data}},
    )
    assert len(dict(fields(record))) == 3
    dialog = ScenarioResults(None, record)
    dialog.show()
    app.processEvents()
    scale = dialog.findChild(QSpinBox)
    assert not scale.isEnabled()
    dialog.findChild(QComboBox).setCurrentIndex(1)
    assert scale.isEnabled()
    scale.setValue(20)
    assert not dialog.grab().isNull()
    dialog.close()


def test_flow_timeline():
    from PySide6.QtWidgets import QApplication, QSlider
    from src.desktop.scenario import ScenarioResults, FieldView

    app = QApplication.instance() or QApplication([])
    samples = [
        dict(time_s=i, velocity_m_s=[[i, 0, 0]] * 8, pressure_m2_s2=[0] * 8)
        for i in [1, 2]
    ]
    flow = dict(
        **samples[-1], min_mm=[0] * 3, max_mm=[2] * 3, history=samples, max_speed_m_s=2
    )
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario={"request": {"flow": dict(cells=[2] * 3)}, "studies": {"flow": flow}},
    )
    dialog = ScenarioResults(None, record)
    dialog.show()
    app.processEvents()
    plot = dialog.findChild(FieldView)
    assert plot.field[1][0] == 2
    dialog.findChild(QSlider).setValue(0)
    assert plot.field[1][0] == 1
    dialog.close()


def test_feedback_example(tmp_path):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.gate.runner import run
    from src.provenance.manifest import validate
    from src.desktop.scenario import ScenarioResults, highlights

    pytest.importorskip("mujoco")
    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional ngspice")
    app = QApplication.instance() or QApplication([])
    manifest, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario="docs/examples/feedback.json",
    )
    record = json.loads(manifest.read_text())
    validate(record)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    assert any("two time grids" in line for line in highlights(record))
    dialog = ScenarioResults(None, record)
    assert "Time-step comparison" in [
        dialog.tabs.tabText(i) for i in range(dialog.tabs.count())
    ]
    dialog.close()


def test_synchronized_channels():
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, FieldView
    from src.desktop.timeline import Timeline

    app = QApplication.instance() or QApplication([])
    sample = dict(time_s=0.1, velocity_m_s=[[1, 0, 0]] * 8, pressure_m2_s2=[0] * 8)
    flow = dict(
        **sample, min_mm=[0] * 3, max_mm=[2] * 3, history=[sample], max_speed_m_s=1
    )
    heat = dict(units="°C", history=[dict(time_s=0, a=10), dict(time_s=0.1, a=20)])
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario=dict(
            request=dict(flow=dict(cells=[2] * 3)),
            studies=dict(flow=flow, heat=heat),
            timeline=[
                dict(time_s=0, samples=dict(heat=0)),
                dict(time_s=0.1, samples=dict(heat=1, flow=0)),
            ],
        ),
    )
    dialog = ScenarioResults(None, record)
    traces = dialog.findChild(Timeline)
    plot = dialog.findChild(FieldView)
    dialog.tabs.setCurrentWidget(traces)
    dialog.show()
    app.processEvents()
    assert not traces.grab().isNull()
    assert traces.rows[1][1]["heat · a °C"] == 20
    traces.slider.setValue(0)
    assert plot.field is None
    traces.slider.setValue(1)
    assert plot.field[1][0] == 1
    dialog.close()


def test_synchronized_transient_heat():
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, FieldView
    from src.desktop.timeline import Timeline

    app = QApplication.instance() or QApplication([])
    history = [dict(time_s=i, temperature_C=[20 + i, 21 + i]) for i in range(2)]
    result = dict(
        xyz_mm=[[0, 0, 0], [1, 1, 1]], temperature_C=[21, 22], history=history
    )
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario=dict(
            request={},
            studies=dict(part=result),
            timeline=[dict(time_s=i, samples=dict(part=i)) for i in range(2)],
        ),
    )
    dialog = ScenarioResults(None, record)
    traces = dialog.findChild(Timeline)
    plot = dialog.findChild(FieldView)
    assert plot.field[1][0] == 21
    traces.slider.setValue(0)
    assert plot.field[1][0] == 20
    dialog.close()


def test_valve_and_damping_channels():
    from src.desktop.timeline import channels
    from src.desktop.scenario import highlights

    motion = dict(
        history=[
            dict(
                q=[0],
                velocity=[1],
                drive=[1],
                contacts=[],
                joints={"slide": dict(damping_W=2)},
            )
        ]
    )
    vacuum = dict(history=[dict(time_s=0, tank=10)], units="Pa", valves_m3_s=[[0.003]])
    scenario = dict(
        studies=dict(mechanism=motion, vacuum=vacuum),
        timeline=[dict(time_s=0, samples=dict(mechanism=0, vacuum=0))],
    )
    _, values = next(channels(scenario))
    assert values["slide damping (W)"] == 2 and values["Valve 1 (m³/s)"] == 0.003
    campaign = dict(
        baseline_case=0,
        cases=[],
        distribution=dict(
            mean=2, standard_deviation=1, verdict_probability={"FAIL": 0.125}
        ),
        minimal_failures=[
            dict(
                case=1,
                changes=[
                    dict(
                        path=["vacuum", "nodes", "tank", "pump_off_step"],
                        before=10,
                        after=5,
                    )
                ],
            )
        ],
    )
    lines = list(
        highlights(dict(gate={}, scenario=dict(studies=dict(campaign=campaign))))
    )
    assert any("FAIL" in line and "12.500%" in line for line in lines)
    assert any(
        "vacuum.nodes.tank.pump_off_step" in line and "10 → 5" in line for line in lines
    )


def test_bearing_preset_and_refinement():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget, QTableWidget
    from src.desktop.scenario import ScenarioEditor, ScenarioResults, highlights

    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    owner.motion = SimpleNamespace(saved={})
    owner.scenarios, owner.digest, owner.compatible = {}, "test", False
    owner.view = SimpleNamespace(parts=[{"id": "base"}, {"id": "axis"}], selected=1)
    editor = ScenarioEditor(owner)
    editor.kind.setCurrentText("Bearing tolerance sweep")
    editor.insert()
    spec = editor.read()
    assert spec["mechanism"]["joints"][0]["part"] == "axis"
    assert spec["interfaces"]["physical"]["feed"] == ["base", "axis", "electrical"]
    assert spec["campaign"]["observe"] == ["mechanism", "minimum_clearance_um"]
    editor.close()
    readings = dict(
        time_s=0,
        position=[0, 0],
        current_A=[1, 1],
        power_agrees=True,
        bearing_C=[20, 20],
        clearance_um=[10, 11],
    )
    motion = dict(
        counts=dict(frames=1, collisions=0, uncertain_intervals=0),
        minimum_clearance_um=10,
        minimum_clearance_time_s=0,
    )
    record = dict(
        gate=dict(verdict="REVIEW_REQUIRED"),
        results={},
        scenario=dict(
            request={},
            studies=dict(mechanism=motion),
            refinement=dict(samples=[readings], position_unit="m"),
        ),
    )
    assert any("10 µm" in line for line in highlights(record))
    dialog = ScenarioResults(None, record)
    table = dialog.findChild(QTableWidget)
    assert table.horizontalHeaderItem(4).text() == "Clearance (µm)"
    assert table.item(0, 4).text() == "10 – 11"
    dialog.close()


def test_encoder_case_timeline(tmp_path):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.gate.runner import run
    from src.desktop.scenario import ScenarioResults, CaseTimeline

    pytest.importorskip("mujoco")
    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional ngspice")
    app = QApplication.instance() or QApplication([])
    path, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario="docs/examples/encoder.json",
    )
    record = json.loads(path.read_text())
    dialog = ScenarioResults(None, record)
    tab = dialog.findChild(CaseTimeline)
    assert tab.chart.rows[1][1]["Signal · encoder (m)"] > 0
    tab.selector.setCurrentIndex(1)
    assert tab.chart.rows[1][1]["Signal · encoder (m)"] == 0
    assert "latched trip" in tab.message.text()
    tab.cases[2]["sha256"] = "invalid"
    tab.selector.setCurrentIndex(2)
    assert tab.chart is None and "changed" in tab.message.text()
    dialog.close()


def test_contact_and_exchange_presets(monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from src.desktop.scenario import ScenarioEditor

    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    owner.motion = SimpleNamespace(saved={})
    owner.scenarios, owner.digest, owner.compatible = {}, "test", False
    owner.view = SimpleNamespace(parts=[{"id": "base"}, {"id": "axis"}], selected=1)

    def preset(name):
        editor = ScenarioEditor(owner)
        editor.kind.setCurrentText(name)
        editor.insert()
        doc = editor.read()
        editor.close()
        return doc

    assert preset("Separable contact")["part"]["contact"]["other"] == "base"
    assert preset("Axial tension")["part"]["part"] == "axis"
    assert preset("FMI slide")["mechanism"]["signals"]["routes"] == {
        "axis.effort": "fmi.Spring.force"
    }
    assert "hysteresis" in preset("Hysteretic core")["transient"]["cores"][0]
    assert "freewheel" in preset("Double pulse")["transient"]["device_test"]
    assert "freewheel" not in preset("Inductive turn-off")["transient"]["device_test"]
    core_drive = preset("Nonlinear core drive")
    assert core_drive["magnetic"]["core"]["part"] == "base"
    assert core_drive["magnetic"]["target"]["part"] == "axis"
    assert preset("3D electromagnetic")["electromagnetic"]["part"] == "axis"
    assert "hysteresis" in preset("Spatial hysteresis")["electromagnetic"]
    assert (
        preset("Spatial die bridge")["mechanism"]["inductive"]["bridge"]["junctions"][
            "die"
        ]["part"]
        == "base"
    )
    assert (
        "nonlinear"
        in preset("Nonlinear switching bridge")["mechanism"]["inductive"]["bridge"]
    )
    shared = preset("Shared heat sink")
    assert "shared_sink" in shared["mechanism"]["inductive"]["bridge"]["junctions"]
    assert shared["magnetic"]["target"]["part"] == "axis"
    coupled = preset("Electrothermal bridge")
    assert coupled["heat"]["nodes"]["base"]["bridge_heat"]
    assert "junctions" in coupled["mechanism"]["inductive"]["bridge"]
    bridge = preset("MOSFET bridge")
    assert bridge["heat"]["nodes"]["base"]["bridge_heat"]
    assert bridge["magnetic"]["target"]["part"] == "axis"
    sleeve = preset("Eddy-current sleeve")
    assert sleeve["heat"]["nodes"]["base"]["ring_heat"]
    assert "eddy_sleeve" in sleeve["magnetic"]
    ring = preset("Shorted ring")
    assert ring["heat"]["nodes"]["base"]["ring_heat"]
    assert ring["magnetic"]["target"]["part"] == "axis"
    drive = preset("Air-core drive")
    assert (
        drive["magnetic"]["target"]["part"]
        == drive["mechanism"]["joints"][0]["part"]
        == "axis"
    )
    assert drive["interfaces"]["physical"]["feed"] == ["base", "axis", "electrical"]
    magnet = preset("Magnet and core")
    assert magnet["magnetic"]["core"]["part"] == "base"
    assert (
        magnet["magnetic"]["target"]["part"]
        == magnet["mechanism"]["joints"][0]["part"]
        == "axis"
    )
    assert preset("Spatial core")["magnetic"]["core"]["part"] == "axis"
    assert preset("Plate separation")["fracture"]["separation"]["normal"] == "X"
    assert preset("Surface crack")["fracture"]["geometry"] == "surface"
    assert preset("Edge crack")["fracture"]["part"] == "axis"
    assert preset("Flexible rotor")["rotor"]["part"] == "axis"
    assert preset("Turbulent channel")["flow"]["turbulence"]["k_m2_s2"] > 0
    assert preset("Gas piston")["mechanism"]["piston"]["joint"] == "axis"
    assert preset("As-built fit")["fit"]["adjustments"]["axis"]
    assert (
        preset("PWM motor")["mechanism"]["signals"]["blocks"]["encoder"]["input"]
        == "axis.position"
    )
    assert preset("Flexible impact")["flex"]["striker"]["part"] == "base"
    assert preset("Breakable bond")["mechanism"]["bonds"][0]["parts"] == [
        "axis",
        "base",
    ]
    assert preset("Breakable link")["mechanism"]["links"][0]["parts"] == [
        "axis",
        "base",
    ]
    assert len(preset("Argon reservoirs")["rarefied"]["reservoirs"]) == 2
    assert preset("Open argon")["rarefied"]["reservoir"]["face"] == "X+"
    assert preset("Sealed argon")["rarefied"]["part"] == "axis"
    assert len(preset("Sectioned core")["transient"]["cores"][0]["sections"]) == 2
    assert preset("Saturable core")["transient"]["cores"][0]["bh"][0] == [0, 0]
    assert preset("Calibration sweep")["campaign"]["calibration"]["validation"]
    from PySide6.QtWidgets import QFileDialog

    editor = ScenarioEditor(owner)
    editor.kind.setCurrentText("Calibration sweep")
    editor.insert()
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args: ("docs/examples/readings.csv", "")
    )
    editor.import_readings()
    assert "sha256" in editor.read()["campaign"]["calibration"]
    editor.close()
    assert preset("Aperture diffraction")["diffraction"]["samples"] > 0
    scan = preset("Combined fault scan")
    assert scan["campaign"]["fault_scan"]["max_faults"] == 2
    assert scan["mechanism"]["signals"]["blocks"]["encoder"]["input"] == "axis.position"


@pytest.mark.parametrize(
    "name",
    [
        "vibration",
        "coil",
        "magnet-slide",
        "field-drive",
        "shorted-ring",
        "eddy-sleeve",
        "electrothermal-bridge",
        "shared-sink",
        "bridge",
        "core-drive",
    ],
)
def test_high_priority_fields(tmp_path, name):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, FieldView
    from src.desktop.timeline import Timeline
    from src.gate.runner import run
    from src.provenance.manifest import validate

    if name == "magnet-slide":
        pytest.importorskip("magpylib_material_response")
        pytest.importorskip("mujoco")
    elif name in (
        "coil",
        "field-drive",
        "shorted-ring",
        "eddy-sleeve",
        "electrothermal-bridge",
        "shared-sink",
        "bridge",
        "core-drive",
    ):
        if name == "core-drive":
            pytest.importorskip("magpylib_material_response")
        pytest.importorskip("mujoco")
        pytest.importorskip("magpylib")
        if not Path(".venv/physics/usr/bin/ngspice").exists():
            pytest.skip("Optional ngspice")
    else:
        pytest.importorskip("py_fatigue")
        if not Path("m2-assets/ccx/bin/CalculiX").exists():
            pytest.skip("Optional CalculiX")
    app = QApplication.instance() or QApplication([])
    path, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario=f"docs/examples/{name}.json",
    )
    r = json.loads(path.read_text())
    validate(r)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    dialog = ScenarioResults(None, r)
    traces = dialog.findChild(Timeline)
    plot = dialog.findChild(FieldView)
    traces.slider.setValue(0)
    if name == "vibration":
        assert not np.any(plot.field[1])
        traces.slider.setValue(1)
        assert np.max(plot.field[1]) > 0 and plot.field[2] is not None
    elif name == "core-drive":
        assert traces.rows[0][1]["Differential inductance (H)"] > 0.001
        assert traces.rows[-1][1]["Induced voltage (V)"] > 0
        traces.slider.setValue(3)
        assert np.max(plot.field[1]) == pytest.approx(
            traces.rows[3][1]["Coupled core peak (T)"]
        )
    elif name == "shared-sink":
        from src.desktop.timeline import Switching
        from src.desktop.scenario import highlights

        wave = dialog.findChild(Switching)
        wave.signal.setCurrentText("AH → AL (W)")
        wave.peak.click()
        assert abs(wave.rows[wave.slider.value()][1]["AH → AL (W)"]) > 0
        assert "AH → sink (W)" in wave.keys and "sink → ambient (W)" in wave.keys
        assert traces.rows[-1][1]["Shared sink (°C)"] > 25
        assert traces.rows[-1][1]["Stored bridge heat (J)"] > 0
        assert any("Shared heat sink" in line for line in highlights(r))
        assert "sink_C" in r["scenario"]["refinement"]["samples"][-1]
    elif name == "electrothermal-bridge":
        from src.desktop.timeline import Switching
        from src.desktop.scenario import highlights

        wave = dialog.findChild(Switching)
        wave.signal.setCurrentText("AH junction (°C)")
        wave.peak.click()
        assert wave.rows[wave.slider.value()][1]["AH junction (°C)"] > 25
        assert any("Hottest junction" in line for line in highlights(r))
        assert traces.rows[1][1]["Stored gate energy (J)"] > 0
        assert traces.rows[-1][1]["Hottest junction (°C)"] > 25
        assert traces.rows[-1][1]["Mean gate supply power (W)"] < 0
        assert "gate_stored_J" in r["scenario"]["refinement"]["samples"][-1]
        assert "BL gate current (A)" in wave.keys
        assert "BH gate charge (C)" in wave.keys
        assert r["scenario"]["studies"]["heat"]["history"][-1]["solid_2"] > 20
    elif name == "bridge":
        from src.desktop.timeline import Switching

        wave = dialog.findChild(Switching)
        assert wave.intervals.count() == 7
        wave.intervals.setCurrentIndex(6)
        wave.signal.setCurrentText("Bus current (A)")
        wave.peak.click()
        values = [row["Bus current (A)"] for _, row in wave.rows]
        assert min(values) < 0 < max(values)
        assert abs(values[wave.slider.value()]) == max(map(abs, values))
        assert traces.rows[-1][1]["Mean bus power (W)"] < 0
        assert len(wave.rows) < len(wave.all_rows)
    elif name == "eddy-sleeve":
        from src.desktop.sleeve import SleeveView

        view = dialog.findChild(SleeveView)
        assert view.table.rowCount() == view.table.columnCount() == 3
        traces.slider.setValue(1)
        assert view.slider.value() == 1
        assert traces.rows[1][1]["Sleeve loss, previous interval (W)"] > 0
        assert view.table.item(2, 0).text().startswith("1 · -")
        view.signal.setCurrentIndex(2)
        view.peak.click()
        assert traces.slider.value() == view.index
        assert view.maximum > 0
        assert len(r["scenario"]["refinement"]["samples"][-1]["eddy_current_A"]) == 9
    elif name == "shorted-ring":
        assert traces.rows[1][1]["Ring current (A)"] < 0
        assert traces.rows[1][1]["Ring loss, previous interval (W)"] > 0
        assert r["scenario"]["studies"]["heat"]["history"][-1]["solid_2"] > 20
        traces.slider.setValue(1)
        assert np.max(plot.field[1]) == pytest.approx(
            traces.rows[1][1]["Coupled probe peak (T)"]
        )
    elif name == "field-drive":
        assert traces.rows[0][1]["Induced voltage (V)"] == 0
        assert traces.rows[-1][1]["Induced voltage (V)"] > 0
        assert traces.rows[-1][1]["Converted power (W)"] != 0
        traces.slider.setValue(6)
        assert np.max(plot.field[1]) == pytest.approx(
            traces.rows[6][1]["Coupled probe peak (T)"]
        )
    elif name == "magnet-slide":
        assert traces.rows[0][1]["Coil 1 (A·turn)"] == 1
        assert traces.rows[-1][1]["Coil 1 (A·turn)"] == 0
        assert np.max(plot.field[1]) == pytest.approx(
            traces.rows[0][1]["Coupled core peak (T)"]
        )
        traces.slider.setValue(8)
        assert np.max(plot.field[1]) == pytest.approx(
            traces.rows[-1][1]["Coupled core peak (T)"]
        )
    else:
        assert (
            traces.rows[0][1]["Magnetic Fz (N)"]
            < 0
            < traces.rows[-1][1]["Magnetic Fz (N)"]
        )
        start = np.max(plot.field[1])
        traces.slider.setValue(2)
        assert np.max(plot.field[1]) < start
    dialog.close()


def test_argon_and_optical_fields():
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, FieldView, fields, highlights
    from src.desktop.timeline import Timeline

    app = QApplication.instance() or QApplication([])
    gas = dict(
        min_mm=[0] * 3,
        max_mm=[2] * 3,
        cells=[2] * 3,
        initial_parcels=40,
        history=[
            dict(time_s=t, number_density_m3=[t] * 8, molecules=40) for t in (1, 2)
        ],
    )
    light = dict(
        axis_mm=[-1, 0], relative_intensity=[[0, 1], [2, 3]], captured_fraction=0.75
    )
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario=dict(
            request={},
            studies=dict(rarefied=gas, diffraction=light),
            timeline=[dict(time_s=i + 1, samples=dict(rarefied=i)) for i in range(2)],
        ),
    )
    assert "75.000%" in " ".join(highlights(record))
    points, values, _ = list(fields(record))[1][1]
    assert points[1].tolist() == [0, -1, 0] and values[1] == 1
    dialog = ScenarioResults(None, record)
    plot = dialog.findChild(FieldView)
    assert plot.field[1][0] == 2
    dialog.findChild(Timeline).slider.setValue(0)
    assert plot.field[1][0] == 1
    dialog.close()


def test_flexible_playback():
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, FieldView
    from src.desktop.timeline import Timeline

    app = QApplication.instance() or QApplication([])
    rows = [
        dict(
            time_s=i,
            peak_mm=i,
            displacement_mm=[[0, i, 0]],
            normal_load_N=i,
            striker_velocity_m_s=[-1, 0, 0],
        )
        for i in range(2)
    ]
    flex = dict(history=rows, xyz_mm=[[0, 0, 0]], max_displacement_mm=1, peak_time_s=1)
    record = dict(
        gate={"verdict": "REVIEW_REQUIRED"},
        results={},
        scenario=dict(
            request={},
            studies=dict(flex=flex),
            timeline=[dict(time_s=i, samples=dict(flex=i)) for i in range(2)],
        ),
    )
    dialog = ScenarioResults(None, record)
    field = dialog.findChild(FieldView)
    trace = dialog.findChild(Timeline)
    assert trace.rows[1][1]["Total normal load (N)"] == 1
    assert field.field[2][0, 1] == 1
    trace.slider.setValue(0)
    assert field.field[2][0, 1] == 0
    dialog.close()


def test_parameter_editor():
    from PySide6.QtWidgets import QApplication
    from src.desktop.parameters import Parameters

    app = QApplication.instance() or QApplication([])
    doc = dict(
        version=1,
        model_sha256="hash",
        clock=dict(dt_s=0.01, steps=10),
        fit=dict(adjustments={"slide": dict(offset_mm=[0, 0, 0])}),
        mechanism=dict(refine=True),
    )
    dialog = Parameters(None, doc)
    assert len(dialog.rows) == 6
    dialog.search.setText("slide")
    assert dialog.table.isRowHidden(0) and not dialog.table.isRowHidden(2)
    dialog.table.item(2, 2).setText(".125")
    dialog.table.item(0, 2).setText("nan")
    dialog.accept()
    assert dialog.doc == doc and not dialog.table.isRowHidden(0)
    dialog.table.item(0, 2).setText("1e-4")
    dialog.table.item(5, 2).setText("false")
    dialog.accept()
    assert dialog.doc["fit"]["adjustments"]["slide"]["offset_mm"] == [0.125, 0, 0]
    assert dialog.doc["model_sha256"] == "hash" and doc["clock"]["dt_s"] == 0.01
    assert (
        dialog.doc["clock"]["dt_s"] == 0.0001
        and dialog.doc["mechanism"]["refine"] is False
    )


def test_hysteresis_inspector(tmp_path):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.hysteresis import CoreLoop
    from src.desktop.scenario import ScenarioResults
    from src.gate.runner import run
    from src.provenance.manifest import validate

    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional ngspice")
    app = QApplication.instance() or QApplication([])
    path, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario="docs/examples/hysteresis.json",
    )
    record = json.loads(path.read_text())
    validate(record)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    dialog = ScenarioResults(None, record)
    loop = dialog.findChild(CoreLoop)
    dialog.tabs.setCurrentWidget(loop)
    dialog.show()
    app.processEvents()
    assert loop.slider.maximum() + 1 == len(
        record["scenario"]["studies"]["transient"]["raw_time_s"]
    )
    for i in (0, int(np.argmax(loop.plot.h)), loop.slider.maximum()):
        loop.slider.setValue(i)
        assert loop.plot.index == i
        assert not loop.plot.grab().isNull()
        assert "A/m" in loop.reading.text()
    dialog.close()


@pytest.mark.parametrize("name", ["double-pulse", "turn-off"])
def test_device_pulse_inspector(tmp_path, name):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.timeline import PulseTrace
    from src.desktop.scenario import ScenarioResults, highlights
    from src.gate.runner import run
    from src.provenance.manifest import validate

    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional ngspice")
    app = QApplication.instance() or QApplication([])
    path, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario=f"docs/examples/{name}.json",
    )
    record = json.loads(path.read_text())
    validate(record)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    assert any("Positive gate charge" in line for line in highlights(record))
    dialog = ScenarioResults(None, record)
    trace = dialog.findChild(PulseTrace)
    dialog.tabs.setCurrentWidget(trace)
    dialog.show()
    app.processEvents()
    out = record["scenario"]["studies"]["transient"]
    assert trace.slider.maximum() + 1 == len(out["raw_time_s"])
    trace.peak.click()
    assert out["raw"]["drain_V"][trace.slider.value()] == out["device"]["peak_vds_V"]
    assert ("Freewheel current (A)" in trace.keys) == (name == "double-pulse")
    dialog.close()


@pytest.mark.parametrize(
    "name", ["maxwell", "cell-loops", "die-bridge", "nonlinear-bridge"]
)
def test_volume_and_switching_examples(tmp_path, name):
    import json
    from importlib.util import find_spec
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.scenario import ScenarioResults, fields, FieldView
    from src.desktop.timeline import Switching, Timeline
    from src.desktop.hysteresis import CellLoops
    from src.gate.runner import run
    from src.provenance.manifest import validate

    if name != "nonlinear-bridge" and not find_spec("ngsolve"):
        pytest.skip("Optional NGSolve")
    if name != "maxwell" and not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional ngspice")
    if "bridge" in name:
        pytest.importorskip("mujoco")
        pytest.importorskip("magpylib")
    app = QApplication.instance() or QApplication([])
    path, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario=f"docs/examples/{name}.json",
    )
    report = json.loads(path.read_text())
    validate(report)
    assert gate["verdict"] == "REVIEW_REQUIRED", str(gate["failures"])[:500]
    dialog = ScenarioResults(None, report)
    dialog.show()
    app.processEvents()
    datasets = dict(fields(report))
    if name == "nonlinear-bridge":
        panel = dialog.findChild(Switching)
        for label in ["AH recovery diode (A)", "AH reverse branch (W)"]:
            panel.signal.setCurrentText(label)
            assert panel.plot.key == label
    elif name == "die-bridge":
        assert max(datasets["Die AH temperature · °C"][1]) > 20
        traces = dialog.findChild(Timeline)
        traces.slider.setValue(0)
        plot = dialog.findChild(FieldView)
        initial = plot.field[1].copy()
        traces.slider.setValue(traces.slider.maximum())
        assert np.any(plot.field[1] != initial)
    else:
        assert max(datasets["Conductor temperature · °C"][1]) > 20
        assert max(datasets["Eddy heating · W/m³"][1]) > 0
        if name == "cell-loops":
            panel = dialog.findChild(CellLoops)
            assert panel.core.count() > 1
            panel.core.setCurrentIndex(1)
            panel.slider.setValue(1)
            assert panel.plot.index == 1
    dialog.close()


def test_modelling_workflow(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.desktop import window, modelling
    from src.cad.kernel import load_step
    from src.cad.project import Project

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(window, "FILES", tmp_path)
    failures = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, msg: failures.append(msg)
    )
    owner = window.Window()
    owner.show()
    owner.actions_by_id["modelNew"].trigger()
    app.processEvents()
    w = owner.findChild(modelling.Modeller)
    assert w and w.isVisible(), failures
    w.bindings.validate(w.bindings.current)
    answers = iter(
        [
            dict(id="Plate", plane="XY"),
            dict(name="height", expression="6"),
            dict(id="Block", sketch="Plate", depth="height"),
            dict(expression="12"),
        ]
    )
    monkeypatch.setattr(modelling, "ask", lambda *_: next(answers))
    w.actions["rectangle"].trigger()
    app.processEvents()
    for xy in [(0, 0), (20, 10)]:
        QTest.mouseClick(w.canvas, Qt.LeftButton, pos=w.canvas.screen(xy).toPoint())
    app.processEvents()
    assert len(w.canvas.points) == 2, failures
    w.command("select")
    QTest.mousePress(w.canvas, Qt.LeftButton, pos=w.canvas.screen((20, 10)).toPoint())
    QTest.mouseRelease(w.canvas, Qt.LeftButton, pos=w.canvas.screen((30, 15)).toPoint())
    assert w.canvas.points["p2"] == (30, 15)
    w.command("undo")
    assert Project.open(w.recovery).data == w.project.data
    w.command("parameter")
    w.command("extrude")
    app.processEvents()
    assert w.preview.parts[0]["id"] == "Block"
    assert w.project.model.shape().volume == pytest.approx(1200)
    w.tree.setCurrentItem(w.tree.topLevelItem(0).child(0))
    w.command("edit")
    assert w.project.model.shape().volume == pytest.approx(2400)
    w.command("undo")
    assert w.project.model.shape().volume == pytest.approx(1200)
    w.command("redo")
    QTest.mouseClick(w.preview, Qt.RightButton)
    assert w.finder.isVisible()
    w.finder.search.setText("chamfer")
    assert w.finder.results.count() == 1
    w.finder.dismiss()
    path = tmp_path / "test.rcad"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    w.command("save")
    assert not w.recovery.exists() and Project.open(path).data == w.project.data
    snapshots = []
    monkeypatch.setattr(owner, "load", lambda path: snapshots.append(load_step(path)))
    w.command("inspect")
    assert snapshots[0].volume == pytest.approx(2400)
    assert not failures
    owner.close()


def test_model_recovery(tmp_path, monkeypatch):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication, QMessageBox
    from src.desktop import window, modelling
    from src.cad.project import Project

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(window, "FILES", tmp_path)
    copy = tmp_path / "autosave.rcad"
    Project.open(Path("docs/examples/plate.rcad")).save(copy)
    owner = window.Window()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    owner.modeller()
    w = owner.findChild(modelling.Modeller)
    assert w.path is None and w.saved is None and w.preview.parts
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Cancel)
    assert not w.close() and copy.exists()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Discard)
    assert w.close() and not copy.exists()
    owner.close()


def test_modelling_forms(tmp_path):
    """Drive the real modal forms, including the default plane, constraint and feature selectors."""
    from PySide6.QtWidgets import QApplication, QLineEdit
    from PySide6.QtCore import QTimer
    from src.desktop.modelling import Modeller

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path)
    w.show()

    def submit(command, **settings):
        def fill():
            dialog = app.activeModalWidget()
            for field, text in settings.items():
                dialog.findChild(QLineEdit, field).setText(text)
            dialog.accept()

        QTimer.singleShot(0, fill)
        w.command(command)

    submit("sketch", id="Bore")
    w.draw("circle", [(None, (0, 0)), (None, (2, 0))])
    submit("parameter", name="radius", expression="3")
    submit("constraint", value="radius")
    submit("extrude", depth="5")
    assert w.project.model.shape().volume == pytest.approx(45 * np.pi)
    submit("plane", id="Upper", offset="radius * 3")
    assert w.project.model.planes["Upper"].origin.Z == pytest.approx(9)
    w.path = tmp_path / "saved.rcad"
    w.save()
    w.close()


def test_modelling_pick_preview_and_repair(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QLineEdit
    from PySide6.QtCore import QTimer
    from src.desktop.modelling import Modeller
    from src.desktop import cad_tools
    from src.desktop.view import View

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path)
    w.project.add("stock", "Block", origin=[0, 0, 0], size=[10, 20, 5])
    w.refresh()
    w.show()
    w.command("face")
    w.preview.hit.emit(0, [[5, 10, 30], [0, 0, -1]])
    assert "Face1" in w.project.model.anchors
    volumes = []

    def change():
        dialog = app.activeModalWidget()
        dialog.findChild(QLineEdit, "distance").setText("3")

        def verify():
            view = dialog.findChild(View)
            volumes.append(view.points[:, 2].max())
            dialog.accept()

        QTimer.singleShot(500, verify)

    QTimer.singleShot(10, change)
    w.command("offsetFace")
    assert volumes == pytest.approx([8])
    assert w.project.model.shape().volume == pytest.approx(1600)
    draft = w.project.data
    ref = draft["features"][1]["reference"]
    original = ref.copy()
    ref["center"] = [0, 0, 0]
    monkeypatch.setattr(cad_tools, "repick", lambda *_: original)
    w.apply_edit(draft)
    assert w.project.data["features"][1]["reference"] == original
    w.path = tmp_path / "test.rcad"
    w.save()
    w.close()


def test_project_study_worker(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from src.cad.studies import attach
    from src.desktop.modelling import Modeller

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path)
    w.project.parameter("width", 5)
    w.project.add("stock", "Block", origin=[0, 0, 0], size=["width", 5, 5])
    attach(
        w.project,
        "mass",
        dict(
            version=1,
            materials={
                "solid_1": dict(name="example", source="synthetic", density_kg_m3=1000)
            },
        ),
    )
    w.refresh()
    w.command("studies")
    panel = w.studies

    def wait():
        for _ in range(600):
            if not panel.job and not panel.timer.isActive():
                break
            QTest.qWait(50)
        assert panel.state.text().startswith("Current"), panel.state.text()

    panel.start()
    wait()
    w.project.parameter("width", 10)
    w.refresh()
    assert "Outdated" in panel.state.text()
    panel.auto.setChecked(True)
    wait()
    assert (
        len(panel.records["mass"]) == 2
        and panel.comparison.toPlainText().count("solid_1 · example") == 2
    )
    w.path = tmp_path / "bound.rcad"
    w.save()
    w.close()
    reopened = Modeller(None, tmp_path, tmp_path / "bound.rcad")
    assert len(reopened.studies.records["mass"]) == 2
    assert reopened.studies.state.text().startswith("Current")
    reopened.close()


def test_embedded_modelling_phase(tmp_path, monkeypatch):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.desktop import window

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(window, "FILES", tmp_path)
    owner = window.Window()
    owner.show()
    app.processEvents()
    owner.collapse.click()
    targets = (
        "modelling",
        "properties",
        "find",
        "profile",
        "measure",
        "checks",
        "report",
    )
    assert tuple(phase[2] for phase in window.PHASES) == targets
    for number, target in enumerate(targets, 1):
        assert (
            owner.actions_by_id["phase." + target].shortcut().toString()
            == f"Alt+{number}"
        )
    owner.rail.buttons[0].click()
    app.processEvents()
    editor = owner.editor
    assert editor.window() is owner and not editor.isWindow()
    assert (
        owner.in_modelling and editor.menus.isVisible() and not owner.menus.isVisible()
    )
    assert owner.rail.buttons[0].isChecked() and owner.rail.isVisible()
    assert not owner.dock.isVisible() and not owner.space.isVisible()
    owner.load(Path("docs/examples/plate.rcad"))
    assert editor is owner.editor
    editor.command("studies")
    editor.project.parameter("width", 80)
    editor.refresh()
    assert "*" in owner.windowTitle()
    editor.preview.zoom = 1.5
    owner.collapse.click()
    assert all(bar.isHidden() for bar in editor.bars)
    QTest.keyClick(owner, Qt.Key_5, Qt.AltModifier)
    app.processEvents()
    assert not owner.in_modelling and owner.strip.isHidden()
    assert owner.dock.isVisible() and owner.menus.isVisible()
    assert not editor.menus.isVisible() and not editor.studies.isVisible()
    owner.collapse.click()
    assert owner.strip.isVisible()
    QTest.keyClick(owner, Qt.Key_1, Qt.AltModifier)
    app.processEvents()
    assert editor is owner.editor and editor.isVisible() and editor.studies.isVisible()
    assert editor.preview.zoom == 1.5
    assert editor.project.model.number("width") == 80
    assert all(bar.isHidden() for bar in editor.bars)
    owner.collapse.click()
    assert all(bar.isVisible() for bar in editor.bars)
    QTest.keyClick(owner, Qt.Key_Z, Qt.ControlModifier)
    assert editor.project.model.number("width") == 60
    QTest.keyClick(owner, Qt.Key_L)
    assert editor.canvas.tool == "line"
    QTest.keyClick(owner, Qt.Key_Escape)
    assert not editor.canvas.tool
    editor.project.parameter("width", 72)
    editor.refresh()
    owner.phase("properties")
    assert owner.strip.isVisible()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Cancel)
    assert not owner.close() and editor.recovery.exists()
    owner.actions_by_id["modelNew"].trigger()
    assert editor.project.model.number("width") == 72
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Discard)
    assert owner.close() and not editor.recovery.exists()


def test_modelling_snapshot_roundtrip(request, monkeypatch):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtTest import QTest
    from src.desktop import window

    app = QApplication.instance() or QApplication([])
    # The inspection worker accepts project snapshots only under build/gui.
    window.FILES.mkdir(parents=True, exist_ok=True)
    folder = TemporaryDirectory(dir=window.FILES)
    request.addfinalizer(folder.cleanup)
    monkeypatch.setattr(
        window,
        "FILES",
        Path(folder.name).relative_to(Path.cwd())
        if Path(folder.name).is_absolute()
        else Path(folder.name),
    )
    prompts = []

    def discard(*args):
        prompts.append(args[1])
        return QMessageBox.Discard

    monkeypatch.setattr(QMessageBox, "question", discard)
    owner = window.Window()
    owner.show()
    owner.load(Path("docs/examples/plate.rcad"))
    editor = owner.editor
    editor.project.parameter("width", 70)
    editor.refresh()
    editor.command("inspect")
    assert not owner.in_modelling and owner.rail.target == "measure"
    assert not prompts and editor.recovery.exists()
    for _ in range(600):
        if not owner.job:
            break
        QTest.qWait(50)
    assert not owner.job and len(owner.view.parts) == 1, owner.report.toPlainText()
    assert owner.view.parts[0]["volume"] == pytest.approx(
        editor.project.model.shape().volume
    )
    digest = owner.digest
    owner.phase("modelling")
    assert owner.editor is editor and editor.project.past
    editor.command("undo")
    owner.phase("checks")
    assert owner.digest == digest and not prompts
    assert "Outdated" in owner.snapshot_status.text()
    owner.snapshot_status.click()
    for _ in range(600):
        if not owner.job:
            break
        QTest.qWait(50)
    assert "Current" in owner.snapshot_status.text() and owner.digest != digest
    owner.close()


def test_plate_draft(tmp_path):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.modelling import Modeller
    from src.cad.project import Project

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path, Path("docs/examples/plate.rcad"))
    original = w.project.data
    for end in ("cancelDraft", "applyDraft"):
        w.command("draft")
        data = w.draft.data
        data["features"][0]["entities"].clear()
        w.draft.apply(data)
        w.refresh()
        assert "Pad" in w.draft_label.text()
        with pytest.raises(ValueError, match="Pad"):
            w.command("applyDraft")
        assert w.project.data == original and not w.recovery.exists()
        with pytest.raises(ValueError, match="draft"):
            w.command("inspect")
        w.draw("rectangle", [(None, (-20, -20)), (None, (20, 20))])
        w.command(end)
    assert list(w.project.model.outputs) == ["Rim"]
    assert Project.open(w.recovery).data == w.project.data != original
    w.command("undo")
    assert w.project.data == original
    w.close()
    app.processEvents()


def test_insert_cut_before_rim(tmp_path):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from src.desktop.modelling import Modeller

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path, Path("docs/examples/plate.rcad"))
    p = w.project
    original = p.data
    with pytest.raises(ValueError, match="Pad must follow Plate"):
        p.move("Pad", -1)
    with pytest.raises(ValueError, match="Pad, Rim"):
        p.toggle("Plate")
    assert p.data == original
    w.tree.setCurrentItem(w.tree.topLevelItem(2))
    w.command("insert")
    w.draft.add(
        "hole", "Drill", body="Pad", plane="Pad:Z+", x=18, y=0, diameter=6, depth=8
    )
    w.command("applyDraft")
    assert p.data["features"][-1]["body"] == "Drill"
    assert list(p.model.outputs) == ["Rim"]
    p.add("point", "Datum", xyz=[0, 0, 0])
    p.move("Datum", -1)
    assert p.data["features"][-2]["id"] == "Datum"
    for _ in range(3):
        p.undo()
    assert p.data == original
    w.close()
    app.processEvents()


def test_canvas_snap_and_dimensions(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.desktop import modelling

    app = QApplication.instance() or QApplication([])
    w = modelling.Modeller(None, tmp_path)
    w.project.add(
        "sketch",
        "sk",
        plane="XY",
        points={"a": [0, 0], "b": [10, 0], "c": [3, -5], "d": [3, 5]},
        entities=[dict(kind="line", points=list(pair)) for pair in ("ab", "cd")],
        free=["b"],
        constraints=[dict(kind="dx", points=["a", "b"], value=10)],
    )
    w.refresh()
    w.show()
    app.processEvents()
    c = w.canvas
    c.choose("line")
    assert c.locate(c.screen((3.2, 0))) == (None, (3, 0))
    assert c.locate(c.screen((5.2, 0))) == (None, (5, 0))
    c.choose("")
    monkeypatch.setattr(
        modelling,
        "ask",
        lambda *_: dict(kind="dx", points="a b", value="12", release_last_point=False),
    )
    QTest.mouseDClick(c, Qt.LeftButton, pos=c.labels[0].center().toPoint())
    assert w.project.model.sketches["sk"].points["b"][0] == pytest.approx(12)
    w.path = tmp_path / "test.rcad"
    w.save()
    w.close()


def test_superseded_preview_is_discarded():
    from PySide6.QtWidgets import QApplication, QDialog, QFormLayout
    from src.desktop.cad_tools import Preview
    from src.cad.project import Project
    from PySide6.QtCore import QThreadPool

    app = QApplication.instance() or QApplication([])
    dialog = QDialog()
    preview = Preview(dialog, QFormLayout(dialog), [], dict, lambda _: Project().model)
    preview.timer.stop()
    preview.start()
    stale = preview.task.stop
    preview.cancel()
    preview.start()
    preview.display(stale, [], "stale")
    assert stale.is_set() and preview.message.text() != "stale"
    assert QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    assert preview.message.text().startswith("Preview")
    dialog.reject()


def test_repair_split_selection_in_transaction(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from src.cad.topology import pick
    from src.cad.project import Project
    from src.desktop.modelling import Modeller
    from src.desktop import cad_tools

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path)
    p = w.project
    p.add("stock", "Block", origin=[0, 0, 0], size=[10, 20, 5])
    ray = [[5, 3, 10], [0, 0, -1]]
    p.add(
        "anchor",
        "Top",
        body="Block",
        reference=pick(p.model.solids["Block"], "face", ray, 0.01),
    )
    p.add("stock", "Groove", origin=[-1, 8, 4], size=[12, 2, 2])
    p.add("cut", "Split", body="Block", tool="Groove")
    original = p.data
    change = p.data
    change["features"].append(
        dict(id="Lift", kind="offsetFace", body="Split", face="Top", distance=1)
    )
    monkeypatch.setattr(cad_tools, "repick", lambda *_: None)
    with pytest.raises(ValueError, match="cancelled"):
        w.apply_edit(change)
    assert p.data == original

    def choose(owner, body, solid, kind, context):
        assert body == "Split" and "Lift" in context
        return pick(solid, kind, ray, 0.01)

    monkeypatch.setattr(cad_tools, "repick", choose)
    w.apply_edit(change)
    assert p.data["features"][-1]["face"] == "Repair1"
    assert Project.open(w.recovery).model.shape().volume == pytest.approx(1060)
    p.undo()
    assert p.data == original
    w.path = tmp_path / "repaired.rcad"
    w.save()
    w.close()
    app.processEvents()


def test_repair_hidden_face_by_centre():
    import build123d as b
    from PySide6.QtWidgets import QApplication, QComboBox, QDialogButtonBox
    from PySide6.QtCore import QTimer
    from src.desktop.cad_tools import PickView, repick
    from src.cad.topology import resolve

    app = QApplication.instance() or QApplication([])
    solid = b.Solid.make_box(4, 5, 6)
    checked = []

    def select():
        dialog = app.activeModalWidget()
        choices = dialog.findChild(QComboBox)
        ok = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
        checked.append(choices.count() == 7 and not ok.isEnabled())
        choices.setCurrentIndex(2)
        checked.append(bool(dialog.findChild(PickView).outlines) and ok.isEnabled())
        dialog.accept()

    QTimer.singleShot(5, select)
    ref = repick(None, "Block", solid, "face")
    assert all(checked) and resolve(solid, ref).is_same(solid.faces()[1])


def test_cursor_prefix_search_and_alt_selection(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel
    from PySide6.QtTest import QTest
    from src.desktop.modelling import Modeller

    app = QApplication.instance() or QApplication([])
    editor = Modeller(None, tmp_path)
    editor.show()
    app.processEvents()
    finder = editor.finder
    calls = []
    action = editor.actions["chamfer"]
    action.triggered.disconnect()
    action.triggered.connect(lambda: calls.append("chamfer"))

    def rows():
        return [finder.results.item(i) for i in range(finder.results.count())]

    def names():
        return {row.text() for row in rows()}

    def hint(row):
        return finder.results.itemWidget(row).findChild(QLabel, "key").text()

    QTest.mouseClick(editor.canvas, Qt.RightButton, pos=editor.canvas.rect().center())
    assert finder.search.hasFocus()
    original = names()
    QTest.keyClick(app.focusWidget(), Qt.Key_C)
    assert finder.isVisible() and finder.search.text() == "c"
    assert {"Circle", "Chamfer"} <= names()
    assert all(name.casefold().startswith("c") for name in names())
    assert "New sketch" not in names()
    letters = [hint(row) for row in rows() if row.flags() & Qt.ItemIsEnabled]
    assert len(letters) == len(set(letters))
    QTest.keyClick(app.focusWidget(), Qt.Key_H)
    assert names() == {"Chamfer"}
    QTest.keyClick(finder.search, Qt.Key_Backspace)
    assert "Circle" in names()
    QTest.keyClick(finder.search, Qt.Key_Backspace)
    assert names() == original
    QTest.keyClicks(finder.search, "CH")
    QTest.keyClick(finder.search, Qt.Key_V, Qt.AltModifier)
    assert finder.search.text() == "CH" and names() == {"Chamfer"} and not calls
    right_alt_click(finder.search, ord(hint(rows()[0])))
    app.processEvents()
    assert calls == ["chamfer"] and not finder.isVisible()
    editor.close()


def test_cursor_filtered_mouse_selection():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src.desktop.window import Window

    app = QApplication.instance() or QApplication([])
    w = Window()
    w.show()
    app.processEvents()
    w.open_finder()
    f = w.finder
    QTest.keyClicks(f.search, "istance")
    assert f.results.item(0).text() == "No matching tools"
    QTest.keyClick(f.search, Qt.Key_Return)
    assert f.isVisible()
    f.search.clear()
    QTest.keyClicks(f.search, "top")
    app.processEvents()
    assert f.results.count() == 1
    pos = f.results.visualItemRect(f.results.item(0)).center()
    QTest.mouseMove(f.results.viewport(), pos)
    QTest.mouseClick(f.results.viewport(), Qt.LeftButton, pos=pos)
    app.processEvents()
    assert w.space.active.name == "Top" and not f.isVisible()
    w.close()


@pytest.mark.parametrize("modelling", [False, True])
def test_rotary_tiles_follow_all_prefixes(tmp_path, modelling):
    from PySide6.QtWidgets import QApplication, QLabel
    from src.desktop.modelling import Modeller
    from src.desktop.window import Window

    app = QApplication.instance() or QApplication([])
    w = Modeller(None, tmp_path) if modelling else Window()
    w.resize(1200, 820)
    w.show()
    app.processEvents()
    f = w.finder
    f.popup(w.mapToGlobal(w.rect().center()))
    categories = [tile.accessibleName() for tile in f.tiles]
    names = [a.text().replace("&&", "&") for k, a in f.actions.items() if k != "finder"]
    for prefix in sorted(
        {name[:length].casefold() for name in names for length in (1, 2)} | {"zzzzz"}
    ):
        f.search.setText(prefix)
        assert [t.accessibleName() for t in f.tiles] == sorted(
            (name for name in names if name.casefold().startswith(prefix)),
            key=str.casefold,
        )
        assert all(t.isHidden() for t in f.pool[len(f.tiles) :])
        hints = []
        for i, tile in enumerate(f.tiles):
            assert tile.isVisible() and f.rect().contains(tile.geometry())
            assert not any(
                tile.geometry().intersects(other.geometry()) for other in f.tiles[:i]
            )
            if tile.isEnabled():
                hint = tile.findChild(QLabel, "key").text()
                hints.append(hint)
                assert f.row_keys[hint] == f.results.item(i)
        assert len(set(hints)) == len(hints)
    f.search.clear()
    assert [tile.accessibleName() for tile in f.tiles] == categories
    w.close()


def test_rotary_click_and_menu_mnemonic_conflict():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel
    from src.desktop.window import Window

    app = QApplication.instance() or QApplication([])
    w = Window()
    w.show()
    app.processEvents()
    # The workspace's phase shortcuts must stay outside the active Finder.
    w.open_finder()
    f = w.finder
    QTest.keyClick(f.search, Qt.Key_1, Qt.AltModifier)
    assert not w.in_modelling and f.isVisible()
    QTest.keyClicks(f.search, "ri")
    (tile,) = f.tiles
    assert tile.accessibleName() == "Right"
    QTest.mouseMove(tile, tile.rect().center())
    app.processEvents()
    assert f.focus_label.isVisible() and f.focus_label.text() == "Right"
    QTest.mouseClick(tile, Qt.LeftButton)
    app.processEvents()
    assert not f.isVisible() and w.space.active.name == "Right"
    w.open_finder()
    QTest.keyClicks(f.search, "fr")
    (front,) = f.tiles
    tag = front.findChild(QLabel, "key")
    assert tag.text() == "F"
    assert "Right Alt" in f.heading.text()
    QTest.keyClick(f.search, Qt.Key_F, Qt.AltModifier)
    assert f.isVisible() and not tag.property("altHeld")
    right_alt(f.search, True, altgr=True)
    assert tag.property("altHeld")
    QTest.keyClick(f.search, Qt.Key_F)
    right_alt(f.search, False, altgr=True)
    assert not tag.property("altHeld")
    app.processEvents()
    assert not f.isVisible() and w.space.active.name == "Front"
    assert not app.activePopupWidget()
    w.close()


def test_right_alt_reserved_outside_finder():
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src.desktop.window import Window, ShortcutDialog

    app = QApplication.instance() or QApplication([])
    w = Window()
    w.show()
    app.processEvents()
    w.bindings.current["grid"] = "Alt+J"
    w.apply_shortcuts()
    grid = w.actions_by_id["grid"]
    initial = grid.isChecked()
    for key in (Qt.Key_1, Qt.Key_J, Qt.Key_F):
        right_alt_click(w, key)
        if w.finder.isVisible():
            w.finder.dismiss()
    app.processEvents()
    assert not app.activePopupWidget() and not w.in_modelling
    assert grid.isChecked() == initial
    QTest.keyClick(w, Qt.Key_J, Qt.AltModifier)
    assert grid.isChecked() != initial

    dialog = ShortcutDialog(w, w.bindings)
    original = dialog.capture.keySequence()
    right_alt_click(dialog.capture, Qt.Key_J)
    assert dialog.capture.keySequence() == original
    dialog.close()

    w.open_finder()
    f = w.finder
    f.search.setText("gr")
    right_alt(f.search, True, altgr=True)
    QApplication.sendEvent(
        f.search, QKeyEvent(QEvent.KeyPress, Qt.Key_G, Qt.GroupSwitchModifier, "ŋ")
    )
    right_alt(w, False, altgr=True)
    app.processEvents()
    assert not f.isVisible() and grid.isChecked() == initial
    assert not f.right_alt.held
    w.close()


@pytest.mark.parametrize("modelling", [False, True])
def test_right_alt_toggle_at_cursor(tmp_path, monkeypatch, modelling):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent, QCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit
    from src.desktop import window

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(window, "FILES", tmp_path)
    w = window.Window()
    w.show()
    if modelling:
        w.modeller()
    app.processEvents()
    owner = w.editor if modelling else w
    f = owner.finder
    pos = owner.mapToGlobal(owner.rect().center())
    QCursor.setPos(pos)
    app.processEvents()
    right_alt(app.focusWidget() or owner, True)
    assert f.isVisible() and f.search.hasFocus()
    assert f.mapToGlobal(f.anchor) == pos
    if modelling:
        assert not w.finder.isVisible()
    right_alt(f.search, False)
    assert f.isVisible()
    QTest.keyClicks(f.search, "re")
    right_alt(f.search, True)
    assert f.isVisible() and f.search.text() == "re"
    for kind in (QEvent.KeyRelease, QEvent.KeyPress):
        QApplication.sendEvent(
            f.search,
            QKeyEvent(kind, Qt.Key_Alt, Qt.NoModifier, 108, 0xFFEA, 0, "", True),
        )
        assert f.isVisible()
    right_alt(f.search, False)
    assert not f.isVisible()

    right_alt(owner, True, altgr=True)
    assert f.isVisible() and not f.search.text()
    right_alt(f.search, False, altgr=True)
    assert f.isVisible()
    f.dismiss()

    field = QLineEdit(owner)
    field.show()
    field.setFocus()
    right_alt(field, True, altgr=True)
    assert not f.isVisible()
    right_alt(field, False, altgr=True)
    w.close()


def test_hold_right_alt_open_and_select(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src.desktop import window

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(window, "FILES", tmp_path)
    w = window.Window()
    w.show()
    app.processEvents()
    f = w.finder
    f.group = next(i for i, g in enumerate(f.groups) if g[0] == "Display")
    grid = w.actions_by_id["grid"]
    initial = grid.isChecked()
    right_alt(w, True)
    assert f.isVisible()
    QTest.keyClick(f.search, Qt.Key_G)
    right_alt(w, False)
    app.processEvents()
    assert not f.isVisible() and grid.isChecked() != initial

    right_alt(w, True)
    right_alt(f.search, False)
    QTest.keyClicks(f.search, "gr")
    right_alt(f.search, True)
    QTest.mouseClick(f.tiles[0], Qt.LeftButton)
    right_alt(w, False)
    app.processEvents()
    assert not f.isVisible() and grid.isChecked() == initial
    w.close()
