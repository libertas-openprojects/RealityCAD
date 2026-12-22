import json
import pytest
from jsonschema import ValidationError

from src.provenance.manifest import validate
from src.provenance.run import Run


def test_exception_record(tmp_path):
    with pytest.raises(RuntimeError):
        with Run(tmp_path, __file__) as run:
            assert json.loads(run.path.read_text())["gate"]["verdict"] == "ERROR"
            with run.stage("fixture"):
                run.fingerprint(__file__)
                raise RuntimeError
    data = json.loads(run.path.read_text())
    validate(data)
    assert data["counts"]["checks"] == 1
    assert data["inputs"]["sha256"][__file__]
    assert data["timings_s"]["total"] >= data["timings_s"]["fixture"]
    assert data["software"]["revision"]
    del data["counts"]
    with pytest.raises(ValidationError):
        validate(data)
