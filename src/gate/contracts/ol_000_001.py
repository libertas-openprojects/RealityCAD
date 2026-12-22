"""Contract derived from the operator-supplied OL-000-001 fixture."""
from importlib import import_module
from pathlib import Path
from math import cos, sin, tau

from build123d import Align, Cylinder, Pos
from src.cad.fit import dimension, probe

ROOT = Path(__file__).resolve().parents[3] / "tests/fixtures/ol-000-001"
STEP = ROOT / "machine_assembly.step"
SOURCE = ROOT / "source/fabmachine"
assembly = import_module("tests.fixtures.ol-000-001.source.fabmachine.assembly")
params = import_module("tests.fixtures.ol-000-001.source.fabmachine.params")
AssemblyParams = params.AssemblyParams

# All test citations refer to tests/fixtures/ol-000-001/reference/test_assembly.py.
# test_assembly_compound_roundtrip:261 and test_step_roundtrip_preserves_volume:252
VOLUME_REL = 1e-3


def nominal(p):
    return assembly.make_machine_assembly(p)

# test_no_cross_module_interference:124
OVERLAP = 1e-6

SEAT = "test_modules_seated_on_bed:84,87-88"
EDGE = "test_bed_envelope_contains_modules:96-99"
GAP = "test_module_gaps_meet_clearance:111"
HOLES = "test_bed_mount_holes_match_modules:139-141,151-153"
# test_modules_seated_on_bed:84,87-88, test_bed_envelope_contains_modules:96-99,
# test_module_gaps_meet_clearance:111, test_transfer_planes_match_placed_geometry:163-174
MM = 0.01
# test_bed_mount_holes_match_modules:139-141,151-153 (radius reduction and common volume)
PROBE_INSET = 0.5
HOLE_VOLUME = 1e-6
BASE = (Align.CENTER, Align.CENTER, Align.MIN)
MOUNTS = {"ll": "ll_chamber", "rie": "rie_vessel", "ma": "ma_base"}


def seating(run, parts, p):
    bed = parts["bed"].bounding_box()
    # Bed datum and nominal zero gap from test_modules_seated_on_bed:84,87-88.
    dimension(run, "seating", "bed top", bed.max.Z, 0, MM, SEAT)
    dimension(run, "seating", "bed underside", bed.min.Z, -p.bed_t, MM, SEAT)
    for group, mounting in MOUNTS.items():
        lowest = min(s.bounding_box().min.Z for n, s in parts.items() if n.startswith(group+"_"))
        dimension(run, "seating", group+" lowest Z", lowest, 0, MM, SEAT)
        gap = parts[mounting].bounding_box().min.Z - bed.max.Z
        dimension(run, "seating", mounting+" to bed", gap, 0, MM, SEAT)


def envelope(run, parts, p):
    spans = []
    for group in MOUNTS:
        boxes = {n: s.bounding_box() for n, s in parts.items() if n.startswith(group+"_")}
        spans.append((min(b.min.X for b in boxes.values()), max(b.max.X for b in boxes.values()), group))
        for name, box in boxes.items():
            for axis, length in (("X", p.bed_x), ("Y", p.bed_y)):
                dimension(run, "envelope", f"{name} min {axis}", getattr(box.min, axis),
                          -length/2, MM, EDGE, "minimum")
                dimension(run, "envelope", f"{name} max {axis}", getattr(box.max, axis),
                          length/2, MM, EDGE, "maximum")
    spans.sort()
    for (_, end, left), (start, _, right) in zip(spans, spans[1:]):
        dimension(run, "clearance", f"{left} to {right} X gap", start-end,
                  p.module_clearance, MM, GAP, "minimum")


def holes(p):
    ll, ma = p.loadlock, p.aligner
    for i in range(ll.n_bolts):
        angle = tau*i/ll.n_bolts
        yield ("ll_chamber", p.loadlock_x + ll.bolt_circle/2*cos(angle),
               p.loadlock_y + ll.bolt_circle/2*sin(angle), ll.bolt_hole_d, ll.flange_t)
    for sx in (-1, 1):
        for sy in (-1, 1):
            yield ("ma_base", p.aligner_x + sx*(ma.base_x/2-ma.mount_inset),
                   p.aligner_y + sy*(ma.base_y/2-ma.mount_inset), ma.mount_hole_d, ma.base_t)


def mounting(run, parts, p):
    for i, (name, x, y, diameter, thickness) in enumerate(holes(p)):
        # Extend the upstream through-bed probe through the mating flange too.
        bore = Pos(x, y, -p.bed_t) * Cylinder(diameter/2-PROBE_INSET,
                                             p.bed_t+thickness, align=BASE)
        probe(run, "mounting", f"bed/{name} bolt {i} at ({x}, {y}) mm", bore,
              {"bed": parts["bed"], name: parts[name]}, HOLE_VOLUME, HOLES)
