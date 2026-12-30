"""Model-bound tetrahedral field and thermal studies."""

from pathlib import Path
import json
import os
import subprocess
import sys
from importlib.metadata import version

import numpy as np
from scipy import sparse

from .study import check_keys, number, vector
from .evidence import label


def assemble(job, spec, name):
    from build123d import export_step

    root = Path(__file__).resolve().parents[2]
    pins = (root / "requirements-physics.txt").read_text().splitlines()
    for package in ("netgen-mesher", "ngsolve", "netgen-occt", "ngsolve-openblas"):
        pin = f"{package}=={version(package)}"
        if pin not in pins:
            raise ValueError(f"Unpinned field adapter {pin}")
        entry = dict(name=package, version=version(package), pin=pin)
        if entry not in job.record["solvers"]:
            job.record["solvers"].append(entry)
    directory = Path(job.output) / job.record["run_id"] / name
    directory.mkdir(parents=True)
    number(spec["mesh_mm"], positive=True)
    tolerance = number(spec["volume_tolerance_rel"], positive=True)
    part = job.parts[spec["part"]]
    if len(part.solids()) != 1:
        raise ValueError("Select one solid per field mesh")
    export_step(part, directory / "part.step")
    (directory / "input.json").write_text(json.dumps(spec, allow_nan=False))
    worker = Path(__file__).with_name("volume_worker.py")
    env = dict(
        os.environ,
        LD_LIBRARY_PATH=str(root / "m2-assets/ccx/lib")
        + ":"
        + os.getenv("LD_LIBRARY_PATH", ""),
        OPENBLAS_NUM_THREADS="1",
    )
    job.fingerprint(worker)
    with (directory / "mesh.log").open("w") as log:
        proc = subprocess.run(
            [sys.executable, str(worker)],
            cwd=directory,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    for path in directory.iterdir():
        job.fingerprint(path)
    if proc.returncode:
        raise ValueError(
            f"Field worker failed, see {directory}/mesh.log: "
            + (directory / "mesh.log").read_text()[-300:]
        )
    with np.load(directory / "fields.npz") as data:
        result = dict(data)
    for key in ("mass", "conductance", "surface"):
        result[key] = sparse.load_npz(directory / (key + ".npz"))
    if not all(
        np.isfinite(v.data if sparse.issparse(v) else v).all() for v in result.values()
    ):
        raise ValueError("Nonfinite volume results")
    volume = float(result["mass"].sum())
    error = abs(volume - part.volume * 1e-9) / (part.volume * 1e-9)
    if volume <= 0 or error > tolerance:
        raise ValueError(f"{name} mesh volume error {error:g} above {tolerance:g}")
    result["mesh_error"] = error
    return result


def electromagnetic(job, spec):
    check_keys(
        spec,
        "part source mesh_mm volume_tolerance_rel residual_tolerance order frequency_Hz mu_r epsilon_r conductivity_S_m surface_H_A_m",
        "heat hysteresis max_loss_W max_density_A_m2",
    )
    label(spec["source"])
    for key in (
        "frequency_Hz",
        "mu_r",
        "epsilon_r",
        "conductivity_S_m",
        "residual_tolerance",
    ):
        number(spec[key], positive=True)
    if (
        type(spec["order"]) is not int
        or spec["order"] < 1
        or not any(vector(spec["surface_H_A_m"]))
    ):
        raise ValueError("Supply a positive field order and nonzero excitation")
    job.gate["limits"].append(
        "NGSolve 3D harmonic Maxwell inside a stationary homogeneous solid. Prescribed tangential H on all surfaces. "
        "Peak phasors with positive time convention. Linear isotropic properties. No exterior solution, motion, radiation or source loading. "
        "Linear tetrahedral geometry. Vector readings are cell averages. Check mesh and polynomial order sensitivity."
    )
    data = assemble(job, spec, "maxwell")
    cells = data["cells"]
    xyz = data["xyz"]
    volume = data["volume"]
    watts = data["watts"]
    sigma = spec["conductivity_S_m"]
    if np.any(volume <= 0) or np.any(watts < 0):
        raise ValueError("Invalid Maxwell cell volumes or losses")
    density = np.sqrt(sigma * watts / volume)
    out = dict(
        centers_mm=xyz[cells].mean(axis=1).tolist(),
        volume_m3=volume.tolist(),
        volume_error_rel=data["mesh_error"],
        dofs=int(data["dofs"]),
        residual=float(data["residual"]),
        current_rms_A_m2=density.tolist(),
        eddy_W=watts.tolist(),
        eddy_total_W=float(watts.sum()),
    )
    for name, values in (
        ("E_V_m", data["E"]),
        ("B_T", data["H"] * data["mu"]),
        ("H_A_m", data["H"]),
        ("J_A_m2", sigma * data["E"]),
    ):
        out[name] = dict(real=values.real.tolist(), imag=values.imag.tolist())
    load = data["load"].copy()
    if "hysteresis" in spec:
        from .hysteresis import spatial

        loops = spatial(
            job, spec["hysteresis"], spec["frequency_Hz"], data["H"], volume
        )
        out["hysteresis"] = loops
        magnetic = np.array(loops["loss_W"])
        np.add.at(load, cells.ravel(), np.repeat(magnetic / 4, 4))
        watts = watts + magnetic
    out["total_W"] = float(watts.sum())
    if "heat" in spec:
        out["heat"] = temperature(job, spec, data, load, out["total_W"])
    else:
        job.gate["skipped"]["electromagnetic heat"] = (
            "No conduction and cooling parameters supplied"
        )
    for key, value in (
        ("max_loss_W", out["total_W"]),
        ("max_density_A_m2", float(density.max())),
    ):
        if key in spec and value > number(spec[key], positive=True):
            job.findings.append(
                dict(
                    check="electromagnetic limit",
                    parts=[spec["part"]],
                    message=f"{spec['part']} {key} exceeded at {value:g} above {spec[key]:g}",
                )
            )
    return out


def temperature(job, spec, data, load, total):
    heat = spec["heat"]
    check_keys(
        heat,
        "source conductivity_W_mK film_W_m2K ambient_C power_tolerance_W",
        "max_C touchable",
    )
    label(heat["source"])
    ambient = number(heat["ambient_C"])
    if ambient < -273.15:
        raise ValueError("Invalid ambient temperature")
    conductance = number(heat["conductivity_W_mK"], positive=True) * data["conductance"]
    boundary = number(heat["film_W_m2K"], positive=True) * data["surface"]
    rise = sparse.linalg.spsolve(conductance + boundary, load)
    released = number(float((boundary @ rise).sum()))
    mismatch = abs(total - released)
    temp = rise + ambient
    peak = int(temp.argmax())
    if mismatch > number(heat["power_tolerance_W"], positive=True):
        job.findings.append(
            dict(
                check="field heat balance",
                severity="ERROR",
                parts=[spec["part"]],
                message=f"Thermal power imbalance {mismatch:g} W",
            )
        )
    if type(heat.get("touchable", True)) is not bool:
        raise ValueError("touchable must be boolean")
    if heat.get("touchable", True):
        # A P1 surface reaches its maximum at a boundary vertex.
        surface = np.flatnonzero(data["surface"].diagonal() > 0)
        hottest = int(surface[temp[surface].argmax()])
        limit = job.policy["maxima"]["touch_C"]
        if temp[hottest] > limit:
            job.findings.append(
                dict(
                    check="touch temperature",
                    parts=[spec["part"]],
                    message=f"{spec['part']} surface node {hottest} reached {temp[hottest]:g} °C above {limit:g} °C",
                )
            )
    else:
        job.gate["skipped"]["electromagnetic touch " + spec["part"]] = (
            "Declared inaccessible"
        )
    if "max_C" in heat and temp[peak] > number(heat["max_C"]):
        job.findings.append(
            dict(
                check="field temperature",
                parts=[spec["part"]],
                message=f"{spec['part']} node {peak} reached {temp[peak]:g} °C above {heat['max_C']:g} °C",
            )
        )
    job.gate["limits"].append(
        "Steady conduction with a uniform film on every surface. No temperature dependence, contacts or forced flow. Temperatures at tetrahedral vertices."
    )
    return dict(
        xyz_mm=data["xyz"].tolist(),
        temperature_C=temp.tolist(),
        peak_C=float(temp[peak]),
        released_W=released,
        residual_W=mismatch,
    )
