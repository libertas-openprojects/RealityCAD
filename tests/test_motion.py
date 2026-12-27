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


def test_unresolved_boolean_is_not_clear(model, tmp_path, monkeypatch):
    from src.cad import interference

    def broken(*args):
        raise RuntimeError("Kernel failed")

    monkeypatch.setattr(interference, "common", broken)
    record = run(model, "solid_1", "X", 8, 2, output=tmp_path)
    assert record["gate"]["verdict"] == "ERROR"
    assert record["counts"]["frames"] == 3
    assert record["results"]["frames"][1]["errors"][0]["error"]


def test_cancel_retains_incomplete_record(model, tmp_path):
    frames = []
    with pytest.raises(InterruptedError):
        run(model, "solid_1", "X", 8, 8, output=tmp_path, emit=frames.append,
            cancelled=lambda: bool(frames))
    record = json.loads(next(tmp_path.glob("*.json")).read_text())
    validate(record)
    assert record["gate"]["verdict"] == "ERROR"
    assert record["results"]["frames"] == frames
