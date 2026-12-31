"""Resolve a saved study against a freshly regenerated native project under the gate."""

import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from .assembly import read_parts
from .features import SIDES, side
from .project import Project, write


def revision(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def identities(data, names):
    return {
        f["id"]: f.get("binding_id")
        for f in data["features"]
        if f["id"] in names and not f.get("suppressed")
    }


def matches(project, spec):
    return spec["bodies"] == list(project.model.outputs) and spec[
        "bindings"
    ] == identities(project.data, spec["bindings"])


def attach(project, name, scenario):
    if not name.strip() or not project.model.outputs:
        raise ValueError("Choose a study name and build a solid")
    data = project.data
    doc = deepcopy(scenario)
    doc.pop("model_sha256", None)
    if "program" in doc:
        doc["program"].pop("model_sha256", None)
    bound = set(project.model.outputs)
    for field in ("fixed", "loaded"):
        selector = doc.get("part", {}).get(field, "")
        if isinstance(selector, str) and selector.startswith("@"):
            if selector[1:] not in project.model.anchors:
                raise ValueError(f"Unknown face reference {selector}")
            bound.add(selector[1:])
    for feature in data["features"]:
        if feature["id"] in bound:
            feature.setdefault("binding_id", uuid4().hex)
    data.setdefault("studies", {})[name] = dict(
        bodies=list(project.model.outputs),
        bindings=identities(data, bound),
        scenario=doc,
    )
    project.apply(data)


def boundary(model, body, selector):
    solid = model.outputs[body]
    if selector.startswith("@"):
        face = model.anchor(selector[1:], body, "face")
        options = []
        for name in SIDES:
            try:
                match = side(solid, name)
            except ValueError:
                continue
            if face.is_same(match):
                options.append(name)
        if len(options) != 1:
            raise ValueError(f"{selector} needs a unique Cartesian extremum")
        selector = options[0]
    face = side(solid, selector)
    box = solid.bounding_box()
    corner = box.max if selector[1] == "+" else box.min
    if abs((face.center() - corner).dot(face.normal_at())) > 1e-7:
        raise ValueError(f"{selector} is not an exterior extremum")
    return selector


def prepare(job, path, source, name):
    """Refuse reordered or replaced bodies before passing positional IDs to any solver."""
    snapshot = path.parent / "project.rcad"
    if snapshot.exists():
        raise ValueError("Choose a fresh project run directory")
    if isinstance(source, Project):
        source.save(snapshot)
    else:
        snapshot.write_bytes(Path(source).read_bytes())
    job.fingerprint(snapshot)
    project = Project.open(snapshot)
    if name not in project.data.get("studies", {}):
        raise ValueError(f"Unknown study {name}")
    spec = project.data["studies"][name]
    bodies = spec["bodies"]
    if not matches(project, spec):
        raise ValueError(
            "Body identities changed. Review material and load assignments and rebind the study."
        )
    project.export(path)
    digest = job.fingerprint(path)
    parts, reference = read_parts(path)
    if reference or len(parts) != len(bodies):
        raise ValueError("Unexpected STEP identity mapping")
    mapping = {}
    for i, body in enumerate(bodies, 1):
        key = f"solid_{i}"
        source_body = project.model.outputs[body]
        actual = parts[key]
        if source_body.cut(actual).solids() or actual.cut(source_body).solids():
            raise ValueError(f"STEP geometry does not match {body}")
        mapping[key] = body
    doc = deepcopy(spec["scenario"])
    doc["model_sha256"] = digest
    if "program" in doc:
        doc["program"]["model_sha256"] = digest
    if "part" in doc:
        part = doc["part"]
        for key in ("fixed", "loaded"):
            part[key] = boundary(project.model, mapping[part["part"]], part[key])
    job.record["assumptions"].append(
        f"Project study {name}, revision {revision(project.data)}, STEP assignments {mapping}. Regenerated for this run."
    )
    target = path.with_suffix(".json")
    write(target, doc)
    return target


def execute(project, name, output):
    from src.gate.runner import run

    root = Path(output)
    directory = root / "projects" / uuid4().hex
    directory.mkdir(parents=True)
    return run(
        directory / "model.step",
        root,
        contract="generic",
        native_project=(project, name),
    )


def main():
    parser = argparse.ArgumentParser(description="Run an embedded RealityCAD study")
    parser.add_argument("project", type=Path)
    parser.add_argument("name")
    parser.add_argument("--output", type=Path, default=Path("manifests/runs"))
    args = parser.parse_args()
    report, gate = execute(args.project, args.name, args.output)
    print(report)
    return 0 if gate["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
