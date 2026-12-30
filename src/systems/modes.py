"""Audit synchronized observations, including modes reached only in fault runs."""

from operator import ge, gt, le, lt, eq
from src.sim.campaign import lookup
from src.sim.evidence import label
from src.sim.study import check_keys, number

OPS = {"ge": ge, "gt": gt, "le": le, "lt": lt, "eq": eq}


def modes(job, spec):
    check_keys(spec, "source predicates forbidden")
    label(spec["source"])
    studies = job.record["scenario"]["studies"]
    predicates = spec["predicates"]
    if not isinstance(predicates, dict) or not predicates:
        raise ValueError("Provide named operating conditions")
    times = None
    signals = {}
    for name, p in predicates.items():
        label(name)
        check_keys(p, "path op value unit")
        label(p["unit"])
        track, *path = p["path"]
        history = studies[track]["history"]
        grid = [row["time_s"] for row in history]
        if not grid or (times is not None and times != grid):
            raise ValueError("Operating modes require identical nonempty time grids")
        times = grid
        test, threshold = OPS[p["op"]], number(p["value"])
        values = [lookup(row, path) for row in history]
        signals[name] = [
            test(int(v) if type(v) is bool else number(v), threshold) for v in values
        ]
    rules = spec["forbidden"]
    if not isinstance(rules, dict):
        raise ValueError("Expected named forbidden combinations")
    for key, rule in rules.items():
        label(key)
        if (
            not isinstance(rule, dict)
            or not rule
            or not rule.keys() <= predicates.keys()
            or any(type(v) is not bool for v in rule.values())
        ):
            raise ValueError(
                "Use boolean values for known predicates in each forbidden combination"
            )
    visited, transitions, active = {}, [], set()
    previous = None
    for i, t in enumerate(times):
        state = {k: v[i] for k, v in signals.items()}
        key = tuple(state.values())
        if key not in visited:
            visited[key] = dict(index=len(visited), state=state, first_s=t, samples=0)
        row = visited[key]
        row["samples"] += 1
        if previous is not None and previous != row["index"]:
            transitions.append(
                dict(time_s=t, origin=previous, destination=row["index"])
            )
        previous = row["index"]
        now = {k for k, rule in rules.items() if rule.items() <= state.items()}
        for reason in sorted(now - active):
            job.findings.append(
                dict(
                    check="operating mode",
                    state=reason,
                    message=f"{reason} entered at {t:g} s with {rules[reason]}",
                )
            )
        active = now
    job.gate["limits"].append(
        "Operating modes cover computed samples only. Unseen combinations may be "
        "unreachable or untested. Predicate units are supplied labels. No interpolation or formal reachability proof."
    )
    return dict(
        visited=list(visited.values()),
        transitions=transitions,
        unobserved_combinations=2 ** len(predicates) - len(visited),
    )
