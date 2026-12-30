"""Measure the original B-rep at picked rays. Never used as gate evidence."""

import json
from pathlib import Path
import sys

from src.gui.worker import RUNS, read_parts, resolve_model
from src.provenance.run import Run

TOOLS = {
    "distance": (2, "Pick two surface points", "mm"),
    "angle": (2, "Pick two surfaces for the angle between their outward normals", "°"),
    "radius": (1, "Pick a cylindrical or spherical face", "mm"),
    "area": (1, "Pick a face for its surface area", "mm²"),
}


def measure(path, tool, picks, output=RUNS):
    with Run(output, path) as job:
        job.fingerprint(path)
        job.record["inputs"]["parameters"] = dict(tool=tool, picks=picks)
        job.gate["skipped"]["gate"] = (
            "Interactive measurement only. No engineering checks ran."
        )
        job.gate["limits"].append(
            "Mouse placement determines the picked points. Avoid edges and seams."
        )
        with job.stage("STEP measurement"):
            from build123d import Axis

            count, _, unit = TOOLS[tool]
            if len(picks) != count:
                raise ValueError(f"Expected {count} picks")
            parts, _ = read_parts(path)
            hits = []
            for name, ray in picks:
                axis = Axis(*ray)
                part = parts[name]
                if count == 2:
                    intersections = part.find_intersection_points(axis)
                    if not intersections:
                        raise ValueError("No surface hit. Pick inside the face.")
                    hits.append(intersections[0])
                else:
                    faces = part.faces_intersected_by_axis(axis)
                    if not faces:
                        raise ValueError("No face hit. Pick inside the face.")
                    face = faces[0]
                    value = face.area if tool == "area" else face.radius
                    if value is None:
                        raise ValueError(
                            "Pick a cylindrical or spherical face for radius."
                        )
            if tool == "distance":
                value = (hits[1][0] - hits[0][0]).length
            if tool == "angle":
                value = hits[0][1].get_angle(hits[1][1])
            job.record["results"]["quantities"][tool] = dict(value=value, unit=unit)
            job.gate.update(verdict="PASS", failures=[])
    return dict(tool=tool, value=value, unit=unit, run_id=job.record["run_id"])


if __name__ == "__main__":
    model, tool, data, dest = sys.argv[1:]
    path = Path(model) if model.startswith("build/gui/") else resolve_model(model)
    try:
        result = measure(path, tool, json.loads(data))
    except ValueError as exc:
        result = {"error": str(exc)}
    Path(dest).write_text(json.dumps(result, allow_nan=False))
