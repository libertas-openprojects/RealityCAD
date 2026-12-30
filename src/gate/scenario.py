"""Model-bound studies. Each adapter shares the identified STEP and parent run."""

import json
from math import isfinite

from src.provenance.manifest import read_input
from src.sim.networks import network, transient
from src.sim.campaign import campaign
from src.sim.fmi.routing import exchange as routed_fmi
from src.sim.clock import bind, timeline
from src.sim.exchange import structural_loads
from src.sim.circuit import circuit
from src.sim.optics import beam, diffraction
from src.sim.rarefied import rarefied
from src.sim.flex import flex
from src.sim.fit import fit
from src.sim.rotor import rotor
from src.sim.volume import electromagnetic
from src.sim.fields import magnetic, transmission
from src.sim.evidence import fracture, recipe, fatigue, wear
from src.sim.transport import transport, MATERIALS
from src.sim.flow import cavity
from src.sim.mechanism import mechanism
from src.systems.modes import modes
from src.systems.graph import triggered, trace_findings, inventory


def load(job, path, design, digest):
    doc = read_input(job.record, path)
    if (
        not isinstance(doc, dict)
        or doc.get("version") != 1
        or doc.get("model_sha256") != digest
    ):
        raise ValueError("Expected a version 1 scenario for this exact STEP file")
    json.dumps(doc, allow_nan=False)
    if "moves" in doc:
        doc = dict(version=1, model_sha256=digest, program=doc)
    if "static" in doc and doc["static"] is not True:
        raise ValueError("Static checks cannot be disabled")
    bind(doc)
    unknown = doc.keys() - {"version", "model_sha256", "static", "clock", *ADAPTERS}
    if unknown or not doc.keys() & {"static", "clock", *ADAPTERS}:
        raise ValueError(f"Empty or unsupported study selection {sorted(unknown)}")
    if "program" in doc and "mechanism" in doc:
        raise ValueError("Choose prescribed or dynamic motion")
    if "program" in doc and doc["program"].keys() - {
        "moves",
        "model_sha256",
        "version",
    }:
        raise ValueError("Unexpected motion program fields")
    if "materials" in doc and not doc["materials"]:
        raise ValueError("Empty material assignment")
    if "recipe" in doc:
        for field in ("processes", "substances"):
            if not isinstance(doc["recipe"][field], list):
                raise ValueError(f"Expected recipe {field} list")
            design[field].extend(doc["recipe"][field])
    if "program" in doc and doc["program"].get("model_sha256", digest) != digest:
        raise ValueError("Motion program belongs to another STEP file")
    job.record["scenario"] = dict(request=doc, studies={})
    if "circuit" in doc:
        job.record["assumptions"].append(
            "Supply classification defaults to SELV. HV requires explicit containment."
        )
    if "temperatures_C" in doc.get("part", {}):
        job.record["assumptions"].append(
            "All exterior nodes considered touchable unless explicitly excluded."
        )
    if "dependencies" in doc:
        job.gate["skipped"]["interfaces and systems"] = (
            "No reference interface inventory supplied. Only declared scenario paths considered."
        )
    if "rarefied" in doc:
        design["substances"].append("Ar")
    if "transport" in doc:
        transport_spec = doc["transport"]
        for nist in [
            transport_spec["nist"],
            *transport_spec.get("additional", {}).values(),
        ]:
            design["substances"].append(MATERIALS[nist])
    if "transmission" in doc:
        design["substances"].append(doc["transmission"]["compound"])
    for material in doc.get("materials", {}).values():
        design["substances"].append(material["name"])
    return doc


def properties(job, materials):
    result, intervals = {}, {}
    for part, mat in materials.items():
        if (
            part not in job.parts
            or not isinstance(mat.get("source"), str)
            or not mat["source"].strip()
        ):
            raise ValueError(f"{part} requires an existing part and material source")
        allowed = {
            "name",
            "source",
            "density_kg_m3",
            "E_MPa",
            "nu",
            "conductivity_W_mK",
            "expansion_per_K",
            "allowable_MPa",
            "mass_inputs",
        }
        if mat.keys() - allowed:
            raise ValueError(f"Unsupported material fields on {part}")
        for key in mat.keys() - {"name", "source", "mass_inputs"}:
            n = mat[key]
            if (
                type(n) not in (int, float)
                or not isfinite(n)
                or not (
                    -1 < n < 0.5 if key == "nu" else key == "expansion_per_K" or n > 0
                )
            ):
                raise ValueError(f"Invalid {key} on {part}")
        volume = job.parts[part].volume
        density = mat["density_kg_m3"]
        mass = volume * density * 1e-9
        result[part] = dict(name=mat["name"], mass_kg=mass)
        if "mass_inputs" in mat:
            from src.sim.study import check_keys, number
            from src.sim.evidence import label

            bounds = mat["mass_inputs"]
            check_keys(bounds, "volume_mm3 density_kg_m3 source")
            for key, nominal in (("volume_mm3", volume), ("density_kg_m3", density)):
                lo, hi = bounds[key]
                if (
                    not number(lo, positive=True)
                    <= nominal
                    <= number(hi, positive=True)
                ):
                    raise ValueError(f"{part} nominal {key} outside supplied bounds")
            limits = [
                number(v * d * 1e-9, positive=True)
                for v, d in zip(
                    bounds["volume_mm3"], bounds["density_kg_m3"], strict=True
                )
            ]
            result[part]["mass_range_kg"] = limits
            intervals[part] = dict(
                lower=limits[0],
                upper=limits[1],
                units="kg",
                method="Product of positive volume and uniform density bounds",
                source=label(bounds["source"]),
                confidence="Conditional on supplied bounds. No probability coverage.",
            )
    job.record["results"]["uncertainty"]["materials"] = dict(
        status="Unverified user inputs",
        intervals=intervals,
        missing=sorted(result.keys() - intervals.keys()),
    )
    job.gate["limits"].append(
        "Mass uses nominal STEP volume and user-supplied uniform density."
    )
    return result


def trajectories(job, samples):
    from src.sim.motion import scan

    # The scanner owns its verdict and counters, never overwrite static findings.
    previous, counts = job.gate.copy(), job.counts
    job.counts = {}
    try:
        scan(
            job.parts,
            samples,
            job,
            getattr(job, "on_frame", None) or (lambda f: None),
            lambda: False,
        )
        return dict(verdict=job.gate["verdict"], counts=job.counts)
    finally:
        job.gate.update(previous)
        job.counts = counts


def prescribed(job, program):
    from src.sim.program import Program

    source = Program.decode(program)
    if not source.tracks.keys() <= job.parts.keys() or len(job.parts) < 2:
        raise ValueError("Motion requires matching parts in a multi-part STEP file")
    job.gate["limits"].append(
        "Rigid prescribed motion. Only sampled poses have exact Boolean checks. "
        "Unresolved swept intervals require review."
    )
    job.gate["skipped"]["impact response"] = "Prescribed path, no contact dynamics"
    from src.sim.sweep import samples

    return trajectories(job, samples(job, job.parts, source))


ADAPTERS = {
    "fmi": routed_fmi,
    "interfaces": inventory,
    "materials": properties,
    "program": prescribed,
    "circuit": circuit,
    "transient": transient,
    "magnetic": magnetic,
    "electromagnetic": electromagnetic,
    "mechanism": mechanism,
    "flex": flex,
    "rarefied": rarefied,
    "rotor": rotor,
    "beam": beam,
    "diffraction": diffraction,
    "transmission": transmission,
    "flow": cavity,
    "fracture": fracture,
    "recipe": recipe,
    "transport": transport,
    "heat": lambda job, spec: network(job, spec, True),
    "vacuum": lambda job, spec: network(job, spec, False),
    "fit": fit,
    "part": structural_loads,
    "fatigue": fatigue,
    "wear": wear,
    "modes": modes,
    "dependencies": triggered,
    "campaign": campaign,
}


def execute(job):
    study = job.record["scenario"]
    request = study["request"]
    for name, run in ADAPTERS.items():
        if name not in request:
            continue
        with job.stage("scenario/" + name):
            try:
                job.checkpoint()
                if name == "interfaces":
                    job.interfaces = {}
                result = run(job, request[name])
                json.dumps(result, allow_nan=False)
                study["studies"][name] = result
                if name == "mechanism" and request[name].get("refine"):
                    from src.sim.exchange import refine

                    with job.stage("time-step refinement"):
                        refine(job, result)
                if name == "program":
                    if result["verdict"] == "REVIEW_REQUIRED":
                        job.findings.append(
                            dict(
                                check=name,
                                severity="REVIEW_REQUIRED",
                                message="Clear samples cannot exclude overlap between poses",
                            )
                        )
                elif name == "materials":
                    missing = job.record["results"]["uncertainty"]["materials"][
                        "missing"
                    ]
                    message = (
                        "Missing mass bounds for " + ", ".join(missing)
                        if missing
                        else "Verify supplied volume and density bounds before relying on the mass range."
                    )
                    job.findings.append(
                        dict(check=name, severity="REVIEW_REQUIRED", message=message)
                    )
                else:
                    job.record["results"]["uncertainty"][name] = {
                        "status": "Unrated exploratory output. No calibrated error bound."
                    }
                    if name == "mechanism" and "samples" in study.get("refinement", {}):
                        job.record["results"]["uncertainty"][name].update(
                            method="Observed current and position spread at aligned time steps",
                            evidence="scenario.refinement.samples",
                        )
                    job.findings.append(
                        dict(
                            check=name,
                            severity="REVIEW_REQUIRED",
                            message=f"{name} exploratory only. Independent validation and uncertainty review required.",
                        )
                    )
            except Exception as exc:
                job.gate["skipped"][name + " remainder"] = (
                    str(exc) or type(exc).__name__
                )
                job.findings.append(
                    dict(
                        check=name,
                        severity="ERROR",
                        error=True,
                        message=f"{name} incomplete ({exc})",
                    )
                )
    timeline(job)
    if "systems" in job.record:
        with job.stage("reference failure paths"):
            systems = job.record["systems"]
            systems["observations"] = trace_findings(job, systems["paths"])
    job.gate["skipped"]["unrequested physics"] = (
        "Only explicit scenario studies and listed gate checks ran"
    )
