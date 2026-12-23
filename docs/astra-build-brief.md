# RealityCAD — Astra Build Brief

**Operator-issued instruction. As of 2026-12-23, workspace HEAD `5a6d18d`.**
This is the single document that scopes everything Astra builds from here on: finishing M2,
then M3–M6. Where this brief conflicts with any older document, **this brief wins**.
Canonical detail lives in the documents it points to; this brief integrates state, rules,
and the remaining scope so nothing has to be guessed.

---

## 1. How to use this brief

Read in this order before writing any code:

1. `DESIGN-BRIEF.md` — the canonical spec. Binding: §3 (decisions D1–D7), §5 (architecture),
   §8 (build discipline), §10 (safety constraints), §11 (milestones), §13 (honest limits).
2. `docs/perf-budget.md` — the fidelity-first principle. Binding on all simulation code.
3. `docs/m2-handoff.md` — authoritative M2 scope and Definition of Done.
4. `docs/m2-plan.md` — the operator-confirmed M2 plan (commit `0377c9e`). Its §7 commit
   sequence governs M2 implementation. Seven of its nine commits already exist (see §3 below).
5. This brief, sections 3–8.

Everything you need is inside `/workspace`. You are in an isolated container; `/workspace` is
the only project that exists. `DESIGN-BRIEF.md` §9 references parent-project paths that do not
exist in your container — informational only; every asset you need is staged here
(`m2-assets/`, `tests/fixtures/`).

## 2. Binding working rules

1. **Isolation.** Never access or reference paths outside `/workspace`.
2. **Git discipline.** Commit after every coherent unit; never leave the tree dirty across
   tasks. Append-only: never rewrite or amend existing commits. The operator squashes this
   repo's history into the parent project manually and review-gated — write clear,
   self-contained commit messages.
3. **Do not alter** `DESIGN-BRIEF.md`, `docs/perf-budget.md`, `docs/m2-handoff.md`, or any
   ratified decision (D1–D7). Q2 (solver pinning) is resolved: staged pinned artifacts.
4. **Fidelity first** (`docs/perf-budget.md`): fidelity to physical reality outranks
   performance. No mesh shortcut, tolerance loosening, or early termination may change what a
   check or simulation predicts about the real world. Profile before optimizing; every
   optimization commit states the fidelity invariant it preserves. If a hot path cannot be
   made fast without a fidelity loss, it stays slow.
5. **Sourcing discipline:** every quantitative claim carries a real DOI / arXiv / vendor /
   primary reference. Never invent. Standards cited by number (NASA-STD-7009, SAE ARP4761,
   FMI 2.0/3.0, DO-160, ISO 11452, CISPR).
6. **Honesty:** every gate report states what was *not* checked and why (`skipped[]` /
   `limits[]` in the manifest). A simulation number without an uncertainty envelope is itself
   a gate failure. Historical numbers are seeds, never substitutes for current results.
7. **Headless-first (D7):** API/CLI only. No GUI until M6+, and only then if asked.
8. **`m2-assets/` is read-only.** Never modify, move, or rebuild anything there. Reference
   code under `m2-assets/reference/` is reference only — re-implement RealityCAD-side; never
   import or execute it. If the ccx build recipe is genuinely broken, record every recipe
   change in `m2-assets/README.md` before rebuilding.
9. **Policy is data, not logic:** gate rules live in JSON policy files
   (`src/gate/constraints.json`, `src/validate/policy.json`, `src/sim/calculix/toolchain.json`),
   not hardcoded branches.
10. **No run without a manifest** — write the ERROR record before work begins, atomically
    replace it when work completes. Failed and interrupted runs get manifests too.
11. **Resume protocol:** before starting any unit, check `git log` against the plan's commit
    sequence. Continue from the first missing commit; never redo existing work.

## 3. Current state (exact — 2026-12-23)

**Done and synced to the parent project (do not rebuild):**

- **M0** — scaffold, build123d/OCP STEP adapter, assembly tree, Digi-Key catalogue client
  (offline fixtures), provenance manifest writer/reader, gate skeleton, check-zero substance
  screen driven by `src/gate/constraints.json`.
- **M1** — interference/fit checks on the OL-000-001 fixture (26-part STEP): conservative AABB
  broad-phase + exact OCP intersection, fit/seating checks, gate runner with verdict precedence
  **FAIL > REVIEW_REQUIRED > PASS**, manifest honesty sections. M1 tests green.
- **M2 toolchain staging** — `m2-assets/` holds the pinned solver toolchain (see §4.2).
  All 37 SHA256SUMS entries verified passing as of staging. Synced to the parent project
  (monorepo commit `069dd3b`).

**M2 implementation: 7 of 9 planned commits exist, UNVERIFIED.** An implementation run was
stopped by the operator on 2026-12-23 mid-milestone. The tree is clean at `5a6d18d`. The
commits follow `docs/m2-plan.md` §7 and map to it as follows:

| Commit | Plan §7 item | Content |
|---|---|---|
| `c55e980` | 1 | Provenance: linked M2 records, interruption reasons |
| `626978d` | 2 | Toolchain: staged-pin verification, isolated CalculiX job execution |
| `0b69b1d` | 3 | Solid validity, C3D10 edge/face topology reconstruction |
| `84d1f21` | 4 | Static + buckling deck writers, indexed result parsers, golden fixtures |
| `9677404` | 5 | Policy, refinement, credibility records, output audit |
| `6c1ac3b` | 6 | Manifest-backed analyses; live Euler + static-bar regressions |
| `5a6d18d` | 7 | Fixture load case, convergence scan, margin recheck gating |

**Your first action, before any new work:** run the full pytest suite in this container
(§5 environment), report the result, and fix anything broken by *append-only* commits. Do not
rewrite the seven commits. Then continue with plan §7 items 8–9 (below). The operator has
decided this partial work stays — verify it, don't discard it.

**Remaining M2 work (plan §7 items 8–9):**

8. Gate integration: API/CLI structural request (`--structural`) and explicit nomination
   (`--nominate-final`); check zero still vetoes first; verdict precedence unchanged; FEM items
   run when a structural analysis is requested; V&V note attachment on nomination.
9. `docs/README.md` runtime-environment update; full pytest green; committed demonstration
   manifests + V&V note tied to the tested revision; clean tree at handoff.

## 4. M2 — what you are building (detail: `docs/m2-handoff.md`)

CalculiX structural adapter + credibility scoring v0 + subsume the HomeFab
design-verification-procedure gate (`m2-assets/reference/design-verification-procedure.md`).

### 4.1 Analysis scope (v0)

- **Linear elastic static** — standalone `*STATIC` step; a defined displacement component at a
  named physical location, in mm; track the same point across refinements. For proportional
  loading, compare a sourced allowable displacement with the absolute response to obtain the
  load factor. Missing applicable allowable or evidence blocks FINAL.
- **Linear eigenvalue buckling** — standalone `*BUCKLE` step; report dimensionless first
  multiplier λ₁, critical pressure (λ₁ × reference pressure), and factor against the required
  floor. Keep all parsed modes for diagnostics; never silently filter.
- Nonlinear geometry/material, contact, dynamics: individually recorded in `gate.limits` as
  outside the linear model. Unsupported requests cannot pass. Thermal/EM/fluid, FMI
  co-simulation, sampling UQ, certification, GUI: later milestones, not M2.

### 4.2 Toolchain (staged, pinned, read-only)

- CalculiX **2.24**, rebuilt on Debian bookworm: `m2-assets/ccx/bin/CalculiX` (max GLIBC
  **2.35**; requires a bookworm glibc 2.36 host/container). SPOOLES statically linked; run via
  `m2-assets/ccx/run-ccx` (it exports `LD_LIBRARY_PATH=m2-assets/ccx/lib`; invoke with `-i`
  and the job stem from a unique job directory).
- Runtime closure: **8 libs** in `m2-assets/ccx/lib/` (openblas, lapack, blas, gfortran,
  arpack, gomp, quadmath, gcc_s). The glibc family is deliberately NOT staged.
- gmsh **4.15.2** wheel + **26 runtime debs** (complete X11/OpenGL/fontconfig closure);
  `m2-assets/install-native-libs.sh` reconstructs the native libs offline (verifies
  SHA256SUMS first; fails closed on mismatch).
- Verify pins before first use: `cd m2-assets && sha256sum -c SHA256SUMS` — all 37 entries
  must pass. Require bookworm glibc 2.36, gmsh 4.15.2, CalculiX 2.24; fail closed on mismatch.
- Full recipe, hashes, and version stamps: `m2-assets/README.md`.

### 4.3 Deck contract (hard-won; from `m2-assets/reference/fem.py` docstring — re-implement, never import)

1. Export parametric solids to STEP or mesh the selected STEP solid. Set order two **before**
   3D generation. Record min/max length and curvature settings. Require ten-node tets (C3D10).
   Unpack per-type blocks and relabel sparse tags from one.
2. gmsh midside nodes (3,4)/(2,4) are **swapped** relative to the Abaqus convention. Infer all
   six edge slots from quadratic surface-triangle connectivity; require a consistent bijection;
   **never hardcode the swap**. Guard every remapped edge with the reference scaled-chord check,
   testing equal distances to endpoints on curved edges (allows sagitta). Reject ambiguous
   mappings, degenerate faces, invalid Jacobians.
3. Map S1/S2/S3/S4 to corner triples **123/124/234/134**. Load only single-owner boundary
   faces. Require nonempty load and restraint sets. Write all `*SURFACE` definitions before any
   `*STEP`.
4. `*BUCKLE`: one space-free comma-separated parameter line in **nev,tol,ncv,mxiter** order
   immediately after the keyword. Nonpositive tolerance/subspace/iteration resolve to **1e-2,
   5×nev, 1000**. Declare loads **after** that line. ccx computes the reference state internally
   (arpackbu); **no static preload**.
5. Parse the buckling section with the writebv.f layout **(i7,2x,e14.7)**; static displacement
   from requested node print output. Reject missing, truncated, nonfinite, or inconsistent data.

### 4.4 Acceptance thresholds (ratified sources in the handoff + reference procedure)

- **Euler cantilever regression — ≤2%.** 20 × 20 × 200 mm column clamped at one end, 1 MPa tip
  compression, E = 210000 MPa, ν = 0.3, 6 mm mesh. Compare λ₁ with π²EI/(2L)² against the
  reference force. Run through the **same pinned pipeline** before accepting any gated FEM
  result. Failure invalidates downstream acceptance.
- **Chamber convergence — ≤1% on the two finest levels.** At least three distinct decreasing
  lengths with identical physics (fixture schedule: 12/8/6 mm). |finest₁ − finest₂| / |finest|
  ≤ 1%; reject zero denominator. Margin reported against the **3× floor**. Below floor →
  forced finer re-solve with evidence appended; persistent shortfall → FAIL; unresolved recheck
  → blocks FINAL; a floor-crossing → REVIEW before renomination.
- **Fixture physics** (from fixture params): E = 193 GPa, ν = 0.30, 1 atm = 0.101325 MPa.
  Historical chamber seeds: λ₁ = 4811.5 / 4691.9 / 4665.4 at 12/8/6 mm (0.57% spread). Seeds
  only — never substitutes for current results.
- Fully fix flange-underside nodes; load atmosphere only; exclude mount, bore, floor top, gate
  and pump bores, floor passage, and flange underside facing the cavity. Assert all load classes
  represented. Re-implement the reference face classification (centroid, outward normal,
  parameters) from `m2-assets/reference/load_cases.py`.

### 4.5 Credibility v0 (NASA-STD-7009 as quality aid, D5)

- Categorical status per output: **insufficient / numerically checked / measurement-correlated**,
  with evidence. Policy data in `src/validate/policy.json`; add regimes through data alone.
- Every reported quantity links value + units to lower/upper bounds, method, supporting
  observations, scope, exclusions, and an explicit confidence statement.
- v0 envelope method: span each mesh observation with its adjacent finer observation (previous
  level for the finest); Euler spans computed vs analytic. Propagate bounds through derived
  quantities. Label these observed spreads explicitly — **no statistical coverage or physical
  error guarantee**. Never manufacture a zero-width interval for a lone observation.
- Missing, invalid, or unsupported envelope, or missing confidence → **FAIL** with the quantity
  ID. A decision interval straddling the floor → REVIEW. Preserve rejected evidence separately
  with a reason so failure records stay schema-valid. Audit every reported value including
  history and derived predictions.

### 4.6 Manifest requirements (every FEM run, including failed/interrupted)

Extend `src/provenance/schema.json` compatibly — retain M1 requirements and M0/M1 readers.
Carry: candidate revision, model + policy hashes, assumptions, solver version, binary SHA-256,
all eight staged library hashes, gmsh pin, mesh parameters, edge permutation, face census, deck
SHA-256, results, credibility records, findings, verdict, `timings_s` per stage (mesh/deck/
solve/parse) plus counts and total, `skipped[]` and `limits[]`. Atomically persist the ERROR
record before work, checkpoint each benchmark/level/retry with its own linked manifest. Mark
pending evidence incomplete until comparisons finish; allow explicit unavailable fields with
reasons on interrupted runs. Validate every write.

### 4.7 M2 Definition of Done (all must be true at handoff)

- pytest green inside this container.
- Euler regression within 2% through the pinned pipeline.
- Chamber convergence on OL-000-001: two finest levels within 1%; margin against the 3× floor.
- Gate subsumes the verification procedure; CLI runs FEM items on structural request; verdict
  precedence unchanged; check zero still vetoes first.
- Credibility statement on every simulation output; envelope-less number → non-PASS.
- Complete manifests per §4.6; V&V note emitted for the nominated FINAL candidate; `docs/README.md`
  updated; everything committed; tree clean.

## 5. Environment (this container)

- Python: `/workspace/.venv/bin/python3` (3.11.2). Before pytest and any gmsh/OCP work:
  `export LD_LIBRARY_PATH=/workspace/.venv/native/usr/lib/x86_64-linux-gnu` (shared by OCP and
  gmsh). See `docs/README.md`.
- ccx: via `m2-assets/ccx/run-ccx` only (sets its own library path). Host kernel must be
  bookworm-class (glibc 2.36) — the binary needs at most GLIBC 2.35.
- gmsh: installed in the venv; native libs already extracted. To rebuild them offline:
  `m2-assets/install-native-libs.sh` (fail-closed on hash mismatch).
- Solver jobs: one unique directory per job; capture logs, exit code, timeout, completion
  status; fail closed on pin mismatch; leave staged assets untouched.

## 6. M3–M6 — the rest of the project

Milestone rule (`DESIGN-BRIEF.md` §11): **each milestone must leave the tool usable as a gate
for the previous scope.** Do not start M(n+1) until M(n)'s DoD is met and committed. The
differentiator is the systems layer (§5.3 of the brief), not solver count.

### M3 — Systems layer v1 (`src/systems/`)

- **Interface-completeness model:** top-down enumeration of every physical interface between
  parts — mechanical, electrical, fluidic, thermal, optical, vacuum. Any interface present in
  the assembly but absent from the agent's model, or present in simulation but not in reality
  (or vice versa), is a gate failure. Representation: **typed interface graph** (Q3
  recommendation — typed graph first; ontology only if the graph proves too flat).
- **Failure-propagation graph:** FMEA/FTA-style engine over the interface graph (SAE ARP4761 by
  number): component X fails → which paths carry it → what the top event is.
- **Mode/state combination checker:** enumerate operating modes (power, motion, maintenance,
  fault) and check combinations the agent never simulated (e.g., vacuum pump off + chamber
  pressurized + robot mid-transfer — the MCAS failure class).
- **Acceptance:** tested against the OL-000-001 interface contract (26-part assembly: transfer
  planes, mount holes, gaps — see `tests/fixtures/ol-000-001/`); catches an interface with no
  clearance model in the relevant state; M0–M2 checks still run with unchanged precedence;
  every run manifested.

### M4 — Fault-injection harness + regression suite v1 (`src/redteam/`)

- Harness injects **documented/plausible faults into existing models** (FMEA-style). Red team
  never invents designs from scratch — that dissolves the bootstrapping paradox.
- Seed corpus (`DESIGN-BRIEF.md` §7.2), mapped to check classes: **737 MAX MCAS** (mode
  combination + interface ambiguity), **Challenger O-rings** (regime extrapolation — cold-weather
  data didn't cover the operating point), **Therac-25** (race condition across the
  software/hardware boundary), **Mars Climate Orbiter** (unit/interface mismatch between
  domains).
- Target direction: **false negatives** — a gate that passes a bad design. Every fault the gate
  once missed becomes a permanent test in `tests/regression/`.
- The unknown-unknowns limit is **structural**: hardening covers the known; the interaction
  space is combinatorially larger than any observed-failure corpus. Pair injection with the M3
  interface-completeness model; never claim RealityCAD is the final say (D1: the physical build
  is the final arbiter).
- **Acceptance:** each corpus fault injected into the fixture → gate catches it, or the miss is
  recorded as a documented permanent test; the suite runs green under pytest.

### M5 — FMI co-simulation + one cross-domain regime

- **OpenModelica via FMI/FMU** (FMI 2.0/3.0 by number) as the orchestration backbone.
- **One cross-domain regime:** thermal↔structural, or EMI reduced-order coupling. EMI/regulatory
  coupling (DO-160, ISO 11452, CISPR classes) is the exact aggregate-failure domain-crossing
  case. Use **reduced-order coupling models** — never monolithic full-wave EM of everything.
  The difficulty is coupling, not any single solver.
- Additional solver adapters as needed, under **adapter discipline** (brief §5.2/§8): thin —
  write inputs, invoke solver, parse outputs, stamp provenance; normalized schema;
  version-pinned; no solver is ever modified. Candidates: OpenFOAM (fluid/vacuum flow), Geant4
  (radiation/X-ray shielding — supports HV-containment and bremsstrahlung checks at 20–30 kV),
  ngspice (circuit-level sanity).
- This is the Q2 revisit point: solver-pinning strategy gets revisited when solver count grows.
- **Acceptance:** one cross-domain case runs end-to-end with manifests + credibility records;
  every prior milestone's tests still green.

### M6 — Causal feedback generator + full gate loop

- **Causal feedback** (brief §5.8): not "check #47 failed" but "interface I12 (chamber flange ↔
  robot arm) has no clearance model in state M3 (pump-down + transfer); predicted interference
  2.1 mm at worst-case stackup; suggested fixes: A/B/C with consequences." **A verdict without
  a causal explanation is a bug.**
- **Full gate loop end-to-end on a fresh agent-produced design:** design submission → geometry
  validity → interface completeness → per-domain simulation → systems checks → validation
  scoring → catalogue cross-check (exists? price? approved substitutes?) → verdict + causal
  feedback + provenance manifests → expert review → build.
- GUI only at this point or later, and only if the operator asks (D7/Q4 — default: headless).
- **Acceptance:** a fresh design traverses the complete loop; feedback is causal and actionable;
  every run has a manifest; the §13 honesty statement is included in every gate report.

### Cross-milestone obligations (always in force)

- **§10 constraints are gate inputs.** Check zero encodes them before any simulation: no HF; no
  nitride deposition; lift-off for metals; H₂ reserved-not-locked; silane conditional only;
  SC-1/SC-2 vetoed; TMAH → choline hydroxide; planar-only; ES1 SELV ≤ 24 V dc; TS1 ≤ 48 °C
  touchable; HV behind a grounded interlocked metal envelope; CF₄ dry-vented exhaust MANDATORY
  (wet exhaust would be an HF generator). A design specifying HF fails at check zero.
- **TCAD gap honesty:** semiconductor process/device behavior is **empirically validated via
  recipe-DOE, never "simulated"** (brief §6, Q5). Label TCAD-dependent claims accordingly.
- **§13 honesty limits** stated to the expert reviewer in every gate report: residual-risk
  boundary (novel failures are not catchable; D1 is the backstop); TCAD gap; DIY-buildability is
  not simulatable; unknown-unknowns are structural.
- **Catalogue:** Digi-Key client exists (M0, offline fixtures). Live keys come from the operator
  later. Substitution graph matters (chemical/material substitution cascades are the design
  philosophy) — build it when catalogue work is in scope, not before.

## 7. What good looks like at the end (brief §15)

An agent submits a machine design. RealityCAD runs the loop, catches the aggregate failures,
returns causal feedback, iterates with the agent, and hands the expert a design with: a verdict,
per-regime confidence envelopes, a parts list that exists and prices out, a provenance manifest
per run, and an honest statement of what was *not* checked. The expert signs off; the build
happens; the build is the final judge. Everything beyond that is scope creep.

## 8. Pointer map (workspace-relative)

| Path | What it is |
|---|---|
| `DESIGN-BRIEF.md` | Canonical spec. §3 D1–D7 binding; §5 architecture; §8 discipline; §10 constraints; §11 milestones; §13 limits; §15 end state |
| `docs/perf-budget.md` | Fidelity-first performance principle (binding) |
| `docs/m2-handoff.md` | Authoritative M2 scope + DoD + deck-contract summary |
| `docs/m2-plan.md` | Operator-confirmed M2 plan (`0377c9e`); §7 = commit sequence (7 of 9 done) |
| `m2-assets/README.md` | Toolchain recipe, version stamps, hashes, verification evidence, gotchas |
| `m2-assets/SHA256SUMS` | 37 pinned artifacts — verify before first use |
| `m2-assets/reference/` | `fem.py` (deck contract), `load_cases.py`, `params.py`, `test_fem.py`, `design-verification-procedure.md` — reference only, re-implement |
| `tests/fixtures/ol-000-001/` | 26-part assembly fixture, `FIXTURE-README.md`, `source/fabmachine/` (chamber `load_lock.py`, `params.py`), known-good/known-bad variants |
| `src/` | M0/M1 code + the seven M2 WIP commits (§3 above) |
| `docs/README.md` | Runtime environment (LD_LIBRARY_PATH etc.) |