import json
from math import pi

import pytest
from build123d import Cylinder

from src.cad.kernel import save_step
from src.desktop.measure import measure
from src.provenance.manifest import validate


def test_step_measurements(tmp_path):
    path = tmp_path / "cylinder.step"
    save_step(Cylinder(5, 10), path)
    top = ["solid_1", [[0, 0, 20], [0, 0, -1]]]
    side = ["solid_1", [[0, 20, 0], [0, -1, 0]]]
    for tool, picks, value in [
        ("radius", [side], 5),
        ("area", [top], pi * 25),
        ("angle", [side, top], 90),
        ("distance", [side, top], 50**0.5),
    ]:
        result = measure(path, tool, picks, tmp_path)
        assert result["value"] == pytest.approx(value)
    with pytest.raises(ValueError, match="cylindrical"):
        measure(path, "radius", [top], tmp_path)
    records = [json.loads(p.read_text()) for p in tmp_path.glob("*.json")]
    assert len(records) == 5
    assert sum(r["gate"]["verdict"] == "ERROR" for r in records) == 1
    for record in records:
        validate(record)
        assert "gate" in record["gate"]["skipped"]
