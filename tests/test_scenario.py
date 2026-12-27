import hashlib
import json

import pytest
from build123d import Box, Compound, Pos

from src.cad.kernel import save_step
from src.gate.runner import run
from src.provenance.manifest import validate
from src.sim.program import Move, Program


@pytest.fixture
def study(tmp_path):
    path = tmp_path / "blocks.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0)*Box(2, 2, 2)]), path)
    def submit(**request):
        doc = dict(version=1, model_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        spec = tmp_path / "study.json"
        spec.write_text(json.dumps({**doc, **request}))
        manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
        record = json.loads(manifest.read_text())
        validate(record)
        return record
    return submit


MATERIAL = dict(name="test", density_kg_m3=1000, source="synthetic unit test")


def test_combined_gate(study):
    program = Program([Move("solid_1", "X", 8, 0, 1, 8)]).encode()
    report = study(program=program, materials={"solid_1": MATERIAL})
    assert report["gate"]["verdict"] == "FAIL"
    assert report["gate"]["feedback"][0]["check"] == "motion"
    assert report["scenario"]["studies"]["materials"]["solid_1"]["mass_kg"] == pytest.approx(8e-6)
    assert report["counts"]["completed"] == 0
    assert len(report["results"]["frames"]) == 9
    program["moves"][0]["steps"] = 1
    assert study(program=program)["gate"]["verdict"] == "REVIEW_REQUIRED"
    program["moves"][0]["amount"] = -2
    assert study(program=program)["gate"]["verdict"] == "PASS"


def test_policy_before_geometry(study):
    record = study(materials={"solid_1": dict(MATERIAL, name="HF")})
    assert record["gate"]["verdict"] == "FAIL"
    assert record["gate"]["checks_run"] == ["check_zero"]
    assert study(bogus={})["gate"]["verdict"] == "ERROR"
    assert study(model_sha256="wrong", materials={})["gate"]["verdict"] == "ERROR"
