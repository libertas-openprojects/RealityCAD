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
            self.ring_gain = self.project(position, self.ring_unit)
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
            ring.emf = number(self.ring_gain * velocity)
            ring.loop.current = ring.current
            wrench += self.ring_unit * ring.current
            sources.append(ring.loop)
            effort = number(self.ring_gain * ring.current)
            electrical.update(
                ring_current_A=ring.current,
                ring_induced_V=ring.emf,
                ring_previous_loss_W=ring.loss,
                ring_effort=effort,
                effort=number(electrical["effort"] + effort),
                converted_W=number(electrical["converted_W"] + ring.emf * ring.current),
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


class ShortedRing:
    """Fixed single-turn conducting path, electrically isolated from the winding."""

    def __init__(self, job, mag, spec, target):
        check_keys(
            spec,
            "center_mm diameter_mm resistance_ohm inductance_H coupling source",
            "rotation_deg",
        )
        label(spec["source"])
        self.resistance = number(spec["resistance_ohm"], positive=True)
        self.inductance = number(spec["inductance_H"], positive=True)
        self.k = number(spec["coupling"])
        if not 0 <= self.k < 1:
            raise ValueError(
                "Use a ring coupling in [0,1) and align positive current directions"
            )
        self.mag = mag
        self.mesh, self.eps = target["mesh"], target["epsilon_m"]
        self.loop = mag.current.Circle(
            position=np.array(vector(spec["center_mm"])) / 1000,
            orientation=Rotation.from_euler(
                "xyz", vector(spec.get("rotation_deg", [0, 0, 0])), degrees=True
            ),
            diameter=number(spec["diameter_mm"], positive=True) / 1000,
            current=1.0,
        )
        self.current = self.emf = self.loss = 0.0
        job.gate["limits"].append(
            "Shorted ring starts at zero current. One fixed filament and a "
            "sourced lumped RL loop with declared mutual coupling. No distributed eddy currents, "
            "skin or proximity effects, temperature-dependent ring resistance or conductor clearance. Verify orientation "
            "and coupling independently. Loss is averaged over the preceding ngspice interval."
        )

    def sample(self, magnet):
        self.loop.current = 1.0
        force, torque = self.mag.getFT(
            self.loop, magnet, eps=self.eps, meshing=self.mesh
        )
        result = np.r_[force, torque]
        if not np.isfinite(result).all():
            raise ValueError("Invalid conducting ring force or torque")
        return result

    def connect(self, lines, signals):
        lines.extend(
            [
                f"Rring 0 4 {self.resistance}",
                f"Lring 4 5 {self.inductance} IC={self.current}",
                f"Vring 5 0 {self.emf}",
            ]
        )
        if self.k:
            lines.append(f"Kring Lmotor Lring {self.k}")
        signals["ring_A"] = "i(lring)"

    def advance(self, t, raw):
        current = np.r_[self.current, raw]
        self.loss = number(float(self.resistance * np.trapezoid(current**2, t) / t[-1]))
        self.current = float(current[-1])

    def energy_change(self, inductance, current):
        mutual = self.k * (self.inductance * inductance) ** 0.5
        return 0.5 * self.inductance * self.current**2 + mutual * self.current * current
