"""Generate a tetrahedral fluid mesh from a single STEP volume with planar X ports."""

import numpy as np
from .study import native
from .calculix.runner import CONFIG


def fluid_mesh(job, root, part, length):
    import gmsh as g
    from build123d import export_step

    if g.__version__ != CONFIG["gmsh"] or g.isInitialized():
        raise ValueError("Pinned Gmsh in an isolated session required")
    job.record["solvers"].append(
        dict(name="gmsh", version=g.__version__, pin="gmsh==" + CONFIG["gmsh"])
    )
    step = root / "fluid.step"
    if len(part.solids()) != 1 or not part.is_valid or not export_step(part, step):
        raise ValueError("One valid fluid solid required")
    job.fingerprint(step)
    path = root / "fluid.msh"
    g.initialize(readConfigFiles=False, interruptible=False)
    try:
        g.option.setNumber("General.Terminal", 0)
        g.model.add("fluid")
        g.merge(str(step))
        g.model.occ.synchronize()
        volumes = g.model.getEntities(3)
        if len(volumes) != 1:
            raise ValueError("Expected one fluid volume")
        g.model.addPhysicalGroup(3, [volumes[0][1]], name="fluid")
        g.option.setNumber("Mesh.MeshSizeMax", length)
        g.option.setNumber("Mesh.MshFileVersion", 2.2)
        g.option.setNumber("Mesh.ScalingFactor", 0.001)
        g.model.mesh.generate(3)
        types, elements, _ = g.model.mesh.getElements(3)
        if list(types) != [4] or not np.all(
            g.model.mesh.getElementQualities(elements[0], "minDetJac") > 0
        ):
            raise ValueError("Invalid tetrahedral mesh")
        n = len(elements[0])
        coords = g.model.mesh.getNodes()[1].reshape(-1, 3)
        low, high = coords.min(axis=0), coords.max(axis=0)
        patches = dict(inlet=[], outlet=[], sides=[])
        for _, tag in g.model.getEntities(2):
            x = g.model.mesh.getNodes(2, tag, includeBoundary=True)[1][::3]
            patch = "sides"
            if g.model.getType(2, tag) == "Plane":
                for name, end in (("inlet", low[0]), ("outlet", high[0])):
                    if len(x) and np.all(
                        abs(x - end) <= 32 * np.spacing(max(1.0, abs(end)))
                    ):
                        patch = name
            patches[patch].append(tag)
        for name, tags in patches.items():
            if not tags:
                raise ValueError(
                    f"No {name} surface. Provide planar X ends and side walls"
                )
            g.model.addPhysicalGroup(2, tags, name=name)
        g.write(str(path))
    finally:
        g.finalize()
    job.fingerprint(path)
    native(job, root, "gmshToFoam", [path.name])
    check = native(job, root, "checkMesh")
    if "Mesh OK." not in check:
        raise ValueError(f"OpenFOAM mesh checks failed, see {root}/checkMesh.log")
    native(job, root, "postProcess", ["-func", "writeCellCentres", "-time", "0"])
    for name in ("faces", "points", "boundary", "owner", "neighbour"):
        job.fingerprint(root / "constant" / "polyMesh" / name)
    return n, low, high
