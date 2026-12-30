"""CalculiX e_c3d.f ifacet order. Orient normals away from opposite vertex."""

import numpy as np

FACES = ((0, 1, 2, 3), (0, 1, 3, 2), (1, 2, 3, 0), (0, 2, 3, 1))


def boundary(mesh):
    owners = {}
    for element, row in enumerate(mesh.cells, 1):
        for label, (a, b, c, d) in enumerate(FACES, 1):
            key = tuple(sorted((row[a], row[b], row[c])))
            owners.setdefault(key, []).append((element, label, row[d]))
    for key, entries in owners.items():
        if len(entries) > 2:
            raise ValueError("nonmanifold mesh")
        if len(entries) == 1:
            element, label, opp = entries[0]
            x, y, z = mesh.xyz[np.array(key) - 1]
            normal = np.cross(y - x, z - x)
            side = normal @ (mesh.xyz[opp - 1] - x)
            if not side:
                raise ValueError("degenerate face")
            yield (
                element,
                label,
                (x + y + z) / 3,
                -np.sign(side) * normal / np.linalg.norm(normal),
            )


def nodes(mesh, predicate):
    return [i for i, p in enumerate(mesh.xyz, 1) if predicate(*p)]
