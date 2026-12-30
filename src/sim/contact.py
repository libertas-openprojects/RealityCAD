"""Displacement-controlled, frictionless CalculiX contact between planar end faces."""

from pathlib import Path
import numpy as np

from .calculix import mesh, runner
from .study import check_keys, number, material
from .evidence import label
from src.validate.geometry import check_solid


def contact_pair(job, request):
    from build123d import export_step
    from src.cad.interference import common
    from .part import boundary, solve, nodal, rows

    check_keys(request, "part mesh_mm fixed loaded contact")
    spec = request["contact"]
    check_keys(spec, "other closure_mm penalty_MPa_mm source", "max_reaction_N")
    label(spec["source"])
    names = [request["part"], spec["other"]]
    if names[0] == names[1] or common(*(job.parts[n] for n in names)):
        raise ValueError("Select two distinct solids without initial overlap")
    approach = number(spec["closure_mm"])
    penalty = number(spec["penalty_MPa_mm"], positive=True)
    fixed, loaded = request["fixed"], request["loaded"]
    if (fixed, loaded) not in [(a + s, a + t) for a in "XYZ" for s, t in ("+-", "-+")]:
        raise ValueError("Choose opposed axial extrema on the supported body")
    axis = "XYZ".index(loaded[0])
    direction = 1 if loaded[1] == "+" else -1
    job.record["solvers"].append(runner.verify())
    root = Path(job.output) / job.record["run_id"] / "part"
    root.mkdir(parents=True)
    xyz, cells, supports, surfaces, lines, ends = [], [], [], [], [], []
    nn = ne = 0
    for i, name in enumerate(names):
        solid = job.parts[name]
        check_solid(solid)
        mat = material(job, name)
        step = root / f"body{i}.step"
        if not export_step(solid, step):
            raise ValueError("Contact solid export failed")
        job.fingerprint(step)
        model = mesh.mesh(step, number(request["mesh_mm"], positive=True))
        support, _ = boundary(model, loaded if i else fixed)
        face, sides = boundary(model, fixed if i else loaded)
        if set(face) & set(support):
            raise ValueError("Contact and support nodes must be distinct")
        ends.append(model.xyz[face[0] - 1, axis])
        supports.append([n + nn for n in support])
        surfaces.append([f"{el + ne},S{side}" for el, side in sides])
        xyz.append(model.xyz)
        cells.append(model.cells + nn)
        lines.append("*NODE,NSET=NALL")
        lines.extend(
            f"{n}," + ",".join(format(x, ".14g") for x in pt)
            for n, pt in enumerate(model.xyz, nn + 1)
        )
        lines.append(f"*ELEMENT,TYPE=C3D10,ELSET=BODY{i}")
        lines.extend(
            f"{n}," + ",".join(map(str, row)) for n, row in enumerate(cells[-1], ne + 1)
        )
        lines.extend(
            [
                f"*MATERIAL,NAME=MAT{i}",
                "*ELASTIC",
                f"{mat['E_MPa']},{mat['nu']}",
                f"*SOLID SECTION,ELSET=BODY{i},MATERIAL=MAT{i}",
                f"*NSET,NSET=END{i}",
            ]
        )
        lines.extend(
            ",".join(map(str, supports[i][j : j + 10]))
            for j in range(0, len(support), 10)
        )
        nn += len(model.xyz)
        ne += len(model.cells)
    gap = float(direction * (ends[1] - ends[0]))
    if gap < 0:
        raise ValueError("Contact surfaces must face each other in axial order")
    for i, surface in enumerate(surfaces):
        lines.extend([f"*SURFACE,NAME=FACE{i},TYPE=ELEMENT", *surface])
    lines.extend(
        [
            "*ELSET,ELSET=ALL",
            "BODY0,BODY1",
            "*SURFACE INTERACTION,NAME=PAIR",
            "*SURFACE BEHAVIOR,PRESSURE-OVERCLOSURE=LINEAR",
            str(penalty),
            "*CONTACT PAIR,INTERACTION=PAIR,TYPE=SURFACE TO SURFACE",
            "FACE1,FACE0",
            "*BOUNDARY",
            "END0,1,3",
        ]
    )
    for dof in range(1, 4):
        if dof != axis + 1:
            lines.append(f"END1,{dof},{dof}")
    lines.extend(
        [
            "*STEP,NLGEOM",
            "*STATIC",
            "0.1,1.,1.e-6,0.1",
            "*BOUNDARY",
            f"END1,{axis + 1},{axis + 1},{-direction * approach}",
            "*NODE PRINT,NSET=NALL,FREQUENCY=999999",
            "U,RF",
            "*EL PRINT,ELSET=ALL,FREQUENCY=999999",
            "S",
            "*END STEP",
            "",
        ]
    )
    job.gate["limits"].append(
        "Two nonlinear elastic solids with frictionless surface contact. "
        "Only opposed planar extrema interact. Rear faces clamped and driven axially. "
        "User penalty permits penetration. No mesh or penalty convergence or thread model."
    )
    text = solve(job, root, "contact", "\n".join(lines))
    u = nodal(text, "displacements", nn, 3)
    rf = nodal(text, "forces", nn, 3)
    reactions = [float(rf[np.array(ids) - 1, axis].sum()) for ids in supports]
    force = abs(reactions[0])
    stress = rows(text, "stresses", 8)
    if not np.array_equal(stress[:, 0], np.repeat(np.arange(1, ne + 1), 4)):
        raise ValueError("Incomplete contact stress field")
    x, y, z, xy, xz, yz = stress[:, 2:].T
    vm = np.sqrt(
        ((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2 + 3 * (xy**2 + xz**2 + yz**2)
    )
    peak = vm.reshape(-1, 4).max(1)
    start = 0
    by_part = {}
    for name, elements in zip(names, cells):
        value = float(peak[start : start + len(elements)].max())
        by_part[name] = value
        start += len(elements)
        limit = material(job, name).get("allowable_MPa")
        if limit is None:
            job.gate["skipped"]["strength " + name] = "No allowable_MPa declared"
        elif value > limit:
            job.findings.append(
                dict(
                    check="strength",
                    parts=[name],
                    message=f"{name} peak {value:g} MPa exceeds supplied allowable {limit} MPa",
                )
            )
    if "max_reaction_N" in spec and force > number(
        spec["max_reaction_N"], positive=True
    ):
        job.findings.append(
            dict(
                check="contact reaction",
                parts=names,
                message=f"{names} reaction {force:g} N exceeds {spec['max_reaction_N']} N",
            )
        )
    points = np.vstack(xyz)
    return dict(
        part=names[0],
        members=names,
        xyz_mm=points.tolist(),
        cells=ne,
        displacement_mm=u.tolist(),
        max_displacement_mm=float(np.linalg.norm(u, axis=1).max()),
        element_center_mm=points[np.vstack(cells)[:, :4] - 1].mean(axis=1).tolist(),
        element_peak_MPa=peak.tolist(),
        peak_von_mises_MPa=float(peak.max()),
        peak_by_part_MPa=by_part,
        initial_gap_mm=gap,
        axial_reactions_N=reactions,
        reaction_N=force,
    )
