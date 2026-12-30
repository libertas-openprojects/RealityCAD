import json
import pytest
from src.gate.contracts.ol_000_001 import STEP
from src.redteam.__main__ import exercise
from src.provenance.manifest import validate


@pytest.mark.parametrize(
    "name", ["MCAS", "Challenger", "Therac-25", "Mars Climate Orbiter"]
)
def test_corpus(tmp_path, name):
    manifest, caught = exercise(STEP, "tests/fixtures/systems.json", name, tmp_path)
    parent = json.loads(manifest.read_text())
    validate(parent)
    child = json.loads((tmp_path / (parent["child"] + ".json")).read_text())
    validate(child)
    assert caught and child["gate"]["verdict"] == "FAIL"
    assert not any(f.get("error") for f in child["findings"])
