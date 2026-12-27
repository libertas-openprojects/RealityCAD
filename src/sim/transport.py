"""Track photons and electromagnetic secondaries in an isolated STEP block."""
from importlib.metadata import version
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys

from .study import block, check_keys, number


MATERIALS = {"G4_Al": "Al", "G4_Fe": "Fe", "G4_WATER": "H2O", "G4_Cu": "Cu"}


def transport(job, spec):
    from scripts.stage_transport import DATA, ROOT
    check_keys(spec, "part axis nist energy_keV events seed cut_mm")
    if spec["axis"] not in ("X", "Y", "Z") or spec["nist"] not in MATERIALS:
        raise ValueError("Invalid beam axis or unsupported material")
    number(spec["energy_keV"], positive=True)
    number(spec["cut_mm"], positive=True)
    for key in ("seed", "events"):
        if type(spec[key]) is not int or not 1 <= spec[key] < 2**31:
            raise ValueError(f"Expected a positive signed integer for {key}")
    if spec["events"] < 2:
        raise ValueError("Need repeat histories for the standard error")
    a, b = block(job.parts[spec["part"]])
    pin = version("geant4-pybind")
    if pin != "0.1.4":
        raise ValueError("Install requirements-transport.txt")
    env = dict(os.environ, GEANT4_DATA_DIR=str(ROOT),
               LD_LIBRARY_PATH=":".join([str(ROOT/"usr/lib/x86_64-linux-gnu"),
                                         os.environ.get("LD_LIBRARY_PATH", "")]))
    for key, (name, folder, digest) in DATA.items():
        directory = ROOT/folder
        if not (directory/".archive-pin").exists() or (directory/".archive-pin").read_text() != digest:
            raise ValueError("Run scripts/stage_transport.py first")
        env[key] = str(directory)
        job.record["solvers"].append(dict(name=key, version=name, pin=digest))
    job.record["solvers"].append(dict(name="geant4-pybind", version=pin, pin="geant4-pybind=="+pin))
    root = Path(job.output)/job.record["run_id"]/"transport"
    root.mkdir(parents=True)
    env["HOME"] = str(root.resolve())
    job.gate["limits"].append("Geant4 standard EM, isolated NIST block at library density. "
        "Centered monoenergetic beam. Statistical error only. No dose, shielding or safety verdict.")
    job.checkpoint()
    log = root/"geant4.log"
    with log.open("w") as stream:
        worker = Path(__file__).with_name("transport_worker.py").resolve()
        result = subprocess.run([sys.executable, "-X", "faulthandler", "-u", worker, json.dumps(dict(spec, size_mm=(b-a).tolist()))],
            stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, cwd=root, env=env, timeout=300)
    if result.returncode or "G4Exception" in log.read_text(errors="replace"):
        raise RuntimeError(f"Geant4 failed or reported an exception, see {log}")
    score = json.loads((root/"score.json").read_text())
    values = score["deposits_keV"]
    if len(values) != spec["events"] or any(number(v) < 0 for v in values):
        raise ValueError("Invalid Geant4 event tally")
    score.update(mean_keV=statistics.mean(values), standard_error_keV=statistics.stdev(values)/len(values)**.5)
    return score
