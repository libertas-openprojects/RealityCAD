"""Coordinates in mm, pressure and Young's modulus in MPa. One-based deck IDs."""

from dataclasses import dataclass
import numpy as np


@dataclass
class Mesh:
    xyz: np.ndarray
    cells: np.ndarray
    permutation: tuple


@dataclass
class Sets:
    fixed: list
    loaded: list
    census: dict
    probe: int | None = None


@dataclass(frozen=True)
class Case:
    name: str
    regime: str
    E: float
    nu: float
    pressure: float
    nev: int = 6
    tol: float = 0.01
    ncv: int = 0
    mxiter: int = 1000
    component: int = 3
    point: tuple = ()
