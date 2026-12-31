"""Local project history, separate from the portable authored document."""

import json
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .project import write
from .studies import revision


class Archive:
    def __init__(self, path):
        path = Path(path)
        self.root = path.with_name(path.name + ".history")

    def labels(self):
        index = self.root / "revisions.json"
        return json.loads(index.read_text()) if index.exists() else {}

    def capture(self, name, data):
        label = name.strip()
        labels = self.labels()
        if not label or label in labels:
            raise ValueError("Choose a new revision name")
        self.root.mkdir(exist_ok=True)
        tag = revision(data)
        write(self.root / (tag + ".rcad"), data)
        labels[label] = tag
        write(self.root / "revisions.json", labels)

    def restore(self, name, project):
        tag = self.labels()[name]
        if len(tag) != 64 or not all(c in "0123456789abcdef" for c in tag):
            raise ValueError("Invalid archive entry")
        data = json.loads((self.root / (tag + ".rcad")).read_text())
        if revision(data) != tag:
            raise ValueError("Archived revision has changed")
        project.apply(data)


def export_snapshot(project, folder):
    path = Path(folder) / (uuid4().hex + ".step")
    project.export(path)
    write(
        path.with_suffix(".source.json"),
        dict(
            revision=revision(project.data), step=sha256(path.read_bytes()).hexdigest()
        ),
    )
    return path


def record_source(job, path):
    source = path.with_suffix(".source.json")
    job.fingerprint(source)
    entry = json.loads(source.read_text())
    if job.fingerprint(path) != entry["step"]:
        raise ValueError("Inspection snapshot changed since project export")
    job.record["assumptions"].append(
        "Exported from project revision " + entry["revision"]
    )
    return entry["revision"]
