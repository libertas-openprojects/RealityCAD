"""Sampled rigid motion. Only exact STEP intersections count as collisions."""

import json
from math import isfinite
from pathlib import Path
import sys

from src.gui.worker import RUNS, read_parts, resolve_model
from src.provenance.run import Run
from .program import Program, Move


def disjoint(a, b):
    return any(a[i + 3] < b[i] or b[i + 3] < a[i] for i in range(3))


def scan(parts, samples, job, emit, cancelled, *, legacy=False):
    from .intervals import locations, rational, window
    from src.cad.interference import bounds, common

    bodies = [
        (name, i, s)
        for name, part in parts.items()
        for i, s in enumerate(part.solids())
    ]
    if any(
        not s.is_valid or not isfinite(s.volume) or s.volume <= 0 for _, _, s in bodies
    ):
        raise ValueError("Motion requires valid positive-volume solids")
    counts = job.counts
    counts.update(
        frames=0,
        pairs=0,
        candidates=0,
        collisions=0,
        unresolved=0,
        uncertain_intervals=0,
    )
    frames = job.record["results"]["frames"] = []
    previous = {}
    for k, sample in enumerate(samples):
        if cancelled():
            raise InterruptedError("Motion test cancelled")
        frame = dict(
            index=k,
            time_s=sample.time_s,
            poses=sample.poses,
            hits=[],
            errors=[],
            nonlinear=sorted(sample.nonlinear),
            possible_since_previous=[],
        )
        if legacy:
            frame["offset_mm"] = [row[3] for row in next(iter(sample.poses.values()))]
        transforms = locations(sample.poses)
        placed = []
        for name, i, body in bodies:
            solid = body.moved(transforms[name]) if name in transforms else body
            box = bounds(solid)
            current = rational(box)
            turn = (sample.turns or {}).get(name)
            unknown = name in sample.nonlinear and turn is None
            sweep = (previous[name, i], current, turn) if k and not unknown else None
            previous[name, i] = current
            placed.append((name, i, solid, box, sweep))
        # Moving bodies first, so every moving-moving pair occurs exactly once.
        placed.sort(key=lambda item: item[0] not in transforms)
        for n, (moving, i, moved, box, swept) in enumerate(placed):
            if moving not in transforms:
                break
            for name, j, other, target, other_sweep in placed[n + 1 :]:
                if moving == name:
                    continue
                counts["pairs"] += 1
                if k and (
                    swept is None
                    or other_sweep is None
                    or window(swept, other_sweep) is not None
                ):
                    frame["possible_since_previous"].append([moving, i, name, j])
                if disjoint(box, target):
                    continue
                counts["candidates"] += 1
                finding = dict(
                    check="motion", frame=k, parts=[moving, name], bodies=[i, j]
                )
                pair = f"{moving}[{i}] and {name}[{j}] at frame {k}"
                try:
                    overlap = common(moved, other)
                except Exception as exc:
                    counts["unresolved"] += 1
                    finding.update(
                        error=True, message=f"{pair} unresolved ({type(exc).__name__})"
                    )
                    frame["errors"].append(finding)
                else:
                    if not overlap:
                        continue
                    counts["collisions"] += 1
                    finding.update(
                        **overlap,
                        message=f"{pair} overlap by {overlap['volume_mm3']} mm³",
                    )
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
    verdict = (
        "FAIL"
        if counts["collisions"]
        else "ERROR"
        if counts["unresolved"]
        else "REVIEW_REQUIRED"
        if counts["uncertain_intervals"]
        else "PASS"
    )
    job.gate.update(verdict=verdict, failures=failures)


def run(
    path,
    moving=None,
    axis=None,
    travel=None,
    steps=None,
    *,
    program=None,
    expected_hash=None,
    output=RUNS,
    emit=lambda frame: None,
    cancelled=lambda: False,
):
    with Run(output, path) as job:
        job.record["design_version"] = path.stem
        job.gate["limits"].extend(
            [
                "Prescribed rigid motion in model mm and degrees. Zero-volume contact is allowed.",
                "Only sampled positions receive Boolean checks. Swept bounds flag intervals "
                "where inter-sample overlap cannot be excluded.",
                "Times are commanded, with constant rates and no acceleration model.",
            ]
        )
        job.gate["skipped"].update(
            dynamics="No forces, response, deformation or fracture model.",
            assembly="Separate motion study. No static-static, fit or process checks.",
        )
        with job.stage("Load motion geometry"):
            if program is None:
                if type(steps) is not int or steps < 1:
                    raise ValueError("Expected a positive interval count")
                source = Program([Move(moving, axis, travel, 0, steps / 10, steps)])
                job.record["inputs"]["parameters"].update(
                    moving=moving, axis=axis, travel_mm=travel, steps=steps
                )
            else:
                source = Program.decode(program)
            job.record["inputs"]["parameters"]["program"] = source.encode()
            digest = job.fingerprint(path)
            if program is not None and program.get("model_sha256", digest) != digest:
                raise ValueError("This program belongs to another STEP model.")
            if expected_hash is not None and digest != expected_hash:
                raise ValueError("STEP changed since preview. Reopen the model.")
            parts, _ = read_parts(path)
        with job.stage("Motion interference"):
            if len(parts) < 2 or not source.tracks.keys() <= parts.keys():
                raise ValueError("Choose existing parts in a multi-part STEP file")
            from .sweep import samples

            scan(
                parts,
                samples(job, parts, source, cancelled),
                job,
                emit,
                cancelled,
                legacy=program is None,
            )
    return job.record


def send(**message):
    print("MOTION " + json.dumps(message, allow_nan=False), flush=True)


if __name__ == "__main__":
    model, options, stop_file = sys.argv[1:]
    path = Path(model) if model.startswith("build/gui/") else resolve_model(model)
    try:
        if options.endswith(".json"):
            options = Path(options).read_text()
        record = run(
            path,
            **json.loads(options),
            emit=lambda frame: send(frame=frame),
            cancelled=Path(stop_file).exists,
        )
    except Exception as exc:
        send(error=str(exc) or type(exc).__name__)
        sys.exit(1)
    send(
        frame_count=len(record["results"]["frames"]),
        run_id=record["run_id"],
        verdict=record["gate"]["verdict"],
    )
