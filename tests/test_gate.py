import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from src.gate import runner
from src.provenance.manifest import validate

CLEAN = Path("tests/fixtures/clean_design.json")
BAD = CLEAN.with_name("prohibited_hf.json")


@pytest.mark.parametrize(
    "fixture, code, verdict", [(CLEAN, 0, "PASS"), (BAD, 1, "FAIL")]
)
def test_cli(tmp_path, fixture, code, verdict):
    result = subprocess.run(
        [sys.executable, "-m", "src.gate", fixture, "--output", tmp_path],
        text=True,
        capture_output=True,
    )
    assert result.returncode == code, result.stderr
    report = json.loads(result.stdout)
    record = json.loads(Path(report.pop("manifest")).read_text())
    validate(record)
    assert report == record["gate"]
    assert report["verdict"] == verdict
    assert report["limits"] and all(report["skipped"].values())
    assert record["solvers"] == []
    if code == 0:
        assert record["results"]["quantities"]["valid"]
        assert record["results"]["uncertainty"]


@pytest.mark.parametrize(
    "source, verdict",
    [
        (BAD.read_text(), "FAIL"),
        (CLEAN.read_text().replace("choline hydroxide", "silane"), "REVIEW_REQUIRED"),
        ("{", "ERROR"),
        ("{}", "ERROR"),
    ],
)
def test_stops_before_cad(tmp_path, monkeypatch, source, verdict):
    check = Mock()
    monkeypatch.setattr(runner, "check_box", check)
    design = tmp_path / "input.json"
    design.write_text(source)
    path, gate = runner.run(design, tmp_path)
    check.assert_not_called()
    assert gate["verdict"] == verdict and gate["failures"]
    assert "cad" in gate["skipped"]
    assert json.loads(path.read_text())["gate"] == gate
    if verdict == "FAIL":
        assert gate["checks_run"] == ["check_zero"]
        assert "HF" in gate["failures"][0]


@pytest.mark.parametrize(
    "effect, verdict", [(RuntimeError("private"), "ERROR"), (False, "FAIL")]
)
def test_geometry_failure(tmp_path, monkeypatch, effect, verdict):
    monkeypatch.setattr(runner, "check_box", Mock(side_effect=[effect]))
    path, gate = runner.run(CLEAN, tmp_path)
    assert gate["verdict"] == verdict and "private" not in path.read_text()


def test_no_run_without_record(tmp_path, monkeypatch):
    check = Mock()
    monkeypatch.setattr(runner, "check_zero", check)
    dest = tmp_path / "file"
    dest.touch()
    with pytest.raises(OSError):
        runner.run(CLEAN, dest)
    check.assert_not_called()
