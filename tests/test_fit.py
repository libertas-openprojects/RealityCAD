from build123d import Pos
import pytest

from src.gate.contracts import ol_000_001 as ol
from src.provenance.run import Run


@pytest.fixture
def model(tmp_path):
    with Run(tmp_path, ol.SOURCE / "params.py") as run:
        run.fingerprint(ol.SOURCE / "params.py")
        p = ol.AssemblyParams()
        with run.stage("parametric fit regression"):
            yield run, ol.nominal(p), p
        run.gate.update(verdict="FAIL" if run.findings else "PASS",
                        failures=[f["message"] for f in run.findings])


def test_mounts_and_envelope(model):
    run, parts, p = model
    for check in (ol.seating, ol.envelope, ol.mounting):
        check(run, parts, p)
    assert not run.findings
    parts["ma_base"] = Pos(p.bed_x, 0, p.bed_t) * parts["ma_base"]
    for check in (ol.seating, ol.envelope, ol.mounting):
        check(run, parts, p)
    assert {"seating", "envelope"} <= {f["check"] for f in run.findings}


def test_blocked_bed(model):
    from build123d import Box
    run, parts, p = model
    parts["bed"] = Pos(0, 0, -p.bed_t/2) * Box(p.bed_x, p.bed_y, p.bed_t)
    ol.mounting(run, parts, p)
    assert len(run.findings) == len(list(ol.holes(p)))
