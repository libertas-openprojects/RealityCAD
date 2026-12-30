"""Typed sampled signal routing. Only registered sources and sinks can cross adapters."""

from graphlib import TopologicalSorter, CycleError

from .study import check_keys, number
from .evidence import label


class Signals:
    def __init__(self, spec, sources, sinks, steps, dt=None):
        check_keys(spec, "source blocks routes")
        label(spec["source"])
        self.blocks = spec["blocks"]
        self.routes = spec["routes"]
        if (
            not isinstance(self.blocks, dict)
            or not isinstance(self.routes, dict)
            or not self.routes
        ):
            raise ValueError("Provide signal blocks and at least one route")
        self.units = dict(sources)
        graph = TopologicalSorter()
        for name, block in self.blocks.items():
            if label(name) in sources:
                raise ValueError(f"Signal {name} shadows a solver output")
            graph.add(name, block["input"])
        try:
            order = list(graph.static_order())
        except CycleError as exc:
            raise ValueError("Instantaneous signal cycle") from exc
        self.order = []
        self.steps = steps
        self.dt = dt
        self.memory = {}
        for name in order:
            if name in sources:
                continue
            if name not in self.blocks:
                raise ValueError(f"Unknown signal {name}")
            block = self.blocks[name]
            unit = self.units[block["input"]]
            self.units[name] = self.validate(name, block, unit)
            self.order.append(name)
        for dest, name in self.routes.items():
            if (
                dest not in sinks
                or name not in self.units
                or self.units[name] != sinks[dest]
            ):
                raise ValueError(
                    f"Unknown endpoint or incompatible units for {name} → {dest}"
                )

        used = set(self.routes.values())
        for name in reversed(self.order):
            if name not in used:
                raise ValueError(f"Signal {name} has no path to a destination")
            used.add(self.blocks[name]["input"])

    def validate(self, name, block, unit):
        if unit == "bool":
            raise ValueError("Threshold outputs may only drive a trip")
        if block["kind"] == "scale":
            check_keys(block, "kind input gain")
            number(block["gain"])
            return unit
        if block["kind"] == "sensor":
            check_keys(block, "kind input", "bias resolution delay_steps freeze_step")
            number(block.get("bias", 0))
            if "resolution" in block:
                number(block["resolution"], positive=True)
            for key in ("delay_steps", "freeze_step"):
                if key in block and (
                    type(block[key]) is not int or not 0 <= block[key] <= self.steps
                ):
                    raise ValueError(f"Invalid {key} for {name}")
            self.memory[name] = []
            return unit
        if block["kind"] == "link":
            check_keys(
                block, "kind input period_steps delay_steps initial", "drop_steps"
            )
            period, delay = block["period_steps"], block["delay_steps"]
            if (
                type(period) is not int
                or period <= 0
                or type(delay) is not int
                or delay < 0
            ):
                raise ValueError("Invalid link sampling or delay")
            drops = block.get("drop_steps", [])
            if not isinstance(drops, list) or any(
                type(i) is not int or not 0 <= i <= self.steps or i % period
                for i in drops
            ):
                raise ValueError(
                    "Dropped messages must coincide with transmission samples"
                )
            self.memory[name] = dict(last=number(block["initial"]), pending={})
            return unit
        if block["kind"] == "pid":
            check_keys(
                block,
                "kind input setpoint kp ki kd maximum unit output_unit period_steps",
            )
            if block["unit"] != unit or block["output_unit"] not in ("V", "N", "Nm"):
                raise ValueError("Invalid controller units")
            for key in ("kp", "ki", "kd", "setpoint"):
                number(block[key])
            number(block["maximum"], positive=True)
            number(self.dt, positive=True)
            if type(block["period_steps"]) is not int or block["period_steps"] <= 0:
                raise ValueError("Choose a positive controller period")
            self.memory[name] = dict(integral=0.0, last=None, output=0.0)
            return block["output_unit"]
        if block["kind"] == "proportional":
            check_keys(block, "kind input setpoint gain maximum unit output_unit")
            if block["unit"] != unit or block["output_unit"] not in ("V", "N", "Nm"):
                raise ValueError("Invalid controller units")
            number(block["setpoint"])
            number(block["gain"])
            number(block["maximum"], positive=True)
            return block["output_unit"]
        if block["kind"] == "threshold":
            check_keys(block, "kind input unit maximum")
            if block["unit"] != unit:
                raise ValueError("Invalid threshold units")
            number(block["maximum"], positive=True)
            return "bool"
        raise ValueError(f"Unsupported signal block {name}")

    def evaluate(self, step, readings):
        values = {key: number(value) for key, value in readings.items()}
        for name in self.order:
            block = self.blocks[name]
            x = values[block["input"]]
            values[name] = number(self.compute(step, name, block, x))
        return values, {dest: values[name] for dest, name in self.routes.items()}

    def compute(self, step, name, block, x):
        kind = block["kind"]
        if kind == "sensor":
            signal = number(x + block.get("bias", 0))
            if "resolution" in block:
                q = block["resolution"]
                signal = round(signal / q) * q
            history = self.memory[name]
            history.append(signal)
            index = min(step, block.get("freeze_step", step)) - block.get(
                "delay_steps", 0
            )
            return history[max(0, index)]
        if kind == "link":
            state = self.memory[name]
            if step % block["period_steps"] == 0 and step not in block.get(
                "drop_steps", []
            ):
                state["pending"][step + block["delay_steps"]] = x
            state["last"] = state["pending"].pop(step, state["last"])
            return state["last"]
        if kind == "pid":
            state = self.memory[name]
            if step % block["period_steps"]:
                return state["output"]
            period = self.dt * block["period_steps"]
            error = number(block["setpoint"] - x)
            slope = 0.0 if state["last"] is None else (x - state["last"]) / period
            state["last"] = x
            delta = number(block["ki"] * period * error) if step else 0.0
            base = number(block["kp"] * error - block["kd"] * slope + state["integral"])
            command = number(base + delta)
            maximum = block["maximum"]
            if abs(command) <= maximum or command * delta < 0:
                state["integral"] = number(state["integral"] + delta)
            state["output"] = max(-maximum, min(command, maximum))
            return state["output"]
        if kind == "threshold":
            return int(abs(x) > block["maximum"])
        if kind == "proportional":
            command = number((block["setpoint"] - x) * block["gain"])
            return max(-block["maximum"], min(command, block["maximum"]))
        return x * block["gain"]


class MotionPorts:
    """Read current joint state and previously completed loads before advancing motion."""

    def __init__(self, job, spec, feedback):
        sources, sinks = {}, {"trip": "bool"}
        self.parts = []
        self.connectors = {}
        for key in ("links", "bonds"):
            for i in range(len(spec.get(key, []))):
                name = f"{key[:-1]}{i}"
                self.connectors[name] = key
                sources[name + ".previous_broken"] = "bool"
                sources[name + ".previous_load"] = "N"
        self.feedback = feedback
        self.external = None
        for joint in spec["joints"]:
            if joint["kind"] not in ("slide", "hinge"):
                continue
            name = joint["part"]
            self.parts.append(name)
            linear = joint["kind"] == "slide"
            sources[name + ".position"] = "m" if linear else "rad"
            sources[name + ".velocity"] = "m/s" if linear else "rad/s"
            sources[name + ".previous_contact"] = "N"
            if not joint.keys() & {"effort", "servo", "per_amp"}:
                sinks[name + ".effort"] = "N" if linear else "Nm"
        if feedback:
            sources["motor.previous_current"] = "A"
            sinks["motor.voltage"] = "V"
            if feedback.winding:
                sources["motor.previous_temperature"] = "C"
        scenario = job.record["scenario"]
        control = spec["signals"]
        references = [b["input"] for b in control["blocks"].values()] + list(
            control["routes"].values()
        )
        if any(key.startswith("transient.") for key in references):
            self.external = scenario["studies"]["transient"]["history"]
            if len(self.external) != spec["steps"] + 1 or any(
                row["time_s"] != i * spec["dt_s"] for i, row in enumerate(self.external)
            ):
                raise ValueError("Transient signals require identical time grids")
            for key in self.external[0]:
                if key.endswith(("_V", "_A")):
                    sources["transient." + key] = key[-1]
        self.fmi = None
        if any(key.startswith("fmi.") for key in references):
            study = scenario["studies"]["fmi"]
            self.fmi = study["history"]
            if len(self.fmi) != spec["steps"] + 1 or any(
                row["time_s"] != i * spec["dt_s"] for i, row in enumerate(self.fmi)
            ):
                raise ValueError("FMI signals require identical time grids")
            sources.update({"fmi." + k: v for k, v in study["port_units"].items()})
        self.graph = Signals(control, sources, sinks, spec["steps"], spec["dt_s"])
        scenario["signal_units"] = self.graph.units
        job.gate["limits"].append(
            "Explicit signal exchange before each motion step. Previous load ports "
            "start at zero, temperature at the winding initial value. Sensor delays hold the first sample. "
            "Transient ports use aligned samples only. No algebraic loop. PWM requires an explicit inductive bridge."
        )

    def sample(self, step, data, history):
        last = history[-1] if history else {}
        readings = {}
        for name in self.parts:
            joint = data.joint(name)
            readings[name + ".position"] = float(joint.qpos[0])
            readings[name + ".velocity"] = float(joint.qvel[0])
            readings[name + ".previous_contact"] = sum(
                c["normal_N"] for c in last.get("contacts", []) if name in c["parts"]
            )
        for name, group in self.connectors.items():
            state = last.get(group, {}).get(name, {})
            readings[name + ".previous_broken"] = int(state.get("broken", False))
            readings[name + ".previous_load"] = state.get("trial_N", 0.0)
        if self.feedback:
            readings["motor.previous_current"] = last.get("electrical", {}).get(
                "current_A", 0
            )
            if self.feedback.winding:
                readings["motor.previous_temperature"] = self.feedback.temperature
        if self.external:
            readings.update(
                {
                    "transient." + k: v
                    for k, v in self.external[step].items()
                    if k.endswith(("_V", "_A"))
                }
            )
        if self.fmi:
            readings.update(
                {"fmi." + k: v for k, v in self.fmi[step].items() if k != "time_s"}
            )
        return self.graph.evaluate(step, readings)
