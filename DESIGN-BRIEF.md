# RealityCAD — Design Brief & Build Skeleton

**Status:** ratified design, not yet built. This document is the complete context handoff for the
implementing agent. It is self-contained: everything decided so far, every constraint, every open
question. Ratified decisions (D1–D7) are binding; open questions (Q1–Q7) are yours to resolve with
the user, not to silently decide.

**Owner:** single user (home-fab semiconductor machine designer). **First customer:** the OpenFab
project's agentic CAD engineering pipeline — RealityCAD is the automated quality gate that runs
before a human expert reviews an agent-produced machine design.

---

## 1. What RealityCAD is

A personal parametric CAD application with integrated simulation and a parts catalogue, whose
**primary job is to be an automated aggregate-failure gate** for designs produced by an LLM design
agent. The gate catches system-level failures the agent cannot see (because the agent optimizes
parts locally without global context), and returns **causal** feedback ("X → Y → Z, here's why")
so the agent can iterate. Human use is secondary; human expert review remains for the personal
signoff before anything gets built.

**What it is not:**

- Not a certification/compliance product (deferred — see D6).
- Not a "simulate every factor of reality" system — that is a category error. The goal is
  **fit-for-purpose simulation**: quantified confidence within a stated envelope, per regime
  (D5).
- Not a new physics solver project. RealityCAD **orchestrates existing open solvers** via adapters;
  it never writes new solvers.
- Not a replacement for the physical build on critical paths (D1).

## 2. The problem it solves

An LLM agent designing a machine part-by-part produces designs where each part is locally
optimal and the *system* is broken: physical interfaces that don't exist in the agent's model,
EMI coupling between domains it simulated separately, resonant mode combinations, failure
propagation paths, parts that don't exist or cost 100× the budget. Without a gate, the human
expert reviewer faces a **sea of problems** instead of a **needle in a haystack** — reviewing
agent output is slower and more error-prone than designing from scratch.

RealityCAD compresses that review: it runs the aggregate checks mechanically, fixes the obvious
failures before a human ever looks, and hands the expert a design that has already survived
system-level screening — plus a provenance trail of what was checked and how.

## 3. Ratified decisions (binding)

- **D1 — Gate policy: penultimate.** RealityCAD validates; the **physical build/test is the final
  arbiter** for anything fabricated. Expert review sits before the build as a personal check.
  RealityCAD misses are recoverable (the build catches them); that is the structural backstop for
  the unknown-unknowns limit (§7).
- **D2 — Gate split within D1 (recommended operating refinement).** Geometry, fits, clearances,
  assembly interference: deterministic and fully simulatable — RealityCAD + expert may be the
  final word. Critical physical paths (vacuum integrity, HV containment, thermal paths, anything
  where a miss is dangerous or unrecoverable): penultimate — the build is the judge; RealityCAD
  only makes the judge's verdict cheaper to reach. Rule: **gate authority proportional to trust
  in the simulation for that regime.**
- **D3 — Branch strategy (future).** RealityCAD **Latest** (built now; fast-moving; uncertified)
  and, only if/when adoption + certification pressure exists, RealityCAD **Certified** — a frozen,
  audited lineage pinned to a specific Latest commit. No certification work now.
- **D4 — Provenance from day one.** Every simulation run writes a manifest alongside its output:
  inputs, model version, solver version(s), assumptions, results, gate verdict. Cheap now;
  ~80% of what a future certification body would ask for; **prerequisite for D3** — Certified
  cannot be derived from a Latest that kept no trail.
- **D5 — Fit-for-purpose, not total simulation.** Validation is per-regime, credibility-scored
  (NASA-STD-7009-style as a *quality aid*, not a compliance requirement). Built real things
  calibrate trust; simulation compresses iteration but never eliminates physical builds.
- **D6 — Legal/certification deferred.** Single user, no third parties harmed by the tool itself:
  no DO-160/ARP4761/FDA-style software qualification applies to *using* it. Caveat honored:
  scoping the software does not scope the *activity* — real regulations (electrical codes, laser/
  radiation rules, zoning) still apply to what the user builds, and RealityCAD models those
  constraints but cannot waive them.
- **D7 — Headless-first.** The primary consumer of the gate is the design agent, so RealityCAD is
  built as an API/CLI-first system; GUI comes later (or never). See Q4.

## 4. The three-layer pipeline

```
Layer 1 — DESIGN AGENT (a stronger model; e.g. frontier-class LLM)
    does the design work: local synthesis/optimization of parts.
        │  submits design (CAD model + intent + constraints)
        ▼
Layer 2 — REALITYCAD  (this project)
    the AGGREGATE GATE: models system interactions, runs fit-for-purpose
    simulation + catalogue + validation checks, returns causal feedback.
    The differentiator is the systems layer (§5.3), not solver count.
        │  gate verdict + provenance manifests
        ▼
Layer 3 — HUMAN EXPERT (personal check, outside reviewer)
    independent review "on the merits" — sees constraints and results,
    not the design rationale (unbiased judge). Signs off before build.
        │
        ▼
    PHYSICAL BUILD / TEST — the final arbiter (D1). Never removed from
    critical paths; the backstop for everything the gate missed.
```

## 5. System architecture

Eight components. Build order is the milestone plan in §11.

### 5.1 CAD front-end
Parametric B-rep kernel: **OpenCASCADE** (LGPL — fine for personal use; revisit licensing only if
D3 ever happens). Assembly tree, constraint handling for fits/clearances, interference detection.
**Existing head start:** OpenFab HomeFab already runs a parametric **build123d** machine model
(with a FreeCAD viewer and a pytest/trimesh/manifold3d validation suite — 65/65 green, including
the full-machine assembly OL-000-001). Decision point: extend that stack or start from raw
OpenCASCADE (Q1). trimesh + manifold3d already provide watertight/manifold validity checking.

### 5.2 Simulation adapter layer
One adapter per solver, normalized input/output schema, version-pinned (D4 manifests record the
pin). Candidate set:

| Domain | Solver | Status |
|---|---|---|
| Structural / thermal FEM | **CalculiX ccx 2.24** | **already built locally** for OpenFab (`OpenFab/tools/ccx`), with a proven build recipe (micromamba env, SPOOLES/ARPACK from conda-forge, tarball layout gotcha documented) |
| Fluid / vacuum flow | OpenFOAM | open, mature |
| Radiation / X-ray shielding | Geant4 | open; supports the HV-containment and bremsstrahlung checks |
| Circuit-level | ngspice (or Xyce) | open; analog/mixed-signal sanity |
| Systems / multi-domain co-simulation | **OpenModelica via FMI/FMU** | the orchestration backbone (§5.3) |

Adapters are thin: write inputs, invoke solver, parse outputs, stamp provenance. No solver is
modified.

### 5.3 Systems modeling layer — THE DIFFERENTIATOR
This is where RealityCAD earns its name. Individual-part physics is commodity; **system
interactions** are the failure class the gate exists for:

- **Interface-completeness model:** top-down enumeration of every physical interface between
  parts (mechanical, electrical, fluidic, thermal, optical, vacuum). Any interface present in the
  assembly but absent from the agent's model, or present in simulation but not in reality (or
  vice versa), is a gate failure. This is the structural complement to the red team (§7).
- **Failure-propagation graph:** FMEA/FTA-style engine over the interface graph — what happens
  when component X fails, which paths carry the failure, what the top event is.
- **Mode/state combination checker:** enumerate operating modes (power states, motion states,
  maintenance states, fault states) and check combinations the agent never simulated
  (e.g., vacuum pump off + chamber pressurized + robot mid-transfer).
- **Cross-domain coupling via FMI/FMU co-simulation:** EMI/regulatory coupling (DO-160, ISO
  11452, CISPR classes) is the exact "aggregate failure" domain-crossing case. Tractable through
  orchestration with **reduced-order coupling models** — never monolithic full-wave EM of
  everything. The difficulty is coupling, not any single solver.

### 5.4 Validation layer (V&V-lite)
Per-regime credibility scoring modeled on NASA-STD-7009 (as quality aid, D5): what was validated
against what, correlation status, uncertainty envelope on every output. Correlation against
measured data when available (OpenFab's empirical recipe-DOE results feed here). Outputs carry
an explicit confidence statement — a number without an envelope is a gate failure in itself.

### 5.5 Parts catalogue service
Live pricing/availability via **Digi-Key / Mouser / Newark APIs** (Octopart/Altium aggregated
this before; direct APIs are the durable path). Hard parts: part-number normalization and
maintenance, not software. Gate uses: does the specified part exist, is it in stock, what's the
price, what are the approved substitutes (substitution graph — matters because OpenFab's whole
design philosophy is chemical/material substitution cascades).

### 5.6 Provenance service (D4)
Manifest writer. Minimum schema per run:

```json
{
  "run_id": "...", "timestamp": "...", "design_version": "...",
  "inputs": {"model_files": [...], "parameters": {...}},
  "solvers": [{"name": "calculix", "version": "2.24", "pin": "..."}],
  "assumptions": ["..."],
  "results": {"quantities": {...}, "uncertainty": {...}},
  "gate": {"verdict": "...", "checks_run": [...], "failures": [...]}
}
```

Every run — including failed ones. This is the seed of the Certified lineage (D3) and the
correlation dataset (§5.4).

### 5.7 Red-team / fault-injection interface
Harness that lets an adversarial process inject documented/plausible faults into existing models
and observe whether the gate catches them (§7). Output: a **failure regression suite** — every
fault the gate once missed becomes a permanent test.

### 5.8 Feedback generator
Turns gate failures into **causal, actionable** feedback for the design agent: not "check #47
failed" but "interface I12 (chamber flange ↔ robot arm) has no clearance model in state M3
(pump-down + transfer); predicted interference 2.1 mm at worst-case stackup; suggested fixes:
A/B/C with consequences." This is what makes the agent-iterate loop work instead of dead-ending.

### Data flow (the gate loop)

```
agent design → geometry validity → interface completeness → per-domain simulation
→ systems checks (coupling, mode combinations, failure propagation)
→ validation scoring → catalogue cross-check (exists? price? substitutes?)
→ verdict + causal feedback + provenance manifests → (pass) expert review → build
```

## 6. Validation dimensions & the honest landscape

What is well-served by existing tooling vs. what is a genuine gap:

| Dimension | Status | Tools | Gap / substitute |
|---|---|---|---|
| Machine geometry, mechanical, thermal, vacuum | ✅ well-served | OpenCASCADE/build123d, CalculiX, OpenFOAM | none material |
| Circuit-level | ✅ well-served | ngspice, LTspice, Xyce | none material |
| **Semiconductor process + device (TCAD)** | ❌ **no mature open source — the crux gap** | — | **empirical recipe-DOE on test wafers** (OpenFab deepdive C5/C6 method). RealityCAD must label TCAD-dependent claims "empirically validated," never "simulated." |
| Safety | not a software problem | Geant4 assists radiation/X-ray modeling | documented analysis against standards (human work) |
| EMI / cross-domain coupling | ⚠️ tractable via orchestration | FMI/FMU co-simulation, reduced-order models | coupling difficulty, not solver difficulty |
| DIY-buildability | ❌ not simulatable | — | human judgment + DFM discipline |

## 7. Red-team / adversarial validation strategy

Mechanism: **red team** finds real-world "sim-pass-but-reality-failed" cases; **blue team**
hardens RealityCAD against them; the product is a **failure regression suite**. It targets
**false negatives** — the dangerous direction (a gate that passes a bad design).

Ratified corrections from the design discussion:

1. **Target system interactions, not individual parts.** That is where the failures live
   (single-part physics is already well-served; the gate's job is the aggregate).
2. **Use documented failures as the corpus**, not working systems: 737 MAX MCAS (mode
   combination + interface ambiguity), Challenger O-rings (regime extrapolation — cold-weather
   data didn't cover the operating point), Therac-25 (race condition across software/hardware
   boundary), Mars Climate Orbiter (unit/interface mismatch between domains). Each maps to a
   check class in §5.3.
3. **Red team is a generator via fault injection, not just a miner of historical data.** Red
   doesn't invent designs from scratch — it places documented/plausible faults into *existing*
   models (FMEA-style). This dissolves the bootstrapping "first tongs" paradox (you don't need
   RealityCAD to generate the models that would validate RealityCAD) and lowers the capability
   bar for the red-team role.
4. **The unknown-unknowns limit is structural.** Red team hardens against *known* failure modes;
   the interaction space is combinatorially larger than the observed-failure set. Therefore:
   pair fault injection with the **top-down interface-completeness model** (§5.3), and accept
   that D1 (penultimate gate, physical build as final arbiter) is the only true backstop. Do not
   let any future claim of "RealityCAD is the final say" outrun this — that claim is conditional
   on D3/certification and mass adoption, and even then the limit does not disappear.

## 8. Build discipline

- **Provenance manifests from day one** (D4). No run without a manifest, ever — including
  exploratory ones. Retrofitting audit trails is archaeology.
- **Solvers are pinned and version-stamped** into every manifest (containers or nix — Q2).
- **Every gate check is a test.** The failure regression suite (§7) grows the test corpus; the
  suite is part of the deliverable, not an afterthought.
- **No new solvers.** Adapter discipline only (§5.2).
- **Feedback must be causal** (§5.8). A verdict without a causal explanation is a bug.
- **Sourcing discipline (inherited from OpenFab canon):** every quantitative claim carries a real
  DOI / arXiv / vendor / primary reference. Never invent. Standards cited by number
  (NASA-STD-7009, SAE ARP4761, DO-160, ISO 11452, CISPR, FMI 2.0/3.0).

## 9. Existing assets to build on (OpenFab inventory)

RealityCAD does not start from zero. Already present in
`/home/admin/Documents/project_simpleton/project_slopcad/OpenFab`:

- **HomeFab/** — parametric build123d machine model, FreeCAD viewer, pytest/trimesh/manifold3d
  validation suite (65/65 green incl. FEM). Full-machine assembly **OL-000-001** complete:
  26-part assembly, interface contract (transfer planes, mount holes, gaps), STEP + drawing
  outputs. This is a real assembly RealityCAD's interface-completeness layer can be tested
  against on day one.
- **`tools/ccx`** — CalculiX ccx 2.24 built from source, working, with a documented reproducible
  recipe (micromamba env; conda-forge SPOOLES 2.2.0 + ARPACK; tarball `src/src` layout fix;
  conda cross-compiler presets). The structural adapter's solver is already on this machine.
- **`RnD/approaches/deposition-etch-blockers.md`** (committed `46e92bb`, 3346 lines) — the
  integrated safe process stack: 54 entries, layered process stack, residual hard spots. Source
  of the ratified constraints in §10 and of the empirical-DOE substitute for the TCAD gap (§6).
- **`RnD/approaches/compact-ebl.md`** — e-beam lithography resolution/retrofit analysis; the
  machine's write-station design context.
- **`HomeFab/design-verification-procedure.md`** — the existing 4-item FINAL-declaration gate
  (geometry validity; mesh convergence ≤1% across two finest levels; analytic cantilever solver
  regression ≤2%; margin repo). **RealityCAD's validation layer should subsume and extend this
  procedure, not run parallel to it** — it is the current manual version of what §5.4 automates.
- **`HomeFab/Research/`** — materials safety audit, safest-chemical-set re-verification (100
  numbered sources, ratified 2026-12-17), component menu.

## 10. Constraints & safety context (from OpenFab canon — binding on designs RealityCAD gates)

- **HomeFab principle:** eliminate hazardous chemicals for non-hazardous substitutes; no user
  exposure unless strictly necessary.
- **Ratified process constraints:** no HF; no nitride deposition; lift-off for metals; H₂
  reserved-not-locked; silane conditional only; SC-1/SC-2 vetoed; TMAH → choline hydroxide;
  planar-only.
- **Device-safety envelope:** ES1 SELV ≤ 24 V dc; TS1 ≤ 48 °C touchable.
- **HV containment:** grounded, interlocked metal envelope (microwave-oven logic); bremsstrahlung
  at 20–30 kV self-absorbed by the grounded column; bleeder resistors on HV smoothing caps.
  RealityCAD's Geant4 adapter models shielding adequacy; the interlock discipline is human.
- **CF₄ dry-vented exhaust is MANDATORY** (COF₂/SiF₄ → HF on moisture); wet exhaust would be an
  HF generator.
- These constraints are *inputs to the gate*: the interface-completeness and catalogue layers
  should encode them (e.g., a design specifying HF is a gate failure at check zero, before any
  simulation).

## 11. Proposed repo skeleton & milestones

```
RealityCAD/
  DESIGN-BRIEF.md          ← this document
  src/
    cad/                   ← front-end: kernel adapters, assembly tree, interference
    sim/                   ← solver adapters: calculix/, openfoam/, geant4/, ngspice/
    systems/               ← interface graph, failure propagation, mode checker, FMI orchestration
    validate/              ← credibility scoring, correlation, UQ envelopes
    catalog/               ← parts API clients, normalization, substitution graph
    provenance/            ← manifest writer/reader (D4)
    redteam/               ← fault-injection harness, regression suite runner
    feedback/              ← causal feedback generator
    gate/                  ← the loop: orchestrates §5 data flow, emits verdicts
  tests/
    regression/            ← the failure regression suite (§7), one test per caught fault class
    fixtures/              ← OpenFab OL-000-001 assembly + known-good/known-bad variants
  manifests/               ← provenance output (git-tracked or content-addressed store)
  docs/
```

Milestones — each must leave the tool usable as a gate for the previous scope:

- **M0** — scaffold; CAD kernel choice resolved (Q1); read-only parts catalogue (one API).
- **M1** — interference/fit checks on the OpenFab assembly fixture + provenance manifests live
  (D4 enforced from the first run).
- **M2** — structural adapter (CalculiX, already built) + credibility scoring v0 + subsume the
  existing design-verification-procedure gate.
- **M3** — systems layer v1: interface-completeness model + failure-propagation graph, tested
  against OL-000-001's interface contract.
- **M4** — fault-injection harness + regression suite v1 seeded from the §7.2 corpus (MCAS,
  Challenger, Therac-25, Orbiter mapped to check classes).
- **M5** — FMI/FMU co-simulation (OpenModelica) + one cross-domain regime (thermal↔structural or
  EMI reduced-order coupling).
- **M6** — causal feedback generator + full gate loop end-to-end on a fresh agent-produced design.

## 12. Open questions for the implementing agent (resolve with user, don't assume)

- **Q1 — CAD stack:** extend OpenFab's build123d/trimesh/manifold3d stack (fast, proven, Python)
  vs. raw OpenCASCADE (more control, more work)? Recommendation: extend build123d first; it sits
  on OpenCASCADE anyway and the assembly fixture already exists.
- **Q2 — Solver pinning:** containers (reproducible, heavy) vs. nix vs. pinned conda envs (the
  ccx recipe already works)? Recommendation: start with the proven conda/micromamba pattern,
  revisit at M5 when solver count grows.
- **Q3 — Interface-completeness representation:** typed interface graph (edges typed by domain:
  mechanical/electrical/fluidic/thermal/optical/vacuum) vs. fuller ontology? Recommendation:
  typed graph first; ontology only if the graph proves too flat.
- **Q4 — Headless-first confirmed?** (D7 says yes; confirm the user wants no GUI until M6+.)
- **Q5 — TCAD-gap substitute tracking:** should the validation layer carry an explicit
  "empirically validated via recipe-DOE" claim type, fed by OpenFab's wafer-test results?
  Recommendation: yes — it's the honest label for §6's crux gap and cheap to add.
- **Q6 — Repo placement:** RealityCAD currently lives as a sibling of OpenFab under
  `project_slopcad/`. Should it instead be a submodule/ subtree of OpenFab (it gates OpenFab
  designs) or stay independent (it's a general tool)? Affects import paths and fixture sharing.
- **Q7 — Language:** Python-first throughout (OpenCASCADE bindings, OpenModelica tooling, API
  clients all Python-native)? Recommendation: yes; C++ only if a hot path demands it (unlikely
  at personal scale — solvers do the heavy compute).

## 13. Honest limits (state these to the expert reviewer, always)

1. **Residual-risk boundary:** RealityCAD cannot catch truly novel failures. The interaction space
   is combinatorially larger than any observed-failure corpus. D1 (physical build as final
   arbiter) is the structural answer; for safety-critical fabricated items, a RealityCAD pass +
   expert signoff is *not* sufficient on its own.
2. **TCAD gap:** semiconductor process/device behavior is empirically validated, not simulated.
   No open-source TCAD maturity exists to pretend otherwise.
3. **DIY-buildability is not simulatable:** it is human judgment + DFM discipline.
4. **Unknown-unknowns are structural:** red team hardens the known; fault injection covers the
   plausible; neither covers the unprecedented. Say so in every gate report.

## 14. Reference map

- OpenFab repo: `/home/admin/Documents/project_simpleton/project_slopcad/OpenFab`
  - `RnD/approaches/deposition-etch-blockers.md` (committed `46e92bb`) — process stack, constraints
  - `RnD/approaches/compact-ebl.md` — write-station context
  - `HomeFab/design-verification-procedure.md` — the gate RealityCAD subsumes (§9)
  - `HomeFab/Research/` — safety audit, chemical set (100 sources), component menu
  - `tooling/fabmachine/` — params.py, assembly.py; OL-000-001 interface contract
- Standards: NASA-STD-7009 (simulation credibility), SAE ARP4761 (FHA/FMEA/FTA), DO-160 /
  ISO 11452 / CISPR (EMI), FMI 2.0/3.0 (co-simulation).
- Solvers: OpenCASCADE, build123d, CalculiX ccx 2.24 (built locally), OpenFOAM, Geant4, ngspice,
  OpenModelica. Catalogue APIs: Digi-Key, Mouser, Newark.
- Failure corpus: 737 MAX MCAS; Challenger O-rings; Therac-25; Mars Climate Orbiter.

## 15. What good looks like at the end

An agent submits a machine design. RealityCAD runs the loop in §5, catches the aggregate failures,
returns causal feedback, iterates with the agent, and hands the expert a design with: a verdict,
per-regime confidence envelopes, a parts list that exists and prices out, a provenance manifest
per run, and an honest statement of what was *not* checked (§13). The expert signs off; the build
happens; the build is the final judge. That is the whole product. Everything else is scope creep.