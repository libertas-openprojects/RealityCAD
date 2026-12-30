"""Full-order thermal response of replicated STEP dies, optionally on a common sink."""

import numpy as np
from scipy.linalg import block_diag, eigh
from scipy.special import hyp1f1

from .study import check_keys, number
from .volume import assemble
from .evidence import label


class DieNetwork:
    """Use every generalized thermal eigenmode of the NGSolve H1 matrices."""

    def __init__(self, job, spec, junctions):
        check_keys(
            spec,
            "part source mesh_mm volume_tolerance_rel conductivity_W_mK source_axis energy_tolerance_J",
        )
        label(spec["source"])
        self.tolerance = number(spec["energy_tolerance_J"], positive=True)
        self.names = list(junctions.temperature)
        self.sink = junctions.sink
        self.job = job
        self.ambient = junctions.ambient
        data = assemble(job, spec, "bridge-die")
        xyz = data["xyz"]
        n = self.n = len(xyz)
        axis = spec["source_axis"]
        if axis not in ("X+", "X-", "Y+", "Y-", "Z+", "Z-", "uniform"):
            raise ValueError("Select a signed die heating axis or uniform")
        shape = np.ones(n)
        if axis != "uniform":
            x = xyz[:, "XYZ".index(axis[0])]
            shape = (x - x.min()) / np.ptp(x)
            if axis.endswith("-"):
                shape = 1 - shape
        mass = data["mass"]
        self.active = mass @ shape
        self.active /= self.active.sum()
        capacity = mass.toarray() * junctions.capacity / mass.sum()
        boundary = data["surface"].toarray()
        boundary /= boundary.sum() * junctions.resistance
        path = boundary.sum(axis=1)
        local = (
            data["conductance"].toarray()
            * number(spec["conductivity_W_mK"], positive=True)
            + boundary
        )
        count = len(self.names)
        C = block_diag(
            *([capacity] * count + ([[self.sink.capacity[-1]]] if self.sink else []))
        )
        K = block_diag(
            *(
                [local] * count
                + (
                    [[1 / self.sink.resistance + count * path.sum()]]
                    if self.sink
                    else []
                )
            )
        )
        loads = np.zeros((len(K), count + int(bool(self.sink))))
        self.sections = [slice(i * n, (i + 1) * n) for i in range(count)]
        for i, section in enumerate(self.sections):
            loads[section, i] = self.active
            if self.sink:
                K[-1, section] = K[section, -1] = -path
        if self.sink:
            loads[-1, -1] = 1.0
            for (i, j), g in self.sink.links.items():
                difference = loads[:, i] - loads[:, j]
                K += g * np.outer(difference, difference)
        self.rates, self.basis = eigh(K, C)
        if self.rates.min() <= 0 or not np.isfinite(self.rates).all():
            raise ValueError("Unresolved die thermal time constants")
        self.forcing = loads.T @ self.basis
        self.storage = C.sum(axis=0) @ self.basis
        self.cooling = K.sum(axis=0) @ self.basis
        self.path = path
        self.state = np.zeros(len(K))
        self.meta = dict(
            part=spec["part"],
            xyz_mm=xyz.tolist(),
            relative_source=shape.tolist(),
            volume_error_rel=data["mesh_error"],
            modes=len(K),
        )
        self.summary = dict(
            die_temperature_C={name: [self.ambient] * n for name in self.names},
            peak_die_C=self.ambient,
            thermal_stored_J=0.0,
        )
        job.gate["limits"].append(
            "NGSolve linear tetrahedral die template repeated per transistor. Capacity spread uniformly by volume. "
            "Total thermal conductance spread over all surfaces. Power uniform or linearly graded along the declared axis. "
            "Full SciPy generalized eigenbasis with linear power interpolation. Active-region weighted temperature feeds the next electrical step. "
            "Limits use nodal peaks at electrical samples. No within-element peaks, temperature-dependent conductivity or extracted die layout. "
            "Direct links, if supplied, connect active-region averages."
        )

    def advance(self, step, t, devices, auxiliary):
        inputs = [devices[name] for name in self.names]
        if self.sink:
            inputs.append(auxiliary if self.sink.auxiliary else np.zeros_like(t))
        inputs = np.column_stack(inputs)
        dt = np.diff(t, prepend=0.0)
        applied = float(t[0] * inputs[0].sum() + np.trapezoid(inputs.sum(axis=1), t))
        start_energy = float(self.state @ self.storage)
        rejected = 0.0
        # Chunk only the output grid, carrying the exact modal endpoint across chunks.
        values = []
        for a in range(0, len(t), 256):
            self.job.checkpoint()
            length = dt[a : a + 256, None]
            x = length * self.rates
            p = inputs[a : a + 256] @ self.forcing
            initial = np.vstack([inputs[max(0, a - 1)] @ self.forcing, p[:-1]])
            delta = p - initial
            decay = np.exp(-x)
            linear = 0.5 * hyp1f1(1, 3, -x)
            constant = hyp1f1(1, 2, -x)
            force = length * (initial * constant + delta * linear)
            areas = length**2 * (initial * linear + delta / 6 * hyp1f1(1, 4, -x))
            states = np.empty_like(p)
            prior = self.state
            for i in range(len(p)):
                areas[i] += length[i] * constant[i] * prior
                states[i] = decay[i] * prior + force[i]
                prior = states[i]
            self.state = prior.copy()
            rejected += float(areas.sum(axis=0) @ self.cooling)
            values.append(states @ self.basis.T)
        rise = np.vstack(values)
        if not np.isfinite(rise).all():
            raise ValueError("Invalid die temperatures")
        stored = number(float(self.state @ self.storage))
        error = number(abs(applied - rejected - stored + start_energy))
        if error > self.tolerance or self.sink and error > self.sink.tolerance:
            self.job.findings.append(
                dict(
                    check="bridge thermal energy",
                    severity="ERROR",
                    step=step,
                    message=f"Die thermal imbalance {error:g} J at step {step}",
                )
            )
        traces, extra, fields = {}, {}, {}
        sink = rise[:, -1] if self.sink else np.zeros_like(t)
        for name, section in zip(self.names, self.sections, strict=True):
            local = rise[:, section]
            fields[name] = (local[-1] + self.ambient).tolist()
            traces[name] = local.max(axis=1) + self.ambient
            extra[name + "_minimum_C"] = local.min(axis=1) + self.ambient
            extra[name + "_active_C"] = local @ self.active + self.ambient
            if self.sink:
                extra[name + "_to_sink_W"] = local @ self.path - sink * self.path.sum()
        self.summary = dict(
            die_temperature_C=fields,
            peak_die_C=max(max(v) for v in fields.values()),
            thermal_stored_J=stored,
            thermal_residual_J=error,
            previous_thermal_input_J=applied,
            previous_rejected_J=rejected,
        )
        if self.sink:
            self.summary["sink_C"] = float(sink[-1] + self.ambient)
            extra.update(
                sink_C=sink + self.ambient,
                sink_to_ambient_W=sink / self.sink.resistance,
            )
            for (i, j), g in self.sink.links.items():
                a, b = self.names[i], self.names[j]
                extra[f"{a}_to_{b}_W"] = g * (
                    extra[a + "_active_C"] - extra[b + "_active_C"]
                )
        return traces, extra
