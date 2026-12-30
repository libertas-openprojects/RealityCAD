import json
from pathlib import Path
import pytest
from build123d import Pos

from scripts.fresh_design import submit
from src.gate import structural
from src.gate.contracts import ol_000_001 as ol
from src.gate.runner import run
from src.provenance.run import Run
from src.cad.assembly import load_assembly
from src.provenance.manifest import validate


def test_new_design_selection(tmp_path):
    step = submit(tmp_path)
    with Run(tmp_path, step) as job:
        job.fingerprint(step)
        with job.stage("verify chamber selection"):
            parts = load_assembly(step, ol.nominal(ol.AssemblyParams()), ol.VOLUME_REL)
            local = structural.selected_chamber(step, parts)
            assert local.is_valid
            parts["ll_chamber"] = Pos(1, 0, 0) * parts["ll_chamber"]
            with pytest.raises(ValueError, match="geometry differs"):
                structural.selected_chamber(step, parts)
        job.gate.update(verdict="PASS", failures=[])


def test_late_failure_blocks_note(tmp_path, monkeypatch):
    def completed(job, *args):
        job.record["fem"].update(state="complete")

    monkeypatch.setattr(structural, "assess", completed)
    spec = json.loads(Path("tests/fixtures/bom.json").read_text())
    spec["approved"] = {}
    bom = tmp_path / "unavailable.json"
    bom.write_text(json.dumps(spec))
    path, gate = run(ol.STEP, tmp_path, structural="mock", nominate_final=True, bom=bom)
    validate(json.loads(path.read_text()))
    assert not gate["final"] and gate["verdict"] == "FAIL"
    assert gate["feedback"][0]["check"] == "catalogue"
    assert "Incomplete" in path.with_suffix(".md").read_text()


def test_feedback_and_veto(tmp_path):
    _, gate = run(
        ol.STEP,
        tmp_path,
        declarations="tests/fixtures/prohibited_hf.json",
        systems="missing",
        coupled=True,
        bom="missing",
    )
    assert gate["checks_run"] == ["check_zero"]
    assert "HF" in gate["feedback"][0]["cause"]
    assert gate["feedback"][0]["action"]
