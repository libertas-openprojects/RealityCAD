"""Validation suite for the whole-machine assembly (OL-000-001).

Re-derives the interface contract from AssemblyParams and the module
parameters, so a parameter change that breaks placement, seating, clearance,
or the transfer planes fails here instead of at the robot phase. The
cross-module interference and access-clearance checks are the point of this
suite: no per-module test can see them.
"""

from __future__ import annotations

import itertools
import subprocess
import sys
from math import cos, pi, sin
from pathlib import Path

import pytest
from build123d import Align, Box, Compound, Cylinder, Pos, export_step, import_step

from fabmachine.assembly import (
    make_machine_assembly,
    transfer_planes,
)
from fabmachine.export import export_machine_step_files
from fabmachine.params import (
    ALUMINIUM_DENSITY_G_CM3,
    STEEL_DENSITY_G_CM3,
    AssemblyParams,
)

REPO = Path(__file__).resolve().parents[2]
STEP_DIR = REPO / "build" / "step"

_CMIN3 = (Align.CENTER, Align.CENTER, Align.MIN)
MODULES = ("ll", "rie", "ma")


def _group(name: str) -> str:
    """Module group of an assembly part key (ll / rie / ma / bed / track)."""
    return name.split("_", 1)[0]


@pytest.fixture(scope="module")
def params() -> AssemblyParams:
    return AssemblyParams()


@pytest.fixture(scope="module")
def parts(params):
    return make_machine_assembly(params)


# --- geometry validity -------------------------------------------------------


def test_parts_are_valid_solids(parts):
    for name, part in parts.items():
        assert part.is_valid, f"{name} is not a valid solid"
        assert part.volume > 0, f"{name} has no volume"


def test_part_set_matches_bom(parts):
    expected = {
        "ll_chamber",
        "ll_pedestal",
        "rie_vessel",
        "rie_door",
        "rie_window",
        "rie_electrode_lower",
        "rie_electrode_upper",
        "rie_insulator",
        "rie_post_0",
        "rie_post_1",
        "rie_post_2",
        "ma_base",
        "ma_column",
        "ma_chuck_stage",
        "ma_bearing_stub",
        "ma_chuck",
        "ma_wafer",
        "ma_mask",
        "ma_mask_holder",
        "ma_z_stage",
        "ma_lamp_head",
        "ma_fresnel",
        "ma_microscope_0",
        "ma_microscope_1",
        "bed",
        "track_rail",
    }
    assert set(parts) == expected


# --- seating and envelope ----------------------------------------------------


def test_modules_seated_on_bed(parts, params):
    """Each module's lowest face sits on the bed top face (z = 0)."""
    for prefix in MODULES:
        z_min = min(parts[n].bounding_box().min.Z for n in parts if _group(n) == prefix)
        assert z_min == pytest.approx(0.0, abs=0.01), (
            f"module {prefix} is not seated on the bed"
        )
    bb = parts["bed"].bounding_box()
    assert pytest.approx(0.0, abs=0.01) == bb.max.Z
    assert pytest.approx(-params.bed_t, abs=0.01) == bb.min.Z


def test_bed_envelope_contains_modules(parts, params):
    for name, part in parts.items():
        if _group(name) in ("bed", "track"):
            continue
        bb = part.bounding_box()
        assert -params.bed_x / 2 - 0.01 <= bb.min.X, f"{name} overhangs the bed in X"
        assert params.bed_x / 2 + 0.01 >= bb.max.X, f"{name} overhangs the bed in X"
        assert -params.bed_y / 2 - 0.01 <= bb.min.Y, f"{name} overhangs the bed in Y"
        assert params.bed_y / 2 + 0.01 >= bb.max.Y, f"{name} overhangs the bed in Y"


def test_module_gaps_meet_clearance(parts, params):
    """Adjacent module footprints keep at least module_clearance along X."""
    spans = {}
    for prefix in MODULES:
        bbs = [parts[n].bounding_box() for n in parts if _group(n) == prefix]
        spans[prefix] = (min(b.min.X for b in bbs), max(b.max.X for b in bbs))
    order = sorted(spans.items(), key=lambda kv: kv[1][0])
    for (na, (_, xa1)), (nb, (xb0, _)) in zip(order, order[1:], strict=False):
        gap = xb0 - xa1
        assert gap >= params.module_clearance - 0.01, (
            f"gap {na}->{nb} is {gap:.1f} mm, below {params.module_clearance}"
        )


# --- interference (the cross-module check no per-module test can do) ---------


def test_no_cross_module_interference(parts):
    """Parts from different groups may touch but never overlap."""
    for na, nb in itertools.combinations(parts, 2):
        if _group(na) == _group(nb):
            continue  # same-module pairs are covered by the module suites
        common = parts[na] & parts[nb]
        assert common.volume < 1e-6, f"{na} interferes with {nb}"


# --- mount holes -------------------------------------------------------------


def test_bed_mount_holes_match_modules(parts, params):
    """Bed holes are through, at positions derived from the module patterns."""
    ll = params.loadlock
    for i in range(ll.n_bolts):
        a = 2 * pi * i / ll.n_bolts
        probe = Pos(
            params.loadlock_x + ll.bolt_circle / 2 * cos(a),
            params.loadlock_y + ll.bolt_circle / 2 * sin(a),
            -params.bed_t - 1,
        ) * Cylinder(
            radius=ll.bolt_hole_d / 2 - 0.5, height=params.bed_t + 2, align=_CMIN3
        )
        assert (parts["bed"] & probe).volume < 1e-6, (
            f"load-lock bolt hole {i} is not through the bed"
        )
    ma = params.aligner
    hx = ma.base_x / 2 - ma.mount_inset
    hy = ma.base_y / 2 - ma.mount_inset
    for sx in (-1, 1):
        for sy in (-1, 1):
            probe = Pos(
                params.aligner_x + sx * hx,
                params.aligner_y + sy * hy,
                -params.bed_t - 1,
            ) * Cylinder(
                radius=ma.mount_hole_d / 2 - 0.5, height=params.bed_t + 2, align=_CMIN3
            )
            assert (parts["bed"] & probe).volume < 1e-6, (
                "aligner mount hole is not through the bed"
            )


# --- transfer-plane contract -------------------------------------------------


def test_transfer_planes_match_placed_geometry(parts, params):
    """Derived contract planes equal the placed geometry's actual planes."""
    planes = transfer_planes(params)
    assert planes["aligner_wafer"] == pytest.approx(
        parts["ma_wafer"].bounding_box().max.Z, abs=0.01
    )
    assert planes["loadlock_wafer"] == pytest.approx(
        parts["ll_pedestal"].bounding_box().max.Z, abs=0.01
    )
    assert planes["loadlock_gate"] == pytest.approx(
        parts["ll_chamber"].bounding_box().max.Z, abs=0.01
    )
    assert planes["rie_wafer"] == pytest.approx(
        parts["rie_electrode_lower"].bounding_box().max.Z, abs=0.01
    )
    assert planes["rie_door_seat"] == pytest.approx(
        parts["rie_vessel"].bounding_box().max.Z, abs=0.01
    )
    assert (
        pytest.approx(planes["rie_door_seat"], abs=0.01)
        == parts["rie_door"].bounding_box().min.Z
    )
    # stack ordering within each module
    assert planes["loadlock_wafer"] < planes["loadlock_gate"]
    assert planes["rie_wafer"] < planes["rie_door_seat"] < planes["rie_door_top"]
    assert planes["aligner_wafer"] < planes["aligner_fresnel"]


# --- access and clearance envelopes ------------------------------------------


def test_track_corridor_clear(parts, params):
    """The wafer-transfer corridor along the rail hits no module part."""
    z0 = transfer_planes(params)["aligner_wafer"]
    corridor = Pos(0, params.rail_y, z0) * Box(
        params.bed_x,
        params.rail_w,
        params.aligner.wafer_t + params.transfer_clearance,
        align=_CMIN3,
    )
    for name, part in parts.items():
        if _group(name) in ("bed", "track"):
            continue
        assert (part & corridor).volume < 1e-6, f"{name} blocks the transfer corridor"


def test_port_access_columns_clear(parts, params):
    """Vertical access above the load-lock gate and RIE door is unobstructed
    by foreign parts (each module's own hardware is exempt)."""
    planes = transfer_planes(params)
    column_ll = Pos(
        params.loadlock_x, params.loadlock_y, planes["loadlock_gate"]
    ) * Cylinder(
        radius=params.loadlock.gate_bore_d / 2,
        height=params.access_h,
        align=_CMIN3,
    )
    column_rie = Pos(params.rie_x, params.rie_y, planes["rie_door_top"]) * Cylinder(
        radius=params.rie.chamber_id / 2,
        height=params.access_h,
        align=_CMIN3,
    )
    for name, part in parts.items():
        if _group(name) != "ll":
            assert (part & column_ll).volume < 1e-6, (
                f"{name} blocks the load-lock gate access"
            )
        if _group(name) != "rie":
            assert (part & column_rie).volume < 1e-6, (
                f"{name} blocks the RIE door access"
            )


def test_exposure_volume_clear(parts, params):
    """No foreign part intrudes into the aligner's exposure column."""
    planes = transfer_planes(params)
    ma = params.aligner
    column = Pos(params.aligner_x, params.aligner_y, planes["aligner_wafer"]) * (
        Cylinder(
            radius=ma.wafer_diameter / 2,
            height=planes["aligner_fresnel"] - planes["aligner_wafer"],
            align=_CMIN3,
        )
    )
    for name, part in parts.items():
        if _group(name) != "ma":
            assert (part & column).volume < 1e-6, (
                f"{name} intrudes into the exposure volume"
            )


# --- mass --------------------------------------------------------------------


def test_assembly_mass_sane(parts):
    mass_kg = (
        sum(p.volume for p in parts.values()) / 1000.0 * STEEL_DENSITY_G_CM3 / 1000.0
    )
    # all-steel upper bound (~58 kg); the bed and aligner are aluminium, so
    # the band only catches unit errors and gross geometry mistakes
    assert 30.0 < mass_kg < 90.0, f"assembly mass {mass_kg:.1f} kg outside sane range"


# --- STEP export round-trip ---------------------------------------------------


def test_step_roundtrip_preserves_volume(parts, tmp_path):
    out = tmp_path / "bed.step"
    export_step(parts["bed"], str(out))
    reimported = import_step(str(out))
    assert reimported.volume == pytest.approx(parts["bed"].volume, rel=1e-3)


def test_assembly_compound_roundtrip(params, tmp_path):
    """The full 26-part assembly exports as one compound and re-imports."""
    asm = Compound(children=list(make_machine_assembly(params).values()))
    out = tmp_path / "assembly.step"
    export_step(asm, str(out))
    back = import_step(str(out))
    assert back.volume == pytest.approx(asm.volume, rel=1e-3)
    assert back.is_valid


def test_step_files_exist_in_build_dir(params):
    """The export entry point writes every machine artifact to build/step.

    Uses the same exporter the FreeCAD front end runs, so the suite
    re-checks the viewer's input wiring on every parameter change.
    """
    written = export_machine_step_files(STEP_DIR, params)
    assert set(written) == {
        "machine_bed",
        "machine_track",
        "machine_loadlock",
        "machine_rie",
        "machine_aligner",
        "machine_assembly",
    }
    for path in written.values():
        assert path.stat().st_size > 0


# --- drawing pipeline (slow) -------------------------------------------------


@pytest.mark.slow
def test_drawing_sheet_generates_without_errors():
    out = REPO / "build" / "drawing" / "machine_bed.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "step2drawing",
            str(STEP_DIR / "machine_bed.step"),
            "-o",
            str(out),
            "--title",
            "Integrated fab machine bed",
            "--number",
            "OL-000-001",
            "--material",
            "Aluminium 6061",
            "--density",
            str(ALUMINIUM_DENSITY_G_CM3),
            "--section",
            "--lang",
            "en",
            "--up",
            "z",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "0 error(s)" in result.stdout + result.stderr
    assert out.exists() and out.stat().st_size > 0
