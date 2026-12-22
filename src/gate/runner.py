from math import isclose, prod
from pathlib import Path
from tempfile import TemporaryDirectory

from src.provenance.manifest import new_manifest, read_input, write_manifest
from .check_zero import POLICY, check_zero
from .models import validate_design

DEFERRED = {
    "assembly fit and interference": "M1 assembly fixture unavailable",
    "interfaces and systems": "Interface graph and coupled checks deferred",
    "simulation and validation": "No solvers or empirical measurements in M0",
    "electrical, thermal and HV safety": "Requires physical verification beyond declarations",
    "catalogue": "Mock-tested client only, live credentials pending",
}
LIMITS = [
    "Novel failures can escape screening. Critical paths require physical build and test.",
    "Process/device claims require empirical recipe-DOE evidence. No TCAD claim is made.",
    "DIY buildability requires human judgment and DFM review.",
]


def check_box(record, output):
    from src.cad.kernel import box_roundtrip

    dims = record["inputs"]["parameters"]["box_mm"]
    with TemporaryDirectory(dir=output) as temp:
        result = box_roundtrip(dims, Path(temp) / "box.step")
    expected = [*dims, prod(dims)]
    actual = [*result["size_mm"], result["volume_mm3"]]
    record["results"]["quantities"] = result
    record["results"]["uncertainty"] = {
        "basis": "Numerical comparison to declared box dimensions and their product only",
        "absolute_differences_mm": [abs(a-b) for a, b in zip(actual[:3], dims)],
        "absolute_difference_mm3": abs(actual[-1] - expected[-1]),
        "comparison": "Python math.isclose defaults, no fabrication tolerance inferred",
    }
    return result["valid"] and all(isclose(a, b) for a, b in zip(actual, expected, strict=True))


def run(design_path, output="manifests/runs"):
    record = new_manifest()
    gate = record["gate"]
    gate["limits"] = LIMITS
    gate["skipped"] = dict(DEFERRED, check_zero="Input validation incomplete",
                           cad="Check zero did not pass")
    record["assumptions"] = [
        "Design declarations are complete and use individual policy names or aliases.",
        "PASS applies only to checks listed as run.",
    ]
    record["inputs"]["model_files"] = [str(design_path)]
    # Refuse to start without a durable record. A crash leaves an incomplete ERROR.
    write_manifest(record, output)
    stage = "policy load"
    try:
        policy = read_input(record, POLICY)
        record["policy_version"] = policy["version"]
        stage = "design validation"
        design = read_input(record, design_path)
        validate_design(design)
        record["design_version"] = design.pop("design_version")
        record["inputs"]["parameters"] = design
        stage = "check_zero"
        del gate["skipped"][stage]
        gate["checks_run"].append(stage)
        decision = check_zero(design, policy)
        gate.update(verdict=decision.verdict, failures=decision.reasons)
        if decision.verdict == "PASS":
            if "box_mm" in design:
                stage = "cad"
                del gate["skipped"][stage]
                gate["checks_run"].append(stage)
                if not check_box(record, output):
                    gate.update(verdict="FAIL", failures=["Invalid or mismatched STEP box"])
            else:
                gate["skipped"]["cad"] = "No synthetic box requested"
    except Exception as error:
        # Keep raw third-party diagnostics and file contents out of the report.
        reason = f"{stage} failed ({type(error).__name__})"
        if stage == "design validation" and type(error) is ValueError:
            reason += f" {error}"
        gate.update(verdict="ERROR", failures=[reason])
    path = write_manifest(record, output)
    return path, gate
