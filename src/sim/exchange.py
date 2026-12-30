"""Explicit exchange between ngspice operating points and MuJoCo joint steps."""

from .circuit import circuit
from .study import number


class MotorExchange:
    def __init__(self, job, spec):
        scenario = job.record["scenario"]
        key = spec["motor_interface"]
        edge = getattr(job, "interfaces", {}).get(key)
        if not edge or edge[2] != "electrical":
            raise ValueError(
                f"{key} needs a matched electrical supply-to-motor interface"
            )
        self.job = job
        self.key = key
        self.part = edge[1]
        motors = [j for j in spec["joints"] if "per_amp" in j]
        if len(motors) != 1 or motors[0]["part"] != self.part:
            raise ValueError(
                f"{key} must supply the single per_amp joint on {self.part}"
            )
        self.spatial = getattr(job, "spatial_drive", None)
        if motors[0]["per_amp"] == "magnetic":
            if self.spatial is None:
                raise ValueError("Missing or incomplete magnetic winding study")
            self.gain = None  # Updated from the solved pose before each exchange.
        else:
            self.gain = number(motors[0]["per_amp"])
            if not self.gain:
                raise ValueError("A motor requires a nonzero SI effort constant")
        if "circuit" not in scenario["studies"] or (
            "magnetic" in scenario["request"] and not self.spatial
        ):
            raise ValueError(
                "Feedback requires a solved circuit and excludes separate magnetic loads"
            )
        self.spec = scenario["request"]["circuit"]
        resistors = self.spec["resistors"]
        if len(resistors) != 1 or set(resistors[0][:2]) != {0, 1}:
            raise ValueError(
                "Feedback requires one winding resistor across nodes 1 and 0"
            )
        self.winding = spec.get("winding")
        if "winding" in spec:
            from .study import check_keys
            from .evidence import label

            check_keys(
                self.winding,
                "initial_C ambient_C capacity_J_K loss_W_K alpha_per_K source",
                "trip_C",
            )
            label(self.winding["source"])
            self.temperature = number(self.winding["initial_C"])
            self.power = 0.0
            self.dt = spec["dt_s"]
            if min(self.temperature, number(self.winding["ambient_C"])) < -273.15:
                raise ValueError("Physical temperatures required")
            number(self.winding["capacity_J_K"], positive=True)
            number(self.winding["loss_W_K"], positive=True)
            number(self.winding["alpha_per_K"])
            job.gate["limits"].append(
                "Uniform winding temperature. Power held over each step. "
                "Linear resistance referenced to initial temperature. No enclosure temperature model."
            )
        self.bearing = None
        if "bearing" in spec:
            from .bearing import Bearing

            if "damping" in motors[0]:
                raise ValueError(
                    "Bearing curve replaces driven joint damping. Choose one."
                )
            self.bearing = Bearing(job, self.part, spec["bearing"])
        self.limit = self.spec.get("limit_A")
        self.protect = spec.get("trip_on_overcurrent", False)
        self.drive = None
        if "inductive" in spec:
            from .drive import InductiveDrive

            if self.limit is not None:
                raise ValueError(
                    "Use inductive.limit_A for winding current instead of a static circuit limit"
                )
            self.drive = InductiveDrive(
                job,
                spec["inductive"],
                spec["dt_s"],
                self.spatial.ring if self.spatial else None,
            )
            if self.protect and self.drive.limit is None:
                raise ValueError("Overcurrent trip needs inductive.limit_A")
        else:
            job.gate["limits"].append(
                "Explicit DC motor exchange at each MuJoCo sample. Ideal reciprocal "
                "SI transducer, resistive winding, no inductance or switching electronics. Disconnect opens the drive."
            )
        job.gate["limits"].append("No convergence or calibration claim.")
        order = ["velocity", "ngspice", "effort", "MuJoCo"]
        if self.spatial:
            order.insert(0, "pose to magnetic effort per ampere")
        if self.winding:
            order.insert(0, "previous losses to thermal network")
        if self.bearing:
            order.insert(1, "bearing clearance to joint damping")
        scenario["exchange"] = dict(
            interface=key,
            supply=edge[0],
            motor=self.part,
            position_unit="m" if motors[0]["kind"] == "slide" else "rad",
            dt_s=spec["dt_s"],
            order=order,
        )

    def exchange(self, step, velocity, powered, voltage=None, pose=None):
        spec = self.spec
        if voltage is not None:
            if abs(voltage) > abs(spec["voltage_V"]):
                raise ValueError(
                    "Routed motor voltage exceeds declared supply magnitude"
                )
            spec = dict(spec, voltage_V=voltage)
        if self.drive:
            self.power = self.drive.advance(step)
        if self.spatial:
            self.gain = self.spatial.sample(*pose, step, self.drive)
        if self.winding is None:
            return self.electrical(step, velocity, powered, spec)
        from .networks import solve

        w = self.winding
        if step:
            lines = [
                "Winding heat balance",
                f"Vamb 1 0 {w['ambient_C']}",
                f"Rloss 1 2 {1 / w['loss_W_K']}",
                f"Cth 2 0 {w['capacity_J_K']} IC={self.temperature}",
                f"Iheat 0 2 {self.power}",
            ]
            signals = {"temperature_C": "v(2)"}
            if self.bearing:
                self.bearing.append_network(lines)
                signals["bearing_C"] = "v(3)"
            sample = solve(
                self.job,
                f"winding-{step}",
                dict(dt_s=self.dt, steps=1),
                lines,
                signals,
                initial=True,
            )
            self.temperature = sample["history"][-1]["temperature_C"]
            if self.bearing:
                self.bearing.temperature = sample["history"][-1]["bearing_C"]
            if self.temperature < -273.15:
                raise ValueError("Nonphysical winding temperature")
        bearing = (
            self.bearing.sample(step, velocity, self.temperature)
            if self.bearing
            else {}
        )
        resistance = number(
            self.spec["resistors"][0][2]
            * (1 + w["alpha_per_K"] * (self.temperature - w["initial_C"])),
            positive=True,
        )
        thermal_trip = (
            powered and "trip_C" in w and self.temperature >= number(w["trip_C"])
        )
        result = self.electrical(
            step,
            velocity,
            powered and not thermal_trip,
            dict(spec, resistors=[[1, 0, resistance]]),
        )
        if thermal_trip:
            result.update(trip=True, cause="winding temperature trip")
            self.job.findings.append(
                dict(
                    check="winding",
                    parts=[self.part],
                    interface=self.key,
                    message=f"{self.part} winding reaches {self.temperature:g} °C at step {step}, drive disconnected",
                )
            )
        if not self.drive:
            self.power = number(result["current_A"] ** 2 * resistance)
        result.update(
            winding_C=self.temperature,
            resistance_ohm=resistance,
            loss_W=self.power,
            **bearing,
        )
        return result

    def electrical(self, step, velocity, powered, spec):
        if self.drive:
            return self.drive.command(self, step, velocity, powered, spec)
        if not powered:
            return dict(
                powered=False,
                current_A=0,
                effort=0,
                trip=False,
                back_emf_V=None,
                applied_V=0,
            )
        result = circuit(self.job, spec, motor=(step, velocity, self.gain))
        current = result["current_A"]
        overload = self.limit is not None and abs(current) > self.limit
        if overload and (step or spec["voltage_V"] != self.spec["voltage_V"]):
            self.job.findings.append(
                dict(
                    check="overcurrent",
                    parts=[self.part],
                    interface=self.key,
                    message=f"{self.part} at step {step}: {current:g} A exceeds magnitude limit {self.limit:g} A",
                )
            )
        trip = overload and self.protect
        return dict(
            powered=not trip,
            applied_V=0 if trip else spec["voltage_V"],
            current_A=0 if trip else current,
            pre_trip_A=current if trip else None,
            effort=0 if trip else number(current * self.gain),
            trip=trip,
            back_emf_V=result["node_V"]["v(2)"],
        )


def refine(job, base):
    """Repeat the coupled study with half steps. Preserve both manifests and all findings."""
    from copy import deepcopy
    import json
    from pathlib import Path
    from src.gate.runner import run

    record = job.record
    request = record["scenario"]["request"]
    spec = {
        k: deepcopy(v)
        for k, v in request.items()
        if k
        in (
            "version",
            "model_sha256",
            "interfaces",
            "materials",
            "circuit",
            "magnetic",
            "mechanism",
        )
    }
    mechanism = spec["mechanism"]
    del mechanism["refine"]
    mechanism["dt_s"] /= 2
    mechanism["steps"] *= 2
    if "signals" in mechanism:

        def refine_signals(control):
            for block in control["blocks"].values():
                for key in ("delay_steps", "freeze_step", "period_steps"):
                    if key in block:
                        block[key] *= 2
                if "drop_steps" in block:
                    block["drop_steps"] = [2 * i for i in block["drop_steps"]]

        refine_signals(mechanism["signals"])
        if "fmi" in request:
            spec["fmi"] = deepcopy(request["fmi"])
            spec["fmi"].update(dt_s=mechanism["dt_s"], steps=mechanism["steps"])
            refine_signals(spec["fmi"]["signals"])
        if "transient" in request:
            spec["transient"] = deepcopy(request["transient"])
            spec["transient"].update(dt_s=mechanism["dt_s"], steps=mechanism["steps"])
        job.gate["limits"].append(
            "Refinement preserves declared sensor delays and fault times. "
            "Previous-sample ports retain a single step of latency on each grid."
        )
    for connection in [*mechanism.get("links", []), *mechanism.get("bonds", [])]:
        if "release_step" in connection:
            connection["release_step"] *= 2
    pwm = mechanism.get("inductive", {})
    if "period_steps" in pwm:
        pwm["period_steps"] *= 2
        pwm["on_steps"] *= 2
    if "pump_off_step" in mechanism.get("piston", {}):
        mechanism["piston"]["pump_off_step"] *= 2
    if "power_loss_step" in mechanism:
        mechanism["power_loss_step"] *= 2
    for target in mechanism.get("targets", []):
        target["step"] *= 2
    if "interfaces" not in spec and "interfaces" in record:
        spec["interfaces"] = job.interface_input
    directory = Path(job.output) / record["run_id"] / "refinement"
    directory.mkdir(parents=True)
    scenario = directory / "scenario.json"
    declarations = directory / "declarations.json"
    scenario.write_text(json.dumps(spec, allow_nan=False))
    declarations.write_text(
        json.dumps(
            dict(
                record["inputs"]["parameters"], design_version=record["design_version"]
            ),
            allow_nan=False,
        )
    )
    path, gate = run(
        record["inputs"]["model_files"][0],
        directory,
        contract=record["contract"],
        declarations=declarations,
        scenario=scenario,
    )
    child = json.loads(path.read_text())
    evidence = record["scenario"]["refinement"] = dict(
        manifest=str(path),
        sha256=job.fingerprint(path),
        verdict=gate["verdict"],
        dt_s=mechanism["dt_s"],
        confidence="Two time grids only. Observed spread excludes model and input errors.",
    )
    for finding in child["findings"]:
        if finding.get("severity") != "REVIEW_REQUIRED":
            job.findings.append(
                dict(
                    finding,
                    child=child["run_id"],
                    message="Half-step run · " + finding["message"],
                )
            )
    if gate["verdict"] in ("ERROR", "FAIL") and not child["findings"]:
        job.findings.append(
            dict(
                check="refinement",
                severity=gate["verdict"],
                message="Half-step run · " + " ".join(gate["failures"]),
            )
        )
    fine = child.get("scenario", {}).get("studies", {}).get("mechanism")
    if fine is None or gate["verdict"] == "ERROR":
        raise RuntimeError(f"Half-step study incomplete, see {path}")
    history = fine["history"]
    if len(history) != 2 * len(base["history"]) - 1:
        raise ValueError("Incompatible time grids")
    comparisons = []
    for initial, refined in zip(base["history"], history[::2], strict=True):
        if initial["time_s"] != refined["time_s"]:
            raise ValueError("Time grids do not align")
        a, b = initial["electrical"], refined["electrical"]
        comparisons.append(
            dict(
                time_s=initial["time_s"],
                current_A=sorted([a["current_A"], b["current_A"]]),
                position=sorted([a["position"], b["position"]]),
                power_agrees=a["powered"] == b["powered"],
            )
        )
        if "eddy_current_A" in a:
            comparisons[-1]["eddy_current_A"] = [
                sorted(pair)
                for pair in zip(a["eddy_current_A"], b["eddy_current_A"], strict=True)
            ]
        if "field_gain_SI" in a:
            for name in ("field_gain_SI", "induced_V", "effort"):
                comparisons[-1][name] = sorted([a[name], b[name]])
        for name in (
            "winding_C",
            "bearing_C",
            "clearance_um",
            "damping_SI",
            "ring_current_A",
            "ring_previous_loss_W",
            "ring_induced_V",
            "snubber_stored_J",
            "gate_stored_J",
            "hottest_junction_C",
            "sink_C",
            "thermal_stored_J",
            "differential_H",
            "external_linkage_Wb",
            "flux_residual_Wb",
        ):
            if name in a:
                comparisons[-1][name] = sorted([a[name], b[name]])
    evidence.update(
        samples=comparisons,
        position_unit=record["scenario"]["exchange"]["position_unit"],
    )
    if any(not c["power_agrees"] for c in comparisons):
        job.findings.append(
            dict(
                check="refinement",
                severity="REVIEW_REQUIRED",
                message="Powered state changes with time-step refinement",
            )
        )


def structural_loads(job, request):
    """Transfer explicitly selected endpoint temperatures and the pressure difference."""
    from .part import part_study
    from .study import check_keys

    if "loads_at_step" not in request:
        return part_study(job, request)
    resolved = dict(request)
    loads = resolved.pop("loads_at_step")
    check_keys(loads, "step", "temperature_nodes vacuum_node outside_Pa fastener_joint")
    step = loads["step"]
    if type(step) is not int or step < 0:
        raise ValueError("Select a nonnegative load step")
    scenario = job.record["scenario"]
    if "clock" not in scenario["request"]:
        raise ValueError("Timed structural transfer needs a shared clock")
    if "fastener_joint" in loads:
        if request.keys() & {"pressure_MPa", "tension_N"} or loads.keys() & {
            "vacuum_node",
            "outside_Pa",
        }:
            raise ValueError("Choose one mechanical load source")
        joint = loads["fastener_joint"]
        motion = scenario["studies"]["mechanism"]
        axis = next(j["axis"] for j in motion["resolved_joints"] if j["part"] == joint)
        if {request["fixed"], request["loaded"]} != {axis + "-", axis + "+"}:
            raise ValueError(
                "Fastener load requires opposed faces along the slide axis"
            )
        resolved["tension_N"] = number(
            motion["history"][step]["joints"][joint]["tension_N"], positive=True
        )
    if "temperature_nodes" in loads:
        if "temperatures_C" in request:
            raise ValueError("Choose declared or calculated temperatures")
        a, b = loads["temperature_nodes"]
        row = scenario["studies"]["heat"]["history"][step]
        if "time_s" in (a, b):
            raise ValueError("Expected thermal nodes")
        resolved["temperatures_C"] = [row[a], row[b]]
    if "vacuum_node" in loads or "outside_Pa" in loads:
        if "pressure_MPa" in request or loads["vacuum_node"] == "time_s":
            raise ValueError("Select one valid pressure source")
        internal = scenario["studies"]["vacuum"]["history"][step][loads["vacuum_node"]]
        resolved["pressure_MPa"] = number(
            (number(loads["outside_Pa"]) - internal) * 1e-6, positive=True
        )
    if len(loads) == 1:
        raise ValueError("No structural transfer requested")
    scenario["structural_transfer"] = dict(
        time_s=step * scenario["request"]["clock"]["dt_s"], inputs=resolved
    )
    job.gate["limits"].append(
        "Single quasi-static load snapshot. Uniform pressure differential on selected face. "
        "Heat network values prescribe end temperatures. No return flow or geometry update."
    )
    return part_study(job, resolved)
