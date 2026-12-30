"""Procedure §3. Dependencies are local to each supporting analysis."""

from src.sim.calculix import analyze
from .credibility import POLICY, report, credibility, audit
from .refinement import change, factor, margin_status


def finding(job, check, message, severity="FAIL"):
    job.findings.append(dict(check=check, message=message, severity=severity))


def scan(
    job,
    part,
    case,
    classify,
    lengths,
    benchmark,
    criticality,
    nominated=True,
    retry_length=None,
    allowable=None,
    curvature=12,
):
    fem = job.record["fem"]
    history = fem["history"][case.name] = []
    score = fem["credibility"][case.name] = credibility(
        case.regime, benchmark, criticality
    )
    failures = []
    floor = POLICY["floor"]
    score.update(floor=floor, reference_MPa=case.pressure, allowable_mm=allowable)
    static = case.regime == "static"
    observations = []

    def level(length):
        obs = analyze(job.output, part, case, length, classify, job, curvature)
        observations.append(obs)
        history.append(obs.row)
        job.checkpoint()

    def fail(check, reason):
        failures.append(case.name + " " + reason)
        finding(job, check, failures[-1])

    if score["reasons"] and nominated:
        fail("regression", "missing current applicable benchmark")
    if nominated and len(lengths) < POLICY["levels"]:
        fail("convergence", "requires three mesh levels")
    if static and allowable is None and nominated:
        fail("margin", "missing sourced allowable")
    for length in lengths:
        level(length)
    retry = False
    if nominated and (not static or allowable is not None):
        if factor(observations[-1].value, allowable) < floor:
            retry = True
            finding(
                job,
                "margin",
                case.name + " below floor, finer recheck mandatory",
                "REVIEW_REQUIRED",
            )
            score["shortfall"] = history[-1]["quantity"]
            if retry_length is None:
                retry_length = lengths[-1] * 0.75
            if retry_length >= lengths[-1]:
                fail("margin", "invalid finer recheck")
            else:
                try:
                    level(retry_length)
                except Exception as exc:
                    fail("margin", f"unresolved finer recheck ({exc})")
    if len(history) > 1:
        try:
            delta = change(
                [(o.row["length"], o.row["nodes"], o.value) for o in observations]
            )
            score.update(change=delta, threshold=POLICY["change"])
            if nominated and delta > POLICY["change"]:
                fail("convergence", f"finest change {delta:.4%} exceeds limit")
        except ValueError as exc:
            fail("convergence", str(exc))

    for i, obs in enumerate(observations):
        key = obs.row["quantity"]
        neighbor = observations[i + 1] if i + 1 < len(history) else observations[i - 1]
        support = [obs.row["job"], neighbor.row["job"]]
        results = obs.job.record["results"]
        other = neighbor.value if len(history) > 1 else None
        report(
            results, key, obs.value, other, obs.row["units"], "adjacent mesh", support
        )
        if not static and other is not None:
            report(
                results,
                key + "/critical_MPa",
                case.pressure * obs.value,
                case.pressure * other,
                "MPa",
                "pressure propagation",
                support,
            )
        if other is not None and (not static or allowable is not None):
            if static and other * obs.value <= 0:
                fail("margin", "displacement interval contains zero")
            else:
                report(
                    results,
                    key + "/factor",
                    factor(obs.value, allowable),
                    factor(other, allowable),
                    "1",
                    "margin propagation",
                    support,
                )
        bad = audit(results, [key])
        if bad:
            fem.setdefault("rejected", {}).update(bad)
            for item in bad.values():
                fail("credibility", item["reason"])
        for field in ("quantities", "uncertainty"):
            job.record["results"][field].update(results[field])

    review = False
    if nominated and key + "/factor" in results["quantities"]:
        value = results["quantities"][key + "/factor"]["value"]
        bounds = results["uncertainty"][key + "/factor"]
        status = margin_status(value, [bounds["lower"], bounds["upper"]], floor, retry)
        if status == "FAIL":
            fail("margin", "persistent shortfall below floor")
        elif status == "REVIEW_REQUIRED":
            review = True
            finding(
                job,
                "margin",
                case.name + " floor crossing requires review",
                "REVIEW_REQUIRED",
            )
    if failures or not nominated:
        score.update(
            status="insufficient", reasons=failures or ["indicative exploration"]
        )
    verdict = "FAIL" if failures else "REVIEW_REQUIRED" if review else "PASS"
    for obs in observations:
        obs.job.record["fem"]["history"][case.name] = history
        obs.finish(score, verdict, failures)
    job.checkpoint()
    return verdict
