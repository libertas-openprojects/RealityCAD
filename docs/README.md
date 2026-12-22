# RealityCAD M0 and M1

Run from the repository root. The verified environment uses Python 3.11 on
Debian Bookworm amd64. Python pins are in [requirements.txt](../requirements.txt).
OpenCASCADE loads GL and X11 shared libraries even in headless mode.

## Install and test

```bash
python3 -m venv .venv
source .venv/bin/activate
mkdir -p .venv/tmp
export TMPDIR="$PWD/.venv/tmp"
# On minimal Bookworm amd64 with missing GL/X11, run these two lines.
python scripts/cad_runtime.py
export LD_LIBRARY_PATH="$PWD/.venv/native/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
pip install -r requirements.txt && pytest
```

The optional helper uses dpkg-deb and verifies package hashes from the
[Debian Bookworm amd64 index](https://deb.debian.org/debian/dists/bookworm/main/binary-amd64/Packages.xz)
against [local pins](../scripts/bookworm-amd64.sha256). It extracts into the
venv only. Repeat activation and exports in new shells. The suite runs offline
after installation. OpenCASCADE may print a parser diagnostic during the
deliberately malformed STEP test.

## Run the gate

```bash
python -m src.gate tests/fixtures/clean_design.json
python -m src.gate tests/fixtures/prohibited_hf.json
```

The first command should pass the declaration check and synthetic STEP
round-trip. The second should reject HF before CAD and exit with status 1.

| Exit | Verdict | Meaning |
| --- | --- | --- |
| 0 | PASS | Only the listed checks passed |
| 1 | FAIL | A policy or geometry check failed |
| 2 | REVIEW_REQUIRED | A restriction needs human review |
| 3 | ERROR | Input, execution or persistence failed |

Use `--output DIR` to change the default `manifests/runs/`. The Python API
`src.gate.runner.run(design_path, output)` returns the manifest path and report.
The writer creates an incomplete ERROR record before checks, then replaces it
atomically. If storage is unavailable, the gate cannot issue a pass.
See the [real M0 smoke record](../manifests/d17ef2c4-f83f-4e81-a03d-6c20ac4ab0b7.json)
and [schema](../src/provenance/schema.json).

## Design declarations

Start with the [clean fixture](../tests/fixtures/clean_design.json).
Supply a nonempty design_version, substances and processes as arrays of
individual names, a boolean planar flag and metal_method (`none` for no
metal processing or `lift-off`). Declare `exhaust` as `dry-vented` when
required. Optional box_mm gives the synthetic box dimensions in millimetres.
The geometry check compares STEP dimensions and volume against those inputs
and their product using [math.isclose](https://docs.python.org/3.11/library/math.html#math.isclose).

[Policy data](../src/gate/constraints.json) implements the process rules in
[the design brief, §10](../DESIGN-BRIEF.md). Names match whole aliases after
Unicode normalization, case folding and removal of spaces, hyphens and
underscores. Free text, mixtures, omissions and unlisted synonyms can evade
screening. A declaration cannot verify the actual contents or exhaust setup.
Hydrogen and silane trigger review. No automatic authorization is inferred.

## Catalogue

`src.catalog.digikey.DigiKey().search(mpn)` reads DIGIKEY_CLIENT_ID and
DIGIKEY_CLIENT_SECRET from the environment. Keep them out of designs and Git.
The client uses [two-legged OAuth](https://developer.digikey.com/tutorials-and-resources/oauth-20-2-legged-flow)
and [Product Information v4 KeywordSearch](https://developer.digikey.com/products/product-information-v4/productsearch/keywordsearch).
Both use POST. Neither places orders. Results contain exact MPN matches from
the first page, product stock and US/USD standard price breaks per SKU.
An empty list cannot establish nonexistence. Tests use synthetic responses.
Live credentials and vendor data remain unverified.

## Scope of an M0 pass

M0 skips assembly fit, interface completeness, coupled failures, solver
validation, device safety and live catalogue checks. Reports give the reason
for each omission. Novel failures remain possible. Process/device claims need
empirical recipe-DOE evidence. DIY buildability requires human review.
Critical paths still require physical build and test under D1.

## M1 assembly gate

Use the installation and shell exports above. Run from the repository root.
The contract uses the operator-supplied [OL-000-001 fixture](../tests/fixtures/ol-000-001/FIXTURE-README.md)
and the pinned build123d adapter.

```bash
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step --contract ol-000-001
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step --declarations tests/fixtures/prohibited_hf.json
```

The first command should PASS. The second should FAIL at check zero with
exit status 1 before loading CAD. STEP and STP inputs default to OL-000-001.
The Python equivalent is `src.gate.runner.run(path, contract="ol-000-001", declarations=sidecar)`.
The existing JSON-only workflow is still available. Newly created gate
records use the M1 schema. The writer also validates archived M0 records.

Without a sidecar the gate assumes a geometry-only fixture with no declared
process operations. The manifest flags the missing material inventory.
Supply the M0 declaration JSON via `--declarations` for substance screening.
The STEP provides geometry, so the gate ignores any sidecar box dimensions.

### Identity and scope

The [exporter](../tests/fixtures/ol-000-001/source/fabmachine/export.py)
writes generic product names. Preserve its part order. The loader checks
the nominal BOM length, validity, solid counts, volumes and face counts.
Identical repeated parts retain exporter order. This fixture-specific
mapping cannot resolve arbitrary reordered or redesigned assemblies.
The [baseline manifest](../manifests/8f6bcae6-c6df-43cc-973d-04a667903487.json)
records 26 parts and 30 solids, including the multi-solid lamp head.
Body indices start at zero within each part.

### Contact and fit

[Contract constants](../src/gate/contracts/ol_000_001.py) cite the
[upstream assertions](../tests/fixtures/ol-000-001/reference/test_assembly.py)
by test name and line. The broad-phase discards only disjoint conservative
bounds. Touching bounds reach the exact OpenCASCADE Boolean. This includes
same-module pairs. Face, edge and point contact with zero common volume
is allowed, including flange seating. Positive common volumes below
1e-6 mm³ are reported under results.residuals. At or above that threshold
the pair fails (test_no_cross_module_interference, line 124). Unresolved
intersections prevent a pass. Inspect findings for body indices, overlap
volume and intersection bounds and extents in bed coordinates.

Seating, envelope, gap and transfer checks use 0.01 mm from
test_modules_seated_on_bed (lines 84, 87–88), test_bed_envelope_contains_modules
(lines 96–99), test_module_gaps_meet_clearance (line 111) and
test_transfer_planes_match_placed_geometry (lines 163–174). The RIE door
plane uses the plate face below the inlet. Mounting probes extend through
the bed and mating plate with radius reduced by 0.5 mm per
test_bed_mount_holes_match_modules (lines 139–141 and 151–153). These
check the nominal clear path. They do not measure threaded engagement
or prove exact coaxiality. The plain RIE flange has no bolt pattern.
The atmospheric track corridor, vacuum access columns and aligner
exposure column use the nominal contract envelopes and upstream owner
exclusions. No dynamic robot motion or physical tolerance stack is modeled.

### Regenerate and check faults

```bash
python -m scripts.generate_m1_variants
for file in build/m1/*.step; do
    python -m src.gate "$file"
done
pytest -q tests/regression/test_ol_000_001.py
```

Every generated STEP should exit 1. Run the loop without shell exit-on-error
or use the regression test to assert the expected causes. The generator
writes its own export records to `build/m1/generation/`. Gate reports
default to `manifests/runs/`. Both directories are ignored by Git.
The [recipes](../tests/fixtures/ol-000-001/variants/recipes.json) specify
how each fault is created before export.

| Fault | Generation | Expected evidence |
| --- | --- | --- |
| cross_module_interference | Change AssemblyParams.rie_x | Load-lock chamber intersects RIE vessel and gap fails |
| floating_module | Translate regenerated RIE upward | Positive seating error |
| sunk_module | Translate regenerated RIE downward | Bed intersection and negative seating error |
| misaligned_mount | Translate load-lock while retaining bed | Blocked mounting probes |
| blocked_access | Translate rail into access volume | Rail blocks RIE access, with incidental collisions also reported |

The CLI prints a summary and manifest path. Read the manifest for
structured findings, measurement assumptions, content hashes, checks,
counts and wall times through evaluation before the final write. Timings
are observations under the [performance budget](perf-budget.md).
M1 still skips system coupling, solvers, physical safety validation and
live catalogue lookup. Critical paths require physical build and test.
