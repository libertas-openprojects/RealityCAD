"""Persistent geometric witnesses scoped to a feature. Never choose the nearest rebuild candidate."""

import build123d as b
import numpy as np


class UnresolvedPick(ValueError):
    """The original body no longer has a unique matching selection."""


class LostReference(ValueError):
    def __init__(self, name, body, kind):
        self.name, self.body, self.kind = name, body, kind
        super().__init__(
            f"Select a {kind} on {body}. The reference {name} may have split or disappeared."
        )


def items(solid, kind):
    return {"face": solid.faces, "edge": solid.edges, "vertex": solid.vertices}[kind]()


def signature(solid, kind, item):
    box = solid.bounding_box()
    xyz = item.center(b.CenterOf.MASS) if kind != "vertex" else item.center()
    center = (np.array(tuple(xyz)) - tuple(box.min)) / tuple(box.size)
    out = {
        "kind": kind,
        "center": center.tolist(),
        "geometry": item.geom_type.name if kind != "vertex" else "POINT",
    }
    if kind == "face" and item.geom_type == b.GeomType.PLANE:
        out["normal"] = list(item.normal_at())
    if kind != "face":
        out["adjacent"] = sorted(
            f.geom_type.name
            for f in solid.faces()
            if any(item.is_same(i) for i in items(f, kind))
        )
    if kind != "vertex" and item.geom_type in (b.GeomType.CIRCLE, b.GeomType.CYLINDER):
        out["peers"] = sum(i.geom_type == item.geom_type for i in items(solid, kind))
    return out


def resolve(solid, ref):
    candidates = []
    for item in items(solid, ref["kind"]):
        if ref["kind"] != "vertex" and item.geom_type.name != ref["geometry"]:
            continue
        test = signature(solid, ref["kind"], item)
        if "peers" in ref and test.get("peers") != ref["peers"]:
            continue
        if test.get("adjacent") != ref.get("adjacent"):
            continue
        if not np.allclose(
            test.get("normal", []), ref.get("normal", []), rtol=0, atol=1e-8
        ):
            continue
        if np.allclose(test["center"], ref["center"], rtol=0, atol=1e-7):
            candidates.append(item)
    if len(candidates) != 1:
        raise UnresolvedPick(
            f"{len(candidates)} matches for {ref['kind']}. Repair the reference."
        )
    return candidates[0]


def pick(solid, kind, ray, tolerance):
    start, direction = map(b.Vector, ray)
    hits = [
        p
        for p, _ in solid.find_intersection_points(b.Axis(start, direction))
        if (p - start).dot(direction) >= 0
    ]
    if not hits:
        raise ValueError("Click inside the solid")
    hit = min(hits, key=lambda p: (p - start).length)
    distance, item = min(
        ((item.distance_to(hit), item) for item in items(solid, kind)),
        key=lambda t: t[0],
    )
    if distance > tolerance:
        raise ValueError(f"Click closer to a {kind}")
    ref = signature(solid, kind, item)
    if not resolve(solid, ref).is_same(item):
        raise ValueError("Unstable pick")
    return ref


def plane(face):
    if face.geom_type != b.GeomType.PLANE:
        raise ValueError("Select a planar face")
    n = face.normal_at()
    x = b.Vector(0, 1, 0) if abs(n.X) > 0.99 else b.Vector(1, 0, 0)
    return b.Plane(origin=n * face.center().dot(n), x_dir=x - n * x.dot(n), z_dir=n)


def follow(result, references):
    """Propagate only surviving or modified shapes. Generated faces are different identities."""
    history = b.ShapeHistory.of(result)
    carried = {}
    for name, old in references.items():
        kind = (
            "face"
            if isinstance(old, b.Face)
            else "edge"
            if isinstance(old, b.Edge)
            else "vertex"
        )
        if history and history.is_removed(old.wrapped):
            continue
        targets = history.modified(old.wrapped) if history else []
        if not targets:
            targets = [old.wrapped]
        matches = [
            new
            for new in items(result, kind)
            if any(new.wrapped.IsSame(t) for t in targets)
        ]
        if len(matches) == 1:
            carried[name] = matches[0]
    # Two distinct picks merging onto a single result have lost their identity.
    return {
        name: item
        for name, item in carried.items()
        if not any(
            item.is_same(other) and not references[name].is_same(references[key])
            for key, other in carried.items()
        )
    }
