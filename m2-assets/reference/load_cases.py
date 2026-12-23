"""Load cases for the parametric modules: which boundary faces carry what.

A load case is a pure function of the module's parameters, so every FEM
check re-derives its boundary conditions from the same source of truth as
the geometry. Keeping it in fabmachine (not in the test) means the deck a
reviewer reads matches the deck the solver ran, and future modules get the
same treatment.

Currently: the load-lock chamber's vacuum case (chamber pumped, gate and
pump ports closed; 1 atm acts on every atmosphere-exposed face) and the RIE
chamber's vacuum case on the fused pressure boundary (vessel + door +
window; gas and pump lines closed).
"""
from __future__ import annotations

import numpy as np

from fabmachine.params import LoadLockParams, RIEParams

# Face-class tags (returned by classify_load_lock_face).
MOUNT = "mount"                        # bolted interface: fully fixed, not loaded
ATMOSPHERE = "atmosphere"              # atmosphere-exposed: carries external pressure
BORE = "bore"                          # chamber inner wall (vacuum side)
FLOOR_TOP = "floor_top"                # chamber floor, cavity side
GATE_BORE = "gate_bore"                # gate port bore wall
PUMP_BORE = "pump_bore"                # pump port bore wall
FLOOR_PASSAGE = "floor_passage"        # pump passage through floor + bottom flange
FLANGE_UNDER_CAVITY = "flange_under_cavity"  # top flange underside over the cavity

# RIE chamber tags (returned by classify_rie_face; MOUNT/ATMOSPHERE/BORE/
# FLOOR_TOP/PUMP_BORE above are shared).
CEILING = "ceiling"        # door underside over the cavity (vacuum side)
RF_BORE = "rf_bore"        # RF feedthrough bore wall
GAS_BORE = "gas_bore"      # gas inlet bore wall (door + boss)
VIEWPORT = "viewport"      # viewport aperture wall + window seat (vacuum side)

# Centroid tolerance for the face predicates, mm. Validated against the CL=8
# mesh: every feature pair these separate is >= ~2 mm apart at the current
# parameters. A parameter change that compresses them should fail the census
# assertions in test_chamber_buckling, not slip through.
_FACE_TOL = 0.75


def classify_load_lock_face(p: LoadLockParams, centroid, normal) -> str:
    """Tag one boundary face of the load-lock chamber for the vacuum load case.

    Chamber pumped to vacuum with the gate and pump ports closed: MOUNT
    faces are the bolted interface (fully constrained, unloaded),
    ATMOSPHERE faces carry the external pressure, and the remaining tags
    face the vacuum and carry nothing. ``centroid`` and ``normal`` are a
    boundary face's centroid and outward normal (see fem.py's
    boundary_face_geometry). Predicates act on centroids with _FACE_TOL.
    """
    x, y, z = (float(v) for v in centroid)
    ny = float(normal[1])
    nz = float(normal[2])
    r = float(np.hypot(x, y))
    r_in = p.chamber_id / 2.0
    total_h = p.floor_t + p.chamber_h
    z_mid = p.floor_t + p.chamber_h / 2.0

    if abs(z + p.flange_t) < _FACE_TOL and nz < -0.9:
        return MOUNT
    if abs(r - r_in) < _FACE_TOL:
        return BORE
    if abs(z - p.floor_t) < _FACE_TOL and nz > 0.9:
        return FLOOR_TOP
    if abs(r - p.gate_bore_d / 2.0) < _FACE_TOL and z > total_h - 0.5:
        return GATE_BORE
    if abs(float(np.hypot(x, z - z_mid)) - p.pump_bore_d / 2.0) < _FACE_TOL and abs(ny) < 0.3:
        return PUMP_BORE
    if abs(r - p.pump_bore_d / 2.0) < _FACE_TOL and z < p.floor_t + 1.0:
        return FLOOR_PASSAGE
    if abs(z - total_h) < _FACE_TOL and nz < -0.9 and r < r_in + 1.0:
        return FLANGE_UNDER_CAVITY
    return ATMOSPHERE


def load_lock_mount_nodes(p: LoadLockParams, coords) -> list[int]:
    """1-based labels of the nodes on the bolted flange underside (z = -flange_t).

    These are fully constrained in the vacuum load case. Matches the
    probe-validated CL=8 run (4639 fixed nodes at the default parameters).
    """
    return [i + 1 for i, row in enumerate(coords)
            if abs(float(row[2]) + p.flange_t) < 0.5]


def classify_rie_face(p: RIEParams, centroid, normal) -> str:
    """Tag one boundary face of the fused RIE pressure boundary for the vacuum
    load case.

    The fused solid is vessel + door + window: the bolted door counts as
    rigidly closed and the glass window as a sealed cap. Chamber pumped to
    vacuum with the gas and pump lines closed: MOUNT faces are the bolted
    interface (fixed, unloaded), ATMOSPHERE faces carry the external
    pressure, and the remaining tags face the vacuum or an open port and
    carry nothing. Same convention as the load-lock case (bolt-hole walls
    fall through to ATMOSPHERE, which is conservative). Predicates act on
    face centroids with _FACE_TOL; the port bores are identified by their
    axis (pump/RF: Y-directed at z_pump/z_rf; gas/viewport: Z-directed).
    """
    x, y, z = (float(v) for v in centroid)
    ny = float(normal[1])
    nz = float(normal[2])
    r = float(np.hypot(x, y))
    r_in = p.chamber_id / 2.0
    total_h = p.floor_t + p.chamber_h
    seat_z = total_h + p.door_t - p.viewport_cbore_depth
    z_pump = p.floor_t + p.pump_z_offset
    z_rf = p.floor_t + p.insulator_t + p.electrode_t / 2.0

    if abs(z + p.bottom_flange_t) < _FACE_TOL and nz < -0.9:
        return MOUNT
    if abs(r - r_in) < _FACE_TOL:
        return BORE
    if abs(z - p.floor_t) < _FACE_TOL and nz > 0.9:
        return FLOOR_TOP
    if abs(z - total_h) < _FACE_TOL and nz < -0.9 and r < r_in + 1.0:
        return CEILING
    if abs(float(np.hypot(x, z - z_pump)) - p.pump_bore_d / 2.0) < _FACE_TOL and abs(ny) < 0.3:
        return PUMP_BORE
    if abs(float(np.hypot(x, z - z_rf)) - p.rf_bore_d / 2.0) < _FACE_TOL and abs(ny) < 0.3:
        return RF_BORE
    if abs(float(np.hypot(x + p.gas_offset, y)) - p.gas_bore_d / 2.0) < _FACE_TOL:
        return GAS_BORE
    if abs(z - seat_z) < _FACE_TOL and nz < -0.9:
        return VIEWPORT
    if (abs(float(np.hypot(x - p.viewport_offset, y)) - p.viewport_aperture_d / 2.0)
            < _FACE_TOL and z < seat_z + _FACE_TOL):
        return VIEWPORT
    return ATMOSPHERE


def rie_mount_nodes(p: RIEParams, coords) -> list[int]:
    """1-based labels of the nodes on the bottom mounting flange underside
    (z = -bottom_flange_t), fully constrained in the vacuum load case."""
    return [i + 1 for i, row in enumerate(coords)
            if abs(float(row[2]) + p.bottom_flange_t) < 0.5]
