"""Magpylib loop fields and Xraylib uncollided primary attenuation."""
from math import exp
import numpy as np
from scipy.spatial.transform import Rotation

from .study import block, vector, check_keys, material, number, python_solver


def magnetic(job, spec):
    check_keys(spec, "center_mm diameter_mm probes_mm", "current_A target")
    mag = python_solver(job, "magpylib")
    points = np.array([vector(p) for p in spec["probes_mm"]])/1000
    if not len(points):
        raise ValueError("Supply at least one field probe")
    current = (number(spec["current_A"]) if "current_A" in spec else
               job.record["scenario"]["studies"]["circuit"]["current_A"])
    loop = mag.current.Circle(position=np.array(vector(spec["center_mm"]))/1000,
                              diameter=number(spec["diameter_mm"], positive=True)/1000, current=current)
    target = spec.get("target")
    if target is not None:
        check_keys(target, "part polarization_T mesh epsilon_m")
        if type(target["mesh"]) is not int or target["mesh"] <= 0:
            raise ValueError("Positive integer target mesh required")
        a, b = block(job.parts[target["part"]])
        magnet = mag.magnet.Cuboid(position=(a+b)/2000, dimension=(b-a)/1000,
                                   polarization=vector(target["polarization_T"]), meshing=target["mesh"])
        epsilon = number(target["epsilon_m"], positive=True)

        def wrench(position, rotation):
            magnet.position = position
            magnet.orientation = Rotation.from_matrix(rotation)
            f, t = mag.getFT(loop, magnet, eps=epsilon)
            result = np.r_[f, t]
            if not np.isfinite(result).all():
                raise ValueError("Invalid magnetic wrench")
            return result
        job.magnet = (target["part"], wrench)
    job.gate["limits"].append("Static ideal circular filament parallel to XY in free space. "
                              "Prescribed polarization. No core, saturation, induction or return feedback.")
    return dict(B_T=np.asarray(loop.getB(points)).reshape(-1, 3).tolist(), current_A=current)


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
    job.gate["skipped"]["radiation transport"] = "No particle tracking, buildup or source spectrum"
    return dict(mass_attenuation_cm2_g=coeff, thickness_cm=float(thickness_cm),
                primary_fraction=exp(-coeff * mat["density_kg_m3"]/1000 * thickness_cm))
