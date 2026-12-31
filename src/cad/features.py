"""Rebuild ordered features from authored IDs. Never persist OCCT face indices."""

import json
import math
from dataclasses import dataclass

import build123d as b

from . import history, topology
from .sketch import Parameters, solve

PLANES = {"XY": b.Plane.XY, "XZ": b.Plane.XZ, "YZ": b.Plane.YZ}
AXES = {"X": b.Axis.X, "Y": b.Axis.Y, "Z": b.Axis.Z}
SIDES = tuple(a + s for a in AXES for s in "+-")


def side(solid, name):
    """A semantic reference identifies the unique planar face with this outward normal."""
    if name not in SIDES:
        raise ValueError(f"Unknown face {name}")
    direction = AXES[name[0]].direction * (1 if name[1] == "+" else -1)
    matches = [
        f
        for f in solid.faces()
        if f.geom_type == b.GeomType.PLANE and (f.normal_at() - direction).length < 1e-8
    ]
    if len(matches) != 1:
        raise ValueError(f"Face {name} has {len(matches)} matches")
    return matches[0]


def edges(solid, selection):
    names = selection.split()
    if not 1 <= len(names) <= 2:
        raise ValueError("Choose one face or two adjacent faces")
    found = side(solid, names[0]).edges()
    if len(names) == 2:
        other = side(solid, names[1]).edges()
        found = [edge for edge in found if any(edge.is_same(e) for e in other)]
        if len(found) != 1 or names[0] == names[1]:
            raise ValueError("Expected one shared edge")
    return found


@dataclass
class Profile:
    plane: b.Plane
    points: dict
    dof: int
    curves: list
    wires: list
    diagnostics: dict

    def face(self, region=""):
        if not self.wires or any(not w.is_closed for w in self.wires):
            raise ValueError("Close the sketch profile first")
        outer, *holes = sorted(self.wires, key=lambda w: b.Face(w).area, reverse=True)
        if region:
            point = self.plane.from_local_coords(b.Vector(*self.points[region]))
            faces = [b.Face(w) for w in self.wires]
            for i, w in enumerate(self.wires):
                if w.distance_to(point) <= 1e-8 or any(
                    w.distance_to(other) <= 1e-8 for other in self.wires[:i]
                ):
                    raise ValueError(
                        "Choose an interior point and separate closed contours"
                    )
            hits = [face for face in faces if face.is_inside(point)]
            if not hits:
                raise ValueError("Region point is outside every contour")
            chosen = min(hits, key=lambda face: face.area)
            outer = chosen.outer_wire()
            holes = []
            for face in sorted(faces, key=lambda item: item.area, reverse=True):
                marker = face.outer_wire().position_at(0)
                if (
                    face is not chosen
                    and chosen.is_inside(marker)
                    and not any(b.Face(h).is_inside(marker) for h in holes)
                ):
                    holes.append(face.outer_wire())
        face = b.Face(outer, holes)
        if not face.is_valid or face.area <= 0:
            raise ValueError("Invalid contour or nested holes")
        return face


def profile(spec, plane, num):
    diagnostics = {}
    points, dof = solve(spec, num, diagnostics)
    curves = []
    section = []
    for entity in spec["entities"]:
        if (
            entity.keys() - {"kind", "points", "construction"}
            or type(entity.get("construction", False)) is not bool
        ):
            raise ValueError("Invalid sketch entity settings")
        coords = [points[k] for k in entity["points"]]
        match entity["kind"]:
            case "line":
                curve = b.Edge.make_line(*coords)
            case "arc":
                curve = b.Edge.make_three_point_arc(*coords)
            case "circle":
                center, rim = coords
                curve = b.Edge.make_circle(
                    math.dist(center, rim), b.Plane(origin=center)
                )
            case "slot":
                start, end, rim = map(b.Vector, coords)
                axis = (end - start).normalized()
                radius = (rim - end).length
                normal = b.Vector(-axis.Y, axis.X, 0) * radius
                curve = b.Wire(
                    [
                        b.Edge.make_line(start + normal, end + normal),
                        b.Edge.make_three_point_arc(
                            end + normal, end + axis * radius, end - normal
                        ),
                        b.Edge.make_line(end - normal, start - normal),
                        b.Edge.make_three_point_arc(
                            start - normal, start - axis * radius, start + normal
                        ),
                    ]
                )
            case "rectangle":
                (x, y), (u, v) = coords
                curve = b.Wire.make_polygon(
                    [(x, y), (u, y), (u, v), (x, v)], close=True
                )
            case "polygon":
                if len(coords) < 3:
                    raise ValueError("A polygon needs three vertices")
                curve = b.Wire.make_polygon(coords, close=True)
            case _:
                raise ValueError("Unknown sketch tool")
        curve = plane.from_local_coords(curve)
        if not curve.is_valid or curve.length <= 0:
            raise ValueError("Invalid sketch geometry")
        curves.append(curve)
        if not entity.get("construction", False):
            section.extend(curve.edges())
    return Profile(
        plane,
        points,
        dof,
        curves,
        b.Wire.combine(section, tol=1e-8) if section else [],
        diagnostics,
    )


FIELDS = {
    "imported": "content index",
    "stock": "origin size plane",
    "offsetFace": "body face distance",
    "removeCylinder": "body face",
    "rotateFace": "body face axis angle",
    "replaceFace": "body face plane",
    "hole": "body plane x y diameter depth through_all",
    "pocket": "body sketch depth through_all region",
    "linear": "seed axis count pitch axis2 count2 pitch2 group",
    "circular": "seed axis count angle group",
    "mirror": "seed plane group",
    "anchor": "body reference",
    "point": "xyz",
    "axis": "start end",
    "frame": "origin axis xpoint",
    "plane": "base offset rotation",
    "sketch": "plane points entities free constraints projections derived",
    "extrude": "sketch depth region extent target",
    "revolve": "sketch axis angle",
    "loft": "sections",
    "sweep": "sketch path",
    "shell": "body opening thickness",
    "chamfer": "body edges size",
    "fillet": "body edges size",
    "cut": "body tool",
    "union": "body tool",
    "intersect": "body tool",
}


class Model:
    registries = (
        "tracked",
        "tools",
        "planes",
        "axes",
        "points",
        "anchors",
        "sketches",
        "solids",
        "outputs",
    )

    def __init__(self, data, previous=None):
        if (
            data.keys() - {"version", "features", "parameters", "studies"}
            or data.get("version") != 1
        ):
            raise ValueError("Expected a version 1 RealityCAD project")
        self.number = Parameters(data["parameters"])
        self.planes = PLANES.copy()
        self.axes = AXES.copy()
        self.tracked = {}
        self.tools = {}
        self.points = {}
        self.anchors = {}
        self.sketches = {}
        self.solids = {}
        self.outputs = {}
        seen = set(PLANES) | set(AXES)
        self.history = []
        self.reused = 0
        for i, f in enumerate(data["features"]):
            key = f["id"]
            if not key.isidentifier() or key in seen:
                raise ValueError(f"Invalid or duplicate ID {key}")
            seen.add(key)
            try:
                unexpected = f.keys() - {
                    "id",
                    "kind",
                    "suppressed",
                    "binding_id",
                    *FIELDS[f["kind"]].split(),
                }
                if unexpected or type(f.get("suppressed", False)) is not bool:
                    raise ValueError(f"Invalid settings {sorted(unexpected)}")
                if previous and i < len(previous.history):
                    old, deps, state = previous.history[i]
                    if (
                        old == f
                        and json.dumps(old) == json.dumps(f)
                        and all(
                            k in self.number.values
                            and float(self.number.values[k]).hex() == float(v).hex()
                            for k, v in deps.items()
                        )
                    ):
                        before = previous.history[i - 1][2] if i else None
                        if self.replay(f, before, state):
                            self.history.append(
                                (
                                    f,
                                    deps,
                                    {
                                        n: getattr(self, n).copy()
                                        for n in self.registries
                                    },
                                )
                            )
                            self.reused += 1
                            continue
                self.number.used.clear()
                if not f.get("suppressed"):
                    self.build(key, f)
                deps = {k: self.number.values[k] for k in self.number.used}
                self.history.append(
                    (f, deps, {n: getattr(self, n).copy() for n in self.registries})
                )
            except (topology.LostReference, topology.UnresolvedPick) as exc:
                exc.consumer = key
                raise ValueError(f"{key} ({f['kind']}): {exc}") from exc
            except Exception as exc:
                raise ValueError(f"{key} ({f['kind']}): {exc}") from exc

    def replay(self, f, before, after):
        """Apply only this feature's registry changes when all referenced objects survive."""
        if before is None:
            for name, registry in after.items():
                setattr(self, name, registry.copy())
            return True
        refs = history.inputs(f)
        for name, registry in before.items():
            current = getattr(self, name)
            for k in registry.keys() | current.keys():
                if k.partition(".")[0] in refs and registry.get(k) is not current.get(
                    k
                ):
                    return False
        for name, registry in after.items():
            current = getattr(self, name)
            for k in before[name].keys() - registry.keys():
                current.pop(k, None)
            for k, item in registry.items():
                if before[name].get(k) is not item:
                    current[k] = item
        return True

    def anchor(self, name, body, kind):
        item = self.tracked.get(body, {}).get(name)
        if not isinstance(
            item, {"face": b.Face, "edge": b.Edge, "vertex": b.Vertex}[kind]
        ):
            raise topology.LostReference(name, body, kind)
        return item

    def reference(self, name):
        """Project the world origin onto a unique face to make a repeatable frame."""
        if name in self.anchors:
            return topology.plane(self.anchors[name][1])
        if ":" not in name:
            return self.planes[name]
        key, orientation = name.split(":")
        face = side(self.solids[key], orientation)
        normal = face.normal_at()
        origin = normal * face.center().dot(normal)
        return b.Plane(
            origin=origin,
            x_dir=(0, 1, 0) if orientation[0] == "X" else (1, 0, 0),
            z_dir=normal,
        )

    def build(self, key, f):
        num = self.number

        def positive(value):
            v = num(value)
            if v <= 0:
                raise ValueError("Expected a positive dimension")
            return v

        carried = {}

        def consume(name):
            for ref, item in self.tracked.get(f[name], {}).items():
                if ref in carried:
                    raise ValueError(
                        "Both inputs inherit the same reference. Pick the intended result instead."
                    )
                carried[ref] = item
            body = self.solids[f[name]]
            self.outputs.pop(f[name], None)
            return body

        match f["kind"]:
            case "anchor":
                item = topology.resolve(self.solids[f["body"]], f["reference"])
                self.anchors[key] = (f["body"], item)
                self.tracked[f["body"]] = {**self.tracked.get(f["body"], {}), key: item}
                if isinstance(item, b.Vertex):
                    self.points[key] = item.center()
                if isinstance(item, b.Edge) and item.geom_type == b.GeomType.CIRCLE:
                    if item.is_closed:
                        self.points[key + ".centre"] = item.arc_center
                        self.points[key + ".rim"] = item.position_at(0)
                    else:
                        for suffix, t in zip((".start", ".mid", ".end"), (0, 0.5, 1)):
                            self.points[key + suffix] = item.position_at(t)
                if isinstance(item, b.Edge) and item.geom_type == b.GeomType.LINE:
                    self.points[key + ".start"] = item.start_point()
                    self.points[key + ".end"] = item.end_point()
                    self.axes[key] = b.Axis(
                        item.start_point(), item.end_point() - item.start_point()
                    )
                return
            case "point":
                x, y, z = map(num, f["xyz"])
                self.points[key] = b.Vector(x, y, z)
                return
            case "axis":
                a = self.points[f["start"]]
                self.axes[key] = b.Axis(a, self.points[f["end"]] - a)
                return
            case "frame":
                o = self.points[f["origin"]]
                self.planes[key] = b.Plane(
                    origin=o,
                    x_dir=self.points[f["xpoint"]] - o,
                    z_dir=self.axes[f["axis"]].direction,
                )
                return
            case "plane":
                plane = self.reference(f["base"])
                self.planes[key] = plane.offset(num(f["offset"])).rotated(
                    tuple(num(v) for v in f.get("rotation", [0, 0, 0]))
                )
                return
            case "sketch":
                plane = self.reference(f["plane"])
                resolved = dict(f, points=f["points"].copy())
                for name, source in f.get("projections", {}).items():
                    if name in resolved["points"] or name in f.get("free", []):
                        raise ValueError("Projected points must remain linked")
                    parent = source.partition(".")[0]
                    if parent in self.anchors:
                        edge = self.anchors[parent][1]
                        if (
                            isinstance(edge, b.Edge)
                            and edge.geom_type == b.GeomType.CIRCLE
                            and edge.normal().cross(plane.z_dir).length > 1e-8
                        ):
                            raise ValueError(
                                "Oblique circular projection needs a conic. Choose a parallel plane."
                            )
                    pt = plane.to_local_coords(self.points[source])
                    resolved["points"][name] = [pt.X, pt.Y]
                self.sketches[key] = profile(resolved, plane, num)
                return
            case "imported":
                from .imported import read

                result = read(f["content"], f["index"])
            case "stock":
                frame = self.reference(f.get("plane", "XY"))
                result = b.Solid.make_box(
                    *map(positive, f["size"]),
                    plane=b.Plane(
                        origin=frame.from_local_coords(
                            b.Vector(*map(num, f["origin"]))
                        ),
                        x_dir=frame.x_dir,
                        z_dir=frame.z_dir,
                    ),
                )
            case "removeCylinder" | "rotateFace" | "replaceFace":
                from .imported import remove_cylinder, replace_end

                body = consume("body")
                face = self.anchor(f["face"], f["body"], "face")
                if f["kind"] == "removeCylinder":
                    result = remove_cylinder(body, face)
                else:
                    if f["kind"] == "rotateFace":
                        axis = self.axes[f["axis"]]
                        angle = num(f["angle"])
                        normal = topology.plane(face).z_dir
                        target = b.Plane(
                            origin=face.center().rotate(axis, angle),
                            z_dir=normal.rotate(
                                b.Axis((0, 0, 0), axis.direction), angle
                            ),
                        )
                    else:
                        target = self.reference(f["plane"])
                    result = replace_end(body, face, target)
            case "offsetFace":
                body = consume("body")
                face = self.anchor(f["face"], f["body"], "face")
                frame = topology.plane(face)
                d = num(f["distance"])
                if not d:
                    raise ValueError("Enter a nonzero offset")
                prism = b.extrude(face, amount=d, dir=frame.z_dir)
                result = body.fuse(prism) if d > 0 else body.cut(prism)
            case "hole" | "pocket":
                body = consume("body")
                frame = (
                    self.reference(f["plane"])
                    if f["kind"] == "hole"
                    else self.sketches[f["sketch"]].plane
                )
                if type(f.get("through_all", False)) is not bool:
                    raise ValueError("Expected a through-all checkbox")
                depth = (
                    -frame.to_local_coords(body).bounding_box().min.Z
                    if f.get("through_all")
                    else positive(f["depth"])
                )
                if depth <= 0:
                    raise ValueError("No body behind cutting plane")
                if f["kind"] == "hole":
                    origin = frame.from_local_coords(
                        b.Vector(num(f["x"]), num(f["y"]), 0)
                    )
                    tool = b.Solid.make_cylinder(
                        positive(f["diameter"]) / 2,
                        depth,
                        b.Plane(origin=origin, z_dir=-frame.z_dir),
                    )
                else:
                    sk = self.sketches[f["sketch"]]
                    tool = b.extrude(
                        sk.face(f.get("region")), amount=depth, dir=-sk.plane.z_dir
                    )
                self.tools[key] = ("cut", tool)
                result = body.cut(tool)
                if result.volume >= body.volume:
                    raise ValueError("Cut does not remove material")
            case "linear" | "circular" | "mirror":
                seed = f["seed"]
                body = consume("seed")
                names = [*f.get("group", []), seed]
                sources = {row["id"]: row for row, _, _ in self.history}
                for first, second in zip(names, names[1:]):
                    if sources[second].get("body") != first:
                        raise ValueError(
                            "Group features in body order ending with the seed"
                        )
                tools = [self.tools[name] for name in names]
                if f["kind"] == "mirror":
                    plane = self.reference(f["plane"])
                    copies = [(op, tool.mirror(plane)) for op, tool in tools]
                else:
                    n = num(f["count"])
                    if n < 2 or not n.is_integer():
                        raise ValueError(
                            "Count includes the seed and must be an integer above one"
                        )
                    axis = self.axes[f["axis"]]
                    if f["kind"] == "linear":
                        step = axis.direction * num(f["pitch"])
                        m = num(f.get("count2", 1))
                        if m < 1 or not m.is_integer():
                            raise ValueError("Second count must be a positive integer")
                        step2 = b.Vector(0, 0, 0)
                        if m > 1:
                            step2 = self.axes[f["axis2"]].direction * num(f["pitch2"])
                            if step.cross(step2).length == 0:
                                raise ValueError(
                                    "Choose independent directions with nonzero pitches"
                                )
                        copies = (
                            (op, tool.translate(step * i + step2 * j))
                            for j in range(int(m))
                            for i in range(int(n))
                            if i or j
                            for op, tool in tools
                        )
                    else:
                        angle = num(f["angle"])
                        copies = (
                            (op, tool.rotate(axis, i * angle))
                            for i in range(1, int(n))
                            for op, tool in tools
                        )
                result = body
                for operation, copy in copies:
                    before = result.volume
                    result = (
                        result.fuse(copy) if operation == "union" else result.cut(copy)
                    )
                    carried = topology.follow(result, carried)
                    if (
                        result.volume <= before
                        if operation == "union"
                        else result.volume >= before
                    ):
                        raise ValueError("A pattern instance has no effect")
            case "extrude":
                sk = self.sketches[f["sketch"]]
                extent = f.get("extent", "Distance")
                face = sk.face(f.get("region"))
                if extent == "Up to plane":
                    target = self.reference(f["target"])
                    if target.z_dir.cross(sk.plane.z_dir).length > 1e-8:
                        raise ValueError("Choose a parallel target plane or face")
                    depth = (target.origin - sk.plane.origin).dot(sk.plane.z_dir)
                elif extent == "Symmetric":
                    depth = positive(f["depth"])
                    face = face.translate(sk.plane.z_dir * (-depth / 2))
                elif extent == "Distance":
                    depth = num(f["depth"])
                else:
                    raise ValueError("Unknown extrusion extent")
                if depth == 0:
                    raise ValueError("Extrusion depth cannot be zero")
                result = b.extrude(face, amount=depth, dir=sk.plane.z_dir)
            case "revolve":
                angle = positive(f["angle"])
                if angle > 360:
                    raise ValueError("Revolution exceeds one turn")
                result = b.revolve(
                    self.sketches[f["sketch"]].face(),
                    axis=self.axes[f["axis"]],
                    revolution_arc=angle,
                )
            case "sweep":
                (path,) = self.sketches[f["path"]].wires
                result = b.sweep(self.sketches[f["sketch"]].face(), path=path)
            case "loft":
                faces = [self.sketches[i].face() for i in f["sections"]]
                if len(faces) < 2:
                    raise ValueError("Loft needs multiple sections")
                result = b.loft(faces)
            case "fillet" | "chamfer":
                body = consume("body")
                names = f["edges"].split()
                if names and all(name in self.anchors for name in names):
                    group = [self.anchor(name, f["body"], "edge") for name in names]
                    if any(
                        e.is_same(other)
                        for i, e in enumerate(group)
                        for other in group[:i]
                    ):
                        raise ValueError("Select distinct edges")
                else:
                    group = edges(body, f["edges"])
                size = positive(f["size"])
                result = (
                    body.fillet(size, group)
                    if f["kind"] == "fillet"
                    else body.chamfer(size, None, group)
                )
            case "shell":
                body = consume("body")
                result = body.hollow(
                    [
                        self.anchor(f["opening"], f["body"], "face")
                        if f["opening"] in self.anchors
                        else side(body, f["opening"])
                    ],
                    -positive(f["thickness"]),
                )
            case "union" | "cut" | "intersect":
                body, tool = consume("body"), consume("tool")
                if f["body"] == f["tool"]:
                    raise ValueError("Choose two different solids")
                if f["kind"] != "intersect":
                    self.tools[key] = (f["kind"], tool)
                result = {
                    "union": body.fuse,
                    "cut": body.cut,
                    "intersect": body.intersect,
                }[f["kind"]](tool)
            case _:
                raise ValueError("Unknown feature")
        if result is None or len(result.solids()) != 1:
            raise ValueError("Operation must produce one connected solid")
        solid = result.solids()[0]
        if not solid.is_valid or not solid.volume > 0:
            raise ValueError("Invalid solid")
        solid.label = key
        self.solids[key] = self.outputs[key] = solid
        self.tracked[key] = (
            carried
            if f["kind"] in ("linear", "circular", "mirror")
            else topology.follow(result, carried)
        )

    def shape(self):
        if not self.outputs:
            raise ValueError("Create a solid first")
        return b.Compound(children=[s for s in self.outputs.values()])
