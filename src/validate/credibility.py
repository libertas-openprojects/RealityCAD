"""Numerical observed spreads only. Keep failed observations outside results."""

import json
from math import isfinite
from pathlib import Path
from hashlib import sha256

PATH = Path(__file__).with_name("policy.json")
POLICY = json.loads(PATH.read_bytes())
HASH = sha256(PATH.read_bytes()).hexdigest()
CONFIDENCE = (
    "Observed numerical spread only. No statistical coverage or physical error "
    "guarantee. Excludes model form, fabrication and load uncertainty."
)


def credibility(regime, benchmark, criticality):
    rule = POLICY["regimes"][regime]
    valid = (
        benchmark.get("name") == rule["benchmark"]
        and benchmark.get("current") is True
        and benchmark.get("passed") is True
        and bool(benchmark.get("job"))
    )
    return dict(
        regime=regime,
        criticality=criticality,
        decision=rule["decision"],
        policy=POLICY["version"],
        policy_hash=HASH,
        source=POLICY["source"],
        evidence=benchmark,
        correlation="uncorrelated pending measurements",
        status="numerically checked" if valid else "insufficient",
        reasons=[] if valid else ["missing current applicable benchmark"],
        confidence=CONFIDENCE,
    )


def report(results, key, value, other, units, method, support):
    results["quantities"][key] = dict(value=value, units=units)
    if other is not None:
        results["uncertainty"][key] = dict(
            lower=min(value, other),
            upper=max(value, other),
            observations=[value, other],
            method=method,
            support=support,
            confidence=CONFIDENCE,
        )


def audit(results, required=()):
    quantities, intervals = results["quantities"], results["uncertainty"]
    bad = {}
    for key in sorted(set(required) | quantities.keys() | intervals.keys()):
        q, u = quantities.get(key), intervals.get(key)
        try:
            lo, hi = u["lower"], u["upper"]
            valid = (
                all(map(isfinite, [lo, hi, q["value"], *u["observations"]]))
                and lo < hi
                and lo <= q["value"] <= hi
                and q["units"]
                and sorted(u["observations"]) == [lo, hi]
                and u["method"] in POLICY["methods"]
                and u["support"]
                and u["confidence"].strip()
            )
        except (KeyError, TypeError, AttributeError):
            valid = False
        if not valid:
            bad[key] = dict(
                quantity=quantities.pop(key, None),
                interval=intervals.pop(key, None),
                reason=f"{key} lacks supported uncertainty or confidence",
            )
    return bad
