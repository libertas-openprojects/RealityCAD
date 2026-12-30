"""Reciprocal force and voltage from a Magpylib series winding in free space."""
import numpy as np

from .study import number, vector


class SpatialDrive:
    def __init__(self,joint,wrench,loops,magnet,points):
        self.axis = "XYZ".index(joint["axis"])
        self.pivot = (np.array(vector(joint["pivot_mm"]))/1000
                      if joint["kind"]=="hinge" else None)
        self.wrench = wrench
        self.loops = loops
        self.magnet = magnet
        self.points = points

    def sample(self,position,rotation,index):
        """Project the unit-current wrench onto the actual joint coordinate.

        Magpylib returns torque about the magnet center. For an offset
        hinge the orbital moment contributes to both effort and voltage.
        """
        self.unit,_ = self.wrench(position,rotation,index,True)
        force = self.unit[:3]
        generalized = (force if self.pivot is None else
                       self.unit[3:] + np.cross(position-self.pivot,force))
        self.gain = number(float(generalized[self.axis]))
        return self.gain

    def apply(self,electrical,velocity):
        # The same gain gives e = gain * qdot and effort = gain * I.
        # Positive e opposes the source. It exists even on an open circuit.
        current = electrical["current_A"]
        emf = number(self.gain*velocity)
        electrical.update(field_gain_SI=self.gain,induced_V=emf,
                          converted_W=number(emf*current))
        for loop in self.loops:
            loop.current *= current
        b = sum(np.asarray(source.getB(self.points)).reshape(-1,3)
                for source in [*self.loops,self.magnet])
        if not np.isfinite(b).all():
            raise ValueError("Nonfinite spatial winding field")
        field = dict(B_T=b.tolist(),peak_T=float(np.linalg.norm(b,axis=1).max()),
                     ampere_turns=[float(loop.current) for loop in self.loops])
        return self.unit*current,field
