"""Measured dimensions and exact clearance probes in the assembly frame."""

from .interference import common


def dimension(run, check, feature, measured, expected, tolerance, source, mode="equal"):
    delta = measured - expected
    run.record["results"]["quantities"][feature] = measured
    run.counts["dimensions"] = run.counts.get("dimensions", 0) + 1
    if mode == "minimum":
        failed = delta < -tolerance
    elif mode == "maximum":
        failed = delta > tolerance
    else:
        failed = abs(delta) > tolerance
    if failed:
        run.findings.append(
            dict(
                check=check,
                feature=feature,
                measured_mm=measured,
                expected_mm=expected,
                delta_mm=delta,
                tolerance_mm=tolerance,
                mode=mode,
                source=source,
                message=f"{feature} measured {measured} mm, expected {mode} {expected} mm",
            )
        )


def probe(run, check, feature, shape, parts, threshold, source):
    """Continue through all independent obstructions, even on Boolean errors."""
    for name, part in parts.items():
        run.counts["probes"] = run.counts.get("probes", 0) + 1
        item = dict(
            check=check, parts=[feature, name], threshold_mm3=threshold, source=source
        )
        try:
            overlap = common(shape, part)
        except Exception as exc:
            run.findings.append(
                dict(
                    item,
                    error=True,
                    message=f"{feature} vs {name} unresolved ({type(exc).__name__})",
                )
            )
            continue
        if overlap:
            target = (
                run.findings
                if overlap["volume_mm3"] >= threshold
                else run.record["results"].setdefault("residuals", [])
            )
            target.append(
                dict(
                    item,
                    **overlap,
                    message=f"{name} blocks {feature} by {overlap['volume_mm3']} mm³",
                )
            )
