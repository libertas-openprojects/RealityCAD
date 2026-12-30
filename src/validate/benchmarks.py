from math import pi
import build123d as cad
from src.sim.calculix import Case, analyze
from src.sim.calculix.faces import boundary, nodes
from src.sim.calculix.models import Sets
from .credibility import POLICY, report, credibility


def benchmark(output, name="Euler", parent=None):
    spec = POLICY[name]
    w, h = spec["width"], spec["height"]
    column = cad.Box(w, w, h, align=(cad.Align.CENTER, cad.Align.CENTER, cad.Align.MIN))
    regime = "buckling" if name == "Euler" else "static"
    case = Case(
        name,
        regime,
        spec["E"],
        spec["nu"],
        spec["pressure"],
        spec["nev"],
        point=(w / 2, w / 2, h),
    )

    def classify(model, case):
        tip = [
            (e, s) for e, s, p, n in boundary(model) if p[2] > h - 1e-6 and n[2] > 0.9
        ]
        base = nodes(model, lambda x, y, z: abs(z) < 1e-9)
        (probe,) = nodes(model, lambda *p: p == case.point)
        return Sets(base, tip, {"tip": len(tip)}, probe)

    obs = analyze(output, column, case, spec["length"], classify, parent)
    target = (
        pi**2 * case.E * w**4 / 12 / (2 * h) ** 2 / (case.pressure * w * w)
        if name == "Euler"
        else -case.pressure * h / case.E
    )
    deviation = (obs.value - target) / abs(target)
    passed = abs(deviation) <= spec["threshold"]
    key = obs.row["quantity"]
    evidence = dict(
        name=name,
        current=True,
        job=obs.row["job"],
        target=target,
        quantity=key,
        deviation=deviation,
        passed=passed,
        specification=spec,
    )
    score = credibility(regime, evidence, "pipeline verification")
    record = obs.job.record
    report(
        record["results"],
        key,
        obs.value,
        target,
        obs.row["units"],
        "analytic comparison",
        [obs.row["job"], spec["source"]],
    )
    verdict = obs.finish(
        score, "PASS" if passed else "FAIL", [] if passed else [name + " regression"]
    )
    evidence["passed"] = verdict == "PASS"
    if parent:
        fem = parent.record["fem"]
        fem["history"][name] = [obs.row]
        fem["credibility"][name] = score
        for field in ("quantities", "uncertainty"):
            parent.record["results"][field].update(record["results"][field])
        parent.checkpoint()
    return evidence
