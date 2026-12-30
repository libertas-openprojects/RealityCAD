"""Enumerate operating points and injected faults through the complete scenario gate."""

from copy import deepcopy
from decimal import Decimal
from itertools import product, combinations as subsets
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


def summarize_cases(out, nominal, paths, weighted, paired=False):
    cases = out["cases"]
    baseline = next((row for row in cases if row["inputs"] == nominal), None)
    if baseline:
        out["baseline_case"] = baseline["index"]
    if not out["complete"] or any(row["verdict"] == "ERROR" for row in cases):
        return
    if not paired and baseline and baseline["verdict"] in ("PASS", "REVIEW_REQUIRED"):
        failures = []
        for row in cases:
            if row["verdict"] == "FAIL":
                changes = frozenset(
                    (i, value)
                    for i, value in enumerate(row["inputs"])
                    if value != nominal[i]
                )
                failures.append((changes, row["index"]))
        minimal = []
        for changes, index in sorted(failures, key=lambda pair: len(pair[0])):
            if not any(previous < changes for previous, _ in minimal):
                minimal.append((changes, index))
        out["minimal_failures"] = [
            dict(
                case=index,
                changes=[
                    dict(path=paths[i], before=nominal[i], after=value)
                    for i, value in sorted(changes)
                ],
            )
            for changes, index in minimal
        ]
    if weighted:
        mean = fsum(row["probability"] * row["value"] for row in cases)
        variance = fsum(
            row["probability"] * (row["value"] - mean) ** 2 for row in cases
        )
        out["distribution"] = dict(
            mean=mean,
            standard_deviation=sqrt(variance),
            verdict_probability={
                v: fsum(row["probability"] for row in cases if row["verdict"] == v)
                for v in ("PASS", "FAIL", "REVIEW_REQUIRED")
            },
        )


def fault_cases(base, scan):
    """Enumerate all subsets up to the requested order, then independent onset times."""
    check_keys(scan, "families max_faults", "onsets")
    families = scan["families"]
    if (
        not isinstance(families, list)
        or not families
        or len(set(families)) != len(families)
        or set(families)
        - {"sensor_freeze", "power_loss", "pump_off", "connector_release"}
    ):
        raise ValueError("Choose distinct supported fault families")
    paths, grids = [], []

    def add(prefix, field):
        if field in lookup(base, prefix):
            raise ValueError(
                "Start a fault scan without pre-existing faults on scanned inputs"
            )
        model = base[prefix[0]]
        steps = model["steps"]
        if type(steps) is not int or steps < 1:
            raise ValueError("Invalid fault scan step count")
        paths.append([*prefix, field])
        grids.append((model["dt_s"], steps))

    for family in families:
        start = len(paths)
        if family == "sensor_freeze":
            for name, block in base["mechanism"]["signals"]["blocks"].items():
                if block["kind"] == "sensor":
                    add(["mechanism", "signals", "blocks", name], "freeze_step")
        if family == "connector_release":
            for key in ("links", "bonds"):
                for i in range(len(base["mechanism"].get(key, []))):
                    add(["mechanism", key, i], "release_step")
        if family == "power_loss":
            add(["mechanism"], "power_loss_step")
        if family == "pump_off":
            if base.get("mechanism", {}).get("piston", {}).get("pump_m3_s", 0) > 0:
                add(["mechanism", "piston"], "pump_off_step")
            for name, node in base.get("vacuum", {}).get("nodes", {}).items():
                if number(node.get("pump_m3_s", 0)) > 0 or any(
                    number(s) > 0 for _, s in node.get("pump_curve", [])
                ):
                    add(["vacuum", "nodes", name], "pump_off_step")
        if len(paths) == start:
            raise ValueError(f"No targets for {family}")
    order = scan["max_faults"]
    if type(order) is not int or not 1 <= order <= len(paths):
        raise ValueError("Invalid number of simultaneous faults")
    if len(set(grids)) != 1:
        raise ValueError("Fault combinations require matching time grids")
    dt, steps = grids[0]
    onsets = scan.get("onsets", range(steps))
    if (
        not isinstance(onsets, (list, range))
        or not onsets
        or any(type(k) is not int or not 0 <= k < steps for k in onsets)
        or len(set(onsets)) != len(onsets)
    ):
        raise ValueError("Select distinct fault onset steps before the final sample")
    nominal = [None] * len(paths)

    def cases():
        yield tuple(nominal)
        for size in range(1, order + 1):
            for indices in subsets(range(len(paths)), size):
                for times in product(onsets, repeat=size):
                    values = list(nominal)
                    for i, k in zip(indices, times, strict=True):
                        values[i] = k
                    yield tuple(values)

    return paths, nominal, cases(), dt


def campaign(job, options):
    from src.gate.runner import run

    check_keys(
        options,
        "observe source",
        "measurement axes scan_sensor_freezes fault_scan joint_weights holdout calibration metrics",
    )
    if "calibration" in options and options.keys() & {"measurement", "holdout"}:
        raise ValueError("Choose single measurement or multi-point calibration")
    if len(options.keys() & {"axes", "scan_sensor_freezes", "fault_scan"}) != 1:
        raise ValueError("Choose axes, scan_sensor_freezes or fault_scan")
    if "scan_sensor_freezes" in options and options["scan_sensor_freezes"] is not True:
        raise ValueError("Expected scan_sensor_freezes=true")
    scanning = "axes" not in options
    label(options["source"])
    record = job.record
    base = deepcopy(record["scenario"]["request"])
    del base["campaign"]
    axes = options.get("axes", [])
    paired = "joint_weights" in options
    if scanning and paired:
        raise ValueError("Joint weights require axes")
    paths, choices, nominal, weights = [], [], [], []
    for axis in axes:
        check_keys(axis, "path", "values deviations weights")
        path = axis["path"]
        old = lookup(base, path)
        if (
            path[0] in ("version", "model_sha256", "interfaces", "static", "clock")
            or path in paths
        ):
            raise ValueError("Choose distinct physical input fields")
        number(old)
        if ("values" in axis) == ("deviations" in axis):
            raise ValueError("Choose absolute values or signed deviations")
        if "deviations" in axis:
            low, high = (number(v) for v in axis["deviations"])
            if not low <= 0 <= high or low == high:
                raise ValueError("Deviation bounds must bracket the nominal input")
            values = [
                number(float(Decimal(str(old)) + Decimal(str(offset))))
                for offset in sorted({low, 0, high})
            ]
            job.gate["limits"].append(
                f"{path} evaluated at bounds and nominal only. "
                "Intermediate extrema and changes to STEP geometry are not evaluated."
            )
        else:
            values = [number(value) for value in axis["values"]]
        if not values:
            raise ValueError("Empty sweep axis")
        if not paired and len(set(values)) != len(values):
            raise ValueError("Repeated sweep value")
        if "weights" in axis:
            raw = [number(w, positive=True) for w in axis["weights"]]
            if len(raw) != len(values):
                raise ValueError("Provide one positive weight per value")
            total = fsum(raw)
            weights.append(dict(zip(values, (w / total for w in raw), strict=True)))
        nominal.append(old)
        paths.append(path)
        choices.append(values)
    if scanning:
        scan = options.get("fault_scan", dict(families=["sensor_freeze"], max_faults=1))
        paths, nominal, combinations, dt = fault_cases(base, scan)
        job.gate["limits"].append(
            f"Discrete faults {scan['families']} up to order {scan['max_faults']}. "
            "Only selected onset samples. Null denotes an unmodified input. No between-step injections."
        )
    elif not paths:
        raise ValueError("Specify at least one sweep axis")
    elif paired:
        if weights or any("deviations" in axis for axis in axes):
            raise ValueError(
                "Joint samples require explicit values and only joint weights"
            )
        raw = [number(v, positive=True) for v in options["joint_weights"]]
        if not raw or any(len(axis) != len(raw) for axis in choices):
            raise ValueError(
                "One weight and one value per input required for each joint sample"
            )
        total = fsum(raw)
        probabilities = [v / total for v in raw]
        combinations = zip(*choices, strict=True)
        job.gate["limits"].append(
            "Paired input samples with supplied joint weights. No independent "
            "axis effects, minimal fault sets or coverage outside supplied combinations."
        )
    else:
        combinations = product(*choices)
    if weights and len(weights) != len(paths):
        raise ValueError("Supply weights for every axis or none")
    if weights:
        job.gate["limits"].append(
            "Independent discrete inputs with normalized user weights. "
            "Probabilities describe model verdicts only. No allowance for model error or unlisted inputs."
        )
    job.gate["limits"].append(
        "Minimal failures compare tested input substitutions to the original case. "
        "Review is unresolved. A change set does not establish physical causality."
    )
    metrics = options.get("metrics", {})
    if not isinstance(metrics, dict):
        raise ValueError("Metrics must map names to output definitions")
    for name, metric in metrics.items():
        label(name)
        check_keys(metric, "observe unit", "minimum maximum")
        label(metric["unit"])
        for bound in ("minimum", "maximum"):
            if bound in metric:
                number(metric[bound])
        if (
            "minimum" in metric
            and "maximum" in metric
            and metric["minimum"] > metric["maximum"]
        ):
            raise ValueError("Reversed metric limits")
    observed = options["observe"]
    measurement = options.get("measurement")
    if measurement is not None:
        check_keys(measurement, "value uncertainty source")
        label(measurement["source"])
        target = number(measurement["value"])
        uncertainty = number(measurement["uncertainty"], positive=True)
    holdout = options.get("holdout")
    if "holdout" in options:
        check_keys(holdout, "observe source value uncertainty")
        label(holdout["source"])
        number(holdout["value"])
        number(holdout["uncertainty"], positive=True)
        if measurement is None or holdout["observe"] == observed:
            raise ValueError(
                "Holdout needs a fitting measurement and a separate output"
            )
        job.gate["limits"].append(
            "Holdout comparison uses the closest sampled fit. "
            "Measurement independence and provenance require external confirmation."
        )
    root = Path(job.output) / record["run_id"] / "campaign"
    root.mkdir(parents=True)
    declarations = root / "declarations.json"
    declarations.write_text(
        json.dumps(
            dict(
                record["inputs"]["parameters"], design_version=record["design_version"]
            ),
            allow_nan=False,
        )
    )
    if hasattr(job, "interface_input"):
        base["interfaces"] = job.interface_input
    cases = []
    job.gate["limits"].append(
        "Finite campaign. Sampled range only. Measurement residuals use the "
        "declared units of the selected output. Best fit is in-sample, without independent validation."
    )
    for i, values in enumerate(combinations):
        spec = deepcopy(base)
        for path, value in zip(paths, values, strict=True):
            if scanning and value is None:
                continue
            obj = lookup(spec, path[:-1]) if len(path) > 1 else spec
            obj[path[-1]] = value
        variant = root / f"case-{i}.json"
        variant.write_text(json.dumps(spec, allow_nan=False))
        manifest, gate = run(
            record["inputs"]["model_files"][0],
            root,
            contract=record["contract"],
            declarations=declarations,
            scenario=variant,
        )
        child = json.loads(manifest.read_text())
        case = dict(
            index=i,
            inputs=list(values),
            verdict=gate["verdict"],
            manifest=str(manifest),
            sha256=job.fingerprint(manifest),
            run_id=child["run_id"],
        )
        modes = child.get("scenario", {}).get("studies", {}).get("modes")
        if modes is not None:
            case["visited_modes"] = [row["state"] for row in modes["visited"]]
        if scanning:
            motion = child.get("scenario", {}).get("studies", {}).get("mechanism", {})
            case["injections"] = [
                dict(path=p, step=k, time_s=k * dt)
                for p, k in zip(paths, values, strict=True)
                if k is not None
            ]
            case["events"] = list(motion.get("events", []))
            vacuum = child.get("scenario", {}).get("studies", {}).get("vacuum")
            if vacuum:
                for fault in case["injections"]:
                    if fault["path"][0] == "vacuum":
                        node = fault["path"][2]
                        case["events"].append(
                            dict(
                                step=fault["step"],
                                time_s=fault["time_s"],
                                cause=f"{node} pump shutdown",
                                effect="zero pumping speed",
                                affected=[node],
                            )
                        )
            case["events"].sort(key=lambda event: event["time_s"])
            case["failed_checks"] = sorted(
                {
                    f["check"]
                    for f in child["findings"]
                    if f.get("severity") != "REVIEW_REQUIRED"
                }
            )
        if paired or weights:
            case["probability"] = (
                probabilities[i]
                if paired
                else prod(w[v] for w, v in zip(weights, values, strict=True))
            )
            if not case["probability"]:
                raise ValueError("Case probability underflow")
        cases.append(case)
        for finding in child["findings"]:
            if finding.get("severity") != "REVIEW_REQUIRED":
                job.findings.append(
                    dict(
                        finding,
                        child=child["run_id"],
                        message=f"Case {i} {values} · " + finding["message"],
                    )
                )
        if gate["verdict"] in ("FAIL", "ERROR") and not child["findings"]:
            job.findings.append(
                dict(
                    check="campaign",
                    severity=gate["verdict"],
                    child=child["run_id"],
                    message=f"Case {i} {values} · " + " ".join(gate["failures"]),
                )
            )
        try:
            case["value"] = number(lookup(child["scenario"]["studies"], observed))
        except (KeyError, ValueError, TypeError, IndexError):
            job.gate["skipped"][f"case {i} observation"] = (
                "Quantity unavailable from child study"
            )
            job.findings.append(
                dict(
                    check="campaign",
                    severity="ERROR",
                    child=child["run_id"],
                    message=f"Case {i} has no numeric observation at {observed}",
                )
            )
            continue
        if metrics:
            case["metrics"] = {}
            for name, m in metrics.items():
                try:
                    value = number(lookup(child["scenario"]["studies"], m["observe"]))
                except (KeyError, ValueError, TypeError, IndexError):
                    case.setdefault("simulation_verdict", case["verdict"])
                    if case["verdict"] != "FAIL":
                        case["verdict"] = "ERROR"
                    job.findings.append(
                        dict(
                            check="campaign metric",
                            severity="ERROR",
                            child=child["run_id"],
                            message=f"Case {i} missing {name} at {m['observe']}",
                        )
                    )
                    continue
                case["metrics"][name] = value
                if value < m.get("minimum", value) or value > m.get("maximum", value):
                    case.setdefault("simulation_verdict", case["verdict"])
                    case["verdict"] = "FAIL"
                    job.findings.append(
                        dict(
                            check="campaign metric",
                            child=child["run_id"],
                            message=f"Case {i} {name} = {value:g} {m['unit']} outside limits "
                            f"[{m.get('minimum', 'open')}, {m.get('maximum', 'open')}] at {values}",
                        )
                    )
        if measurement is not None:
            case["residual"] = case["value"] - target
            case["within_measurement"] = abs(case["residual"]) <= uncertainty
    valid = [case for case in cases if "value" in case]
    complete = len(valid) == len(cases) and all(
        row.get("simulation_verdict", row["verdict"]) != "ERROR"
        and metrics.keys() <= row.get("metrics", {}).keys()
        for row in cases
    )
    out = dict(cases=cases, paths=paths, observed=observed, complete=complete)
    summarize_cases(out, nominal, paths, paired or bool(weights), paired)
    if "modes" in base:
        states = {}
        for case in cases:
            for state in case.get("visited_modes", []):
                states.setdefault(
                    tuple(sorted(state.items())), dict(state=state, cases=[])
                )["cases"].append(case["index"])
        out["mode_coverage"] = dict(
            visited=list(states.values()),
            complete=all(
                "visited_modes" in row and row["verdict"] != "ERROR" for row in cases
            ),
            unobserved_combinations=2 ** len(base["modes"]["predicates"]) - len(states),
        )
    if (paired or weights) and "distribution" not in out:
        job.gate["skipped"]["campaign distribution"] = (
            "At least one child errored or lacks an observation"
        )
    if valid:
        out["observed_range"] = [
            func(row["value"] for row in valid) for func in (min, max)
        ]
        if measurement is not None:
            out["closest_case"] = min(valid, key=lambda row: abs(row["residual"]))[
                "index"
            ]
            if not any(row["within_measurement"] for row in valid):
                job.findings.append(
                    dict(
                        check="correlation",
                        message="No sampled result within supplied measurement interval",
                    )
                )
        if holdout is not None:
            if not out["complete"] or any(c["verdict"] == "ERROR" for c in cases):
                job.gate["skipped"]["holdout"] = "Incomplete fitting campaign"
            else:
                selected = cases[out["closest_case"]]
                manifest = Path(selected["manifest"])
                if job.fingerprint(manifest) != selected["sha256"]:
                    raise ValueError("Selected child manifest changed")
                results = json.loads(manifest.read_text())["scenario"]["studies"]
                prediction = number(lookup(results, holdout["observe"]))
                residual = prediction - holdout["value"]
                match = abs(residual) <= holdout["uncertainty"]
                out["holdout"] = dict(
                    case=selected["index"],
                    prediction=prediction,
                    residual=residual,
                    within_measurement=match,
                )
                if not match:
                    job.findings.append(
                        dict(
                            check="holdout",
                            child=selected["run_id"],
                            message=f"Case {selected['index']} holdout residual {residual:g} exceeds supplied interval",
                        )
                    )
        out["effects"] = []
        for index, path in enumerate([] if paired else paths):
            groups = {}
            for row in valid:
                inputs = row["inputs"]
                key = tuple(inputs[:index] + inputs[index + 1 :])
                groups.setdefault(key, []).append(row["value"])
            out["effects"].append(
                dict(
                    path=path,
                    largest_observed_change=max(
                        max(group) - min(group) for group in groups.values()
                    ),
                )
            )
    if metrics:
        out["envelopes"] = envelopes = {}
        job.gate["limits"].append(
            "Metric intervals cover evaluated cases only. Weights describe the declared "
            "input distribution. No extrapolation, confidence level or model error bound. Verify units."
        )
        for name, metric in metrics.items():
            if not complete:
                job.gate["skipped"]["metric " + name] = (
                    "Incomplete cases. No interval inferred."
                )
                continue
            values = [row["metrics"][name] for row in cases]
            low, high = min(values), max(values)
            entry = envelopes[name] = dict(
                unit=metric["unit"],
                observed=[low, high],
                low_cases=[i for i, v in enumerate(values) if v == low],
                high_cases=[i for i, v in enumerate(values) if v == high],
            )
            if paired or weights:
                mean = fsum(row["probability"] * v for row, v in zip(cases, values))
                entry.update(
                    mean=mean,
                    standard_deviation=sqrt(
                        fsum(
                            row["probability"] * (v - mean) ** 2
                            for row, v in zip(cases, values)
                        )
                    ),
                )
        job.record["results"]["uncertainty"]["sampled_metrics"] = dict(
            method="Finite input cases only. No calibrated error bound.",
            outputs=envelopes,
        )
    job.counts["campaign_cases"] = len(cases)
    if "calibration" in options:
        calibration(job, out, options["calibration"])
    return out


def calibration(job, out, config):
    """Fit only on training outputs. Open holdout predictions after selection."""
    csv_input = "csv" in config
    if csv_input:
        from .readings import parse

        config = parse(config)
    check_keys(config, "fit validation")
    seen = []
    for group in ("fit", "validation"):
        if not isinstance(config[group], list) or not config[group]:
            raise ValueError(f"Provide {group} measurements")
        for item in config[group]:
            check_keys(
                item,
                "observe source value uncertainty unit"
                + (" time_s" if csv_input else ""),
            )
            label(item["source"])
            label(item["unit"])
            number(item["value"])
            number(item["uncertainty"], positive=True)
            if item["observe"] in seen:
                raise ValueError(
                    "Duplicate or overlapping calibration and validation paths"
                )
            seen.append(item["observe"])
    cases = out["cases"]
    if not out["complete"] or any(row["verdict"] == "ERROR" for row in cases):
        job.gate["skipped"]["calibration"] = "At least one campaign case is incomplete"
        return
    job.gate["limits"].append(
        "Finite sampled calibration by RMS residual normalized to supplied uncertainties. "
        "No interpolation, covariance correction or claim of experimental independence. Verify sources and units."
    )

    def compare(row, group):
        path = Path(row["manifest"])
        if job.fingerprint(path) != row["sha256"]:
            raise ValueError("Calibration child manifest changed")
        scenario = json.loads(path.read_text())["scenario"]
        studies = scenario["studies"]
        comparisons = []
        for m in config[group]:
            if csv_input:
                sample = lookup(studies, m["observe"][:-1])
                dt = scenario["request"]["transient"]["dt_s"]
                index = m["observe"][2]
                if sample["time_s"] != index * dt or Decimal(
                    str(m["time_s"])
                ) != index * Decimal(str(dt)):
                    raise ValueError(
                        f"CSV timestamp differs from transient sample {m['observe'][2]}"
                    )
            value = number(lookup(studies, m["observe"]))
            delta = value - m["value"]
            comparisons.append(
                dict(
                    **m,
                    prediction=value,
                    residual=delta,
                    normalized=delta / m["uncertainty"],
                    within=abs(delta) <= m["uncertainty"],
                )
            )
        return comparisons

    for row in cases:
        row["fit"] = compare(row, "fit")
        row["fit_rms"] = sqrt(
            fsum(v["normalized"] ** 2 for v in row["fit"]) / len(row["fit"])
        )
    score = min(row["fit_rms"] for row in cases)
    best = [row for row in cases if row["fit_rms"] == score]
    out["calibration"] = dict(
        best_cases=[row["index"] for row in best], normalized_rms=score
    )
    if len(best) > 1:
        job.findings.append(
            dict(
                check="calibration",
                severity="REVIEW_REQUIRED",
                message="Multiple cases tied on training measurements. All were checked independently.",
            )
        )
    for row in best:
        row["validation"] = compare(row, "validation")
        for group in ("fit", "validation"):
            for item in row[group]:
                if not item["within"]:
                    job.findings.append(
                        dict(
                            check="calibration " + group,
                            child=row["run_id"],
                            message=f"Case {row['index']} {group} residual at {item['observe']} "
                            f"{item['residual']:g} {item['unit']} outside measurement interval",
                        )
                    )
