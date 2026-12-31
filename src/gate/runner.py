from math import isclose, prod
from pathlib import Path
from tempfile import TemporaryDirectory

from src.provenance.manifest import read_input
from src.provenance.run import Run
from .check_zero import POLICY, check_zero
from .models import validate_design

DEFERRED = {
    "interfaces and systems": "No systems model supplied",
    "simulation and validation": "No reference chamber analysis requested",
    "electrical, thermal and HV safety": "Requires physical verification beyond declarations",
    "catalogue": "No purchased parts list supplied",
}
LIMITS = [
    "Novel failures can escape screening. Critical paths require physical build and test.",
    "Process/device claims require empirical recipe-DOE evidence. No TCAD claim is made.",
    "DIY buildability requires human judgment and DFM review.",
]


def check_box(record, output):
    from src.cad.kernel import box_roundtrip

    dims = record["inputs"]["parameters"]["box_mm"]
    with TemporaryDirectory(dir=output) as temp:
        result = box_roundtrip(dims, Path(temp) / "box.step")
    expected = [*dims, prod(dims)]
    actual = [*result["size_mm"], result["volume_mm3"]]
    record["results"]["quantities"] = result
    record["results"]["uncertainty"] = {
        "basis": "Numerical comparison to declared box dimensions and their product only",
        "absolute_differences_mm": [abs(a - b) for a, b in zip(actual[:3], dims)],
        "absolute_difference_mm3": abs(actual[-1] - expected[-1]),
        "comparison": "Python math.isclose defaults, no fabrication tolerance inferred",
    }
    return result["valid"] and all(
        isclose(a, b) for a, b in zip(actual, expected, strict=True)
    )


ASSEMBLY_CHECKS = (
    "assembly",
    "interference",
    "seating",
    "envelope",
    "mounting",
    "transfer",
    "access",
)


def inspect_assembly(job, path, systems=None):
    from src.cad.assembly import load_assembly
    from src.cad.interference import interference
    from .contracts import ol_000_001 as ol

    record = job.record
    with job.stage("assembly"):
        for source in sorted(ol.SOURCE.glob("*.py")):
            job.fingerprint(source)
        job.fingerprint(ol.ROOT / "reference/test_assembly.py")
        job.fingerprint(Path(ol.__file__))
        p = ol.AssemblyParams()
        parts = load_assembly(path, ol.nominal(p), ol.VOLUME_REL)
        job.parts = parts
        job.counts["parts"] = len(parts)
        record["results"]["uncertainty"] = {
            "frame": "Bed coordinates in mm, nominal STEP geometry only",
            "source": "tests/fixtures/ol-000-001/reference/test_assembly.py",
            "dimension_mm": ol.MM,
            "overlap_mm3": ol.OVERLAP,
            "probe_radius_reduction_mm": ol.PROBE_INSET,
            "assertions": [
                ol.SEAT,
                ol.EDGE,
                ol.GAP,
                ol.HOLES,
                ol.TRANSFER,
                "test_no_cross_module_interference:144",
                "test_track_corridor_clear:228",
                "test_port_access_columns_clear:249,253",
                "test_exposure_volume_clear:271",
            ],
        }
        job.gate["limits"].append(
            "Identity uses exporter order and geometry signatures. Identical bodies retain "
            "export order. Mounting probes test nominal clearance, not thread engagement."
        )
    checks = {
        "interference": lambda: interference(parts, job, ol.OVERLAP),
        "seating": lambda: ol.seating(job, parts, p),
        "envelope": lambda: ol.envelope(job, parts, p),
        "mounting": lambda: ol.mounting(job, parts, p),
        "transfer": lambda: ol.transfer(job, parts, p),
        "access": lambda: ol.access(job, parts, p),
    }
    for name, check in checks.items():
        with job.stage(name):
            try:
                check()
            except Exception as exc:
                job.findings.append(
                    dict(
                        check=name,
                        error=True,
                        message=f"{name} incomplete ({type(exc).__name__})",
                    )
                )
                job.gate["skipped"][name + " remainder"] = "Geometry operation failed"
    if systems:
        from src.systems.graph import inspect

        try:
            inspect(job, parts, systems)
        except Exception as exc:
            job.findings.append(
                dict(
                    check="systems",
                    error=True,
                    message=f"Incomplete systems input ({exc})",
                )
            )
    if job.findings:
        verdict = "FAIL" if any(not f.get("error") for f in job.findings) else "ERROR"
        job.gate.update(verdict=verdict, failures=[f["message"] for f in job.findings])


def generic(job, path):
    from src.cad.assembly import read_parts
    from src.cad.interference import interference

    with job.stage("assembly"):
        job.parts, _ = read_parts(path)
        job.counts["parts"] = len(job.parts)
        if any(not p.is_valid or p.volume <= 0 for p in job.parts.values()):
            raise ValueError("Invalid STEP solid")
    for name in ASSEMBLY_CHECKS[2:]:
        job.gate["skipped"][name] = "Generic STEP has no reference fit contract"
    job.gate["limits"].append(
        "Generic STEP. All positive common volumes fail. Zero-volume contact allowed."
    )
    with job.stage("interference"):
        interference(job.parts, job, 0)
    aggregate(job, job.gate["verdict"])


def evaluate(job, path, contract, declarations, systems=None, scenario=None):
    record, gate = job.record, job.gate
    policy = read_input(record, POLICY)
    record["policy_version"] = policy["version"]
    if contract:
        if contract not in ("ol-000-001", "generic"):
            raise ValueError("Unsupported assembly contract")
        record["contract"] = contract
        if path.is_file():
            job.fingerprint(path)
        gate["skipped"].update(
            dict.fromkeys(ASSEMBLY_CHECKS, "Requires check zero and valid assembly")
        )
        gate["limits"].append(
            "Fit checks use static nominal geometry. Physical clearances require verification."
        )
        if declarations is None:
            design = dict(
                design_version=path.stem,
                substances=[],
                processes=[],
                planar=True,
                metal_method="none",
            )
            record["assumptions"].append(
                "No separate declarations. Process inventory limited to scenario inputs."
            )
            gate["skipped"]["material verification"] = (
                "STEP supplies no verified process inventory"
            )
        else:
            design = read_input(record, declarations)
    else:
        if declarations:
            raise ValueError("Separate declarations require STEP input")
        gate["skipped"]["assembly"] = "JSON declaration input without STEP"
        gate["skipped"]["cad"] = "Check zero did not pass"
        design = read_input(record, path)
    if scenario is not None:
        if not contract:
            raise ValueError("Scenario requires STEP input")
        from .scenario import load

        request = load(job, scenario, design, record["inputs"]["sha256"][str(path)])
        if contract == "generic" and systems and "interfaces" in request:
            raise ValueError("Supply the interface inventory only once")
    validate_design(design)
    if contract and "box_mm" in design:
        design.pop("box_mm")
        gate["skipped"]["synthetic box"] = (
            "STEP supplies geometry. Sidecar supplies declarations only."
        )
    record["design_version"] = design.pop("design_version")
    record["inputs"]["parameters"] = design
    with job.stage("check_zero"):
        job.policy = policy
        decision = check_zero(design, policy, record.get("scenario", {}).get("request"))
    gate.update(verdict=decision.verdict, failures=decision.reasons)
    if decision.verdict != "PASS":
        return
    if contract == "generic":
        generic(job, path)
        if systems:
            from src.systems.graph import inventory

            with job.stage("generic interfaces"):
                job.interfaces = {}
                try:
                    spec = read_input(record, systems)
                    if (
                        spec.pop("model_sha256", None)
                        != record["inputs"]["sha256"][str(path)]
                    ):
                        raise ValueError(
                            "Interface inventory belongs to another STEP file"
                        )
                    record["interfaces"] = inventory(job, spec)
                    job.interface_input = spec
                    job.findings.append(
                        dict(
                            check="interface",
                            severity="REVIEW_REQUIRED",
                            message="Verify the declared interface inventory against the assembly",
                        )
                    )
                except Exception as exc:
                    job.findings.append(
                        dict(check="interface", error=True, message=str(exc))
                    )
                aggregate(job, gate["verdict"])
    elif contract:
        inspect_assembly(job, path, systems)
    elif systems:
        raise ValueError("Systems model requires an assembly")
    elif "box_mm" in design:
        with job.stage("cad"):
            if not check_box(record, job.output):
                gate.update(verdict="FAIL", failures=["Invalid or mismatched STEP box"])
    else:
        gate["skipped"]["cad"] = "No synthetic box requested"


def run(
    design_path,
    output="manifests/runs",
    *,
    contract=None,
    declarations=None,
    structural=None,
    nominate_final=False,
    systems=None,
    coupled=False,
    bom=None,
    live_catalogue=False,
    scenario=None,
    on_frame=None,
    native_project=None,
    inspection_snapshot=False,
):
    path = Path(design_path)
    if path.suffix.lower() in (".step", ".stp"):
        contract = contract or "ol-000-001"
    job = Run(output, path)
    job.on_frame = on_frame
    if structural or nominate_final:
        job.structural()
    with job:
        job.gate["limits"] = LIMITS.copy()
        job.gate["skipped"] = dict(DEFERRED, check_zero="Input validation incomplete")
        job.record["assumptions"] = [
            "Screening covers only declared policy names and aliases.",
            "PASS applies only to checks listed as run.",
        ]
        try:
            if inspection_snapshot:
                from src.cad.revisions import record_source

                record_source(job, path)
            if native_project is not None:
                from src.cad.studies import prepare

                if scenario is not None or contract != "generic" or path.exists():
                    raise ValueError(
                        "Native studies require a fresh generic STEP destination"
                    )
                job.gate["skipped"]["scenario"] = "Project binding incomplete"
                with job.stage("project binding"):
                    scenario = prepare(job, path, *native_project)
            if scenario is not None:
                job.gate["skipped"]["scenario"] = (
                    "Requires check zero and valid geometry"
                )
            if contract == "generic" and (
                structural or nominate_final or coupled or bom
            ):
                raise ValueError("Use OL-000-001 for reference-only checks")
            evaluate(job, path, contract, declarations, systems, scenario)
            if (
                scenario is not None
                and hasattr(job, "parts")
                and "interference" in job.gate["checks_run"]
            ):
                from .scenario import execute

                del job.gate["skipped"]["scenario"]
                previous = job.gate["verdict"]
                job.gate["verdict"] = "ERROR"
                job.gate["skipped"]["scenario completion"] = "Study still in progress"
                job.checkpoint()
                execute(job)
                del job.gate["skipped"]["scenario completion"]
                aggregate(job, previous)
        except Exception as exc:
            stage = (job.gate["checks_run"] or ["input validation"])[-1]
            detail = str(exc) if type(exc) is ValueError else type(exc).__name__
            job.gate.update(verdict="ERROR", failures=[f"{stage} failed ({detail})"])
        if structural or nominate_final:
            finish_structural(job, path, structural, nominate_final)
        if live_catalogue and not bom:
            job.findings.append(
                dict(
                    check="catalogue",
                    severity="ERROR",
                    message="Live catalogue requires a BOM",
                )
            )
            aggregate(job, job.gate["verdict"])
        if coupled or bom:
            if "interference" not in job.gate["checks_run"]:
                job.gate["skipped"]["additional checks"] = (
                    "Check zero and identified assembly required"
                )
                if job.gate["verdict"] == "PASS":
                    job.gate.update(
                        verdict="ERROR", failures=["Additional checks require STEP"]
                    )
            else:
                extra_checks(job, coupled, bom, live_catalogue)
        if nominate_final:
            attach_note(job)
        from src.feedback import explain

        explain(job)
    return job.path, job.gate


def finish_structural(job, path, request, nominated):
    gate, fem = job.gate, job.record["fem"]
    previous = gate["verdict"]
    gate["verdict"] = "ERROR"  # checkpoints remain provisional
    if "assembly" not in gate["checks_run"] or "interference" not in gate["checks_run"]:
        reason = "Requires check zero and identified assembly"
        gate["skipped"]["structural"] = reason
        fem.update(state="blocked", reason=reason)
        if previous == "PASS":
            previous = "FAIL"
            gate["failures"].append(reason)
    else:
        try:
            if not request:
                raise ValueError("Nomination requires a structural request")
            from .structural import assess

            assess(job, path, request, nominated)
        except Exception as exc:
            reason = f"Structural assessment incomplete ({exc})"
            fem.update(state="incomplete", reason=reason)
            gate["skipped"]["structural remainder"] = reason
            job.findings.append(
                dict(
                    check="structural",
                    message=reason,
                    severity="FAIL" if isinstance(exc, ValueError) else "ERROR",
                )
            )
    aggregate(job, previous)


def extra_checks(job, coupled, bom, live_catalogue):
    from src.catalog.bom import check
    from src.sim.fmi.coupling import couple

    previous = job.gate["verdict"]
    for name, enabled, execute in (
        ("FMI", coupled, lambda: couple(job)),
        ("catalogue", bom, lambda: check(job, bom, live=live_catalogue)),
    ):
        if enabled:
            try:
                execute()
            except Exception as exc:
                job.findings.append(
                    dict(
                        check=name,
                        severity="ERROR",
                        message=f"{name} incomplete ({exc})",
                    )
                )
    aggregate(job, previous)


def aggregate(job, previous):
    gate = job.gate
    statuses = {previous}
    precedence = ("FAIL", "ERROR", "REVIEW_REQUIRED", "PASS")

    def severity(item):
        return item.get("severity", "ERROR" if item.get("error") else "FAIL")

    for item in sorted(job.findings, key=lambda f: precedence.index(severity(f))):
        statuses.add(severity(item))
        if item["message"] not in gate["failures"]:
            gate["failures"].append(item["message"])
    gate["verdict"] = next(s for s in precedence if s in statuses)


def attach_note(job):
    from src.validate import note

    gate, fem = job.gate, job.record["fem"]
    try:
        note.attach(job)
        fem["final"] = (
            gate["verdict"] == "PASS"
            and fem["state"] == "complete"
            and bool(fem["note"])
        )
    except Exception:
        gate["failures"].append("V&V note attachment failed")
        if gate["verdict"] != "FAIL":
            gate["verdict"] = "ERROR"
    gate["final"] = fem["final"]
