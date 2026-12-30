"""Structural request contract for the verified local OL-000-001 chamber."""

from math import isfinite
from src.provenance.manifest import read_input
from src.validate.credibility import POLICY, PATH, audit
from src.validate.verification import scan, finding
from src.validate.benchmarks import benchmark
from src.validate.geometry import check_solid
from src.sim.calculix import Case
from src.sim.calculix.analysis import LIMITS
from .contracts.ol_000_001_fem import selected_chamber, classify, params


def positive(x):
    return type(x) in (float, int) and isfinite(x) and x > 0


def validate(spec, digest):
    fields = {
        "revision",
        "author",
        "criticality",
        "solid",
        "frame",
        "step_sha256",
        "cases",
    }
    if (
        not isinstance(spec, dict)
        or set(spec) != fields
        or not all(
            isinstance(spec[k], str) and spec[k].strip() for k in fields - {"cases"}
        )
    ):
        raise ValueError("Incomplete or unsupported structural request")
    if (spec["solid"], spec["frame"], spec["step_sha256"]) != (
        "ll_chamber",
        "local-mm",
        digest,
    ):
        raise ValueError("Unverified chamber, frame or STEP digest")
    names = set(POLICY["regimes"][r]["benchmark"] for r in POLICY["regimes"])
    if not isinstance(spec["cases"], list) or not spec["cases"]:
        raise ValueError("Missing supporting cases")
    for item in spec["cases"]:
        name, regime, levels = item["name"], item["regime"], item["lengths_mm"]
        if (
            not name.isidentifier()
            or name in names
            or regime not in ("buckling", "static")
        ):
            raise ValueError("Invalid case identity or regime")
        names.add(name)
        if (
            not isinstance(levels, list)
            or not levels
            or not all(map(positive, levels))
            or any(a <= b for a, b in zip(levels, levels[1:]))
        ):
            raise ValueError("Invalid refinement schedule")
        allowed = {"name", "regime", "lengths_mm", "pressure_MPa"}
        if not positive(item.get("pressure_MPa", params.ATMOSPHERE_MPA)):
            raise ValueError("Invalid pressure")
        if regime == "static":
            allowed.update(
                ("point_mm", "component", "location", "allowable_mm", "source")
            )
            if (
                not item["location"].strip()
                or len(item["point_mm"]) != 3
                or not all(map(isfinite, item["point_mm"]))
                or item["component"] not in (1, 2, 3)
            ):
                raise ValueError("Invalid physical probe")
            if "allowable_mm" in item and (
                not positive(item["allowable_mm"]) or not item.get("source", "").strip()
            ):
                raise ValueError("Static allowance requires evidence")
        if item.keys() - allowed:
            raise ValueError("Unsupported case fields")


def assess(job, path, request, nominated):
    r, gate = job.record, job.gate
    fem = r["fem"]
    gate["limits"].extend(LIMITS)
    gate["skipped"].pop("simulation and validation", None)
    gate["skipped"]["measurement correlation"] = "No measured dataset"
    spec = read_input(r, request)
    job.fingerprint(PATH)
    validate(spec, r["inputs"]["sha256"][str(path)])
    fem.update(request=spec, nominated=nominated)
    r["design_version"] = spec["revision"]
    r["results"]["geometry"] = r["results"].pop("quantities")
    r["results"]["geometry_basis"] = r["results"].pop("uncertainty")
    r["results"].update(quantities={}, uncertainty={})
    r["assumptions"] += [
        "Local verified ll_chamber, isolated. Fully fixed flange underside.",
        f"Linear isotropic steel E {params.STEEL_E_GPA} GPa, nu {params.STEEL_NU} per fixture params.py.",
        "Pressure on atmosphere faces only. Quadratic tetrahedra, minimum size max/6, curvature 12.",
    ]
    with job.stage("solid validity"):
        part = selected_chamber(path, job.parts)
        check_solid(part)
    proofs = {}
    regimes = {item["regime"] for item in spec["cases"]}
    for name in dict.fromkeys(
        ["Euler"] + [POLICY["regimes"][x]["benchmark"] for x in sorted(regimes)]
    ):
        with job.stage(name + " regression"):
            proofs[name] = benchmark(job.output, name, job)
            if not proofs[name]["passed"]:
                finding(job, "regression", name + " benchmark failed")
    for item in spec["cases"]:
        name, regime = item["name"], item["regime"]
        proof = proofs[POLICY["regimes"][regime]["benchmark"]]
        if not proofs["Euler"]["passed"] or not proof["passed"]:
            gate["skipped"][name] = "Current regression failed"
            continue
        case = Case(
            name,
            regime,
            params.STEEL_E_GPA * 1000,
            params.STEEL_NU,
            item.get("pressure_MPa", params.ATMOSPHERE_MPA),
            component=item.get("component", 3),
            point=tuple(item.get("point_mm", ())),
        )
        with job.stage("case " + name):
            try:
                scan(
                    job,
                    part,
                    case,
                    classify,
                    item["lengths_mm"],
                    proof,
                    spec["criticality"],
                    nominated=nominated,
                    allowable=item.get("allowable_mm"),
                )
            except Exception as exc:
                finding(job, "incomplete", f"{name} incomplete ({exc})", "ERROR")
                gate["skipped"][name] = "Remaining levels blocked by case error"
    required = []
    for name in [*proofs, *(item["name"] for item in spec["cases"])]:
        rows = fem["history"].get(name, [])
        score = fem["credibility"].get(name, {})
        if not rows or (nominated and score.get("status") != "numerically checked"):
            finding(job, "credibility", name + " lacks current numerical evidence")
        for row in rows:
            key = row["quantity"]
            required.append(key)
            if name not in proofs:
                if score.get("regime") == "buckling":
                    required.append(key + "/critical_MPa")
                if nominated:
                    required.append(key + "/factor")
    bad = audit(r["results"], required)
    for key, evidence in bad.items():
        fem.setdefault("rejected", {}).setdefault(key, evidence)
        finding(job, "credibility", evidence["reason"])
    if not nominated:
        gate["limits"].append("Indicative exploration. FINAL checks exempt.")
    fem.update(state="complete")
    fem.pop("reason", None)
