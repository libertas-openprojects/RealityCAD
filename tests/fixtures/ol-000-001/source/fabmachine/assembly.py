"""Parametric whole-machine assembly (build123d, algebra mode).

First integration layer of the hybrid platform (Research/findings.md): places
the three finished modules — load-lock, RIE chamber, mask aligner — on a
shared bed, plus a placeholder atmospheric track rail marking the future
robot path. Drawing OL-000-001. Dimensions in mm.

Contract:

- bed origin at the bed centre, bed top face at z = 0; each module is placed
  by a bed-coord offset of its local origin (``module_z_offsets``), its
  mounting-face underside seated on the bed top.
- wafer-transfer planes in bed coords are derived from the module parameters
  by ``transfer_planes``; the assembly test suite re-checks the placed
  geometry against them, so a change to any module's internal stack fails
  here instead of at the robot phase.
- bed mount holes exist only where a module has a bolt pattern (load-lock
  8x M8 on its bolt circle, aligner 4x M6 at its base-hole positions). The
  RIE bottom flange is plain in v1, so it seats face-to-face on the bed.
- the placeholder rail is the atmospheric-zone robot path only; the vacuum
  modules are reached from above through their top ports (checked by the
  assembly access-clearance tests).

Returns a flat dict keyed "<module>_<part>" (module prefixes: ll, rie, ma)
plus "bed" and "track_rail", so the test suite can check cross-module
interference, seating, envelope, and access clearance independently.
"""

from __future__ import annotations

from math import cos, pi, sin

from build123d import Align, Box, Cylinder, Part, Pos

from .load_lock import make_load_lock
from .mask_aligner import make_mask_aligner
from .params import AssemblyParams
from .rie_chamber import make_rie_chamber

_CMIN = (Align.CENTER, Align.CENTER, Align.MIN)


def module_z_offsets(p: AssemblyParams) -> dict[str, float]:
    """Bed-coord z offset of each module's local origin.

    Each module's mounting-face underside seats on the bed top (z = 0):
    the load-lock bottom flange underside is at local -flange_t, the RIE
    bottom flange underside at -bottom_flange_t, and the aligner base
    underside at 0.
    """
    return {
        "ll": p.loadlock.flange_t,
        "rie": p.rie.bottom_flange_t,
        "ma": 0.0,
    }


def transfer_planes(p: AssemblyParams) -> dict[str, float]:
    """Wafer-transfer contract planes, bed coords (z above bed top, mm).

    Mirrors the z-stacks derived inside the module builders; the assembly
    test suite checks the placed geometry against these values.
    """
    ll, rie, ma = p.loadlock, p.rie, p.aligner
    z_ll = ll.flange_t
    z_rie = rie.bottom_flange_t
    return {
        # aligner: atmospheric track module; wafer plane is the transfer height
        "aligner_wafer": (ma.base_t + ma.chuck_stage_h + ma.bearing_stub_h
                          + ma.chuck_t + ma.wafer_t),
        "aligner_fresnel": (ma.base_t + ma.column_h - ma.lamp_h
                            - ma.lens_h - ma.fresnel_t),
        # load-lock: wafer rests on the pedestal; transfer is through the top gate
        "loadlock_wafer": ll.floor_t + ll.pedestal_h + z_ll,
        "loadlock_gate": ll.floor_t + ll.chamber_h + ll.flange_t + z_ll,
        # RIE: wafer rests on the lower electrode; access is by removing the door
        "rie_wafer": rie.floor_t + rie.insulator_t + rie.electrode_t + z_rie,
        "rie_door_seat": rie.floor_t + rie.chamber_h + z_rie,
        "rie_door_top": rie.floor_t + rie.chamber_h + rie.door_t + z_rie,
    }


def make_machine_assembly(p: AssemblyParams) -> dict[str, Part]:
    ll_x, ll_y = p.loadlock_x, p.loadlock_y
    ma_x, ma_y = p.aligner_x, p.aligner_y

    # --- bed: plate with mount holes derived from the module patterns ---
    bed = Pos(0, 0, -p.bed_t) * Box(p.bed_x, p.bed_y, p.bed_t, align=_CMIN)
    ll = p.loadlock
    for i in range(ll.n_bolts):
        a = 2 * pi * i / ll.n_bolts
        bed -= (
            Pos(ll_x + ll.bolt_circle / 2 * cos(a),
                ll_y + ll.bolt_circle / 2 * sin(a), -p.bed_t - 1)
            * Cylinder(radius=ll.bolt_hole_d / 2, height=p.bed_t + 2,
                       align=_CMIN)
        )
    ma = p.aligner
    hx = ma.base_x / 2 - ma.mount_inset
    hy = ma.base_y / 2 - ma.mount_inset
    for sx in (-1, 1):
        for sy in (-1, 1):
            bed -= (
                Pos(ma_x + sx * hx, ma_y + sy * hy, -p.bed_t - 1)
                * Cylinder(radius=ma.mount_hole_d / 2, height=p.bed_t + 2,
                           align=_CMIN)
            )

    # --- placeholder atmospheric track rail (future robot path) ---
    rail = Pos(0, p.rail_y, 0) * Box(p.bed_x, p.rail_w, p.rail_h, align=_CMIN)

    # --- modules, placed on the bed ---
    offsets = module_z_offsets(p)
    placements = (
        ("ll", make_load_lock(ll), ll_x, ll_y, offsets["ll"]),
        ("rie", make_rie_chamber(p.rie), p.rie_x, p.rie_y, offsets["rie"]),
        ("ma", make_mask_aligner(ma), ma_x, ma_y, offsets["ma"]),
    )
    parts: dict[str, Part] = {}
    for prefix, mod_parts, mx, my, zoff in placements:
        for name, part in mod_parts.items():
            parts[f"{prefix}_{name}"] = Pos(mx, my, zoff) * part

    parts["bed"] = bed
    parts["track_rail"] = rail
    return parts
