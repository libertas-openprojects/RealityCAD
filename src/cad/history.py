"""Authored input relationships, independent of kernel traversal order."""

import ast


def inputs(f):
    names = set()
    for field in (
        "body",
        "tool",
        "seed",
        "plane",
        "base",
        "sketch",
        "path",
        "axis",
        "start",
        "end",
        "xpoint",
        "face",
        "opening",
        "target",
        "axis2",
    ):
        if isinstance(f.get(field), str):
            names.add(f[field])
    if f["kind"] == "frame":
        names.add(f["origin"])
    names.update(f.get("edges", "").split())
    names.update(f.get("group", []))
    names.update(f.get("sections", []))
    names.update(f.get("projections", {}).values())
    return {s.split(":")[0].split(".")[0] for s in names}


def graph(data, model):
    graph = {}
    for k, expr in data["parameters"].items():
        graph["$" + k] = {
            "$" + n.id
            for n in ast.walk(ast.parse(str(expr).strip(), mode="eval"))
            if isinstance(n, ast.Name) and n.id in data["parameters"]
        }
    names = {f["id"] for f in data["features"]}
    for f, (_, deps, _) in zip(data["features"], model.history, strict=True):
        graph[f["id"]] = (inputs(f) & names) | {"$" + k for k in deps if k != "pi"}
    for name, spec in data.get("studies", {}).items():
        graph["Study · " + name] = set(spec["bindings"])
    return graph


def affected(graph, key):
    found = {key}
    while True:
        extra = {name for name, refs in graph.items() if refs & found} - found
        if not extra:
            return [name for name in graph if name != key and name in found]
        found.update(extra)
