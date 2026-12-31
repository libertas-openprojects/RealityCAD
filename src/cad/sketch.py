"""Small arithmetic language and constrained 2D points. Coordinates in mm."""

import ast
import math
import operator

import numpy as np
from scipy.optimize import least_squares

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: math.pow,
}
FUNCTIONS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "abs": abs,
    "radians": math.radians,
}


class Parameters:
    def __init__(self, formulas):
        self.formulas = formulas
        self.values = {"pi": math.pi}
        self.pending = set()
        self.used = set()
        for name in formulas:
            if not name.isidentifier() or name in FUNCTIONS or name == "pi":
                raise ValueError(f"Invalid parameter name {name}")
            self.resolve(name)

    def resolve(self, name):
        self.used.add(name)
        if name in self.pending:
            raise ValueError(f"Circular parameter {name}")
        if name not in self.values:
            if name not in self.formulas:
                raise ValueError(f"Unknown parameter {name}")
            self.pending.add(name)
            self.values[name] = self(self.formulas[name])
            self.pending.remove(name)
        return self.values[name]

    def __call__(self, expression):
        def read(n):
            match n:
                case ast.Constant(value=x) if type(x) in (float, int):
                    return float(x)
                case ast.Name(id=k):
                    return self.resolve(k)
                case ast.UnaryOp(op=ast.USub(), operand=x):
                    return -read(x)
                case ast.UnaryOp(op=ast.UAdd(), operand=x):
                    return read(x)
                case ast.BinOp(left=a, op=op, right=b) if type(op) in OPS:
                    return OPS[type(op)](read(a), read(b))
                case ast.Call(func=ast.Name(id=k), args=[x], keywords=[]) if (
                    k in FUNCTIONS
                ):
                    return FUNCTIONS[k](read(x))
                case _:
                    raise ValueError("Unsupported expression")

        value = read(ast.parse(str(expression).strip(), mode="eval").body)
        if not math.isfinite(value):
            raise ValueError("Nonfinite dimension")
        return value


# Point count, optional driving dimension.
RULES = {
    "horizontal": (2, None),
    "vertical": (2, None),
    "coincident": (2, None),
    "distance": (2, "mm"),
    "dx": (2, "mm"),
    "dy": (2, "mm"),
    "angle": (2, "degrees"),
    "parallel": (4, None),
    "perpendicular": (4, None),
    "equal": (4, None),
    "concentric": (2, None),
    "symmetry": (4, None),
    "tangent": (4, None),
}


def solve(sketch, number, diagnostics=None):
    """Only free points may move. Verify final residuals even with no free points."""
    pts = {
        k: np.array([number(x), number(y)]) for k, (x, y) in sketch["points"].items()
    }
    free = sketch.get("free", [])
    if len(set(free)) != len(free):
        raise ValueError("Duplicate free point")
    rules = []
    for rule in sketch.get("constraints", []):
        kind = rule["kind"]
        n, unit = RULES[kind]
        if rule.keys() != ({"kind", "points", "value"} if unit else {"kind", "points"}):
            raise ValueError(f"Invalid settings for {kind}")
        ids = rule["points"]
        if len(ids) != n:
            raise ValueError(f"{kind} requires {n} points")
        value = number(rule["value"]) if unit else 0
        if kind == "distance" and value <= 0:
            raise ValueError("Distance must be positive")
        rules.append((kind, ids, value))

    def residual(x):
        pts.update(zip(free, np.reshape(x, (-1, 2)), strict=True))
        errors = []
        for kind, ids, v in rules:
            a, b, *tail = (pts[i] for i in ids)
            u = b - a
            dx, dy = u
            match kind:
                case "horizontal" | "dy":
                    errors.append(dy - v)
                case "vertical" | "dx":
                    errors.append(dx - v)
                case "coincident" | "concentric":
                    errors.extend(u)
                case "distance":
                    errors.append(np.linalg.norm(u) - v)
                case "angle":
                    errors.append(
                        math.remainder(math.atan2(dy, dx) - math.radians(v), math.tau)
                    )
                case _:
                    w = tail[1] - tail[0]
                    l, r = np.linalg.norm(u), np.linalg.norm(w)
                    if kind == "symmetry":
                        # The axis bisects the point pair at right angles.
                        mid = (a + b) / 2 - tail[0]
                        errors.extend(
                            (
                                u @ w / max(r, 1e-15),
                                (mid[0] * w[1] - mid[1] * w[0]) / max(r, 1e-15),
                            )
                        )
                    elif kind == "tangent":
                        # First pair defines the line, second the circle centre and rim.
                        d = tail[0] - a
                        errors.append(abs(dx * d[1] - dy * d[0]) / max(l, 1e-15) - r)
                    elif kind == "equal":
                        errors.append(l - r)
                    elif kind == "parallel":
                        errors.append((dx * w[1] - dy * w[0]) / max(l * r, 1e-15))
                    else:
                        errors.append(u @ w / max(l * r, 1e-15))
        return np.array(errors)

    x = np.array([pts[k] for k in free]).ravel()
    dof = len(x)
    if rules and dof:
        # A reflective step can straddle the target at equal cost for a
        # free circle rim. Retry from the original seed with a rectangular
        # trust region and require the same residual for either solution.
        for method in ("trf", "dogbox"):
            fit = least_squares(
                residual, x, method=method, gtol=1e-12, ftol=1e-12, xtol=1e-12
            )
            if np.all(np.abs(fit.fun) <= 1e-8):
                break
        x = fit.x
        dof -= np.linalg.matrix_rank(fit.jac)
    if not np.all(np.abs(residual(x)) <= 1e-8):
        errors = residual(x)
        bad = []
        offset = 0
        for i, (kind, ids, _) in enumerate(rules):
            count = 2 if kind in ("coincident", "concentric", "symmetry") else 1
            if not np.all(np.abs(errors[offset : offset + count]) <= 1e-8):
                bad.append(f"#{i + 1} {kind} {' '.join(ids)}")
            offset += count
        raise ValueError(
            "Unsatisfied sketch constraints. Check dimensions or release a point. "
            + ", ".join(bad)
        )
    for kind, ids, _ in rules:
        if kind == "symmetry":
            ids = ids[2:]
        if kind in ("angle", "parallel", "perpendicular", "tangent", "symmetry"):
            for a, b in zip(ids[::2], ids[1::2]):
                if np.linalg.norm(pts[a] - pts[b]) < 1e-8:
                    raise ValueError("Undefined direction")
    if diagnostics is not None:
        moving = set(free)
        redundant = set()
        if rules and free:
            rank = len(x) - dof
            null = np.linalg.svd(fit.jac, full_matrices=True)[2][rank:]
            moving = {
                key
                for i, key in enumerate(free)
                if np.linalg.norm(null[:, 2 * i : 2 * i + 2]) > 1e-8
            }
            offset = 0
            previous = 0
            for i, (kind, _, _) in enumerate(rules):
                offset += 2 if kind in ("coincident", "concentric", "symmetry") else 1
                current = np.linalg.matrix_rank(fit.jac[:offset])
                if current == previous:
                    redundant.add(i)
                previous = current
        diagnostics.update(moving=moving, redundant=redundant)
    return {k: tuple(v.tolist()) for k, v in pts.items()}, int(dof)
