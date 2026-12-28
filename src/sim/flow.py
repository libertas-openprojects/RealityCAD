"""OpenFOAM icoFoam on a STEP fluid volume with a translating lid."""
from pathlib import Path
import re
import numpy as np

from .study import native, check_keys, number, block


def cavity(job, spec):
    unstructured = "mesh_mm" in spec
    check_keys(spec, "part dt_s steps viscosity_m2_s", "cells mesh_mm lid_m_s pressure_drop_Pa density_kg_m3")
    part = job.parts[spec["part"]]
    if unstructured:
        if "cells" in spec or "pressure_drop_Pa" not in spec:
            raise ValueError("STEP meshing requires a pressure channel without block cell counts")
        length = number(spec["mesh_mm"], positive=True)
    else:
        low, high = block(part)
        nx, ny, nz = spec["cells"]
        if any(type(n) is not int or n < 2 for n in (nx,ny,nz)):
            raise ValueError("At least two cells on each axis required")
        count = nx*ny*nz
    steps = spec["steps"]
    if type(steps) is not int or steps < 1:
        raise ValueError("Positive step count required")
    dt = number(spec["dt_s"], positive=True)
    viscosity = number(spec["viscosity_m2_s"], positive=True)
    channel = "pressure_drop_Pa" in spec
    if channel == ("lid_m_s" in spec) or channel != ("density_kg_m3" in spec):
        raise ValueError("Choose lid_m_s or pressure_drop_Pa and density_kg_m3")
    speed = number(spec.get("lid_m_s", 0))
    if channel:
        drop = number(spec["pressure_drop_Pa"])/number(spec["density_kg_m3"], positive=True)
    root = Path(job.output)/job.record["run_id"]/"flow"
    root.mkdir(parents=True)
    def write(path, body, kind="dictionary"):
        if unstructured and path in ("0/p","0/U"):
            body = re.sub(r"lid \{[^}]*\}", "", body)
        if channel:
            if path == "system/blockMeshDict":
                body = body.replace("(1 2 6 5)", "").replace("(3 0 4 7)", "").replace("boundary (", """boundary (
 inlet {type patch; faces ((3 0 4 7));}
 outlet {type patch; faces ((1 2 6 5));}""")
            if path == "0/U":
                body = body.replace("boundaryField {", """boundaryField {
 inlet {type zeroGradient;}
 outlet {type zeroGradient;}""")
            if path == "0/p":
                body = body.replace("boundaryField {", "boundaryField { inlet {type fixedValue; value uniform "
                    + str(drop)+";} outlet {type fixedValue; value uniform 0;}")
        file = root/path
        file.parent.mkdir(exist_ok=True)
        file.write_text("FoamFile\n{\n version 2.0; format ascii; class "+kind+
                        "; object "+file.name+";\n}\n"+body+"\n")
        job.fingerprint(file)
    write("system/controlDict", f"""
application icoFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime {dt*steps};
deltaT {dt}; writeControl timeStep; writeInterval 1;
writeFormat ascii; writePrecision 15; timePrecision 15;
runTimeModifiable false;
""")
    if not unstructured:
        vertices = []
        for code in ("000","100","110","010","001","101","111","011"):
            vertices.append("("+" ".join(str((low,high)[int(c)][i]) for i,c in enumerate(code))+")")
        write("system/blockMeshDict", f"""
convertToMeters 0.001;
vertices ({" ".join(vertices)});
blocks (hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1));
edges ();
boundary (
 lid {{ type wall; faces ((4 5 6 7)); }}
 sides {{ type wall; faces ((0 3 2 1)(0 1 5 4)(1 2 6 5)(2 3 7 6)(3 0 4 7)); }}
);
mergePatchPairs ();
""")
    write("constant/transportProperties", f"nu [0 2 -1 0 0 0 0] {viscosity};")
    write("0/U", f"""
dimensions [0 1 -1 0 0 0 0];
internalField uniform (0 0 0);
boundaryField {{
 lid {{ type fixedValue; value uniform ({speed} 0 0); }}
 sides {{ type fixedValue; value uniform (0 0 0); }}
}}
""", "volVectorField")
    write("0/p", """
dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField { lid {type zeroGradient;} sides {type zeroGradient;} }
""", "volScalarField")
    write("system/fvSchemes", """
ddtSchemes {default Euler;}
gradSchemes {default Gauss linear;}
divSchemes {default none; div(phi,U) Gauss linear;}
laplacianSchemes {default Gauss linear corrected;}
interpolationSchemes {default linear;}
snGradSchemes {default corrected;}
fluxRequired {default no; p;}
""")
    write("system/fvSolution", """
solvers
{
 p { solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0; }
 pFinal { $p; relTol 0; }
 U { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-10; relTol 0; }
}
PISO { nCorrectors 2; nNonOrthogonalCorrectors 0; pRefCell 0; pRefValue 0; }
""")
    if unstructured:
        from .flow_mesh import fluid_mesh
        count, low, high = fluid_mesh(job,root,part,length)
    else:
        native(job, root, "blockMesh")
    log = native(job, root, "icoFoam")
    times = re.findall(r"^Time = (\S+)", log, re.M)
    if len(times) != steps or "End" not in log:
        raise RuntimeError("Incomplete icoFoam history")
    def field(time, name, components):
        path = root/time/name
        uniform = re.search(r"internalField\s+uniform\s+([^;]+);", path.read_text())
        if uniform:
            values = np.array(uniform[1].strip("() ").split(), dtype=float)
            if len(values) != components or not np.isfinite(values).all():
                raise ValueError("Invalid uniform field")
            return np.tile(values, (count, 1))
        match = re.search(r"internalField\s+nonuniform\s+List<\w+>\s+\d+\s*\((.*?)\)\s*;",
                          path.read_text(), re.S)
        if not match:
            raise ValueError(f"Missing OpenFOAM {name} field")
        arr = np.array(match[1].replace("(", " ").replace(")", " ").split(), dtype=float)
        if not np.isfinite(arr).all():
            raise ValueError("Invalid flow field")
        return arr.reshape(count, components)
    extra = {}
    if unstructured:
        extra["centers_mm"] = (field("0","C",3)*1000).tolist()
        job.gate["limits"].append("Gmsh linear tetrahedra approximate curved STEP walls. "
            "Planar X extrema are ports. No mesh independence study.")
    history = []
    for time in times:
        u = field(time, "U", 3)
        p = field(time, "p", 1)
        history.append(dict(time_s=(len(history)+1)*dt, velocity_m_s=u.tolist(), pressure_m2_s2=p.flatten().tolist()))
    job.gate["limits"].append("Incompressible laminar flow, no-slip walls. No turbulence, gas rarefaction or "
        "grid/time convergence assessment. " + ("Pressure-driven X channel, zero outlet reference."
        if channel else "Lid-driven cavity, pressure relative to cell 0."))
    return dict(**extra, **history[-1], history=history,
                max_speed_m_s=float(np.linalg.norm(u, axis=1).max()), min_mm=low.tolist(), max_mm=high.tolist())
