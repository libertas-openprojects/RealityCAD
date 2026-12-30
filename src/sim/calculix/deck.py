"""Standalone linear steps per CalculiX 2.24 splitline.f and buckles.f."""

import math


def write(mesh, sets, case):
    if not sets.fixed or not sets.loaded:
        raise ValueError("empty restraint or pressure surface")
    if not (
        0 < case.E < math.inf
        and -1 < case.nu < 0.5
        and 0 < case.pressure < math.inf
        and math.isfinite(case.tol)
    ):
        raise ValueError("invalid physical parameters")
    lines = ["*NODE"]
    for i, xyz in enumerate(mesh.xyz, 1):
        lines.append(f"{i}," + ",".join(format(x, ".14g") for x in xyz))
    lines.append("*ELEMENT,TYPE=C3D10,ELSET=ALL")
    for i, row in enumerate(mesh.cells, 1):
        lines.append(f"{i}," + ",".join(map(str, row)))
    lines.append("*NSET,NSET=BASE")
    for i in range(0, len(sets.fixed), 10):
        lines.append(",".join(map(str, sets.fixed[i : i + 10])))
    lines.extend(
        [
            "*MATERIAL,NAME=MAT",
            "*ELASTIC",
            f"{case.E},{case.nu}",
            "*SOLID SECTION,ELSET=ALL,MATERIAL=MAT",
            "*BOUNDARY",
            "BASE,1,3",
            "*SURFACE,NAME=SKIN,TYPE=ELEMENT",
        ]
    )
    lines.extend(f"{el},S{label}" for el, label in sets.loaded)
    if case.regime == "buckling" and case.nev > 0:
        n = case.nev
        tol = case.tol if case.tol > 0 else 0.01
        space = case.ncv if case.ncv > 0 else 5 * n
        iterations = case.mxiter if case.mxiter > 0 else 1000
        lines.extend(["*STEP", "*BUCKLE", f"{n},{tol},{space},{iterations}"])
    elif case.regime == "static" and sets.probe:
        lines.extend(["*NSET,NSET=PROBE", str(sets.probe), "*STEP", "*STATIC"])
    else:
        raise ValueError("unsupported step or missing probe")
    lines.extend(["*DLOAD", f"SKIN,P,{case.pressure}"])
    if case.regime == "static":
        lines.extend(["*NODE PRINT,NSET=PROBE", "U"])
    return "\n".join([*lines, "*END STEP", ""])
