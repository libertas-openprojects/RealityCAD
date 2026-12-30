# Coupled studies and fault sweeps

Start with [physics setup](scenarios.md#try-a-drive-failure) and open [slide.step](examples/slide.step). Choose **Validate → Simulation scenario… → Open JSON…**. The examples below use synthetic inputs and deliberately produce **FAIL**.

For motion control, rigid mounts, contact loads and placement deviations, see [Test a controller and its failure modes](control-and-faults.md).

## Watch a motor overheat

Load [winding.json](examples/winding.json), run it and open **Scenario results → Timeline**. Choose **Motor winding_C** and drag the cursor. Watch resistance rise, the drive disconnect and current fall to zero. The winding cools after shutdown. **Time-step comparison** shows how changing the calculation interval affects motion and current.

The example connects the [motor feedback model](scenarios.md#try-a-motor-with-feedback) to an ngspice thermal network. The winding uses Joule loss from the previous interval, held constant during that interval. At each step the motor uses the updated resistance and the velocity from MuJoCo. The optional trip latches off. Internal winding temperature gives no enclosure temperature prediction.

## Check a bearing fit as the motor warms up

Open [slide.step](examples/slide.step), then load [bearing.json](examples/bearing.json) through **Validate → Simulation scenario… → Open JSON…**. Run the study. The nominal fit stays above the required clearance. The smaller bore and larger shaft leave too little room when hot, so the campaign fails. The inputs are synthetic and the [regression test](../tests/test_scenario.py) checks this outcome.

- **Summary** lists each pair of drawing dimensions in millimetres and its lowest sampled diametral clearance in micrometres. Each case has a separate gate manifest.
- **Timeline** shows the nominal run. Compare **Bearing clearance (µm)** with **Bearing temperature (°C)** and **Motor current_A**. To inspect a particular case, copy its dimensions into `mechanism.bearing`, remove `campaign` and rerun.
- Set `mechanism.refine` to `true` for **Time-step comparison**. This repeats the motor study with half the time step and compares aligned samples. The spread covers time discretization only.

For your own assembly, select the driven part, assign a material with density and insert **Bearing tolerance sweep**. Check the electrical interface, joint type and motion axis. Replace the example parameters and sources before interpreting the result.

| Input under `mechanism.bearing` | What to provide |
|---|---|
| `bore_mm`, `shaft_mm` | Bore and shaft diameters at `initial_C`. Their difference gives cold diametral clearance. |
| `closure_um_K` | Effective decrease in diametral clearance per kelvin of bearing temperature rise. A negative value models an opening gap. |
| `minimum_um` | Lowest permitted clearance. Falling below it triggers a finding. |
| `damping_curve` | Measured [clearance in µm, viscous damping] pairs ordered by increasing clearance. Use N·s/m for slides or N·m·s/rad for hinges. The study stops outside the curve. Omit fixed damping on this joint. |
| `capacity_J_K`, `loss_W_K`, `winding_W_K` | Bearing heat capacity and conductances to ambient and the winding. Both nodes use the winding's ambient temperature. |
| `source` | Traceable basis for the dimensions, drag curve and thermal parameters. |

At each interval ngspice advances both temperatures using the preceding sample's resistive and viscous losses. The updated clearance sets joint damping by linear interpolation. MuJoCo advances motion under the resulting drag and motor effort. The next velocity changes back EMF and current. This model does not predict seizure, lubrication breakdown or deformation of the STEP solids. It continues calculating after a clearance violation while the drag curve remains applicable.

## Find a pump failure

Load [pump-faults.json](examples/pump-faults.json). The solid represents the gas volume. **Summary** lists each starting pressure and shutdown step with the resulting final pressure. **Timeline** shows the base run. Each variant has its own manifest under the main run directory. The supplied measurement is synthetic.

To run the examples headlessly, use the Python environment that received the physics adapters.

```sh
.venv/bin/python -m src.gate docs/examples/slide.step --contract generic \
  --scenario docs/examples/winding.json
.venv/bin/python -m src.gate docs/examples/slide.step --contract generic \
  --scenario docs/examples/pump-faults.json
.venv/bin/python -m src.gate docs/examples/slide.step --contract generic \
  --scenario docs/examples/bearing.json
```

An intentional failure returns exit code 1. See the [scenario guide](scenarios.md) for other verdicts.

## Share a clock

Add a top-level `clock` with `dt_s` and `steps`. The mechanism, flow, transient circuit, thermal network and vacuum network inherit these values. Conflicting settings stop the run. Without a shared clock, the timeline lists the union of reported times. A dash means no sample. The timeline and flow slider follow one another. Motion replay includes readings at matching times.

ngspice solves at adaptive times. Its linearized samples drive the regular display grid. The report retains the original samples for limit checks. Missing samples from other solvers stay blank. Equal timestamps alone create no physical connection.

## Connect studies

| Connection | Settings |
|---|---|
| Motor → winding → motor | Add `winding` under `mechanism` as in the example. Supply heat capacity in J/K, loss conductance in W/K, resistance coefficient per kelvin relative to the initial temperature, ambient and initial °C, and a source. `trip_C` is optional. |
| Motor → thermal network | Use `motor: true` on the driven node instead of the winding model. This applies interpolated resistive losses without feeding temperature back. |
| Joint → thermal network | Set `damping_heat: true` on the joint's thermal node. The node receives all viscous damping power. **Timeline** plots the power in watts. |
| Joint → vacuum valve | Add a `valves` list under `vacuum`. Each entry names a slide or hinge in `joint`, two separate gas volumes in `between`, and a `curve` of [position, conductance] pairs in metres or radians and m³/s. |
| Transient circuit → thermal network | Add `transient_resistors` to a heat node with a list of zero-based resistor indices. Assign each resistor once. The heat solver interpolates the original adaptive voltage samples and computes Joule power, including pulses between display frames. Resistance stays fixed. |
| DC circuit → thermal network | `circuit: true` deposits the full initial DC supply power at the specified node. Use only when the whole declared load dissipates there. |
| Thermal or vacuum network → CalculiX | In `part`, set `loads_at_step` with an integer `step` on the shared clock. Supply `temperature_nodes` as two names for the fixed and loaded ends, or `vacuum_node` and `outside_Pa` for a positive external pressure differential, or both. Omit the corresponding manual boundary values. |
| CalculiX → fatigue | Use `scale_fem: true` for the same part under proportional linear pressure loading. Each block gives a stress-range multiplier and cycle count. The multiplier acts on the peak von Mises stress. |

Use a shared clock for motion-driven networks. Supply valve positions in increasing order across the full travel. RealityCAD interpolates the conductance curve at each motion sample and connects those values linearly in time. Travel outside the curve stops the study. A fixed link between the same volumes acts in parallel, even when the valve closes. Pressure does not push back on the joint. See the [moving valve and damping tests](../tests/test_scenario.py) for synthetic inputs.

The structural solve evaluates a single load snapshot. Geometry changes do not feed back into the gas or heat network. Review each mapping against the physical assembly.

## Study inputs

The desktop inserts editable JSON templates. Replace example parameters and references before evaluating a design.

- **Mechanism.** A scalar joint accepts `stiffness`, `frictionloss` and `damping` in SI units. A `servo` takes `setpoint`, `kp`, `kv` and `max_effort`. It uses ideal position and velocity feedback. Each `transmissions` entry names input and output joints and a signed output/input ratio. Optional `backlash` is the half-width of free travel in output units. These are soft kinematic constraints, without tooth, belt or bearing stress calculations.
- **Structural.** List face-connected solids in `bonded` to fuse them into a single perfectly bonded region. They require identical material records. `nonlinear: true` enables geometric nonlinearity. `plastic` supplies ordered [stress in MPa, equivalent plastic strain] pairs starting at zero strain. The model preserves CAD topology.
- **Natural frequencies.** Supply density, elasticity and the number of `modes`. Optional `avoid_Hz` pairs flag frequencies inside the specified bands. In **Fields**, shapes are normalized to unit peak motion. Display scale has no physical amplitude meaning. The solve omits preload, damping and forcing.
- **Electric potential.** Set `potential_V` on the loaded end. The fixed end is grounded. CalculiX solves the equivalent unit-conductivity Laplace problem for a homogeneous, charge-free dielectric with insulated sides. **Fields** shows potential and the peak gradient magnitude per element. No breakdown prediction.
- **Transient circuit.** Use [node, node, value] triples for resistors, capacitors and inductors in ohms, farads and henries. `waveform` is a list of [seconds, volts] starting at zero. `switches` entries give two switched nodes, two control nodes, voltage threshold, on resistance and off resistance. `mutual` takes two zero-based inductor indices and their coupling coefficient. This captures lumped inductive coupling, without radiated EMI.
- **Transient heat field.** Enter conductivity and density for the material. The `part.transient_heat` section takes initial temperature, specific heat in J/(kg·K) and total `watts` distributed uniformly throughout the solid. To heat a specific face, add or substitute `"flux_W_m2": {"X+": 200000}` (synthetic [slab test](../tests/test_scenario.py)). Positive flux enters every planar exterior face at the selected coordinate extreme. The loads stay constant throughout the run. Add ambient temperature and a film coefficient in W/(m²·K) for convection on all faces. Drag the field slider to inspect each CalculiX temperature field. The surface check uses every step. Static stress, if requested, uses the last field.
- **Thermal network.** Each node has a part ID, `initial_C`, `capacity_J_K`, `loss_W_K` to ambient and optional `watts`. Optional `radiation_W_K4` is the combined coefficient for exchange with ambient using absolute temperatures. Links are [part, part, W/K]. For radiation between parts, supply `radiation_links` as [part, part, W/K⁴] triples. Each coefficient must account for the geometry and emissivity of that pair. Each part has one temperature.
- **Vacuum network.** Each STEP solid represents a void. Supply initial pressure in Pa, pump speed in m³/s or a pressure-speed curve, optional `leak_Pa_m3_s` and `outgas_Pa_m3_s` and an optional final pressure limit. Links use conductance in m³/s. `pump_off_step` interrupts pumping. The isothermal network requires applicable user-supplied conductances. It does not resolve changing flow regimes.
- **Pressure channel.** Use `pressure_drop_Pa` and `density_kg_m3` instead of lid speed. The rectangular fluid volume has an inlet at minimum X and an outlet at maximum X. The other walls are stationary. Inspect kinematic pressure and speed over time.
- **Photon transport.** Under `transport`, use `energy_keV` for one energy or replace it with `"spectrum": {"source":"synthetic", "lines":[[10,1],[20,2]]}` (see [transport test](../tests/test_scenario.py)). Each line pairs energy in keV with relative photon count. The seeded sampler records each incident energy alongside the event results. Supply measured lines for your source. To model multiple blocks, map additional block IDs to library material names in `additional`. Selected volumes cannot overlap. **Fields** shows simulated particle exit points and kinetic energy on the world boundary, including secondaries. Per-event deposition is recorded for each block. This provides no exposure or shielding approval.
- **Fatigue.** Enter the slope and intercept for the supplied stress-life curve, a damage limit, and ordered [stress range in MPa, cycles] blocks. The py-fatigue adapter accumulates Palmgren–Miner damage through all blocks. It does not predict wear, physical separation or changing contact geometry.

## Compare variants and measurements

A `campaign` lists `axes` with paths to existing numeric inputs and candidate `values`. All combinations run through the gate, including check zero. A path uses object keys and zero-based list indices. `observe` starts at the child manifest's `scenario.studies` and must resolve to one number. Any failed case contributes to the parent verdict.

For dimensional tolerances, replace `values` with `deviations` containing the signed lower and upper offsets in the input's units. Each interval must include zero. The sweep tests the bounds and nominal value in combination across axes. It can miss intermediate extrema. Changing a model parameter does not regenerate the STEP file.

Supply `measurement` with value, positive uncertainty and source in the observation's units. The report compares residuals, flags absence of a match and identifies the closest sampled case. Sensitivity is the largest observed change while other inputs stay fixed. These are finite samples. The closest case requires independent validation before calibration claims.

### Which changes triggered a failure?

Include the original value on every axis. If that baseline passes or requires review, **Summary** lists the failed combinations for which restoring any subset of changes removes the failure. A baseline under review still needs investigation. The list compares gate outcomes across the sampled inputs and cannot establish the root cause of a physical fault.

### How often does the model fail?

Add a list of positive relative `weights` alongside `values` on every axis, as in [the synthetic pump example](examples/pump-faults.json). RealityCAD normalizes each list and multiplies probabilities across independent axes. **Summary** shows the weighted mean and population standard deviation of the observation, plus separate probabilities for each gate verdict. For correlated inputs use `joint_weights`. Leave weights out for unknown frequencies. All cases still count toward the gate, including rare failures. Missing observations or solver errors suppress both summaries.

See [Vibration, flow and environmental studies](high-priority-studies.md) for additional desktop presets, paired inputs and holdout measurements.

## Roadmap coverage

Each row describes what you can test today and where the result stops applying. The examples exercise synthetic cases. A passing software test alone cannot validate a physical design.

| Phase | Available now | Still open |
|---|---|---|
| S1 · Coupling | [Shared clock](../src/sim/clock.py), [iterative FMI exchange](control-and-faults.md#drive-a-slide-with-coupled-fmi-models), [trusted local FMUs](control-and-faults.md#use-trusted-local-fmus), [typed signal routes](../src/sim/signals.py), [thermal bearing feedback](../src/sim/bearing.py) and [load snapshots](../src/sim/exchange.py) | Model Exchange and feedback from motion into FMI |
| S2 · Motion | [MuJoCo joints, servos, friction and transmission ratios](../src/sim/mechanism.py) with backlash, preload springs, contact limits, breakable elastic links, [flexible block impact](../src/sim/flex.py) and [component-driven motion](control-and-faults.md#infer-motion-from-a-component), plus a separate [flexible rotor](../src/sim/rotor.py) | General flexible assemblies, concave contact, individual gear teeth, belt and bearing contact stress |
| S3 · Structures | [CalculiX bonded solids, plasticity, natural modes and forced vibration](../src/sim/part.py), [separable contact and fastener load transfer](control-and-faults.md#inspect-fastener-deformation-and-contact) | Frictional multi-body contact, threaded connections and flexible multibody dynamics |
| S4 · Heat | [Transient temperature fields](../src/sim/part.py), convection, winding feedback, [ring and winding Joule heat](high-priority-studies.md#shorted-ring), viscous and joint friction heat, pairwise radiation and [as-built fit](#check-as-built-dimensions) | Moving heat sources, heat partition between sliding surfaces and automatic view factors |
| S5 · Electrical and control | [Switched circuits, resistor heating and coupled inductors](../src/sim/networks.py), [MOSFET switching](control-and-faults.md#inspect-a-mosfet-bridge), [gate charge and junction feedback](control-and-faults.md#electrothermal-bridge), [shared heat sink](control-and-faults.md#shared-heat-sink), [device pulse tests](control-and-faults.md#test-a-switching-device), [inductive PWM motor feedback](control-and-faults.md#watch-a-pwm-motor-coast-and-brake), [sampled PID control with delayed messages](control-and-faults.md#model-a-sampled-controller-and-delayed-messages) and latched trips, [nonlinear switching and spatial die heating](volume-and-switching.md#choose-a-motor-bridge) | Simultaneous nonlinear charge and die feedback, firmware execution and bus arbitration |
| S6 · Flow and vacuum | [Meshed STEP channels and rectangular cavities](../src/sim/flow.py), rectangular k–ε flow, [sealed and multi-port argon DSMC](../src/sim/rarefied.py), vacuum valves, pump curves, gas exposure and [isothermal piston feedback](../src/sim/piston.py) | Unequal reservoir densities, arbitrary port placement, compressible flow, changing vacuum regimes and deformation feedback |
| S7 · Fields | [Charge-free electric potential](../src/sim/part.py) and current-driven coil arrays, sectioned and spatial saturable cores, [lumped hysteresis](high-priority-studies.md#hysteretic-core), [nonlinear core feedback](high-priority-studies.md#nonlinear-core-drive), [air-core winding feedback](high-priority-studies.md#air-core-drive), [sleeve eddy currents](high-priority-studies.md#eddy-current-sleeve), [moving magnet feedback](high-priority-studies.md#magnet-and-core), [aperture diffraction](../src/sim/optics.py) and [3D harmonic fields, local hysteresis and eddy heating](volume-and-switching.md#field-and-heat-calculation) | Magnetic history feeding back into the harmonic field, exterior radiation and interference |
| S8 · Particle transport | [Geant4 block assemblies](../src/sim/transport.py), energy deposition and particle exits | Arbitrary CAD geometry, continuous source distributions and independently validated dose estimates |
| S9 · Damage | [Rainflow fatigue and calibrated travel-based wear](../src/sim/evidence.py) with optional proportional stress input from FEM, edge and surface crack growth, planar plate splitting, breakable bonds and journal film bounds | Transient lubrication, wear feedback, evolving fracture surfaces and fracture-driven fragment motion |
| S10 · Faults | [Fault sweeps](../src/sim/campaign.py), [combined sensor, pump and power faults](control-and-faults.md#find-interacting-faults), connector release, minimal failing combinations, trips and [operating state coverage](control-and-faults.md#find-combinations-of-operating-conditions) | Discovery beyond declared fault families and general cascading state changes |
| S11 · Validation | [Joint input distributions, sampled output ranges and limits, sensitivities, multi-point fitting and holdouts](../src/sim/campaign.py) | Model uncertainty and independent experimental calibration |
| S12 · Inspection | [Desktop timeline](../src/desktop/timeline.py), [parameter editor](../src/desktop/parameters.py), live scenario motion, replay, field scrubbing and campaign summaries | Live streaming across all solvers while a run is in progress |

Implementation references are the [pinned solver packages](../requirements-physics.txt), [native runtime inventory](../scripts/physics-amd64.sha256), [CalculiX toolchain](../src/sim/calculix/toolchain.json), [transport binding](../requirements-transport.txt) and [scenario regression cases](../tests/test_scenario.py).

## Check as-built dimensions

Insert **As-built fit**, confirm the two part IDs and enter the required gap in millimetres. Under `fit.adjustments`, give each affected part its own deviations. RealityCAD checks the adjusted copies against every other part. Positive common volume fails even without a minimum gap. Faces can touch when the minimum is zero.

- `faces_mm` moves individual faces on rectangular blocks. For example, `{"X+":1}` moves the high X face one millimetre in positive X. Positive values always move in the positive axis direction.
- `thermal` takes `reference_C` and a heat network `step`. The part expands freely around `datum_mm` using its material’s `expansion_per_K` and the same part’s temperature.
- `rotation_deg` gives successive world X, Y and Z rotations around the datum, which defaults to the model origin. `offset_mm` translates the result last.

Use a campaign to compare combinations of deviations. **Summary** reports the adjusted clearances. The viewport and other studies retain nominal geometry. The [regression examples](../tests/test_scenario.py) use synthetic dimensions and temperatures.

## Compare several outputs in one campaign

Keep `campaign.observe` for the main chart. Add a `metrics` object to the campaign to track more outputs. For an [as-built fit](#check-as-built-dimensions) sweep, use the following synthetic example from the [scenario tests](../tests/test_scenario.py).

```json
{
  "gap": {"observe": ["fit", "minimum_gap_mm"], "unit": "mm", "minimum": 0.75},
  "overlap": {"observe": ["fit", "largest_overlap_mm3"], "unit": "mm³"}
}
```

**Summary** lists the extrema and case numbers. Optional minimum and maximum bounds are inclusive. Exceeding a bound fails the case and campaign. `simulation_verdict` preserves the original child verdict when the campaign changes it. Missing measurements prevent a complete range. With supplied input weights, the manifest also reports the weighted mean and standard deviation. These results cover sampled inputs only. They do not measure solver error or confidence in the physical model.

## Couple a piston to pressure

Select a moving part, assign its density and insert **Gas piston**. The chosen axis points in the direction of increasing gas volume. Set the effective area, initial chamber volume, inside and outside pressures, pump speed and optional leak throughput. The [example inputs](../tests/test_scenario.py) are synthetic.

**Timeline** shows the chamber pressure, volume, force and pump speed. The model updates gas inventory with ngspice and applies pressure force to the MuJoCo slide. Compare a pump running normally with a `pump_off_step` shutdown. Set `max_Pa` to check a pressure limit. The `pump_off` fault scan also covers piston pumps.

This is a single isothermal chamber with uniform pressure. It does not exchange gas with separate vacuum nodes. Check shorter motion steps for sensitivity to the held load and the assumed linear volume change.

## Trace dry friction into heat

Set a slide or hinge’s `frictionloss` in newtons or newton metres. To send dissipation to the same part in a heat network, enable `dry_friction_heat` on its heat node. You can combine this with `damping_heat`. **Timeline** reports positive dissipated power from the MuJoCo joint friction constraint. The [energy test](../tests/test_scenario.py) compares temperature rise with integrated sampled power.

A joint using bearing feedback already deposits dry and viscous losses in the bearing on the next step. It cannot also send them to a heat node. Surface rubbing between colliding parts and heat partition across contact faces are excluded.
