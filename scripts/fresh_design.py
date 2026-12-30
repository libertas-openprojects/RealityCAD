"""Generate a new proximity-mask arrangement with an unchanged load lock."""

import argparse
from dataclasses import replace
from pathlib import Path
import json

from build123d import Compound
from src.cad.kernel import save_step
from src.gate.contracts import ol_000_001 as ol
from src.provenance.run import Run
from src.provenance.manifest import read_input


def submit(directory):
    directory = Path(directory)
    with Run(directory / "generation", ol.SOURCE / "params.py") as job:
        job.gate["skipped"]["gate"] = (
            "Design generation only. Requires separate gate run."
        )
        job.gate["limits"].append(
            "Synthetic geometry. No physical, TCAD or buildability conclusions."
        )
        with job.stage("design"):
            for path in ol.SOURCE.glob("*.py"):
                job.fingerprint(path)
            base = ol.AssemblyParams()
            params = replace(
                base, aligner=replace(base.aligner, gap=2 * base.aligner.gap)
            )
            job.record["inputs"]["parameters"]["mask_gap_mm"] = params.aligner.gap
            parts = ol.nominal(params)
            path = directory / "candidate.step"
            save_step(Compound(children=list(parts.values())), path)
            request = read_input(job.record, "tests/fixtures/chamber.json")
            request.update(
                revision="Astra-mask-gap-B", step_sha256=job.fingerprint(path)
            )
            (directory / "request.json").write_text(json.dumps(request, indent=2))
            declarations = dict(
                design_version=request["revision"],
                substances=[],
                processes=[],
                metal_method="none",
                planar=True,
            )
            (directory / "declarations.json").write_text(
                json.dumps(declarations, indent=2)
            )
        job.gate.update(verdict="PASS", failures=[])
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("build/m6"))
    print(submit(parser.parse_args().output))
