"""Load operator-approved local FMI 2.0 CS archives by SHA-256, never by a scenario path."""

from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
from pathlib import PurePosixPath
import re
from zipfile import ZipFile

from .coupling import ROOT
from ..study import check_keys
from ..evidence import label

STORE = ROOT / ".venv" / "trusted-fmus"


def approved_models(job, spec, work, policy):
    from fmpy import read_model_description

    if version("fmpy") != policy["fmpy"]:
        raise ValueError("fmpy pin mismatch")
    if not isinstance(spec, dict) or not spec:
        raise ValueError("Select at least one approved FMU")
    result = {}
    for alias, entry in spec.items():
        check_keys(entry, "sha256 source")
        label(entry["source"])
        digest = entry["sha256"]
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", alias) or not re.fullmatch(
            "[0-9a-f]{64}", digest
        ):
            raise ValueError("Invalid FMU alias or digest")
        file = STORE / (digest + ".fmu")
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"{alias} is absent from the trusted FMU library")
        raw = file.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"{alias} FMU digest mismatch")
        job.record["inputs"]["sha256"][str(file)] = digest
        folder = work / alias
        folder.mkdir()
        with ZipFile(BytesIO(raw)) as archive:
            for info in archive.infolist():
                path = PurePosixPath(info.filename)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or "\\" in info.filename
                    or (info.external_attr >> 16) & 0o170000 == 0o120000
                ):
                    raise ValueError("Invalid archive member")
            archive.extractall(folder)
        desc = read_model_description(str(folder))
        cs = desc.coSimulation
        if (
            desc.fmiVersion != "2.0"
            or cs is None
            or cs.canBeInstantiatedOnlyOncePerProcess
            or not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", cs.modelIdentifier)
        ):
            raise ValueError(f"{alias} needs a repeatable FMI 2.0 co-simulation unit")
        if not (
            folder / "binaries" / "linux64" / (cs.modelIdentifier + ".so")
        ).is_file():
            raise ValueError(f"{alias} requires a Linux x86-64 binary")
        result[alias] = (desc, {v.name: v for v in desc.modelVariables}, str(folder))
        job.record["solvers"].append(
            dict(name=alias, version="FMI 2.0 CS", pin=digest, fmpy=version("fmpy"))
        )
    job.gate["limits"].append(
        "Local trusted FMUs run native code. Hashes identify archives only. "
        "Physical validity and model provenance require separate review."
    )
    return result
