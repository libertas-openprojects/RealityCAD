"""Magpylib loop fields and Xraylib uncollided primary attenuation."""
from math import exp
import numpy as np
from scipy.spatial.transform import Rotation

from .study import block, vector, check_keys, material, number, python_solver


def magnetic(job, spec):
    if "coils" in spec:
        check_keys(spec,"coils probes_mm","target")
        coils = spec["coils"]
        if not coils:
            raise ValueError("Provide at least one coil")
    else:
        check_keys(spec, "center_mm diameter_mm probes_mm", "current_A target")
        coils = [{k:v for k,v in spec.items() if k not in ("target","probes_mm")}]
    mag = python_solver(job, "magpylib")
    points = np.array([vector(p) for p in spec["probes_mm"]])/1000
    if not len(points):
        raise ValueError("Supply at least one field probe")
    scenario = job.record["scenario"]
    loops, currents = [], []
    trace = None
    for coil in coils:
        check_keys(coil, "center_mm diameter_mm", "current_A transient_A rotation_deg turns")
        turns = coil.get("turns",1)
        if type(turns) is not int or turns < 1:
            raise ValueError("Positive integer turns required")
        if "transient_A" in coil:
            key = coil["transient_A"]
            if "current_A" in coil or not key.endswith("_A"):
                raise ValueError("Select exactly one coil current in amperes")
            trace = scenario["studies"]["transient"]["history"]
            values = [number(row[key])*turns for row in trace]
        else:
            current = coil["current_A"] if "current_A" in coil else scenario["studies"]["circuit"]["current_A"]
            values = [number(current)*turns]
        currents.append(values)
        loops.append(mag.current.Circle(position=np.array(vector(coil["center_mm"]))/1000,
            orientation=Rotation.from_euler("xyz",vector(coil.get("rotation_deg",[0,0,0])),degrees=True),
            diameter=number(coil["diameter_mm"], positive=True)/1000, current=values[0]))
    def excite(index):
        for loop, series in zip(loops,currents,strict=True):
            loop.current = series[index if len(series)>1 else 0]
    def field(index):
        excite(index)
        b = sum(np.asarray(loop.getB(points)).reshape(-1,3) for loop in loops)
        if not np.isfinite(b).all():
            raise ValueError("Nonfinite magnetic field")
        return b.tolist()
    result = dict(B_T=field(0),ampere_turns=[series[0] for series in currents])
    if "coils" not in spec:
        result["current_A"] = currents[0][0]
    if trace:
        result["history"] = []
        for i,row in enumerate(trace):
            b = field(i)
            result["history"].append(dict(time_s=row["time_s"],B_T=b,
                peak_T=float(np.linalg.norm(b,axis=1).max())))
    target = spec.get("target")
    if target is not None:
        check_keys(target, "part polarization_T mesh epsilon_m")
        if type(target["mesh"]) is not int or target["mesh"] <= 0:
            raise ValueError("Positive integer target mesh required")
        a, b = block(job.parts[target["part"]])
        magnet = mag.magnet.Cuboid(position=(a+b)/2000, dimension=(b-a)/1000,
                                   polarization=vector(target["polarization_T"]), meshing=target["mesh"])
        epsilon = number(target["epsilon_m"], positive=True)

        if trace and "mechanism" in scenario["request"]:
            motion = scenario["request"]["mechanism"]
            if len(trace) != motion["steps"]+1 or any(
                    row["time_s"] != i*motion["dt_s"] for i,row in enumerate(trace)):
                raise ValueError("Magnetic drive and transient grid must match")

        def wrench(position, rotation, index):
            excite(index)
            magnet.position = position
            magnet.orientation = Rotation.from_matrix(rotation)
            result = np.zeros(6)
            for loop in loops:
                if loop.current:
                    f, t = mag.getFT(loop, magnet, eps=epsilon)
                    result += np.r_[f,t]
            if not np.isfinite(result).all():
                raise ValueError("Invalid magnetic wrench")
            return result
        job.magnet = (target["part"], wrench)
    job.gate["limits"].append("Superposed ideal circular filaments in free space. Coincident turns. Aligned currents drive quasi-static source fields. Drive shutdown disables the applied wrench only. "
                              "Prescribed polarization. No core, saturation, induction or return feedback.")
    return result


def transmission(job, spec):
    check_keys(spec, "part axis energy_keV compound")
    lib = python_solver(job, "xraylib")
    name = spec["part"]
    mat = material(job, name)
    a, b = block(job.parts[name])
    thickness_cm = (b-a)[["X", "Y", "Z"].index(spec["axis"])]/10
    coeff = lib.CS_Total_CP(spec["compound"], number(spec["energy_keV"], positive=True))
    job.gate["limits"].append("Single normally incident monoenergetic beam through one uniform block. "
                              "Uncollided primary fraction only. No scatter, secondaries, dose or safety decision.")
    job.gate["skipped"]["transmission model"] = "No particle tracking, buildup or source spectrum"
    return dict(mass_attenuation_cm2_g=coeff, thickness_cm=float(thickness_cm),
                primary_fraction=exp(-coeff * mat["density_kg_m3"]/1000 * thickness_cm))
