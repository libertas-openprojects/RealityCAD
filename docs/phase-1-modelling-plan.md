# Phase 1 — Modelling implementation plan

The original gap assessment below describes the desktop workspace at `8ca93ae`. See the [modelling guide](modelling.md) for current controls and [project studies](linked-studies.md) for report history.

## Implementation record

| Scope | Commit | Coverage and limits |
|---|---|---|
| Sketch drafts | `c12317e` | Apply, cancel, local undo and replay of downstream features. Uncommitted drafts are session-only. |
| Reference repair | `bcda8cb` | Dependency display, explicit replacement and split repair. Identical geometric witnesses can still be indistinguishable. |
| History | `4b76882` | Earlier insertion and guarded moves. Automatic insertion follows a single body chain. |
| Sketch feedback | `4db7ce2` | Canvas editing, local constraint diagnostics, straight segment snaps and parallel circular projections. |
| Previews | `6fdb050` | Background feature dialogs, cancellation and reuse of unchanged branches. Committing and draft validation remain synchronous. |
| STEP reconstruction | `7255cdf` | Rotated stock, parallel bores, counterbores and rectangular blind pockets. Both solid differences must be empty. |
| Revisions | `2616ed1` | Named snapshots, inspection refresh, report history and revision provenance. Arbitrary support mapping remains a separate Analysis task. |
| Optional tools | `467909f`, `a637573`, `a321322` | Parallel target planes, through cuts, closed regions, multiple edges, grouped arrays, linked sketch edits and slots. |

[Modelling](modelling.md) already supports parameter-driven sketches, solid features, patterns, selected-face references, limited STEP editing, undo, recovery and export. [Project studies](linked-studies.md) already track changes and can rerun after edits. The main gap is keeping a model editable as its history grows.

## Critical — Preserve the user's work

### 1. Edit a sketch without deleting later features

**Gap.** Each applied change must produce a valid model. Removing geometry to replace it can temporarily break a profile used by an extrusion. History rollback currently gives a view of an earlier state.

**Build.** Give the sketch editor a working copy with **Apply** and **Cancel**. Allow incomplete profiles while editing. Show the last valid solid as a labelled preview. On Apply, rebuild the affected history and identify the first broken feature. Keep the draft available for correction. Commit a successful edit as one undo step. Keep drafts separate from saved models, recovery files, exports and studies.

**Acceptance.** Open [plate.rcad](examples/plate.rcad), remove the rectangle and draw a replacement. Pad and Rim must survive without recreation. Check an invalid Apply, Cancel, a successful Apply, undo, recovery and reopening the saved file.

**Code.** [Project transactions](../src/cad/project.py), [sketch editor](../src/desktop/drafting.py), [workspace](../src/desktop/modelling.py).

### 2. Make broken references visible and repairable

**Gap.** Existing selections can follow modified geometry. Splitting a face, merging faces or changing a repeated feature can leave a selection unresolved.

**Build.** Track which feature and body produced a selection. Use kernel history when available. Show affected sketches, operations and study bindings together. Highlight candidates and let the user replace a broken selection within the draft. Require explicit review when identity is ambiguous. Block export and study runs for unresolved revisions.

**Acceptance.** Resize a part, split a selected face, then remove a repeated hole. A unique match follows the edit. An ambiguous match never silently switches targets. Repair, undo and reopen must preserve the correct bindings.

**Code.** [Topology](../src/cad/topology.py), [feature evaluation](../src/cad/features.py), [study bindings](../src/cad/studies.py).

## High — Make routine modelling easier

### 3. Edit feature history safely

Build a dependency graph from feature inputs, parameters, datums and selections. Use it to explain blocked deletion or suppression. Allow insertion at an earlier history position, then replay later operations. Validate reordering before committing it. Build on steps 1 and 2.

**Acceptance.** Insert a cut before Rim, move an independent feature and reject a move that puts a sketch after its extrusion. Failed edits must preserve the original model and history.

### 4. Improve sketch feedback and projection

Start with editable dimensions on the canvas, constraint symbols and highlights for remaining movement or conflicting rules. Extend the existing point-based solver with tangent, concentric and symmetry constraints. Add midpoint and intersection snapping. Extend straight-edge projection to circles and arcs. Explain unsupported oblique projections instead of approximating them.

**Acceptance.** Dimension a sketch by picking geometry, locate a conflicting rule and fix it. Resize a projected bore and verify that the dependent sketch follows. Test free, fully constrained, redundant and inconsistent cases in the [solver](../src/cad/sketch.py) and desktop editor.

### 5. Keep previews responsive

Profile [feature evaluation](../src/cad/features.py) and [desktop previews](../src/desktop/cad_tools.py) first. Move expensive rebuilds off the UI thread, discard superseded results and reuse unaffected branches using step 3's dependencies. Follow the [performance rules](perf-budget.md).

**Acceptance.** Rapid edits must display only the latest revision. Compare cached and complete rebuilds for geometry, selected references, errors and exported solids. A cancelled preview must never replace a committed model.

## Follow-up — Extend existing workflows

### 6. Expand STEP editing

[Imported solid editing](../src/cad/imported.py) handles selected planar edits, straight extrusion ends and cylindrical features. Reconstruction covers a narrow stock-and-bore case. Start with rotated stock and through-bores, then add blind pockets and counterbores. Keep the imported solid available when recognition is incomplete.

**Acceptance.** Test rotated, mixed and unsupported parts. Verify reconstructed geometry by Boolean difference in both directions. Reject an inexact replacement and preserve the original.

### 7. Preserve revisions across inspection and studies

Add named project revisions and associate inspection snapshots and reports with the source revision. Extend the existing study invalidation behaviour to manual inspection transfers. Show when a snapshot is stale and offer refresh. Treat arbitrary support-face mapping as a separate task shared with Analysis, which currently uses planar ends along coordinate axes.

**Acceptance.** Edit [linked-bar.rcad](examples/linked-bar.rcad) after inspection, reopen it and confirm the old report remains identifiable. Refresh and verify that the manifest corresponds to the new geometry. Test that ambiguous support mappings block the affected study.

## Optional new tools

These are proposed additions beyond the completion work above.

- **Sketch editing** — trim, extend, offset, mirror and slots. Start after step 4 and test constraint preservation.
- **Solid features** — selectable sketch regions, symmetric and up-to-face extrusions, through-all cuts and multiple edge selections. Start after step 2 and test changes to the target geometry.
- **Patterns** — two-direction arrays and groups of features. Start after step 3 and test reference identity when instance counts change.

## Delivery

Start with the plate edit in step 1. Deliver each numbered step separately with [model regression tests](../tests/test_modelling.py), desktop tests for visible behaviour and updated user instructions. Keep existing project files readable. Run the full suite before release and record any unavailable runtime checks. Assembly authoring and new physics solvers remain outside this plan.
