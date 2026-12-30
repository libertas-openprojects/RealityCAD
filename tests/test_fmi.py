import json
from src.sim.fmi.coupling import run
from src.provenance.manifest import validate
from src.validate.credibility import audit


def test_fmi_live(tmp_path):
    path, gate = run(tmp_path)
    data = json.loads(path.read_text())
    validate(data)
    assert gate["verdict"] == "PASS"
    assert data["solvers"][0]["fmi"] == "2.0"
    evidence = data["coupling"]
    assert evidence["status"] == "numerically checked"
    assert not audit(evidence["results"], ["force", "rise"])
    assert evidence["results"]["quantities"]["force"]["value"] > 0
    assert len(list(tmp_path.glob("*/fmi/*.fmu"))) == 2
