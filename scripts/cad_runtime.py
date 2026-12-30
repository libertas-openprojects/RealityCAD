"""Optional local runtime for minimal Debian Bookworm amd64 containers."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen


def install(qt=False):
    venv = Path(sys.prefix)
    if venv != Path.cwd() / ".venv":
        raise SystemExit("Run from the repository with .venv/bin/python")
    pins = Path(__file__).with_name(
        "bookworm-qt-amd64.sha256" if qt else "bookworm-amd64.sha256"
    )
    destination = venv / ("qtlibs" if qt else "native")
    with TemporaryDirectory(dir=venv) as tmp:
        archive = Path(tmp) / "runtime.deb"
        for line in pins.read_text().splitlines():
            digest, path = line.split()
            with urlopen(
                "https://deb.debian.org/debian/" + path, timeout=60
            ) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {path}")
            archive.write_bytes(data)
            subprocess.run(["dpkg-deb", "-x", archive, destination], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--qt", action="store_true", help="Stage additional desktop libraries only"
    )
    install(parser.parse_args().qt)
