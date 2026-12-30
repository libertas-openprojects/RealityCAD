"""MuJoCo tetrahedral elasticity and rigid impact on a clamped STEP block."""

from xml.etree import ElementTree as ET
import numpy as np

from .study import block, check_keys, material, number, python_solver, vector
from .networks import grid
from .evidence import label


def values(row):
    return " ".join(map(str, row))


def flex(job, spec):
    check_keys(
        spec,
        "part cells fixed gravity_m_s2 dt_s steps source",
        "striker max_displacement_mm",
    )
    label(spec["source"])
    dt, steps = grid(spec)
    name = spec["part"]
    mat = material(job, name)
    lo, hi = block(job.parts[name])
    cells = spec["cells"]
    if len(cells) != 3 or any(type(n) is not int or n < 1 for n in cells):
        raise ValueError("Provide three positive cell counts")
    face = spec["fixed"]
    if face not in ("X-", "X+", "Y-", "Y+", "Z-", "Z+"):
        raise ValueError("Choose one clamped box face")
    axis = "XYZ".index(face[0])
    begin, end = [0] * 3, list(cells)
    begin[axis] = end[axis] = cells[axis] if face[1] == "+" else 0
    root = ET.Element("mujoco")
    ET.SubElement(
        root, "option", timestep=str(dt), gravity=values(vector(spec["gravity_m_s2"]))
    )
    world = ET.SubElement(root, "worldbody")
    mass = job.record["scenario"]["studies"]["materials"][name]["mass_kg"]
    body = ET.SubElement(
        world,
        "flexcomp",
        type="grid",
        name="block",
        dim="3",
        pos=values((lo + hi) / 2000),
        count=values(np.array(cells) + 1),
        spacing=values((hi - lo) / cells / 1000),
        mass=str(mass),
        radius="0",
    )
    ET.SubElement(
        body, "elasticity", young=str(mat["E_MPa"] * 1e6), poisson=str(mat["nu"])
    )
    ET.SubElement(body, "pin", gridrange=values(begin + end))
    ET.SubElement(body, "contact", selfcollide="none", condim="1", internal="false")
    parts = [name]
    if "striker" in spec:
        impact = spec["striker"]
        check_keys(impact, "part velocity_m_s")
        other = impact["part"]
        if other == name:
            raise ValueError("Select a different striker")
        parts.append(other)
        a, b = block(job.parts[other])
        if np.all(np.minimum(b, hi) > np.maximum(a, lo)):
            raise ValueError("Initially overlapping impact bodies")
        rigid = ET.SubElement(world, "body", name="striker", pos=values((a + b) / 2000))
        ET.SubElement(rigid, "freejoint", name="impact")
        ET.SubElement(
            rigid,
            "geom",
            type="box",
            size=values((b - a) / 2000),
            density=str(material(job, other)["density_kg_m3"]),
            condim="1",
        )
    ignored = sorted(set(job.parts) - set(parts))
    if ignored:
        job.gate["skipped"]["flex surroundings"] = (
            f"Isolated flexible study excludes {ignored}"
        )
    job.gate["limits"].append(
        "MuJoCo tetrahedral grid, clamped face, lumped vertex masses, "
        "frictionless soft contact. No self-contact, damage, stress recovery, exact deformed STEP "
        "collision, mesh or step convergence check. Independent of other motion tracks."
    )
    mj = python_solver(job, "mujoco")
    xml = ET.tostring(root, encoding="unicode")
    model = mj.MjModel.from_xml_string(xml)
    data = mj.MjData(model)
    if "striker" in spec:
        data.joint("impact").qvel[:3] = vector(impact["velocity_m_s"])
    history = []
    elements = model.flex_elem.reshape(-1, 4)

    def determinants(points):
        vertices = points[elements]
        return np.linalg.det(vertices[:, 1:] - vertices[:, :1])

    for step in range(steps + 1):
        mj.mj_forward(model, data)
        xyz = data.flexvert_xpos * 1000
        if any(w.number for w in data.warning) or not np.isfinite(xyz).all():
            raise ValueError("Unstable flexible motion")
        if not step:
            initial = xyz.copy()
            pinned = model.flex_vertbodyid == 0
            extreme = (
                initial[:, axis].max() if face[1] == "+" else initial[:, axis].min()
            )
            if not np.array_equal(
                pinned, initial[:, axis] == extreme
            ) or not np.array_equal(
                [len(np.unique(col)) for col in initial.T], np.array(cells) + 1
            ):
                raise ValueError("Generated grid or clamped nodes disagree with STEP")
            reference = determinants(initial)
        if np.any(determinants(xyz) * reference <= 0):
            raise ValueError(f"Collapsed or inverted flexible element at step {step}")
        u = xyz - initial
        row = dict(
            time_s=step * dt,
            displacement_mm=u.tolist(),
            peak_mm=float(np.linalg.norm(u, axis=1).max()),
        )
        if "striker" in spec:
            forces = []
            for index in range(data.ncon):
                force = np.zeros(6)
                mj.mj_contactForce(model, data, index, force)
                forces.append(float(force[0]))
            row.update(
                striker_center_mm=(data.body("striker").xpos * 1000).tolist(),
                striker_velocity_m_s=data.joint("impact").qvel[:3].tolist(),
                normal_load_N=sum(forces, 0.0),
            )
        history.append(row)
        if step < steps:
            mj.mj_step(model, data)
    peak = max(history, key=lambda r: r["peak_mm"])
    if "max_displacement_mm" in spec and peak["peak_mm"] > number(
        spec["max_displacement_mm"], positive=True
    ):
        job.findings.append(
            dict(
                check="flex displacement",
                parts=parts,
                message=f"{name} reached {peak['peak_mm']:g} mm at {peak['time_s']:g} s above the supplied limit",
            )
        )
    return dict(
        history=history,
        xyz_mm=initial.tolist(),
        elements=elements.tolist(),
        model_xml=xml,
        max_displacement_mm=peak["peak_mm"],
        peak_time_s=peak["time_s"],
    )
