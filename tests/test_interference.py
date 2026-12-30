from build123d import Box, Pos
import pytest

from src.cad.interference import interference
from src.gate.contracts import ol_000_001 as ol
from src.provenance.run import Run


def measure(parts, output, exhaustive=False, threshold=ol.OVERLAP):
    with Run(output, ol.STEP if "ll_chamber" in parts else "synthetic") as run:
        if "ll_chamber" in parts:
            run.fingerprint(ol.STEP)
        with run.stage("interference"):
            interference(parts, run, threshold, exhaustive=exhaustive)
        run.gate.update(
            verdict="FAIL" if run.findings else "PASS",
            failures=[f["message"] for f in run.findings],
        )
    return run


@pytest.mark.parametrize("offset", [(0, 0, 1), (0, 1, 1), (1, 1, 1), (2, 0, 0)])
def test_contact_or_separation(tmp_path, offset):
    parts = {"bed": Box(1, 1, 1), "flange": Pos(*offset) * Box(1, 1, 1)}
    assert not measure(parts, tmp_path).findings


def test_equivalence(tmp_path):
    parts = {
        "bed": Box(4, 4, 4),
        "inside": Box(1, 1, 1),
        "side": Pos(2, 0, 0) * Box(1, 1, 1),
        "far": Pos(10, 0, 0) * Box(1, 1, 1),
    }
    run = measure(parts, tmp_path)
    assert run.counts["culled"] > 0
    assert run.findings == measure(parts, tmp_path, exhaustive=True).findings
    assert len(run.findings) == 2
    threshold = run.findings[0]["volume_mm3"]
    assert len(measure(parts, tmp_path, threshold=threshold).findings) == 1
    assert not measure(parts, tmp_path, threshold=threshold + 1).findings


def test_fixture_equivalence(tmp_path):
    from src.cad.assembly import load_assembly

    with Run(tmp_path, ol.STEP) as audit:
        audit.fingerprint(ol.STEP)
        with audit.stage("exhaustive comparison"):
            parts = load_assembly(
                ol.STEP, ol.nominal(ol.AssemblyParams()), ol.VOLUME_REL
            )
            fast = measure(parts, tmp_path)
            exact = measure(parts, tmp_path, exhaustive=True)
            assert fast.findings == exact.findings == []
            assert fast.record["results"] == exact.record["results"]
            assert fast.counts["completed"] == fast.counts["candidates"]
        audit.gate.update(verdict="PASS", failures=[])
