"""Simultaneous junction and sink heat transfer at electrical sample times."""

import numpy as np
from scipy.special import hyp1f1

from .study import check_keys, number
from .evidence import label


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


class SharedSink:
    """A thermal star with optional additional reciprocal junction paths.

    The junction resistances terminate at the sink. Its resistance is the
    only path to ambient. Temperatures are relative to ambient internally.
    """

    def __init__(self, job, spec, junctions):
        check_keys(
            spec,
            "source thermal_K_W capacity_J_K energy_tolerance_J",
            "links limit_C include_auxiliary",
        )
        label(spec["source"])
        self.devices = list(junctions.temperature)
        self.ambient = junctions.ambient
        self.limit = number(spec["limit_C"]) if "limit_C" in spec else None
        self.tolerance = number(spec["energy_tolerance_J"], positive=True)
        self.auxiliary = spec.get("include_auxiliary", False)
        if type(self.auxiliary) is not bool:
            raise ValueError("include_auxiliary must be boolean")
        self.resistance = number(spec["thermal_K_W"], positive=True)
        self.capacity = np.array(
            [junctions.capacity] * len(self.devices)
            + [number(spec["capacity_J_K"], positive=True)]
        )
        self.rise = np.zeros_like(self.capacity)
        self.paths = 1 / junctions.resistance
        matrix = np.zeros((len(self.capacity), len(self.capacity)))

        def link(i, j, g):
            matrix[i, i] += g
            matrix[j, j] += g
            matrix[i, j] -= g
            matrix[j, i] -= g

        for i in range(len(self.devices)):
            link(i, -1, self.paths)
        matrix[-1, -1] += 1 / self.resistance
        self.links = {}
        links = spec.get("links", [])
        if not isinstance(links, list):
            raise ValueError("Shared sink links must be a list of thermal paths")
        for path in links:
            check_keys(path, "from to thermal_K_W")
            a, b = path["from"], path["to"]
            if a not in self.devices or b not in self.devices or a == b:
                raise ValueError("Sink links require two distinct bridge devices")
            i, j = self.devices.index(a), self.devices.index(b)
            if (i, j) in self.links or (j, i) in self.links:
                raise ValueError("Duplicate thermal path between bridge devices")
            self.links[i, j] = g = 1 / number(path["thermal_K_W"], positive=True)
            link(i, j, g)
        # With u = sqrt(C) (T-Ta), the rate matrix is real symmetric.
        # Its orthogonal eigenvectors decouple the system into scalar RCs.
        scale = np.sqrt(self.capacity)
        rate = matrix / np.outer(scale, scale)
        if not np.isfinite(rate).all():
            raise ValueError("Nonfinite bridge thermal conductance")
        self.rates, modes = np.linalg.eigh(rate)
        if not np.isfinite(self.rates).all() or self.rates.min() <= 0:
            raise ValueError("Unresolved bridge cooling time constants")
        self.basis = modes / scale[:, None]
        self.job = job
        self.summary = dict(sink_C=self.ambient, thermal_stored_J=0.0)
        job.gate["limits"].append(
            "Shared lumped sink initially at fixed ambient temperature. Junction thermal_K_W now ends at the sink. "
            "Linear reciprocal paths, constant capacities and fixed sink-to-ambient resistance. "
            "No spatial heat spread within a node, airflow solution or automatic extraction from STEP. "
            "Peaks checked at circuit samples only. "
            + (
                "Gate resistor and snubber losses enter the sink."
                if self.auxiliary
                else "Gate resistor and snubber losses excluded from the sink."
            )
        )

    def advance(self, step, t, devices, auxiliary):
        inputs = np.column_stack(
            [devices[name] for name in self.devices]
            + [auxiliary if self.auxiliary else np.zeros_like(t)]
        )
        power = inputs @ self.basis
        initial = (self.rise * self.capacity) @ self.basis
        modes = np.column_stack(
            [
                junction_trace(t, power[:, i], initial[i], 0.0, 1 / rate, 1.0)
                for i, rate in enumerate(self.rates)
            ]
        )
        rise = modes @ self.basis.T
        if not np.isfinite(rise).all():
            raise ValueError("Invalid shared sink temperature")
        # Integral of each exponential mode over a segment with linear
        # input. This measures rejected heat independently of stored heat.
        dt = np.diff(t, prepend=0.0)[:, None]
        x = dt * self.rates
        prior = np.vstack([initial, modes[:-1]])
        start = np.vstack([power[0], power[:-1]])
        area = dt * (
            prior * hyp1f1(1, 2, -x)
            + dt
            * (start * 0.5 * hyp1f1(1, 3, -x) + (power - start) / 6 * hyp1f1(1, 4, -x))
        )
        rejected = number(float(area.sum(axis=0) @ self.basis[-1] / self.resistance))
        applied = number(
            float(t[0] * inputs[0].sum() + np.trapezoid(inputs.sum(axis=1), t))
        )
        change = float((rise[-1] - self.rise) @ self.capacity)
        residual = number(abs(applied - rejected - change))
        if residual > self.tolerance:
            self.job.findings.append(
                dict(
                    check="bridge thermal energy",
                    severity="ERROR",
                    step=step,
                    message=f"Bridge thermal imbalance {residual:g} J exceeds {self.tolerance:g} J at step {step}",
                )
            )
        self.rise = rise[-1].copy()
        sink = rise[:, -1] + self.ambient
        self.summary = dict(
            sink_C=float(sink[-1]),
            thermal_stored_J=float(self.rise @ self.capacity),
            thermal_residual_J=residual,
            previous_thermal_input_J=applied,
            previous_rejected_J=rejected,
        )
        extra = dict(sink_C=sink, sink_to_ambient_W=rise[:, -1] / self.resistance)
        traces = {}
        for i, name in enumerate(self.devices):
            traces[name] = rise[:, i] + self.ambient
            extra[name + "_to_sink_W"] = (rise[:, i] - rise[:, -1]) * self.paths
        for (i, j), g in self.links.items():
            extra[f"{self.devices[i]}_to_{self.devices[j]}_W"] = g * (
                rise[:, i] - rise[:, j]
            )
        return traces, extra
