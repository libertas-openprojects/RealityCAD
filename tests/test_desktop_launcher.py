"""Launcher diagnostics must also work without any desktop dependencies."""

import hashlib
import os
import shutil
import subprocess
import sys
import venv

import pytest


@pytest.mark.parametrize("staged", [False, True])
def test_launcher_uses_active_python_and_scopes_libraries(tmp_path, staged):
    # Simulate a copied environment with PySide6 under a different Python.
    venv.EnvBuilder(with_pip=False, symlinks=True).create(tmp_path / ".venv")
    (tmp_path / ".venv/lib/python0.0/site-packages/PySide6").mkdir(parents=True)
    shutil.copy("realitycad-desktop", tmp_path)
    shutil.copytree(
        "src/desktop",
        tmp_path / "src/desktop",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    env = dict(os.environ, REALITYCAD_STAGED_LIBS=str(int(staged)))
    env.pop("PYTHONPATH", None)
    env.pop("LD_LIBRARY_PATH", None)
    # Record the launch environment before the real import check.
    (tmp_path / "src/__init__.py").write_text(
        "import os\nprint(os.getenv('LD_LIBRARY_PATH', 'system'))\n"
    )
    result = subprocess.run(
        [tmp_path / "realitycad-desktop", "--check"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 1
    assert "cannot import PySide6" in result.stderr
    assert "--setup" in result.stderr
    assert sys.version.split()[0] in result.stderr
    assert "Traceback" not in result.stderr
    if staged:
        assert ".venv/qtlibs" in result.stdout
    else:
        assert result.stdout.strip() == "system"


def test_setup_preserves_incompatible_venv(tmp_path):
    shutil.copy("realitycad-desktop", tmp_path)
    wheel = "wheels/gmsh-4.15.2-py2.py3-none-manylinux_2_24_x86_64.whl"
    assets = tmp_path / "m2-assets"
    (assets / "wheels").mkdir(parents=True)
    (assets / wheel).write_bytes(b"fixture")
    (assets / "SHA256SUMS").write_text(
        f"{hashlib.sha256(b'fixture').hexdigest()}  {wheel}\n"
    )
    old = tmp_path / ".venv/bin/python"
    old.parent.mkdir(parents=True)
    (tmp_path / ".venv/pyvenv.cfg").touch()
    old.write_text("#!/bin/sh\nexit 1\n")
    old.chmod(0o755)
    # Stub only the environment creator and pip, so this test never downloads wheels.
    creator = tmp_path / "python3.11"
    creator.write_text("""#!/bin/sh
set -eu
if [ "$1" = -c ]; then exit 0; fi
mkdir -p "$3/bin"
touch "$3/pyvenv.cfg"
echo '#!/bin/sh
echo "$0 $@"' > "$3/bin/python"
chmod +x "$3/bin/python"
""")
    creator.chmod(0o755)
    env = dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ["PATH"])
    for args in (["--setup"], ["--check"]):
        result = subprocess.run(
            [tmp_path / "realitycad-desktop", *args],
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        assert ".venv/desktop/bin/python -m src.desktop --check" in result.stdout
        if args == ["--setup"]:
            assert (
                ".venv/desktop/bin/python -m pip install -r requirements-desktop.txt"
                in result.stdout
            )
            assert (
                f".venv/desktop/bin/python -m pip install --no-index --no-deps m2-assets/{wheel}"
                in result.stdout
            )
    (assets / wheel).write_bytes(b"corrupt")
    failed = subprocess.run(
        [tmp_path / "realitycad-desktop", "--setup"],
        env=env,
        text=True,
        capture_output=True,
    )
    assert failed.returncode != 0
    assert "--no-index" not in failed.stdout
    assert old.read_text() == "#!/bin/sh\nexit 1\n"


def test_final_setup_and_check_use_same_worker(monkeypatch):
    from src.desktop.__main__ import check_final
    from src.gui import bookworm

    calls = []
    monkeypatch.setattr(bookworm, "needs_worker", lambda: True)
    monkeypatch.setattr(bookworm, "setup", lambda: calls.append("setup"))
    monkeypatch.setattr(bookworm, "invoke", lambda: calls.append("verify"))
    check_final(setup=True)
    check_final()
    assert calls == ["setup", "verify"]
