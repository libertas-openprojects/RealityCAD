import build123d as cad
import numpy as np
import pytest
from src.validate.geometry import check_solid
from src.sim.calculix.mesh import normalize, mesh, EDGES
from src.sim.calculix.faces import boundary


def test_solid(tmp_path):
    part = cad.Cylinder(5, 10)
    check_solid(part)
    with pytest.raises(ValueError):
        check_solid(part.faces()[0])
    path = tmp_path / "part.step"
    cad.export_step(part, path)
    assert len(mesh(path, 3).cells)


def test_remap():
    xyz = np.vstack((np.zeros(3), np.eye(3)))
    xyz = np.vstack((xyz, [(xyz[a] + xyz[b]) / 2 for a, b in EDGES]))
    xyz[4, 2] += 0.04
    tris = np.array([[1, 2, 3, 5, 6, 7], [1, 2, 4, 5, 9, 8], [2, 3, 4, 6, 10, 9]]) * 11

    def make(surface):
        return normalize(
            np.arange(1, 11) * 11,
            xyz,
            np.array([[1, 2, 3, 4, 10, 9, 8, 7, 6, 5]]) * 11,
            surface,
        )

    m = make(tris)
    assert list(m.cells[0]) == list(range(1, 11))
    assert {s for _, s, _, _ in boundary(m)} == {1, 2, 3, 4}
    assert all(n @ (p - 0.25) > 0 for _, _, p, n in boundary(m))
    m.cells = np.vstack([m.cells, m.cells])
    assert not list(boundary(m))
    with pytest.raises(ValueError):
        make(tris[:1])
    xyz[4, 0] += 0.3
    with pytest.raises(ValueError):
        make(tris)
