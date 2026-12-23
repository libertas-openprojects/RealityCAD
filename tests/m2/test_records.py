import json
import pytest
from src.provenance.run import Run
from src.provenance.manifest import validate


def test_interrupted(tmp_path):
    job = Run(tmp_path, "input")
    job.structural()
    with pytest.raises(RuntimeError):
        with job:
            assert json.loads(job.path.read_text())["gate"]["verdict"] == "ERROR"
            job.checkpoint()
            raise RuntimeError("mesh failed")
    record = json.loads(job.path.read_text())
    validate(record)
    assert record["fem"]["reason"] == "mesh failed"
