# RealityCAD M1 implementation plan

**Status** — Proposed for operator confirmation. Implementation has not started.

M1 adds headless assembly interference and fit checks to the M0 gate. The
[design brief](../DESIGN-BRIEF.md), [M1 handoff](m1-handoff.md) and
[performance budget](perf-budget.md) govern this work. Physical testing remains
the final arbiter on critical paths under D1.

## Fixture and identity

Read the [fixture guide](../tests/fixtures/ol-000-001/FIXTURE-README.md)
before working with the [supplied STEP](../tests/fixtures/ol-000-001/machine_assembly.step).
Measure the imported geometry in bed coordinates, in millimetres. Derive
expectations from the [assembly contract](../tests/fixtures/ol-000-001/source/fabmachine/assembly.py)
and [parameters](../tests/fixtures/ol-000-001/source/fabmachine/params.py).
Use the [upstream tests](../tests/fixtures/ol-000-001/reference/test_assembly.py)
as a specification. Exclude their directory from pytest discovery and leave
the supplied fixture unchanged.

The STEP product names are generic COMPOUND labels. The
[exporter](../tests/fixtures/ol-000-001/source/fabmachine/export.py) uses the
ordered parts dictionary. Validate the correspondence between imported bodies
and canonical names against the source BOM and geometry before assigning
findings. Missing, ambiguous or invalid bodies prevent a pass. Preserve body
indices, module membership and bed-coordinate bounds.

## Proposed file layout

| Path | Responsibility |
| --- | --- |
| `src/cad/kernel.py` | Extend the existing build123d adapter |
| `src/cad/assembly.py` | Import named assembly bodies and validate identity |
| `src/cad/interference.py` | Conservative candidate selection and exact solid intersections |
| `src/cad/fit.py` | Generic seating, alignment and clearance primitives |
| `src/gate/contracts/ol_000_001.py` | Fixture-specific expectations and checks |
| `src/gate/models.py`, `runner.py`, `__main__.py` | Assembly inputs, structured findings, orchestration and CLI |
| `src/provenance/manifest.py`, `schema.json` | M1 provenance and M0 compatibility |
| `scripts/generate_m1_variants.py` | Reproducible parametric fault generation |
| `tests/fixtures/ol-000-001/variants/recipes.json` | Versioned perturbations, separate from supplied files |
| `manifests/<run_id>.json` | Verified baseline run |
| `docs/README.md` | Operator instructions, contact semantics and regeneration |

## Interference and contact

Use conservative axis-aligned bounds and a vectorized NumPy broad-phase.
Discard a pair only when its bounds prove separation. Keep touching bounds.
Run exact OpenCASCADE solid intersections on every candidate in deterministic
order. Compare the findings against exhaustive exact checking in tests.

Initially evaluate all pairs. The upstream assembly suite excludes internal
module pairs because separate suites cover them. Investigate and report any
intentional internal overlaps before introducing exemptions.

Use the [upstream interference, seating and clearance assertions](../tests/fixtures/ol-000-001/reference/test_assembly.py)
as the source of the following numerical thresholds. They describe the
fixture contract and carry no independent manufacturing tolerance claim.

| Measured condition | Gate treatment |
| --- | --- |
| Disjoint solids | Clear |
| Face, edge or point contact with zero common volume | Permitted contact, including flange seating |
| Positive common volume below 1e-6 mm³ | Record the residual within upstream numerical tolerance |
| Common volume at least 1e-6 mm³ | FAIL for interference |
| Absolute seating deviation above 0.01 mm | FAIL for seating |
| Unusable geometry or Boolean failure | Record an unresolved check and prevent PASS |

Include the check identifier, both canonical part names and body indices,
module membership, common volume, intersection bounds and extents along each
bed axis, threshold, source and causal explanation. For fit findings include
the affected interface, expected and measured values and signed deviation.
Document the semantics in code docstrings and the operator guide.

## OL-000-001 fit contract

The [fixture guide](../tests/fixtures/ol-000-001/FIXTURE-README.md),
[assembly source](../tests/fixtures/ol-000-001/source/fabmachine/assembly.py)
and [reference assertions](../tests/fixtures/ol-000-001/reference/test_assembly.py)
define the following checks.

- Verify valid positive-volume solids and the complete 26-part BOM.
- Check bed top at z = 0, underside and thickness. Derive module Z offsets
  and measure the actual mounting undersides against the bed top.
- Check X/Y bed containment and adjacent module footprint gaps.
- Verify bed through-holes and alignment with the load-lock 8 × M8 bolt
  circle and aligner 4 × M6 base pattern. Check plain RIE flange seating
  without inventing a bolt pattern.
- Re-derive all seven transfer planes and verify placed surfaces and stack
  ordering, including both sides of the RIE door seat.
- Check the atmospheric rail corridor against module geometry. Test the
  load-lock gate and RIE door access columns against foreign hardware.
  Check the aligner exposure volume for foreign intrusions.
- Include upstream mass sanity and STEP round-trip checks as supporting
  regressions. Drawing generation remains out of scope.

## Gate and provenance

Preserve the M0 JSON workflow. Proposed commands from the repository root are

```bash
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step --contract ol-000-001
python -m scripts.generate_m1_variants
```

Create the initial ERROR manifest before checks. Run check zero first and
honor its veto. Record the fixture declaration context explicitly. STEP alone
cannot establish chemical inventory. Identify undeclared materials and
processes as unverified. After ingestion, complete every independent geometry
check and aggregate findings, even after a failure. Preserve FAIL over
REVIEW_REQUIRED over PASS. Explain every skipped or incomplete check.

Extend the existing atomic writer and schema with the fixture path and
SHA-256 digest, contract and source hashes, RealityCAD version and Git
revision, dependency and kernel versions, checks, findings, tolerances,
sources and verdict. Record total and per-stage wall time using a monotonic
clock. Include pair totals, culled pairs, exact candidates and completed
checks. Put timing and counts in limits alongside structured measurements.
Validate every gate output, including rejection and error paths.

Follow [performance budget §§1–3](perf-budget.md). Profile before optimizing.
Require each optimization commit to describe its fidelity invariant and
demonstrate unchanged outputs in regression tests. No speed target applies
to this correctness fixture. Preserve exact checks even when expensive.

## Fault variants

Derive perturbations from fixture dimensions and record them in the recipes.
Regenerate from AssemblyParams. The source derives Z offsets internally, so
apply controlled rigid translations to regenerated module parts before STEP
export for seating faults. Preserve the supplied STEP.

| Recipe | Perturbation | Expected evidence |
| --- | --- | --- |
| cross_module_interference | Move RIE toward load-lock through AssemblyParams | Named interfering bodies and clearance failure |
| floating_module | Raise RIE above bed | Positive seating deviation |
| sunk_module | Lower RIE into bed | Negative seating deviation and RIE–bed interference |
| misaligned_mount | Shift mounted module while retaining bed | Bolt-pattern misalignment |
| blocked_access | Obstruct a top-port envelope | Named access blocker |

Run the full STEP CLI on the baseline and generated variants. Verify the
expected causes as well as the verdicts.

## Test plan

| File | Coverage |
| --- | --- |
| `tests/test_assembly.py` | Import, part mapping, BOM, missing or invalid bodies, round-trip fidelity |
| `tests/test_interference.py` | Separation, face/edge/point contact, penetration, containment, threshold boundaries, deterministic ordering, exhaustive equivalence |
| `tests/test_fit.py` | Seating, mounting, through-holes, envelope, transfer planes and access |
| `tests/test_gate_m1.py` | CLI, check-zero veto, aggregate failures, incomplete geometry, M0 compatibility |
| `tests/test_provenance_m1.py` | Schema, hashes, versions, timings, counts, skipped checks and persistence failures |
| `tests/regression/test_ol_000_001.py` | Canonical PASS, seated flange contact and causal variant failures |

## Proposed implementation commits

1. `chore(test): isolate upstream fixture references from pytest discovery`
2. `feat(provenance): add M1 versioning, timing and assembly run records`
3. `feat(cad): load and identify OL-000-001 STEP assembly bodies`
4. `feat(cad): add conservative broad-phase and exact solid interference checks`
5. `feat(cad): implement seating, mounting and envelope contract checks`
6. `feat(cad): validate transfer planes and access clearance envelopes`
7. `feat(gate): integrate assembly checks and aggregate causal findings`
8. `test(regression): generate and verify OL-000-001 fault variants`
9. `docs: document M1 gate and commit verified assembly manifest`

Test each coherent unit and leave the tree clean before proceeding.

## Acceptance

Use the [documented venv and native library environment](README.md).
Verify `pip install -r requirements.txt && pytest` including M0 regressions.
Confirm the supplied STEP passes, all generated faults fail for the expected
reasons, and designed seating produces no interference. Validate every
manifest and commit the measured baseline. Confirm the brief, performance
budget and supplied fixture files remain unchanged and Git is clean.

Solvers, interface completeness, failure propagation, the general fault
injection harness, FMI, feedback generation, GUI, certification and live
Digi-Key access remain outside M1.
