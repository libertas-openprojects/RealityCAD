"""Optional local runtime for minimal Debian Bookworm amd64 containers."""
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen


def install():
    venv = Path(sys.prefix)
    if venv != Path.cwd() / ".venv":
        raise SystemExit("Run from the repository with .venv/bin/python")
    pins = Path(__file__).with_name("bookworm-amd64.sha256")
    with TemporaryDirectory(dir=venv) as tmp:
        archive = Path(tmp) / "runtime.deb"
        for line in pins.read_text().splitlines():
            digest, path = line.split()
            with urlopen("https://deb.debian.org/debian/" + path, timeout=60) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {path}")
            archive.write_bytes(data)
            subprocess.run(["dpkg-deb", "-x", archive, venv / "native"], check=True)


if __name__ == "__main__":
    install()
