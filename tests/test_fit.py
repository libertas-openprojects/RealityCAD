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


def test_transfer_and_access(model):
    run, parts, p = model
    assert ol.planes(p) == ol.assembly.transfer_planes(p)
    ol.transfer(run, parts, p)
    ol.access(run, parts, p)
    assert not run.findings
    from build123d import Box
    z = ol.planes(p)
    parts["ma_wafer"] = Pos(0, 0, p.access_h*2) * parts["ma_wafer"]
    for i, (x, y, h) in enumerate([(0, p.rail_y, z["aligner_wafer"]),
                                   (p.loadlock_x, p.loadlock_y, z["loadlock_gate"]),
                                   (p.rie_x, p.rie_y, z["rie_door_top"]),
                                   (p.aligner_x, p.aligner_y, z["aligner_wafer"])]):
        parts[f"foreign_{i}"] = Pos(x, y, h) * Box(1, 1, 1)
    ol.transfer(run, parts, p)
    ol.access(run, parts, p)
    checks = [f["check"] for f in run.findings]
    assert checks.count("access") == 2
    assert {"transfer", "corridor", "exposure"} <= set(checks)
