"""Embedded STEP sources and verified stock/boring reconstruction."""

import base64
import math
import tempfile
from pathlib import Path
import build123d as b
from .kernel import load_step


def embed(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def read(data, index):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "input.step"
        path.write_bytes(base64.b64decode(data, validate=True))
        solids = load_step(path).solids()
        if type(index) != int or not 1 <= index <= len(solids):
            raise ValueError(f"Choose a STEP solid from 1 to {len(solids)}")
        return solids[index - 1]


def recognize(solid):
    """Recognize axis-aligned stock with complete cylindrical cuts parallel to Z."""
    bounds = solid.bounding_box()
    holes = []
    for face in solid.faces():
        if face.geom_type == b.GeomType.PLANE:
            continue
        if (
            face.geom_type != b.GeomType.CYLINDER
            or abs(face.axis_of_rotation.direction.Z) < 1 - 1e-10
        ):
            raise ValueError("Expected rectangular stock and vertical bores")
        box = face.bounding_box()
        if not math.isclose(
            face.area, math.tau * face.radius * box.size.Z, rel_tol=1e-8
        ):
            raise ValueError("Partial cylinder cannot be reconstructed")
        name = (
            "Z+"
            if math.isclose(box.max.Z, bounds.max.Z, abs_tol=1e-7, rel_tol=0)
            else "Z-"
        )
        plane = b.Plane(
            origin=(0, 0, bounds.max.Z if name == "Z+" else bounds.min.Z),
            x_dir=(1, 0, 0),
            z_dir=(0, 0, 1 if name == "Z+" else -1),
        )
        center = plane.to_local_coords(box.center())
        holes.append(
            dict(
                side=name,
                x=center.X,
                y=center.Y,
                diameter=face.radius * 2,
                depth=box.size.Z,
            )
        )
    return dict(origin=list(bounds.min), size=list(bounds.size)), holes


def reconstruct(project, key):
    from .features import Model

    data = project.data
    original = project.model.solids[key]
    stock, holes = recognize(original)
    i = next(i for i, f in enumerate(data["features"]) if f["id"] == key)
    if data["features"][i]["kind"] != "imported":
        raise ValueError("Select an imported solid")
    replacements = [dict(kind="stock", id=key + "_stock" if holes else key, **stock)]
    for j, hole in enumerate(holes):
        name = key if j + 1 == len(holes) else f"{key}_bore{j + 1}"
        orientation = hole.pop("side")
        # Use fixed world planes for bores so earlier blind floors cannot
        # make the next reference ambiguous.
        plane = f"{key}_plane{j + 1}"
        z = stock["origin"][2]
        top = orientation == "Z+"
        replacements.append(
            dict(
                id=plane,
                kind="plane",
                base="XY",
                offset=z + stock["size"][2] if top else z,
                rotation=[0 if top else 180, 0, 0],
            )
        )
        replacements.append(
            dict(id=name, kind="hole", body=replacements[-2]["id"], plane=plane, **hole)
        )
    data["features"][i : i + 1] = replacements
    replacement = Model(data, project.model).solids[key]
    if original.cut(replacement).solids() or replacement.cut(original).solids():
        raise ValueError(
            "Reconstruction leaves residual material. Keep the STEP solid."
        )
    project.apply(data)
