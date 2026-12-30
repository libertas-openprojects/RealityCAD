"""Infer gmsh quadratic edge convention independently on every mesh."""

from pathlib import Path
import numpy as np
from .models import Mesh

EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))


def normalize(tags, xyz, cells, triangles):
    index = {int(tag): i + 1 for i, tag in enumerate(tags)}
    if len(index) != len(tags) or not np.isfinite(xyz).all():
        raise ValueError("invalid nodes")
    mids = {}
    for tri in triangles:
        for i, (a, b) in enumerate(EDGES[:3]):
            key = tuple(sorted((tri[a], tri[b])))
            if mids.setdefault(key, tri[i + 3]) != tri[i + 3]:
                raise ValueError("inconsistent surface")
    slots = []
    for a, b in EDGES:
        found = set()
        for row in cells:
            mid = mids.get(tuple(sorted((row[a], row[b]))))
            if mid is not None:
                found.add(list(row).index(mid))
        if len(found) != 1:
            raise ValueError("ambiguous midsides")
        slots.append(found.pop())
    if sorted(slots) != list(range(4, 10)):
        raise ValueError("nonbijective midsides")
    ordered = cells[:, [0, 1, 2, 3, *slots]]
    ids = np.array([[index[t] for t in row] for row in ordered])
    # Reference fem.py scaled equidistance guard permits curved-edge sagitta.
    for i, (a, b) in enumerate(EDGES):
        x, y, m = xyz[ids[:, [a, b, i + 4]].T - 1]
        norm = lambda v: np.linalg.norm(v, axis=1)
        if np.any(
            abs(norm(x - m) - norm(y - m)) > np.maximum(0.02, 0.05 * norm(x - y))
        ):
            raise ValueError("midside chord residual")
    return Mesh(xyz, ids, tuple(s + 1 for s in slots))


def mesh(step, length, curvature=0):
    import gmsh as g

    if g.isInitialized() or not 0 < length < float("inf"):
        raise ValueError("need isolated gmsh and positive length")
    g.initialize(readConfigFiles=False, interruptible=False)
    try:
        g.option.setNumber("General.Terminal", 0)
        g.model.add("solid")
        g.merge(str(Path(step)))
        g.model.occ.synchronize()
        if len(g.model.getEntities(3)) != 1:
            raise ValueError("expected one volume")
        for key, value in dict(
            ElementOrder=2,
            MeshSizeMin=length / 6,
            MeshSizeMax=length,
            MeshSizeFromCurvature=curvature,
        ).items():
            g.option.setNumber("Mesh." + key, value)
        model = g.model.mesh
        model.generate(3)
        tags, coords, _ = model.getNodes()
        types, elements, nodes = model.getElements(3)
        surface, _, triangles = model.getElements(2)
        if list(types) != [11] or list(surface) != [9]:
            raise ValueError("expected quadratic tetrahedra and triangles")
        det = model.getElementQualities(elements[0], "minDetJac")
        if not np.all(np.isfinite(det) & (det > 0)):
            raise ValueError("invalid quadratic Jacobian")
        return normalize(
            tags,
            coords.reshape(-1, 3),
            nodes[0].reshape(-1, 10),
            triangles[0].reshape(-1, 6),
        )
    finally:
        g.finalize()
