import hashlib
import json
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA = json.loads(Path(__file__).with_name("schema.json").read_text())
validate = Draft202012Validator(SCHEMA, format_checker=FormatChecker()).validate


def new_manifest():
    return {
        "schema_version": "M0",
        "run_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "design_version": "unknown",
        "policy_version": "unknown",
        "software": {
            "python": platform.python_version(),
            "build123d": version("build123d"),
        },
        "inputs": {"model_files": [], "parameters": {}, "sha256": {}},
        "solvers": [],
        "assumptions": [],
        "results": {"quantities": {}, "uncertainty": {}},
        "gate": {
            "verdict": "ERROR",
            "checks_run": [],
            "failures": ["Run incomplete"],
            "skipped": {},
            "limits": [],
        },
    }


def read_input(record, path):
    raw = Path(path).read_bytes()
    record["inputs"]["sha256"][str(path)] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


def write_manifest(record, directory):
    validate(record)
    data = json.dumps(record, indent=2, allow_nan=False) + "\n"
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (record["run_id"] + ".json")
    with NamedTemporaryFile(dir=directory, delete=False, mode="w") as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return target
