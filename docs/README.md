# RealityCAD

Run from the repository root. The verified environment uses Python 3.11 on
Debian Bookworm amd64. Python pins are in [requirements.txt](../requirements.txt).
OpenCASCADE loads GL and X11 shared libraries even in headless mode.

## RealityCAD Desktop

The native Linux application uses Qt widgets and a CPU-rendered 3D viewport.
It runs independently of the web server and npm. From a graphical desktop,
after [base installation](#install-and-test), run the following in the project root.

```bash
./realitycad-desktop --setup
./realitycad-desktop
```

### Desktop recovery

If Python cannot import PySide6, run `./realitycad-desktop --setup` from the
checkout on the machine that will display the window. Setup installs the pinned
dependencies using that interpreter and verifies imports. It needs Python 3.11
with venv support or `uv` to create a new environment. When a copied `.venv`
points to another Python version, setup preserves it and creates
`.venv/desktop`. Subsequent launches prefer that environment. Keep virtual
environments local to each host. If a previous install left an incomplete
`.venv/desktop`, move that subdirectory aside before retrying setup.

### Chamber buckling FINAL setup

If the desktop reports a missing `gmsh` module, close the app and run
`./realitycad-desktop --setup` from the project root. With the
[staged M2 assets](../m2-assets/README.md) present, setup checks the inventory
and installs the pinned Gmsh wheel offline into the same environment as the
desktop worker. Restart the app after setup.

The [pinned solver runtime](../src/sim/calculix/toolchain.json) requires
Debian Bookworm amd64 with glibc 2.36. The desktop can stay on a different
host glibc. On such a host, install a local Podman or Docker engine and run
the following once after setting up the desktop environment.

```bash
./realitycad-desktop --setup-final
./realitycad-desktop
```

**Setup** uses Podman when available, otherwise Docker. Run it as the same
user who launches the GUI. A local engine with access to the project directory
and network access for the initial image build are required. The build uses
the [Bookworm recipe](../src/gui/Bookworm.Dockerfile), Python requirements and
verified Gmsh wheel. It leaves the host glibc and staged solver files untouched.
Run setup again if the recipe, requirements or solver inventory changes.

**Verification** with `./realitycad-desktop --check` checks the desktop imports
and the selected execution environment's solver hashes and versions. Neither
setup nor verification runs a simulation. On a compatible host the launcher
verifies the existing local toolchain directly. A failed FINAL check returns
a nonzero status. If the desktop imports passed, you can still launch the
other profiles separately.

**Running FINAL** on a different glibc starts a network-disabled worker for
the built-in chamber case. Only this profile uses the worker. It receives
read-only copies of project source, fixtures and the staged M2 inventory
and reruns the same checks as [local verification](#m2-structural-verification).
Each dispatch writes its own status manifest and a private output directory
under `manifests/runs/`. The gate record, V&V note and solver outputs live
inside that directory. The GUI displays the engineering verdict from the
worker. A successful dispatch alone says nothing about the engineering verdict.

### Desktop launch options

Normal desktop startup uses host libraries. If a shell already exports
`LD_LIBRARY_PATH` with Debian staging paths, run the launcher from a fresh shell
without those exports.

To launch by icon, run `./realitycad-desktop --shortcut`. Open the generated
`build/gui/RealityCAD.desktop` in your file manager. Your desktop may ask you
to allow launching it. The shortcut points to this checkout and virtual environment.
Regenerate it after moving the checkout. The application requires a graphical
Linux session on the machine running RealityCAD. A shell in a headless container
alone cannot display the window.

### Finder workspace

![Native RealityCAD Desktop with the Measure submenu open](desktop.png)

**Open a model.** The app starts with the built-in reference assembly.
Use **File → Open STEP** (Ctrl+O) or `./realitycad-desktop path/to/model.step`
for a trusted solid model. Imported copies stay in `build/gui/`. The geometry
gate starts automatically on recognized OL-000-001 models. Other solid models
support viewing and measurement. The desktop does not edit geometry.

**Navigate.** Top, front, right and isometric panes share selection and part
visibility. Drag in the shaded pane to orbit, drag in the other panes to pan,
right-drag anywhere to pan and scroll to zoom. Use the expand icon on a pane
to maximize or restore it. **4** restores all four. **F** fits the visible model
in every pane. **G** toggles the visual grid, **E** toggles shaded edges.
Projection outlines remain on. The grid is a visual aid and has no fixed mm scale.

**Change keyboard shortcuts.** Open **Window → Keyboard Shortcuts…**.
Search by command, context or key, select a row, then click the field below
the list and press the new combination. **Clear** removes a binding.
**Restore default** resets the selected command. **Reset all** restores every
default. **Save** applies the changes immediately. **Cancel** discards edits.

Workspace commands accept one key with optional modifiers. Finder tiles use
**Alt** plus a letter. Finder submenu commands use a single letter that can
be reused in other submenus. Resolve any conflict shown before saving.
Finder navigation and menu access keys stay fixed. Examples here use defaults.

RealityCAD stores overrides in `RealityCAD/shortcuts.json` in your user
configuration directory (normally `~/.config` on Linux). If loading fails,
the desktop displays a warning and uses the defaults.

**Open Finder.** Right-click without dragging or press **Space** over a drawing.
Choose a tile and click a command in its submenu. The menu shifts inward near
window edges. Click outside it or press **Esc** to dismiss it.

- Press **/** to search all commands. For example, type `measure dist`, then
  press **Enter**. Use **↑** and **↓** to change the highlighted result.
- **Alt** plus a tile letter selects its category. **Tab** cycles categories.
  Use the shortcut shown on a command while outside the search field.
  For example, **Alt+M** then **R** selects Radius.
- Use the top-right chevron to collapse or restore the toolbar. Finder stays
  available when the toolbar is hidden.

**Use the phase rail.** Choose a numbered icon or use **Alt+1** through **Alt+6**.
These are workspace shortcuts. They do not mark engineering work complete.

| Phase | Action |
|---|---|
| 1 · Model | Show the current properties |
| 2 · Assembly | Focus the component search |
| 3 · Analysis | Choose the next gate profile |
| 4 · Inspect | Show the measurement tools |
| 5 · Validate | Open check details, skipped checks and limits |
| 6 · Report | Expand the gate report and export controls |

**Inspect.** Use the tree checkboxes to control visibility, **I** to isolate a
selected component and **A** to restore everything. Resize the inspector sections
by dragging their dividers. Reopen a closed dock with **View → Inspector**.
**File → Save viewport** saves the current pane layout as a PNG.

**Measure.** Choose a tool from Finder, the Inspect menu or the Measure tab.
Distance uses two picked surface points. Angle uses their outward normals.
Radius requires a cylindrical or spherical face. Area uses the entire picked
face. Pick away from seams and edges. Press **Esc** to cancel. The display
mesh identifies a part and the worker intersects the pick ray with its original
STEP geometry. Point placement affects the result. Each measurement gets a
separate manifest and leaves the engineering verdict unchanged.

**Run a gate.** Select the profile and click **Run gate**. The systems and FINAL
profiles use the same fixture inputs as the web viewer below. FINAL requires
the built-in reference and [structural setup](#chamber-buckling-final-setup).
Use **File → Examples → Cross module interference** and follow the failure link
to isolate the overlapping pair. Visibility changes never enter gate decisions.
Read **Skipped** and **Limits** under Checks. Export the manifest or save the V&V
note when available. Run records stay under `manifests/runs/`. Wait for an
active worker to finish before closing.

### Program an assembly's motion

1. Open **File → Reference assembly** and wait for the static gate to finish.
2. Choose **Validate → Motion program…** and click **Open…**. Load
   [door-and-rail.json](examples/door-and-rail.json).
3. Click **Use program**, then **Test motion**. The door and window rise and
   rotate together while the rail slides into the aligner base. The first
   sampled overlap occurs at **2.2 s** in this [reference test](../tests/test_motion.py).
   These movements deliberately exercise the collision checker.
4. Choose **Isolate** to see the offending pair. Click **Show all** and
   **Program…** to adjust the program. Try reducing the rail travel.

![Motion program editor with simultaneous tracks](motion-program.png)

Choose **Add move** to append an instruction. Select the part, choose
**Translate** or **Rotate**, and enter a signed distance in mm or angle in
degrees. Each move starts from the pose reached by earlier instructions.
Axes stay aligned to the model. Rotation uses the right-hand rule around the
chosen axis through the specified world XYZ pivot in mm. Enter the pivot
explicitly for an off-center hinge. Its default is the model origin.

Drag a block to change its start time, or drag its right edge to change its
duration. The table also accepts exact times in seconds. Each part holds its
pose during gaps. Different parts may move simultaneously. The editor flags
overlapping instructions for the same part. **Steps** divides the move into
equal intervals. All parts are evaluated at every track's sample times.

**Save as…** stores an editable JSON program tied to this STEP file's content
hash. **Use program** keeps it in memory for this session. **Export motion
manifest** saves a separate record of calculated poses and findings. The
[architecture guide](motion-architecture.md) covers the format and limits.

![Program playback at the first sampled obstruction](program-playback.png)

### Motion test and collision playback

Open a multi-part STEP file, select a part and choose **Validate → Motion test…**.
Finder also lists it under **Validate**. For a reproducible collision, use
**File → Reference assembly**, choose `ll_chamber`, axis **Z**, travel **−5 mm**
and **5 steps**. Click **Test motion**. This example deliberately drives the
chamber into the bed.

![Desktop playback paused on the chamber and bed overlap](motion.png)

- The orange part translates along the selected model axis. Every other part
  stays fixed. The test includes hidden parts and initially shows the full path.
- Playback advances as samples arrive. It pauses at the first detected overlap
  while testing continues. Red marks on the timeline indicate overlapping frames.
  Red parts obstruct the moving part. Dashed rectangles show the projected
  bounds of the overlap, enlarged for visibility when small.
- Drag the timeline, use **Prev** and **Next**, or jump to **First overlap**.
  **Isolate** shows the moving part and its current obstacles. Orbit or zoom
  to inspect them. **Play** continues along the prescribed path, even through
  an obstacle. Speed changes only affect playback.
- **Stop** requests cancellation at a frame boundary. **Exit** restores the
  original geometry, visibility and static report. Changing test inputs clears
  the timeline. Use **Export motion manifest** in the inspector to copy a
  completed run, including per-frame data, before changing inputs or leaving.
  The original remains in `manifests/runs/`.

The [motion worker](../src/sim/motion.py) checks the initial pose and each
step endpoint using the [STEP intersection kernel](../src/cad/interference.py).
Positive solid overlap causes **FAIL**. Face contact alone is allowed.
The first overlapping sample may be later than the actual impact. A thin
obstacle can fall between samples. If swept bounding boxes cannot exclude that
possibility and no sample failed, expect **REVIEW_REQUIRED**. Increase the
step count to investigate. **PASS** requires separated swept bounds. Unresolved
intersections are recorded and preclude a pass.

**Motion test** is the quick single-translation mode. **Program…** opens the
timed editor. The playback slider advances by sample. Program playback uses
commanded time intervals and may slow down while waiting for geometry checks
or drawing frames. Rotating intervals always require review between samples.
The study excludes joint constraints, impact response, stress, damage and
collisions between parts that both lack a motion track.

### Adjust the desktop design

Presentation lives in [src/desktop](../src/desktop/). The web viewer is separate.

| Change | File |
|---|---|
| Colours, typography size, sidebar width, radial spacing and line weight | [theme.json](../src/desktop/theme.json) |
| Qt widget appearance, hover and selected states | [style.qss](../src/desktop/style.qss) |
| Toolbar order, Finder categories, submenu hints and phase order | [commands.py](../src/desktop/commands.py) |
| Header, phase rail and inspector layout | [shell.py](../src/desktop/shell.py) |
| Shortcut editor, validation and preferences | [shortcuts.py](../src/desktop/shortcuts.py) |
| Radial placement, search and keyboard behaviour | [finder.py](../src/desktop/finder.py) |
| Program editor and time blocks | [program.py](../src/desktop/program.py) |
| Motion controls, timeline and report | [motion.py](../src/desktop/motion.py) |
| Pane layout and drawing | [panes.py](../src/desktop/panes.py) and [view.py](../src/desktop/view.py) |
| Command handlers and worker orchestration | [window.py](../src/desktop/window.py) |

Use **Window → Reload stylesheet** to preview QSS edits. Restart for changes
to theme tokens, icons or Python. The stylesheet uses the named tokens from
the JSON theme. For an existing command, move its ID in `commands.py` to change
its placement. New commands bind once in `Window.bind_actions`. Keep tile keys
unique across categories and command keys unique within their submenu.
The bundled [Lucide icons](../src/desktop/icons.json) come from the web
project's pinned Lucide package under its [license](../src/desktop/LICENSE-lucide).

### Minimal Debian Bookworm amd64 runtime

On a minimal system missing Qt's X11 libraries, after the base setup run
`.venv/bin/python scripts/cad_runtime.py --qt`. This stages checksum-pinned
Debian libraries under `.venv/qtlibs/`. On this minimal system use
`REALITYCAD_STAGED_LIBS=1 ./realitycad-desktop --setup` and
`REALITYCAD_STAGED_LIBS=1 ./realitycad-desktop`. Leave this option unset on
other distributions to avoid overriding host libraries. To run native tests without a display, use the following.

```bash
export LD_LIBRARY_PATH="$PWD/.venv/qtlibs/usr/lib/x86_64-linux-gnu:$PWD/.venv/qtlibs/lib/x86_64-linux-gnu:$PWD/.venv/native/usr/lib/x86_64-linux-gnu"
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q tests/test_desktop.py
```

## Web viewer

After [installation](#install-and-test), run `./realitycad` and open
[RealityCAD](http://127.0.0.1:8765) in a WebGL 2 browser on the same machine.
The server listens on loopback only. Use `./realitycad --port 8766` to change
the port and Ctrl+C to stop the server. The first build needs Node.js, npm and
registry access. The launcher installs the locked frontend dependencies and
bundles the assets locally. Rebuild after frontend edits with
`npm run build --prefix src/gui/web`.

![RealityCAD showing the reference assembly and its geometry report](gui.png)

1. The reference assembly opens and runs its geometry checks. Drag to orbit,
   right-drag to pan and scroll to zoom. Select a part in the tree or model
   to inspect its measured bounds, hide it or isolate it.
2. Choose **Machine assembly → Module collision** in the header. In the failed
   report, choose **Inspect parts** to isolate the offending pair. The outline
   marks overlap bounds. Display meshes, exploded views and visibility changes
   never affect the checks on the original STEP.
3. **Run gate** repeats the current profile. Choosing a profile from its arrow
   starts that run immediately. **Assembly + systems** uses the example
   `tests/fixtures/systems.json`. **Chamber buckling · FINAL** nominates the
   reference chamber case from `tests/fixtures/chamber.json` for CalculiX and
   offers the resulting V&V note. It is available only on the built-in baseline.
4. Review **Scope & limits** and use **Export manifest** for the gate record.
   Preview and gate runs have separate manifests under `manifests/runs/`.
   A pass applies only to the checks and inputs recorded there.

**Import STEP** accepts trusted solid models up to the [server limit](../src/gui/__main__.py)
of 64 MiB. Uploaded copies stay under `build/gui/` with random filenames.
Models outside the OL-000-001 contract are view-only. The viewer cannot edit
geometry or infer materials from a STEP file.

### Portable viewer

Run `./realitycad --archive` to generate `build/gui/RealityCAD.html`. Copy
that single file out of the workspace and open it directly in a modern browser.
It contains the reference, collision, floating and blocked-access scenes and
their saved geometry reports. It supports interactive inspection and manifest
downloads offline. Importing files and running fresh checks require the server.

## Install and test

```bash
python3 -m venv .venv
source .venv/bin/activate
mkdir -p .venv/tmp
export TMPDIR="$PWD/.venv/tmp"
pip install -r requirements.txt
(cd m2-assets && sha256sum -c SHA256SUMS)
python -m pip install --no-index m2-assets/wheels/gmsh-*.whl
bash m2-assets/install-native-libs.sh
python scripts/stage_fmi.py
export LD_LIBRARY_PATH="$PWD/.venv/native/usr/lib/x86_64-linux-gnu"
pytest
```

These commands assume that the operator has staged the binary assets in
[m2-assets](../m2-assets/README.md). In the provisioned workspace, activate
the existing venv and repeat the exports. Package installation and initial FMI
staging require network access unless the archives are cached. The test
suite runs offline afterwards. OpenCASCADE may print a parser diagnostic
during the deliberately malformed STEP test.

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
The default BOM check stays offline. To request live pricing, set both
credential variables in the process environment and run the following
with a real BOM in the [example format](../tests/fixtures/bom.json).

```bash
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step \
  --bom purchased-parts.json --live-catalogue
```

The Python equivalent is `run(step, bom=path, live_catalogue=True)`.
After check zero and assembly identification, live mode sends only the
requested MPNs and explicitly approved alternative MPNs as search keywords.
The STEP file and required quantities stay local. The gate checks both
ExactMatches and Products, package stock, minimum quantities and applicable
standard prices per SKU. The first qualifying direct approval is selected
when the requested part lacks a qualifying offer. It never places orders.

The manifest records the source, lookup times, selected SKUs and quoted
subtotal. A failed request or missing credentials blocks the run. There
is no fallback to synthetic data. Missing package evidence cannot qualify
an offer. A first-page miss does not establish that the part is unavailable.
Taxes, freight, contract discounts and packaging fees are excluded.
The live path has mock coverage. Authenticated quotes still require operator
credentials.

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
geometry-only records use the M1 schema. The writer also validates archived M0 records.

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

## M2 structural verification

Use the repository venv on Debian Bookworm amd64 with glibc 2.36.
The [staging record](../m2-assets/README.md) defines the pinned versions,
wrapper and library closure. The M2 offline extraction supersedes the
optional M0 CAD download. Verify the inventory before first use.

```bash
source .venv/bin/activate
mkdir -p .venv/tmp
export TMPDIR="$PWD/.venv/tmp"
(cd m2-assets && sha256sum -c SHA256SUMS)
# Only for a fresh environment missing the staged runtime
python -m pip install --no-index m2-assets/wheels/gmsh-*.whl
bash m2-assets/install-native-libs.sh
export LD_LIBRARY_PATH="$PWD/.venv/native/usr/lib/x86_64-linux-gnu"
pytest -q
```

OCP and gmsh share that loader path. The adapter verifies the inventory,
wrapper and actual versions and invokes the absolute path of
`m2-assets/ccx/run-ccx -i job` in a fresh directory per job. The wrapper
sets its own library path. Do not start the binary directly.

```bash
python -m src.gate tests/fixtures/ol-000-001/machine_assembly.step \
  --structural tests/fixtures/chamber.json --nominate-final
```

Use [the chamber request](../tests/fixtures/chamber.json) as a template.
The Python API takes `structural=path, nominate_final=True`. Without nomination
the analysis is exploratory. Each case still needs adjacent mesh evidence.
The request binds the baseline STEP hash to the verified local chamber source.
A new STEP must pass the chamber identity check described under M6. The
[fixture parameters](../tests/fixtures/ol-000-001/source/fabmachine/params.py)
supply steel properties and default atmospheric pressure. Cases may override
`pressure_MPa`. Each needs a unique identifier, regime and decreasing
`lengths_mm`. Static cases also need a named `location`, `point_mm` in local
coordinates present as a node at every level, a one-based `component`,
and for nomination a positive `allowable_mm` with a `source`.
The operator must review applicability of that evidence.

An OCP validity check, shell closure, edge incidence and self-interference
check precede meshing. The [verification policy](../src/validate/policy.json)
and [procedure](../m2-assets/reference/design-verification-procedure.md)
govern regression, convergence, mandatory finer rechecks and review.
A nominated PASS requires an attached, hashed V&V note. Each benchmark
and mesh level has a linked record. The raw solver files in the local
run directories retain diagnostic modes. Only the decision quantity and
derived predictions are reported with observed numerical spreads.
An observed spread is neither statistical coverage nor a physical error
bound. FINAL applies only to the declared decision. Review assumptions,
load paths and other failure modes, and physically test critical paths.

For declaration screening, optional `selv_V_dc` and `touch_C` are checked
against [design brief §10](../DESIGN-BRIEF.md). A declared `hv` object
requires true values for grounded, interlocked, metal and bleeders.
Physical verification remains outside this screen.

The [verified nomination](../manifests/m2/21cecf89-7ef0-48b8-b8a1-7d750ba2c974.json)
and [V&V note](../manifests/m2/21cecf89-7ef0-48b8-b8a1-7d750ba2c974.md)
capture the live results at revision 5110795. The linked child JSON files
are preserved alongside them. Raw local meshes, decks and job outputs
remain under the original run path and are excluded from Git.

## M3 systems contract

Add `--systems tests/fixtures/systems.json` to the STEP command. Each
agent and simulation edge specifies endpoints, domain and static check.
[Fixture policy](../src/systems/ol.json) lists functional assumptions,
mode axes and directed failure effects. The gate adds measured STEP contacts
using the OCP confusion tolerance, compares both submitted maps in both
directions, and enumerates the Cartesian product of states. Each state's
coverage map must reference the applicable gate checks. The example is a
synthetic coverage declaration derived from the fixture. A declared check
does not demonstrate dynamic motion. The manifest lists propagation paths
to top events for engineering review, without probabilities or certification.

## M4 regression harness

Run `python -m src.redteam tests/fixtures/ol-000-001/machine_assembly.step tests/fixtures/systems.json`.
Each [corpus entry](../src/redteam/corpus.json) changes existing declarations
to exercise a failure class from design brief §7. These synthetic analogues
do not reconstruct historical accidents. The parent records detection as
PASS only if the child gate fails with each expected finding. The conditions
in the systems example are contract assumptions, without measured seal
qualification or evidence of real controller timing.

## M5 thermal and structural co-simulation

After M2 setup, install the current requirements and run
`python scripts/stage_fmi.py` from the repository root. The script
downloads the [pinned packages](../src/sim/fmi/pins.json) on first use and
verifies the cached archives on repeat runs. It extracts the OpenModelica
and Debian compiler packages into the project venv. Q2 remains staged
artifacts with runtime hashes and pinned Python dependencies.

Run `python -m src.sim.fmi` for the standalone synthetic benchmark.
OpenModelica exports [Heat](../src/sim/fmi/Heat.mo) and
[Spring](../src/sim/fmi/Spring.mo) as FMI 2.0 co-simulation units.
FMPy exchanges temperature rise and reaction force with explicit feedback.
The force signal reduces heater power through a proportional controller.
The benchmark compares successive communication intervals and the analytic
solution of the combined linear model. The [fixture policy](../src/sim/fmi/policy.json)
defines the synthetic schedule and runtime pins. This exercise checks the
coupling implementation. It supplies no calibrated assembly prediction.

## M6 end-to-end submission

Run the following from the repository root with the environment above.

```bash
python -m scripts.fresh_design
python -m src.gate build/m6/candidate.step \
  --declarations build/m6/declarations.json \
  --systems tests/fixtures/systems.json \
  --structural build/m6/request.json --nominate-final \
  --coupled --bom tests/fixtures/bom.json
```

The [generator](../scripts/fresh_design.py) doubles the initial proximity
gap from [the aligner parameters](../tests/fixtures/ol-000-001/source/fabmachine/params.py).
It exports fresh geometry and binds the request to its content hash. It
makes no claim about exposure resolution. The chamber adapter transforms
the identified STEP part to local coordinates, checks both solid differences
against the verified chamber and meshes the submitted geometry. A difference
that leaves solid material or a failed Boolean blocks the analysis.

The equivalent Python call is `run(step, declarations=sidecar, systems=model,
structural=request, nominate_final=True, coupled=True, bom=purchases)`
from `src.gate.runner`. Use paths for each document. The optional coupled
check runs the synthetic FMI benchmark described above. It does not model
temperature inside the submitted machine. System paths and state coverage
are recorded under `systems`, FEM evidence under `fem` and `results`,
and FMI evidence under `coupling`.

The [purchasing example](../tests/fixtures/bom.json) exercises direct
approved substitutions using the [synthetic Digi-Key snapshot](../tests/fixtures/digikey/search.json).
Stock is reserved across selected SKU lines within the calculation only.
A missing price or insufficient approved stock fails the request. The
subtotal covers only quoted lines. This offline example makes no live supplier query, places no orders and
does not price manufactured parts.

Read `gate.feedback` for the cause, consequence and proposed corrective
action of each failure. Correct the input and rerun before signoff. The
verification note is attached after aggregate checks. The operator still
owns independent review, empirical recipe-DOE evidence where relevant,
and physical build and test. The gate never performs those steps.

### Reviewed M6 evidence

The [aggregate manifest](../manifests/m6/baba8eb9-8276-4fe6-9d30-827a025e7b29.json)
and [verification note](../manifests/m6/baba8eb9-8276-4fe6-9d30-827a025e7b29.md)
record the run at revision d77d145. The child solver manifests are beside
the parent. The [input archive](../manifests/m6/inputs/) includes the
generation record and matching sidecars. To replay those exact inputs,
decompress candidate.step.gz into a new directory and use the archived
request and declarations in the command above. Generated solver scratch
files are local to the original workspace. New runs produce new IDs.
