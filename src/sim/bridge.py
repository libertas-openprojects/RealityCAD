"""Generate a four-device NMOS bridge for the ngspice winding adapter."""

import numpy as np

from .bridge_state import GateCharge, Junctions
from .study import check_keys, number
from .evidence import label


class Bridge:
    # Gate indices correspond to the drain and source nodes below.
    devices = {
        "AH": ("bus", "a"),
        "AL": ("a", "0"),
        "BH": ("bus", "b"),
        "BL": ("b", "0"),
    }

    def __init__(self, job, spec, dt):
        check_keys(
            spec,
            "source gate_V threshold_V beta_A_V2 junction_A drain_ohm source_ohm snubber_ohm snubber_F energy_tolerance_J rise_s fall_s dead_s max_step_s",
            "max_vds_V max_bus_A gate_charge junctions",
        )
        label(spec["source"])
        self.job, self.dt = job, dt
        self.bus = abs(
            number(job.record["scenario"]["request"]["circuit"]["voltage_V"])
        )
        if not self.bus:
            raise ValueError("Bridge requires a nonzero fixed supply")
        self.vg = number(spec["gate_V"], positive=True)
        self.vt = number(spec["threshold_V"], positive=True)
        self.beta = number(spec["beta_A_V2"], positive=True)
        self.junction = number(spec["junction_A"], positive=True)
        self.capacitance = number(spec["snubber_F"], positive=True)
        self.tolerance = number(spec["energy_tolerance_J"], positive=True)
        self.esr = number(spec["snubber_ohm"], positive=True)
        self.initial = dict(a=self.bus / 2, b=self.bus / 2)
        self.rd = number(spec["drain_ohm"], positive=True)
        self.rs = number(spec["source_ohm"], positive=True)
        self.charge = (
            GateCharge(job, spec["gate_charge"], self.devices)
            if "gate_charge" in spec
            else None
        )
        self.thermal = (
            Junctions(job, spec["junctions"], self.devices)
            if "junctions" in spec
            else None
        )
        self.rise = number(spec["rise_s"], positive=True)
        self.fall = number(spec["fall_s"], positive=True)
        self.dead = number(spec["dead_s"])
        self.max_step = number(spec["max_step_s"], positive=True)
        if self.dead < 0 or self.fall + self.dead + self.rise > dt:
            raise ValueError(
                "Gate fall, dead time and rise must fit within one motion interval"
            )
        if self.max_step > min(self.rise, self.fall) or (
            self.dead and self.max_step > self.dead
        ):
            raise ValueError(
                "Bridge max_step_s must resolve gate transitions and nonzero dead time"
            )
        self.limits = {
            k: number(spec[k], positive=True)
            for k in ("max_vds_V", "max_bus_A")
            if k in spec
        }
        if self.charge:
            if self.max_step > self.charge.tau:
                raise ValueError(
                    "Bridge max_step_s must resolve the gate RC time constant"
                )
            self.limits.update(self.charge.limits)
        if self.thermal and self.thermal.limit is not None:
            self.limits["limit_C"] = self.thermal.limit
            if self.thermal.ambient > self.thermal.limit:
                job.findings.append(
                    dict(
                        check="bridge limit",
                        device="all",
                        time_s=0.0,
                        message=f"Initial junction temperature {self.thermal.ambient:g} °C above {self.thermal.limit:g} °C",
                    )
                )
        if self.thermal and self.thermal.sink and self.thermal.sink.limit is not None:
            self.limits["sink_limit_C"] = self.thermal.sink.limit
            if self.thermal.ambient > self.thermal.sink.limit:
                job.findings.append(
                    dict(
                        check="bridge limit",
                        device="sink",
                        time_s=0.0,
                        message=f"Initial sink temperature {self.thermal.ambient:g} °C above {self.thermal.sink.limit:g} °C",
                    )
                )
        self.previous = set()
        self.history = []
        self.summary = self.state()
        if getattr(self, "continuous", False):
            return
        if not self.charge:
            job.gate["limits"].append("Ideal gate voltage sources without gate charge.")
        if not self.thermal:
            job.gate["limits"].append("No semiconductor temperature feedback.")
        job.gate["limits"].append(
            "Four identical ngspice VDMOS devices with body "
            "diodes. Each output capacitor starts at half the bus voltage. Prescribed driver ramps. PWM off selects both low sides. Shutdown commands off for "
            "all gates but leaves the ideal bidirectional bus connected. No DC link impedance, "
            "reverse recovery, parasitic wiring or avalanche. Command voltage differs "
            "from terminal voltage. Peaks cover ngspice samples only. First sample held back to interval "
            "start for power integration. Energy residual compares terminal work with both bus-side "
            "and winding-side energy over each interval, excluding mechanical integration error. "
            "No electrical step convergence claim."
        )

    def state(self):
        state = {}
        if self.charge:
            state["gate_stored_J"] = self.charge.energy()
        if self.thermal:
            if self.thermal.die:
                state.update(self.thermal.die.summary)
            elif self.thermal.sink:
                state.update(self.thermal.sink.summary)
            state["junction_C"] = self.thermal.temperature.copy()
            state["hottest_junction_C"] = state.get(
                "peak_die_C", max(self.thermal.temperature.values())
            )
        return state

    def command(self, voltage, enabled):
        if voltage and abs(voltage) != self.bus:
            raise ValueError(
                "Bridge commands must be zero or the signed bus voltage. Use PWM to vary duty"
            )
        self.next = (
            set()
            if not enabled
            else {"AH", "BL"}
            if voltage > 0
            else {"AL", "BH"}
            if voltage < 0
            else {"AL", "BL"}
        )

    def gate(self, name):
        if name in self.previous:
            return (
                str(self.vg) if name in self.next else f"PWL(0 {self.vg} {self.fall} 0)"
            )
        if name not in self.next:
            return "0"
        start = self.fall + self.dead
        return f"PWL(0 0 {start} 0 {start + self.rise} {self.vg})"

    def connect(self, lines, signals):
        lines.extend(
            [
                f"Vsupply bus 0 {self.bus}",
                ".options method=trap bypass=0 itl4=100 trtol=1 chgtol=1e-18 reltol=1e-7 abstol=1e-12 vntol=1e-9",
            ]
        )
        signals.update(bus_A="i(vsupply)", a_V="v(a)", b_V="v(b)")
        for node, value in self.initial.items():
            lines.append(f"Resr{node} {node} c{node} {self.esr}")
            signals["c" + node + "_V"] = f"v(c{node})"
            lines.append(f"C{node} c{node} 0 {self.capacitance} IC={value}")
        for name, (drain, source) in self.devices.items():
            if self.charge:
                self.charge.connect(lines, signals, name, source, self.gate(name), self)
            else:
                lines.append(f"V{name} g{name} {source} {self.gate(name)}")
            vt, rd, rs = self.vt, self.rd, self.rs
            if self.thermal:
                vt, rd, rs = self.thermal.parameters(name, vt, rd, rs)
            lines.append(
                f".model channel{name} VDMOS (nchan vto={vt} kp={self.beta} is={self.junction} rs={rs})"
            )
            lines.append(f"Vsense{name} {drain} r{name} 0")
            lines.append(f"R{name} r{name} d{name} {rd}")
            signals[name + "_A"] = f"i(vsense{name})"
            lines.append(f"M{name} d{name} g{name} {source} channel{name}")
            signals[name + "_V"] = f"v(g{name})"
        self.previous = self.next

    def capacitor_energy(self):
        return 0.5 * self.capacitance * sum(v * v for v in self.initial.values())

    def observe(self, step, result, winding_J):
        raw = result["raw"]
        t = np.asarray(result["raw_time_s"])
        bus = -np.asarray(raw["bus_A"])
        terminal = np.subtract(raw["a_V"], raw["b_V"])
        power = self.bus * bus
        loss = np.zeros_like(t)
        gate_before = self.charge.energy() if self.charge else 0.0
        gate_power = np.zeros_like(t)
        gate_loss = np.zeros_like(t)
        devices = {}
        vds, gate_current, gate_voltage, temperatures, extra = {}, {}, {}, {}, {}

        for name, (d, s) in self.devices.items():
            drop = np.subtract(
                raw[d + "_V"] if d != "bus" else self.bus,
                raw[s + "_V"] if s != "0" else 0,
            )
            vds[name] = np.abs(drop)
            dissipated = drop * raw[name + "_A"]
            loss += dissipated
            if self.thermal:
                devices[name] = dissipated
                extra[name + "_device_W"] = dissipated
            if self.charge:
                source = np.asarray(raw[s + "_V"]) if s != "0" else 0.0
                command, current = self.charge.observe(name, raw, source)
                gate_power += command * current
                gate_loss += self.charge.resistance * current**2
                gate_current[name] = abs(current)
                gate_voltage[name] = np.abs(np.asarray(raw[name + "_V"]) - source)
                extra[name + "_charge_C"] = self.charge.capacitance * (
                    np.asarray(raw[name + "_V"]) - source
                )
                extra[name + "_gate_A"] = current
                extra[name + "_command_V"] = command
        snubber_loss = np.zeros_like(t)
        before = self.capacitor_energy()
        for node in self.initial:
            snubber_loss += (
                np.subtract(raw[node + "_V"], raw["c" + node + "_V"]) ** 2 / self.esr
            )
            self.initial[node] = raw["c" + node + "_V"][-1]

        loss += snubber_loss
        sink = {}
        if self.thermal:
            temperatures, readings = self.thermal.observe(
                step, t, devices, snubber_loss + gate_loss
            )
            extra.update(readings)
            if self.thermal.sink:
                sink["sink"] = readings["sink_C"]

        def average(values):
            return number(float((t[0] * values[0] + np.trapezoid(values, t)) / self.dt))

        for i, offset in enumerate(t):
            row = dict(
                time_s=float((step - 1) * self.dt + offset),
                bus_A=float(bus[i]),
                terminal_V=float(terminal[i]),
                winding_A=raw["current_A"][i],
                loss_W=float(loss[i] + gate_loss[i]),
            )
            for name, (_, source) in self.devices.items():
                row[name + "_Vgs"] = raw[name + "_V"][i] - (
                    raw[source + "_V"][i] if source != "0" else 0
                )
                row[name + "_A"] = raw[name + "_A"][i]
                row[name + "_Vds_abs"] = float(vds[name][i])
            row.update({key: float(values[i]) for key, values in extra.items()})
            self.history.append(row)
        for key, signals in [
            ("max_bus_A", {"bus": np.abs(bus)}),
            ("max_vds_V", vds),
            ("max_abs_vgs_V", gate_voltage),
            ("max_gate_A", gate_current),
            ("limit_C", temperatures),
            ("sink_limit_C", sink),
        ]:
            if key not in self.limits:
                continue
            for name, values in signals.items():
                i = int(values.argmax())
                if values[i] > self.limits[key]:
                    at = float((step - 1) * self.dt + t[i])
                    self.job.findings.append(
                        dict(
                            check="bridge limit",
                            device=name,
                            time_s=at,
                            message=f"{name} {key} reached {values[i]:g} above {self.limits[key]:g} at {at:g} s",
                        )
                    )
        # Check both sides of the terminals independently. This also catches
        # spurious loss of inductor current during diode commutation.
        terminal_J = average(terminal * raw["current_A"]) * self.dt
        bridge_J = average(power - loss) * self.dt - (self.capacitor_energy() - before)
        gate_error = 0.0
        if self.charge:
            gate_error = average(gate_power - gate_loss) * self.dt - (
                self.charge.energy() - gate_before
            )
        loss += gate_loss
        residual = number(
            max(
                abs(terminal_J - bridge_J), abs(terminal_J - winding_J), abs(gate_error)
            )
        )
        if residual > self.tolerance:
            self.job.findings.append(
                dict(
                    check="bridge energy",
                    severity="ERROR",
                    step=step,
                    message=f"Interval ending at step {step} has {residual:g} J imbalance "
                    f"above {self.tolerance:g} J. Inspect solver steps and switching waveforms.",
                )
            )
        self.summary = dict(
            **self.state(),
            energy_residual_J=residual,
            snubber_stored_J=self.capacitor_energy(),
            previous_terminal_V=average(terminal),
            previous_bus_W=average(power),
            previous_peak_bus_A=float(abs(bus).max()),
            previous_peak_vds_V=float(max(v.max() for v in vds.values())),
        )
        if self.charge:
            self.summary.update(
                gate_residual_J=abs(gate_error),
                previous_gate_W=average(gate_power),
                previous_gate_loss_W=average(gate_loss),
            )
        return average(loss), loss.tolist()
