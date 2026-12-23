import json
import pytest
from src.sim.calculix.runner import ROOT
from src.validate.benchmarks import benchmark
from src.provenance.manifest import validate

pytestmark = pytest.mark.skipif(not (ROOT/"m2-assets/ccx/bin/CalculiX").exists(),
                               reason="staged ccx binary absent")


@pytest.mark.parametrize("name",["Euler","bar"])
def test_live(tmp_path,name):
    evidence = benchmark(tmp_path,name)
    assert evidence["passed"], evidence
    record = json.loads((tmp_path/(evidence["job"]+".json")).read_text())
    validate(record)
    assert {"mesh","solve","parse","deck"} <= record["timings_s"].keys()
    assert len(record["solvers"][0]["libraries"])==8
    assert record["results"]["uncertainty"][evidence["quantity"]]["confidence"]
