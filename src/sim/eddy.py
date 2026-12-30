"""Finite-volume azimuthal currents in a fixed, nonmagnetic cylindrical sleeve."""

import numpy as np
from scipy.constants import mu_0
from scipy.special import ellipkm1, ellipe, hyp2f1, roots_legendre

from .study import check_keys, number, vector
from .evidence import label
from .spatial_drive import PassiveLoops


def coaxial(a, b, z):
    """Circular filament mutual inductance in H, SI form of NIST DLMF §19.34."""
    d2 = (a + b) ** 2 + z**2
    m = 4 * a * b / d2
    complementary = ((a - b) ** 2 + z**2) / d2
    # Far apart, the two complete elliptic integrals nearly cancel. Use
    # the hypergeometric series of their difference there. Near coincidence
    # form 1-m directly from the separation to retain significant digits.
    far = m < 0.5
    out = np.empty_like(m)
    out[far] = np.pi / 32 * np.sqrt(d2[far]) * m[far] ** 2 * hyp2f1(1.5, 1.5, 3, m[far])
    q = complementary[~far]
    out[~far] = 0.5 * np.sqrt(d2[~far]) * ((1 + q) * ellipkm1(q) - 2 * ellipe(1 - q))
    return mu_0 * out


def inductances(cells, dr, dz, coils, primary, order):
    """Cross-section average over pairs of uniform rectangular current cells.

    For two independent uniform offsets their difference has triangular
    density. Split at zero so the logarithmic self singularity is on the
    boundary. Given that difference the mean offset is uniform over the
    remaining width. Common axial translation drops out of the kernel.
    """
    x, w = roots_legendre(order)
    u, v = (x + 1) / 2, w / 2
    # Cluster nodes at both ends of each half interval for the integrable
    # logarithmic singularity of self and touching cell pairs.
    v = v * np.pi / 2 * np.sin(np.pi * u)
    u = np.sin(np.pi * u / 2) ** 2
    delta = np.r_[-u, u]
    weights = np.tile(v * (1 - u), 2)
    shift = delta[:, None, None]
    mean = (1 - abs(shift)) * x[None, None, :] / 2
    left, right = dr * (mean + shift / 2), dr * (mean - shift / 2)
    axial = dz * delta[None, :, None]
    pair_weights = (
        weights[:, None, None] * weights[None, :, None] * w[None, None, :] / 2
    )
    matrix = np.empty((len(cells) + 1, len(cells) + 1))
    matrix[0, 0] = primary
    for i, (r, z) in enumerate(cells, 1):
        matrix[i, 0] = matrix[0, i] = sum(
            turns
            * np.sum(
                w[:, None]
                * w[None, :]
                * coaxial(
                    r + dr * x[:, None] / 2, radius, z - height + dz * x[None, :] / 2
                )
            )
            / 4
            for radius, height, turns in coils
        )
        for j, (other, h) in enumerate(cells[:i], 1):
            values = coaxial(r + left, other + right, z - h + axial)
            matrix[i, j] = matrix[j, i] = np.sum(pair_weights * values)
    if not np.isfinite(matrix).all():
        raise ValueError("Unresolved sleeve inductance integral")
    return matrix


class EddySleeve(PassiveLoops):
    def __init__(self, job, mag, spec, target, loops, primary, reference):
        check_keys(
            spec,
            "center_mm inner_radius_mm outer_radius_mm height_mm resistivity_ohm_m radial_cells axial_cells quadrature_order tolerance_H max_step_s source",
            "max_density_A_m2",
        )
        label(spec["source"])
        center = np.array(vector(spec["center_mm"])) / 1000
        inner, outer, height = (
            number(spec[k], positive=True) / 1000
            for k in ("inner_radius_mm", "outer_radius_mm", "height_mm")
        )
        rho = number(spec["resistivity_ohm_m"], positive=True)
        self.max_step = number(spec["max_step_s"], positive=True)
        tolerance = number(spec["tolerance_H"], positive=True)
        nr, nz, order = (
            spec[k] for k in ("radial_cells", "axial_cells", "quadrature_order")
        )
        if outer <= inner or any(type(n) is not int or n < 1 for n in (nr, nz, order)):
            raise ValueError(
                "Use increasing sleeve radii and positive integer grid sizes and quadrature order"
            )
        coils = []
        for loop in loops:
            if not np.array_equal(loop.position[:2], center[:2]) or not np.array_equal(
                loop.orientation.apply([0, 0, 1]), [0, 0, 1]
            ):
                raise ValueError("Sleeve requires coaxial +Z winding circles")
            radius = loop.diameter / 2
            z = loop.position[2] - center[2]
            if inner <= radius <= outer and abs(z) <= height / 2:
                raise ValueError("Winding intersects the conductive sleeve")
            coils.append((radius, z, loop.current))
        dr, dz = (outer - inner) / nr, height / nz
        cells = [
            (inner + (i + 0.5) * dr, (j + 0.5) * dz - height / 2)
            for j in range(nz)
            for i in range(nr)
        ]
        primary = number(primary, positive=True)
        coarse, fine = (
            inductances(cells, dr, dz, coils, primary, n) for n in (order, 2 * order)
        )
        spread = float(abs(fine - coarse).max())
        if spread > tolerance:
            raise ValueError(
                f"Sleeve inductance quadrature spread {spread:g} H exceeds {tolerance:g} H"
            )
        try:
            np.linalg.cholesky(fine)
        except np.linalg.LinAlgError as exc:
            raise ValueError(
                "Non-passive sleeve matrix. Check winding inductance and geometry"
            ) from exc
        paths = [
            mag.current.Circle(position=center + [0, 0, z], diameter=2 * r, current=1.0)
            for r, z in cells
        ]
        resistance = np.array([rho * 2 * np.pi * r / (dr * dz) for r, z in cells])
        super().__init__(mag, target, paths, resistance, fine)
        self.area = dr * dz
        self.job = job
        self.peak = np.zeros(len(paths))
        self.limit = (
            number(spec["max_density_A_m2"], positive=True)
            if "max_density_A_m2" in spec
            else None
        )
        reference["eddy_sleeve"] = dict(
            cells_rz_m=cells,
            area_m2=self.area,
            resistance_ohm=resistance.tolist(),
            inductance_H=fine.tolist(),
            quadrature_spread_H=spread,
        )
        job.gate["limits"].append(
            "Stationary nonmagnetic sleeve. Uniform azimuthal current density per annular cell, "
            "constant resistivity and zero initial currents. Cell-averaged circular inductance kernel at two quadrature orders. "
            "Spread is not an error bound. Force, motion EMF and probes use cell center filaments. "
            "Check spatial, temporal and quadrature refinement. No noncircular paths, local temperature feedback, "
            "magnet clearance or STEP fit check. ring_heat routes total sleeve dissipation to one thermal node."
        )

    def observe(self, step, t, samples):
        density = abs(samples) / self.area
        self.peak = density.max(axis=0)
        if self.limit is not None:
            for i in np.flatnonzero(self.peak > self.limit):
                time = float((step - 1) * t[-1] + t[density[:, i].argmax()])
                self.job.findings.append(
                    dict(
                        check="sleeve density",
                        cell=int(i) + 1,
                        time_s=time,
                        message=f"Sleeve cell {i + 1} peaked at {self.peak[i]:g} A/m² above {self.limit:g} A/m² at {time:g} s",
                    )
                )

    def readings(self):
        return dict(
            eddy_peak_density_A_m2=self.peak.tolist(),
            eddy_current_A=self.current.tolist(),
            eddy_density_A_m2=(self.current / self.area).tolist(),
            eddy_induced_V=self.emf.tolist(),
            eddy_previous_loss_W=self.loss.tolist(),
        )
