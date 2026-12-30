"""Reciprocal force and voltage from a Magpylib series winding in free space."""

import numpy as np

from scipy.spatial.transform import Rotation

from .study import check_keys, number, vector
from .evidence import label


class SpatialDrive:
    def __init__(self, joint, wrench, loops, magnet, points, ring):
        self.ring = ring
        self.axis = "XYZ".index(joint["axis"])
        self.pivot = (
            np.array(vector(joint["pivot_mm"])) / 1000
            if joint["kind"] == "hinge"
            else None
        )
        self.wrench = wrench
        self.loops = loops
        self.magnet = magnet
        self.points = points

    def project(self, position, unit):
        force = unit[:3]
        generalized = (
            force
            if self.pivot is None
            else unit[3:] + np.cross(position - self.pivot, force)
        )
        return number(float(generalized[self.axis]))

    def sample(self, position, rotation, index, drive):
        """Project the unit-current wrench onto the actual joint coordinate.

        Magpylib returns torque about the magnet center. For an offset
        hinge the orbital moment contributes to both effort and voltage.
        """
        self.unit, _ = self.wrench(position, rotation, index, True)
        self.gain = self.project(position, self.unit)
        if self.ring:
            self.ring_unit = self.ring.sample(self.magnet)
            self.ring_gain = np.array(
                [self.project(position, unit) for unit in self.ring_unit]
            )
        return self.gain

    def apply(self, electrical, velocity):
        # The same gain gives e = gain * qdot and effort = gain * I.
        # Positive e opposes the source. It exists even on an open circuit.
        current = electrical["current_A"]
        emf = number(self.gain * velocity)
        electrical.update(
            field_gain_SI=self.gain, induced_V=emf, converted_W=number(emf * current)
        )
        for loop in self.loops:
            loop.current *= current
        sources = [*self.loops, self.magnet]
        wrench = self.unit * current
        if self.ring:
            ring = self.ring
            ring.emf = self.ring_gain * velocity
            for loop, amps in zip(ring.paths, ring.current, strict=True):
                loop.current = float(amps)
            wrench += ring.current @ self.ring_unit
            sources.extend(ring.paths)
            effort = number(float(self.ring_gain @ ring.current))
            electrical.update(
                ring_previous_loss_W=float(ring.loss.sum()),
                ring_effort=effort,
                effort=number(electrical["effort"] + effort),
                converted_W=number(
                    float(electrical["converted_W"] + ring.emf @ ring.current)
                ),
                **ring.readings(),
            )
        b = sum(
            np.asarray(source.getB(self.points)).reshape(-1, 3) for source in sources
        )
        if not np.isfinite(b).all():
            raise ValueError("Nonfinite spatial winding field")
        field = dict(
            B_T=b.tolist(),
            peak_T=float(np.linalg.norm(b, axis=1).max()),
            ampere_turns=[float(loop.current) for loop in self.loops],
        )
        return wrench, field


class PassiveLoops:
    """Matrix order is the motor winding followed by the passive paths."""

    max_step = None

    def __init__(self, mag, target, paths, resistance, matrix):
        self.mag = mag
        self.mesh, self.eps = target["mesh"], target["epsilon_m"]
        self.paths, self.resistance, self.matrix = paths, resistance, matrix
        self.current = np.zeros(len(paths))
        self.emf = np.zeros(len(paths))
        self.loss = np.zeros(len(paths))

    def sample(self, magnet):
        units = []
        for path in self.paths:
            path.current = 1.0
            force, torque = self.mag.getFT(
                path, magnet, eps=self.eps, meshing=self.mesh
            )
            units.append(np.r_[force, torque])
        if not np.isfinite(units).all():
            raise ValueError("Invalid conducting loop force or torque")
        return np.array(units)

    def connect(self, lines, signals):
        names = ["Lmotor"]
        for i, current in enumerate(self.current, 1):
            name = f"Lring{i}"
            lines.extend(
                [
                    f"Rring{i} 0 rr{i} {self.resistance[i - 1]}",
                    f"{name} rr{i} re{i} {self.matrix[i, i]} IC={current}",
                    f"Vring{i} re{i} 0 {self.emf[i - 1]}",
                ]
            )
            for j, other in enumerate(names):
                k = self.matrix[i, j] / np.sqrt(self.matrix[i, i] * self.matrix[j, j])
                if k:
                    lines.append(f"Kring{i}_{j} {other} {name} {k}")
            names.append(name)
            signals[f"ring{i}_A"] = f"i(lring{i})"

    def advance(self, step, t, raw):
        """Carry endpoint state and integrate branch work on adaptive samples."""
        samples = np.vstack(
            [
                self.current,
                np.column_stack(
                    [raw[f"ring{i}_A"] for i in range(1, len(self.paths) + 1)]
                ),
            ]
        )
        self.observe(step, t, samples)
        watts = self.resistance * samples**2
        self.loss = np.trapezoid(watts, t, axis=0) / t[-1]
        self.current = samples[-1]
        work = np.trapezoid(watts.sum(axis=1) + samples @ self.emf, t)
        return float(work), watts[1:].sum(axis=1).tolist()

    def observe(self, step, t, samples):
        """Optional checks on adaptive samples before discarding interval history."""

    def energy(self, primary):
        return float(
            0.5 * self.current @ self.matrix[1:, 1:] @ self.current
            + primary * (self.matrix[0, 1:] @ self.current)
        )


class ShortedRing(PassiveLoops):
    """Fixed single-turn conducting path, electrically isolated from the winding."""

    def __init__(self, job, mag, spec, target, primary):
        check_keys(
            spec,
            "center_mm diameter_mm resistance_ohm inductance_H coupling source",
            "rotation_deg",
        )
        label(spec["source"])
        resistance = number(spec["resistance_ohm"], positive=True)
        inductance = number(spec["inductance_H"], positive=True)
        k = number(spec["coupling"])
        if not 0 <= k < 1:
            raise ValueError(
                "Use a ring coupling in [0,1) and align positive current directions"
            )
        loop = mag.current.Circle(
            position=np.array(vector(spec["center_mm"])) / 1000,
            orientation=Rotation.from_euler(
                "xyz", vector(spec.get("rotation_deg", [0, 0, 0])), degrees=True
            ),
            diameter=number(spec["diameter_mm"], positive=True) / 1000,
            current=1.0,
        )
        mutual = k * (inductance * number(primary, positive=True)) ** 0.5
        super().__init__(
            mag,
            target,
            [loop],
            np.array([resistance]),
            np.array([[primary, mutual], [mutual, inductance]]),
        )
        job.gate["limits"].append(
            "Shorted ring starts at zero current. One fixed filament and a "
            "sourced lumped RL loop with declared mutual coupling. No distributed eddy currents, "
            "skin or proximity effects, temperature-dependent ring resistance or conductor clearance. Verify orientation "
            "and coupling independently. Loss is averaged over the preceding ngspice interval."
        )

    def readings(self):
        return dict(
            ring_current_A=float(self.current[0]), ring_induced_V=float(self.emf[0])
        )
