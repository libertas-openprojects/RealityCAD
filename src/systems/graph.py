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
            paths.append(dict(origin=visited[0], path=chain, event=policy["top_events"][node]))
        for source, key, target, effect in policy["propagation"]:
            if source == node and target not in visited and {source,target} == set(edges[key][:2]):
                walk(target, visited+[target], chain+[[key, effect, target]])
    for origin in sorted({rule[0] for rule in policy["propagation"]}):
        walk(origin, [origin], [])
    return paths


def compare(job, parts, model, policy):
    edges = physical(parts, policy)
    modes = states(policy)
    report = dict(physical=edges, states=modes, paths=propagation(edges, policy))
    job.record["systems"] = report
    job.counts.update(interfaces=len(edges), modes=len(modes), paths=len(report["paths"]))
    job.gate["limits"].append(policy["source"])
    job.gate["limits"].append("Static clearance references and declared state coverage only. "
                              "No dynamic reachability or measured fault rates.")
    job.gate["skipped"]["unmodeled interfaces"] = "STEP cannot identify all wiring, media or hidden dependencies"

    def fail(check, key, reason, state=None):
        job.findings.append(dict(check=check, interface=key, state=state,
                                 message=f"{key} {state or ''} {reason}".strip()))

    for key, rule in policy["evidence"].items():
        actual = model.get("conditions", {}).get(key, {})
        if "qualified" in rule and actual.get("regime") not in rule["qualified"]:
            fail("applicability", key, "operating regime outside qualified evidence")
        if "unit" in rule and actual.get("unit") != rule["unit"]:
            fail("units", key, f"expected {rule['unit']}, received {actual.get('unit')}")
        if "before" in rule:
            events = actual.get("events", [])
            first, second = rule["before"]
            if (not isinstance(events, list) or events.count(first) != 1 or
                    events.count(second) != 1 or events.index(first) >= events.index(second)):
                fail("ordering", key, f"{first} required before {second}")

    for layer in ("agent", "simulation"):
        declared = model[layer]
        for key in sorted(edges.keys() | declared.keys()):
            if declared.get(key) != edges.get(key) or key not in edges:
                fail("interface", key, f"{layer} disagrees with physical contract {edges.get(key)}")
    for mode in modes:
        coverage = model["states"].get(mode)
        if coverage is None:
            fail("mode", "assembly", "combination absent from analysis", mode)
            continue
        for key, (a,b,domain,check) in edges.items():
            if domain not in policy["domains"] or a not in parts or b not in parts:
                fail("interface", key, "unknown domain or endpoint", mode)
            if coverage.get(key) != check or check not in job.gate["checks_run"]:
                fail("clearance", key, f"{a} to {b} missing {check} clearance model", mode)
    for extra in sorted(set(model["states"])-set(modes)):
        fail("mode", "assembly", "unrecognized combination", extra)


def inspect(job, parts, path):
    with job.stage("interfaces and systems"):
        compare(job, parts, read_input(job.record, path), read_input(job.record, POLICY))
