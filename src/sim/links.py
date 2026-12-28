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
    broken: bool = False


def install(job, specs, root, bodies, world, centers):
    links = []
    for i, spec in enumerate(specs):
        check_keys(spec, "parts rest_mm stiffness_N_m source", "offsets_mm break_N")
        label(spec["source"])
        parts = spec["parts"]
        if (not isinstance(parts,list) or len(parts)!=2 or len(set(parts))!=2
                or not set(parts)<=centers.keys() or not set(parts)&bodies.keys()):
            raise ValueError("A link needs two distinct parts including a moving body")
        offsets = spec.get("offsets_mm", [[0,0,0],[0,0,0]])
        rest = number(spec["rest_mm"],positive=True)/1000
        stiffness = number(spec["stiffness_N_m"],positive=True)
        strength = number(spec["break_N"],positive=True) if "break_N" in spec else None
        name = f"link{i}"
        # MuJoCo's two spring lengths define the zero-force interval.
        tendon = ET.SubElement(ET.SubElement(root,"tendon"),"spatial", name=name,
                               springlength=f"0 {rest}", stiffness=str(stiffness))
        anchors = []
        for j,(part,offset) in enumerate(zip(parts, offsets, strict=True)):
            delta = np.array(vector(offset))/1000
            anchors.append(centers[part]+delta)
            pos = delta if part in bodies else anchors[-1]
            site = f"{name}_{j}"
            ET.SubElement(bodies.get(part,world),"site",name=site,pos=" ".join(map(str,pos)))
            ET.SubElement(tendon,"site",site=site)
        if np.array_equal(*anchors):
            raise ValueError("Coincident initial link anchors")
        links.append(Link(name,parts,rest,strength))
    if links:
        job.gate["limits"].append("MuJoCo straight tension-only springs, body-local offsets from primitive centers. "
            "No link mass, bending or collision. Breakage removes stiffness at the first sampled threshold "
            "crossing. No substep failure timing, recoil energy recovery or solid crack propagation.")
    return links


def sample_links(job, links, model, data, events, step, time):
    readings = {}
    for link in links:
        index = model.tendon(link.name).id
        length = float(data.ten_length[index])
        if not np.isfinite(length):
            raise ValueError("Invalid link length")
        tension = float(model.tendon_stiffness[index])*max(0.,length-link.rest)
        if not link.broken and link.strength is not None and tension >= link.strength:
            link.broken = True
            model.tendon_stiffness[index] = 0
            cause = f"{link.name} reached {tension:g} N (break limit {link.strength:g} N)"
            events.append(dict(step=step,time_s=time,cause=cause,effect="link released",affected=link.parts))
            job.findings.append(dict(check="link break",parts=link.parts,
                                     message=f"{cause} at {time:g} s between {link.parts[0]} and {link.parts[1]}"))
        readings[link.name] = dict(length_mm=length*1000, trial_N=tension,
                                   tension_N=0. if link.broken else tension, broken=link.broken)
    return readings
