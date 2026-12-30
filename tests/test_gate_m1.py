import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

from src.gate import runner
from src.gate.contracts import ol_000_001 as ol
from src.provenance.manifest import validate


def test_cli_baseline(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.gate",
            ol.STEP,
            "--contract",
            "ol-000-001",
            "--output",
            tmp_path,
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    record = json.loads(Path(report["manifest"]).read_text())
    validate(record)
    assert record["gate"]["verdict"] == "PASS"
    assert record["gate"]["checks_run"] == ["check_zero", *runner.ASSEMBLY_CHECKS]
    assert record["counts"]["completed"] == record["counts"]["candidates"]
    assert record["inputs"]["sha256"][str(ol.STEP)]
    assert set(record["timings_s"]) == {"total", *record["gate"]["checks_run"]}


def test_veto(tmp_path, monkeypatch):
    spy = Mock()
    monkeypatch.setattr(runner, "inspect_assembly", spy)
    path, gate = runner.run(
        ol.STEP, tmp_path, declarations="tests/fixtures/prohibited_hf.json"
    )
    validate(json.loads(path.read_text()))
    spy.assert_not_called()
    assert gate["verdict"] == "FAIL" and gate["checks_run"] == ["check_zero"]


def test_missing(tmp_path):
    path, gate = runner.run(tmp_path / "missing.step", tmp_path)
    validate(json.loads(path.read_text()))
    assert gate["verdict"] == "ERROR" and "interference" in gate["skipped"]


def test_incomplete_check(tmp_path, monkeypatch):
    monkeypatch.setattr(ol, "seating", Mock(side_effect=RuntimeError))
    path, gate = runner.run(ol.STEP, tmp_path)
    validate(json.loads(path.read_text()))
    assert gate["verdict"] == "ERROR" and "access" in gate["checks_run"]
