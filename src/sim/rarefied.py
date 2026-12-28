"""Sealed or open argon box using OpenFOAM v1912 DSMC. No continuum substitution."""
from pathlib import Path
import re
import numpy as np
from .study import native, check_keys, number, vector, block
from .flow import read_field
from .networks import grid
from .evidence import label


def rarefied(job, spec):
    check_keys(spec,"part cells dt_s steps temperature_K wall_K drift_m_s density_per_m3 molecules_per_parcel source","reservoir")
    label(spec["source"])
    low, high = block(job.parts[spec["part"]])
    nx,ny,nz = spec["cells"]
    if any(type(n) is not int or n<1 for n in (nx,ny,nz)):
        raise ValueError("Positive DSMC cell counts required")
    dt,steps = grid(spec)
    count = nx*ny*nz
    density = number(spec["density_per_m3"],positive=True)
    weight = number(spec["molecules_per_parcel"],positive=True)
    wall = number(spec["wall_K"],positive=True)
    temperature = number(spec["temperature_K"],positive=True)
    drift = " ".join(map(str,vector(spec["drift_m_s"])))
    volume = float(np.prod((high-low)*.001))
    root = Path(job.output)/job.record["run_id"]/"rarefied"
    root.mkdir(parents=True)
    def write(path,body,kind="dictionary"):
        f = root/path
        f.parent.mkdir(exist_ok=True)
        f.write_text(f"FoamFile\n{{\n version 2.0; format ascii; class {kind}; object {f.name};\n}}\n{body}\n")
        job.fingerprint(f)
    vertices = ["("+" ".join(str((low,high)[int(c)][i]) for i,c in enumerate(code))+")"
                for code in ("000","100","110","010","001","101","111","011")]
    faces = {"Z+":"(4 5 6 7)", "Z-":"(0 3 2 1)", "Y-":"(0 1 5 4)",
             "X+":"(1 2 6 5)", "Y+":"(2 3 7 6)", "X-":"(3 0 4 7)"}
    port = ""
    ambient = 0
    boundary = ""
    if "reservoir" in spec:
        gas = spec["reservoir"]
        check_keys(gas, "face density_per_m3 temperature_K drift_m_s source")
        label(gas["source"])
        ambient = number(gas["density_per_m3"])
        if ambient < 0 or gas["face"] not in faces:
            raise ValueError("Select one box face and a nonnegative reservoir density")
        port = f"port {{ type patch; faces ({faces.pop(gas['face'])}); }}"
        reservoir_T = number(gas["temperature_K"], positive=True)
        reservoir_U = "("+" ".join(map(str, vector(gas["drift_m_s"])))+")"
    write("system/blockMeshDict",f"""
scale 0.001;
vertices ({" ".join(vertices)});
blocks (hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1));
boundary ( walls {{ type wall; faces ({" ".join(faces.values())}); }} {port} );
""")
    write("system/controlDict",f"""
application dsmcFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime {steps*dt}; deltaT {dt};
writeControl timeStep; writeInterval 1; writeFormat ascii; writePrecision 15;
timePrecision 15; runTimeModifiable false; adjustTimeStep no;
""")
    write("system/fvSchemes","\n".join(f"{key}Schemes {{default none;}}" for key in
        ("ddt","grad","div","laplacian","interpolation","snGrad")))
    write("system/fvSolution","solvers {}")
    write("system/dsmcInitialiseDict",f"""
numberDensities {{ Ar {density}; }}
temperature {temperature};
velocity ({drift});
""")
    # Argon properties from OpenFOAM v1912 discreteMethods/dsmcFoam/supersonicCorner.
    write("constant/dsmcProperties",f"""
nEquivalentParticles {weight};
WallInteractionModel MaxwellianThermal;
BinaryCollisionModel VariableHardSphere;
VariableHardSphereCoeffs {{ Tref 273; }}
InflowBoundaryModel FreeStream;
FreeStreamCoeffs {{ numberDensities {{ Ar {ambient}; }} }}
typeIdList (Ar);
moleculeProperties {{
 Ar {{ mass 66.3e-27; diameter 4.17e-10; internalDegreesOfFreedom 0; omega 0.81; }}
}}
""")
    for name, dims in dict(boundaryT="0 0 0 1",boundaryU="0 1 -1 0",dsmcRhoN="0 -3 0 0",
            rhoN="0 -3 0 0",rhoM="1 -3 0 0",fD="1 -1 -2 0",iDof="0 -3 0 0",internalE="1 -1 -2 0",
            linearKE="1 -1 -2 0",momentum="1 -2 -1 0",q="1 0 -3 0").items():
        vec = name in ("boundaryU","momentum","fD")
        zero = "(0 0 0)" if vec else "0"
        kind = "fixedValue" if name.startswith("boundary") else "calculated"
        if port:
            value = {"boundaryT":reservoir_T, "boundaryU":reservoir_U}.get(name, zero)
            boundary = f"port {{ type {kind}; value uniform {value}; }}"
        write("0/"+name,f"""
dimensions [{dims} 0 0 0];
internalField uniform {zero};
boundaryField {{ walls {{ type {kind}; value uniform {wall if name=="boundaryT" else zero}; }} {boundary} }}
""","volVectorField" if vec else "volScalarField")
    job.gate["limits"].append("OpenFOAM v1912 supersonicCorner argon variable-hard-sphere properties. "
        + ("Single free-stream reservoir, outgoing parcels escape. " if port else "Sealed volume. ")
        + "Rectangular box, stationary thermal walls. Instantaneous stochastic samples only. "
        "No pump, surface chemistry, mean-free-path, time-step or statistical convergence check.")
    native(job,root,"blockMesh")
    init = native(job,root,"dsmcInitialise")
    job.fingerprint(root/"dsmcInitialise.log")
    initial = int(re.search(r"Total number of molecules added:\s*(\d+)",init)[1])
    if not initial:
        raise ValueError("No initialized DSMC parcels")
    log = native(job,root,"dsmcFoam")
    times = re.findall(r"^Time = (\S+)",log,re.M)
    if len(times)!=steps or "End" not in log:
        raise ValueError("Incomplete DSMC history")
    job.fingerprint(root/"dsmcFoam.log")
    counts = [int(n) for n in re.findall(r"Number of dsmc particles\s*=\s*(\d+)",log)]
    incoming = [int(n) for n in re.findall(r"Particles inserted\s*=\s*(\d+)",log)]
    if len(counts) != steps or len(incoming) != steps:
        raise ValueError("Incomplete DSMC population accounting")
    if not port and (counts != [initial]*steps or any(incoming)):
        raise ValueError("Closed DSMC parcel population changed or was not reported")
    history = []
    previous = initial
    for i,time in enumerate(times,1):
        entered, remaining = incoming[i-1], counts[i-1]
        escaped = previous + entered - remaining
        if escaped < 0 or (ambient == 0 and entered):
            raise ValueError("Inconsistent DSMC boundary counts")
        previous = remaining
        rho = read_field(root,count,time,"rhoN",1).flatten()
        if np.any(rho<0) or not np.isfinite(rho).all() or round(float(rho.mean()*volume/weight)) != remaining:
            raise ValueError("DSMC cell inventory disagrees with parcel log")
        history.append(dict(time_s=i*dt,number_density_m3=rho.tolist(),
            mean_density_m3=float(rho.mean()), molecules=remaining*weight,
            incoming_molecules=entered*weight, escaped_molecules=escaped*weight))
    return dict(history=history,initial_parcels=initial,expected_molecules=density*volume,min_mm=low.tolist(),max_mm=high.tolist(),cells=spec["cells"])
