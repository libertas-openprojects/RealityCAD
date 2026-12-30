"""Reduced bearing model. ngspice advances heat, MuJoCo applies the tabulated drag."""

from decimal import Decimal

import numpy as np

from .study import check_keys, number
from .evidence import label


class Bearing:
    def __init__(self, job, part, spec):
        check_keys(
            spec,
            "source capacity_J_K loss_W_K winding_W_K initial_C bore_mm shaft_mm "
            "closure_um_K minimum_um damping_curve",
        )
        label(spec["source"])
        self.job, self.part = job, part
        self.capacity = number(spec["capacity_J_K"], positive=True)
        self.loss = number(spec["loss_W_K"], positive=True)
        self.link = number(spec["winding_W_K"], positive=True)
        self.initial = self.temperature = number(spec["initial_C"])
        # Subtract decimal drawing dimensions before converting to solver units.
        bore, shaft = (
            Decimal(str(number(spec[k], positive=True)))
            for k in ("bore_mm", "shaft_mm")
        )
        self.cold = number(float((bore - shaft) * 1000))
        self.closure = number(spec["closure_um_K"])
        self.minimum = number(spec["minimum_um"])
        if self.initial < -273.15 or self.minimum < 0:
            raise ValueError("Invalid bearing temperature or minimum clearance")
        points = [(number(x), number(y)) for x, y in spec["damping_curve"]]
        if (
            len(points) < 2
            or any(y < 0 for x, y in points)
            or any(x >= z for (x, _), (z, _) in zip(points, points[1:]))
        ):
            raise ValueError(
                "Bearing curve requires increasing clearances and nonnegative damping"
            )
        self.x, self.y = zip(*points)
        self.failed = False
        job.gate["limits"].append(
            "Uniform bearing and winding temperatures. Diametral clearance uses "
            "declared cold dimensions and linear closure per kelvin. Tabulated viscous damping held "
            "over each interval. Previous sampled damping and positive joint dry-friction dissipation enter the bearing. No STEP deformation, "
            "seizure, contact friction heat or lubrication model."
        )

    def append_network(self, lines):
        # Node 1 is ambient, 2 winding, 3 bearing. One shared branch conserves exchange heat.
        lines.extend(
            [
                f"Rlink 2 3 {1 / self.link}",
                f"Rcase 3 1 {1 / self.loss}",
                f"Ccase 3 0 {self.capacity} IC={self.temperature}",
                f"Idrag 0 3 {self.power}",
            ]
        )

    def sample(self, step, velocity, winding_C):
        if self.temperature < -273.15:
            raise ValueError("Nonphysical bearing temperature")
        gap = number(self.cold - self.closure * (self.temperature - self.initial))
        if gap < self.minimum and not self.failed:
            self.failed = True
            self.job.findings.append(
                dict(
                    check="bearing clearance",
                    parts=[self.part],
                    message=f"{self.part} at step {step}: diametral clearance {gap:g} µm below "
                    f"{self.minimum:g} µm at bearing temperature {self.temperature:g} °C",
                )
            )
        if not self.x[0] <= gap <= self.x[-1]:
            raise ValueError(
                f"{self.part} clearance {gap:g} µm outside damping curve at step {step}"
            )
        damping = float(np.interp(gap, self.x, self.y))
        self.power = number(damping * velocity**2)
        return dict(
            bearing_C=self.temperature,
            clearance_um=gap,
            damping_SI=damping,
            bearing_loss_W=self.power,
            winding_to_bearing_W=self.link * (winding_C - self.temperature),
        )
