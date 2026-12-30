"""Strict, typed inputs for exploratory adapters. Never accept executable solver decks."""

from math import isfinite


def check_keys(data, required, optional=""):
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    missing = set(required.split()) - data.keys()
    extra = data.keys() - set((required + " " + optional).split())
    if missing or extra:
        raise ValueError(f"Missing {sorted(missing)}, unsupported {sorted(extra)}")


def number(value, *, positive=False):
    if (
        type(value) not in (int, float)
        or not isfinite(value)
        or (positive and value <= 0)
    ):
        raise ValueError(
            "Expected a finite " + ("positive " if positive else "") + "number"
        )
    return value


def material(job, part):
    scenario = job.record["scenario"]
    if part not in scenario["studies"].get("materials", {}):
        raise ValueError(f"Assign a valid sourced material to {part}")
    return scenario["request"]["materials"][part]


def vector(data):
    if not isinstance(data, list) or len(data) != 3:
        raise ValueError("Expected three components")
    return [number(x) for x in data]


def python_solver(job, name, module=None):
    from pathlib import Path
    from importlib.metadata import version
    import importlib
    import os

    root = Path(__file__).resolve().parents[2]
    pins = (root / "requirements-physics.txt").read_text().splitlines()
    pin = f"{name}=={version(name)}"
    if pin not in pins:
        raise ValueError(f"Incorrect {name} version. Install requirements-physics.txt")
    job.record["solvers"].append(dict(name=name, version=version(name), pin=pin))
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".venv/tmp/mpl"))
    return importlib.import_module(module or name.replace("-", "_"))


def native(job, directory, name, args=()):
    import os
    from pathlib import Path
    import subprocess
    from src.sim.calculix.runner import digest

    pins = {
        "dsmcFoam": (
            "1912.200626",
            "75023e6a0d3fa73cac5e761201298e9a11a9eb398dfc38473c408f04c0bc8cbc",
        ),
        "dsmcInitialise": (
            "1912.200626",
            "b9bed42da3e188e059e0f11b3594eb83ac0d0a2601e85b47abe95f846b9d3101",
        ),
        "pisoFoam": (
            "1912.200626",
            "34a2940ca3a295eb0fd563ee7f7e56de63354f312ab195010ff11f6b25e6f821",
        ),
        "postProcess": (
            "1912",
            "d216ca807c24dd1e01789e05038e6d8a022e93d457a0eccca206bc3d420be9a9",
        ),
        "checkMesh": (
            "1912",
            "f3d0e1b316c665170981d18bca99d8517dec1e6a3920f126a51957c836ec0b6b",
        ),
        "gmshToFoam": (
            "1912",
            "628d08434635e9575e74c2e0d2ab5d08cea9e5a1182e8fdaf96fcf246c8eb74a",
        ),
        "ngspice": (
            "39.3",
            "9a3a7c79eb4b839f2ca69aa5c1d2c7499b584dc671c69213eb15203aab979bc8",
        ),
        "blockMesh": (
            "1912.200626",
            "1ee588717e2f471f169f1842fc4cb98299c989f73156cc2c323312e83c5cded8",
        ),
        "icoFoam": (
            "1912.200626",
            "28f88d3a5c871274fdc4514147f2c9447f7d6869153c93662f9a2efc24df4396",
        ),
    }
    version, pin = pins[name]
    root = Path(__file__).resolve().parents[2] / ".venv/physics/usr"
    exe = root / "bin" / name
    if not exe.exists() or digest(exe) != pin:
        raise ValueError(f"Missing or mismatched {name}. Run scripts/stage_physics.py")
    entry = dict(name=name, version=version, pin=pin)
    if entry not in job.record["solvers"]:
        job.record["solvers"].append(entry)
    env = dict(
        os.environ,
        HOME=str(directory.resolve()),
        WM_PROJECT_DIR=str(root / "share/openfoam"),
        FOAM_ETC=str(root / "share/openfoam/etc"),
        LD_LIBRARY_PATH=":".join(
            [
                str(root / "lib"),
                str(root / "lib/x86_64-linux-gnu"),
                os.environ.get("LD_LIBRARY_PATH", ""),
            ]
        ),
    )
    log = directory / (name + ".log")
    job.checkpoint()
    with log.open("w") as stream:
        result = subprocess.run(
            [exe, *args],
            stdout=stream,
            stderr=subprocess.STDOUT,
            cwd=directory,
            env=env,
            timeout=300,
        )
    if result.returncode:
        raise RuntimeError(f"{name} failed, see {log}")
    return log.read_text()


def block(part):
    """Only a six-plane axis-aligned STEP box qualifies as a box primitive."""
    from build123d import GeomType
    import numpy as np

    faces = part.faces()
    axes = set()
    for face in faces:
        if face.geom_type != GeomType.PLANE or len(face.edges()) != 4:
            raise ValueError("Expected a rectangular solid")
        axes.add(tuple(face.normal_at()))
    expected = {tuple(row) for row in np.vstack((np.eye(3), -np.eye(3)))}
    if axes != expected or len(faces) != 6 or len(part.solids()) != 1:
        raise ValueError("Expected one axis-aligned rectangular solid")
    points = np.array([list(v.center()) for v in part.vertices()])
    return points.min(axis=0), points.max(axis=0)
