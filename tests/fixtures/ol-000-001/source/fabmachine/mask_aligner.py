"""Parametric mask aligner module (build123d, algebra mode).

Third module of the hybrid platform: a 365 nm proximity mask aligner for
12.5 mm wafers, scaled from the CBMA open-architecture design (Pham et al.
2018, Biomicrofluidics 12:044119, doi:10.1063/1.5035282) from 4-inch wafers
to the 12.5 mm class. Dimensions in mm. Atmospheric-track module; does not
join the vacuum cluster.

Layout (z up, exposure axis at the origin, base underside at z = 0):

- base: track-mount baseplate with four M6 clearance holes.
- column: square rear column (+Y) carrying the lamp head and the mask
  Z-stage; the Z-stage rear face seats line-to-line on the column face.
- chuck stack: rotary-stage envelope on the base, a separate bearing stub
  (rotary bearing adapter), and the vacuum chuck on top. The chuck top face
  carries ``n_troughs`` concentric vacuum troughs fed by a central hole
  (through stub + chuck) and four radial cross-channels. The wafer sits on
  the chuck top face.
- mask stack: chrome-on-glass mask suspended ``gap`` above the wafer
  (proximity gap; gap = 0 is soft contact), held by the mask holder plate
  with a square UV aperture, which is carried by the Z-stage block.
- lamp head: cantilevered from the column top, 2x2 UV LED array (pockets in
  the underside, collimating-lens bosses below), with the Fresnel plate
  beneath. Proximity diffraction floor R ~ sqrt(lambda * gap).
- microscopes: two alignment tubes on posts flanking the chuck at +/-X.

All stack levels are derived from MaskAlignerParams; parts stack in face
contact with zero volume overlap (RIE convention). Returns named solids so
the test suite can check validity, interference, envelope, mass, and the
exposure gap independently. Chuck vacuum holding force at this wafer size
is only ~12 N, so the chuck is checked analytically, not by FEM buckling.
"""

from __future__ import annotations

from build123d import Align, Box, Cylinder, Part, Pos, Rot

from .params import MaskAlignerParams

_CMIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _cyl(radius: float, height: float, z: float = 0.0) -> Part:
    """Z-aligned cylinder whose bottom face sits on plane z."""
    return Pos(0, 0, z) * Cylinder(radius=radius, height=height, align=_CMIN)


def make_mask_aligner(p: MaskAlignerParams) -> dict[str, Part]:
    # --- z-level stack (all derived, nothing hardcoded) ---
    z_base_top = p.base_t                       # 15
    z_stage_top = z_base_top + p.chuck_stage_h  # 40  (rotary stage envelope)
    z_stub_top = z_stage_top + p.bearing_stub_h  # 48 (bearing stub top)
    z_chuck_top = z_stub_top + p.chuck_t        # 60  (wafer seating plane)
    z_wafer_top = z_chuck_top + p.wafer_t       # 60.5
    z_mask_bot = z_wafer_top + p.gap            # 60.515 (proximity gap)
    z_mask_top = z_mask_bot + p.mask_t          # 61.515
    z_holder_top = z_mask_top + p.holder_t      # 69.515
    z_lamp_bot = z_base_top + p.column_h - p.lamp_h  # 250 (lamp head underside)
    z_boss_bot = z_lamp_bot - p.lens_h          # 240 (lens boss underside)
    z_fresnel_bot = z_boss_bot - p.fresnel_t    # 237 (throw reference plane)

    # --- base: track-mount plate with four M6 clearance holes ---
    base = Pos(0, 0, 0) * Box(
        p.base_x, p.base_y, p.base_t, align=_CMIN
    )
    hx = p.base_x / 2 - p.mount_inset
    hy = p.base_y / 2 - p.mount_inset
    for sx in (-1, 1):
        for sy in (-1, 1):
            base -= (
                Pos(sx * hx, sy * hy, -1)
                * Cylinder(radius=p.mount_hole_d / 2, height=p.base_t + 2,
                           align=_CMIN)
            )

    # --- rear column (+Y), carries lamp head and mask Z-stage ---
    column = Pos(0, p.column_y, z_base_top) * Box(
        p.column_w, p.column_w, p.column_h, align=_CMIN
    )

    # --- chuck stack: rotary stage envelope, bearing stub, vacuum chuck ---
    chuck_stage = _cyl(p.chuck_stage_d / 2, p.chuck_stage_h, z_base_top)
    bearing_stub = _cyl(p.bearing_stub_d / 2, p.bearing_stub_h, z_stage_top)
    # central vacuum hole through the bearing stub (feeds the chuck troughs)
    bearing_stub -= _cyl(
        p.chuck_vac_hole_d / 2, p.bearing_stub_h + 2, z_stage_top - 1
    )

    chuck = _cyl(p.chuck_d / 2, p.chuck_t, z_stub_top)
    # central vacuum hole through the chuck
    chuck -= _cyl(p.chuck_vac_hole_d / 2, p.chuck_t + 2, z_stub_top - 1)
    # concentric vacuum troughs in the top face
    for k in range(p.n_troughs):
        r = p.trough_r0 + k * p.trough_pitch
        ring = _cyl(
            r + p.trough_w / 2, p.trough_depth + 1, z_chuck_top - p.trough_depth
        ) - _cyl(
            r - p.trough_w / 2, p.trough_depth + 1, z_chuck_top - p.trough_depth
        )
        chuck -= ring
    # four radial cross-channels connecting the centre hole to the troughs
    ch_len = p.trough_r0 + (p.n_troughs - 1) * p.trough_pitch + p.trough_w
    for i in range(4):
        chuck -= (
            Rot(0, 0, 90.0 * i)
            * Pos(0, 0, z_chuck_top - p.trough_depth)
            * Box(ch_len, p.trough_w, p.trough_depth + 1,
                  align=(Align.MIN, Align.CENTER, Align.MIN))
        )

    # --- wafer, mask, holder, Z-stage ---
    wafer = _cyl(p.wafer_diameter / 2, p.wafer_t, z_chuck_top)
    mask = Pos(0, 0, z_mask_bot) * Box(
        p.mask_size, p.mask_size, p.mask_t, align=_CMIN
    )
    holder = Pos(0, 0, z_mask_top) * Box(
        p.holder_size, p.holder_size, p.holder_t, align=_CMIN
    )
    holder -= Pos(0, 0, z_mask_top - 1) * Box(
        p.aperture, p.aperture, p.holder_t + 2, align=_CMIN
    )
    # Z-stage block seats line-to-line on the column face and carries the holder
    z_stage = Pos(0, p.column_y - p.column_w / 2 - p.zstage_y / 2, z_holder_top) * Box(
        p.zstage_x, p.zstage_y, p.zstage_h, align=_CMIN
    )

    # --- lamp head: housing + arm to the column, LED pockets, lens bosses ---
    lamp_head = Pos(0, 0, z_lamp_bot) * Box(
        p.lamp_w, p.lamp_w, p.lamp_h, align=_CMIN
    )
    # cantilever arm bridging the lamp head rear face to the column front face
    arm_depth = p.column_y - p.column_w / 2 - p.lamp_w / 2
    lamp_head += Pos(0, p.lamp_w / 2, z_lamp_bot) * Box(
        p.column_w, arm_depth, p.lamp_h,
        align=(Align.CENTER, Align.MIN, Align.MIN),
    )
    # 2x2 LED array: pockets cut up into the underside, lens bosses below
    off = (p.led_n_per_side - 1) / 2 * p.led_pitch
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * off, sy * off
            lamp_head -= (
                Pos(x, y, z_lamp_bot - 1)
                * Cylinder(radius=p.led_pocket_d / 2,
                           height=p.led_pocket_depth + 1, align=_CMIN)
            )
            lamp_head += Pos(x, y, z_boss_bot) * Cylinder(
                radius=p.lens_d / 2, height=p.lens_h, align=_CMIN
            )

    fresnel = Pos(0, 0, z_fresnel_bot) * Box(
        p.fresnel_size, p.fresnel_size, p.fresnel_t, align=_CMIN
    )

    # --- alignment microscopes: posts flanking the chuck at +/-X ---
    parts: dict[str, Part] = {
        "base": base,
        "column": column,
        "chuck_stage": chuck_stage,
        "bearing_stub": bearing_stub,
        "chuck": chuck,
        "wafer": wafer,
        "mask": mask,
        "mask_holder": holder,
        "z_stage": z_stage,
        "lamp_head": lamp_head,
        "fresnel": fresnel,
    }
    for i, sx in enumerate((-1, 1)):
        x = sx * p.scope_x
        scope = _cyl(p.scope_post_d / 2, p.scope_post_h, z_base_top)
        scope += _cyl(p.scope_tube_d / 2, p.scope_tube_h,
                      z_base_top + p.scope_post_h)
        scope += _cyl(p.scope_eye_d / 2, p.scope_eye_h,
                      z_base_top + p.scope_post_h + p.scope_tube_h)
        parts[f"microscope_{i}"] = Pos(x, 0, 0) * scope

    return parts
