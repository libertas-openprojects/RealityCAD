"""ROSS flexible rotor and linearized hydrodynamic journal bearings."""

import numpy as np
from build123d import GeomType
from .study import check_keys, material, number, python_solver
from .evidence import label


def rotor(job, spec):
    check_keys(
        spec, "part source segments speed_rad_s journal unbalance", "disks max_orbit_um"
    )
    label(spec["source"])
    part = spec["part"]
    mat = material(job, part)
    body = job.parts[part]
    caps = [f for f in body.faces() if f.geom_type == GeomType.PLANE]
    barrels = [f for f in body.faces() if f.geom_type == GeomType.CYLINDER]
    if (
        len(body.solids()) != 1
        or len(body.faces()) != 3
        or len(caps) != 2
        or len(barrels) != 1
        or any(abs(f.normal_at().Z) != 1 for f in caps)
        or abs(barrels[0].axis_of_rotation.direction.Z) != 1
    ):
        raise ValueError("Select one solid cylindrical shaft aligned to Z")
    radius = barrels[0].radius / 1000
    ends = sorted(f.center().Z for f in caps)
    length = (ends[1] - ends[0]) / 1000
    n = spec["segments"]
    if type(n) is not int or n < 2:
        raise ValueError("Use at least two shaft segments")
    speed = number(spec["speed_rad_s"], positive=True)
    journal = spec["journal"]
    check_keys(
        journal,
        "length_mm clearance_um viscosity_Pa_s density_kg_m3 eccentricity_um angle_rad nz ntheta",
        "minimum_film_um",
    )
    nz, nt = journal["nz"], journal["ntheta"]
    if any(type(x) is not int or x < 4 for x in (nz, nt)) or nt % 2:
        raise ValueError("Use at least four nodes per direction and even ntheta")
    c = number(journal["clearance_um"], positive=True)
    e = number(journal["eccentricity_um"], positive=True)
    if e >= c:
        raise ValueError("Journal eccentricity must be below radial clearance")

    def station(item):
        k = item["station"]
        if type(k) is not int or not 0 <= k <= n:
            raise ValueError("Station outside shaft")
        return k

    ross = python_solver(job, "ross-rotordynamics", "ross")
    from ross.fluid_flow.fluid_flow import FluidFlow
    from ross.fluid_flow.fluid_flow_coefficients import (
        calculate_stiffness_and_damping_coefficients,
    )

    film = FluidFlow(
        nz,
        nt,
        number(journal["length_mm"], positive=True) / 1000,
        speed,
        0,
        0,
        radius,
        radius + c * 1e-6,
        number(journal["viscosity_Pa_s"], positive=True),
        number(journal["density_kg_m3"], positive=True),
        eccentricity=e * 1e-6,
        attitude_angle=number(journal["angle_rad"]),
    )
    pressure = film.p_mat_numerical.copy()
    k, d = calculate_stiffness_and_damping_coefficients(film)
    if not all(np.isfinite(v).all() for v in (pressure, k, d)):
        raise ValueError("Nonfinite journal result")
    bearings = [
        ross.BearingElement(
            i,
            kxx=k[0],
            kxy=k[1],
            kyx=k[2],
            kyy=k[3],
            cxx=d[0],
            cxy=d[1],
            cyx=d[2],
            cyy=d[3],
        )
        for i in (0, n)
    ]
    alloy = ross.Material(
        name="shaft", rho=mat["density_kg_m3"], E=mat["E_MPa"] * 1e6, Poisson=mat["nu"]
    )
    shaft = [
        ross.ShaftElement(length / n, 0, 2 * radius, material=alloy) for _ in range(n)
    ]
    disks = []
    for disk in spec.get("disks", []):
        check_keys(disk, "station mass_kg Id_kg_m2 Ip_kg_m2")
        disks.append(
            ross.DiskElement(
                station(disk),
                *(
                    number(disk[key], positive=True)
                    for key in ("mass_kg", "Id_kg_m2", "Ip_kg_m2")
                ),
            )
        )
    model = ross.Rotor(shaft, disk_elements=disks, bearing_elements=bearings)
    drive = spec["unbalance"]
    check_keys(drive, "station kg_m phase_rad")
    response = model.run_unbalance_response(
        station(drive),
        number(drive["kg_m"], positive=True),
        number(drive["phase_rad"]),
        frequency=np.array([float(speed)]),
    )
    xy = response.forced_resp[:, 0].reshape(n + 1, 4)[:, :2] * 1e6
    # The orbit is the image of the unit circle under [Re(u), -Im(u)].
    orbits = np.linalg.svd(np.stack((xy.real, -xy.imag), axis=-1), compute_uv=False)[
        :, 0
    ]
    peak = float(orbits.max())
    margin = c - e - float(max(orbits[0], orbits[-1]))
    if "max_orbit_um" in spec and peak > number(spec["max_orbit_um"], positive=True):
        job.findings.append(
            dict(
                check="rotor orbit",
                parts=[part],
                message=f"{part} orbit reaches {peak:g} µm",
            )
        )
    minimum = number(journal.get("minimum_film_um", 0))
    if minimum < 0:
        raise ValueError("Nonnegative film requirement needed")
    if margin <= minimum:
        job.findings.append(
            dict(
                check="journal film",
                parts=[part],
                message=f"{part} lower film bound {margin:g} µm at or below {minimum:g} µm. Check clearance.",
            )
        )
    job.gate["limits"].append(
        "ROSS synchronous linear shaft response with rigid disks. Identical journal "
        "coefficients at supplied eccentricity and attitude, zero end pressure. Lower film bound subtracts "
        "largest bearing orbit from static minimum. No equilibrium fit, transient rub, stability or thermal model."
    )
    return dict(
        peak_orbit_um=peak,
        orbit_um=orbits.tolist(),
        station_z_mm=np.linspace(*ends, n + 1).tolist(),
        xy_real_um=xy.real.tolist(),
        xy_imag_um=xy.imag.tolist(),
        pressure_Pa=pressure.tolist(),
        minimum_film_bound_um=margin,
        stiffness_N_m=np.asarray(k).tolist(),
        damping_Ns_m=np.asarray(d).tolist(),
    )
