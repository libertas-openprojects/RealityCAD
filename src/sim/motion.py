"""Prescribed linear travel. Only exact STEP intersections count as collisions."""
import json
from math import isfinite
from pathlib import Path
import sys

from src.gui.worker import RUNS, read_parts, resolve_model
from src.provenance.run import Run


def disjoint(a, b):
    return any(a[i+3] < b[i] or b[i+3] < a[i] for i in range(3))


def envelope(a, b):
    # For pure translation every intermediate point lies between its endpoints.
    return tuple((min if i < 3 else max)(x, y) for i, (x, y) in enumerate(zip(a, b)))


def scan(parts, moving, axis, travel, steps, job, emit, cancelled):
    from build123d import Location
    from src.cad.interference import bounds, common

    if moving not in parts or len(parts) < 2:
        raise ValueError("Choose a moving part and at least one other part")
    bodies = [(name, i, s) for name, part in parts.items() for i, s in enumerate(part.solids())]
    if any(not s.is_valid or not isfinite(s.volume) or s.volume <= 0 for _, _, s in bodies):
        raise ValueError("Motion requires valid positive-volume solids")
    fixed = [(n, i, s, bounds(s)) for n, i, s in bodies if n != moving]
    movers = [s for n, _, s in bodies if n == moving]
    counts = job.counts
    counts.update(frames=0, pairs=0, candidates=0, collisions=0, unresolved=0, uncertain_intervals=0)
    frames = job.record["results"]["frames"] = []
    previous = {}
    for k in range(steps+1):
        if cancelled():
            raise InterruptedError("Motion test cancelled")
        offset = [0., 0., 0.]
        offset["XYZ".index(axis)] = travel * (k / steps)
        frame = dict(index=k, offset_mm=offset, hits=[], errors=[], possible_since_previous=[])
        for i, body in enumerate(movers):
            moved = body.moved(Location(tuple(offset)))
            box = bounds(moved)
            swept = envelope(previous[i], box) if k else None
            previous[i] = box
            for name, j, other, target in fixed:
                counts["pairs"] += 1
                if k and not disjoint(swept, target):
                    frame["possible_since_previous"].append([i, name, j])
                if disjoint(box, target):
                    continue
                counts["candidates"] += 1
                finding = dict(check="motion", frame=k, parts=[moving, name], bodies=[i, j])
                pair = f"{moving}[{i}] and {name}[{j}] at frame {k}"
                try:
                    overlap = common(moved, other)
                except Exception as exc:
                    counts["unresolved"] += 1
                    finding.update(error=True, message=f"{pair} unresolved ({type(exc).__name__})")
                    frame["errors"].append(finding)
                else:
                    if not overlap:
                        continue
                    counts["collisions"] += 1
                    finding.update(**overlap, message=f"{pair} overlap by {overlap['volume_mm3']} mm³")
                    frame["hits"].append(finding)
                job.findings.append(finding)
        counts["uncertain_intervals"] += int(bool(frame["possible_since_previous"]))
        counts["frames"] += 1
        frames.append(frame)
        emit(frame)
    failures = []
    if counts["collisions"]:
        failures.append("Solid overlap at one or more sampled positions")
    if counts["unresolved"]:
        failures.append("Unresolved solid intersections")
    verdict = ("FAIL" if counts["collisions"] else "ERROR" if counts["unresolved"] else
               "REVIEW_REQUIRED" if counts["uncertain_intervals"] else "PASS")
    job.gate.update(verdict=verdict, failures=failures)


def run(path, moving, axis, travel, steps, *, expected_hash=None, output=RUNS,
        emit=lambda frame: None, cancelled=lambda: False):
    with Run(output, path) as job:
        job.record["design_version"] = path.stem
        job.gate["limits"].extend([
            "Prescribed rigid translation in model mm. Zero-volume contact is allowed.",
            "Only sampled positions receive Boolean checks. Swept bounds flag intervals "
            "where inter-sample overlap cannot be excluded. Playback speed is illustrative.",
        ])
        job.gate["skipped"].update(
            dynamics="No forces, response, deformation or fracture model.",
            assembly="Separate motion study. No static-static, fit or process checks.")
        with job.stage("Load motion geometry"):
            if axis not in ("X", "Y", "Z") or not isfinite(travel) or not travel:
                raise ValueError("Specify a nonzero finite translation along X, Y or Z")
            if type(steps) is not int or steps < 1:
                raise ValueError("Expected a positive interval count")
            job.record["inputs"]["parameters"].update(moving=moving, axis=axis, travel_mm=travel, steps=steps)
            digest = job.fingerprint(path)
            if expected_hash is not None and digest != expected_hash:
                raise ValueError("STEP changed since preview. Reopen the model.")
            parts, _ = read_parts(path)
        with job.stage("Motion interference"):
            scan(parts, moving, axis, travel, steps, job, emit, cancelled)
    return job.record


def send(**message):
    print("MOTION " + json.dumps(message, allow_nan=False), flush=True)


if __name__ == "__main__":
    model, options, stop_file = sys.argv[1:]
    path = Path(model) if model.startswith("build/gui/") else resolve_model(model)
    try:
        record = run(path, **json.loads(options), emit=lambda frame: send(frame=frame),
                     cancelled=Path(stop_file).exists)
    except Exception as exc:
        send(error=str(exc) or type(exc).__name__)
        sys.exit(1)
    send(run_id=record["run_id"], verdict=record["gate"]["verdict"])
