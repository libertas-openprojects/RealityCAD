"""Contract derived from the operator-supplied OL-000-001 fixture."""

from importlib import import_module
from pathlib import Path
from math import cos, sin, tau

from build123d import Align, Box, Cylinder, GeomType, Pos
from src.cad.fit import dimension, probe

ROOT = Path(__file__).resolve().parents[3] / "tests/fixtures/ol-000-001"
STEP = ROOT / "machine_assembly.step"
SOURCE = ROOT / "source/fabmachine"
assembly = import_module("tests.fixtures.ol-000-001.source.fabmachine.assembly")
params = import_module("tests.fixtures.ol-000-001.source.fabmachine.params")
AssemblyParams = params.AssemblyParams

# All test citations refer to tests/fixtures/ol-000-001/reference/test_assembly.py.
# test_assembly_compound_roundtrip:304 and test_step_roundtrip_preserves_volume:295
VOLUME_REL = 1e-3


def nominal(p):
    return assembly.make_machine_assembly(p)


# test_no_cross_module_interference:144
OVERLAP = 1e-6

SEAT = "test_modules_seated_on_bed:102,106-107"
EDGE = "test_bed_envelope_contains_modules:115-118"
GAP = "test_module_gaps_meet_clearance:130"
HOLES = "test_bed_mount_holes_match_modules:160-162,175-177"
# test_modules_seated_on_bed:102,106-107, test_bed_envelope_contains_modules:115-118,
# test_module_gaps_meet_clearance:130, test_transfer_planes_match_placed_geometry:188-206
MM = 0.01
# test_bed_mount_holes_match_modules:160-162,175-177 (radius reduction and common volume)
PROBE_INSET = 0.5
HOLE_VOLUME = 1e-6
BASE = (Align.CENTER, Align.CENTER, Align.MIN)
MOUNTS = {"ll": "ll_chamber", "rie": "rie_vessel", "ma": "ma_base"}


def seating(run, parts, p):
    bed = parts["bed"].bounding_box()
    # Bed datum and nominal zero gap from test_modules_seated_on_bed:102,106-107.
    dimension(run, "seating", "bed top", bed.max.Z, 0, MM, SEAT)
    dimension(run, "seating", "bed underside", bed.min.Z, -p.bed_t, MM, SEAT)
    for group, mounting in MOUNTS.items():
        lowest = min(
            s.bounding_box().min.Z
            for n, s in parts.items()
            if n.startswith(group + "_")
        )
        dimension(run, "seating", group + " lowest Z", lowest, 0, MM, SEAT)
        gap = parts[mounting].bounding_box().min.Z - bed.max.Z
        dimension(run, "seating", mounting + " to bed", gap, 0, MM, SEAT)


def envelope(run, parts, p):
    spans = []
    for group in MOUNTS:
        boxes = {
            n: s.bounding_box() for n, s in parts.items() if n.startswith(group + "_")
        }
        spans.append(
            (
                min(b.min.X for b in boxes.values()),
                max(b.max.X for b in boxes.values()),
                group,
            )
        )
        for name, box in boxes.items():
            for axis, length in (("X", p.bed_x), ("Y", p.bed_y)):
                dimension(
                    run,
                    "envelope",
                    f"{name} min {axis}",
                    getattr(box.min, axis),
                    -length / 2,
                    MM,
                    EDGE,
                    "minimum",
                )
                dimension(
                    run,
                    "envelope",
                    f"{name} max {axis}",
                    getattr(box.max, axis),
                    length / 2,
                    MM,
                    EDGE,
                    "maximum",
                )
    spans.sort()
    for (_, end, left), (start, _, right) in zip(spans, spans[1:]):
        dimension(
            run,
            "clearance",
            f"{left} to {right} X gap",
            start - end,
            p.module_clearance,
            MM,
            GAP,
            "minimum",
        )


def holes(p):
    ll, ma = p.loadlock, p.aligner
    for i in range(ll.n_bolts):
        angle = tau * i / ll.n_bolts
        yield (
            "ll_chamber",
            p.loadlock_x + ll.bolt_circle / 2 * cos(angle),
            p.loadlock_y + ll.bolt_circle / 2 * sin(angle),
            ll.bolt_hole_d,
            ll.flange_t,
        )
    for sx in (-1, 1):
        for sy in (-1, 1):
            yield (
                "ma_base",
                p.aligner_x + sx * (ma.base_x / 2 - ma.mount_inset),
                p.aligner_y + sy * (ma.base_y / 2 - ma.mount_inset),
                ma.mount_hole_d,
                ma.base_t,
            )


def mounting(run, parts, p):
    for i, (name, x, y, diameter, thickness) in enumerate(holes(p)):
        # Extend the upstream through-bed probe through the mating flange too.
        bore = Pos(x, y, -p.bed_t) * Cylinder(
            diameter / 2 - PROBE_INSET, p.bed_t + thickness, align=BASE
        )
        probe(
            run,
            "mounting",
            f"bed/{name} bolt {i} at ({x}, {y}) mm",
            bore,
            {"bed": parts["bed"], name: parts[name]},
            HOLE_VOLUME,
            HOLES,
        )


TRANSFER = "test_transfer_planes_match_placed_geometry:188-210"
# test_track_corridor_clear:228, test_port_access_columns_clear:249,253,
# test_exposure_volume_clear:271
ACCESS_VOLUME = 1e-6


def planes(p):
    """Independent stack derivation from assembly.py module_z_offsets and transfer_planes."""
    ll, rie, ma = p.loadlock, p.rie, p.aligner
    floor_ll = ll.flange_t + ll.floor_t
    floor_rie = rie.bottom_flange_t + rie.floor_t
    return {
        "aligner_wafer": ma.base_t
        + ma.chuck_stage_h
        + ma.bearing_stub_h
        + ma.chuck_t
        + ma.wafer_t,
        "aligner_fresnel": ma.base_t
        + ma.column_h
        - ma.lamp_h
        - ma.lens_h
        - ma.fresnel_t,
        "loadlock_wafer": floor_ll + ll.pedestal_h,
        "loadlock_gate": floor_ll + ll.chamber_h + ll.flange_t,
        "rie_wafer": floor_rie + rie.insulator_t + rie.electrode_t,
        "rie_door_seat": floor_rie + rie.chamber_h,
        "rie_door_top": floor_rie + rie.chamber_h + rie.door_t,
    }


def transfer(run, parts, p):
    expected = planes(p)
    boxes = {name: part.bounding_box() for name, part in parts.items()}
    # rie_chamber.py:112-120 puts an inlet above the plate's top face.
    lid = max(
        (
            f
            for f in parts["rie_door"].faces()
            if f.geom_type == GeomType.PLANE and f.normal_at().Z > 0
        ),
        key=lambda f: f.area,
    )
    actual = {
        "aligner_wafer": boxes["ma_wafer"].max.Z,
        "aligner_fresnel": boxes["ma_fresnel"].min.Z,
        "loadlock_wafer": boxes["ll_pedestal"].max.Z,
        "loadlock_gate": boxes["ll_chamber"].max.Z,
        "rie_wafer": boxes["rie_electrode_lower"].max.Z,
        "rie_door_seat": boxes["rie_vessel"].max.Z,
        "rie_door_top": lid.center().Z,
    }
    for name, z in actual.items():
        dimension(run, "transfer", name, z, expected[name], MM, TRANSFER)
    dimension(
        run,
        "transfer",
        "rie_door underside",
        boxes["rie_door"].min.Z,
        expected["rie_door_seat"],
        MM,
        TRANSFER,
    )
    for lower, upper in (
        ("aligner_wafer", "aligner_fresnel"),
        ("loadlock_wafer", "loadlock_gate"),
        ("rie_wafer", "rie_door_seat"),
        ("rie_door_seat", "rie_door_top"),
    ):
        if actual[lower] >= actual[upper]:
            run.findings.append(
                dict(
                    check="transfer",
                    source=TRANSFER,
                    message=f"{lower} must lie below {upper}",
                )
            )


def access(run, parts, p):
    z = planes(p)
    rail = Pos(0, p.rail_y, z["aligner_wafer"]) * Box(
        p.bed_x, p.rail_w, p.aligner.wafer_t + p.transfer_clearance, align=BASE
    )
    probe(
        run,
        "corridor",
        "atmospheric path",
        rail,
        {n: s for n, s in parts.items() if n not in ("bed", "track_rail")},
        ACCESS_VOLUME,
        "test_track_corridor_clear:228",
    )
    columns = [
        (
            "ll",
            p.loadlock_x,
            p.loadlock_y,
            z["loadlock_gate"],
            p.loadlock.gate_bore_d,
            p.access_h,
            "test_port_access_columns_clear:249",
        ),
        (
            "rie",
            p.rie_x,
            p.rie_y,
            z["rie_door_top"],
            p.rie.chamber_id,
            p.access_h,
            "test_port_access_columns_clear:253",
        ),
        (
            "ma",
            p.aligner_x,
            p.aligner_y,
            z["aligner_wafer"],
            p.aligner.wafer_diameter,
            z["aligner_fresnel"] - z["aligner_wafer"],
            "test_exposure_volume_clear:271",
        ),
    ]
    for owner, x, y, base, diameter, height, source in columns:
        envelope = Pos(x, y, base) * Cylinder(diameter / 2, height, align=BASE)
        probe(
            run,
            "exposure" if owner == "ma" else "access",
            owner + " column",
            envelope,
            {n: s for n, s in parts.items() if not n.startswith(owner + "_")},
            ACCESS_VOLUME,
            source,
        )
