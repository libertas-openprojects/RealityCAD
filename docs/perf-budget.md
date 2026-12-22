# Performance Budget & Fidelity-First Principle (M1 addendum)

**Status:** ratified addendum, binds M1+ work. Companion to DESIGN-BRIEF.md §5 (architecture)
and §13 (manifest honesty). Does not alter any ratified decision D1–D7.

## 0. Priority order (binding)

**Fidelity to physical reality > performance > development speed.**

Any optimization that changes what a check or simulation would predict about the real world is
prohibited, regardless of speedup. When in doubt, the slow exact path wins and the cost is
recorded in the run manifest's `limits[]`.

## 1. What this forbids

- **Loosening tolerances** (geometric or solver) to make checks or solves faster.
- **Non-conservative culling:** a broad-phase may discard a candidate pair only if interference
  is *provably impossible* for that pair (e.g., disjoint bounding boxes). Approximate culling
  (sampling, voxelization, distance heuristics) that could hide a real interference is banned;
  if an approximate pre-filter is ever used, every culled-but-suspicious pair must be re-checked
  exactly or the run's verdict downgraded and the gap recorded in `limits[]`.
- **Early termination on first FAIL.** The gate's purpose is *aggregate* failure detection: all
  checks run over the full input set and every finding is reported, so the design agent receives
  complete causal feedback. (If a check is genuinely skipped for another reason, it must appear
  in `skipped[]` per §13.)
- **Silent mesh decimation / reduced-order substitution** in any solver adapter. Permitted only
  with a quantified error bound stated in the manifest's `limits[]` and the claim labeled
  accordingly (cf. brief §12 Q5: "empirically validated", never overclaiming).
- **Caching** unless the cached result is bit-exact for identical inputs.
- **Parallelism that changes results.** Parallel execution is allowed only when the output —
  findings, ordering, verdict — is deterministic and identical to the serial run.

## 2. What is allowed (no fidelity cost)

- **Conservative broad-phase culling** for interference checks: vectorized bounding-box /
  spatial-index pre-filter (numpy / scipy cKDTree) so exact OpenCASCADE distance/boolean checks
  run only on candidate pairs that *could* interfere. With a conservative broad-phase, results
  are identical to the naive O(n²) exact pass.
- **Delegation to native kernels** (OCP, CalculiX, OpenFOAM, Geant4, ngspice) — already the
  architecture; keep compute in native code, Python orchestrates.
- **Subprocess parallelism for independent simulations** (each solver run is a separate process;
  the GIL is irrelevant). Determinism rule above applies to how findings are collected and
  reported.
- **Profiling-driven rewrites of hot modules** (e.g., the FMI coupling loop) in Rust/C++ behind
  the existing adapter seams (`src/cad/kernel.py`, `src/sim/*`). The rewrite must be
  behavior-identical: same inputs → same outputs, verified by regression tests before swap-in.

## 3. M1 measurement requirements

1. **Profile before optimizing.** No optimization without a measurement showing it is hot.
2. **Record wall-clock and check counts** for every gate run in the manifest (the `limits[]`
   section already exists for this).
3. **OL-000-001 (26 parts)** is the correctness fixture, not a performance test. Set a numeric
   performance budget only when the first large assembly (>100 parts) exists; until then the
   requirement is: conservative broad-phase in place, exact checks on all candidate pairs,
   timing recorded.
4. **Every optimization commit must state the fidelity invariant it preserves** in the commit
   message, and the regression suite must prove outputs are unchanged.

## 4. Escape hatch

If a hot path cannot be made fast without a fidelity loss, it stays slow. The manifest records
the cost; the fix is a better algorithm or a native port — never an approximation that could
miss a real-world failure.