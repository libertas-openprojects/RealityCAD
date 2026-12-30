import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.generate_m1_variants import generate
from src.provenance.manifest import validate


@pytest.fixture(scope="module")
def variants(tmp_path_factory):
    directory = tmp_path_factory.mktemp("variants")
    paths = {path.stem: path for path in generate(directory)}
    for manifest in (directory / "generation").glob("*.json"):
        validate(json.loads(manifest.read_text()))
    return paths


@pytest.mark.parametrize(
    "name, check, identifiers",
    [
        ("cross_module_interference", "interference", ["ll_chamber", "rie_vessel"]),
        ("floating_module", "seating", ["rie_vessel", "bed"]),
        ("sunk_module", "interference", ["rie_vessel", "bed"]),
        ("misaligned_mount", "mounting", ["ll_chamber", "bed"]),
        ("blocked_access", "access", ["rie column", "track_rail"]),
    ],
)
def test_bad_step(variants, name, check, identifiers, tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "src.gate", variants[name], "--output", tmp_path],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    record = json.loads(Path(report["manifest"]).read_text())
    validate(record)
    assert report["verdict"] == "FAIL"
    findings = record["findings"]
    assert not any(f.get("error") for f in findings)
    assert any(
        f["check"] == check and all(n in f["message"] for n in identifiers)
        for f in findings
    ), report["failures"]
    assert report["checks_run"][-1] == "access"
    assert record["counts"]["completed"] == record["counts"]["candidates"]
    if name == "cross_module_interference":
        assert any(f["check"] == "clearance" for f in findings)
    if name in ("floating_module", "sunk_module"):
        gap = next(
            f["delta_mm"] for f in findings if f.get("feature") == "rie_vessel to bed"
        )
        assert gap > 0 if name == "floating_module" else gap < 0
