# Simulation scenarios

A scenario combines the stationary STEP check, material assignments and selected studies in one report. Use it to compare a requested movement with what a drive can achieve, or to inspect temperatures, stress and other calculated fields.

[Try a winding trip, run a pump fault sweep or connect several studies](coupled-studies.md).

For motion with feedback, try the [component-driven slide](control-and-faults.md#infer-motion-from-a-component) or [PWM motor during power loss](control-and-faults.md#watch-a-pwm-motor-coast-and-brake). Both use [slide.step](examples/slide.step).

[Inspect 3D electromagnetic fields, local hysteresis, heating and motor switching](volume-and-switching.md).

## Try a drive failure

After [desktop setup](installation.md), run these commands from the project folder on Linux x86-64. The installer uses pip and dpkg-deb. It downloads the [Python adapters](../requirements-physics.txt) and [pinned Debian packages](../scripts/physics-amd64.sha256) into the project environment.

```bash
./realitycad-desktop --setup-physics
./realitycad-desktop docs/examples/slide.step
```

1. Choose **Validate → Simulation scenario… → Open JSON…** and select [slide.json](examples/slide.json).
2. Click **Run scenario**. Open **Scenario results → Summary**. The supply exceeds the example trip limit, so the motor gets no power and the slide misses its target.
3. Reopen the scenario and change `limit_A` to `2`. Run again and choose **Replay motion**. The slide now reaches its target. The study still requires review.

The [STEP model](examples/slide.step) and all numbers in this example are synthetic. Editing a limit here demonstrates a fault path. A real limit needs an independent engineering basis.

## Try a motor with feedback

Open the same [slide](examples/slide.step), then load [feedback.json](examples/feedback.json) in **Validate → Simulation scenario…**. Run the study and choose **Replay motion**. Step through the frames to see how current and back EMF change as the slide accelerates. All example values are synthetic.

For your own model, select the moving solid, assign its material and choose **Motor with feedback → Insert study**. Check the supply and driven part IDs in the example wiring. The template assumes the first other solid represents the supply. Replace the placeholder wiring, source and physical values before interpreting a result.

- The circuit has one winding resistor between nodes 1 and 0. The `motor_interface` identifies an electrical link from the supply to the single joint using `per_amp`.
- At each motion sample, ngspice uses the joint velocity and reciprocal SI motor constant to calculate back EMF and current. MuJoCo uses that current to drive the next step. The constant is in N/A for a slide or N·m/A for a hinge. Opening the drive cuts current. A trip remains latched.
- With `refine` enabled, **Time-step comparison** shows the range of positions and currents observed at matching times on the original and half-step grids. Target times and scheduled power loss stay fixed. A failure on either grid counts. These ranges measure sensitivity to the step size. They do not bound physical error.

This model uses a resistive winding and an ideal DC source. It omits inductance, switching, servo control and saturation. A separate magnetic study cannot run alongside this feedback loop.

## Check assembly interfaces

Choose **Assembly interfaces** to compare the physical inventory, design intent (`agent`) and solver mapping (`simulation`). Give each interface a unique ID and the same ordered triple of source, destination and domain in each applicable layer. Use mechanical, electrical, fluidic, thermal, optical or vacuum. Include a reference for the physical inventory in `source`.

RealityCAD adds static STEP contacts to the physical inventory. For a contact between solid_1 and solid_2, include `"contact/solid_1/solid_2": ["solid_1", "solid_2", "mechanical"]` only in the agent and simulation maps. Contact names use the part IDs in alphabetical order. A mismatch fails the check. Hidden wiring, seals and other connections still require independent evidence.

On the command line, put the `interfaces` object in its own file with the STEP file's `model_sha256` and pass it with `--contract generic --systems path/to/interfaces.json`. Use either this file or the inline inventory. If you also define failure paths, their IDs, directions and domains must match. Every listed consequence needs an incoming path.

## Policy and confidence

The gate treats a circuit as SELV unless you explicitly set `supply_class` to `HV`. An HV request requires the containment declarations in a separate `--declarations` file. An explicit SELV voltage must agree with the supply magnitude. Thermal studies default to all exterior surfaces being touchable. Use `touchable: false` only for an inaccessible solid. The report records this exclusion.

The [project policy](../src/gate/constraints.json) screens declared supplies and prescribed touch temperatures before loading geometry. Heat studies also check the calculated exterior node temperatures. Material-only runs require review because mass uses nominal volume and user-supplied density.

## Use your own STEP file

Open the model and choose **Validate → Simulation scenario…**. Click **Run scenario** immediately to check stationary overlap alone. This works even if the preset assembly profiles are unavailable.

Select a solid on the left. To calculate mass, enter a material, its source and density in kg/m³, then click **Assign material**. Add the properties needed by your study before assigning. Repeating this replaces the selected solid’s material.

For a mass range, add a `mass_inputs` object inside that solid’s material in the JSON editor. Provide `volume_mm3` and `density_kg_m3` as positive [lower, upper] pairs, plus a `source` for those bounds. Each pair must contain the nominal value. **Summary** shows the range implied by the supplied bounds. Verify those bounds independently. Dynamics still uses nominal density and STEP geometry.

Choose **Insert study** to add editable example inputs on the right. Replace example values with your own. The JSON on the right is what runs. Remove a section to drop a study. Each section can occur once. **Save as…** saves the inputs. The file hash prevents reusing part IDs after the STEP file changes.

## Choose a study

| Study | Inputs and scope |
|---|---|
| Prescribed motion | **Include current motion program** checks your programmed poses. The moving part follows the specified path through obstacles. |
| Driven joint | MuJoCo computes the motion of supported solids under gravity, effort, contact and friction. See the joint settings below. Choose this or prescribed motion. |
| Failure paths | Link two solids, select the interface domain and name a possible downstream effect. A failure on the source solid flags paths to the listed consequences. Inspect the initiating finding before drawing conclusions. The downstream effects are hypotheses. |
| DC circuit | ngspice solves an ideal voltage supply between nodes 1 and 0. Each resistor is `[from, to, ohms]`. Node 0 is ground. `limit_A` flags excessive supply current. |
| Magnetic loop | Magpylib samples a circular current loop parallel to XY at `probes_mm`. Omit `current_A` to use the calculated DC current. A moving magnet requires the target settings below. |
| Pressure and heat | [Set up CalculiX and Gmsh](installation.md#optional-chamber-analysis). Select one solid with disjoint planar end faces at coordinate extremes. For example, X− selects the minimum X face. Enter a mesh size in mm. |
| Lid-driven flow | OpenFOAM treats the selected rectangular volume as fluid. The upper Z face moves along X. Supply cell counts, kinematic viscosity, lid speed, time step and step count. This is a closed laminar cavity. |
| Crack growth | py-fatigue models an existing central through-crack in a rectangular plate. Choose the width axis and initial half-length in mm. Provide sourced Paris coefficients for MPa√mm and mm/cycle, toughness and ordered `[minimum MPa, maximum MPa, cycles]` blocks. |
| Photon transmission | xraylib estimates the unscattered fraction through one block using the supplied compound and assigned density. |
| Photon transport | Run `./realitycad-desktop --setup-transport` after physics setup. Geant4 tracks a centered beam and electromagnetic secondaries. Select G4_Al, G4_Fe, G4_Cu or G4_WATER. This study uses the library density. Inspect energy deposited per incident photon and the sampling error. |
| Recipe evidence | Enter measured samples, their sources, units and uncertainty. Use the same condition names and units for the request and samples. Only exact matches count. An out-of-range reading fails. Missing evidence, uncertainty crossing a bound and unverified measurements require review. |

The transmission study uses a single block. Transport can include additional rectangular solids. Neither establishes dose or shielding safety. Recipe evidence supports human review of wafer measurements. RealityCAD cannot simulate semiconductor fabrication or validate the measurement source.

### Joint settings

Dynamics accepts boxes, full cylinders, spheres and convex polyhedra with planar faces and straight edges. Concave shapes are rejected. Undeclared parts stay stationary. Assign a density to each declared body. List parent bodies before their children. A joint can be a `slide`, `hinge`, `free` body or `fixed` attachment. Free bodies attach to the world.

- Use X, Y or Z for the axis. Give hinges a `pivot_mm` in the original model coordinates.
- Enter `range` and target `bounds` in metres for slides or radians for hinges, relative to the starting pose. A target checks the joint coordinate at the specified step.
- Use `effort` in N or N·m, or set `per_amp` to scale the DC supply current. Optional `damping` opposes velocity.
- Set `power_loss_step` to cut drive input from that step onward. Set `trip_on_overcurrent` to true with a circuit limit to cut input on overload.
- To drive a moving block magnetically, add a `target` to `magnetic` with its part ID, `polarization_T` vector, `mesh` count and `epsilon_m` for force evaluation. The force and torque update with the body pose.

Without a motor interface, electrical input flows one way. A [sectioned core](high-priority-studies.md#saturable-core) can change the current driving a loop through `transient_A`. Use a [spatial core](high-priority-studies.md#spatial-core) to include the field of a fixed magnetizable block. For a winding driven by motion-induced voltage, use the [air-core drive](high-priority-studies.md#air-core-drive) or [nonlinear core drive](high-priority-studies.md#nonlinear-core-drive). The separate transient circuit remains one-way.

Use [breakable bonds or elastic links](high-priority-studies.md#breakable-bond) to simulate loss of a connection between parts. Soft contact can produce small penetrations. The STEP check reports every detected positive overlap. Motion between dynamic samples remains unresolved.

### Heat and pressure

Use `temperatures_C` for the support and opposite end, with conductivity in W/(m·K). Use `pressure_MPa` for a normal load with Young’s modulus in MPa and Poisson ratio. Remove either input for a single study. If both are present, enter thermal expansion per kelvin. The steady temperature field feeds the linear elastic solve, with the support temperature as the stress-free reference. An optional `allowable_MPa` checks peak von Mises stress. Plasticity requires an explicit material curve. Crack growth runs separately.

## Read the report

**Summary** shows readings, events and failures. In **Fields**, drag to rotate samples, change the deformation scale, or scrub calculated flow steps. Colors use the displayed range. Deformation scale affects the picture only. **Replay motion** shows computed poses after the run. **Raw data** contains the underlying samples.

Open **Checks and limits** before using the results. A failed limit or overlap produces **FAIL**. Missing dependencies or invalid inputs produce **ERROR** unless another check has already established failure. Independent studies continue. Physics studies require review even when no limit is exceeded. Mesh and time-step convergence, calibration, physical testing and certification remain outside these exploratory studies.

## Run without the desktop

Use the same Python environment that received the adapters. If the launcher created a separate desktop environment, use `.venv/desktop/bin/python` in place of `.venv/bin/python`.

```bash
.venv/bin/python -m src.gate docs/examples/slide.step \
  --contract generic --scenario docs/examples/slide.json
```

The example intentionally returns exit code 1. The command prints the manifest path. Use `--contract ol-000-001` for the reference assembly and its fit checks. A saved motion program also works as the scenario file. Use `--declarations` for a separate process inventory. The policy screen runs before geometry and solver work.

The [toolchain inventory](../src/sim/calculix/toolchain.json), [physics pins](../requirements-physics.txt), [transport binding](../requirements-transport.txt) and [CERN data inventory](../scripts/stage_transport.py) identify the implementations used. The scenario and manifest retain input values, solver versions, timing, skipped checks and limits.
