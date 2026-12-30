"""Straight, massless tension links between body-fixed MuJoCo sites."""

from dataclasses import dataclass
import xml.etree.ElementTree as ET
import numpy as np
from .study import check_keys, number, vector
from .evidence import label


@dataclass
class Link:
    name: str
    parts: list
    rest: float
    strength: float | None
    release_step: int | None = None
    broken: bool = False


def install(job, specs, root, bodies, world, centers):
    links = []
    for i, spec in enumerate(specs):
        check_keys(
            spec,
            "parts rest_mm stiffness_N_m source",
            "offsets_mm break_N release_step",
        )
        label(spec["source"])
        parts = spec["parts"]
        if (
            not isinstance(parts, list)
            or len(parts) != 2
            or len(set(parts)) != 2
            or not set(parts) <= centers.keys()
            or not set(parts) & bodies.keys()
        ):
            raise ValueError("A link needs two distinct parts including a moving body")
        offsets = spec.get("offsets_mm", [[0, 0, 0], [0, 0, 0]])
        rest = number(spec["rest_mm"], positive=True) / 1000
        stiffness = number(spec["stiffness_N_m"], positive=True)
        strength = number(spec["break_N"], positive=True) if "break_N" in spec else None
        name = f"link{i}"
        # MuJoCo's two spring lengths define the zero-force interval.
        tendon = ET.SubElement(
            ET.SubElement(root, "tendon"),
            "spatial",
            name=name,
            springlength=f"0 {rest}",
            stiffness=str(stiffness),
        )
        anchors = []
        for j, (part, offset) in enumerate(zip(parts, offsets, strict=True)):
            delta = np.array(vector(offset)) / 1000
            anchors.append(centers[part] + delta)
            pos = delta if part in bodies else anchors[-1]
            site = f"{name}_{j}"
            ET.SubElement(
                bodies.get(part, world), "site", name=site, pos=" ".join(map(str, pos))
            )
            ET.SubElement(tendon, "site", site=site)
        if np.array_equal(*anchors):
            raise ValueError("Coincident initial link anchors")
        links.append(Link(name, parts, rest, strength, spec.get("release_step")))
    if links:
        job.gate["limits"].append(
            "MuJoCo straight tension-only springs, body-local offsets from primitive centers. "
            "No link mass, bending or collision. Breakage removes stiffness at the first sampled threshold "
            "crossing. No substep failure timing, recoil energy recovery or solid crack propagation."
        )
    return links


def sample_links(job, links, model, data, events, step, time):
    readings = {}
    for link in links:
        index = model.tendon(link.name).id
        length = float(data.ten_length[index])
        if not np.isfinite(length):
            raise ValueError("Invalid link length")
        tension = float(model.tendon_stiffness[index]) * max(0.0, length - link.rest)
        injected = step == link.release_step
        if not link.broken and (
            injected or (link.strength is not None and tension >= link.strength)
        ):
            link.broken = True
            model.tendon_stiffness[index] = 0
            cause = (
                f"Injected release of {link.name}"
                if injected
                else f"{link.name} reached {tension:g} N (break limit {link.strength:g} N)"
            )
            events.append(
                dict(
                    step=step,
                    time_s=time,
                    cause=cause,
                    effect="link released",
                    affected=link.parts,
                )
            )
            job.findings.append(
                dict(
                    check="link break",
                    parts=link.parts,
                    message=f"{cause} at {time:g} s between {link.parts[0]} and {link.parts[1]}",
                )
            )
        readings[link.name] = dict(
            length_mm=length * 1000,
            trial_N=tension,
            tension_N=0.0 if link.broken else tension,
            broken=link.broken,
        )
    return readings


def install_bonds(job, specs, root, bodies):
    """Retain the initial relative pose until a supplied resultant load is reached."""
    bonds = {}
    seen = set()
    for i, spec in enumerate(specs):
        check_keys(spec, "parts break_N source", "release_step")
        label(spec["source"])
        parts = spec["parts"]
        if (
            not isinstance(parts, list)
            or len(parts) != 2
            or len(set(parts)) != 2
            or not set(parts) <= job.parts.keys()
            or not set(parts) & bodies.keys()
            or frozenset(parts) in seen
        ):
            raise ValueError(
                "A bond needs a unique pair of distinct parts including a moving body"
            )
        seen.add(frozenset(parts))
        a, b = parts if parts[0] in bodies else reversed(parts)
        name = f"bond{i}"
        attrs = dict(name=name, body1=a)
        if b in bodies:
            attrs["body2"] = b
        ET.SubElement(ET.SubElement(root, "equality"), "weld", **attrs)
        bonds[name] = (
            parts,
            number(spec["break_N"], positive=True),
            spec.get("release_step"),
        )
    if bonds:
        job.gate["limits"].append(
            "MuJoCo soft pose constraints between pre-separated bodies. "
            "User-defined resultant force threshold, including compression. No moment criterion, "
            "fracture energy, crack path prediction or inferred bond area. Check time step and constraint compliance."
        )
    return bonds


def sample_bonds(job, mj, model, data, bonds, events, step, time):
    """Release overloaded welds together, then recheck load redistribution."""
    readings = {}
    while True:
        released = False
        for name, (parts, threshold, release_step) in bonds.items():
            idx = model.equality(name).id
            if not data.eq_active[idx]:
                readings.setdefault(
                    name, dict(broken=True, trial_N=0.0, reaction_N=0.0)
                )
                continue
            rows = (data.efc_type == mj.mjtConstraint.mjCNSTR_EQUALITY) & (
                data.efc_id == idx
            )
            wrench = data.efc_force[rows]
            if len(wrench) != 6 or not np.isfinite(wrench).all():
                raise ValueError("Missing or invalid weld reactions")
            force = float(np.linalg.norm(wrench[:3]))
            broken = force >= threshold or step == release_step
            readings[name] = dict(
                broken=broken, trial_N=force, reaction_N=0.0 if broken else force
            )
            if broken:
                data.eq_active[idx] = False
                released = True
                cause = (
                    f"Injected release of {name}"
                    if step == release_step
                    else f"{name} reached {force:g} N (break limit {threshold:g} N)"
                )
                events.append(
                    dict(
                        step=step,
                        time_s=time,
                        cause=cause,
                        effect="bond released",
                        affected=parts,
                    )
                )
                job.findings.append(
                    dict(
                        check="bond break",
                        parts=parts,
                        message=f"{cause} at {time:g} s between {parts[0]} and {parts[1]}",
                    )
                )
        if not released:
            return readings
        mj.mj_forward(model, data)
