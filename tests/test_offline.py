import json
from src.catalog.offline import check
from src.feedback import explain
from src.provenance.run import Run


def test_snapshot(tmp_path):
    with Run(tmp_path, "tests/fixtures/bom.json") as run:
        check(run, "tests/fixtures/bom.json")
        quote = run.record["catalogue"]
        assert quote["quoted_subtotal_usd"] == "2.50"
        assert quote["lines"][0]["selected"]["mpn"] == "TEST-1"
        assert not run.findings
        path = tmp_path / "unavailable.json"
        path.write_text(
            json.dumps(dict(lines=[dict(mpn="TEST-1", quantity=5)] * 2, approved={}))
        )
        check(run, path)
        run.gate.update(verdict="FAIL", failures=[f["message"] for f in run.findings])
        explain(run)
        assert "10 units" in run.gate["feedback"][0]["cause"]
        assert "alternate" in run.gate["feedback"][0]["action"]
