"""Charge-preserving motor bridge using causal replay of the ngspice transient."""

import numpy as np

from scipy.integrate import cumulative_trapezoid
from .bridge import Bridge
from .study import check_keys, number
from .networks import solve
from .evidence import label


class ContinuousBridge(Bridge):
    continuous = True

    def __init__(self, job, spec, dt):
        raw = dict(spec)
        model = raw.pop("nonlinear")
        if "gate_charge" in raw or "junctions" in raw:
            raise ValueError(
                "Use the continuous device model without effective gate or sampled junction models"
            )
        super().__init__(job, raw, dt)
        check_keys(
            model,
            "source gate_ohm cgs_F cgd_min_F cgd_max_F slope_per_V cjo_F diode breakdown feedback_rise_s replay_tolerance_A",
            "max_reverse_A max_breakdown_J",
        )
        label(model["source"])
        self.gate_r = number(model["gate_ohm"], positive=True)
        self.ramp = number(model["feedback_rise_s"], positive=True)
        self.replay_limit = number(model["replay_tolerance_A"], positive=True)
        if not self.max_step <= self.ramp < dt:
            raise ValueError("Resolve the feedback ramp within a motion interval")
        cgs, cmin, cmax, slope, cjo = (
            number(model[k], positive=True)
            for k in ("cgs_F", "cgd_min_F", "cgd_max_F", "slope_per_V", "cjo_F")
        )
        if cmin > cmax:
            raise ValueError("Invalid gate-drain capacitance range")
        d = model["diode"]
        check_keys(d, "saturation_A series_ohm transit_s cjo_F")
        self.diode_r = number(d["series_ohm"], positive=True)
        transit = number(d["transit_s"])
        if transit < 0:
            raise ValueError("Negative diode transit time")
        clamp = model["breakdown"]
        check_keys(clamp, "voltage_V reference_A saturation_A series_ohm")
        bv, ibv, isat, self.clamp_r = (
            number(clamp[k], positive=True)
            for k in ("voltage_V", "reference_A", "saturation_A", "series_ohm")
        )
        if bv <= self.bus:
            raise ValueError("Breakdown reference must exceed the bus")
        self.models = [
            f".model channel VDMOS (nchan vto={self.vt} kp={self.beta} is={self.junction} rs={self.rs} cgs={cgs} cgdmin={cmin} cgdmax={cmax} a={slope} cjo={cjo})",
            f".model catch D (is={number(d['saturation_A'], positive=True)} tt={transit} cjo={number(d['cjo_F'], positive=True)})",
            f".model clamp D (is={isat} bv={bv} ibv={ibv})",
        ]
        for key in ("max_reverse_A", "max_breakdown_J"):
            if key in model:
                self.limits[key] = number(model[key], positive=True)
        self.waves = {name: [(0.0, 0.0)] for name in self.devices}
        self.feedback = []
        self.energy = dict.fromkeys(self.devices, 0.0)
        self.reverse = dict.fromkeys(self.devices, 0.0)
        self.charge_in = dict.fromkeys(self.devices, 0.0)
        self.endpoints = []
        job.gate["limits"].append(
            "Continuous ngspice VDMOS transient replayed from the DC operating point through each motor sample. "
            "Fixed winding resistance and inductance. Motion voltage and gates use raised-cosine ramps. Off steps select the low pair. Shutdown discharges all gates with the bus connected. "
            "Nonlinear Cgd, constant Cgs, external transit-time diode and separate parallel breakdown branch. "
            "Reverse current includes junction displacement and leakage. Breakdown energy includes reverse leakage. "
            "No damage, device temperature, external wiring or die heating model. Terminal work includes stored charge, "
            "so bridge heat export is unavailable. Winding work and replayed endpoint current checked independently. Replay checks linearly interpolated winding current only. No full semiconductor energy balance. Inspect electrical step sensitivity."
        )

    def edges(self, w):
        return "0" + "".join(
            f"+({(v - u) / 2})*(1-cos(pi*max(0,min(1,(time-{a})/{b - a}))))"
            for (a, u), (b, v) in zip(w, w[1:])
            if u != v
        )

    def advance(self, step, motor):
        start, end = (step - 1) * self.dt, step * self.dt
        if not self.feedback:
            if motor.emf != 0:
                raise ValueError("Start continuous bridge with zero motion EMF")
            self.feedback = [(0.0, motor.emf)]
            self.ohms = motor.ohms
        elif motor.ohms != self.ohms:
            raise ValueError("Continuous bridge requires fixed winding resistance")
        if start:
            self.feedback.append((start + self.ramp, motor.emf))
        self.feedback.append((end, motor.emf))
        lines = [
            "Continuous motor bridge",
            ".options method=gear reltol=1e-7 abstol=1e-12 vntol=1e-9 itl4=100",
            f"Vbus bus 0 {self.bus}",
            f"Rw a w {self.ohms}",
            f"Lmotor w l {motor.inductance}",
            f"Bback l b v={self.feedback[0][1]}+({self.edges(self.feedback)})",
            *self.models,
        ]
        signals = dict(
            bus="i(vbus)", a="v(a)", b="v(b)", winding="i(lmotor)", feedback="v(l,b)"
        )
        for node in ("a", "b"):
            lines.extend(
                [
                    f"Resr{node} {node} c{node} {self.esr}",
                    f"C{node} c{node} 0 {self.capacitance}",
                ]
            )
            signals["c" + node] = f"v(c{node})"
        for name, (drain, source) in self.devices.items():
            w = self.waves[name]
            enabled = name in self.next
            voltage = self.vg if enabled else 0.0
            if enabled and name not in self.previous:
                delay = start + self.fall + self.dead
                w.extend([(delay, 0.0), (delay + self.rise, self.vg)])
            elif name in self.previous and not enabled:
                w.append((start + self.fall, 0.0))
            if w[-1][0] < end:
                w.append((end, voltage))
            lines.extend(
                [
                    f"B{name} u{name} {source} v={self.edges(w)}",
                    f"Rg{name} u{name} g{name} {self.gate_r}",
                    f"Rd{name} {drain} d{name} {self.rd}",
                    f"M{name} d{name} g{name} {source} channel",
                    f"Rf{name} f{name} {drain} {self.diode_r}",
                    f"Df{name} {source} f{name} catch",
                    f"Rc{name} {drain} k{name} {self.clamp_r}",
                    f"Dc{name} {source} k{name} clamp",
                ]
            )
            for prefix in ("g", "u", "d", "f", "k"):
                signals[prefix + name] = f"v({prefix}{name})"
        self.previous = self.next
        out = solve(
            self.job,
            f"switching-{step}",
            dict(dt_s=self.dt, steps=step),
            lines,
            signals,
            max_step=self.max_step,
        )
        t = np.asarray(out["raw_time_s"])
        if (
            t[0] != 0
            or not np.isclose(t[-1], end, rtol=1e-12, atol=0)
            or np.any(np.diff(t) <= 0)
        ):
            raise ValueError("Incomplete bridge transient")
        times = np.r_[start, t[t > start]]
        times[-1] = end
        raw = {k: np.interp(times, t, v) for k, v in out["raw"].items()}
        current = raw["winding"]
        replay = max(
            [
                abs(np.interp(i * self.dt, t, out["raw"]["winding"]) - value)
                for i, value in enumerate([0.0, *self.endpoints])
            ]
        )
        if replay > self.replay_limit:
            raise ValueError(
                f"Replayed winding mismatch {replay:g} A above {self.replay_limit:g} A"
            )
        self.endpoints.append(float(current[-1]))
        terminal = raw["a"] - raw["b"]
        bus = -raw["bus"]

        def integrated(values):
            return float(np.trapezoid(values, times))

        work = integrated(current * (terminal - raw["feedback"] - self.ohms * current))
        residual = abs(
            work - 0.5 * motor.inductance * (current[-1] ** 2 - current[0] ** 2)
        )
        if residual > self.tolerance:
            self.job.findings.append(
                dict(
                    check="bridge energy",
                    severity="ERROR",
                    step=step,
                    message=f"Motor winding imbalance {residual:g} J above {self.tolerance:g} J",
                )
            )

        def limit(key, name, values):
            if key in self.limits and values.max() > self.limits[key]:
                i = int(values.argmax())
                self.job.findings.append(
                    dict(
                        check="bridge limit",
                        device=name,
                        time_s=float(times[i]),
                        message=f"{name} {key} reached {values[i]:g} above {self.limits[key]:g}",
                    )
                )

        limit("max_bus_A", "bus", abs(bus))
        traces = dict(
            bus_A=bus,
            terminal_V=terminal,
            winding_A=current,
            back_emf_V=raw["feedback"],
        )
        known = sum((raw[n] - raw["c" + n]) ** 2 / self.esr for n in ("a", "b"))
        peak = 0.0
        for name, (drain, source) in self.devices.items():
            d = raw[drain] if drain != "bus" else self.bus
            s = raw[source] if source != "0" else 0.0
            vds = d - s
            gate = (raw["u" + name] - raw["g" + name]) / self.gate_r
            channel = (d - raw["d" + name]) / self.rd
            diode = (raw["f" + name] - d) / self.diode_r
            clamp = (d - raw["k" + name]) / self.clamp_r
            breakdown = np.maximum(clamp, 0) * np.maximum(vds, 0)
            known += (
                gate**2 * self.gate_r
                + channel**2 * self.rd
                + diode**2 * self.diode_r
                + clamp**2 * self.clamp_r
            )
            cumulative = self.energy[name] + cumulative_trapezoid(
                breakdown, times, initial=0.0
            )
            limit("max_breakdown_J", name, cumulative)
            self.energy[name] = float(cumulative[-1])
            self.charge_in[name] += integrated(np.maximum(gate, 0.0))
            self.reverse[name] += integrated(np.maximum(-diode, 0.0))
            limit("max_vds_V", name, abs(vds))
            limit("max_reverse_A", name, -diode)
            peak = max(peak, float(abs(vds).max()))
            for suffix, values in dict(
                Vgs=raw["g" + name] - s,
                Vds_abs=abs(vds),
                A=channel,
                gate_A=gate,
                command_V=raw["u" + name] - s,
                diode_A=diode,
                breakdown_W=breakdown,
            ).items():
                traces[name + "_" + suffix] = values
        traces["resistor_W"] = known
        for i, time in enumerate(times):
            if i or not self.history:
                self.history.append(
                    dict(
                        time_s=float(time),
                        **{k: float(v[i]) for k, v in traces.items()},
                    )
                )
        self.summary = dict(
            energy_residual_J=residual,
            replay_error_A=float(replay),
            previous_terminal_V=integrated(terminal) / self.dt,
            previous_bus_W=self.bus * integrated(bus) / self.dt,
            previous_peak_bus_A=float(abs(bus).max()),
            previous_peak_vds_V=peak,
            breakdown_J=self.energy.copy(),
            reverse_charge_C=self.reverse.copy(),
            positive_gate_charge_C=self.charge_in.copy(),
            previous_resistor_W=integrated(known) / self.dt,
        )
        motor.current = float(current[-1])
        motor.peak = float(abs(current).max())
        if motor.joule is not None:
            motor.joule["time_s"].extend(times[1:].tolist())
            motor.joule["winding_W"].extend((current[1:] ** 2 * self.ohms).tolist())
        return self.ohms * integrated(current**2) / self.dt
