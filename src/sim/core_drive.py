"""Sample a reversible magnetic core at the solved winding current and pose."""

import numpy as np
from scipy.special import roots_legendre

from .study import check_keys, number
from .spatial_drive import SpatialDrive


class CoilSurface:
    """Integrate external flux through fixed circular turns, excluding self field."""

    def __init__(self, loops, turns, order):
        x, w = roots_legendre(order)
        angle = np.arange(4 * order) * (2 * np.pi / (4 * order))
        directions = np.column_stack(
            (np.cos(angle), np.sin(angle), np.zeros_like(angle))
        )
        points, weights = [], []
        for loop, n in zip(loops, turns, strict=True):
            half_radius = loop.diameter / 4
            r = (x + 1) * half_radius
            normal = loop.orientation.apply([0, 0, 1])
            rays = loop.orientation.apply(directions)
            points.append((loop.position + r[:, None, None] * rays).reshape(-1, 3))
            area = np.repeat(r * w * half_radius * 2 * np.pi / len(angle), len(angle))
            weights.append(n * area[:, None] * normal)
        self.points = np.vstack(points)
        self.weights = np.vstack(weights)

    def linkage(self, sources):
        return number(
            float(sum(np.sum(s.getB(self.points) * self.weights) for s in sources))
        )


class CoreDrive(SpatialDrive):
    """Use d(effort)/dI = d(linkage)/dq for a single reversible coordinate."""

    def __init__(self, job, joint, wrench, loops, turns, options):
        super().__init__(joint, wrench, loops, None, None, None)
        check_keys(options, "probe_A quadrature_order flux_tolerance_Wb")
        self.probe = number(options["probe_A"], positive=True)
        self.tolerance = number(options["flux_tolerance_Wb"], positive=True)
        order = options["quadrature_order"]
        if type(order) is not int or order < 1:
            raise ValueError("Positive integer flux quadrature order required")
        self.surfaces = [CoilSurface(loops, turns, n) for n in (order, 2 * order)]
        self.job, self.part = job, joint["part"]
        self.previous = None
        job.gate["limits"].append(
            "Reversible spatial core. Differential inductance and effort slope "
            "from centered current probes at two widths, using the narrower estimate. "
            "External flux from radial Gauss and uniform azimuth integration over each turn at two "
            "orders. Spreads are observed differences, not error bounds. Excludes winding self field "
            "from flux integration. Supplied inductance is the air value. Local slopes and motion EMF "
            "held over each circuit interval. No nonlinear stored energy, hysteresis, eddy currents, "
            "wire clearance or within-step force checks. Check core mesh, quadrature and step sensitivity."
        )

    def sample(self, position, rotation, index, drive):
        current = drive.current

        def evaluate(amps, actual=False):
            return self.wrench(
                position,
                rotation,
                index,
                True,
                amps=amps,
                surfaces=self.surfaces,
                actual=actual,
            )

        slopes = []
        for h in (self.probe, self.probe / 2):
            if not current - h < current < current + h:
                raise ValueError("Unresolved magnetic current probe")
            plus, p = evaluate(current + h)
            minus, m = evaluate(current - h)
            gain = self.project(position, (plus - minus) / (2 * h))
            added = (p["core_linkage_Wb"] - m["core_linkage_Wb"]) / (2 * h)
            coarse = (p["coarse_core_Wb"] - m["coarse_core_Wb"]) / (2 * h)
            slopes.append((gain, number(added), number(coarse)))
        self.load, self.field = evaluate(current, True)
        self.effort = self.project(position, self.load)
        self.gain, added, coarse = slopes[-1]
        drive.inductance = number(drive.air_inductance + added, positive=True)
        self.dt = drive.dt
        flux = self.field["external_linkage_Wb"]
        residual = sensitivity = 0.0
        if self.previous is not None:
            start, initial, slope, emf, delta_L, delta_emf = self.previous
            residual = number(
                abs(flux - start - slope * (current - initial) - emf * self.dt)
            )
            sensitivity = delta_L * abs(current - initial) + delta_emf * self.dt
        spread = self.field["quadrature_spread_Wb"]
        self.readings = dict(
            differential_H=drive.inductance,
            core_increment_H=added,
            slope_spread_SI=abs(self.gain - slopes[0][0]),
            inductance_spread_H=abs(added - slopes[0][1]),
            external_linkage_Wb=flux,
            quadrature_spread_Wb=spread,
            flux_residual_Wb=residual,
            inductance_quadrature_spread_H=abs(added - coarse),
            probe_spread_Wb=sensitivity,
        )
        for label, value in (
            ("flux balance", residual),
            ("flux quadrature", spread),
            ("probe sensitivity", sensitivity),
        ):
            if value > self.tolerance:
                self.job.findings.append(
                    dict(
                        check="flux balance",
                        severity="ERROR",
                        parts=[self.part],
                        step=index,
                        message=f"{self.part} {label} mismatch {value:g} Wb above "
                        f"{self.tolerance:g} Wb at step {index}",
                    )
                )
        return self.gain

    def apply(self, electrical, velocity):
        emf = number(self.gain * velocity)
        self.previous = (
            self.readings["external_linkage_Wb"],
            electrical["current_A"],
            self.readings["core_increment_H"],
            emf,
            self.readings["inductance_spread_H"]
            + self.readings["inductance_quadrature_spread_H"],
            self.readings["slope_spread_SI"] * abs(velocity),
        )
        # Half L I² is not the stored energy of a nonlinear winding.
        electrical.pop("stored_J")
        electrical.update(
            **self.readings,
            field_gain_SI=self.gain,
            induced_V=emf,
            effort=self.effort,
            mechanical_W=number(self.effort * velocity),
            motional_electrical_W=number(emf * electrical["current_A"]),
        )
        return self.load, self.field
