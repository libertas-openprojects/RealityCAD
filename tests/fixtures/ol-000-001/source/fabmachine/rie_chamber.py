"""Parametric RIE (plasma etch) chamber module (build123d, algebra mode).

Second vacuum module of the hybrid platform: a parallel-plate capacitively
coupled plasma chamber for 12.5 mm wafers. Dimensions in mm.

Layout (z up, chamber axis at the origin, bottom mounting flange underside
at z = -bottom_flange_t):

- vessel: SUS304 cup (floor + wall) with a bolted-door top flange, a plain
  bottom mounting flange, a KF-25-style pump boss low on the -Y wall, and a
  13.56 MHz RF feedthrough boss on the +Y wall at electrode height.
- door: bolted top plate carrying the glass viewport (+X side, line-to-line
  seat; seal compression not modelled) and the 1/4" gas inlet stub (-X side).
- electrode stack: alumina insulator base on the chamber floor; powered
  aluminium lower electrode on it; three alumina posts carrying the grounded
  aluminium upper (counter) electrode; ``electrode_gap`` between the faces
  is the plasma gap. The wafer sits on the lower electrode.

Returns named solids so the test suite can check validity, interference,
mass, and envelope independently. The FEM pressure-boundary solid fuses
vessel + door + window (the bolted door is treated as rigidly closed; the
glass window is sealed line-to-line into its seat).
"""

from __future__ import annotations

from math import cos, pi, sin

from build123d import Align, Cylinder, Part, Pos, Rot

from .params import RIEParams

_CMIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _cyl(radius: float, height: float, z: float = 0.0) -> Part:
    """Z-aligned cylinder whose bottom face sits on plane z."""
    return Pos(0, 0, z) * Cylinder(radius=radius, height=height, align=_CMIN)


def make_rie_chamber(p: RIEParams) -> dict[str, Part]:
    r_in = p.chamber_id / 2
    r_out = r_in + p.wall_t
    total_h = p.floor_t + p.chamber_h  # door seating plane

    # --- vessel: cup + top flange + bottom mounting flange, cavity open top ---
    cup = _cyl(r_out, total_h) - _cyl(r_in, p.chamber_h, p.floor_t)
    top_flange = _cyl(p.flange_od / 2, p.flange_t, total_h - p.flange_t) - _cyl(
        r_in, p.flange_t + 2, total_h - p.flange_t - 1
    )
    bottom_flange = _cyl(p.flange_od / 2, p.bottom_flange_t, -p.bottom_flange_t)
    vessel = cup + top_flange + bottom_flange

    # M5 bolt holes through the top flange (door taps into these in reality;
    # modelled at clearance diameter like the load-lock flanges)
    for i in range(p.n_bolts):
        a = 2 * pi * i / p.n_bolts
        vessel -= (
            Pos(p.bolt_circle / 2 * cos(a), p.bolt_circle / 2 * sin(a),
                total_h - p.flange_t - 1)
            * Cylinder(radius=p.bolt_hole_d / 2, height=p.flange_t + 2, align=_CMIN)
        )

    # --- pump port: boss + bore through the wall (-Y side, low) ---
    z_pump = p.floor_t + p.pump_z_offset
    pump_boss = (
        Pos(0, -(r_out - 2.0), z_pump)  # 2 mm overlap into the shell for a clean union
        * Rot(90, 0, 0)
        * Cylinder(radius=p.pump_boss_od / 2, height=p.pump_boss_od + 2.0, align=_CMIN)
    )
    pump_bore = (
        Pos(0, 0, z_pump)
        * Rot(90, 0, 0)
        * Cylinder(radius=p.pump_bore_d / 2, height=r_out + p.pump_boss_od + 4.0,
                   align=_CMIN)
    )

    # --- RF feedthrough boss + bore (+Y side, at lower-electrode height) ---
    z_rf = p.floor_t + p.insulator_t + p.electrode_t / 2
    rf_boss = (
        Pos(0, r_out - 2.0, z_rf)
        * Rot(-90, 0, 0)
        * Cylinder(radius=p.rf_boss_od / 2, height=p.rf_boss_od + 2.0, align=_CMIN)
    )
    rf_bore = (
        Pos(0, 0, z_rf)
        * Rot(-90, 0, 0)
        * Cylinder(radius=p.rf_bore_d / 2, height=r_out + p.rf_boss_od + 4.0,
                   align=_CMIN)
    )

    vessel = vessel + pump_boss + rf_boss - pump_bore - rf_bore

    # --- door: bolted plate with viewport seat and gas inlet stub ---
    door = _cyl(p.flange_od / 2, p.door_t, total_h)
    for i in range(p.n_bolts):
        a = 2 * pi * i / p.n_bolts
        door -= (
            Pos(p.bolt_circle / 2 * cos(a), p.bolt_circle / 2 * sin(a), total_h - 1)
            * Cylinder(radius=p.bolt_hole_d / 2, height=p.door_t + 2, align=_CMIN)
        )
    # viewport: through aperture + counterbore seat from the top face
    door -= (
        Pos(p.viewport_offset, 0, total_h - 1)
        * Cylinder(radius=p.viewport_aperture_d / 2, height=p.door_t + 2, align=_CMIN)
    )
    door -= (
        Pos(p.viewport_offset, 0, total_h + p.door_t - p.viewport_cbore_depth)
        * Cylinder(radius=p.viewport_cbore_d / 2, height=p.viewport_cbore_depth + 1,
                   align=_CMIN)
    )
    # gas inlet stub on the door top, bore through stub + door into the chamber
    door += (
        Pos(-p.gas_offset, 0, total_h + p.door_t)
        * Cylinder(radius=p.gas_boss_od / 2, height=p.gas_boss_h, align=_CMIN)
    )
    door -= (
        Pos(-p.gas_offset, 0, total_h - 1)
        * Cylinder(radius=p.gas_bore_d / 2, height=p.door_t + p.gas_boss_h + 2,
                   align=_CMIN)
    )

    # glass window: line-to-line seat in the counterbore (seal not modelled)
    window = (
        Pos(p.viewport_offset, 0, total_h + p.door_t - p.viewport_cbore_depth)
        * Cylinder(radius=p.viewport_cbore_d / 2, height=p.viewport_cbore_depth,
                   align=_CMIN)
    )

    # --- electrode stack ---
    z_el_lo = p.floor_t + p.insulator_t  # lower electrode bottom
    z_el_hi = z_el_lo + p.electrode_t  # lower electrode top (wafer surface)
    z_ce_lo = z_el_hi + p.electrode_gap  # upper electrode bottom (plasma gap)
    insulator = _cyl(p.insulator_d / 2, p.insulator_t, p.floor_t)
    electrode_lower = _cyl(p.electrode_d / 2, p.electrode_t, z_el_lo)
    electrode_upper = _cyl(p.counter_electrode_d / 2, p.electrode_t, z_ce_lo)
    post_h = z_ce_lo - z_el_lo

    parts: dict[str, Part] = {
        "vessel": vessel,
        "door": door,
        "window": window,
        "electrode_lower": electrode_lower,
        "electrode_upper": electrode_upper,
        "insulator": insulator,
    }
    for i in range(p.n_posts):
        a = 2 * pi * i / p.n_posts
        parts[f"post_{i}"] = (
            Pos(p.post_bcd / 2 * cos(a), p.post_bcd / 2 * sin(a), z_el_lo)
            * Cylinder(radius=p.post_d / 2, height=post_h, align=_CMIN)
        )
    return parts
