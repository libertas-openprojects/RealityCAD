"""Global design parameters for the OpenFab integrated fab machine.

Sizing basis: Research/findings.md (2026-12-16) — 12.5 mm wafer platform on a
hybrid architecture (vacuum cluster + atmospheric track + shared utilities).
All dimensions in millimetres unless noted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

# --- platform-level parameters (Research/findings.md) ---
WAFER_DIAMETER_MM = 12.5
CLUSTER_BODY_DIAMETER_MM = 2800.0  # aggressive packed design (2.5-3 m dia)
CLUSTER_BODY_HEIGHT_MM = 2000.0
MASS_BUDGET_KG = 3000.0

# --- material: 316L stainless ---
STEEL_E_GPA = 193.0
STEEL_NU = 0.30
STEEL_DENSITY_G_CM3 = 7.98

# --- material: aluminium (electrodes, shields) ---
ALUMINIUM_E_GPA = 70.0
ALUMINIUM_NU = 0.33
ALUMINIUM_DENSITY_G_CM3 = 2.70

# --- material: alumina ceramic (insulators, feedthrough bodies) ---
ALUMINA_E_GPA = 370.0
ALUMINA_NU = 0.22
ALUMINA_DENSITY_G_CM3 = 3.80

# --- material: silicon (wafers; mask-aligner membrane checks) ---
SILICON_E_GPA = 170.0
SILICON_NU = 0.22
SILICON_DENSITY_G_CM3 = 2.33

# --- operating loads ---
ATMOSPHERE_MPA = 0.101325  # external pressure on a pumped chamber
BUCKLING_SAFETY_FACTOR = 3.0
# Design verification procedure (HomeFab/design-verification-procedure.md,
# ratified 2026-12-17): the decision quantity must change by at most this
# fraction between the two finest mesh refinement levels of a gated analysis.
CONVERGENCE_THRESHOLD = 0.01
UV_LED_WAVELENGTH_UM = 0.365  # 365 nm aligner exposure wavelength (CBMA light source)


# --- tier-gating contract (tiered-architecture-scope.md §3/§6, R6; ratified 2026-12-17) ---
# "Retroactive upgrade" is design-time provisioning: the tier a build declares gates which
# chemicals may be active, so a Tier-0 build cannot silently enable silane. This is the
# software half of R6; the physical reservations (R1-R5, R7) live in the layout/CAD phases.
class MachineTier(IntEnum):
    """Build tier. Ordered, so a chemical's minimum tier compares against it.

    TIER0 baseline (passive/metal-gate, zero potentially deadly compounds);
    TIER1 active-device, silane-free (SOD + choline develop, metal-gate V_th);
    TIER2 poly-gate (silane, full control stack) -> real low-V_th MCU. Tier 1 alone is not
    a real MCU; a real MCU is Tier 1 + Tier 2.
    """

    TIER0 = 0
    TIER1 = 1
    TIER2 = 2


# Minimum tier at which each tier-defining chemical is admissible. This is the tier-gating
# subset only, not the full chemical menu (which lives in the Research docs). Conditionality
# (e.g. CF4 is machine-controlled/vented) is a separate concern from the tier floor.
CHEMICAL_MIN_TIER: dict[str, MachineTier] = {
    "cf4": MachineTier.TIER0,  # RIE etch gas; conditional (vented, non-toxic)
    "h3po4": MachineTier.TIER1,  # SOD acid
    "h3bo3": MachineTier.TIER1,  # SOD acid
    "teos": MachineTier.TIER1,  # SOD / oxide precursor
    "choline_hydroxide": MachineTier.TIER1,  # fine-resist developer
    "silane": MachineTier.TIER2,  # pyrophoric; admission = explicit sign-off (audit §8.2)
}


def chemical_min_tier(name: str) -> MachineTier:
    """Minimum tier at which ``name`` is admissible. Fail-closed on unknown chemicals."""
    if name not in CHEMICAL_MIN_TIER:
        raise KeyError(f"unknown chemical {name!r}; not in the tier-gating map")
    return CHEMICAL_MIN_TIER[name]


def is_admissible(tier: MachineTier, name: str) -> bool:
    """True iff ``name`` may be active on a build declaring ``tier``."""
    return chemical_min_tier(name) <= tier


def admissible_chemicals(tier: MachineTier) -> tuple[str, ...]:
    """All tier-gated chemicals admissible on a build declaring ``tier``."""
    return tuple(name for name, floor in CHEMICAL_MIN_TIER.items() if floor <= tier)


@dataclass(frozen=True)
class MachineConfig:
    """Tier-gated build configuration (R6).

    ``enabled`` lists the chemicals active on this build. Construction fails closed if any
    enabled chemical's minimum tier exceeds the declared ``tier`` - so a TIER0 build cannot
    enable silane, and neither can a TIER1 build (silane is TIER2). This makes "tiered" a
    first-class, testable property instead of a convention.
    """

    tier: MachineTier = MachineTier.TIER0
    enabled: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in self.enabled:
            floor = chemical_min_tier(name)
            if floor > self.tier:
                raise ValueError(
                    f"chemical {name!r} requires at least {floor.name}; "
                    f"cannot be enabled on a {self.tier.name} build"
                )


@dataclass(frozen=True)
class LoadLockParams:
    """Load-lock module: atmosphere<->vacuum interface for 12.5 mm wafers.

    Closed-bottom cup chamber; wafer enters/exits through the top gate port;
    bottom flange mounts to the cluster port with a central pump bore.
    """

    wafer_diameter: float = WAFER_DIAMETER_MM
    chamber_id: float = 120.0  # interior diameter
    wall_t: float = 8.0  # shell wall thickness
    chamber_h: float = 140.0  # interior height (above floor)
    floor_t: float = 10.0  # bottom floor thickness
    flange_od: float = 190.0
    flange_t: float = 14.0
    bolt_circle: float = 160.0
    n_bolts: int = 8
    bolt_hole_d: float = 9.0  # M8 clearance
    gate_bore_d: float = 30.0  # top port (wafer 12.5 mm + handling clearance)
    pump_boss_od: float = 40.0
    pump_bore_d: float = 25.0  # KF-25 style side port
    pedestal_od: float = 40.0  # wafer support ring
    pedestal_id: float = 20.0
    pedestal_h: float = 20.0


@dataclass(frozen=True)
class RIEParams:
    """RIE (plasma etch) module: parallel-plate CCP for 12.5 mm wafers.

    Geometry basis: planarRIE-4B (SUS304 vessel, KF-25 pump port, 1/4" gas
    feed, bolted door) scaled from 100 mm to the 12.5 mm wafer class; vessel
    in stainless because aluminium is incompatible with fluorine plasmas
    (Samco RIE-10NR note). Lower aluminium electrode on an alumina insulator
    (powered, cathode-coupled via a side RF feedthrough); grounded upper
    electrode on alumina posts; bolted door carries a glass viewport and the
    gas inlet stub. Operating point ~13.56 MHz, tens-to-hundreds of mTorr,
    so the structural case is still 1 atm external pressure.
    """

    wafer_diameter: float = WAFER_DIAMETER_MM
    chamber_id: float = 100.0
    wall_t: float = 6.0
    chamber_h: float = 100.0  # interior height (above floor)
    floor_t: float = 10.0
    flange_od: float = 150.0  # vessel top flange and door OD
    flange_t: float = 10.0  # vessel top flange thickness
    door_t: float = 12.0
    bottom_flange_t: float = 10.0  # plain mounting flange (no bolt pattern in v1)
    bolt_circle: float = 130.0
    n_bolts: int = 8
    bolt_hole_d: float = 5.5  # M5 clearance
    # electrode stack (parallel plate: powered lower / grounded upper)
    electrode_d: float = 60.0
    electrode_t: float = 8.0
    counter_electrode_d: float = 80.0
    electrode_gap: float = 25.0  # plasma gap between electrode faces
    insulator_d: float = 80.0
    insulator_t: float = 6.0
    post_bcd: float = 70.0
    post_d: float = 8.0
    n_posts: int = 3
    # ports
    rf_boss_od: float = 16.0  # 13.56 MHz feedthrough boss, +Y wall at electrode height
    rf_bore_d: float = 6.0
    pump_boss_od: float = 32.0  # KF-25 style, -Y wall, low side
    pump_bore_d: float = 22.0
    pump_z_offset: float = 26.0  # port centre above floor top
    gas_boss_od: float = 10.0  # 1/4" inlet stub on door top, -X side
    gas_bore_d: float = 6.35
    gas_boss_h: float = 12.0
    gas_offset: float = 30.0  # stub centre radius from chamber axis
    # viewport (glass window seated in the door, +X side)
    viewport_aperture_d: float = 25.0
    viewport_cbore_d: float = 38.0
    viewport_cbore_depth: float = 4.0
    viewport_offset: float = 35.0  # window centre radius from chamber axis


@dataclass(frozen=True)
class MaskAlignerParams:
    """Mask aligner module: 365 nm proximity exposure for 12.5 mm wafers.

    Geometry basis: the CBMA open-architecture aligner (Pham et al. 2018,
    Biomicrofluidics 12:044119, doi:10.1063/1.5035282) scaled from 4-inch
    wafers to the 12.5 mm class: a collimated 365 nm LED array (collecting
    lens + Fresnel plate), a vacuum wafer chuck on a rotary stage, a mask
    holder on a Z stage, and two alignment microscope tubes. Atmospheric-
    track module; does not join the vacuum cluster. Proximity diffraction
    floor R ~ sqrt(lambda * gap): a 15 um gap gives ~2.3 um resolution;
    gap 0 = soft contact (<1 um, MJB4 class). Chuck vacuum holding force is
    only ~12 N at this wafer size, so no FEM buckling case applies; the
    chuck is checked analytically (holding force + plate deflection << gap).
    """

    wafer_diameter: float = WAFER_DIAMETER_MM
    wafer_t: float = 0.5
    # baseplate (track-mount) and rear column
    base_x: float = 150.0
    base_y: float = 200.0
    base_t: float = 15.0
    mount_hole_d: float = 6.6  # M6 clearance, track attachment
    mount_inset: float = 12.0  # hole centre inset from base edge
    column_w: float = 40.0  # square column at the rear (+Y) edge
    column_h: float = 280.0
    column_y: float = 70.0  # column centre from the exposure axis
    # chuck stack: rotary-stage envelope -> bearing stub -> vacuum chuck
    chuck_stage_d: float = 45.0
    chuck_stage_h: float = 25.0
    chuck_d: float = 32.0
    chuck_t: float = 12.0
    bearing_stub_d: float = 16.0
    bearing_stub_h: float = 8.0
    chuck_vac_hole_d: float = 3.0  # through stub + chuck, feeds the troughs
    n_troughs: int = 3  # concentric vacuum troughs in the chuck top face
    trough_r0: float = 2.5  # innermost trough radius
    trough_pitch: float = 1.5
    trough_w: float = 0.5  # CBMA uses 0.8 wide x 1.0 deep at 4-inch scale
    trough_depth: float = 0.5
    # mask stage: Z-stage block -> holder -> recess-free vacuum-held mask
    zstage_x: float = 50.0
    zstage_y: float = 30.0
    zstage_h: float = 40.0
    holder_size: float = 45.0
    holder_t: float = 8.0
    mask_size: float = 25.4  # 1-inch square chrome-on-glass mask
    mask_t: float = 1.0
    aperture: float = 13.0  # square UV aperture (> wafer diameter)
    gap: float = 0.015  # proximity gap mm; 0 = soft contact
    # lamp head: cantilevered from the column top, 2x2 LED array
    lamp_w: float = 90.0
    lamp_h: float = 45.0
    led_pitch: float = 25.0
    led_n_per_side: int = 2
    led_pocket_d: float = 12.5
    led_pocket_depth: float = 6.0
    lens_d: float = 12.0
    lens_h: float = 10.0  # collimating-lens boss under each pocket
    fresnel_size: float = 90.0
    fresnel_t: float = 3.0
    # alignment microscopes (posts flanking the chuck at +/-X)
    scope_x: float = 45.0
    scope_post_d: float = 10.0
    scope_post_h: float = 120.0
    scope_tube_d: float = 16.0
    scope_tube_h: float = 80.0
    scope_eye_d: float = 22.0
    scope_eye_h: float = 8.0


@dataclass(frozen=True)
class AssemblyParams:
    """Whole-machine assembly: shared bed, module positions, transfer contract.

    Layout basis: linear row load-lock -> RIE -> mask aligner on one bed
    (drawing OL-000-001); the transfer robot is designed later against this
    contract. Bed origin at the bed centre, bed top face at z = 0; module
    positions are bed-coord offsets of each module's local origin. Bed-coord
    z-planes of the wafer-transfer contract are derived in
    ``assembly.transfer_planes`` from the module parameters, so a change to
    any module's internal stack is re-checked there instead of at the robot
    phase. The RIE bottom flange is plain in v1 (no bolt pattern exists in
    RIEParams), so it seats face-to-face on the bed; bolting it down is a
    noted v1 limitation rather than an invented pattern.
    """

    loadlock: LoadLockParams = field(default_factory=LoadLockParams)
    rie: RIEParams = field(default_factory=RIEParams)
    aligner: MaskAlignerParams = field(default_factory=MaskAlignerParams)
    # bed (aluminium 6061), top face at z = 0
    bed_x: float = 600.0
    bed_y: float = 300.0
    bed_t: float = 20.0
    # module axis positions on the bed (bed coords, mm)
    loadlock_x: float = -190.0
    loadlock_y: float = 0.0
    rie_x: float = 0.0
    rie_y: float = 0.0
    aligner_x: float = 190.0
    aligner_y: float = 0.0
    module_clearance: float = 20.0  # min gap between module footprints
    # placeholder atmospheric track rail (future robot path; no carriage yet)
    rail_w: float = 20.0
    rail_h: float = 20.0
    rail_y: float = -135.0  # rail centreline
    # access-clearance envelopes checked by the assembly tests
    access_h: float = 150.0  # vertical column above top ports
    transfer_clearance: float = 10.0  # handling clearance above wafer plane
