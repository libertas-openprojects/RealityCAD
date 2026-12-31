"""CAD work in a separate process. Display triangles never enter a gate decision."""

import gzip
import json
from pathlib import Path
import sys

from src.provenance.run import Run

RUNS = Path("manifests/runs")
FIXTURE = Path("tests/fixtures/ol-000-001")
VARIANTS = json.loads((FIXTURE / "variants/recipes.json").read_text())
PROFILES = ("geometry", "systems", "structural")


def resolve_model(key):
    if key == "baseline":
        return FIXTURE / "machine_assembly.step"
    if key in VARIANTS:
        folder = Path("build/m1")
        path = folder / (key + ".step")
        if not path.exists():
            from scripts.generate_m1_variants import generate

            list(generate(folder))
        return path
    raise ValueError("Unknown example")


def read_parts(path):
    from src.cad.assembly import read_parts as load_parts

    return load_parts(path)


def preview(path, output=RUNS):
    with Run(output, path) as job:
        job.gate["limits"].append(
            "Display triangles only. No engineering or safety decision."
        )
        job.gate["skipped"]["gate"] = (
            "Preview only. Run the separate gate on the original STEP."
        )
        job.record["design_version"] = path.stem
        source_revision = None
        if path.with_suffix(".source.json").exists():
            from src.cad.revisions import record_source

            source_revision = record_source(job, path)
        digest = job.fingerprint(path)
        with job.stage("STEP preview"):
            parts, compatible = read_parts(path)
            meshes = []
            for name, part in parts.items():
                bounds = part.bounding_box()
                verts, faces = part.tessellate(0.08, 0.18)
                if not faces:
                    raise ValueError("Empty display mesh")
                meshes.append(
                    dict(
                        id=name,
                        solids=len(part.solids()),
                        volume=part.volume,
                        min=list(bounds.min),
                        max=list(bounds.max),
                        xyz=[round(v, 5) for pt in verts for v in pt],
                        indices=[int(i) for tri in faces for i in tri],
                    )
                )
        job.counts.update(
            parts=len(parts), triangles=sum(len(p["indices"]) // 3 for p in meshes)
        )
        job.gate.update(verdict="PASS", failures=[])
    return dict(
        source_revision=source_revision,
        parts=meshes,
        compatible=compatible,
        sha256=digest,
        preview=job.record["run_id"],
    )


def inspect(path, profile, output=RUNS):
    from src.gate.runner import run

    if profile not in PROFILES:
        raise ValueError("Unknown gate profile")
    options = {}
    if path.with_suffix(".source.json").exists():
        options["inspection_snapshot"] = True
    if profile == "systems":
        options["systems"] = Path("tests/fixtures/systems.json")
    if profile == "structural":
        from src.gate.contracts.ol_000_001 import STEP

        if path.resolve() != STEP.resolve():
            raise ValueError("The structural example requires the reference assembly")
        options.update(
            structural=Path("tests/fixtures/chamber.json"), nominate_final=True
        )
    manifest, _ = run(path, output, **options)
    note = manifest.with_suffix(".md")
    return dict(
        record=json.loads(manifest.read_text()),
        note=note.read_text() if note.exists() else None,
    )


def respond(action, model, profile, dest, output=RUNS):
    path = Path(model) if model.startswith("build/gui/") else resolve_model(model)
    result = (
        preview(path, output) if action == "open" else inspect(path, profile, output)
    )
    Path(dest).write_bytes(
        gzip.compress(json.dumps(result, allow_nan=False).encode(), 1)
    )


def dispatch(action, model, profile, dest):
    if (action, model, profile) == ("gate", "baseline", "structural"):
        from . import bookworm

        if bookworm.needs_worker():
            from src.provenance.manifest import validate

            with Run(RUNS, FIXTURE / "machine_assembly.step") as job:
                job.gate["skipped"]["engineering checks"] = "See linked FINAL manifest."
                job.gate["limits"].append(
                    "Dispatch success only confirms delivery of the worker report."
                )
                with job.stage("Bookworm worker"):
                    uid = job.record["run_id"]
                    job.record["worker_image"] = bookworm.image()
                    bookworm.invoke(uid)
                    data = (RUNS / uid / "final.gz").read_bytes()
                    report = json.loads(gzip.decompress(data))["record"]
                    validate(report)
                    if report != json.loads(
                        (RUNS / uid / (report["run_id"] + ".json")).read_text()
                    ):
                        raise ValueError(
                            "Worker response differs from the saved gate manifest"
                        )
                    job.record["worker_run_id"] = report["run_id"]
                    Path(dest).write_bytes(data)
                job.gate.update(verdict="PASS", failures=[])
            return
    respond(action, model, profile, dest)


if __name__ == "__main__":
    dispatch(*sys.argv[1:])
