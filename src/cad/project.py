"""Native .rcad documents. Each edit is committed only after a complete rebuild."""

import argparse
import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path

from . import history
from .features import Model
from .kernel import save_step


def write(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Project:
    def __init__(self, data=None, recovery=None):
        self.recovery = recovery
        self.past = []
        self.future = []
        self._data = (
            deepcopy(data)
            if data is not None
            else {"version": 1, "parameters": {}, "features": []}
        )
        self.model = Model(self._data)

    @classmethod
    def open(cls, path, recovery=None):
        return cls(json.loads(Path(path).read_text()), recovery)

    @property
    def data(self):
        return deepcopy(self._data)

    def save(self, path):
        write(path, self._data)

    def export(self, path):
        save_step(self.model.shape(), path)

    def _swap(self, data, stack):
        model = Model(data, self.model)
        if self.recovery:
            write(self.recovery, data)
        stack.append(self._data)
        self._data, self.model = data, model

    def apply(self, data):
        self._swap(deepcopy(data), self.past)
        self.future.clear()

    def undo(self):
        if self.past:
            self._swap(self.past[-1], self.future)
            self.past.pop()

    def redo(self):
        if self.future:
            self._swap(self.future[-1], self.past)
            self.future.pop()

    def add(self, kind, id, **settings):
        data = self.data
        data["features"].append(dict(id=id, kind=kind, **settings))
        self.apply(data)
        return id

    def rollback(self, key):
        data = self.data
        index = next(i for i, f in enumerate(data["features"]) if f["id"] == key)
        data["features"] = data["features"][: index + 1]
        return Model(data, self.model)

    def check_removal(self, key):
        links = history.graph(self._data, self.model)
        active = self.model_active()
        used = [name for name in history.affected(links, key) if name in active]
        if used:
            raise ValueError(f"{key} is required by " + ", ".join(used))

    def model_active(self):
        return {f["id"] for f in self._data["features"] if not f.get("suppressed")} | {
            "$" + k for k in self._data["parameters"]
        }

    def move(self, key, delta):
        data = self.data
        rows = data["features"]
        i = next(i for i, f in enumerate(rows) if f["id"] == key)
        if not 0 <= i + delta < len(rows):
            raise ValueError("Already at the end of history in this direction")
        rows.insert(i + delta, rows.pop(i))
        links = history.graph(self._data, self.model)
        pending = {f["id"] for f in rows}
        for f in rows:
            name = f["id"]
            missing = pending & links[name]
            if missing:
                raise ValueError(f"{name} must follow " + ", ".join(sorted(missing)))
            pending.remove(name)
        self.apply(data)

    def toggle(self, key):
        data = self.data
        f = next(f for f in data["features"] if f["id"] == key)
        if not f.get("suppressed"):
            self.check_removal(key)
        f["suppressed"] = not f.get("suppressed", False)
        self.apply(data)

    def parameter(self, name, formula):
        data = self.data
        data["parameters"][name] = formula
        self.apply(data)


def main():
    parser = argparse.ArgumentParser(
        description="Rebuild a RealityCAD project and export STEP"
    )
    parser.add_argument("project", type=Path)
    parser.add_argument("step", type=Path)
    parser.add_argument("--set", action="append", default=[], metavar="NAME=EXPRESSION")
    args = parser.parse_args()
    if args.project.resolve() == args.step.resolve():
        parser.error("Choose a separate STEP destination")
    p = Project.open(args.project)
    data = p.data
    for assignment in args.set:
        key, expr = assignment.split("=", 1)
        if key not in data["parameters"]:
            parser.error(f"Unknown parameter {key}")
        data["parameters"][key] = expr
    p.apply(data)
    p.export(args.step)


if __name__ == "__main__":
    main()
