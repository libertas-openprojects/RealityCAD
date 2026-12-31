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


def replace_end(body, face, target):
    """Replace the end of a verified straight extrusion by an inclined plane."""
    from .topology import plane

    frame = plane(face)
    n = frame.z_dir
    local = frame.to_local_coords(body).bounding_box()
    depth = -local.min.Z
    if depth <= 0 or local.max.Z > 1e-6:
        raise ValueError("Select an exterior end face")
    prism = b.extrude(face, amount=depth, dir=-n)
    if prism.cut(body).solids() or body.cut(prism).solids():
        raise ValueError("End replacement needs a straight extrusion")
    dot = n.dot(target.z_dir)
    if abs(dot) < 1e-8:
        raise ValueError("Target plane is parallel to the extrusion direction")
    if dot < 0:
        target = target.reverse()
    heights = [
        (target.origin - frame.from_local_coords(b.Vector(x, y, 0))).dot(target.z_dir)
        / abs(dot)
        for x in (local.min.X, local.max.X)
        for y in (local.min.Y, local.max.Y)
    ]
    if min(heights) <= -depth:
        raise ValueError("Replacement crosses the opposite end")
    # Use a full-depth extension beyond the highest possible point of the cut.
    blank = b.extrude(face, amount=max(0, max(heights)) + depth, dir=n)
    return body.fuse(blank).split(target, keep=b.Keep.BOTTOM)


def remove_cylinder(body, face):
    """Fill a full cylindrical bore or trim a full cylindrical boss."""
    if face.geom_type != b.GeomType.CYLINDER:
        raise ValueError("Pick a complete cylindrical wall")
    axis = face.axis_of_rotation
    frame = b.Plane(origin=axis.position, z_dir=axis.direction)
    bounds = frame.to_local_coords(face).bounding_box()
    if not math.isclose(
        face.area, math.tau * face.radius * bounds.size.Z, rel_tol=1e-8
    ):
        raise ValueError("Select a full circular wall")
    start = axis.position + axis.direction * bounds.min.Z
    tool = b.Solid.make_cylinder(
        face.radius, bounds.size.Z, b.Plane(origin=start, z_dir=axis.direction)
    )
    radial = face.position_at(0.5, 0.5) - start
    if radial.dot(face.normal_at(0.5, 0.5)) < 0:
        if tool.intersect(body).solids():
            raise ValueError("Bore contains other material")
        return body.fuse(tool)
    if tool.cut(body).solids():
        raise ValueError("Boss contains another feature")
    return body.cut(tool)
