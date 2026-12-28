"""Explicit exchange between ngspice operating points and MuJoCo joint steps."""
from .circuit import circuit
from .study import number


class MotorExchange:
    def __init__(self, job, spec):
        scenario = job.record["scenario"]
        key = spec["motor_interface"]
        edge = getattr(job, "interfaces", {}).get(key)
        if not edge or edge[2] != "electrical":
            raise ValueError(f"{key} needs a matched electrical supply-to-motor interface")
        self.job = job
        self.key = key
        self.part = edge[1]
        motors = [j for j in spec["joints"] if "per_amp" in j]
        if len(motors) != 1 or motors[0]["part"] != self.part:
            raise ValueError(f"{key} must supply the single per_amp joint on {self.part}")
        self.gain = number(motors[0]["per_amp"])
        if not self.gain:
            raise ValueError("A motor requires a nonzero SI effort constant")
        if "circuit" not in scenario["studies"] or "magnetic" in scenario["request"]:
            raise ValueError("Feedback requires a solved circuit and excludes separate magnetic loads")
        self.spec = scenario["request"]["circuit"]
        resistors = self.spec["resistors"]
        if len(resistors) != 1 or set(resistors[0][:2]) != {0, 1}:
            raise ValueError("Feedback requires one winding resistor across nodes 1 and 0")
        self.limit = self.spec.get("limit_A")
        self.protect = spec.get("trip_on_overcurrent", False)
        job.gate["limits"].append(
            "Explicit DC motor exchange at each MuJoCo sample. Ideal reciprocal SI transducer, "
            "resistive winding, no inductance or controller. Disconnect opens the drive. "
            "No convergence or calibration claim.")
        scenario["exchange"] = dict(interface=key, supply=edge[0], motor=self.part,
                                    position_unit="m" if motors[0]["kind"] == "slide" else "rad",
                                    dt_s=spec["dt_s"], order=["velocity", "ngspice", "effort", "MuJoCo"])

    def exchange(self, step, velocity, powered):
        if not powered:
            return dict(powered=False, current_A=0, effort=0, trip=False, back_emf_V=None)
        result = circuit(self.job, self.spec, motor=(step, velocity, self.gain))
        current = result["current_A"]
        overload = self.limit is not None and abs(current) > self.limit
        if overload and step:
            self.job.findings.append(dict(check="overcurrent", parts=[self.part], interface=self.key,
                message=f"{self.part} at step {step}: {current:g} A exceeds magnitude limit {self.limit:g} A"))
        trip = overload and self.protect
        return dict(powered=not trip, current_A=0 if trip else current, pre_trip_A=current if trip else None,
                    effort=0 if trip else number(current*self.gain), trip=trip,
                    back_emf_V=result["node_V"]["v(2)"])


def refine(job, base):
    """Repeat the coupled study with half steps. Preserve both manifests and all findings."""
    from copy import deepcopy
    import json
    from pathlib import Path
    from src.gate.runner import run

    record = job.record
    request = record["scenario"]["request"]
    spec = {k: deepcopy(v) for k, v in request.items() if k in (
        "version", "model_sha256", "interfaces", "materials", "circuit", "mechanism")}
    mechanism = spec["mechanism"]
    del mechanism["refine"]
    mechanism["dt_s"] /= 2
    mechanism["steps"] *= 2
    if "power_loss_step" in mechanism:
        mechanism["power_loss_step"] *= 2
    for target in mechanism.get("targets", []):
        target["step"] *= 2
    if "interfaces" not in spec and "interfaces" in record:
        spec["interfaces"] = job.interface_input
    directory = Path(job.output)/record["run_id"]/"refinement"
    directory.mkdir(parents=True)
    scenario = directory/"scenario.json"
    declarations = directory/"declarations.json"
    scenario.write_text(json.dumps(spec, allow_nan=False))
    declarations.write_text(json.dumps(dict(record["inputs"]["parameters"],
                                            design_version=record["design_version"]), allow_nan=False))
    path, gate = run(record["inputs"]["model_files"][0], directory, contract=record["contract"],
                     declarations=declarations, scenario=scenario)
    child = json.loads(path.read_text())
    evidence = record["scenario"]["refinement"] = dict(
        manifest=str(path), sha256=job.fingerprint(path), verdict=gate["verdict"],
        dt_s=mechanism["dt_s"], confidence="Two time grids only. Observed spread excludes model and input errors.")
    for finding in child["findings"]:
        if finding.get("severity") != "REVIEW_REQUIRED":
            job.findings.append(dict(finding, child=child["run_id"],
                                     message="Half-step run · "+finding["message"]))
    if gate["verdict"] in ("ERROR", "FAIL") and not child["findings"]:
        job.findings.append(dict(check="refinement", severity=gate["verdict"],
                                 message="Half-step run · "+" ".join(gate["failures"])))
    fine = child.get("scenario", {}).get("studies", {}).get("mechanism")
    if fine is None or gate["verdict"] == "ERROR":
        raise RuntimeError(f"Half-step study incomplete, see {path}")
    history = fine["history"]
    if len(history) != 2*len(base["history"])-1:
        raise ValueError("Incompatible time grids")
    comparisons = []
    for initial, refined in zip(base["history"], history[::2], strict=True):
        if initial["time_s"] != refined["time_s"]:
            raise ValueError("Time grids do not align")
        a, b = initial["electrical"], refined["electrical"]
        comparisons.append(dict(time_s=initial["time_s"],
                                current_A=sorted([a["current_A"], b["current_A"]]),
                                position=sorted([a["position"], b["position"]]),
                                power_agrees=a["powered"] == b["powered"]))
    evidence.update(samples=comparisons, position_unit=record["scenario"]["exchange"]["position_unit"])
    if any(not c["power_agrees"] for c in comparisons):
        job.findings.append(dict(check="refinement", severity="REVIEW_REQUIRED",
                                 message="Powered state changes with time-step refinement"))
