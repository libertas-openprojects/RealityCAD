"""Install the optional Bookworm amd64 ngspice and OpenFOAM runtime locally."""

import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import urlopen


def install():
    root = Path(__file__).resolve().parents[1] / ".venv" / "physics"
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as work:
        archive = Path(work) / "package.deb"
        for line in (
            Path(__file__).with_name("physics-amd64.sha256").read_text().splitlines()
        ):
            digest, path = line.split()
            with urlopen(
                "https://deb.debian.org/debian/" + path, timeout=120
            ) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Pin failed for {path}")
            archive.write_bytes(data)
            subprocess.run(["dpkg-deb", "-x", archive, root], check=True)


if __name__ == "__main__":
    install()
