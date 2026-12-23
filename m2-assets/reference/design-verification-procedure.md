# Design Verification Procedure — OpenFab HomeFab

**Status:** ratified by user 2026-12-17
**Scope:** all parametric CAD/FEM models under `HomeFab/tooling/fabmachine/`
**Evidence base:** `Research/simulation-validation-sources.md`; memory `openfab-fem-accuracy`

---

## 1. Purpose

The FEM suite has demonstrated numerical accuracy (cantilever analytic check: −0.289%
at production mesh; chamber buckling: mesh-converged). Accuracy does **not** transfer
automatically to new geometries or new analyses. This procedure converts "we verify
carefully" from intent into a binding rule:

> **No design variant may be declared FINAL unless it has been tested through the
> verification gate (§3) as a finalized candidate, and a V&V note (§4) is attached.**

## 2. Definitions

| Term | Meaning | Accuracy claim |
|------|---------|----------------|
| **Exploratory iteration** | A design variant evaluated for fit/function only. | None. Results are indicative only. |
| **Finalized candidate** | A variant that has passed geometry checks and is nominated for declaration as FINAL. | Pending gate. |
| **FINAL** | A candidate that has passed the gate (§3) and has a V&V note (§4). | Verified for the declared decision. |

Iterating freely is encouraged and exempt from the gate. The gate applies only at the
moment a variant is nominated as a finalized candidate.

## 3. The gate — what "tested" means

A finalized candidate must pass **all** of the following before it may be declared FINAL:

1. **Geometry validity** — watertight, manifold, no self-intersections.
   *(Existing: pytest + trimesh + manifold3d.)*
2. **Convergence** — the decision-relevant FEM quantity (e.g. λ₁, max stress,
   displacement) is computed at ≥ 3 mesh refinement levels. The change between the two
   finest levels must be ≤ **1%**, or the trend must be consistent with the expected
   convergence order. The refinement history is recorded in the V&V note.
3. **Solver regression** — the analytic cantilever eigenvalue check passes within the
   existing 2% test gate. *(Existing: `test_fem.py`.)*
4. **Margin report** — the decision quantity is reported against its load with the
   safety factor. A margin below the project floor triggers a mandatory re-check at a
   finer mesh before FINAL.

Gate items 1–4 are all automated as of 2026-12-17; see §6 for the mechanism.

## 4. V&V note (one page per FINAL)

Attached to every FINAL declaration. Contents:

- Assumptions made (geometry idealizations, material, boundary conditions, load path).
- Mesh parameters and refinement history (levels, node counts, quantity per level).
- Result and margin vs. load, with safety factor.
- Criticality level of the decision (per NASA-STD-7009-style scaling).
- Author and date.

## 5. Workflow

```
iterate freely  →  nominate finalized candidate  →  run gate (§3)
                                              ├─ PASS → declare FINAL + attach V&V note (§4)
                                              └─ FAIL → back to iteration
```

## 6. Enforcement

- **Policy:** this document. A FINAL declaration without a passing gate and a V&V note
  is invalid.
- **Mechanism (automated 2026-12-17):**
  - Gate item 2 (convergence): `tests/test_fem.py::test_chamber_buckling_mesh_convergence`
    runs the committed chamber analysis at CL = 12/8/6 mm and fails when the change
    between the two finest λ₁ values exceeds `CONVERGENCE_THRESHOLD` (params.py).
    The comparison logic is `fabmachine.fem.relative_refinement_change`, unit-tested
    without ccx. Reuse this pattern for every future gated analysis: accumulate
    (character length, nodes, quantity) coarse→fine and assert the threshold.
  - Gate item 4 (margin): asserted by `test_chamber_vacuum_buckling` (λ₁ ≥
    `BUCKLING_SAFETY_FACTOR` = 3.0, the ratified margin floor). A design whose margin
    sits below the floor must be re-run at a finer mesh before FINAL; no committed
    design is currently near the floor (chamber λ₁ ≈ 4,665 atm vs 3.0 required).
  - Gate items 1 and 3: existing pytest checks (geometry validity, Euler solver
    regression).
- Measured chamber history (2026-12-17): λ₁ = 4811.5 / 4691.9 / 4665.4 atm at
  CL = 12 / 8 / 6 mm → 0.57% between the two finest levels, inside the 1% gate.
  This history is the seed for the chamber's V&V note when it is nominated FINAL.

## 7. What the gate does NOT catch

The gate catches **numerical** error (wrong numbers). It does not catch **category**
error — wrong assumptions, wrong failure mode, wrong load path, missed physics. Those
are addressed by the assumptions section of the V&V note and by review, not by running
more simulation. A passing gate is necessary but not sufficient for a correct design.

## 8. Ratified decisions (2026-12-17)

- [x] Convergence threshold: **1%** change between the two finest meshes.
      (Current evidence: 0.29% at production CL=6; existing solver gate is 2%.)
- [x] Which analyses are gated: **all FEM analyses supporting a FINAL declaration.**
- [x] Margin floor that triggers a finer-mesh re-check: **3×** — margin < 3× forces a
      re-check at a finer mesh before FINAL.
- [x] V&V note location: **`HomeFab/Research/vv-notes/`** — one markdown file per FINAL
      design, versioned with the repo.