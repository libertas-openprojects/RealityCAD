"""Parametric load-lock module (build123d, algebra mode).

Atmosphere<->vacuum interface of the hybrid platform (Research/findings.md):
a closed-bottom cup chamber with top gate flange, bottom mounting flange,
side pump port, and an internal wafer pedestal ring. Dimensions in mm.

Returns named solids so the test suite can check validity, interference,
mass, and envelope independently.
"""

from __future__ import annotations

from math import cos, pi, sin

from build123d import Align, Cylinder, Part, Pos, Rot

from .params import LoadLockParams

_CMIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _cyl(radius: float, height: float, z: float = 0.0) -> Part:
    """Z-aligned cylinder whose bottom face sits on plane z."""
    return Pos(0, 0, z) * Cylinder(radius=radius, height=height, align=_CMIN)


def make_load_lock(p: LoadLockParams) -> dict[str, Part]:
    r_in = p.chamber_id / 2
    r_out = r_in + p.wall_t
    total_h = p.floor_t + p.chamber_h

    # --- chamber cup: outer body minus interior bore (open top) ---
    cup = _cyl(r_out, total_h) - _cyl(r_in, p.chamber_h, p.floor_t)

    # --- flanges with bolt-hole patterns ---
    def flange(z: float, center_bore_r: float) -> Part:
        f = _cyl(p.flange_od / 2, p.flange_t, z)
        f -= _cyl(center_bore_r, p.flange_t + 2, z - 1)
        for i in range(p.n_bolts):
            a = 2 * pi * i / p.n_bolts
            f -= Pos(p.bolt_circle / 2 * cos(a), p.bolt_circle / 2 * sin(a), z - 1) * Cylinder(
                radius=p.bolt_hole_d / 2, height=p.flange_t + 2, align=_CMIN
            )
        return f

    # bottom mounting flange sits BELOW the chamber floor (no ledge inside);
    # its central bore is the pump passage, continued through the floor plate
    bottom = flange(-p.flange_t, p.pump_bore_d / 2)
    top = flange(total_h, p.gate_bore_d / 2)  # gate-valve / wafer-transfer port
    floor_bore = _cyl(p.pump_bore_d / 2, p.floor_t + p.flange_t + 2, -p.flange_t - 1)

    # --- side pump port: boss + bore through the wall (-Y side) ---
    z_mid = p.floor_t + p.chamber_h / 2
    y_start = -(r_out - 2.0)  # 2 mm overlap into the shell for a clean union
    boss_len = p.pump_boss_od + 2.0
    boss = (
        Pos(0, y_start, z_mid)
        * Rot(90, 0, 0)
        * Cylinder(radius=p.pump_boss_od / 2, height=boss_len, align=_CMIN)
    )
    pump_bore = (
        Pos(0, 0, z_mid)
        * Rot(90, 0, 0)
        * Cylinder(radius=p.pump_bore_d / 2, height=r_out + boss_len + 2, align=_CMIN)
    )

    chamber = cup + boss - pump_bore - floor_bore + bottom + top

    # --- wafer pedestal ring (separate part: interference + BOM checks) ---
    pedestal = _cyl(p.pedestal_od / 2, p.pedestal_h, p.floor_t) - _cyl(
        p.pedestal_id / 2, p.pedestal_h + 2, p.floor_t - 1
    )

    return {"chamber": chamber, "pedestal": pedestal}
