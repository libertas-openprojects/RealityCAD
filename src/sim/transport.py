"""Track photons and electromagnetic secondaries in an isolated STEP block."""

from importlib.metadata import version
import json
import os
from pathlib import Path
import statistics
from math import fsum
from .evidence import label
import subprocess
import sys

from .study import block, check_keys, number


MATERIALS = {"G4_Al": "Al", "G4_Fe": "Fe", "G4_WATER": "H2O", "G4_Cu": "Cu"}


def transport(job, spec):
    from scripts.stage_transport import DATA, ROOT

    check_keys(
        spec, "part axis nist events seed cut_mm", "additional energy_keV spectrum"
    )
    if spec["axis"] not in ("X", "Y", "Z") or spec["nist"] not in MATERIALS:
        raise ValueError("Invalid beam axis or unsupported material")
    if ("energy_keV" in spec) == ("spectrum" in spec):
        raise ValueError("Choose energy_keV or a discrete spectrum")
    if "spectrum" in spec:
        spectrum = spec["spectrum"]
        check_keys(spectrum, "source lines")
        label(spectrum["source"])
        lines = spectrum["lines"]
        if not isinstance(lines, list) or not lines:
            raise ValueError(
                "Expected a nonempty list of [energy_keV, relative photon count]"
            )
        energies = [number(e, positive=True) for e, w in lines]
        weights = [number(w, positive=True) for e, w in lines]
        if len(set(energies)) != len(lines) or not fsum(weights):
            raise ValueError(
                "Expected distinct spectrum energies and finite total weight"
            )
        beam = "Centered discrete photon spectrum, independently sampled by relative photon count."
    else:
        number(spec["energy_keV"], positive=True)
        beam = "Centered monoenergetic beam."
    number(spec["cut_mm"], positive=True)
    for key in ("seed", "events"):
        if type(spec[key]) is not int or not 1 <= spec[key] < 2**31:
            raise ValueError(f"Expected a positive signed integer for {key}")
    if spec["events"] < 2:
        raise ValueError("Need repeat histories for the standard error")
    from src.cad.interference import common
    import numpy as np

    materials = spec.get("additional", {})
    if spec["part"] in materials:
        raise ValueError("Duplicate primary block")
    boxes = []
    for name, material in {spec["part"]: spec["nist"], **materials}.items():
        solid = job.parts[name]
        if any(common(solid, job.parts[item["part"]]) for item in boxes):
            raise ValueError("Geant4 requires disjoint volume interiors")
        a, b = block(solid)
        boxes.append(
            dict(
                part=name,
                material=material,
                center=((a + b) / 2).tolist(),
                size=(b - a).tolist(),
            )
        )
    center = np.array(boxes[0]["center"])
    extent = max(
        float(
            np.max(abs(np.array(item["center"]) - center) + np.array(item["size"]) / 2)
        )
        for item in boxes
    )
    job.gate["skipped"]["unassigned radiation geometry"] = "Excluded parts: " + str(
        sorted(job.parts.keys() - {b["part"] for b in boxes})
    )
    pin = version("geant4-pybind")
    if pin != "0.1.4":
        raise ValueError("Install requirements-transport.txt")
    env = dict(
        os.environ,
        GEANT4_DATA_DIR=str(ROOT),
        LD_LIBRARY_PATH=":".join(
            [
                str(ROOT / "usr/lib/x86_64-linux-gnu"),
                os.environ.get("LD_LIBRARY_PATH", ""),
            ]
        ),
    )
    for key, (name, folder, digest) in DATA.items():
        directory = ROOT / folder
        if (
            not (directory / ".archive-pin").exists()
            or (directory / ".archive-pin").read_text() != digest
        ):
            raise ValueError("Run scripts/stage_transport.py first")
        env[key] = str(directory)
        job.record["solvers"].append(dict(name=key, version=name, pin=digest))
    job.record["solvers"].append(
        dict(name="geant4-pybind", version=pin, pin="geant4-pybind==" + pin)
    )
    root = Path(job.output) / job.record["run_id"] / "transport"
    root.mkdir(parents=True)
    env["HOME"] = str(root.resolve())
    job.gate["limits"].append(
        "Geant4 standard EM, Selected NIST blocks at library densities. Escapes scored on the world boundary. "
        f"{beam} Statistical error only. No dose, shielding or safety verdict."
    )
    job.checkpoint()
    log = root / "geant4.log"
    request = root / "beam.json"
    request.write_text(
        json.dumps(dict(spec, boxes=boxes, extent=extent), allow_nan=False)
    )
    job.fingerprint(request)
    with log.open("w") as stream:
        worker = Path(__file__).with_name("transport_worker.py").resolve()
        result = subprocess.run(
            [sys.executable, "-X", "faulthandler", "-u", worker, request.name],
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            cwd=root,
            env=env,
            timeout=300,
        )
    if result.returncode or "G4Exception" in log.read_text(errors="replace"):
        raise RuntimeError(f"Geant4 failed or reported an exception, see {log}")
    score = json.loads((root / "score.json").read_text())
    values = score["deposits_keV"]
    if len(values) != spec["events"] or any(number(v) < 0 for v in values):
        raise ValueError("Invalid Geant4 event tally")
    incident = score["incident_keV"]
    allowed = set(energies) if "spectrum" in spec else {spec["energy_keV"]}
    if len(incident) != spec["events"] or not set(incident) <= allowed:
        raise ValueError("Invalid source history")
    if set(score["by_part_keV"]) != {b["part"] for b in boxes}:
        raise ValueError("Incomplete block tally")
    score.update(world_center_mm=center.tolist(), world_half_mm=2 * extent)
    score.update(
        mean_keV=statistics.mean(values),
        standard_error_keV=statistics.stdev(values) / len(values) ** 0.5,
    )
    return score
