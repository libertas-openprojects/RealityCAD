"""Stage pinned Bookworm and OpenModelica packages locally without installation."""

import hashlib
import json
from pathlib import Path
import subprocess
from urllib.request import urlopen


def stage(root=Path(".venv/om")):
    root.mkdir(exist_ok=True, parents=True)
    for name, (url, digest) in json.loads(
        Path("src/sim/fmi/pins.json").read_text()
    ).items():
        archive = root / (name + ".deb")
        if not archive.exists():
            with urlopen(url, timeout=120) as response:
                archive.write_bytes(response.read())
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} package mismatch")
        if name != "libc6":
            subprocess.run(["dpkg-deb", "-x", archive, root], check=True)
        if name in {"libc6", "libc6-dev", "linux-libc-dev", "libgcc-s1"}:
            subprocess.run(["dpkg-deb", "-x", archive, root / "sysroot"], check=True)
    bindir = root / "usr/bin"
    links = {
        bindir / n: "x86_64-linux-gnu-" + n
        for n in "as ld ar ranlib strip nm objcopy objdump".split()
    }
    links[bindir / "cc"] = "gcc"
    links[root / "usr/lib/x86_64-linux-gnu/libgcc_s.so.1"] = (
        "../../../lib/x86_64-linux-gnu/libgcc_s.so.1"
    )
    for link, dest in links.items():
        if not link.is_symlink():
            link.symlink_to(dest)
    gcc = bindir / "gcc"
    gcc.write_text("""#!/bin/sh
exec "$OPENMODELICAHOME/bin/gcc-12" --sysroot="$OPENMODELICAHOME/../sysroot" -L"$OPENMODELICAHOME/../sysroot/usr/lib/x86_64-linux-gnu" "$@"
""")
    gcc.chmod(0o755)


if __name__ == "__main__":
    stage()
