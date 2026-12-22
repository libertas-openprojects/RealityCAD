# M0 Handoff — RealityCAD

You are the implementing agent for RealityCAD. The complete specification is `DESIGN-BRIEF.md`
at the root of this workspace. Read it fully before writing any code; it is the single source
of truth. This handoff resolves its open questions and scopes the first milestone.

## Working rules (non-negotiable)

1. **You are inside an isolated container.** `/workspace` is the only project that exists.
   Do not attempt to access paths outside `/workspace` — they do not exist here. The
   OpenFab assets referenced in brief §9 live at unreachable host paths; the operator
   copies any needed fixtures into `tests/fixtures/` before M1. Do not try to use them.
2. **Git discipline:** commit after every coherent unit of work; never leave the tree dirty
   across tasks. This repo has its own history; syncing back to the parent project is manual
   and review-gated by the operator.
3. **Do not alter `DESIGN-BRIEF.md`** or any ratified decision (D1–D7, §3).
4. **Sourcing discipline (§8):** every quantitative claim carries a real DOI / arXiv / vendor /
   primary reference. Never invent. Standards cited by number.
5. **Honesty (§13):** every gate report states what was *not* checked and why.
6. **Headless-first (D7):** API/CLI only. No GUI work until M6+.

## Resolved open questions (§12) — settled, do not re-litigate

- **Q1 — CAD stack:** build123d (Python, sits on OpenCASCADE), installed via pip. Extend, don't
  fork. Raw OpenCASCADE only if a hot path demands it (unlikely at personal scale).
- **Q2 — Solver pinning:** deferred — M0 has no solvers. Use a pinned `requirements.txt` + venv
  for Python deps now; revisit container/nix/conda strategy at M2 when solvers arrive.
- **Q3 — Interface representation:** typed interface graph first (edges typed by domain:
  mechanical/electrical/fluidic/thermal/optical/vacuum). Ontology only if the graph proves too flat.
- **Q4 — Headless:** confirmed. No GUI until M6+.
- **Q5 — TCAD-gap substitute:** yes — the validation layer carries an explicit
  "empirically validated via recipe-DOE" claim type (honest label for §6's crux gap).
- **Q6 — Repo placement:** settled — RealityCAD lives under the OpenFab project. *This copy is
  your entire world*; treat it as the canonical RealityCAD tree.
- **Q7 — Language:** Python-first throughout. C++ only if a hot path demands it.

## M0 scope (brief §11)

1. **CAD kernel:** install build123d; write the `src/cad/` adapter skeleton — load/save STEP,
   basic geometry access — with a smoke test.
2. **Read-only parts catalogue (one API):** Digi-Key client in `src/catalog/` — search by
   manufacturer part number, stock, price. **Read-only.** Credentials come from env vars
   (`DIGIKEY_CLIENT_ID` / `DIGIKEY_CLIENT_SECRET`, not yet set): build the client now against
   mocked responses; live keys arrive later from the operator. No write endpoints, no ordering.
3. **Provenance manifest writer (D4, §5.6):** minimum schema — inputs, model version, solver
   versions (none yet at M0), assumptions, results, gate verdict. Emit the first real manifest
   for the M0 smoke run. No run without a manifest, ever (§8).
4. **Gate skeleton + check zero (`src/gate/`):** orchestration stub for the §5 data flow with a
   check-zero substance gate: encode the ratified process constraints from brief §10 as a
   machine-readable prohibited/restricted-substance list (data file, not hardcoded logic);
   a design specifying a prohibited substance must fail at check zero, before any simulation.
5. **Tests:** pytest suite covering 1–4. Every gate check is a test (§8). Include one fixture
   test: a sample design specifying a prohibited substance is rejected at check zero.
6. **Docs:** `docs/README.md` — how to install, run tests, run the smoke gate.

## Definition of done for M0

- `pip install -r requirements.txt && pytest` green **inside this container**.
- Catalogue client passes mock tests; live API stubbed pending keys.
- Manifest writer produces a valid manifest for the smoke run.
- Check zero rejects the prohibited-substance fixture and passes a clean one.
- Everything committed with clear messages; tree clean at handoff.

## Out of scope for M0

- Solvers of any kind (CalculiX/OpenFOAM/Geant4/ngspice adapters) — M2+.
- Interference/fit checks against the OL-000-001 assembly — M1 (fixture not yet present).
- FMI co-simulation — M5. Feedback generator — M6.
- Any certification work (D3).

## Start

Read `DESIGN-BRIEF.md` in full, then propose a concrete M0 plan (file layout, test list,
commit sequence) **before writing code**. Wait for operator confirmation of the plan.