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


def frames(solid):
    """Try local stock frames from perpendicular planar walls."""
    yield b.Plane.XY
    normals = []
    for f in solid.faces():
        if f.geom_type == b.GeomType.PLANE:
            n = f.normal_at()
            if not any(n.cross(other).length < 1e-8 for other in normals):
                normals.append(n)
    for z in normals:
        for x in normals:
            if abs(z.dot(x)) < 1e-8 and not (
                z.cross(b.Vector(0, 0, 1)).length < 1e-8
                and x.cross(b.Vector(1, 0, 0)).length < 1e-8
            ):
                yield b.Plane(origin=(0, 0, 0), x_dir=x, z_dir=z)


def recognize(solid):
    """Find complete bores, counterbores and rectangular floors in a local frame."""
    bounds = solid.bounding_box()
    cuts = []

    def same(a, c):
        return math.isclose(a, c, abs_tol=1e-7, rel_tol=0)

    for face in solid.faces():
        box = face.bounding_box()
        if face.geom_type == b.GeomType.PLANE:
            if (
                abs(face.normal_at().Z) < 1 - 1e-10
                or same(box.min.Z, bounds.min.Z)
                or same(box.max.Z, bounds.max.Z)
            ):
                continue
            edges = face.outer_wire().edges()
            if len(edges) != 4 or not all(
                e.geom_type == b.GeomType.LINE for e in edges
            ):
                continue
            top = face.normal_at().Z > 0
            sign = 1 if top else -1
            cuts.append(
                dict(
                    top=top,
                    kind="pocket",
                    depth=bounds.max.Z - box.max.Z if top else box.min.Z - bounds.min.Z,
                    points={
                        "a": [box.min.X, sign * box.min.Y],
                        "b": [box.max.X, sign * box.max.Y],
                    },
                )
            )
            continue
        if (
            face.geom_type != b.GeomType.CYLINDER
            or abs(face.axis_of_rotation.direction.Z) < 1 - 1e-10
            or not math.isclose(
                face.area, math.tau * face.radius * box.size.Z, rel_tol=1e-8
            )
        ):
            raise ValueError("Expected complete parallel cylindrical walls")
        # A stepped wall can begin inside a larger coaxial bore.
        cuts.append(
            dict(
                kind="hole",
                x=box.center().X,
                y=box.center().Y,
                diameter=face.radius * 2,
                low=box.min.Z,
                high=box.max.Z,
            )
        )
    for cut in cuts:
        if cut["kind"] != "hole":
            continue
        low, high = cut["low"], cut["high"]
        top = same(high, bounds.max.Z)
        if not top and not same(low, bounds.min.Z):
            above = any(
                other["kind"] == "hole"
                and same(other["low"], high)
                and same(other["x"], cut["x"])
                and same(other["y"], cut["y"])
                and other["diameter"] > cut["diameter"]
                for other in cuts
            )
            top = above
        cut.update(top=top, depth=bounds.max.Z - low if top else high - bounds.min.Z)
    for cut in cuts:
        if cut["kind"] == "hole":
            del cut["low"], cut["high"]
            if not cut["top"]:
                cut["y"] = -cut["y"]
    return dict(origin=list(bounds.min), size=list(bounds.size)), sorted(
        cuts, key=lambda c: c["depth"], reverse=True
    )


def replacement_rows(original, key, frame):
    stock, cuts = recognize(frame.to_local_coords(original))
    rows = []
    base = "XY"
    if frame != b.Plane.XY:
        base = key + "_frame"
        for suffix, point in (
            ("_o", frame.origin),
            ("_x", frame.x_dir),
            ("_z", frame.z_dir),
        ):
            rows.append(dict(kind="point", id=base + suffix, xyz=list(point)))
        rows.append(
            dict(kind="axis", id=base + "_axis", start=base + "_o", end=base + "_z")
        )
        rows.append(
            dict(
                kind="frame",
                id=base,
                origin=base + "_o",
                axis=base + "_axis",
                xpoint=base + "_x",
            )
        )
        stock["plane"] = base
    body = key + "_stock" if cuts else key
    rows.append(dict(kind="stock", id=body, **stock))
    for j, cut in enumerate(cuts, 1):
        name = key if j == len(cuts) else f"{key}_cut{j}"
        plane = f"{key}_plane{j}"
        top = cut.pop("top")
        rows.append(
            dict(
                id=plane,
                kind="plane",
                base=base,
                offset=stock["origin"][2] + (stock["size"][2] if top else 0),
                rotation=[0 if top else 180, 0, 0],
            )
        )
        if cut["kind"] == "pocket":
            sketch = f"{key}_profile{j}"
            rows.append(
                dict(
                    id=sketch,
                    kind="sketch",
                    plane=plane,
                    points=cut.pop("points"),
                    entities=[dict(kind="rectangle", points=["a", "b"])],
                )
            )
            cut["sketch"] = sketch
        else:
            cut["plane"] = plane
        rows.append(dict(id=name, body=body, **cut))
        body = name
    return rows


def reconstruct(project, key):
    from .features import Model

    data = project.data
    rows = data["features"]
    i = next(i for i, f in enumerate(rows) if f["id"] == key)
    if rows[i]["kind"] != "imported":
        raise ValueError("Select an imported solid")
    original = project.model.solids[key]
    for frame in frames(original):
        try:
            proposal = replacement_rows(original, key, frame)
            candidate = dict(data, features=rows[:i] + proposal + rows[i + 1 :])
            replacement = Model(candidate, project.model).solids[key]
            if original.cut(replacement).solids() or replacement.cut(original).solids():
                continue
        except ValueError:
            continue
        project.apply(candidate)
        return
    raise ValueError(
        "No exact stock and cut reconstruction found. Keep the STEP solid."
    )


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
