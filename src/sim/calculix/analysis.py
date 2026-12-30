"""Keep raw diagnostics in job.dat until comparisons supply uncertainty."""

from dataclasses import asdict, dataclass
from pathlib import Path
from hashlib import sha256
from src.provenance.run import Run
from src.validate.credibility import POLICY, HASH, audit
from src.validate.geometry import check_solid
from . import mesh, runner, deck, parse

LIMITS = [
    f"{item} excluded from linear analysis"
    for item in ("Nonlinear geometry", "Nonlinear material", "Contact", "Dynamics")
] + [
    "Numerical checks cannot detect wrong assumptions, failure mode, load path or missed physics.",
    "Novel failures remain possible. Expert review and physical testing required on critical paths.",
    "No TCAD prediction. Process claims require empirical data. DIY buildability needs human review.",
]


@dataclass
class Observation:
    job: Run
    value: float
    row: dict

    def finish(self, evidence, verdict, failures):
        record = self.job.record
        fem = record["fem"]
        name = self.row["quantity"]
        bad = audit(record["results"], [name])
        if bad:
            fem["rejected"] = bad
            verdict = "FAIL"
            failures = failures + [x["reason"] for x in bad.values()]
        fem["credibility"][name] = evidence
        fem.update(state="complete")
        fem.pop("reason", None)
        self.job.gate.update(verdict=verdict, failures=failures)
        self.job.checkpoint()
        return verdict


def analyze(output, part, case, length, classify, parent=None, curvature=0):
    from build123d import export_step

    job = Run(output, case.name)
    fem = job.structural(parent.record["run_id"] if parent else None)
    record = job.record
    uid = record["run_id"]
    root = Path(output) / uid
    settings = dict(order=2, min_mm=length / 6, max_mm=length, curvature=curvature)
    record.update(
        design_version=parent.record["design_version"] if parent else case.name,
        policy_version=POLICY["version"],
    )
    record["inputs"]["parameters"] = dict(
        case=asdict(case), mesh=settings, policy_hash=HASH
    )
    record["assumptions"] = [
        "Isotropic linear elasticity, mm and MPa, fully clamped base",
        "Uniform normal pressure on selected surface",
    ]
    job.gate["limits"].extend(LIMITS)
    job.gate["skipped"]["measurement correlation"] = "No measured dataset"
    if parent:
        parent.record["fem"]["children"].append(uid)
        parent.checkpoint()
    with job:
        with job.stage("pins"):
            record["solvers"] = [runner.verify()]
        with job.stage("geometry"):
            check_solid(part)
            root.mkdir()
            step = root / "solid.step"
            export_step(part, step)
            record["inputs"]["model_files"] = [str(step)]
            job.fingerprint(step)
        job.checkpoint()
        with job.stage("mesh"):
            model = mesh.mesh(step, length, curvature)
            sets = classify(model, case)
            job.counts.update(
                nodes=len(model.xyz),
                elements=len(model.cells),
                restraints=len(sets.fixed),
                loaded=len(sets.loaded),
            )
            fem.update(
                mesh=settings,
                permutation=model.permutation,
                faces=sets.census,
                probe=sets.probe,
            )
        with job.stage("deck"):
            text = deck.write(model, sets, case)
            digest = sha256(text.encode()).hexdigest()
            fem["artifacts"]["deck_sha256"] = digest
        job.checkpoint()
        with job.stage("solve"):
            data = runner.solve(root / "ccx", text)
        with job.stage("parse"):
            values = parse.parse(data, case, sets.probe)
            fem["artifacts"].update(raw=str(data), raw_sha256=runner.digest(data))
            job.counts["parsed"] = len(values)
        row = dict(
            job=uid,
            length=length,
            nodes=len(model.xyz),
            elements=len(model.cells),
            quantity=f"{case.name}/{length}",
            deck_sha256=digest,
            units=POLICY["regimes"][case.regime]["units"],
        )
        fem["history"][case.name] = [row]
        if parent:
            for pin in record["solvers"]:
                if pin not in parent.record["solvers"]:
                    parent.record["solvers"].append(pin)
            parent.record["fem"]["artifacts"][uid] = dict(
                mesh=settings,
                faces=sets.census,
                permutation=model.permutation,
                **fem["artifacts"],
            )
    if parent:
        parent.times.update({uid + "/" + k: v for k, v in job.times.items()})
        parent.counts[uid + "/nodes"] = len(model.xyz)
        parent.checkpoint()
    return Observation(job, values[0], row)
