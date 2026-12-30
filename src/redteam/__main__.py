"""Inject only into existing fixture fields and require the expected findings."""

import argparse
import json
from pathlib import Path
from src.gate.runner import run
from src.provenance.run import Run
from src.provenance.manifest import read_input

CORPUS = Path(__file__).with_name("corpus.json")


def exercise(step, model, name, output):
    with Run(output, step) as job:
        job.fingerprint(step)
        job.gate["limits"].append(
            "Analogous faults only. Novel failures remain possible. "
            "No TCAD or DIY assessment. Critical paths need physical tests."
        )
        job.gate["skipped"]["physics"] = "Systems regression only"
        with job.stage("inject"):
            fault = read_input(job.record, CORPUS)[name]
            spec = read_input(job.record, model)
            job.record["fault"] = dict(name=name, **fault)
            for path, replacement in fault["patches"]:
                node = spec
                for field in path[:-1]:
                    node = node[field]
                original = node.pop(path[-1])
                if original == replacement:
                    raise ValueError("Fault would not change model")
                if replacement is not None:
                    node[path[-1]] = replacement
            variant = Path(output) / (job.record["run_id"] + ".model.json")
            variant.write_text(json.dumps(spec, indent=2))
        with job.stage("detect"):
            manifest, gate = run(step, output, systems=variant)
            result = read_input(job.record, manifest)
            job.record["child"] = result["run_id"]
            seen = {(f["check"], f.get("interface")) for f in result["findings"]}
            missing = [pair for pair in fault["expected"] if tuple(pair) not in seen]
            caught = gate["verdict"] == "FAIL" and not missing
            job.gate.update(
                verdict="PASS" if caught else "FAIL",
                failures=[] if caught else [f"{name} missed {missing}"],
            )
    return job.path, caught


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--output", type=Path, default=Path("manifests/runs"))
    args = parser.parse_args()
    outcomes = [
        exercise(args.step, args.model, name, args.output)
        for name in json.loads(CORPUS.read_text())
    ]
    for path, caught in outcomes:
        print(path, "caught" if caught else "missed")
    raise SystemExit(int(not all(caught for _, caught in outcomes)))
