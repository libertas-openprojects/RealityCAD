"""Enumerate operating points and injected faults through the complete scenario gate."""
from copy import deepcopy
from decimal import Decimal
from itertools import product
import json
from math import fsum, prod, sqrt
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


def summarize_cases(out, nominal, paths, weighted):
    cases = out["cases"]
    baseline = next((row for row in cases if row["inputs"] == nominal), None)
    if baseline:
        out["baseline_case"] = baseline["index"]
    if not out["complete"] or any(row["verdict"] == "ERROR" for row in cases):
        return
    if baseline and baseline["verdict"] in ("PASS", "REVIEW_REQUIRED"):
        failures = []
        for row in cases:
            if row["verdict"] == "FAIL":
                changes = frozenset((i, value) for i, value in enumerate(row["inputs"])
                                    if value != nominal[i])
                failures.append((changes, row["index"]))
        minimal = []
        for changes, index in sorted(failures, key=lambda pair: len(pair[0])):
            if not any(previous < changes for previous, _ in minimal):
                minimal.append((changes, index))
        out["minimal_failures"] = [
            dict(case=index, changes=[dict(path=paths[i], before=nominal[i], after=value)
                                      for i, value in sorted(changes)])
            for changes, index in minimal]
    if weighted:
        mean = fsum(row["probability"]*row["value"] for row in cases)
        variance = fsum(row["probability"]*(row["value"]-mean)**2 for row in cases)
        out["distribution"] = dict(mean=mean, standard_deviation=sqrt(variance),
            verdict_probability={v: fsum(row["probability"] for row in cases if row["verdict"] == v)
                                 for v in ("PASS", "FAIL", "REVIEW_REQUIRED")})


def freeze_cases(base):
    """Baseline followed by every single sensor freeze before the last motion interval."""
    motion = base["mechanism"]
    steps = motion["steps"]
    blocks = motion["signals"]["blocks"]
    if any("freeze_step" in b for b in blocks.values()):
        raise ValueError("Start a freeze scan with healthy sensors")
    names = [name for name, b in blocks.items() if b["kind"] == "sensor"]
    if not names or type(steps) is not int or steps < 1:
        raise ValueError("Freeze scan needs sensors and a valid time grid")
    paths = [["mechanism","signals","blocks",name,"freeze_step"] for name in names]
    nominal = [None]*len(names)
    def cases():
        yield tuple(nominal)
        for i in range(len(names)):
            for step in range(steps):
                yield tuple(step if j == i else None for j in range(len(names)))
    return paths, nominal, cases()


def campaign(job, options):
    from src.gate.runner import run
    check_keys(options, "observe source", "measurement axes scan_sensor_freezes")
    scanning = options.get("scan_sensor_freezes", False)
    if type(scanning) is not bool or scanning == ("axes" in options):
        raise ValueError("Choose axes or scan_sensor_freezes")
    label(options["source"])
    record = job.record
    base = deepcopy(record["scenario"]["request"])
    del base["campaign"]
    axes = options.get("axes", [])
    paths, choices, nominal, weights = [], [], [], []
    for axis in axes:
        check_keys(axis, "path", "values deviations weights")
        path = axis["path"]
        old = lookup(base, path)
        if path[0] in ("version", "model_sha256", "interfaces", "static", "clock") or path in paths:
            raise ValueError("Choose distinct physical input fields")
        number(old)
        if ("values" in axis) == ("deviations" in axis):
            raise ValueError("Choose absolute values or signed deviations")
        if "deviations" in axis:
            low, high = (number(v) for v in axis["deviations"])
            if not low <= 0 <= high or low == high:
                raise ValueError("Deviation bounds must bracket the nominal input")
            values = [number(float(Decimal(str(old))+Decimal(str(offset))))
                      for offset in sorted({low, 0, high})]
            job.gate["limits"].append(f"{path} evaluated at bounds and nominal only. "
                "Intermediate extrema and changes to STEP geometry are not evaluated.")
        else:
            values = [number(value) for value in axis["values"]]
        if not values:
            raise ValueError("Empty sweep axis")
        if len(set(values)) != len(values):
            raise ValueError("Repeated sweep value")
        if "weights" in axis:
            raw = [number(w, positive=True) for w in axis["weights"]]
            if len(raw) != len(values):
                raise ValueError("Provide one positive weight per value")
            total = fsum(raw)
            weights.append(dict(zip(values, (w/total for w in raw), strict=True)))
        nominal.append(old)
        paths.append(path)
        choices.append(values)
    if scanning:
        paths, nominal, combinations = freeze_cases(base)
        job.gate["limits"].append("Single-sensor freezes only. Each holds its reading from the selected "
            "sample onward. Healthy sensors are shown as null. No simultaneous or between-step injections.")
    elif not paths:
        raise ValueError("Specify at least one sweep axis")
    else:
        combinations = product(*choices)
    if weights and len(weights) != len(paths):
        raise ValueError("Supply weights for every axis or none")
    if weights:
        job.gate["limits"].append("Independent discrete inputs with normalized user weights. "
            "Probabilities describe model verdicts only. No allowance for model error or unlisted inputs.")
    job.gate["limits"].append("Minimal failures compare tested input substitutions to the original case. "
        "Review is unresolved. A change set does not establish physical causality.")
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
    job.gate["limits"].append("Finite campaign. Sampled range only. Measurement residuals use the "
        "declared units of the selected output. Best fit is in-sample, without independent validation.")
    for i, values in enumerate(combinations):
        spec = deepcopy(base)
        for path, value in zip(paths, values, strict=True):
            if scanning and value is None:
                continue
            obj = lookup(spec, path[:-1]) if len(path)>1 else spec
            obj[path[-1]] = value
        variant = root/f"case-{i}.json"
        variant.write_text(json.dumps(spec, allow_nan=False))
        manifest, gate = run(record["inputs"]["model_files"][0], root, contract=record["contract"],
                             declarations=declarations, scenario=variant)
        child = json.loads(manifest.read_text())
        case = dict(index=i, inputs=list(values), verdict=gate["verdict"], manifest=str(manifest),
                    sha256=job.fingerprint(manifest), run_id=child["run_id"])
        if scanning:
            motion = child.get("scenario", {}).get("studies", {}).get("mechanism", {})
            case["events"] = motion.get("events", [])
            case["failed_checks"] = sorted({f["check"] for f in child["findings"]
                                            if f.get("severity") != "REVIEW_REQUIRED"})
        if weights:
            case["probability"] = prod(w[v] for w, v in zip(weights, values, strict=True))
            if not case["probability"]:
                raise ValueError("Case probability underflow")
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
    out = dict(cases=cases, paths=paths, observed=observed, complete=len(valid)==len(cases))
    summarize_cases(out, nominal, paths, bool(weights))
    if weights and "distribution" not in out:
        job.gate["skipped"]["campaign distribution"] = "At least one child errored or lacks an observation"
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
