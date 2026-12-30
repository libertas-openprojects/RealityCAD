"""Sampled synchronous bridge with winding current carried between ngspice solves."""

import numpy as np

from .study import check_keys, number
from .evidence import label
from .networks import solve


class InductiveDrive:
    def __init__(self, job, spec, dt, ring=None):
        self.ring = ring
        nodes = job.record["scenario"]["request"].get("heat", {}).get("nodes", {})
        self.joule = None
        if any(
            node.get("bridge_heat") or node.get("ring_heat") or node.get("motor")
            for node in nodes.values()
        ):
            self.joule = dict(time_s=[0.0], winding_W=[0.0])
            if ring:
                self.joule["ring_W"] = [0.0]
        check_keys(
            spec,
            "inductance_H source",
            "period_steps on_steps driver_ohm limit_A bridge",
        )
        label(spec["source"])
        self.job, self.dt = job, dt
        self.inductance = self.air_inductance = number(
            spec["inductance_H"], positive=True
        )
        self.driver = number(spec.get("driver_ohm", 0))
        if self.driver < 0:
            raise ValueError("Negative bridge resistance")
        if ("period_steps" in spec) != ("on_steps" in spec):
            raise ValueError("Supply both PWM period and on time")
        self.period, self.on = spec.get("period_steps", 1), spec.get("on_steps", 1)
        if (
            type(self.on) is not int
            or type(self.period) is not int
            or self.period <= 0
            or not 0 <= self.on <= self.period
        ):
            raise ValueError("Invalid PWM sample counts")
        self.limit = (
            number(spec["limit_A"], positive=True) if "limit_A" in spec else None
        )
        self.current = self.peak = self.driver_loss = 0.0
        self.bridge = None
        if "bridge" in spec:
            from .bridge import Bridge

            if "driver_ohm" in spec:
                raise ValueError("Use the MOSFET bridge or driver_ohm, not both")
            if "nonlinear" in spec["bridge"]:
                from .continuous_bridge import ContinuousBridge

                if ring or any(node.get("bridge_heat") for node in nodes.values()):
                    raise ValueError(
                        "Continuous bridge excludes passive loops and bridge_heat"
                    )
                self.bridge = ContinuousBridge(job, spec["bridge"], dt)
                return
            self.bridge = Bridge(job, spec["bridge"], dt)
            if self.joule is not None:
                self.joule["bridge_W"] = [0.0]
            job.gate["limits"].append(
                "Winding current starts at zero. EMF and mechanical effort held "
                "per step. Trips evaluated at sample boundaries using adaptive current peaks."
            )
            return
        job.gate["limits"].append(
            "ngspice series RL winding starts at zero current. Ideal synchronous "
            "bridge shorts the winding during off steps and after shutdown. EMF, resistance and "
            "mechanical effort held per step. Copper and bridge losses use adaptive current samples. "
            "Trip decisions at sample boundaries only. No diode drops, switch transitions or driver heating feedback."
        )

    def advance(self, step):
        """Integrate the preceding interval before sampling the next control action."""
        if not step:
            return 0.0
        if getattr(self.bridge, "continuous", False):
            return self.bridge.advance(step, self)
        lines = ["Winding current"]
        signals = {"current_A": "i(lmotor)"}
        if self.bridge:
            self.bridge.connect(lines, signals)
            a, b = "a", "b"
        else:
            lines.append(f"Vdrive 1 0 {self.applied}")
            a, b = "1", "0"
        lines.extend(
            [
                f"Rseries {a} 2 {self.ohms + self.driver}",
                f"Lmotor 2 3 {self.inductance} IC={self.current}",
                f"Vback 3 {b} {self.emf}",
            ]
        )
        if self.ring:
            self.ring.connect(lines, signals)
        result = solve(
            self.job,
            f"winding-current-{step}",
            dict(dt_s=self.dt, steps=1),
            lines,
            signals,
            initial=True,
            max_step=min(
                (
                    part.max_step
                    for part in (self.bridge, self.ring)
                    if part and part.max_step
                ),
                default=None,
            ),
        )
        t = np.r_[0.0, result["raw_time_s"]]
        current = np.r_[self.current, result["raw"]["current_A"]]
        if np.any(np.diff(t) < 0) or t[-1] != self.dt:
            raise ValueError("Incomplete motor current interval")
        if self.bridge:
            winding_J = 0.5 * self.inductance * (current[-1] ** 2 - self.current**2)
            winding_J += np.trapezoid(current * (self.ohms * current + self.emf), t)
        if self.ring:
            initial = self.ring.energy(self.current)
            work, ring_power = self.ring.advance(step, t, result["raw"])
            if self.bridge:
                winding_J += work + self.ring.energy(current[-1]) - initial
        if self.bridge:
            self.driver_loss, loss = self.bridge.observe(step, result, float(winding_J))
        if self.joule is not None:
            # The initial sample already belongs to the previous interval.
            times = [(step - 1) * self.dt + offset for offset in result["raw_time_s"]]
            times[-1] = step * self.dt
            if any(a >= b for a, b in zip([self.joule["time_s"][-1], *times], times)):
                raise ValueError("Unresolved thermal timestamps in current trace")
            self.joule["time_s"].extend(times)
            if self.bridge:
                self.joule["bridge_W"].extend(loss)
            self.joule["winding_W"].extend((current[1:] ** 2 * self.ohms).tolist())
            if self.ring:
                self.joule["ring_W"].extend(ring_power)
        self.current = float(current[-1])
        self.peak = float(np.abs(current).max())
        mean_square = number(float(np.trapezoid(current**2, t) / self.dt))
        if not self.bridge:
            self.driver_loss = self.driver * mean_square
        return self.ohms * mean_square

    def command(self, motor, step, velocity, powered, spec):
        overload = self.limit is not None and self.peak > self.limit
        if overload:
            self.job.findings.append(
                dict(
                    check="overcurrent",
                    parts=[motor.part],
                    interface=motor.key,
                    message=f"{motor.part} winding peaked at {self.peak:g} A before step {step}, limit {self.limit:g} A",
                )
            )
        trip = powered and overload and motor.protect
        enabled = powered and not trip
        self.applied = (
            spec["voltage_V"] if enabled and step % self.period < self.on else 0.0
        )
        if self.bridge:
            self.bridge.command(self.applied, enabled)
        self.emf = number(velocity * motor.gain)
        self.ohms = spec["resistors"][0][2]
        stored = 0.5 * self.inductance * self.current**2
        if self.ring:
            stored += self.ring.energy(self.current)
        return dict(
            powered=enabled,
            applied_V=self.applied,
            current_A=self.current,
            trip=trip,
            back_emf_V=self.emf,
            effort=number(self.current * motor.gain),
            previous_peak_A=self.peak,
            **(
                {}
                if getattr(self.bridge, "continuous", False)
                else dict(previous_driver_loss_W=self.driver_loss)
            ),
            stored_J=number(stored),
            **(self.bridge.summary if self.bridge else {}),
        )
