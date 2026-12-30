"""Magpylib loop fields and Xraylib uncollided primary attenuation."""

from math import exp
import numpy as np
from scipy.spatial.transform import Rotation

from .study import block, vector, check_keys, material, number, python_solver


def core_response(job, mag, spec, loops):
    """Solve the fixed core at each excitation using the material-response cell solver."""
    from .evidence import label

    check_keys(spec, "part cells bh source", "max_T target_feedback winding_feedback")
    label(spec["source"])
    low, high = block(job.parts[spec["part"]])
    counts = spec["cells"]
    if len(counts) != 3 or any(type(n) is not int or n < 1 for n in counts):
        raise ValueError("Provide three positive core cell counts")
    response = python_solver(job, "magpylib-material-response")
    h, b = zip(*[(number(x), number(y)) for x, y in spec["bh"]])
    curve = response.BHCurve(H=h, B=b)
    delta = (high - low) / counts
    axes = [a + (np.arange(n) + 0.5) * d for a, n, d in zip(low, counts, delta)]
    xyz = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    cells = [
        mag.magnet.Cuboid(
            position=p / 1000, dimension=delta / 1000, polarization=(0, 0, 0)
        )
        for p in xyz
    ]
    for cell in cells:
        cell.susceptibility = curve

    def solve(target=None):
        # Copies keep the initial polarization zero and prevent cross-sample state.
        fixed = [*loops] if target is None else [*loops, target]
        sources = mag.Collection(
            *(obj.copy() for obj in fixed), *(cell.copy() for cell in cells)
        )
        response.solve_cells(
            sources, solver="direct", interaction="point", inplace=True
        )
        magnets = sources.children[len(fixed) :]
        H = np.asarray(sources.getH(xyz / 1000)).reshape(-1, 3)
        B = np.asarray(sources.getB(xyz / 1000)).reshape(-1, 3)
        if not np.isfinite(H).all() or not np.isfinite(B).all():
            raise ValueError("Nonfinite core solution")
        if np.linalg.norm(H, axis=1).max() > h[-1]:
            raise ValueError("Core cell left supplied B-H domain")
        return magnets, dict(
            core_B_T=B.tolist(),
            core_H_A_m=H.tolist(),
            core_peak_T=float(np.linalg.norm(B, axis=1).max()),
        )

    job.gate["limits"].append(
        "Static rectangular core, uniform polarization per cuboid. "
        "Nonlinear B-H response to coils and other cells at centers. No hysteresis, eddy currents, or mesh and time convergence check."
    )
    return xyz.tolist(), solve


def magnetic(job, spec):
    if "coils" in spec:
        check_keys(spec, "coils probes_mm", "target core shorted_ring eddy_sleeve")
        coils = spec["coils"]
        if not coils:
            raise ValueError("Provide at least one coil")
    else:
        check_keys(spec, "center_mm diameter_mm probes_mm", "current_A target core")
        coils = [
            {k: v for k, v in spec.items() if k not in ("target", "probes_mm", "core")}
        ]
    mag = python_solver(job, "magpylib")
    points = np.array([vector(p) for p in spec["probes_mm"]]) / 1000
    if not len(points):
        raise ValueError("Supply at least one field probe")
    scenario = job.record["scenario"]
    mechanism = scenario["request"].get("mechanism", {})
    spatial = [j for j in mechanism.get("joints", []) if j.get("per_amp") == "magnetic"]
    nonlinear = "winding_feedback" in spec.get("core", {})
    conductors = spec.keys() & {"shorted_ring", "eddy_sleeve"}
    if len(conductors) > 1:
        raise ValueError("Choose one conducting path model")
    if nonlinear:
        if (
            not spatial
            or spec["core"].get("target_feedback") is not True
            or "inductive" not in mechanism
        ):
            raise ValueError(
                "Core winding feedback requires target_feedback, magnetic per_amp and inductive drive"
            )
        if conductors or "bridge" in mechanism["inductive"]:
            raise ValueError(
                "Nonlinear winding feedback only supports the ideal single-winding driver"
            )
    if conductors and (not spatial or "inductive" not in mechanism):
        raise ValueError("A passive conductor requires an inductive spatial winding")
    if spatial:
        if (
            len(spatial) != 1
            or "motor_interface" not in mechanism
            or spatial[0]["part"] != spec.get("target", {}).get("part")
            or spatial[0]["kind"] not in ("slide", "hinge")
            or "parent" in spatial[0]
        ):
            raise ValueError(
                "Field drive requires a single world-mounted slide or hinge target with a motor interface"
            )
        if "core" in spec and not nonlinear:
            raise ValueError(
                "Specify core.winding_feedback and target_feedback to drive a nonlinear winding"
            )
        if any("current_A" in coil or "transient_A" in coil for coil in coils):
            raise ValueError("Series winding current comes from motor feedback only")
    loops, currents = [], []
    trace = None
    for coil in coils:
        check_keys(
            coil, "center_mm diameter_mm", "current_A transient_A rotation_deg turns"
        )
        turns = coil.get("turns", 1)
        if type(turns) is not int or turns < 1:
            raise ValueError("Positive integer turns required")
        if spatial:
            values = [
                0 if nonlinear else turns
            ]  # Use an unexcited nonlinear reference.
        elif "transient_A" in coil:
            key = coil["transient_A"]
            if "current_A" in coil or not key.endswith("_A"):
                raise ValueError("Select exactly one coil current in amperes")
            trace = scenario["studies"]["transient"]["history"]
            values = [number(row[key]) * turns for row in trace]
        else:
            current = (
                coil["current_A"]
                if "current_A" in coil
                else scenario["studies"]["circuit"]["current_A"]
            )
            values = [number(current) * turns]
        currents.append(values)
        loops.append(
            mag.current.Circle(
                position=np.array(vector(coil["center_mm"])) / 1000,
                orientation=Rotation.from_euler(
                    "xyz", vector(coil.get("rotation_deg", [0, 0, 0])), degrees=True
                ),
                diameter=number(coil["diameter_mm"], positive=True) / 1000,
                current=values[0],
            )
        )

    def excite(index):
        for loop, series in zip(loops, currents, strict=True):
            loop.current = series[index if len(series) > 1 else 0]

    result = dict(ampere_turns=[series[0] for series in currents])
    if "coils" not in spec:
        result["current_A"] = currents[0][0]
    core = spec.get("core")
    coupled = spec.get("core", {}).get("target_feedback", False)
    if (
        type(coupled) is not bool
        or coupled
        and ("target" not in spec or "mechanism" not in scenario["request"])
    ):
        raise ValueError(
            "Core target_feedback requires a boolean and a moving magnetic target"
        )
    solutions = []
    if "core" in spec:
        if core["part"] == spec.get("target", {}).get("part"):
            raise ValueError("The fixed core cannot be the moving target")
        result["core_xyz_mm"], solve = core_response(job, mag, core, loops)
    readings = []
    for i, row in enumerate(trace or [None]):
        excite(i)
        magnets, sample = solve() if core else ([], {})
        solutions.append(magnets)
        b = sum(
            np.asarray(source.getB(points)).reshape(-1, 3)
            for source in [*loops, *magnets]
        )
        if not np.isfinite(b).all():
            raise ValueError("Nonfinite magnetic field")
        sample.update(B_T=b.tolist(), peak_T=float(np.linalg.norm(b, axis=1).max()))
        if i == 0:
            result.update(sample)
        if row is not None:
            sample["time_s"] = row["time_s"]
        readings.append(sample)
    if trace:
        result["history"] = readings
    if core:
        worst = max(readings, key=lambda r: r["core_peak_T"])
        limit = number(core["max_T"], positive=True) if "max_T" in core else None
        if not coupled and limit is not None and worst["core_peak_T"] > limit:
            index = int(np.linalg.norm(worst["core_B_T"], axis=1).argmax())
            job.findings.append(
                dict(
                    check="spatial core flux",
                    parts=[core["part"]],
                    message=f"{core['part']} at {result['core_xyz_mm'][index]} mm reached "
                    f"{worst['core_peak_T']:g} T above limit at {worst.get('time_s', 0):g} s",
                )
            )
    target = spec.get("target")
    if target is not None:
        check_keys(target, "part polarization_T mesh epsilon_m")
        if type(target["mesh"]) is not int or target["mesh"] <= 0:
            raise ValueError("Positive integer target mesh required")
        a, b = block(job.parts[target["part"]])
        magnet = mag.magnet.Cuboid(
            position=(a + b) / 2000,
            dimension=(b - a) / 1000,
            polarization=vector(target["polarization_T"]),
        )
        epsilon = number(target["epsilon_m"], positive=True)

        if trace and "mechanism" in scenario["request"]:
            motion = scenario["request"]["mechanism"]
            if len(trace) != motion["steps"] + 1 or any(
                row["time_s"] != i * motion["dt_s"] for i, row in enumerate(trace)
            ):
                raise ValueError("Magnetic drive and transient grid must match")

        if coupled:
            magnet.susceptibility = 0.0
            result["reference_only"] = True
        if coupled and not nonlinear:
            job.gate["limits"].append(
                "Magnetic study gives coil and core reference without target. "
                "Mechanism coupled_field includes the permanent target at each solved pose. "
                "Quasi-static core response, fixed target polarization, no self-force. "
                "Shutdown zeros coil excitation in the coupled field only. Permanent attraction persists. "
                "No motion-induced circuit voltage, eddy currents or field evolution between samples."
            )

        turn_counts = [c.get("turns", 1) for c in coils]

        def wrench(
            position, rotation, index, powered, *, amps=None, surfaces=None, actual=True
        ):
            if amps is None:
                excite(index)
            else:
                for loop, n in zip(loops, turn_counts, strict=True):
                    loop.current = number(amps * n)
            magnet.position = position
            magnet.orientation = Rotation.from_matrix(rotation)
            field = None
            if coupled:
                if not powered:
                    for loop in loops:
                        loop.current = 0.0
                cells, field = solve(magnet)
                b = sum(
                    np.asarray(source.getB(points)).reshape(-1, 3)
                    for source in [*loops, *cells, magnet]
                )
                if not np.isfinite(b).all():
                    raise ValueError("Nonfinite coupled magnetic field")
                field.update(
                    B_T=b.tolist(),
                    peak_T=float(np.linalg.norm(b, axis=1).max()),
                    ampere_turns=[float(loop.current) for loop in loops],
                )
                if surfaces:
                    coarse, fine = surfaces
                    linked = fine.linkage(cells)
                    permanent = fine.linkage([magnet])
                    coarse_core = coarse.linkage(cells)
                    field.update(
                        core_linkage_Wb=linked,
                        external_linkage_Wb=linked + permanent,
                        coarse_core_Wb=coarse_core,
                        quadrature_spread_Wb=abs(linked - coarse_core)
                        + abs(permanent - coarse.linkage([magnet])),
                    )
                if actual and limit is not None and field["core_peak_T"] > limit:
                    cell = int(np.linalg.norm(field["core_B_T"], axis=1).argmax())
                    job.findings.append(
                        dict(
                            check="spatial core flux",
                            parts=[core["part"], target["part"]],
                            message=f"{core['part']} cell {cell} reached {field['core_peak_T']:g} T "
                            f"above {limit:g} T at step {index} with {target['part']}",
                        )
                    )
            else:
                cells = solutions[index if trace else 0]
            result = np.zeros(6)
            for loop in loops:
                if loop.current:
                    f, t = mag.getFT(loop, magnet, eps=epsilon, meshing=target["mesh"])
                    result += np.r_[f, t]
            for cell in cells:
                f, t = mag.getFT(cell, magnet, eps=epsilon, meshing=target["mesh"])
                result += np.r_[f, t]
            if not np.isfinite(result).all():
                raise ValueError("Invalid magnetic wrench")
            return result, field

        if nonlinear:
            from .core_drive import CoreDrive

            job.spatial_drive = CoreDrive(
                job, spatial[0], wrench, loops, turn_counts, core["winding_feedback"]
            )
            result.update(reference_only=True, reference_current_A=0)
            job.gate["limits"].append(
                "Static magnetic reference excludes the target and uses zero current. "
                "Mechanism samples include permanent attraction and actual winding current, including after shutdown."
            )
        elif spatial:
            from .spatial_drive import ShortedRing, SpatialDrive

            ring = None
            if "shorted_ring" in spec:
                ring = ShortedRing(
                    job,
                    mag,
                    spec["shorted_ring"],
                    target,
                    mechanism["inductive"]["inductance_H"],
                )
            elif "eddy_sleeve" in spec:
                from .eddy import EddySleeve

                ring = EddySleeve(
                    job,
                    mag,
                    spec["eddy_sleeve"],
                    target,
                    loops,
                    mechanism["inductive"]["inductance_H"],
                    result,
                )
            job.spatial_drive = SpatialDrive(
                spatial[0], wrench, loops, magnet, points, ring
            )
            result.update(reference_only=True, reference_current_A=1)
            job.gate["limits"].append(
                "Magnetic reference is the series winding at one ampere without the target. "
                "Mechanism samples contain the driven field and permanent magnet. "
                "Reciprocal air-core conversion at sampled poses. Constant winding parameters except declared "
                "thermal feedback. No currents outside declared paths, hysteresis or moving coils. "
                "Ideal filaments must remain outside the magnet. No conductor clearance check."
            )
        job.magnet = (target["part"], wrench)
    job.gate["limits"].append(
        "Superposed ideal circular filaments in free space. Coincident turns. Aligned currents drive quasi-static source fields. "
        "Prescribed target polarization."
    )
    if not spatial:
        job.gate["limits"].append("No motion-induced voltage in the circuit.")
    if target and not coupled and not spatial:
        job.gate["limits"].append(
            "Drive shutdown disables the applied wrench. Target field omitted from source solution."
        )
    return result


def transmission(job, spec):
    check_keys(spec, "part axis energy_keV compound")
    lib = python_solver(job, "xraylib")
    name = spec["part"]
    mat = material(job, name)
    a, b = block(job.parts[name])
    thickness_cm = (b - a)[["X", "Y", "Z"].index(spec["axis"])] / 10
    coeff = lib.CS_Total_CP(spec["compound"], number(spec["energy_keV"], positive=True))
    job.gate["limits"].append(
        "Single normally incident monoenergetic beam through one uniform block. "
        "Uncollided primary fraction only. No scatter, secondaries, dose or safety decision."
    )
    job.gate["skipped"]["transmission model"] = (
        "No particle tracking, buildup or source spectrum"
    )
    return dict(
        mass_attenuation_cm2_g=coeff,
        thickness_cm=float(thickness_cm),
        primary_fraction=exp(-coeff * mat["density_kg_m3"] / 1000 * thickness_cm),
    )
