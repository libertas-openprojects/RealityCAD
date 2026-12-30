"""Local chamber only. Predicates and tolerances from reference/load_cases.py."""

from collections import Counter
from importlib import import_module
from math import hypot, dist
from src.sim.calculix.faces import boundary, nodes
from src.sim.calculix.models import Sets
from src.sim.calculix.runner import digest
from .ol_000_001 import params, SOURCE

STEP_HASH = "97dbf04628a7bb4257792868f534b5b7c313b742f1db80d4fa3ae4baed783027"
SOURCES = {
    "params.py": "b66134794cb6e76d9e3d1001c75973a95a78880650e6ff39ebc552f932e56e3f",
    "load_lock.py": "c55b4b710af20f9a87abde076595f81af0a475cd0c79c98fee22910013e6b008",
}
P = params.LoadLockParams()


def chamber(step):
    if digest(step) != STEP_HASH or any(
        digest(SOURCE / k) != v for k, v in SOURCES.items()
    ):
        raise ValueError("unverified local ll_chamber identity")
    module = import_module("tests.fixtures.ol-000-001.source.fabmachine.load_lock")
    return module.make_load_lock(P)["chamber"]


def region(point, normal):
    x, y, z = point
    _, ny, nz = normal
    radius = hypot(x, y)
    top = P.floor_t + P.chamber_h
    inner = P.chamber_id / 2
    pump = P.pump_bore_d / 2
    near = lambda a, b: abs(a - b) < 0.75
    if nz < -0.9 and near(z, -P.flange_t):
        return "mount"
    if near(radius, inner):
        return "bore"
    if nz > 0.9 and near(z, P.floor_t):
        return "floor_top"
    if z > top - 0.5 and near(radius, P.gate_bore_d / 2):
        return "gate_bore"
    if abs(ny) < 0.3 and near(hypot(x, z - top + P.chamber_h / 2), pump):
        return "pump_bore"
    if z < P.floor_t + 1 and near(radius, pump):
        return "floor_passage"
    if radius < inner + 1 and nz < -0.9 and near(z, top):
        return "flange_under_cavity"
    return "atmosphere"


def classify(mesh, case):
    census = Counter()
    pressure = []
    for element, label, p, n in boundary(mesh):
        kind = region(p, n)
        census[kind] += 1
        if kind == "atmosphere":
            pressure.append((element, label))
    if len(census) != 8:
        raise ValueError(f"incomplete chamber face census {census}")
    fixed = nodes(mesh, lambda x, y, z: abs(z + P.flange_t) < 0.5)
    probe = None
    if case.regime == "static":
        (probe,) = nodes(mesh, lambda *p: dist(p, case.point) < 1e-9)
    return Sets(fixed, pressure, dict(census), probe)


def selected_chamber(step, parts):
    """Use submitted STEP solid for variants, only after bidirectional comparison."""
    if digest(step) == STEP_HASH:
        return chamber(step)
    from build123d import Pos
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from .ol_000_001 import AssemblyParams, STEP

    p = AssemblyParams()
    actual = (
        Pos(-p.loadlock_x, -p.loadlock_y, -p.loadlock.flange_t) * parts["ll_chamber"]
    )
    reference = chamber(STEP)
    for a, b in ((actual, reference), (reference, actual)):
        delta = BRepAlgoAPI_Cut(a.wrapped, b.wrapped)
        if (
            not delta.IsDone()
            or delta.Shape().IsNull()
            or TopExp_Explorer(delta.Shape(), TopAbs_SOLID).More()
        ):
            raise ValueError(
                "Chamber geometry differs from validated local pressure contract"
            )
    return actual
