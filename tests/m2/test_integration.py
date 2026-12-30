import json
from unittest.mock import Mock
import pytest
from src.gate.runner import run
from src.gate.contracts.ol_000_001 import STEP
from src.gate import structural
from src.provenance.manifest import validate
from src.validate import note, report

SPEC = "tests/fixtures/chamber.json"


def test_veto(tmp_path, monkeypatch):
    spy = Mock()
    monkeypatch.setattr(structural, "benchmark", spy)
    path, gate = run(
        STEP,
        tmp_path,
        structural=SPEC,
        nominate_final=True,
        declarations="tests/fixtures/prohibited_hf.json",
    )
    spy.assert_not_called()
    record = json.loads(path.read_text())
    validate(record)
    assert record["fem"]["state"] == "blocked" and not gate["final"]
    assert "Incomplete" in path.with_suffix(".md").read_text()


def test_failed_regression(tmp_path, monkeypatch):
    monkeypatch.setattr(structural, "benchmark", lambda *args: {"passed": False})
    path, gate = run(STEP, tmp_path, structural=SPEC, nominate_final=True)
    assert gate["verdict"] == "FAIL" and "vacuum" in gate["skipped"]
    assert not gate["final"]


@pytest.mark.parametrize("damage", ["note", "uncertainty", "none", "exploration"])
def test_nomination(tmp_path, monkeypatch, damage):
    def evidence(job, name):
        fem = job.record["fem"]
        fem["history"][name] = [dict(job="test", length=1, nodes=1, quantity=name)]
        fem["credibility"][name] = dict(status="numerically checked", evidence={})
        for key in (name, name + "/factor"):
            report(job.record["results"], key, 1, 2, "1", "adjacent mesh", ["test"])

    def proof(output, name, job):
        evidence(job, name)
        return dict(name=name, current=True, passed=True, job="synthetic")

    def scan(job, *args, **kwargs):
        evidence(job, "vacuum")
        if damage == "uncertainty":
            job.record["results"]["quantities"]["bad"] = {"value": 1, "units": "mm"}

    if damage == "note":
        monkeypatch.setattr(note, "attach", Mock(side_effect=OSError))
    monkeypatch.setattr(structural, "benchmark", proof)
    monkeypatch.setattr(structural, "scan", scan)
    path, gate = run(
        STEP, tmp_path, structural=SPEC, nominate_final=damage != "exploration"
    )
    record = json.loads(path.read_text())
    validate(record)
    assert record["fem"]["final"] == (damage == "none")
    if damage == "uncertainty":
        assert gate["verdict"] == "FAIL"
