# M1 Handoff — RealityCAD

You are the implementing agent for RealityCAD. The complete specification is `DESIGN-BRIEF.md`
at the root of this workspace; read it fully if you have not. This handoff scopes milestone M1
(brief §11). M0 is complete — its code is in this tree and its tests are green.

## Working rules (non-negotiable)

1. **You are inside an isolated container.** `/workspace` is the only project that exists.
   Do not attempt to access paths outside `/workspace`. The OL-000-001 fixture has been
   copied in for you at `tests/fixtures/ol-000-001/` — read its `FIXTURE-README.md` first.
2. **Git discipline:** commit after every coherent unit of work; never leave the tree dirty
   across tasks. This repo has its own history; syncing back to the parent project is manual
   and review-gated by the operator.
3. **Do not alter `DESIGN-BRIEF.md`** or any ratified decision (D1–D7, §3).
4. **`docs/perf-budget.md` is binding** (fidelity-first principle): fidelity to physical
   reality outranks performance. No tolerance loosening, no non-conservative culling, no
   early termination on first FAIL, no silent approximation. Read it before writing any
   check-engine code.
5. **Sourcing discipline (§8):** every quantitative claim carries a real DOI / arXiv / vendor /
   primary reference. Never invent. Standards cited by number.
6. **Honesty (§13):** every gate report states what was *not* checked and why
   (`skipped[]` / `limits[]` in the manifest).
7. **Headless-first (D7):** API/CLI only. No GUI work until M6+.

## State at the start of M1 (what M0 delivered)

- `src/cad/kernel.py` — build123d STEP adapter (load/save, basic geometry access).
- `src/provenance/` — manifest writer with JSON-schema validation, atomic writes,
  "no run without a manifest" (ERROR record first, replaced after).
- `src/gate/` — `constraints.json` policy data, `check_zero.py` substance screen,
  `runner.py` orchestration, verdict precedence FAIL > REVIEW_REQUIRED > PASS.
- `src/catalog/digikey.py` — read-only client, mocked tests (live keys still unset; not M1).
- 36 passing tests; committed smoke manifest; `docs/README.md` setup instructions.

## M1 scope (brief §11: "interference/fit checks on the OpenFab assembly fixture +
provenance manifests live (D4 enforced from the first run)")

1. **Interference check engine.** Detect solid-solid interference between assembly parts.
   Structure per `docs/perf-budget.md` §2: conservative broad-phase (vectorized bounding
   boxes / spatial index) so exact OpenCASCADE checks run only on candidate pairs whose
   interference cannot be ruled out. Define and document explicit **contact semantics**:
   designed face-to-face seating (e.g., module flanges on the bed) is contact, not
   interference; state the tolerance you use and why. Findings must be causal: which pair,
   which bodies, overlap volume/extent, in bed coordinates (mm).
2. **Fit / seating checks.** Re-derive the OL-000-001 contract from the parametric source
   (`tests/fixtures/ol-000-001/source/fabmachine/`, contract in its `assembly.py` docstring
   and `FIXTURE-README.md`): module z-offsets seated on bed top (z = 0), bolt-pattern
   alignment (load-lock 8× M8, aligner 4× M6), wafer-transfer planes, and top-port access
   clearance for the vacuum modules (the track rail is atmospheric-path only).
   `reference/test_assembly.py` is the specification of which checks the upstream contract
   suite performs — re-implement RealityCAD-side, do not run it unmodified.
3. **Manifests live (D4).** Every interference/fit run emits a manifest through the existing
   provenance writer: input fixture path + content hash, RealityCAD version, checks run,
   findings, verdict, honest `skipped[]` and `limits[]`, and wall-clock timing per
   `docs/perf-budget.md` §3.2.
4. **Gate integration.** Wire the new checks into `src/gate/runner.py` behind the existing
   orchestration: check zero still runs first and vetoes; verdict precedence unchanged;
   a design with interference FAILs with causal findings, a clean assembly PASSes.
5. **Known-good / known-bad variants.** Generate at least one known-bad variant per
   `FIXTURE-README.md` guidance (prefer parametric regeneration from `AssemblyParams`
   over raw STEP transforms): e.g., a module offset to induce cross-module interference,
   and a seating error (module floating above or sunk into the bed). The gate must catch
   each with the right finding.
6. **Tests.** Every gate check is a test (§8): known-good → PASS; each known-bad variant →
   FAIL with the expected causal finding; contact semantics test (seated flange = no
   finding); manifest schema validation on every run's output.
7. **Docs.** Extend `docs/README.md` with how to run the interference/fit gate and how to
   regenerate variants.

## Performance rules for M1 (from `docs/perf-budget.md`, binding)

- OL-000-001 (26 parts) is the **correctness** fixture, not a performance test. No numeric
  speed budget yet; record timings in `limits[]` anyway.
- Profile before optimizing. Every optimization commit states the fidelity invariant it
  preserves, and the regression suite proves outputs are unchanged.
- If a hot path cannot be made fast without a fidelity loss, it stays slow. The fix is a
  better algorithm or a native port behind the adapter seams — never an approximation.

## Definition of done for M1

- `pip install -r requirements.txt && pytest` green **inside this container**
  (remember `LD_LIBRARY_PATH=.venv/native/usr/lib/x86_64-linux-gnu` for OCP — see
  `docs/README.md` and `scripts/cad_runtime.py`).
- Gate CLI on `machine_assembly.step` → PASS with a committed manifest; on each known-bad
  variant → FAIL with causal findings naming the offending pair(s).
- Manifest for every run; schema-valid; timings and skipped/limits recorded.
- Contact semantics documented (in code docstrings + `docs/README.md`).
- Everything committed with clear messages; tree clean at handoff.

## Out of scope for M1

- Solvers of any kind (CalculiX/OpenFOAM/Geant4/ngspice adapters) — M2.
- Interface-completeness model / failure-propagation graph — M3.
- Fault-injection harness — M4. FMI co-simulation — M5. Feedback generator — M6.
- Certification work (D3). Live Digi-Key keys (operator supplies later).

## Start

Read `DESIGN-BRIEF.md`, `docs/perf-budget.md`, and `tests/fixtures/ol-000-001/FIXTURE-README.md`,
then propose a concrete M1 plan (file layout, check semantics, test list, commit sequence)
**before writing code**. Wait for operator confirmation of the plan.