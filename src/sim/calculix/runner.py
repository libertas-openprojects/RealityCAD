"""Q2 offline toolchain. Each solve owns a fresh directory."""

import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
CONFIG = json.loads(Path(__file__).with_name("toolchain.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(config=CONFIG):
    inventory = ROOT / config["inventory"]
    wrapper = (ROOT / config["wrapper"]).resolve()
    if (
        digest(inventory) != config["inventory_hash"]
        or digest(wrapper) != config["wrapper_hash"]
    ):
        raise ValueError("toolchain inventory or wrapper mismatch")
    pins = {}
    for line in inventory.read_text().splitlines():
        expected, name = line.split()
        if digest(inventory.parent / name) != expected:
            raise ValueError(f"pin mismatch {name}")
        pins[name] = expected
    try:
        import gmsh
    except ModuleNotFoundError as exc:
        if exc.name != "gmsh":
            raise
        raise ModuleNotFoundError(
            "Missing Gmsh in the worker environment. For Desktop, run "
            "./realitycad-desktop --setup and restart the app. See docs/README.md for CLI setup.",
            name="gmsh",
        ) from exc
    libc = os.confstr("CS_GNU_LIBC_VERSION")
    if libc != "glibc " + config["glibc"]:
        raise ValueError(
            f"FINAL requires Debian Bookworm glibc {config['glibc']}, found {libc}"
        )
    if gmsh.__version__ != config["gmsh"]:
        raise ValueError(f"Expected Gmsh {config['gmsh']}, found {gmsh.__version__}")
    stamp = subprocess.run([wrapper, "-v"], capture_output=True, text=True, timeout=10)
    if stamp.stdout.strip() != "This is Version " + config["ccx"]:
        raise ValueError(f"Could not verify CalculiX {config['ccx']} via {wrapper}")
    return dict(
        name="CalculiX",
        version=config["ccx"],
        pin=pins["ccx/bin/CalculiX"],
        libraries={k: v for k, v in pins.items() if k.startswith("ccx/lib/")},
        wheel=next(v for k, v in pins.items() if k.startswith("wheels/")),
        **config,
    )


def solve(directory, deck, config=CONFIG):
    directory.mkdir()
    (directory / "job.inp").write_text(deck)
    threads = str(config["threads"])
    env = dict(os.environ, OPENBLAS_NUM_THREADS=threads, OMP_NUM_THREADS=threads)
    with (directory / "job.log").open("w") as log:
        process = subprocess.run(
            [(ROOT / config["wrapper"]).resolve(), "-i", "job"],
            cwd=directory,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=config["timeout"],
        )
    output = directory / "job.dat"
    log = (directory / "job.log").read_text()
    if (
        process.returncode
        or "Job finished" not in log
        or "*ERROR" in log
        or not output.is_file()
    ):
        raise RuntimeError(
            f"incomplete ccx job, exit {process.returncode}, see {directory}"
        )
    return output
