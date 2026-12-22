import json
from datetime import datetime

import pytest
from jsonschema import ValidationError

from src.provenance.manifest import new_manifest, read_input, write_manifest


def test_record(tmp_path):
    record = new_manifest()
    assert record["run_id"] != new_manifest()["run_id"]
    assert datetime.fromisoformat(record["timestamp"]).utcoffset().total_seconds() == 0
    source = tmp_path / "input.json"
    source.write_text("{}")
    assert read_input(record, source) == {}
    assert str(source) in record["inputs"]["sha256"]
    path = write_manifest(record, tmp_path)
    assert json.loads(path.read_text()) == record
    assert record["solvers"] == []
    record["gate"]["verdict"] = "invalid"
    with pytest.raises(ValidationError):
        write_manifest(record, tmp_path)
    assert json.loads(path.read_text())["gate"]["verdict"] == "ERROR"


def test_unwritable_destination(tmp_path):
    with pytest.raises(OSError):
        write_manifest(new_manifest(), write_manifest(new_manifest(), tmp_path))
