"""Enumerate operating points and injected faults through the complete scenario gate."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path

from .study import check_keys, number
from .evidence import label


def lookup(data, path):
    if not isinstance(path, list) or not path:
        raise ValueError("Provide a nonempty field path")
    for key in path:
        if isinstance(data, list):
            if type(key) is not int or key < 0:
                raise ValueError("Expected nonnegative index")
        elif not isinstance(data, dict) or not isinstance(key, str):
            raise ValueError("Expected a mapping key")
        data = data[key]
    return data


def campaign(job, options):
    from src.gate.runner import run
    check_keys(options, "axes observe source", "measurement")
    label(options["source"])
    record = job.record
    base = deepcopy(record["scenario"]["request"])
    del base["campaign"]
    axes = options["axes"]
    paths, choices = [], []
    for axis in axes:
        check_keys(axis, "path values")
        path = axis["path"]
        old = lookup(base, path)
        if path[0] in ("version", "model_sha256", "interfaces", "static", "clock") or path in paths:
            raise ValueError("Choose distinct physical input fields")
        number(old)
        values = [number(value) for value in axis["values"]]
        if not values:
            raise ValueError("Empty sweep axis")
        paths.append(path)
        choices.append(values)
    if not paths:
        raise ValueError("Specify at least one sweep axis")
    observed = options["observe"]
    measurement = options.get("measurement")
    if measurement is not None:
        check_keys(measurement, "value uncertainty source")
        label(measurement["source"])
        target = number(measurement["value"])
        uncertainty = number(measurement["uncertainty"], positive=True)
    root = Path(job.output)/record["run_id"]/"campaign"
    root.mkdir(parents=True)
    declarations = root/"declarations.json"
    declarations.write_text(json.dumps(dict(record["inputs"]["parameters"],
                                            design_version=record["design_version"]), allow_nan=False))
    if hasattr(job, "interface_input"):
        base["interfaces"] = job.interface_input
    cases = []
    job.gate["limits"].append("Finite Cartesian sweep. Sampled range only. Measurement residuals use the "
        "declared units of the selected output. Best fit is in-sample, without independent validation.")
    for i, values in enumerate(product(*choices)):
        spec = deepcopy(base)
        for path, value in zip(paths, values, strict=True):
            obj = lookup(spec, path[:-1]) if len(path)>1 else spec
            obj[path[-1]] = value
        variant = root/f"case-{i}.json"
        variant.write_text(json.dumps(spec, allow_nan=False))
        manifest, gate = run(record["inputs"]["model_files"][0], root, contract=record["contract"],
                             declarations=declarations, scenario=variant)
        child = json.loads(manifest.read_text())
        case = dict(index=i, inputs=list(values), verdict=gate["verdict"], manifest=str(manifest),
                    sha256=job.fingerprint(manifest), run_id=child["run_id"])
        cases.append(case)
        for finding in child["findings"]:
            if finding.get("severity") != "REVIEW_REQUIRED":
                job.findings.append(dict(finding, child=child["run_id"],
                    message=f"Case {i} {values} · "+finding["message"]))
        if gate["verdict"] in ("FAIL", "ERROR") and not child["findings"]:
            job.findings.append(dict(check="campaign", severity=gate["verdict"], child=child["run_id"],
                message=f"Case {i} {values} · "+" ".join(gate["failures"])))
        try:
            case["value"] = number(lookup(child["scenario"]["studies"], observed))
        except (KeyError, ValueError, TypeError, IndexError):
            job.gate["skipped"][f"case {i} observation"] = "Quantity unavailable from child study"
            job.findings.append(dict(check="campaign", severity="ERROR", child=child["run_id"],
                message=f"Case {i} has no numeric observation at {observed}"))
            continue
        if measurement is not None:
            case["residual"] = case["value"]-target
            case["within_measurement"] = abs(case["residual"]) <= uncertainty
    valid = [case for case in cases if "value" in case]
    out = dict(cases=cases, observed=observed, complete=len(valid)==len(cases))
    if valid:
        out["observed_range"] = [func(row["value"] for row in valid) for func in (min,max)]
        if measurement is not None:
            out["closest_case"] = min(valid, key=lambda row: abs(row["residual"]))["index"]
            if not any(row["within_measurement"] for row in valid):
                job.findings.append(dict(check="correlation", message="No sampled result within supplied measurement interval"))
        out["effects"] = []
        for index, path in enumerate(paths):
            groups = {}
            for row in valid:
                inputs = row["inputs"]
                key = tuple(inputs[:index]+inputs[index+1:])
                groups.setdefault(key, []).append(row["value"])
            out["effects"].append(dict(path=path, largest_observed_change=max(
                max(group)-min(group) for group in groups.values())))
    job.counts["campaign_cases"] = len(cases)
    return out
