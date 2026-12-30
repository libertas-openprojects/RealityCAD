"""Run CalculiX studies on Bookworm when the desktop libc differs.

The image provides userspace. The actual solver, configuration, CAD and fixtures
come from this checkout and still go through the normal toolchain verification.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RECIPE = Path(__file__).with_name("Bookworm.Dockerfile")
CONFIG = json.loads((ROOT / "src/sim/calculix/toolchain.json").read_text())
SETUP = "Run ./realitycad-desktop --setup-final with local Podman or Docker."


def needs_worker():
    return os.confstr("CS_GNU_LIBC_VERSION") != "glibc " + CONFIG["glibc"]


def engine():
    for name in ("podman", "docker"):
        if shutil.which(name):
            return name
    raise RuntimeError(f"No container engine found. {SETUP}")


def image():
    digest = hashlib.sha256(RECIPE.read_bytes())
    digest.update((ROOT / "requirements.txt").read_bytes())
    digest.update(CONFIG["inventory_hash"].encode())
    return "localhost/realitycad-final:" + digest.hexdigest()[:20]


def setup():
    """Never send the checkout, .venv, user STEP files or credentials to a build."""
    runtime = engine()
    inventory = ROOT / CONFIG["inventory"]
    if hashlib.sha256(inventory.read_bytes()).hexdigest() != CONFIG["inventory_hash"]:
        raise ValueError("Toolchain inventory mismatch")
    subprocess.run(
        ["sha256sum", "--quiet", "-c", inventory.name], cwd=inventory.parent, check=True
    )
    (wheel,) = [
        line.split()[1]
        for line in inventory.read_text().splitlines()
        if line.split()[1].startswith("wheels/gmsh-")
    ]
    with tempfile.TemporaryDirectory(dir=ROOT / ".venv/tmp") as tmp:
        shutil.copyfile(RECIPE, Path(tmp) / "Dockerfile")
        shutil.copy(ROOT / "requirements.txt", tmp)
        shutil.copy(inventory.parent / wheel, tmp)
        subprocess.run([runtime, "build", "-t", image(), tmp], check=True)
    invoke()


def snapshot(target):
    """Only private copies receive SELinux container labels. Keep the checkout untouched."""
    for folder in ("src", "tests/fixtures"):
        shutil.copytree(
            ROOT / folder,
            target / folder,
            ignore=shutil.ignore_patterns(
                "__pycache__", "node_modules", "dist", "*.pyc"
            ),
        )
    inventory = ROOT / CONFIG["inventory"]
    if hashlib.sha256(inventory.read_bytes()).hexdigest() != CONFIG["inventory_hash"]:
        raise ValueError("Toolchain inventory mismatch")
    assets = inventory.parent
    files = [line.split()[1] for line in inventory.read_text().splitlines()]
    for name in [inventory.name, "ccx/run-ccx", "install-native-libs.sh", *files]:
        dest = target / "m2-assets" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(assets / name, dest)


def invoke(run_id=None, *, part_output=None):
    """No network, no host venv, read-only snapshot and a private report directory."""
    from src.provenance.run import revision

    runtime = engine()
    args = [
        runtime,
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
    ]
    if runtime == "podman":
        args += ["--userns=keep-id"]
    args += [
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "-e",
        "REALITYCAD_SOURCE_REVISION=" + revision(),
    ]
    with tempfile.TemporaryDirectory(dir=ROOT / ".venv/tmp") as tmp:
        target = Path(tmp)
        snapshot(target)
        args += ["-v", f"{target}:/workspace:ro,Z"]
        if run_id:
            output = Path("manifests/runs") / run_id
            host = part_output if part_output is not None else ROOT / output
            if part_output is None:
                host.mkdir(parents=True)
            (target / output).mkdir(parents=True)
            args += ["-v", f"{host}:/workspace/{output}:rw,Z"]
        args += [
            image(),
            "bash",
            "-ec",
            "bash m2-assets/install-native-libs.sh /tmp/native >/dev/null\n"
            "export LD_LIBRARY_PATH=/tmp/native/usr/lib/x86_64-linux-gnu\n"
            'exec python -m src.gui.bookworm "$1"',
            "final",
            ("part-" + run_id) if part_output is not None else (run_id or "verify"),
        ]
        result = subprocess.run(args)
        if result.returncode:
            raise RuntimeError(
                f"Bookworm worker exited with status {result.returncode}. {SETUP}"
            )


def guest(mode):
    from src.sim.calculix.runner import verify

    if mode == "verify":
        import build123d

        tools = verify()
        print(
            f"Bookworm FINAL verified (Gmsh {tools['gmsh']}, CalculiX {tools['ccx']}, glibc {tools['glibc']})"
        )
    else:
        from uuid import UUID
        from .worker import RUNS, respond

        if mode.startswith("part-"):
            if needs_worker():
                raise RuntimeError("Unexpected libc inside the Bookworm worker")
            from src.gate.runner import run

            output = RUNS / str(UUID(mode[5:]))
            path, _ = run(
                output / "model.step",
                output,
                contract="generic",
                scenario=output / "scenario.json",
            )
            (output / "completed").write_text(path.stem)
            return
        output = RUNS / str(UUID(mode))
        respond("gate", "baseline", "structural", output / "final.gz", output)


if __name__ == "__main__":
    import sys

    guest(sys.argv[1])
