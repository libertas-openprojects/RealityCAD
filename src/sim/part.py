"""Exploratory CalculiX studies of a selected solid, using model coordinates."""

from pathlib import Path
import numpy as np
import re

from .calculix import runner, mesh, faces, deck
from .calculix.models import Case, Sets
from src.validate.geometry import check_solid


def surface_nodes(model):
    for element, label, _, _ in faces.boundary(model):
        corners = faces.FACES[label - 1][:3]
        slots = [
            *corners,
            *(
                4 + k
                for k, (a, b) in enumerate(mesh.EDGES)
                if a in corners and b in corners
            ),
        ]
        ids = model.cells[element - 1, slots]
        yield element, label, ids


def boundary(model, selector):
    """Select whole exterior quadratic faces on a Cartesian extremum."""
    if selector not in ("X-", "X+", "Y-", "Y+", "Z-", "Z+"):
        raise ValueError("Select X-, X+, Y-, Y+, Z- or Z+")
    axis = "XYZ".index(selector[0])
    coords = model.xyz[:, axis]
    value = coords.max() if selector.endswith("+") else coords.min()
    nodes, sides = set(), []
    for element, label, ids in surface_nodes(model):
        # Only floating-point noise in mesh coordinates is allowed.
        if np.all(
            np.abs(coords[ids - 1] - value) <= np.spacing(max(1.0, abs(value))) * 32
        ):
            nodes.update(map(int, ids))
            sides.append((element, label))
    if not sides:
        raise ValueError(f"No planar exterior mesh face at {selector}")
    return sorted(nodes), sides


def loaded_area(model, sides):
    """Planar quadratic triangles. Integrate the area vector via each parabolic edge."""
    area = 0.0
    for element, label in sides:
        vertices = faces.FACES[label - 1][:3]
        coords = model.xyz[model.cells[element - 1] - 1]
        local = coords - coords[vertices[0]]
        vector = np.zeros(3)
        for i, j in zip(vertices, vertices[1:] + vertices[:1]):
            k = next(k for k, edge in enumerate(mesh.EDGES) if set(edge) == {i, j})
            a, b, m = local[i], local[j], local[4 + k]
            # Half the integral of r cross dr for the quadratic through a,m,b.
            vector += (4 * np.cross(a, m) + 4 * np.cross(m, b) - np.cross(a, b)) / 6
        area += float(np.linalg.norm(vector))
    return area


def rows(text, heading, columns):
    lines = text.split(heading)
    if len(lines) != 2:
        raise ValueError(f"Missing or repeated CalculiX output {heading}")
    data = []
    for line in lines[1].splitlines()[1:]:
        if not line.strip():
            if data:
                break
            continue
        # Fortran E output omits the exponent letter for three-digit exponents.
        row = [
            float(re.sub(r"^([+-]?\d+\.\d+)([+-]\d{3})$", r"\1E\2", field))
            for field in line.split()
        ]
        if len(row) != columns or not np.isfinite(row).all():
            raise ValueError("Invalid CalculiX field")
        data.append(row)
    if not data:
        raise ValueError("Empty solver field")
    return np.array(data)


def nodal(text, heading, size, columns):
    values = rows(text, heading, columns + 1)
    if not np.array_equal(values[:, 0], np.arange(1, size + 1)):
        raise ValueError("Unexpected node order or incomplete field")
    return values[:, 1:]


def solve(job, root, name, text):
    job.checkpoint()
    path = runner.solve(root / name, text)
    job.record["scenario"].setdefault("artifacts", {})[name] = {
        str(f): runner.digest(f)
        for f in (path, path.with_suffix(".inp"), path.with_suffix(".log"))
    }
    return path.read_text()


def part_study(job, request):
    from build123d import export_step
    from .study import check_keys, number, material

    check_keys(
        request,
        "part mesh_mm fixed loaded",
        "pressure_MPa tension_N temperatures_C touchable modes avoid_Hz nonlinear plastic bonded potential_V transient_heat contact vibration",
    )
    name = request["part"]
    mat = material(job, name)
    from src.gui import bookworm

    if bookworm.needs_worker():
        return isolated_part(job, request, mat)
    if "contact" in request:
        from .contact import contact_pair

        return contact_pair(job, request)
    part = job.parts[name]
    members = [name]
    for other in request.get("bonded", []):
        from src.cad.interference import common

        if other in members or material(job, other) != mat:
            raise ValueError(
                "Perfect bonding requires distinct parts with identical material records"
            )
        candidate = job.parts[other]
        if common(part, candidate):
            raise ValueError("Cannot bond overlapping solids")
        combined = part.fuse(candidate)
        if len(combined.solids()) != 1:
            raise ValueError(
                "Each bonded solid must share a face with the preceding assembly"
            )
        part = combined.solids()[0]
        members.append(other)
    if len(members) > 1:
        job.gate["limits"].append(
            "Homogeneous perfect bond by STEP union. No separation, slip or interface resistance."
        )
    check_solid(part)
    if "vibration" in request:
        check_keys(request, "part mesh_mm fixed loaded vibration", "bonded")
    pressure = request.get("pressure_MPa")
    if "tension_N" in request:
        if "pressure_MPa" in request:
            raise ValueError("Choose axial tension or pressure")
        tension = number(request["tension_N"], positive=True)
    thermal = request.get("temperatures_C")
    transient = request.get("transient_heat")
    if "transient_heat" in request and (
        not isinstance(transient, dict) or thermal is not None
    ):
        raise ValueError(
            "Choose transient heating or prescribed steady end temperatures"
        )
    modes = request.get("modes")
    if "avoid_Hz" in request and modes is None:
        raise ValueError("Frequency bands require a mode count")
    if (
        ("nonlinear" in request or "plastic" in request)
        and pressure is None
        and "tension_N" not in request
    ):
        raise ValueError("Nonlinear loading requires pressure")
    if (
        thermal is None
        and transient is None
        and pressure is None
        and "tension_N" not in request
        and modes is None
        and not request.keys() & {"potential_V", "vibration"}
    ):
        raise ValueError("Supply pressure_MPa or temperatures_C")
    job.record["solvers"].append(runner.verify())
    root = Path(job.output) / job.record["run_id"] / "part"
    root.mkdir(parents=True)
    step = root / "solid.step"
    if not export_step(part, step):
        raise ValueError("Solid export failed")
    job.fingerprint(step)
    model = mesh.mesh(step, number(request["mesh_mm"], positive=True))
    fixed, _ = boundary(model, request["fixed"])
    end, sides = boundary(model, request["loaded"])
    if set(fixed) & set(end):
        raise ValueError("Support and load faces share nodes")
    out = dict(
        part=name, members=members, xyz_mm=model.xyz.tolist(), cells=len(model.cells)
    )
    job.gate["limits"].append(
        "Continuous solid, planar extrema, isolated load. Raw finite element fields "
        "without mesh convergence or measured correlation. No change to CAD topology."
    )
    if "vibration" in request:
        return vibration(
            job,
            root,
            request["vibration"],
            model,
            mat,
            Sets(fixed, sides, {}, end[0]),
            out,
        )
    # Use the same numbered nodes and tetrahedra for both solves.
    nodes = ["*NODE,NSET=NALL"] + [
        f"{i}," + ",".join(format(x, ".14g") for x in xyz)
        for i, xyz in enumerate(model.xyz, 1)
    ]
    if "potential_V" in request:
        # Charge-free, homogeneous dielectric: same Laplace operator as unit conductivity.
        voltage = number(request["potential_V"])
        lines = [*nodes, "*ELEMENT,TYPE=DC3D10,ELSET=ALL"]
        lines.extend(
            f"{i}," + ",".join(map(str, row)) for i, row in enumerate(model.cells, 1)
        )
        lines.extend(
            [
                "*MATERIAL,NAME=DIELECTRIC",
                "*CONDUCTIVITY",
                "1.",
                "*SOLID SECTION,ELSET=ALL,MATERIAL=DIELECTRIC",
                "*STEP",
                "*HEAT TRANSFER,STEADY STATE",
                "*BOUNDARY",
            ]
        )
        lines.extend(
            f"{i},11,11,{v}" for ids, v in ((fixed, 0), (end, voltage)) for i in ids
        )
        lines.extend(
            [
                "*NODE PRINT,NSET=NALL",
                "NT",
                "*EL PRINT,ELSET=ALL",
                "HFL",
                "*END STEP",
                "",
            ]
        )
        text = solve(job, root, "potential", "\n".join(lines))
        out["potential_V"] = (
            nodal(text, "temperatures", len(model.xyz), 1).flatten().tolist()
        )
        flux = rows(text, "heat flux", 5)
        if not np.array_equal(
            flux[:, 0], np.repeat(np.arange(1, len(model.cells) + 1), 4)
        ):
            raise ValueError("Incomplete potential gradient")
        out["field_V_mm"] = flux[:, 2:].tolist()
        out["element_field_peak_V_mm"] = (
            np.linalg.norm(flux[:, 2:], axis=1).reshape(-1, 4).max(1).tolist()
        )
        out["element_center_mm"] = (
            model.xyz[model.cells[:, :4] - 1].mean(axis=1).tolist()
        )
        job.gate["limits"].append(
            "Charge-free Laplace field in one homogeneous dielectric. "
            "Insulated sides. No external fringing, discharge or breakdown model."
        )
    if modes is not None:
        if type(modes) is not int or modes < 1:
            raise ValueError("Positive integer mode count required")
        case = Case("modal", "static", mat["E_MPa"], mat["nu"], 1.0)
        data = deck.write(model, Sets(fixed, sides, {}, end[0]), case).split("*STEP")[0]
        data = data.replace(
            "*SOLID SECTION",
            f"*DENSITY\n{mat['density_kg_m3'] * 1e-12}\n*SOLID SECTION",
        )
        data = data.replace("*NODE\n", "*NODE,NSET=NALL\n", 1)
        data += f"*STEP\n*FREQUENCY\n{modes}\n*NODE PRINT,NSET=NALL\nU\n*END STEP\n"
        text = solve(job, root, "modal", data)
        out["modes"] = parse_modes(text, modes, len(model.xyz))
        for low, high in request.get("avoid_Hz", []):
            if not 0 <= number(low) <= number(high):
                raise ValueError("Invalid resonance band")
            for mode in out["modes"]:
                if low <= mode["frequency_Hz"] <= high:
                    job.findings.append(
                        dict(
                            check="resonance",
                            parts=members,
                            message=f"{name} natural frequency {mode['frequency_Hz']:g} Hz in [{low}, {high}] Hz",
                        )
                    )
            if high > out["modes"][-1]["frequency_Hz"]:
                job.gate["skipped"]["frequency coverage"] = (
                    "Excluded band extends above last extracted frequency"
                )
        job.gate["limits"].append(
            "Linear undamped fixed-base modes without preload. No forced-response amplitude."
        )
    if thermal is not None:
        if not isinstance(thermal, list) or len(thermal) != 2:
            raise ValueError("temperatures_C needs [support, load]")
        cold, hot = map(number, thermal)
        if min(cold, hot) < -273.15:
            raise ValueError("Temperature below absolute zero")
        lines = [*nodes, "*ELEMENT,TYPE=DC3D10,ELSET=ALL"]
        lines.extend(
            f"{i}," + ",".join(map(str, row)) for i, row in enumerate(model.cells, 1)
        )
        lines.extend(
            [
                "*MATERIAL,NAME=MAT",
                "*CONDUCTIVITY",
                str(mat["conductivity_W_mK"] / 1000),
                "*SOLID SECTION,ELSET=ALL,MATERIAL=MAT",
                "*STEP",
                "*HEAT TRANSFER,STEADY STATE",
                "*BOUNDARY",
            ]
        )
        lines.extend(
            f"{i},11,11,{v}" for ids, v in ((fixed, cold), (end, hot)) for i in ids
        )
        lines.extend(["*NODE PRINT,NSET=NALL", "NT", "*END STEP", ""])
        text = solve(job, root, "heat", "\n".join(lines))
        temps = nodal(text, "temperatures", len(model.xyz), 1).flatten()
        samples = [temps]
        job.gate["limits"].append(
            "Steady conduction. Prescribed end temperatures, insulated remaining faces."
        )
    if transient is not None:
        cold, samples = transient_field(
            job, root, transient, mat, model, nodes, part.volume
        )
        temps = samples[-1]
        out["history"] = [
            dict(
                time_s=i * transient["dt_s"],
                temperature_C=t.tolist(),
                peak_C=float(t.max()),
                minimum_C=float(t.min()),
            )
            for i, t in enumerate(samples)
        ]
    if thermal is not None or transient is not None:
        out["temperature_C"] = temps.tolist()
        if request.get("touchable", True):
            exterior = {i for _, _, ids in surface_nodes(model) for i in ids}
            indices = np.array(sorted(exterior)) - 1
            peak = max(float(row[indices].max()) for row in samples)
            out["peak_surface_C"] = peak
            cap = job.policy["maxima"]["touch_C"]
            if peak > cap:
                job.findings.append(
                    dict(
                        check="touch temperature",
                        parts=members,
                        message=f"{name} exterior node {peak:g} °C exceeds {cap} °C per {job.policy['source']}",
                    )
                )
        else:
            job.gate["skipped"]["touch temperature"] = (
                "Selected solid declared inaccessible"
            )

    if "tension_N" in request:
        area = number(loaded_area(model, sides), positive=True)
        pressure = tension / area
        out.update(
            tension_N=tension, loaded_area_mm2=area, normal_pressure_MPa=-pressure
        )
        job.gate["limits"].append(
            "Axial tension is distributed as outward pressure over the initial "
            "meshed end area. Under NLGEOM the pressure follows the face. No thread contact or failure evolution."
        )
    if pressure is None:
        return out
    case = Case(
        "part", "static", mat["E_MPa"], mat["nu"], number(pressure, positive=True)
    )
    sets = Sets(fixed, sides, {}, end[0])
    data = deck.write(model, sets, case).replace("*NODE\n", "*NODE,NSET=NALL\n", 1)
    if "tension_N" in request:
        data = data.replace("SKIN,P,", "SKIN,P,-")
    if thermal is not None or transient is not None:
        # Use the support temperature or initial uniform temperature as stress-free reference.
        alpha = mat["expansion_per_K"]
        data = data.replace(
            "*SOLID SECTION", f"*EXPANSION,ZERO={cold}\n{alpha}\n*SOLID SECTION"
        )
        data = data.replace(
            "*STEP", f"*INITIAL CONDITIONS,TYPE=TEMPERATURE\nNALL,{cold}\n*STEP"
        )
        field = "\n".join(f"{i},{v}" for i, v in enumerate(temps, 1))
        data = data.replace("*DLOAD", f"*TEMPERATURE\n{field}\n*DLOAD")
    data = data.replace("NSET=PROBE\nU", "NSET=NALL\nU\n*EL PRINT,ELSET=ALL\nS")
    nonlinear = request.get("nonlinear", False)
    if type(nonlinear) is not bool:
        raise ValueError("Expected boolean nonlinear flag")
    if "plastic" in request:
        points = []
        last = -1
        for stress_value, strain in request["plastic"]:
            if number(strain) <= last or (not points and strain != 0):
                raise ValueError("Increasing plastic strain starting at zero required")
            points.append(f"{number(stress_value, positive=True)},{strain}")
            last = strain
        if not points:
            raise ValueError("Empty plastic curve")
        data = data.replace(
            "*SOLID SECTION", "*PLASTIC\n" + "\n".join(points) + "\n*SOLID SECTION"
        )
    if nonlinear or "plastic" in request:
        data = data.replace(
            "*STEP\n*STATIC",
            ("*STEP,NLGEOM" if nonlinear else "*STEP") + "\n*STATIC\n0.1,1.,1.e-6,0.1",
        )
        data = data.replace(
            "*NODE PRINT,NSET=NALL", "*NODE PRINT,NSET=NALL,FREQUENCY=999999"
        )
        data = data.replace(
            "*EL PRINT,ELSET=ALL", "*EL PRINT,ELSET=ALL,FREQUENCY=999999"
        )
    text = solve(job, root, "elastic", data)
    u = nodal(text, "displacements", len(model.xyz), 3)
    stress = rows(text, "stresses", 8)
    if not np.array_equal(
        stress[:, 0], np.repeat(np.arange(1, len(model.cells) + 1), 4)
    ):
        raise ValueError("Missing integration point stresses")
    x, y, z, xy, xz, yz = stress[:, 2:].T
    vm = np.sqrt(
        ((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2 + 3 * (xy**2 + xz**2 + yz**2)
    )
    peak = float(vm.max())
    out.update(
        displacement_mm=u.tolist(),
        max_displacement_mm=float(np.linalg.norm(u, axis=1).max()),
        peak_von_mises_MPa=peak,
        element_peak_MPa=vm.reshape(-1, 4).max(1).tolist(),
        element_center_mm=model.xyz[model.cells[:, :4] - 1].mean(axis=1).tolist(),
    )
    job.gate["limits"].append(
        "Isotropic material with requested stress-strain law. Fixed support, normal pressure. "
        "Peak integration-point von Mises stress can be mesh sensitive."
    )
    if "allowable_MPa" not in mat:
        job.gate["skipped"]["material failure"] = "No allowable_MPa declared"
    elif peak > mat["allowable_MPa"]:
        job.findings.append(
            dict(
                check="strength",
                parts=members,
                message=f"{name} peak {peak:g} MPa exceeds supplied allowable {mat['allowable_MPa']} MPa",
            )
        )
    return out


def isolated_part(job, request, mat):
    """Only send the input STEP and selected thermal/elastic request to the pinned runtime."""
    import json
    from shutil import copyfile
    from uuid import UUID, uuid4
    from src.gui import bookworm
    from src.provenance.manifest import validate

    uid = str(uuid4())
    root = Path(job.output).resolve() / uid
    root.mkdir()
    source = job.record["scenario"]["request"]
    members = [request["part"], *request.get("bonded", [])]
    if "contact" in request:
        members.append(request["contact"]["other"])
    spec = dict(
        version=1,
        model_sha256=source["model_sha256"],
        part=request,
        materials={key: source["materials"][key] for key in members},
    )
    copyfile(job.record["inputs"]["model_files"][0], root / "model.step")
    (root / "scenario.json").write_text(json.dumps(spec, allow_nan=False))
    link = job.record["scenario"]["part_worker"] = dict(
        image=bookworm.image(), directory=str(root)
    )
    job.checkpoint()
    bookworm.invoke(uid, part_output=root)
    child = str(UUID((root / "completed").read_text()))
    path = root / (child + ".json")
    report = json.loads(path.read_text())
    validate(report)
    link.update(manifest=str(path), sha256=job.fingerprint(path))
    if (
        report["run_id"] != child
        or report.get("scenario", {}).get("request") != spec
        or source["model_sha256"]
        != report["inputs"]["sha256"].get(report["inputs"]["model_files"][0])
    ):
        raise ValueError("Bookworm worker input or result mismatch")
    if "part" not in report["scenario"]["studies"]:
        raise RuntimeError(
            "Bookworm part study failed: " + " ".join(report["gate"]["failures"])
        )
    job.record["solvers"].extend(report["solvers"])
    job.gate["limits"].extend(report["gate"]["limits"])
    for key in (
        "material failure",
        "measurement correlation",
        "touch temperature",
        *("strength " + n for n in members),
    ):
        if key in report["gate"]["skipped"]:
            job.gate["skipped"][key] = report["gate"]["skipped"][key]
    for finding in report["findings"]:
        if finding.get("severity") != "REVIEW_REQUIRED" and finding not in job.findings:
            job.findings.append(finding)
    return report["scenario"]["studies"]["part"]


def parse_modes(text, count, nodes):
    header, *shapes = text.split("displacements")
    spectrum = rows(header, "(CYCLES/TIME", 5)
    if len(shapes) != count or len(spectrum) != count:
        raise ValueError("Incomplete modal output")
    modes = []
    for i, (row, shape) in enumerate(zip(spectrum, shapes, strict=True), 1):
        if row[0] != i or row[1] <= 0 or row[3] <= 0 or row[4] != 0:
            raise ValueError(f"Unresolved mode {i} {row.tolist()}")
        vectors = nodal("displacements" + shape, "displacements", nodes, 3)
        peak = np.linalg.norm(vectors, axis=1).max()
        if not peak:
            raise ValueError("Zero modal shape")
        modes.append(
            dict(frequency_Hz=float(row[3]), relative_shape=(vectors / peak).tolist())
        )
    return modes


def transient_field(job, root, spec, mat, model, nodes, volume):
    """CalculiX DC3D10 with SI thermal quantities converted to mm, kg, J and seconds."""
    from .networks import grid
    from .study import check_keys, number

    check_keys(
        spec,
        "steps dt_s initial_C specific_heat_J_kgK",
        "watts flux_W_m2 ambient_C film_W_m2K",
    )
    dt, steps = grid(spec)
    initial = number(spec["initial_C"])
    cp = number(spec["specific_heat_J_kgK"], positive=True)
    flux = spec.get("flux_W_m2", {})
    if not isinstance(flux, dict) or ("watts" not in spec and not flux):
        raise ValueError(
            "Provide volumetric watts or a mapping of faces to inward flux_W_m2"
        )
    source = number(spec.get("watts", 0)) / volume
    if initial < -273.15 or ("ambient_C" in spec) != ("film_W_m2K" in spec):
        raise ValueError("Invalid initial temperature or incomplete convection input")
    lines = [*nodes, "*ELEMENT,TYPE=DC3D10,ELSET=ALL"]
    lines.extend(
        f"{i}," + ",".join(map(str, row)) for i, row in enumerate(model.cells, 1)
    )
    lines.extend(
        [
            "*MATERIAL,NAME=MAT",
            "*CONDUCTIVITY",
            str(mat["conductivity_W_mK"] / 1000),
            "*DENSITY",
            format(mat["density_kg_m3"] * 1e-9, ".14g"),
            "*SPECIFIC HEAT",
            str(cp),
            "*SOLID SECTION,ELSET=ALL,MATERIAL=MAT",
            "*INITIAL CONDITIONS,TYPE=TEMPERATURE",
            f"NALL,{initial}",
            f"*STEP,INC={steps + 1}",
            "*HEAT TRANSFER,DIRECT",
            f"{dt},{dt * steps}",
            "*DFLUX",
            f"ALL,BF,{source:.14g}",
        ]
    )
    # CalculiX *DFLUX Sn labels follow the same tetrahedral faces as *FILM Fn.
    for selector, value in flux.items():
        inward = number(value) * 1e-6
        _, sides = boundary(model, selector)
        lines.extend(f"{element},S{side},{inward:.14g}" for element, side in sides)
    if "ambient_C" in spec:
        ambient = number(spec["ambient_C"])
        if ambient < -273.15:
            raise ValueError("Ambient temperature below absolute zero")
        coefficient = number(spec["film_W_m2K"], positive=True) * 1e-6
        lines.append("*FILM")
        lines.extend(
            f"{element},F{side},{ambient},{coefficient:.14g}"
            for element, side, _, _ in faces.boundary(model)
        )
    lines.extend(["*NODE PRINT,NSET=NALL,FREQUENCY=1", "NT", "*END STEP", ""])
    text = solve(job, root, "heat", "\n".join(lines))
    frames = text.split("temperatures")[1:]
    if len(frames) != steps:
        raise ValueError(f"Expected {steps} transient fields, received {len(frames)}")
    samples = [np.full(len(model.xyz), initial)]
    for i, frame in enumerate(frames, 1):
        printed_time = float(frame.splitlines()[0].split()[-1])
        if not np.isclose(printed_time, i * dt, atol=0, rtol=1e-6):
            raise ValueError("Unexpected CalculiX time label")
        sample = nodal(
            "temperatures" + frame, "temperatures", len(model.xyz), 1
        ).flatten()
        if sample.min() < -273.15:
            raise ValueError("Nonphysical thermal solution")
        samples.append(sample)
    job.gate["limits"].append(
        "Transient FEM with constant loads (bulk or planar face flux) and optional all-face film cooling. "
        "Constant properties. Only final temperatures feed static stress."
    )
    return initial, samples


def vibration(job, root, spec, model, mat, sets, out):
    """Direct implicit dynamics with a piecewise linear pressure amplitude."""
    from .networks import grid
    from .study import check_keys, number
    from .evidence import label

    check_keys(
        spec, "steps dt_s pressure_MPa source", "max_displacement_mm stress_probe"
    )
    dt, steps = grid(spec)
    label(spec["source"])
    loads = [number(v) for v in spec["pressure_MPa"]]
    if len(loads) != steps + 1 or loads[0] != 0:
        raise ValueError("Supply one pressure per sample starting at zero")
    case = Case("vibration", "static", mat["E_MPa"], mat["nu"], 1.0)
    data = deck.write(model, sets, case).split("*STEP")[0]
    data = data.replace("*NODE\n", "*NODE,NSET=NALL\n", 1)
    data = data.replace(
        "*SOLID SECTION",
        f"*DENSITY\n{mat['density_kg_m3'] * 1e-12:.12g}\n*SOLID SECTION",
    )
    data += "*AMPLITUDE,NAME=DRIVE\n" + "".join(
        f"{i * dt:.12g},{v:.12g}\n" for i, v in enumerate(loads)
    )
    data += (
        f"*STEP,INC={steps + 1}\n*DYNAMIC,DIRECT,ALPHA=0\n{dt:.12g},{steps * dt:.12g}\n"
        "*DLOAD,AMPLITUDE=DRIVE\nSKIN,P,1.\n*NODE PRINT,NSET=NALL,FREQUENCY=1\nU\n"
        "*EL PRINT,ELSET=ALL,FREQUENCY=1\nS\n*END STEP\n"
    )
    job.gate["limits"].append(
        "Fixed-base linear elastic dynamics from rest. Uniform face pressure, "
        "linear interpolation, no physical damping, contact, or time-step convergence claim."
    )
    text = solve(job, root, "vibration", data)
    frames = text.split("displacements")[1:]
    if len(frames) != steps:
        raise ValueError("Incomplete dynamic displacement history")

    def sample(i, u, vm):
        return dict(
            time_s=i * dt,
            pressure_MPa=loads[i],
            displacement_mm=u.tolist(),
            peak_mm=float(np.linalg.norm(u, axis=1).max()),
            peak_MPa=float(vm.max()),
            element_peak_MPa=vm.tolist(),
        )

    history = [sample(0, np.zeros_like(model.xyz), np.zeros(len(model.cells)))]
    if "stress_probe" in spec:
        probe = spec["stress_probe"]
        check_keys(probe, "element point axis")
        element, point = probe["element"], probe["point"]
        if (
            type(element) is not int
            or not 1 <= element <= len(model.cells)
            or type(point) is not int
            or not 1 <= point <= 4
            or probe["axis"] not in ("X", "Y", "Z")
        ):
            raise ValueError("Invalid element, integration point or stress axis")
        slot = (element - 1) * 4 + point - 1
        history[0]["normal_MPa"] = 0.0
        out["stress_probe"] = probe
    for i, frame in enumerate(frames, 1):
        disp, stress = frame.split("stresses")
        for field in (disp, stress):
            if not np.isclose(
                float(field.splitlines()[0].split()[-1]), i * dt, rtol=1e-6, atol=0
            ):
                raise ValueError("Unexpected dynamic output time")
        u = nodal("displacements" + disp, "displacements", len(model.xyz), 3)
        s = rows("stresses" + stress, "stresses", 8)
        if not np.array_equal(
            s[:, 0], np.repeat(np.arange(1, len(model.cells) + 1), 4)
        ):
            raise ValueError("Missing vibration stresses")
        x, y, z, xy, xz, yz = s[:, 2:].T
        vm = np.sqrt(
            ((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2
            + 3 * (xy**2 + xz**2 + yz**2)
        )
        history.append(sample(i, u, vm.reshape(-1, 4).max(1)))
        if "stress_probe" in spec:
            if s[slot, 1] != point:
                raise ValueError("Unexpected integration point ordering")
            history[-1]["normal_MPa"] = float(s[slot, 2 + "XYZ".index(probe["axis"])])
    peak = max(history, key=lambda r: r["peak_mm"])
    worst = max(history, key=lambda r: r["peak_MPa"])
    out.update(
        history=history,
        max_displacement_mm=peak["peak_mm"],
        peak_time_s=peak["time_s"],
        peak_von_mises_MPa=worst["peak_MPa"],
        displacement_mm=history[-1]["displacement_mm"],
        element_peak_MPa=history[-1]["element_peak_MPa"],
        element_center_mm=model.xyz[model.cells[:, :4] - 1].mean(axis=1).tolist(),
    )
    if "max_displacement_mm" in spec and peak["peak_mm"] > number(
        spec["max_displacement_mm"], positive=True
    ):
        job.findings.append(
            dict(
                check="vibration",
                parts=out["members"],
                message=f"{out['part']} reaches {peak['peak_mm']:g} mm at {peak['time_s']:g} s above displacement limit",
            )
        )
    if "allowable_MPa" not in mat:
        job.gate["skipped"]["material failure"] = "No allowable_MPa declared"
    elif worst["peak_MPa"] > mat["allowable_MPa"]:
        job.findings.append(
            dict(
                check="strength",
                parts=out["members"],
                message=f"{out['part']} reaches {worst['peak_MPa']:g} MPa at {worst['time_s']:g} s above allowable",
            )
        )
    return out
