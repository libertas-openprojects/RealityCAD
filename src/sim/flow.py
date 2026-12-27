"""OpenFOAM icoFoam on a rectangular STEP fluid volume with a translating lid."""
from pathlib import Path
import re
import numpy as np

from .study import native, check_keys, number, block


def cavity(job, spec):
    check_keys(spec, "part cells dt_s steps viscosity_m2_s lid_m_s")
    low, high = block(job.parts[spec["part"]])
    nx, ny, nz = spec["cells"]
    steps = spec["steps"]
    if any(type(n) is not int or n < 1 for n in (nx, ny, nz, steps)) or min(nx, ny, nz) < 2:
        raise ValueError("Positive step count and at least two cells on each axis required")
    dt = number(spec["dt_s"], positive=True)
    viscosity = number(spec["viscosity_m2_s"], positive=True)
    speed = number(spec["lid_m_s"])
    root = Path(job.output)/job.record["run_id"]/"flow"
    root.mkdir(parents=True)
    def write(path, body, kind="dictionary"):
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
    native(job, root, "blockMesh")
    log = native(job, root, "icoFoam")
    times = re.findall(r"^Time = (\S+)", log, re.M)
    if len(times) != steps or "End" not in log:
        raise RuntimeError("Incomplete icoFoam history")
    def field(time, name, components):
        path = root/time/name
        match = re.search(r"internalField\s+nonuniform\s+List<\w+>\s+\d+\s*\((.*?)\)\s*;",
                          path.read_text(), re.S)
        if not match:
            raise ValueError(f"Missing OpenFOAM {name} field")
        arr = np.array(match[1].replace("(", " ").replace(")", " ").split(), dtype=float)
        if not np.isfinite(arr).all():
            raise ValueError("Invalid flow field")
        return arr.reshape(nx*ny*nz, components)
    history = []
    for time in times:
        u = field(time, "U", 3)
        p = field(time, "p", 1)
        history.append(dict(time_s=float(time), velocity_m_s=u.tolist(), pressure_m2_s2=p.flatten().tolist()))
    job.gate["limits"].append("Selected block defines the fluid domain. Incompressible laminar "
                              "lid-driven cavity, no-slip walls, kinematic pressure relative to cell 0. "
                              "No turbulence, gas rarefaction or grid/time convergence assessment.")
    return dict(**history[-1], history=history,
                max_speed_m_s=float(np.linalg.norm(u, axis=1).max()), min_mm=low.tolist(), max_mm=high.tolist())
