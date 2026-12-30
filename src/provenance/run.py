"""Timed M1 runs. Persist an incomplete record before accessing CAD."""

from contextlib import contextmanager
from hashlib import sha256
from importlib.metadata import version
import os
from pathlib import Path
from subprocess import check_output, SubprocessError
from time import perf_counter

from .manifest import new_manifest, write_manifest


def revision():
    try:
        return check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip()
    except (OSError, SubprocessError):
        return os.environ.get("REALITYCAD_SOURCE_REVISION", "unavailable")


class Run:
    def __init__(self, output, model):
        self.output = output
        self.record = new_manifest()
        self.gate = self.record["gate"]
        self.counts = {}
        self.times = {}
        self.findings = []
        self.record.update(
            schema_version="M1",
            timings_s=self.times,
            counts=self.counts,
            findings=self.findings,
        )
        self.record["software"].update(
            realitycad="M1", revision=revision(), ocp=version("cadquery-ocp-novtk")
        )
        self.record["inputs"]["model_files"] = [str(model)]

    def structural(self, parent=None):
        self.record.update(
            schema_version="M2",
            fem={
                "parent": parent,
                "children": [],
                "state": "incomplete",
                "reason": "Evidence pending",
                "history": {},
                "credibility": {},
                "artifacts": {},
                "final": False,
            },
        )
        self.record["software"]["realitycad"] = "M2"
        return self.record["fem"]

    def checkpoint(self):
        return write_manifest(self.record, self.output)

    def fingerprint(self, path):
        digest = sha256(Path(path).read_bytes()).hexdigest()
        self.record["inputs"]["sha256"][str(path)] = digest
        return digest

    def __enter__(self):
        self.start = perf_counter()
        self.path = write_manifest(self.record, self.output)
        return self

    @contextmanager
    def stage(self, name):
        start = perf_counter()
        self.gate["checks_run"].append(name)
        self.gate["skipped"].pop(name, None)
        try:
            yield
        finally:
            self.times[name] = perf_counter() - start

    def __exit__(self, exc, error, tb):
        if error is not None:
            self.gate.update(
                verdict="ERROR", failures=self.gate["failures"] + [exc.__name__]
            )
            if "fem" in self.record:
                self.record["fem"].update(
                    state="incomplete", final=False, reason=str(error) or exc.__name__
                )
        self.times["total"] = perf_counter() - self.start
        self.counts["checks"] = len(self.gate["checks_run"])
        self.gate["limits"].append(
            f"Wall seconds before final write {self.times}. Counts {self.counts}"
        )
        write_manifest(self.record, self.output)
