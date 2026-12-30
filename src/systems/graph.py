"""Enumerate observed solid contacts and separately declared design interfaces."""

from itertools import product
from pathlib import Path

from src.provenance.manifest import read_input

POLICY = Path(__file__).with_name("ol.json")


def states(policy):
    return ["/".join(values) for values in product(*policy["axes"].values())]


def physical(parts, policy):
    from OCP.Precision import Precision
    from src.cad.interference import candidates

    edges = dict(policy["interfaces"])
    names = sorted(parts)
    for i, j in candidates([parts[n] for n in names]):
        a, b = names[i], names[j]
        if parts[a].distance_to(parts[b]) <= Precision.Confusion_s():
            edges[f"contact/{a}/{b}"] = [a, b, "mechanical", "interference"]
    return edges


def propagation(edges, policy):
    """Enumerate simple directed failure paths, preserving convergent branches."""
    paths = []

    def walk(node, visited, chain):
        if chain and node in policy["top_events"]:
            paths.append(
                dict(origin=visited[0], path=chain, event=policy["top_events"][node])
            )
        for source, key, target, effect in policy["propagation"]:
            if (
                source == node
                and target not in visited
                and {source, target} == set(edges[key][:2])
            ):
                walk(target, visited + [target], chain + [[key, effect, target]])

    for origin in sorted({rule[0] for rule in policy["propagation"]}):
        walk(origin, [origin], [])
    return paths


def compare(job, parts, model, policy):
    edges = physical(parts, policy)
    modes = states(policy)
    report = dict(physical=edges, states=modes, paths=propagation(edges, policy))
    job.record["systems"] = report
    job.counts.update(
        interfaces=len(edges), modes=len(modes), paths=len(report["paths"])
    )
    job.gate["limits"].append(policy["source"])
    job.gate["limits"].append(
        "Static clearance references and declared state coverage only. "
        "No dynamic reachability or measured fault rates."
    )
    job.gate["skipped"]["unmodeled interfaces"] = (
        "STEP cannot identify all wiring, media or hidden dependencies"
    )

    def fail(check, key, reason, state=None):
        job.findings.append(
            dict(
                check=check,
                interface=key,
                state=state,
                message=f"{key} {state or ''} {reason}".strip(),
            )
        )

    for key, rule in policy["evidence"].items():
        actual = model.get("conditions", {}).get(key, {})
        if "qualified" in rule and actual.get("regime") not in rule["qualified"]:
            fail("applicability", key, "operating regime outside qualified evidence")
        if "unit" in rule and actual.get("unit") != rule["unit"]:
            fail(
                "units", key, f"expected {rule['unit']}, received {actual.get('unit')}"
            )
        if "before" in rule:
            events = actual.get("events", [])
            first, second = rule["before"]
            if (
                not isinstance(events, list)
                or events.count(first) != 1
                or events.count(second) != 1
                or events.index(first) >= events.index(second)
            ):
                fail("ordering", key, f"{first} required before {second}")

    for layer in ("agent", "simulation"):
        declared = model[layer]
        for key in sorted(edges.keys() | declared.keys()):
            if declared.get(key) != edges.get(key) or key not in edges:
                fail(
                    "interface",
                    key,
                    f"{layer} disagrees with physical contract {edges.get(key)}",
                )
    for mode in modes:
        coverage = model["states"].get(mode)
        if coverage is None:
            fail("mode", "assembly", "combination absent from analysis", mode)
            continue
        for key, (a, b, domain, check) in edges.items():
            if domain not in policy["domains"] or a not in parts or b not in parts:
                fail("interface", key, "unknown domain or endpoint", mode)
            if coverage.get(key) != check or check not in job.gate["checks_run"]:
                fail(
                    "clearance",
                    key,
                    f"{a} to {b} missing {check} clearance model",
                    mode,
                )
    for extra in sorted(set(model["states"]) - set(modes)):
        fail("mode", "assembly", "unrecognized combination", extra)


def inspect(job, parts, path):
    with job.stage("interfaces and systems"):
        compare(
            job, parts, read_input(job.record, path), read_input(job.record, POLICY)
        )


def triggered(job, spec):
    """Trace possible consequences only from failures on named components."""
    from src.sim.study import check_keys
    from src.sim.evidence import label

    check_keys(spec, "links top_events")
    if (
        not spec["links"]
        or not isinstance(spec["top_events"], dict)
        or not spec["top_events"]
    ):
        raise ValueError(
            "Provide directed links and at least one potential consequence"
        )
    edges, rules = {}, []
    domains = read_input(job.record, POLICY)["domains"]
    for row in spec["links"]:
        check_keys(row, "id source target domain effect")
        key, a, b = row["id"], row["source"], row["target"]
        if (
            key in edges
            or a not in job.parts
            or b not in job.parts
            or a == b
            or row["domain"] not in domains
        ):
            raise ValueError(
                "Expected distinct existing parts, a known domain and a unique link ID"
            )
        if hasattr(job, "interfaces") and job.interfaces.get(key) != [
            a,
            b,
            row["domain"],
        ]:
            job.findings.append(
                dict(
                    check="interface",
                    interface=key,
                    message=f"{key} failure path lacks a matching directed interface",
                )
            )
            continue
        edges[label(key)] = [a, b, row["domain"]]
        rules.append([a, key, b, label(row["effect"])])
    for part, event in spec["top_events"].items():
        if part not in job.parts:
            raise ValueError(f"Unknown affected part {part}")
        label(event)
    paths = propagation(edges, dict(propagation=rules, top_events=spec["top_events"]))
    reached = {p["path"][-1][2] for p in paths}
    for target in sorted(spec["top_events"].keys() - reached):
        job.findings.append(
            dict(
                check="propagation",
                message=(
                    f"No directed path reaches {target} ({spec['top_events'][target]})"
                ),
            )
        )
    return trace_findings(job, paths)


def trace_findings(job, paths):
    job.gate["limits"].append(
        "Failure paths are conditional hypotheses from declared links. "
        "Only the initiating finding was observed. No downstream physics inferred."
    )
    active = []
    for path in paths:
        indices = [
            i
            for i, f in enumerate(job.findings)
            if not f.get("error")
            and f.get("severity", "FAIL") == "FAIL"
            and path["origin"] in f.get("parts", [])
        ]
        if indices:
            active.append(dict(**path, finding_indices=indices))
            job.findings.append(
                dict(
                    check="propagation",
                    severity="REVIEW_REQUIRED",
                    message=f"Possible consequence from {path['origin']} via "
                    + " → ".join(step[0] for step in path["path"])
                    + f": {path['event']}",
                )
            )
    return dict(possible_paths=len(paths), triggered=active)


def inventory(job, spec):
    """Compare independent declarations with the inventory and actual STEP contacts."""
    from src.sim.study import check_keys
    from src.sim.evidence import label

    check_keys(spec, "physical agent simulation source", "components")
    source = label(spec["source"])
    domains = read_input(job.record, POLICY)["domains"]
    if any(
        not isinstance(spec[key], dict) for key in ("physical", "agent", "simulation")
    ):
        raise ValueError(
            "Interface layers must map interface IDs to [from, to, domain]"
        )
    observed = physical(job.parts, {"interfaces": {}})
    edges = dict(spec["physical"])
    for key in edges:
        if label(key).startswith("contact/"):
            raise ValueError("contact/ IDs are reserved for measured STEP contacts")
    if "components" in spec:
        from .components import discover

        job.components = discover(job, spec["components"], domains, edges)
    edges.update({k: edge[:3] for k, edge in observed.items()})
    matched = {}
    for key in sorted(edges.keys() | spec["agent"].keys() | spec["simulation"].keys()):
        edge = edges.get(key)
        problems = []
        if not (
            isinstance(edge, list)
            and len(edge) == 3
            and all(isinstance(s, str) for s in edge)
            and edge[0] in job.parts
            and edge[1] in job.parts
            and edge[0] != edge[1]
            and edge[2] in domains
        ):
            problems.append(f"missing or invalid physical endpoints/domain {edge}")
        for layer in ("agent", "simulation"):
            if key not in spec[layer] or spec[layer][key] != edge:
                problems.append(f"{layer} has {spec[layer].get(key)}, expected {edge}")
        if problems:
            job.findings.append(
                dict(
                    check="interface",
                    interface=key,
                    message=f"{key} — " + ", ".join(problems),
                )
            )
        else:
            matched[key] = edge
    job.gate["skipped"].pop("interfaces and systems", None)
    job.gate["skipped"]["hidden interfaces"] = (
        "Only STEP contact is inferred. Other domains require supplied evidence."
    )
    job.gate["limits"].append(
        "Static contact and declared interface agreement only. No mode or reachability proof."
    )
    job.counts["matched_interfaces"] = len(matched)
    job.interfaces = matched
    result = dict(
        physical=edges, observed=list(observed), matched=matched, source=source
    )
    if "components" in spec:
        result["components"] = job.components
    return result
