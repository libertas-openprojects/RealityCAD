# RealityCAD M2 implementation plan

**For operator review · M1 base `4f75df1`**. Implementation starts after confirmation. The acceptance demonstration is a fresh, headless structural nomination for OL-000-001. No new solve or validation is claimed here.

## 1. Scope and entry points

Follow [the handoff](m2-handoff.md), [brief §§5.4, 8, 10–13](../DESIGN-BRIEF.md) and [fidelity budget](perf-budget.md). Extend `src.gate.runner.run` and `src/gate/__main__.py` with an optional structural request file (`--structural`) and explicit nomination (`--nominate-final`). Preserve the declaration sidecar, M1-only calls, JSON report and exit codes. Keep structural inputs separate from check-zero declarations.

The request identifies candidate revision, solid and coordinate frame, supporting analyses, decision quantities, material and units, restraints, reference loads, refinement schedule, acceptance criteria with sources, criticality and author. Bind each case to the submitted geometry by input hash and part identity. Reject missing supporting cases at nomination. Exploration is indicative, exempt from FINAL checks and ineligible for FINAL. It still gets provenance and credibility checks.

- **Linear elastic static** uses a standalone `*STATIC` step and a defined displacement component at a named physical location in mm. Track the same point across refinements. For proportional loading compare sourced allowable displacement with absolute response to obtain the load factor. Missing applicable allowable or evidence blocks FINAL.
- **Linear eigenvalue buckling** uses a standalone `*BUCKLE` step. Report dimensionless first multiplier λ₁, critical pressure λ₁ times reference pressure, and factor against the required floor. Keep all parsed modes for diagnostics.
- Record nonlinear geometry, nonlinear material behavior, contact and dynamics individually in `gate.limits` as outside the linear model. Unsupported requests cannot pass. Defer other solvers, coupled systems, sampling UQ, certification and GUI work.

## 2. File ownership

Replace the two empty package placeholders. Add `src/sim/__init__.py` as a package marker. Keep solver imports lazy so a veto or M1 run requires no gmsh initialization.

| File under `src/sim/calculix/` | Responsibility |
|---|---|
| `__init__.py` | Export the normalized case and analysis entry point. |
| `models.py` | Case, material, units, mesh, sets, solver settings, parsed result and job artifact types. |
| `toolchain.json` | Configurable wrapper, inventory path, expected versions and runtime settings under Q2. |
| `mesh.py` | Solid/STEP import, gmsh lifecycle, size controls, tag normalization, topology remap and mesh guards. |
| `faces.py` | Boundary incidence, C3D10 face labels, centroids, outward normals and node sets. |
| `deck.py` | Deterministic common model and separate static and buckling step writers. |
| `runner.py` | Verify pins, isolate jobs, invoke wrapper, capture logs, exit, timeout and completion status. |
| `parse.py` | Read requested static nodal output and indexed buckling factors from fresh job data. |
| `analysis.py` | Coordinate one mesh, deck, solve and parse through a manifest-backed run, returning evidence to the gate. |

| File under `src/validate/` | Responsibility |
|---|---|
| `__init__.py` | Export validation and reporting interfaces. |
| `policy.json` | Versioned regime entries, thresholds, sources, benchmark specifications, evidence requirements, historical seeds and envelope methods. |
| `geometry.py` | Check each analyzed solid with OCP BRepCheck_Analyzer, explicit shell closure, manifold edge incidence accounting for seams, and BOP self-interference checks. |
| `benchmarks.py` | Create Euler case and analytic comparator, evaluate current solver evidence. |
| `refinement.py` | Validate ordered histories, compare finest pair, calculate margin and request finer recheck. Pure calculations independent of ccx. |
| `credibility.py` | Load policy, match regime and evidence, construct and audit per-output envelopes, assign evidence status and findings. |
| `verification.py` | Apply the four procedure checks per candidate, enforce dependencies and combine case findings. |
| `note.py` | Render one candidate Markdown V&V note from recorded evidence and return its path and digest. |

Add `src/gate/structural.py` for request validation and dispatch and `src/gate/contracts/ol_000_001_fem.py` for chamber selection and load classification. Extend existing gate runner, CLI, provenance Run and schema. Keep fixture knowledge out of solver and scoring modules.

## 3. Toolchain, mesh and deck contract

Use the [staged recipe and SHA256SUMS](../m2-assets/README.md) per Q2, resolved 2026-12-22. Verify all staged hashes and actual versions before use. Require bookworm glibc 2.36, gmsh 4.15.2 and CalculiX 2.24. OCP and gmsh share `.venv/native/usr/lib/x86_64-linux-gnu` on LD_LIBRARY_PATH. Resolve `m2-assets/ccx/run-ccx` before changing to each unique job directory and invoke it with `-i` and the job stem. Fail closed on mismatch. Leave staged assets untouched. Independently implement the [reference contract](../m2-assets/reference/fem.py) without importing or executing reference modules.

1. Export parametric solids to STEP or mesh the selected STEP solid. Set order two before 3D generation, record minimum/maximum length and curvature settings, unpack per-type blocks and relabel sparse tags from one. Require ten-node tets.
2. Infer all six edge slots from quadratic surface triangle connectivity. Require a consistent bijection, never a fixed swap. Guard every remapped edge using the reference scaled chord check, testing equal distances to endpoints on curved edges to allow sagitta. Reject ambiguous mappings, degenerate faces and invalid Jacobians.
3. Map S1/S2/S3/S4 to corner triples 123/124/234/134 respectively. Load only single-owner boundary faces. Require nonempty load and restraint sets. Write all surfaces before any step.
4. Write one space-free comma-separated parameter line in nev,tol,ncv,mxiter order after `*BUCKLE`. Resolve nonpositive tolerance, subspace and iteration settings to 1e-2, five times nev and 1000 respectively. Declare loads after those parameters. ccx computes the reference state internally. No static preload.
5. Parse the buckling section using the writebv.f layout (i7,2x,e14.7) and static displacement from requested node print output. Reject missing, truncated, nonfinite or inconsistent data. Require ordered positive chamber factors without silently filtering modes.

## 4. Credibility and manifest contract

Use NASA-STD-7009 as a quality aid under D4/D5. Proposed v0 scoring is categorical. Each analysis ID joins `results.quantities` to `results.uncertainty` and a regime record with these fields.

| Fields | Required meaning |
|---|---|
| regime, case ID, decision, criticality, policy version and hash | Applicability, assumptions and sources for the declared decision |
| evidence | Benchmark target, computed result, deviation, threshold, provenance, applicable regime and outcome. Separate historical and current evidence. |
| history | Ordered length in mm, node and element counts, quantity ID, value, units, deck digest and job ID per level, plus finest-pair change |
| correlation | Uncorrelated pending measured data. Future measurements require dataset identity and applicability. |
| outputs | Each quantity ID links value and units to lower and upper bounds, method, supporting observations, scope, exclusions and explicit confidence statement. |
| status, reasons | Insufficient, numerically checked, or measurement-correlated with supporting evidence. Euler verifies the buckling pipeline only. |

Seed policy from [procedure §§1, 6, 8](../m2-assets/reference/design-verification-procedure.md) and the handoff. Historical Euler deviation was −0.289%. Historical chamber multipliers were 4811.5, 4691.9 and 4665.4 at 12, 8 and 6 mm, with reported change 0.57%. Never substitute these for current results. Add regimes using existing evidence rules through data alone.

Proposed numerical envelope for each mesh observation spans that value and its adjacent finer observation, using the previous level for the finest. For Euler span computed and analytic values. Propagate bounds through pressure and margin calculations. Label these observed spreads explicitly. They carry no statistical coverage or physical error guarantee. If a decision interval straddles the floor, require review. Keep raw solver files separate from reported quantities. Audit every reported simulation value including history and derived predictions. Missing, invalid or unsupported envelope or missing confidence produces **FAIL** with the quantity ID. Preserve rejected evidence separately with a reason so failure records remain schema-valid. Never manufacture a zero-width interval for a lone observation.

Extend `src/provenance/schema.json` compatibly for M2, retaining M1 requirements and M0/M1 readers. Use `Run` to atomically persist ERROR before work, then checkpoint each benchmark, level and retry with its own linked manifest alongside its artifacts. Include revision, model and policy hashes, assumptions, solver version, binary SHA-256, all eight staged library hashes, gmsh pin, mesh settings, permutation, face census, deck SHA-256, results, credibility, findings and verdict. Link child records to the candidate history. Mark pending evidence incomplete until comparisons finish. Allow explicit unavailable fields with reasons on interrupted runs. Validate every write.

Use unique stage names for wall times in `timings_s` and `gate.limits` covering mesh, deck, solve and parse plus counts and total. Preserve M1's `gate.skipped` reason map and limits list, replacing the blanket simulation deferral only where applicable. Profile before optimizing, document fidelity invariants and test equivalence. Never trade refinement, tolerances or complete findings for speed.

## 5. One nomination gate and V&V note

1. Preserve check zero as first veto. FAIL or REVIEW_REQUIRED returns before CAD, toolchain checks or simulation. Record blocked work. Otherwise run M1 assembly checks and explicit solid validity. Continue independent checks after findings and identify blocked dependencies.
2. Before accepting any gated FEM result, run the current Euler regression through the same pinned pipeline. Per [reference benchmark](../m2-assets/reference/test_fem.py), clamp a 20 × 20 × 200 mm column, apply 1 MPa tip compression, use E = 210000 MPa, ν = 0.3 and 6 mm mesh. Compare λ₁ with π²EI divided by (2L)² and reference force. Absolute relative error must be ≤2%. Failure invalidates downstream acceptance.
3. For every supporting case require at least three distinct decreasing lengths with identical physics. Compare absolute difference of the finest two values divided by absolute finest value against ≤1%. Reject zero denominator. The procedure's expected-order alternative needs documented regime-specific order evidence. No automatic trend waiver for this fixture.
4. Report reference load, critical load or allowable, achieved factor and 3× floor. Below floor forces a finer solve, append its evidence and recompute convergence and margin. Retain the original shortfall finding. Persistent shortfall fails, unresolved recheck blocks FINAL, and a crossing requires review before renomination.
5. Aggregate causal findings without overwriting earlier failures. Preserve **FAIL > REVIEW_REQUIRED > PASS**. Keep ERROR for incomplete execution as in M1, retain known failures and never turn incomplete work into PASS. Record procedure §7 limits on assumptions, failure mode, load path and missed physics alongside brief §13 limits. Expert review and physical testing remain necessary for critical paths.
6. On nomination emit one versioned Markdown note beside the manifest, marked incomplete on unsuccessful nomination. Include candidate and run IDs, geometry idealizations, material, restraints, load path, mesh settings and history, regression, convergence, result and confidence, margin and safety factor, criticality, author and date. Require aggregate PASS and a successfully attached, hashed note before marking FINAL. A write failure prevents declaration.

## 6. Tests and fixture acceptance

- **Mesh and deck units without ccx** cover sparse tags, alternate permutations, curved edges, ambiguous and corrupted midsides, shared faces, normals, all face labels, empty sets, exact golden decks for both steps, defaults and load order. Parse committed valid and malformed static and buckling .dat samples. Test history boundaries, reversed levels, zero and nonfinite values.
- **Live solver** runs Euler at the inclusive 2% gate and a static displacement check against a uniformly loaded elastic bar with compatible restraints. Exercise absent wrapper, tampered pins, timeout, unsuccessful exit and missing output. Skip live tests only for absent binary with explicit reason. Require actual execution in this container.
- **Chamber demonstration** uses [fixture source](../tests/fixtures/ol-000-001/source/fabmachine/load_lock.py) chamber in local coordinates for the fingerprinted baseline. For changed STEP use the actual identified ll_chamber transformed back to local coordinates or block on uncertain identity. From fixture params use E = 193 GPa, ν = 0.30 and 1 atm = 0.101325 MPa. Reimplement [face classification](../m2-assets/reference/load_cases.py) from centroid, outward normal and parameters. Fully fix flange underside nodes, load atmosphere only, exclude mount, bore, floor top, gate and pump bores, floor passage and flange underside facing the cavity. Assert all classes represented. Run 12/8/6 mm, assert ≤1% finest change and λ₁ ≥3, and inspect current pressure, factor, history and note.
- **Failure regressions** use a demonstrated nonconvergent coarse schedule and an amplified pressure case still below floor after finer recheck. Require causal FAIL for each. Test exact thresholds, crossing and failed retry independently.
- **Gate integration** covers veto spies, mixed precedence, invalid/open/nonmanifold/self-intersecting solids, broken regression blocking acceptance, multiple cases, exploratory exemption, missing note, note contents and successful nomination. Preserve M1 CLI and fault tests.
- **Honesty** validates initial, failed, interrupted, exploratory and successful manifests, child links, pins, hashes, stage times, counts, reasons and limits. Remove an envelope, corrupt bounds, omit confidence and attempt historical evidence reuse. Assert non-PASS and no FINAL.

## 7. Implementation commits after approval

Each row is one coherent commit including its tests. Run affected tests and M1 regressions, inspect the staged diff and confirm a clean tree after each commit.

1. Extend provenance for M2 runs, linked artifacts and incomplete records.
2. Add staged toolchain verification and isolated wrapper execution.
3. Add solid validity, C3D10 extraction and boundary topology.
4. Add both deck writers and parsers with golden fixtures.
5. Add policy, refinement, credibility records and output audit.
6. Connect manifest-backed analyses and live Euler and static regressions.
7. Add fixture load case, convergence scan, margin recheck and bad variants.
8. Integrate gate API/CLI, nomination, precedence and note attachment.
9. Extend `docs/README.md` with runtime environment, wrapper, asset provenance and invocation. Run full pytest in the configured container and commit reviewed demonstration manifests and V&V note tied to the tested revision. Verify clean handoff.
