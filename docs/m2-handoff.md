# M2 Handoff — RealityCAD

You are the implementing agent for RealityCAD. The complete specification is `DESIGN-BRIEF.md`
at the root of this workspace; read it fully if you have not. This handoff scopes milestone M2
(brief §11). M1 is complete — its code is in this tree and its tests are green.

## Working rules (non-negotiable)

1. **You are inside an isolated container.** `/workspace` is the only project that exists.
   Do not attempt to access paths outside `/workspace`.
2. **Git discipline:** commit after every coherent unit of work; never leave the tree dirty
   across tasks. This repo has its own history; syncing back to the parent project is manual
   and review-gated by the operator.
3. **Do not alter `DESIGN-BRIEF.md`** or any ratified decision (D1–D7, §3). Q2 (solver
   pinning) was resolved by the user on 2026-12-22: **staged pinned artifacts** — see
   "Solver provenance" below. Do not reopen it.
4. **`docs/perf-budget.md` is binding** (fidelity-first principle): fidelity to physical
   reality outranks performance. No mesh shortcut, tolerance loosening, or early termination
   may change what a check or simulation predicts about the real world. Read it before
   writing any simulation code.
5. **Sourcing discipline (§8):** every quantitative claim carries a real DOI / arXiv / vendor /
   primary reference. Never invent. Standards cited by number (NASA-STD-7009 for credibility
   scoring; the verification thresholds below cite their ratified sources).
6. **Honesty (§13):** every gate report states what was *not* checked and why
   (`skipped[]` / `limits[]` in the manifest). A simulation number without an uncertainty
   envelope is itself a gate failure (§5.4).
7. **Headless-first (D7):** API/CLI only. No GUI work until M6+.
8. **`m2-assets/` is operator-provisioned.** The CalculiX binary, its libraries, the gmsh
   wheel, and the runtime debs are pre-built and pinned; `m2-assets/reference/` holds
   proven reference code. Reference code is **reference only** — re-implement RealityCAD-side
   (same rule as M1's upstream contract tests); do not import or run it unmodified. Do not
   rebuild ccx unless the recipe in `m2-assets/README.md` is broken; if you must rebuild,
   record every recipe change in that file.

## State at the start of M2 (what M1 delivered)

- `src/cad/` — build123d/OCP STEP adapter, assembly tree, interference engine
  (conservative AABB broad-phase + exact OCP intersection), fit/seating checks.
- `src/gate/` — `constraints.json` policy data, `check_zero.py` substance screen,
  `runner.py` orchestration (verdict precedence FAIL > REVIEW_REQUIRED > PASS),
  contract checks for the OL-000-001 fixture.
- `src/provenance/` — manifest writer with JSON-schema validation, atomic writes,
  "no run without a manifest" (ERROR record first, replaced after).
- `src/catalog/digikey.py` — read-only client (live keys unset; not M2).
- 57 passing tests; committed baseline PASS manifest for the 26-part assembly.
- Fixture at `tests/fixtures/ol-000-001/`: `machine_assembly.step`, parametric source
  (`source/fabmachine/` — build123d algebra mode: `params`, `load_lock`, `mask_aligner`,
  `rie_chamber`, `assembly`, `export`), upstream contract tests, fault-variant generator.

## Solver provenance and pinning (Q2 — resolved 2026-12-22)

Decision: **staged pinned artifacts** (not containers, not nix, not conda envs). Rationale:
the container is Debian bookworm (glibc 2.36); the previously-built ccx binary required
GLIBC_2.38 and could not run here, so ccx 2.24 was **rebuilt from the pinned source
tarball against the bookworm toolchain** — binary and runtime now share one glibc.
Everything is version-stamped; every FEM manifest must record solver version + binary
sha256 + library hashes (D4, brief §10 "solvers are pinned and version-stamped").

What is staged in `m2-assets/` (full recipe, hashes, and version stamps in
`m2-assets/README.md`; verify integrity with `cd m2-assets && sha256sum -c SHA256SUMS`):

| Asset | What | Where it lands at runtime |
|---|---|---|
| `ccx/bin/CalculiX` | ccx 2.24, rebuilt on bookworm, max GLIBC_2.35 (glibc-matched) | invoked via `m2-assets/ccx/run-ccx` |
| `ccx/lib/` | its runtime closure: openblas, lapack, blas, arpack, gfortran, gomp, quadmath, libgcc_s. **glibc-family (libc/libm/libmvec) deliberately excluded** — a bookworm glibc 2.36 host is a hard requirement | `run-ccx` exports `LD_LIBRARY_PATH` to it |
| `ccx_2.24.src.tar.bz2` | pinned CalculiX **source** tarball (the 2.5 M `ccx_2.24.tar.bz2` is a prebuilt-binary trap — use `.src`) | — |
| `wheels/gmsh-*.whl` | gmsh 4.15.2 (version `fem.py`'s quirks are documented for) | installed into `.venv` |
| `debs/` | **26** bookworm amd64 debs = complete gmsh runtime closure (9 X11/OpenGL base + 17 fontconfig/freetype/X11-ext), hash-pinned | extract to `.venv/native` via `install-native-libs.sh` |
| `install-native-libs.sh` | offline gmsh native-lib reconstructor (verifies `SHA256SUMS`, then `dpkg-deb -x` every deb) | writes `.venv/native` |
| `stage-ccx-libs.sh` | recursive-`ldd` closure stager that produced `ccx/lib` (glibc excluded via `grep -E`) | — |
| `SHA256SUMS` | 37 hash-pinned artifacts (binary, tarball, wheel, 26 debs, 8 libs) | `sha256sum -c` |
| `reference/` | `fem.py`, `load_cases.py`, `params.py`, `test_fem.py`, `design-verification-procedure.md` | reference only |

Runtime environment (both already configured and verified — verify, don't re-create;
reconstruct only via the scripts above):

```bash
# OCP + gmsh native libs (same directory; rebuild with install-native-libs.sh if missing):
export LD_LIBRARY_PATH=.venv/native/usr/lib/x86_64-linux-gnu
# ccx needs no extra env when invoked through its wrapper:
m2-assets/ccx/run-ccx -i jobname
```

## M2 scope (brief §11: "structural adapter (CalculiX, already built) + credibility
scoring v0 + subsume the existing design-verification-procedure gate")

### 1. Structural adapter (CalculiX)

Port the proven mesh→deck→solve→parse pipeline into `src/sim/calculix/` (brief §11
skeleton: `src/sim/` holds solver adapters). The reference implementation is
`m2-assets/reference/fem.py`; its module docstring **is** the deck contract — read it
before writing a single line of deck code. The non-obvious rules it encodes (all
derived from the CalculiX 2.24 sources, all fidelity-critical):

- `*BUCKLE` parameters on ONE comma-separated line, no spaces (`splitline.f` stops at
  the first space); `tol<=0`→1e-2, `ncv<=0`→5*nev, `mxiter<=0`→1000.
- Loads must be declared **after** the `*BUCKLE` line (`buckles.f` zeroes nforc/nload/nbody).
- `arpackbu.c` solves the reference state internally — no preceding static step; eigenvalues
  are pure load multipliers on the in-step reference load.
- C3D10 face labels S1–S4 map to specific corner triples (`e_c3d.f` `ifacet` table).
- `*SURFACE` must precede all `*STEP`.
- Eigenvalues land in the `.dat` file as `(i7,2x,e14.7)` (`writebv.f`).
- **gmsh 4.15.2 midside-node order differs from Abaqus C3D10** (slots (3,4),(2,4) swapped);
  the reference detects the permutation topologically from 2nd-order surface triangles and
  guards it with a chord-midpoint sanity check. This is the single most dangerous
  convention in the chain — a silent wrong order produces plausible-but-wrong eigenvalues.
  Re-implement detection + guard; do not hardcode the permutation.

Required capabilities (v0 = linear regime only):

- Mesh a solid from the fixture's parametric source or STEP via gmsh (2nd-order tets,
  C3D10), with explicit characteristic-length control (the convergence gate needs it).
- Linear static (`*STATIC`) and linear buckling (`*BUCKLE`) analyses.
- Separate, individually testable seams: mesh extraction, deck writer, ccx runner,
  result parser, refinement-history comparison (the reference's
  `relative_refinement_change` pattern: accumulate (character length, nodes, quantity)
  coarse→fine; unit-testable without ccx).
- ccx invoked through `m2-assets/ccx/run-ccx`; path configurable (policy data, not code).

### 2. Credibility scoring v0 (brief §5.4, D5)

NASA-STD-7009-style **as a quality aid, not a compliance requirement** (D5). v0 scope:

- Per analysis regime: a credibility record stating *what was validated against what*
  (analytic benchmarks, convergence history), correlation status (uncorrelated until
  measured data exists — say so), and an **uncertainty envelope on every output**.
- Every simulation number carries an explicit confidence statement. **A number without
  an envelope is a gate failure in itself** (§5.4) — wire this into the runner's verdict
  logic (FAIL or REVIEW_REQUIRED per existing precedence).
- Scoring inputs are **policy data, not logic** (same pattern as `constraints.json`):
  a `validate/`-side data file (brief §11 skeleton: `src/validate/`) seeded with the
  ratified evidence below. Extensible to more regimes without code changes.
- Seed evidence (ratified 2026-12-17, from the upstream project's verification record):
  - Euler cantilever analytic check: −0.289% at production mesh (solver regression gate: 2%).
  - Chamber buckling mesh history: λ₁ = 4811.5 / 4691.9 / 4665.4 atm at CL = 12 / 8 / 6 mm
    → 0.57% between the two finest levels (convergence gate: 1%).
  - Chamber margin: λ₁ ≈ 4665 atm vs 3.0 required (margin floor 3×).
  These are *historical* evidence for the pipeline, not results you may cite as current
  without reproducing them on the fixture (item 4 below).

### 3. Subsume the design-verification-procedure gate

The ratified procedure (reference copy: `m2-assets/reference/design-verification-procedure.md`)
becomes RealityCAD gate checks. The rule it encodes: **no design variant may be declared
FINAL unless it passed the gate as a finalized candidate and a V&V note is attached.**
Exploratory iteration is exempt; the gate applies at nomination.

Gate items → RealityCAD wiring:

1. **Geometry validity** — watertight, manifold, no self-intersections. M1's check-zero +
   assembly checks already cover substance and interference; extend with an explicit
   watertight/manifold assertion per analyzed solid (OCP `BRepCheck_Analyzer` or the
   fixture's existing validity checks — pick one, document it).
2. **Convergence** — the decision-relevant quantity computed at ≥3 mesh refinement levels;
   change between the two finest ≤ **1%** (ratified threshold; `CONVERGENCE_THRESHOLD`
   in the fixture's `params.py` lineage), or a trend consistent with the expected
   convergence order. Refinement history recorded in the V&V note.
3. **Solver regression** — analytic Euler cantilever eigenvalue check within **2%**.
   Must pass *before* any gated analysis result is accepted (a broken solver invalidates
   everything downstream). This is a test-suite gate and a runtime precondition.
4. **Margin report** — decision quantity reported against its load with the safety factor;
   margin below the **3×** floor (ratified `BUCKLING_SAFETY_FACTOR`) forces a mandatory
   re-check at a finer mesh before FINAL.

V&V note generator: one markdown file per FINAL candidate — assumptions (geometry
idealizations, material, boundary conditions, load path), mesh parameters + refinement
history, result + margin vs load with safety factor, criticality level (NASA-STD-7009-style
scaling), author + date. Emit it from the gate when a run is nominated FINAL; the note is
an artifact alongside the manifest.

Note what the gate does NOT catch (§7 of the procedure, keep this in `limits[]` honesty):
numerical error only — wrong assumptions, wrong failure mode, wrong load path, missed
physics are review problems, not simulation problems. A passing gate is necessary, not
sufficient.

### 4. Demonstration on the fixture

Reproduce the reference analysis on the OL-000-001 fixture: vacuum external-pressure
buckling of the load-lock chamber (fixture source `load_lock.py`; load case = 1 atm
external pressure on the chamber wall, mount faces fully fixed — see
`m2-assets/reference/load_cases.py` for the classification pattern, re-implement
RealityCAD-side). Deliverables:

- Solver regression test passes (Euler cantilever, 2% gate).
- Convergence run at ≥3 characteristic lengths on the chamber; two finest within 1%.
- Margin report: λ₁ vs 3× floor.
- All of the above in manifests with solver pinning, mesh parameters, deck hash,
  confidence statements, honest `skipped[]`/`limits[]`.

### 5. Tests

Every gate check is a test (§8):

- Deck-contract unit tests that need **no ccx** (deck writer output against known-good
  strings; refinement-change comparison; parser on committed `.dat` fixtures).
- Solver regression test (needs ccx; skips with a clear reason when the binary is absent,
  like the reference's `requires_ccx` pattern — but in this container it must be present).
- Convergence gate test + margin gate test on the chamber.
- Known-bad variants for the FEM path: at minimum one variant that fails convergence
  (e.g., a mesh level too coarse to be within 1%) and one that fails the margin floor
  (e.g., a load case scaled above the floor), each FAILing with the expected causal finding.
- Credibility: a run whose output lacks an envelope must produce a non-PASS verdict.
- Manifest schema validation on every FEM run's output.

### 6. Docs

Extend `docs/README.md`: how to run the structural gate, the `LD_LIBRARY_PATH` contract
(OCP + gmsh share `.venv/native`), ccx wrapper usage, and a pointer to
`m2-assets/README.md` for solver provenance.

## Performance rules for M2 (from `docs/perf-budget.md`, binding)

- Fidelity first: convergence refinement is **mandatory** for any gated run — it is not
  an optimization target. No "good enough" mesh may ship as a gate result.
- The ccx chain is subprocess-bound; profile before optimizing, and every optimization
  commit states the fidelity invariant it preserves.
- Record wall-clock per stage (mesh / deck / solve / parse) in `limits[]` even though
  there is no numeric speed budget yet.
- If a hot path cannot be made fast without a fidelity loss, it stays slow.

## Definition of done for M2

- `pytest` green **inside this container** (remember `LD_LIBRARY_PATH=.venv/native/usr/lib/x86_64-linux-gnu`
  for OCP and gmsh — see `docs/README.md`).
- Solver regression passes (Euler cantilever within 2%).
- Chamber convergence reproduced on the fixture: two finest levels within 1%; margin
  reported against the 3× floor.
- Gate subsumes the verification procedure: the gate CLI runs the FEM items when a
  structural analysis is requested; verdict precedence unchanged; check zero still vetoes first.
- Credibility statements on every simulation output; envelope-less number → non-PASS verdict.
- Every FEM manifest carries: solver version + binary sha256 + lib hashes, mesh parameters,
  deck hash, refinement history, confidence statement, `skipped[]`/`limits[]`, timings.
- V&V note emitted for the nominated FINAL candidate.
- Everything committed with clear messages; tree clean at handoff.

## Out of scope for M2

- Nonlinear geometry/material, contact, dynamics (v0 is linear; record as a `limits[]` entry).
- Thermal / EM / fluid solvers — M5 (FMI co-simulation, cross-domain regime).
- Interface-completeness model / failure-propagation graph — M3.
- Fault-injection harness — M4. Feedback generator — M6.
- Certification work (D3). Live Digi-Key keys (operator supplies later).
- UQ beyond the v0 envelope mechanism (sampling/Monte Carlo methods come with later regimes).

## Start

Read `DESIGN-BRIEF.md` (§5.4, §10, §11, D4/D5, Q2 resolution), `docs/perf-budget.md`,
`m2-assets/README.md`, `m2-assets/reference/fem.py` (module docstring = deck contract),
`m2-assets/reference/design-verification-procedure.md`, and
`tests/fixtures/ol-000-001/FIXTURE-README.md`, then propose a concrete M2 plan (file
layout under `src/sim/calculix/` and `src/validate/`, analysis scope, credibility-record
schema, test list, commit sequence). **The operator confirms the plan before you write
code.**