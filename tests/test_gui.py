import json
from pathlib import Path
import pytest
from src.gui.worker import preview, inspect, resolve_model
from src.provenance.manifest import validate


def test_preview_and_gate_are_independent(tmp_path):
    path = resolve_model("baseline")
    scene = preview(path, tmp_path)
    assert scene["compatible"]
    assert sum(part["solids"] for part in scene["parts"]) == 30
    assert all(max(part["indices"]) < len(part["xyz"]) // 3 for part in scene["parts"])
    report = inspect(path, "geometry", tmp_path)["record"]
    validate(report)
    assert report["gate"]["verdict"] == "PASS"
    assert report["run_id"] != scene["preview"]


def test_imported_solid_is_view_only(tmp_path):
    from build123d import Box
    from src.cad.kernel import save_step

    path = tmp_path / "other.step"
    save_step(Box(2, 4, 6), path)
    result = preview(path, tmp_path)
    assert not result["compatible"]
    assert result["parts"][0]["volume"] == pytest.approx(48)
    with pytest.raises(ValueError):
        inspect(path, "structural", tmp_path)


def test_preview_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        preview(tmp_path / "absent.step", tmp_path)
    record = json.loads(next(tmp_path.glob("*.json")).read_text())
    validate(record)
    assert record["gate"]["verdict"] == "ERROR"
    with pytest.raises(ValueError):
        resolve_model("../anything")


def test_solver_does_not_block_previews():
    from src.gui.__main__ import queue_for

    with queue_for("/gate", "structural"):
        assert not queue_for("/open", "structural").locked()
        assert not queue_for("/gate", "geometry").locked()
        assert queue_for("/gate", "structural").locked()
