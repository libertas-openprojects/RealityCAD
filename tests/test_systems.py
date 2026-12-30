import json
from pathlib import Path
from src.gate.runner import run
from src.gate.contracts.ol_000_001 import STEP
from src.provenance.manifest import validate

MODEL = Path("tests/fixtures/systems.json")


def test_systems(tmp_path):
    path, gate = run(STEP, tmp_path, systems=MODEL)
    record = json.loads(path.read_text())
    validate(record)
    assert gate["verdict"] == "PASS"
    graph = record["systems"]
    assert {x["event"] for x in graph["paths"] if x["origin"] == "bed"} == {
        "wafer transfer blocked",
        "vacuum boundary lost",
    }
    assert (
        len({n for v in graph["physical"].values() for n in v[:2]})
        == record["counts"]["parts"]
    )
    assert {"ll_mount", "ma_mount", "rie_gap", "ll_gap", "ma_transfer"} <= graph[
        "physical"
    ].keys()


def test_missing_state_clearance_and_phantom(tmp_path):
    spec = json.loads(MODEL.read_text())
    spec["agent"].pop("ll_mount")
    spec["simulation"]["phantom"] = spec["agent"]["ma_mount"]
    mode = "on/transfer/closed/pump_loss"
    spec["states"][mode].pop("ll_gap")
    del spec["states"]["off/park/open/normal"]
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(spec))
    manifest, gate = run(STEP, tmp_path, systems=path)
    assert gate["verdict"] == "FAIL"
    findings = json.loads(manifest.read_text())["findings"]
    assert {f["interface"] for f in findings} == {
        "ll_mount",
        "phantom",
        "ll_gap",
        "assembly",
    }
    assert any(f["state"] == mode and "clearance" in f["message"] for f in findings)
