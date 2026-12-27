import subprocess
import sys
import pytest
from src.sim.calculix.runner import CONFIG, verify, solve


def test_pins():
    assert len(verify()["libraries"]) == 8
    with pytest.raises(ValueError):
        verify(dict(CONFIG, inventory_hash="wrong"))
    with pytest.raises(FileNotFoundError):
        verify(dict(CONFIG, wrapper="missing"))


@pytest.mark.parametrize("script,error", [("exit 1", RuntimeError),
                                          ("echo Job finished", RuntimeError),
                                          ("exec sleep 2", subprocess.TimeoutExpired)])
def test_bad_jobs(tmp_path, script, error):
    wrapper = tmp_path / "fake"
    wrapper.write_text("#!/bin/sh\n" + script)
    wrapper.chmod(0o700)
    with pytest.raises(error):
        solve(tmp_path / "job", "", dict(CONFIG, wrapper=str(wrapper), timeout=.1))


def test_missing_gmsh_recommends_desktop_setup(monkeypatch):
    monkeypatch.setitem(sys.modules, "gmsh", None)
    with pytest.raises(ModuleNotFoundError, match="realitycad-desktop --setup"):
        verify()


def test_glibc_mismatch_reports_required_and_actual(monkeypatch):
    monkeypatch.setattr("src.sim.calculix.runner.os.confstr", lambda key: "glibc other")
    with pytest.raises(ValueError, match=f"glibc {CONFIG['glibc']}, found glibc other"):
        verify()
