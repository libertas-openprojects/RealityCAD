import pytest
from src.gate.contracts.ol_000_001 import STEP
from src.gate.contracts.ol_000_001_fem import chamber, classify, params
from src.sim.calculix import Case
from src.sim.calculix.runner import ROOT
from src.provenance.run import Run
from src.validate.benchmarks import benchmark
from src.validate.verification import scan


@pytest.mark.skipif(
    not (ROOT / "m2-assets/ccx/bin/CalculiX").exists(), reason="staged ccx absent"
)
@pytest.mark.parametrize(
    "levels,scale,cause",
    [
        ([12, 8, 6], 1, None),
        ([17, 16, 8], 1, "finest change"),
        ([17, 16, 12], 2000, "persistent shortfall"),
    ],
)
def test_chamber(tmp_path, levels, scale, cause):
    job = Run(tmp_path, STEP)
    fem = job.structural()
    with job:
        job.fingerprint(STEP)
        case = Case(
            "vacuum",
            "buckling",
            params.STEEL_E_GPA * 1000,
            params.STEEL_NU,
            params.ATMOSPHERE_MPA * scale,
        )
        proof = benchmark(tmp_path, parent=job)
        verdict = scan(
            job,
            chamber(STEP),
            case,
            classify,
            levels,
            proof,
            "critical",
            retry_length=8,
        )
        job.gate.update(verdict=verdict, failures=[f["message"] for f in job.findings])
        fem.update(state="complete")
        fem.pop("reason")
        assert len(fem["history"]["vacuum"]) == 3 + (scale > 1)
        if cause:
            assert verdict == "FAIL" and any(cause in s for s in job.gate["failures"])
        else:
            assert verdict == "PASS"
            assert fem["credibility"]["vacuum"]["change"] <= 0.01
            assert job.record["results"]["quantities"]["vacuum/6/factor"]["value"] >= 3
