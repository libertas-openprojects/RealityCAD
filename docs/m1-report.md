# RealityCAD M1 completion report

**OL-000-001 passed the static assembly gate.** The gate rejected every
generated fault for its expected cause. This report covers implementation
through `fcd4bf8`. The [baseline manifest](../manifests/8f6bcae6-c6df-43cc-973d-04a667903487.json)
records the executable revision `b10c25d`. The following commit added that
manifest and the operator guide.

## What changed

- **Assembly import.** The [loader](../src/cad/assembly.py) maps generic
  STEP labels to the fixture exporter's ordered parts. It checks BOM length,
  validity, solid counts, volumes and face counts. It preserves individual
  solids within compound parts so findings can identify the exact bodies.
- **Interference.** The [engine](../src/cad/interference.py) discards only
  pairs with disjoint conservative bounding boxes. OpenCASCADE intersects
  every remaining pair, including pairs within a module. Findings give
  both part names, body indices, overlap volume, bounds and extents in
  bed coordinates. Independent checks continue after a failure.
- **Contact.** Zero-volume face, edge and point contact is permitted.
  Positive intersections below 1e-6 mm³ are recorded as residuals. An
  intersection at or above that threshold fails. The threshold comes from
  [test_no_cross_module_interference, line 144](../tests/fixtures/ol-000-001/reference/test_assembly.py#L144).
  No internal pair exemptions were needed for the baseline.
- **Fit and access.** The [contract](../src/gate/contracts/ol_000_001.py)
  derives the transfer planes from module parameters and checks the actual
  STEP surfaces. It checks bed seating, overhang, adjacent gaps, mounting
  paths, the atmospheric rail corridor, vacuum top ports and aligner
  exposure volume. It measures the RIE door plate below the gas inlet.
  Numerical thresholds cite the upstream test names and assertion lines.
- **Gate and provenance.** The [runner](../src/gate/runner.py) accepts STEP
  and optional process declarations while retaining the JSON workflow.
  Check zero can veto CAD work. The [run recorder](../src/provenance/run.py)
  writes an initial ERROR record, then atomically replaces it with the
  validated outcome. It captures hashes, software versions, revision,
  measured quantities, findings, counts, wall times and limitations.
  Archived M0 manifests remain readable.

## Acceptance evidence

The pinned installation succeeded. The original pytest run passed 57 tests
as recorded in the workspace log `.venv/m1-tests.log`. The upstream
reference suite was excluded from discovery. RealityCAD's
[interference regressions](../tests/test_interference.py) compared the
conservative and exhaustive paths on the supplied STEP and synthetic solids.

The [baseline run](../manifests/8f6bcae6-c6df-43cc-973d-04a667903487.json)
loaded 26 parts containing 30 solids. Of 435 body pairs, 394 had disjoint
bounds. All 41 remaining pairs completed exact intersection checks. The
gate also recorded 114 dimensional comparisons and 102 clearance probes.
The measured wall time was about 1.48 seconds before the final manifest
write. The [performance budget](perf-budget.md) treats this fixture as a
correctness check and sets no speed target for it.

### Fault results

The [recipes](../tests/fixtures/ol-000-001/variants/recipes.json) recorded
the generation method before export. The collision uses the exposed
[AssemblyParams.rie_x field](../tests/fixtures/ol-000-001/source/fabmachine/params.py#L296).
The other recipes apply rigid translations after parametric regeneration.

| Variant | Change | Observed cause of FAIL |
| --- | --- | --- |
| cross_module_interference | Move RIE toward the load-lock parametrically | The load-lock chamber intersected the RIE vessel and the module gap fell below the contract minimum. |
| floating_module | Raise the RIE | The vessel sat above the bed and transfer planes shifted upward. |
| sunk_module | Lower the RIE | The vessel penetrated the bed and the seating deviation was negative. |
| misaligned_mount | Shift the load-lock while retaining the bed | The chamber obstructed the nominal bolt paths. |
| blocked_access | Translate the rail into the access volume | The rail blocked both vacuum ports and the exposure column. The gate also reported microscope collisions. |

The [CLI regression suite](../tests/regression/test_ol_000_001.py) checks
the expected causes, completion of candidate intersections and continued
execution through access checks. The [gate tests](../tests/test_gate_m1.py)
cover the baseline, HF veto, missing STEP and an incomplete geometry check.
The acceptance run validated the baseline and variant manifests and
recomputed the recorded input hashes.

## Reproduce the checks

Use the [setup instructions](README.md) from the repository root, including
the native library environment. Then run

```bash
pip install -r requirements.txt && pytest
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step --contract ol-000-001
python -m scripts.generate_m1_variants
python -m src.gate build/m1/cross_module_interference.step
```

The last command should exit with status 1. Generated STEP files and export
records live under `build/m1/`. The CLI prints each manifest path. Routine
runs go to `manifests/runs/`. These outputs and the local pytest log are
untracked. The baseline manifest, generator, recipes and tests are committed.

## Limits of the result

- Generic STEP labels require exporter order. Identical bodies cannot be
  distinguished by shape alone. Arbitrarily reordered or redesigned
  assemblies need an independent identity mapping.
- A bare STEP supplies no verified material inventory. The baseline assumed
  a geometry-only fixture. Supply process declarations for substance screening.
- Mounting probes establish clearance along nominal paths. Thread engagement,
  exact coaxiality, manufacturing variation and dynamic robot motion remain
  unverified because the contract evaluates static nominal geometry.
- M1 has no solver, integrated systems model, live catalogue credentials or
  empirical process evidence. It cannot establish physical safety, process
  performance or DIY buildability. Novel failures may escape screening.
  Expert review and physical testing remain necessary for critical paths
  under [D1 and §13](../DESIGN-BRIEF.md).

## Implementation history

| Commit | Change |
| --- | --- |
| `71e8a53` | Isolate upstream reference tests |
| `f09a1df` | Add versioned and timed provenance |
| `632aea3` | Identify STEP parts and solids |
| `4af108a` | Add conservative filtering and exact intersections |
| `a9ba8d5` | Check seating, mounting and envelope |
| `f444039` | Check transfer planes and access |
| `3734dcb` | Integrate the assembly gate and aggregate findings |
| `b10c25d` | Generate and test controlled faults |
| `fcd4bf8` | Document operation and commit the baseline manifest |
