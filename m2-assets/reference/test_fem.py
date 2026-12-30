"""FEM validation: pipeline regression, convergence gate, chamber buckling check.

The ccx tests need the locally built CalculiX (tools/ccx/ccx) and skip when it
is absent. The Euler test guards the gmsh -> C3D10 deck -> ccx -> parse
chain against silent convention changes (gmsh upgrades reorder midside
nodes; a ccx change in *BUCKLE semantics would show up here first). The
convergence test is gate item 2 of HomeFab/design-verification-procedure.md:
λ₁ of the chamber check at three mesh levels, two finest within 1%. The
chamber test is the design check: vacuum external-pressure buckling of the
load-lock chamber, with the load case re-derived from LoadLockParams on
every run.

Reference pressure for the chamber case is 1 atm, so each eigenvalue is the
buckling multiplier on atmospheric pressure; mode 1 must clear
BUCKLING_SAFETY_FACTOR.
"""

from __future__ import annotations

import math
import os
from collections import Counter
from pathlib import Path

import pytest
from build123d import Align, Box

from fabmachine.fem import buckling_check, relative_refinement_change
from fabmachine.load_cases import (
    ATMOSPHERE,
    BORE,
    FLANGE_UNDER_CAVITY,
    FLOOR_PASSAGE,
    FLOOR_TOP,
    GATE_BORE,
    MOUNT,
    PUMP_BORE,
    classify_load_lock_face,
    load_lock_mount_nodes,
)
from fabmachine.load_lock import make_load_lock
from fabmachine.params import (
    ATMOSPHERE_MPA,
    BUCKLING_SAFETY_FACTOR,
    CONVERGENCE_THRESHOLD,
    STEEL_E_GPA,
    STEEL_NU,
    LoadLockParams,
)

REPO = Path(__file__).resolve().parents[2]
CCX = REPO / "tools" / "ccx" / "ccx"

requires_ccx = pytest.mark.skipif(
    not (CCX.exists() and os.access(CCX, os.X_OK)),
    reason=f"CalculiX build missing: {CCX}",
)


@pytest.fixture(scope="module")
def params() -> LoadLockParams:
    return LoadLockParams()


@pytest.fixture(scope="module")
def parts(params):
    return make_load_lock(params)


# --- pipeline regression: closed-form Euler cantilever -------------------------


@requires_ccx
@pytest.mark.fem
def test_fem_pipeline_matches_euler_cantilever(tmp_path):
    """The mesh->deck->ccx->parse chain must reproduce Pcr = pi^2 E I/(2H)^2.

    A 20x20x200 mm column under a 1 MPa reference tip pressure. FEM mode 1
    sits ~0.3% below Euler (shear and 3D effects); a deviation above 2%
    means a convention broke (midside ordering, load direction, deck
    keywords), not physics.
    """
    w, h = 20.0, 200.0
    e, nu = 210000.0, 0.3
    p_ref = 1.0  # MPa

    column = Box(w, w, h, align=(Align.CENTER, Align.CENTER, Align.MIN))

    result = buckling_check(
        column,
        char_length=6.0,
        e_mpa=e,
        nu=nu,
        workdir=tmp_path,
        ccx=CCX,
        select_loaded=lambda key, e_i, s, cen, nrm: cen[2] > h - 1e-6 and nrm[2] > 0.9,
        select_fixed=lambda coords: [
            i + 1 for i, row in enumerate(coords) if abs(float(row[2])) < 1e-9
        ],
        pressure_mpa=p_ref,
        nev=3,
        job="colmod",
        heading="pipeline regression: cantilever column",
    )

    i_sec = w**4 / 12.0
    p_cr = math.pi**2 * e * i_sec / (2.0 * h) ** 2
    lambda_euler = p_cr / (p_ref * w * w)

    assert result.factors, "no buckling factors parsed"
    assert result.factors[0] == pytest.approx(lambda_euler, rel=0.02), (
        f"FEM lambda1={result.factors[0]:.2f} vs Euler {lambda_euler:.2f}"
    )


# --- design verification gate item 2: mesh convergence -------------------------


def test_relative_refinement_change_logic():
    """The gate comparison itself: change is taken between the two finest levels."""
    # coarse -> fine order; only the last two entries matter
    assert relative_refinement_change([100.0, 90.0, 89.55]) == pytest.approx(
        0.45 / 89.55
    )
    assert relative_refinement_change([50.0, 50.0]) == 0.0
    with pytest.raises(ValueError, match="at least two"):
        relative_refinement_change([100.0])
    with pytest.raises(ValueError, match="zero"):
        relative_refinement_change([1.0, 0.0])


@requires_ccx
@pytest.mark.fem
@pytest.mark.slow
def test_chamber_buckling_mesh_convergence(parts, params, tmp_path):
    """Mesh-convergence regression for the committed chamber buckling check.

    Implements gate item 2 of HomeFab/design-verification-procedure.md:
    λ₁ at three refinement levels (character length 12, 8, 6 mm); the change
    between the two finest levels must be <= CONVERGENCE_THRESHOLD (1%,
    ratified 2026-12-17). Node counts must strictly increase, so a meshing
    regression cannot masquerade as convergence. The refinement history
    printed on failure is the evidence to paste into the V&V note
    (Research/vv-notes/) when this design is nominated FINAL.

    Measured history (2026-12-17 study): λ₁ = 4811.5 / 4691.9 / 4665.4 atm
    -> 0.57% between CL=8 and CL=6, inside the 1% gate.
    """
    chamber = parts["chamber"]
    history: list[tuple[float, int, float]] = []  # (CL mm, nodes, λ₁)

    for cl in (12.0, 8.0, 6.0):
        result = buckling_check(
            chamber,
            char_length=cl,
            e_mpa=STEEL_E_GPA * 1000.0,
            nu=STEEL_NU,
            workdir=tmp_path,
            ccx=CCX,
            select_loaded=lambda key, e_i, s, cen, nrm: (
                classify_load_lock_face(params, cen, nrm) == ATMOSPHERE
            ),
            select_fixed=lambda coords: load_lock_mount_nodes(params, coords),
            pressure_mpa=ATMOSPHERE_MPA,
            job=f"conv_cl{int(cl)}",
            heading=f"convergence scan CL={cl:g}",
        )
        assert result.factors, f"no buckling factors at CL={cl:g}"
        history.append((cl, result.n_nodes, result.factors[0]))

    table = "\n".join(
        f"  CL={cl:5.1f} mm  nodes={nodes:7d}  lambda1={lam:10.3f} atm"
        for cl, nodes, lam in history
    )

    nodes = [n for _, n, _ in history]
    assert len(set(nodes)) == len(nodes), (
        f"mesh did not refine at every level:\n{table}"
    )

    change = relative_refinement_change([lam for _, _, lam in history])
    assert change <= CONVERGENCE_THRESHOLD, (
        f"λ₁ changed {change * 100:.2f}% between the two finest mesh levels "
        f"> {CONVERGENCE_THRESHOLD * 100:.0f}% gate:\n{table}"
    )


# --- flagship design check: chamber vacuum buckling ----------------------------


@requires_ccx
@pytest.mark.fem
@pytest.mark.slow
def test_chamber_vacuum_buckling(parts, params, tmp_path):
    """External-pressure buckling of the pumped chamber (the committed FEM check).

    Load case: chamber at vacuum, gate and pump ports closed; 1 atm acts on
    every atmosphere-exposed face, vacuum-facing faces carry none, and the
    bolted bottom flange is fully fixed. Eigenvalues are multipliers on
    1 atm, so mode 1 must clear BUCKLING_SAFETY_FACTOR. Character length
    8 mm is the validated production setting (~48k nodes, ~0.7 GB peak RSS;
    finer meshes risk the host's limited free RAM, coarser CL=10 currently
    trips a ccx solver error).
    """
    chamber = parts["chamber"]
    census: Counter = Counter()

    def select_loaded(key, e_i, s_label, centroid, normal):
        tag = classify_load_lock_face(params, centroid, normal)
        census[tag] += 1
        return tag == ATMOSPHERE

    result = buckling_check(
        chamber,
        char_length=8.0,
        e_mpa=STEEL_E_GPA * 1000.0,
        nu=STEEL_NU,
        workdir=tmp_path,
        ccx=CCX,
        select_loaded=select_loaded,
        select_fixed=lambda coords: load_lock_mount_nodes(params, coords),
        pressure_mpa=ATMOSPHERE_MPA,
        job="chamber",
        heading="load-lock chamber, vacuum external pressure",
    )

    # Load-case integrity: every structural face class is represented. A
    # rotting selector or geometry change would empty one of these and
    # silently trivialise the check.
    for tag in (
        MOUNT,
        ATMOSPHERE,
        BORE,
        FLOOR_TOP,
        GATE_BORE,
        PUMP_BORE,
        FLOOR_PASSAGE,
        FLANGE_UNDER_CAVITY,
    ):
        assert census[tag] > 0, f"load case lost all {tag} faces"
    assert census[ATMOSPHERE] > 100, "outer shell missing from the loaded set"

    # Physics: factors ascending and positive; mode 1 clears the safety factor.
    assert result.factors, "no buckling factors parsed"
    assert result.factors == sorted(result.factors)
    assert all(f > 0 for f in result.factors)
    assert result.factors[0] >= BUCKLING_SAFETY_FACTOR, (
        f"chamber buckles at {result.factors[0]:.1f} atm "
        f"< required {BUCKLING_SAFETY_FACTOR:.1f} atm"
    )
    assert result.n_nodes > 1000
