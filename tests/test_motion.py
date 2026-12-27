import json

import pytest
from build123d import Box, Compound, Pos

from src.cad.kernel import save_step
from src.provenance.manifest import validate
from src.sim.motion import run


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "pair.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0)*Box(2, 2, 2)]), path)
    return path


def test_motion_stream_and_manifest(model, tmp_path):
    frames = []
    record = run(model, "solid_1", "X", 8, 8, output=tmp_path, emit=frames.append)
    saved = json.loads((tmp_path / (record["run_id"]+".json")).read_text())
    validate(saved)
    assert saved["results"]["frames"] == frames
    assert saved["gate"]["verdict"] == "FAIL"
    assert [f["index"] for f in frames if f["hits"]] == [3, 4, 5]
    hit = frames[4]["hits"][0]
    assert hit["parts"] == ["solid_1", "solid_2"]
    assert hit["volume_mm3"] == pytest.approx(8)
    assert hit["min_mm"] == pytest.approx([3, -1, -1])
    assert frames[-1]["offset_mm"] == [8, 0, 0]


def test_swept_gap_and_separation(model, tmp_path):
    skipped = run(model, "solid_1", "X", 8, 1, output=tmp_path)
    assert not skipped["findings"]
    assert skipped["gate"]["verdict"] == "REVIEW_REQUIRED"
    assert skipped["counts"]["uncertain_intervals"] == 1
    away = run(model, "solid_1", "X", -8, 2, output=tmp_path)
    assert away["gate"]["verdict"] == "PASS"


def test_invalidated_model(model, tmp_path):
    with pytest.raises(ValueError, match="changed"):
        run(model, "solid_1", "Z", 5, 2, expected_hash="old", output=tmp_path)
    assert json.loads(next(tmp_path.glob("*.json")).read_text())["gate"]["verdict"] == "ERROR"
