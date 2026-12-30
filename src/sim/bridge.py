"""Generate a four-device NMOS bridge for the ngspice winding adapter."""

import numpy as np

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
            "max_vds_V max_bus_A",
        )
        label(spec["source"])
        self.job, self.dt = job, dt
        self.bus = abs(
            number(job.record["scenario"]["request"]["circuit"]["voltage_V"])
        )
        if not self.bus:
            raise ValueError("Bridge requires a nonzero fixed supply")
        self.vg = number(spec["gate_V"], positive=True)
        vt = number(spec["threshold_V"], positive=True)
        beta = number(spec["beta_A_V2"], positive=True)
        junction = number(spec["junction_A"], positive=True)
        self.capacitance = number(spec["snubber_F"], positive=True)
        self.tolerance = number(spec["energy_tolerance_J"], positive=True)
        self.esr = number(spec["snubber_ohm"], positive=True)
        self.initial = dict(a=self.bus / 2, b=self.bus / 2)
        self.rd = number(spec["drain_ohm"], positive=True)
        rs = number(spec["source_ohm"], positive=True)
        self.model = (
            f".model channel VDMOS (nchan vto={vt} kp={beta} is={junction} rs={rs})"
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
        self.previous = set()
        self.history = []
        self.summary = {}
        job.gate["limits"].append(
            "Four identical ngspice VDMOS devices with body "
            "diodes. Each output capacitor starts at half the bus voltage. Prescribed gate-source ramps. PWM off selects both low sides. Shutdown disables "
            "all gates but leaves the ideal bidirectional bus connected. No DC link impedance, gate charge, "
            "reverse recovery, parasitic wiring, avalanche or temperature feedback. Command voltage differs "
            "from terminal voltage. Peaks cover ngspice samples only. First sample held back to interval "
            "start for power integration. Energy residual compares terminal work with both bus-side "
            "and winding-side energy over each interval, excluding mechanical integration error. "
            "No electrical step convergence claim."
        )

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
                self.model,
                ".options method=trap bypass=0 itl4=100 trtol=1 chgtol=1e-18 reltol=1e-7 abstol=1e-12 vntol=1e-9",
            ]
        )
        signals.update(bus_A="i(vsupply)", a_V="v(a)", b_V="v(b)")
        for node, value in self.initial.items():
            lines.append(f"Resr{node} {node} c{node} {self.esr}")
            signals["c" + node + "_V"] = f"v(c{node})"
            lines.append(f"C{node} c{node} 0 {self.capacitance} IC={value}")
        for name, (drain, source) in self.devices.items():
            lines.append(f"V{name} g{name} {source} {self.gate(name)}")
            lines.append(f"Vsense{name} {drain} r{name} 0")
            lines.append(f"R{name} r{name} d{name} {self.rd}")
            lines.append(f"M{name} d{name} g{name} {source} channel")
            signals[name + "_A"] = f"i(vsense{name})"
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
        vds = {}
        for name, (d, s) in self.devices.items():
            drop = np.subtract(
                raw[d + "_V"] if d != "bus" else self.bus,
                raw[s + "_V"] if s != "0" else 0,
            )
            vds[name] = np.abs(drop)
            loss += drop * raw[name + "_A"]
        before = self.capacitor_energy()
        for node in self.initial:
            loss += (
                np.subtract(raw[node + "_V"], raw["c" + node + "_V"]) ** 2 / self.esr
            )
            self.initial[node] = raw["c" + node + "_V"][-1]

        def average(values):
            return number(float((t[0] * values[0] + np.trapezoid(values, t)) / self.dt))

        for i, offset in enumerate(t):
            row = dict(
                time_s=float((step - 1) * self.dt + offset),
                bus_A=float(bus[i]),
                terminal_V=float(terminal[i]),
                winding_A=raw["current_A"][i],
                loss_W=float(loss[i]),
            )
            for name, (_, source) in self.devices.items():
                row[name + "_Vgs"] = raw[name + "_V"][i] - (
                    raw[source + "_V"][i] if source != "0" else 0
                )
                row[name + "_A"] = raw[name + "_A"][i]
                row[name + "_Vds_abs"] = float(vds[name][i])
            self.history.append(row)
        for key, signals in [("max_bus_A", {"bus": np.abs(bus)}), ("max_vds_V", vds)]:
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
        residual = number(max(abs(terminal_J - bridge_J), abs(terminal_J - winding_J)))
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
            energy_residual_J=residual,
            snubber_stored_J=self.capacitor_energy(),
            previous_terminal_V=average(terminal),
            previous_bus_W=average(power),
            previous_peak_bus_A=float(abs(bus).max()),
            previous_peak_vds_V=float(max(v.max() for v in vds.values())),
        )
        return average(loss), loss.tolist()
