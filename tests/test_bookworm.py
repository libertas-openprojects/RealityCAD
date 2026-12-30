"""The host dispatcher must never change solver policy or accept a stale result."""

import gzip
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.gui import bookworm, worker
from src.provenance.manifest import validate
from src.provenance.run import Run


def test_platform_routing(monkeypatch):
    monkeypatch.setattr(
        bookworm.os, "confstr", lambda key: "glibc " + bookworm.CONFIG["glibc"]
    )
    assert not bookworm.needs_worker()
    monkeypatch.setattr(bookworm.os, "confstr", lambda key: "glibc 2.43")
    assert bookworm.needs_worker()
    calls = []
    monkeypatch.setattr(worker, "respond", lambda *args: calls.append(args))
    for action, profile in [
        ("open", "structural"),
        ("gate", "geometry"),
        ("gate", "systems"),
    ]:
        worker.dispatch(action, "baseline", profile, "dest")
    assert len(calls) == 3


@pytest.mark.parametrize("engine", ["podman", "docker"])
def test_worker_command(monkeypatch, tmp_path, engine):
    (tmp_path / ".venv/tmp").mkdir(parents=True)
    monkeypatch.setattr(bookworm, "ROOT", tmp_path)
    monkeypatch.setattr(bookworm, "engine", lambda: engine)
    monkeypatch.setattr(bookworm, "snapshot", lambda path: None)
    monkeypatch.setattr(bookworm, "image", lambda: "test-image")
    monkeypatch.setattr("src.provenance.run.revision", lambda: "test")
    commands = []

    def launch(args):
        commands.append(args)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(bookworm.subprocess, "run", launch)
    uid = str(uuid4())
    bookworm.invoke(uid)
    (cmd,) = commands
    assert cmd[:2] == [engine, "run"]
    assert "--network=none" in cmd and "--pull=never" in cmd
    assert ("--userns=keep-id" in cmd) == (engine == "podman")
    assert any(arg.endswith(":/workspace:ro,Z") for arg in cmd)
    assert (
        f"{tmp_path}/manifests/runs/{uid}:/workspace/manifests/runs/{uid}:rw,Z" in cmd
    )
    assert cmd[-1] == uid


@pytest.mark.parametrize("failure", ["missing", "inconsistent", None])
def test_dispatch_manifest(monkeypatch, tmp_path, failure):
    monkeypatch.setattr(worker, "RUNS", tmp_path)
    monkeypatch.setattr(bookworm, "needs_worker", lambda: True)

    def invoke(uid):
        if failure == "missing":
            raise RuntimeError("Cannot launch")
        with Run(tmp_path / uid, "fixture") as run:
            run.gate.update(verdict="FAIL", failures=["example"])
        data = json.loads(run.path.read_text())
        if failure:
            data["gate"].update(verdict="PASS", failures=[])
        (tmp_path / uid / "final.gz").write_bytes(
            gzip.compress(json.dumps({"record": data}).encode())
        )

    monkeypatch.setattr(bookworm, "invoke", invoke)
    dest = tmp_path / "result.gz"
    if failure:
        with pytest.raises((RuntimeError, ValueError)):
            worker.dispatch("gate", "baseline", "structural", dest)
        assert not dest.exists()
    else:
        worker.dispatch("gate", "baseline", "structural", dest)
        assert (
            json.loads(gzip.decompress(dest.read_bytes()))["record"]["gate"]["verdict"]
            == "FAIL"
        )
    record = json.loads(next(tmp_path.glob("*.json")).read_text())
    validate(record)
    assert record["gate"]["verdict"] == ("ERROR" if failure else "PASS")
