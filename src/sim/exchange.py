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
