"""Empirical observations and idealized fatigue checks with explicit sources."""

from dataclasses import asdict

from .study import block, check_keys, number, python_solver


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Provide nonempty labels and source references")
    return value


def recipe(job, spec):
    check_keys(spec, "id conditions metric unit bounds samples processes substances")
    for field in ("id", "metric", "unit"):
        label(spec[field])
    low, high = map(number, spec["bounds"])
    if low > high or not isinstance(spec["samples"], list):
        raise ValueError("Expected ordered bounds and a sample list")

    def conditions(data):
        if not isinstance(data, dict) or not data:
            raise ValueError("Specify the measured process conditions")
        return {label(k): number(v) for k, v in data.items()}

    requested = conditions(spec["conditions"])
    matched = []
    for row in spec["samples"]:
        check_keys(row, "conditions value uncertainty source")
        value, uncertainty = number(row["value"]), number(row["uncertainty"])
        source = label(row["source"])
        if uncertainty < 0:
            raise ValueError("Negative measurement uncertainty")
        if conditions(row["conditions"]) != requested:
            continue
        outside = value < low or value > high
        matched.append(
            dict(
                source=source,
                value=value,
                outside=outside,
                crosses_bound=value - uncertainty < low or value + uncertainty > high,
            )
        )
        if outside:
            job.findings.append(
                dict(
                    check="recipe",
                    message=(
                        f"{spec['id']} at {source}: {spec['metric']} {value} {spec['unit']} outside {low} to {high}"
                    ),
                )
            )
    if not matched:
        job.gate["skipped"]["recipe comparison"] = (
            "No measurement at the requested conditions"
        )
    job.gate["limits"].append(
        "Recipe-DOE evidence only. Exact conditions, unverified sources, no TCAD or extrapolation."
    )
    return dict(
        requested_claim_type="empirically validated via recipe-DOE",
        status="unverified evidence" if matched else "no matching evidence",
        matched=matched,
        unmatched=len(spec["samples"]) - len(matched),
    )


def fracture(job, spec):
    kind = spec.get("geometry", "center")
    sizes = {
        "center": "half_crack_mm",
        "edge": "length_mm",
        "surface": "depth_mm half_crack_mm thickness_axis",
    }
    if kind not in sizes:
        raise ValueError("Select center, edge or surface crack")
    check_keys(
        spec,
        "part width_axis C m critical_MPa_sqrt_mm loads source " + sizes[kind],
        "geometry separation",
    )
    label(spec["source"])
    start, end = block(job.parts[spec["part"]])
    width = float((end - start)[["X", "Y", "Z"].index(spec["width_axis"])])
    if "separation" in spec:
        cut = spec["separation"]
        check_keys(cut, "normal fraction source")
        label(cut["source"])
        if (
            kind == "surface"
            or cut["normal"] not in ("X", "Y", "Z")
            or cut["normal"] == spec["width_axis"]
            or not 0 < number(cut["fraction"]) < 1
        ):
            raise ValueError(
                "Through crack separation requires an interior plane normal to a non-width axis"
            )
        job.gate["limits"].append(
            "On toughness termination only, assume complete planar separation at the "
            "declared section. No path prediction, opening, released energy or fragment dynamics. "
            "Original assembly and other studies remain unchanged."
        )
    fatigue = python_solver(job, "py-fatigue")
    from py_fatigue.geometry.plate import (
        CenterThroughCrack,
        EdgeThroughCrack,
        SemiEllipticalSurfaceCrack,
    )
    from py_fatigue.crack_growth import LoadBlock, calc_crack_growth

    if kind == "edge":
        geometry = EdgeThroughCrack(width, number(spec["length_mm"], positive=True))
    elif kind == "surface":
        if spec["thickness_axis"] == spec["width_axis"]:
            raise ValueError("Crack width and thickness axes must differ")
        thickness = float((end - start)[["X", "Y", "Z"].index(spec["thickness_axis"])])
        geometry = SemiEllipticalSurfaceCrack(
            width / 2,
            thickness,
            number(spec["depth_mm"], positive=True),
            number(spec["half_crack_mm"], positive=True),
        )
    else:
        geometry = CenterThroughCrack(
            width / 2, number(spec["half_crack_mm"], positive=True)
        )
    curve = fatigue.ParisCurve(
        slope=number(spec["m"], positive=True),
        intercept=number(spec["C"], positive=True),
        critical=number(spec["critical_MPa_sqrt_mm"], positive=True),
    )
    loads = []
    for lo, hi, cycles in spec["loads"]:
        if not 0 <= number(lo) < number(hi):
            raise ValueError("Expected increasing tensile extrema in MPa")
        loads.append(LoadBlock(lo, hi, number(cycles, positive=True)))
    if not loads:
        raise ValueError("Provide at least one load block")
    controls = dict(
        max_cycle_step=100,
        length_tolerance=1e-8,
        cycle_tolerance=1e-5,
        max_trials=100000,
    )
    job.gate["limits"].append(
        f"Ideal plate crack ({kind}). User tensile history and Paris law. "
        "No crack initiation or branching. Crack growth alone does not establish full separation."
    )
    result = calc_crack_growth(geometry, curve, loads, **controls)
    if result.termination in ("geometry", "geometry_limit", "toughness"):
        job.findings.append(
            dict(
                check="fracture",
                parts=[spec["part"]],
                message=(
                    f"{spec['part']} reached the {result.termination} limit during the load spectrum"
                ),
            )
        )
    elif result.termination != "spectrum_exhausted":
        raise RuntimeError(f"Unresolved crack growth: {result.termination}")
    out = dict(
        geometry=kind,
        termination=result.termination,
        width_mm=width,
        controls=controls,
        history=[asdict(p) for p in result.history],
    )
    if "separation" in spec:
        if result.termination == "toughness":
            out["separation"] = split_plate(job, spec["part"], cut, start, end)
        else:
            job.gate["skipped"]["plate separation"] = (
                "Through-crack toughness limit was not reached"
            )
    return out


def split_plate(job, name, cut, start, end):
    """Export a new two-piece specimen. Retain the original for all other checks."""
    from pathlib import Path
    from hashlib import sha256
    from build123d import Compound, Keep, Plane
    from src.cad.kernel import save_step, load_step

    axis = "XYZ".index(cut["normal"])
    origin = (start + end) / 2
    origin[axis] = start[axis] + cut["fraction"] * (end[axis] - start[axis])
    direction = [0, 0, 0]
    direction[axis] = 1
    plane = Plane(origin=tuple(origin), z_dir=tuple(direction))
    split = job.parts[name].split(plane, keep=Keep.BOTH)
    pieces = sorted(
        (s for side in split for s in side.solids()),
        key=lambda s: tuple(s.center())[axis],
    )
    if len(pieces) != 2 or not all(p.is_valid and p.volume > 0 for p in pieces):
        raise ValueError("Failed to separate the plate into two valid solids")
    root = Path(job.output) / job.record["run_id"] / "fracture"
    root.mkdir(parents=True)
    file = root / "separated.step"
    save_step(Compound(children=pieces), file)
    exported = load_step(file)
    fragments = sorted(exported.solids(), key=lambda s: tuple(s.center())[axis])
    if len(fragments) != 2 or not exported.is_valid:
        raise ValueError("Invalid separated STEP after export")
    bounds = [block(piece) for piece in fragments]
    if (
        bounds[0][1][axis] != bounds[1][0][axis]
        or not bounds[0][0][axis] < bounds[0][1][axis] < bounds[1][1][axis]
    ):
        raise ValueError("Exported fragments do not share the selected section")
    return dict(
        path=str(file),
        sha256=sha256(file.read_bytes()).hexdigest(),
        normal=cut["normal"],
        coordinate_mm=float(bounds[0][1][axis]),
        original_mm3=job.parts[name].volume,
        volumes_mm3=[p.volume for p in fragments],
    )


def fatigue(job, spec):
    """Cumulative stress-life damage at a supplied location or a proportional FEM hot spot."""
    import numpy as np

    check_keys(
        spec, "part slope intercept source damage_limit", "scale_fem blocks rainflow"
    )
    if type(spec.get("rainflow", False)) is not bool or spec.get("rainflow", False) == (
        "blocks" in spec
    ):
        raise ValueError("Choose supplied blocks or rainflow=true")
    label(spec["source"])
    part = spec["part"]
    if part not in job.parts or type(spec.get("scale_fem", False)) is not bool:
        raise ValueError("Expected known fatigue part and boolean scale_fem")
    scale = 1
    if spec.get("scale_fem"):
        scenario = job.record["scenario"]
        request = scenario.get("structural_transfer", {}).get(
            "inputs", scenario["request"]["part"]
        )
        if (
            request.keys() & {"contact", "vibration"}
            or request["part"] != part
            or request.get("nonlinear")
            or "plastic" in request
            or "temperatures_C" in request
            or "transient_heat" in request
        ):
            raise ValueError(
                "Scaling requires the same solid and proportional linear pressure loading"
            )
        scale = scenario["studies"]["part"]["peak_von_mises_MPa"]
    lib = python_solver(job, "py-fatigue")
    if spec.get("rainflow"):
        from py_fatigue.cycle_count.rainflow import rainflow

        result = job.record["scenario"]["studies"]["part"]
        if (
            part != result["part"]
            or "stress_probe" not in result
            or len(result["members"]) != 1
        ):
            raise ValueError(
                "Rainflow requires a vibration stress probe on the same single solid"
            )
        signal = np.asarray([sample["normal_MPa"] for sample in result["history"]])
        cycles, _, _ = rainflow(signal, method="astm")
        loads = [
            (
                number(float(2 * row[0]), positive=True),
                number(float(row[2]), positive=True),
            )
            for row in cycles
        ]
        job.gate["limits"].append(
            "Rainflow on signed normal stress at one fixed integration point. "
            "Includes residual half cycles. No multiaxial fatigue or history beyond sampled motion."
        )
    else:
        loads = [
            (number(v, positive=True) * scale, number(n, positive=True))
            for v, n in spec["blocks"]
        ]
    if not loads:
        raise ValueError("Expected stress range and cycles")
    curve = lib.SNCurve(
        slope=number(spec["slope"], positive=True), intercept=number(spec["intercept"])
    )
    stress, counts = np.asarray(loads).T
    increments = lib.damage.calc_pm(stress, counts, curve)
    cumulative = np.cumsum(increments)
    if not np.isfinite(cumulative).all():
        raise ValueError("Unresolved fatigue calculation")
    limit = number(spec["damage_limit"], positive=True)
    reached = np.flatnonzero(cumulative >= limit)
    if reached.size:
        job.findings.append(
            dict(
                check="fatigue",
                parts=[part],
                message=f"{part} reaches declared fatigue damage limit in block {int(reached[0]) + 1}",
            )
        )
    job.gate["limits"].append(
        "Palmgren-Miner linear accumulation. User stress-life curve and stress ranges. "
        "No mean stress correction, sequence effects, changing geometry or wear model."
    )
    return dict(
        cumulative_damage=cumulative.tolist(),
        stress_ranges_MPa=stress.tolist(),
        cumulative_cycles=np.cumsum(counts).tolist(),
    )


def wear(job, spec):
    """Use a supplied wear-versus-travel calibration within its measured range."""
    import numpy as np

    check_keys(spec, "part source curve_m_um limit_um", "radius_m")
    label(spec["source"])
    part = spec["part"]
    motion = job.record["scenario"]["studies"]["mechanism"]
    joint = next((j for j in motion["resolved_joints"] if j["part"] == part), {})
    if joint.get("kind") == "hinge":
        scale = number(spec["radius_m"], positive=True)
    elif joint.get("kind") == "slide" and "radius_m" not in spec:
        scale = 1
    else:
        raise ValueError("Select a slide or a hinge with a sliding radius")
    points = [(number(x), number(y)) for x, y in spec["curve_m_um"]]
    if (
        len(points) < 2
        or points[0][0] != 0
        or points[0][1] < 0
        or any(a >= c or b > d for (a, b), (c, d) in zip(points, points[1:]))
    ):
        raise ValueError(
            "Wear curve needs increasing distance from zero and nondecreasing wear"
        )
    x, y = zip(*points)
    path = [r["joints"][part]["position"] for r in motion["history"]]
    distance = np.cumsum(np.abs(np.diff(path, prepend=path[0]))) * scale
    if distance[-1] > x[-1]:
        raise ValueError("Travel exceeds wear calibration range")
    depth = np.interp(distance, x, y)
    limit = number(spec["limit_um"], positive=True)
    history = [
        dict(time_s=row["time_s"], travel_m=float(t), wear_um=float(d))
        for row, t, d in zip(motion["history"], distance, depth, strict=True)
    ]
    reached = next((r for r in history if r["wear_um"] >= limit), None)
    if reached:
        job.findings.append(
            dict(
                check="wear",
                parts=[part],
                message=f"{part} reaches {limit:g} µm wear limit by {reached['time_s']:g} s",
            )
        )
    job.gate["limits"].append(
        "Linear interpolation of supplied wear evidence against sampled sliding distance. "
        "Assumes matching load, lubricant and environment. No geometry change or inter-sample reversal detection."
    )
    return dict(history=history, final_wear_um=float(depth[-1]))
