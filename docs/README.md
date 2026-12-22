# RealityCAD M0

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

## Scope of a pass

M0 skips assembly fit, interface completeness, coupled failures, solver
validation, device safety and live catalogue checks. Reports give the reason
for each omission. Novel failures remain possible. Process/device claims need
empirical recipe-DOE evidence. DIY buildability requires human review.
Critical paths still require physical build and test under D1.
