"""Static as-built clearance using OpenCASCADE on modified copies of STEP solids."""

from itertools import combinations
from build123d import Axis, Box, Pos
from src.cad.interference import common
from .study import block, check_keys, material, number, vector
from .evidence import label


def adjust(job, name, options):
    check_keys(options, "", "faces_mm offset_mm rotation_deg datum_mm thermal")
    part = job.parts[name]
    if "faces_mm" in options:
        lo, hi = block(part)
        for face, delta in options["faces_mm"].items():
            if face not in ("X-", "X+", "Y-", "Y+", "Z-", "Z+"):
                raise ValueError("Invalid dimensional datum face")
            side = hi if face[1] == "+" else lo
            side["XYZ".index(face[0])] += number(delta)
        if any(hi <= lo):
            raise ValueError("Dimension change collapses the part")
        part = Pos(*((lo + hi) / 2)) * Box(*(hi - lo))
    datum = vector(options.get("datum_mm", [0, 0, 0]))
    scale = 1.0
    if "thermal" in options:
        temp = options["thermal"]
        check_keys(temp, "reference_C step")
        step = temp["step"]
        if type(step) is not int or step < 0 or number(temp["reference_C"]) < -273.15:
            raise ValueError("Invalid thermal fit reference or sample")
        current = job.record["scenario"]["studies"]["heat"]["history"][step][name]
        alpha = material(job, name)["expansion_per_K"]
        scale = number(1 + alpha * (current - temp["reference_C"]), positive=True)
        part = part.scale(scale, about=datum)
    for i, angle in enumerate(vector(options.get("rotation_deg", [0, 0, 0]))):
        if angle:
            direction = [0, 0, 0]
            direction[i] = 1
            part = part.rotate(Axis(datum, direction), angle)
    if "offset_mm" in options:
        part = part.moved(Pos(*vector(options["offset_mm"])))
    if not part.is_valid or part.volume <= 0:
        raise ValueError(f"Invalid as-built solid {name}")
    return part, scale


def fit(job, spec):
    check_keys(spec, "source adjustments", "clearances")
    label(spec["source"])
    parts = dict(job.parts)
    scales, limits = {}, {}
    for name, item in spec["adjustments"].items():
        parts[name], scales[name] = adjust(job, name, item)
    for rule in spec.get("clearances", []):
        check_keys(rule, "parts minimum_mm")
        pair = tuple(sorted(rule["parts"]))
        if (
            len(pair) != 2
            or pair[0] == pair[1]
            or not set(pair) <= parts.keys()
            or pair in limits
            or number(rule["minimum_mm"]) < 0
        ):
            raise ValueError(
                "Expected distinct existing parts and a nonnegative minimum gap"
            )
        limits[pair] = rule["minimum_mm"]
    job.gate["limits"].append(
        "Static fit at declared deviations only. Signed face offsets apply to "
        "rectangular solids. Free isotropic expansion about a datum at one uniform heat sample. "
        "World XYZ rotations precede placement. Nominal STEP and other solvers remain unchanged."
    )
    rows = []
    for a, b in combinations(sorted(parts), 2):
        if a not in scales and b not in scales and (a, b) not in limits:
            continue
        minimum = limits.get((a, b), 0.0)
        try:
            hit = common(parts[a], parts[b])
            gap = 0.0 if hit else number(parts[a].distance_to(parts[b]))
        except Exception as exc:
            job.findings.append(
                dict(
                    check="as-built fit",
                    severity="ERROR",
                    parts=[a, b],
                    message=f"{a} and {b} as-built comparison incomplete ({exc})",
                )
            )
            continue
        row = dict(
            parts=[a, b],
            gap_mm=gap,
            minimum_mm=minimum,
            overlap_mm3=hit["volume_mm3"] if hit else 0.0,
        )
        rows.append(row)
        if hit or gap < minimum:
            reason = (
                f"overlap by {hit['volume_mm3']:g} mm³"
                if hit
                else f"gap {gap:g} mm below {minimum:g} mm"
            )
            job.findings.append(
                dict(
                    check="as-built fit",
                    parts=[a, b],
                    geometry=hit,
                    message=f"{a} and {b} as built: {reason}",
                )
            )
    if not rows:
        raise ValueError("No as-built pairs evaluated")
    return dict(
        pairs=rows,
        scales=scales,
        minimum_gap_mm=min(r["gap_mm"] for r in rows),
        largest_overlap_mm3=max(r["overlap_mm3"] for r in rows),
    )
