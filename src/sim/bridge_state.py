"""Explicit state carried across successive ngspice bridge intervals."""

import numpy as np
from scipy.special import hyp1f1

from .study import check_keys, number
from .evidence import label


class GateCharge:
    """Isolated driver with an effective constant gate input capacitance."""

    def __init__(self, job, spec, devices):
        check_keys(spec, "source gate_ohm input_F", "max_abs_vgs_V max_gate_A")
        label(spec["source"])
        self.resistance = number(spec["gate_ohm"], positive=True)
        self.capacitance = number(spec["input_F"], positive=True)
        self.tau = number(self.resistance * self.capacitance, positive=True)
        self.voltages = dict.fromkeys(devices, 0.0)
        self.limits = {
            k: number(spec[k], positive=True)
            for k in ("max_abs_vgs_V", "max_gate_A")
            if k in spec
        }
        job.gate["limits"].append(
            "Isolated resistive driver with constant effective input capacitance. Gates start discharged. "
            "Gate source work includes returned energy. Check source work against capacitor energy change and resistor heat separately from bus work. No Miller feedback, nonlinear capacitance or driver current clamp."
        )

    def connect(self, lines, signals, name, source, command, bridge):
        # Response to a finite ramp with the previous capacitor voltage.
        tau = self.tau
        start = bridge.vg if name in bridge.previous else 0.0
        expr = f"{start}+({self.voltages[name] - start})*exp(-time/{tau})"
        if (name in bridge.previous) != (name in bridge.next):
            rising = name in bridge.next
            delay = bridge.fall + bridge.dead if rising else 0.0
            length = bridge.rise if rising else bridge.fall
            slope = (bridge.vg if rising else -bridge.vg) / length
            # Limit ramp duration before applying its exponential tail.
            # Subtracting two infinite ramps loses precision far past the edge.
            age = f"min({length},max(0,time-{delay}))"
            tail = f"max(0,time-{delay + length})"
            expr += f"+({slope})*({age}-{tau}*(1-exp(-{age}/{tau}))*exp(-{tail}/{tau}))"
        lines.extend(
            [f"V{name} u{name} 0 {command}", f"B{name} g{name} {source} v={expr}"]
        )
        signals[name + "_drive_V"] = f"v(u{name})"

    def energy(self):
        return 0.5 * self.capacitance * sum(v * v for v in self.voltages.values())

    def observe(self, name, raw, source):
        gs = np.asarray(raw[name + "_V"]) - source
        command = np.asarray(raw[name + "_drive_V"])
        self.voltages[name] = number(float(gs[-1]))
        return command, (command - gs) / self.resistance


def junction_trace(t, power, initial, ambient, resistance, capacity):
    """Solve C dT/dt = P - (T-Ta)/R exactly for each linear power segment.

    Hold the first power sample back to t=0 like the electrical work integral.
    The ramp integral uses 1F1(1;3;-x)/2 to avoid cancellation at small x.
    """
    dt = np.diff(t, prepend=0.0)
    x = dt / (resistance * capacity)
    start = np.r_[power[0], power[:-1]]
    change = -np.expm1(-x)
    forcing = resistance * start * change + np.diff(
        power, prepend=power[0]
    ) * dt / capacity * 0.5 * hyp1f1(1, 3, -x)
    rise = initial - ambient
    temperatures = np.empty_like(t, dtype=float)
    for i in range(len(t)):
        rise += forcing[i] - change[i] * rise
        temperatures[i] = ambient + rise
    return temperatures


class Junctions:
    """One local thermal RC per device. Parameters held during each motion step."""

    def __init__(self, job, spec, devices):
        check_keys(
            spec,
            "source ambient_C reference_C thermal_K_W capacity_J_K resistance_per_K threshold_V_K min_C max_C",
            "limit_C",
        )
        label(spec["source"])
        self.ambient = number(spec["ambient_C"])
        self.reference = number(spec["reference_C"])
        self.resistance = number(spec["thermal_K_W"], positive=True)
        self.capacity = number(spec["capacity_J_K"], positive=True)
        self.alpha = number(spec["resistance_per_K"])
        self.slope = number(spec["threshold_V_K"])
        self.low, self.high = number(spec["min_C"]), number(spec["max_C"])
        if not (
            -273.15 < self.low < self.high
            and self.low <= self.reference <= self.high
            and self.low <= self.ambient <= self.high
        ):
            raise ValueError(
                "Specify a valid junction temperature range containing ambient and reference"
            )
        self.limit = number(spec["limit_C"]) if "limit_C" in spec else None
        self.temperature = dict.fromkeys(devices, self.ambient)
        job.gate["limits"].append(
            "Independent junction RCs initially at fixed ambient. Linear power between circuit samples. "
            "Device branch power includes series losses, excludes snubbers and gate resistors. Threshold and drain/source "
            "resistances update at motion boundaries. Fixed diode parameters and transconductance. No die coupling. "
            "bridge_heat independently projects total losses onto the selected node. Its temperature does not feed back."
        )

    def parameters(self, name, vt, rd, rs):
        delta = self.temperature[name] - self.reference
        factor = number(1 + self.alpha * delta, positive=True)
        return number(vt + self.slope * delta, positive=True), rd * factor, rs * factor

    def observe(self, name, t, power):
        trace = junction_trace(
            t,
            power,
            self.temperature[name],
            self.ambient,
            self.resistance,
            self.capacity,
        )
        if (
            not np.isfinite(trace).all()
            or trace.min() < self.low
            or trace.max() > self.high
        ):
            raise ValueError(
                f"{name} junction outside sourced temperature range [{self.low:g}, {self.high:g}] °C"
            )
        self.temperature[name] = float(trace[-1])
        return trace
