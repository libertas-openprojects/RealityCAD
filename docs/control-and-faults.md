# Test a controller and its failure modes

Open [slide.step](examples/slide.step), choose **Validate → Simulation scenario… → Open JSON…** and load [encoder.json](examples/encoder.json). Run the scenario. The example uses synthetic inputs and deliberately fails.

1. Open **Case timelines**. Case zero has a working encoder. Compare **Signal · encoder (m)** with **Signal · solid_1.position (m)**.
2. Select the first frozen case. The indicated position stays fixed while the slide moves. The proportional controller continues commanding voltage.
3. Compare **Signal · driver (V)** and **Motor applied_V**. A separate travel check reads the simulated joint directly. When it trips, power stays off even if the command remains high. The slide can coast beyond its target.
4. **Summary** lists the final positions and event sequence. The main **Timeline** and motion replay show the original scenario. Each case timeline needs its original child manifest. To replay a particular fault in 3D, remove `campaign`, set `mechanism.signals.blocks.encoder.freeze_step` to that case's onset and rerun.

For a different assembly, select the driven part and insert **Encoder fault scan**. Assign density, confirm the supply, motion axis and interface evidence, and replace the example gains, limits and timing. The template assumes a slide with a direct drive.

## Connect components

Use `mechanism.motor_interface` with a specific ID or `"auto"`. Automatic selection requires exactly one confirmed electrical feed to the joint with `per_amp`. To carry parts with that joint, put their directed mechanical interface IDs in `mechanism.rigid_interfaces`. Each child needs a material, a single parent and no separate joint. A chain can be listed in any order. Confirm that these mounts are actually rigid. STEP contact alone cannot establish that.

## Route measurements and commands

Under `mechanism.signals`, provide `source`, a map of named `blocks` and a map of `routes` from destination to signal name. The [example](examples/encoder.json) includes a complete wiring diagram in JSON. The router checks dependencies and units before motion starts. Unconnected blocks and same-step cycles are errors.

| Available input | Meaning |
|---|---|
| `<part>.position`, `<part>.velocity` | Current slide or hinge reading in m or rad and m/s or rad/s |
| `<part>.previous_contact` | Sum of the previous sample's contact normal forces in N |
| `motor.previous_current`, `motor.previous_temperature` | Last motor current in A and winding temperature in C when a winding is configured |
| `transient.node_2_V`, `transient.supply_A` | Examples of aligned ngspice voltage and current samples. Use the same time grid. This connection transfers a signal and does not add electrical loading. |

Each block takes an `input`. A `sensor` applies optional `bias`, rounds to the nearest `resolution` and delays by `delay_steps`. Before history exists it holds the first reading. A `freeze_step` holds the indicated reading from that sample onward. A `scale` multiplies by `gain` without changing units. A `proportional` controller multiplies setpoint minus input by gain and clips the command symmetrically at `maximum`. Declare `unit` and `output_unit` explicitly. A `threshold` checks whether absolute input exceeds `maximum` in the declared `unit`.

Route volts to `motor.voltage`, N or Nm to an otherwise undriven scalar joint's `<part>.effort`, or a threshold to `trip`. The latter disconnects all actuators for the rest of the run. The controller cannot exceed the declared supply magnitude. The separate DC study still checks the full supply at zero speed. A zero voltage command leaves the winding connected. A trip opens it.

## Scan sensor faults

Set `campaign.scan_sensor_freezes` to true and specify an `observe` path and source. Start with healthy sensors and omit `axes`. The gate runs the baseline, then freezes each sensor individually at every motion interval's start. A null input indicates a healthy sensor. Each child goes through check zero and retains its own findings. A fault that leaves the sampled checks satisfied still needs review. This scan excludes simultaneous failures, intermittent faults and events between samples.

## Check mechanical loads and assembly variation

- **Axial preload** — On a slide joint, add `fastener` with `source`, `stiffness_N_m`, `preload_N`, `minimum_N` and `maximum_N`. Positive displacement increases tension. The MuJoCo spring remains bilateral after unloading. Negative tension is a failure and the model cannot predict subsequent separation or thread damage.
- **Contact load** — Each entry in `mechanism.contact_limits` supplies `parts` as a pair, `max_N` and `source`. The check sums compressive normals at each sample. It cannot exclude a larger peak between samples. Welded bodies have no independent contact reaction.
- **Placement variation** — Set `mechanism.placement_mm` to a map of part IDs to world XYZ translations. Sweep individual coordinates with [signed deviations](coupled-studies.md#compare-variants-and-measurements). Dynamics, sampled STEP intersections and replay use displaced positions. Hinge pivots, static checks and other solvers keep their original coordinates. This models installation offsets and leaves solid dimensions unchanged.

See the [mechanical regression examples](../tests/test_scenario.py) for complete input objects.

## Find interacting faults

Load [combined-faults.json](examples/combined-faults.json) with [slide.step](examples/slide.step), or insert **Combined fault scan**. The baseline requires travel within a target interval. An encoder freeze can cause overshoot. Cutting power at startup prevents the overshoot but also prevents the required travel. Compare the final position and the trip events in **Case timelines**.

Use `campaign.fault_scan` instead of `axes` or `scan_sensor_freezes`. Select the failure families in `families`.

| Family | What gets injected |
|---|---|
| `sensor_freeze` | Each sensor holds its indicated value from the selected sample. |
| `power_loss` | All mechanism actuators lose power. |
| `pump_off` | Each vacuum node with positive pump speed is a separate shutdown target. |

`max_faults` sets the largest number of faults per case. The gate runs the unmodified model first, then all smaller and larger combinations up to that count. Each selected target gets an independent onset from `onsets`. Omit this list to try every interval start. Use matching time grids. Remove pre-existing shutdown or freeze settings from the targets being scanned. A scan can produce many child runs, so begin with selected onset times. The report distinguishes commanded injections from events recorded by the studies.

## Drive a slide with coupled FMI models

After [staging OpenModelica](technical-reference.md#m5-thermal-and-structural-co-simulation), load [fmi-slide.json](examples/fmi-slide.json) with [slide.step](examples/slide.step). **Timeline** plots thermal rise, spring reaction and the resulting motion. The example uses the bundled [heater](../src/sim/fmi/Heat.mo) and [spring](../src/sim/fmi/Spring.mo) with synthetic parameters.

`fmi.signals` uses the same block and route format as the controller. Connect every input. Supply positive absolute `tolerances` for every output in its declared unit. Each pass restarts both models and holds the preceding pass's routed interval-end inputs through each step. The initial guess is zero. Every output must change by at most its tolerance across all samples. If `max_iterations` runs out, the gate records the residuals and withholds the unconverged signals.

The slide receives the converged force history through `fmi.Spring.force`. The slide does not feed its displacement back to the spring. Convergence checks agreement between passes only. Test a finer time grid before interpreting the result. The example builds the bundled models. To use your own models, see [Use trusted local FMUs](#use-trusted-local-fmus).

## Inspect fastener deformation and contact

**Axial tension** applies `tension_N` to a meshed solid. Assign elastic properties and choose the supported and loaded end faces. To use simulated fastener tension, remove `tension_N` and add `"loads_at_step": {"step": 1, "fastener_joint": "solid_1"}` under `part`, as in the [axial transfer test](../tests/test_scenario.py). Use a shared clock, a slide with a fastener and opposed end faces along the slide axis. The positive force becomes outward pressure over the initial meshed end area. Under large deformation, pressure follows the changing face. This is a static snapshot. It does not update the spring stiffness or resolve threads.

**Separable contact** meshes two solids independently. Choose the supported solid as `part` and its counterpart as `contact.other`. Assign Young's modulus and Poisson ratio to both. For the preset's X direction, the supported solid's minimum X face is fixed. Its maximum X face contacts the second solid's minimum X face. The opposite end of the second solid moves axially with transverse motion restrained.

- Positive `closure_mm` drives the solids together. Negative values pull them apart. The displacement includes any initial gap.
- `penalty_MPa_mm` sets the contact pressure per millimetre of penetration. Supply a source and check sensitivity to the penalty and mesh size.
- `max_reaction_N` optionally limits the final axial support reaction. **Summary** reports the reaction and each body's peak stress. **Fields** shows displacement and stress across both meshes.

Only the selected planar faces interact. The calculation uses geometric nonlinearity and frictionless penalty contact with elastic materials. It excludes other contacts, friction, plasticity and intermediate peak loads. See the [compression and separation regression](../tests/test_scenario.py).

## Watch a PWM motor coast and brake

Open [slide.step](examples/slide.step) and load [pwm.json](examples/pwm.json) in **Validate → Simulation scenario…**. This synthetic example uses encoder feedback and a pulse-width modulated supply. In **Timeline**, compare applied voltage, winding current, stored energy and motion before and after the power cut.

Add `mechanism.inductive` to a feedback motor with a sourced `inductance_H`. Optional `period_steps` and `on_steps` set the switching pattern in motion samples. Set `driver_ohm` for the total conducting bridge resistance. The [ngspice adapter](../src/sim/drive.py) starts at zero current and carries current between intervals. During off steps and shutdown, an ideal synchronous bridge shorts the winding. Current can persist or reverse as the moving joint generates back EMF. The drive can exert braking force after power loss.

For protection use `inductive.limit_A` and `mechanism.trip_on_overcurrent`. The reference DC calculation is a separate stationary estimate. The trip uses the previous interval’s adaptive peak at the next control sample. Optional winding heat uses the interval average of resistive loss. The ideal bridge omits gate transitions and bridge temperature. Compare the half-step run and check sensitivity to sampling before interpreting the result. See the [synthetic regression cases](../tests/test_scenario.py).

## Inspect a MOSFET bridge

Open [slide.step](examples/slide.step) with [bridge.json](examples/bridge.json).
In **Switching**, choose an interval to zoom in. AH and AL are the high and
low switches on output A. BH and BL serve output B. Compare gate-source
voltage, absolute drain-source voltage, terminal voltage and current.
The slider follows ngspice samples, which can be much closer together
during transitions. **Timeline** follows motion steps. Its averages refer
to the preceding interval. Negative mean bus power indicates energy returned
to the ideal voltage source.

Choose **MOSFET bridge** for a new scenario. Verify the driven magnet,
supply, winding and thermal destination. Under `mechanism.inductive`, use
`bridge` in place of `driver_ohm`. Replace the synthetic values with sourced
device and circuit parameters. Commands select either bus polarity or zero.
Both low switches conduct during PWM off time. Shutdown disables the gates
and leaves the bus connected through the device body diodes.

The [adapter](../src/sim/bridge.py) uses four identical [ngspice VDMOS
devices](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf#page=171)
with prescribed gate ramps. Each output has a series RC path to ground
initially charged to half the supply. `dead_s` separates the end of gate
fall from the start of gate rise. The transition must fit in the motion step,
including the finer grid if refinement is on. Repeat with smaller
`max_step_s` to check sensitivity to electrical sampling.

- Set `max_vds_V` and `max_bus_A` to flag sampled peaks above your limits.
- Set `energy_tolerance_J` for the maximum absolute difference between terminal
  work and each side of the electrical energy balance per interval. Excess
  imbalance makes the calculation incomplete.
- Set `bridge_heat` on one thermal node to receive device and snubber losses.

The model assumes an ideal supply that can absorb returned power.
The basic preset uses ideal gate voltages and fixed device parameters.
The basic and electrothermal presets omit reverse recovery, wiring parasitics and avalanche.
For recovery and breakdown during motion or a temperature map inside each
device, [choose a motor bridge](volume-and-switching.md#choose-a-motor-bridge).

## Electrothermal bridge

Open [slide.step](examples/slide.step) with
[electrothermal-bridge.json](examples/electrothermal-bridge.json), or select
**Electrothermal bridge** in the scenario editor. The example uses synthetic
values. Replace them with data for your driver, devices and cooling conditions.

**Switching** shows command voltage, gate-source voltage, gate current,
stored charge, device loss and junction temperature for each transistor.
Compare the two switches on the same side during a transition. The command
can reach zero while the gate is still discharging. Command dead time alone
does not establish that the outgoing transistor has stopped conducting.

**Timeline** shows the hottest junction at each motion step. Use **Summary**
for the highest temperature recorded between steps. Compare **Mean gate
supply power** and **Mean gate resistor loss** during shutdown. The isolated
gate supply can receive energy as the gate discharges. The [energy check](../src/sim/bridge.py)
compares gate supply work with resistor heat and the change in stored charge
energy separately from the winding and bus checks.

Under `mechanism.inductive.bridge`, the two options can be used independently.

- **`gate_charge`** uses `gate_ohm` and a constant effective `input_F`.
  Gates start discharged. The [driver](../src/sim/bridge_state.py) solves
  the response to each voltage ramp and carries the final voltage into
  the next interval. Set `max_gate_A` and `max_abs_vgs_V` to check sampled
  magnitudes. Keep `max_step_s` within the gate RC time and command edge
  durations. The model omits current limiting and drain-to-gate feedback.
  See [TI's gate driver guide](https://www.ti.com/lit/eb/slyy169/slyy169.pdf#page=10)
  for the distinction between input capacitance and a full gate-charge curve.
- **`junctions`** gives each transistor a separate thermal resistance
  (`thermal_K_W`) and heat capacity (`capacity_J_K`) to fixed `ambient_C`.
  Each starts at ambient. The model integrates the device's electrical
  losses between circuit samples. At the next motion step, `resistance_per_K`
  changes its drain and source resistances by a fraction per kelvin and
  `threshold_V_K` shifts its threshold from the value at `reference_C`.
  Set `limit_C` to flag overheating. Leaving the supplied `min_C` to
  `max_C` range makes the calculation incomplete. See [Nexperia's thermal
  network overview](https://efficiencywins.nexperia.com/efficient-products/nexperia-s-foster-and-cauer-thermal-models-accelerate-thermal-design).

The separate `bridge_heat` node receives total losses including gate
resistors and snubbers. Its temperature does not change the junctions'
ambient boundary. Do not add its temperature rise to the reported junction
temperatures. The diode parameters and transconductance stay fixed. For
thermal coupling between devices, use the shared heat sink below.

Use **Time-step comparison** to inspect the effect of halving the motion
step. Reduce `max_step_s` separately to check electrical sampling. The
[regression tests](../tests/test_scenario.py) check charge continuity,
thermal response, motor feedback and limit violations.

## Shared heat sink

Open [slide.step](examples/slide.step) with [shared-sink.json](examples/shared-sink.json)
or choose **Shared heat sink** in the scenario editor. The example uses
synthetic inputs. The switches share a common sink and each high-side
device has an additional heat path to its low-side partner.

- In **Switching**, select **AH → AL (W)** and move through a switching
  cycle. Negative power means AL is heating AH. Check **AH → sink (W)**
  for heat through the mount and **sink → ambient (W)** for cooling.
- **Summary** reports the peak sink temperature, heat remaining in the
  junctions and sink, and heat released to the surroundings.
- Use **Time-step comparison** to compare sink temperature and stored
  heat at matching times. Device temperatures affect resistance and
  threshold at the next motion step. Check electrical sampling separately
  by reducing the bridge's `max_step_s`.

To adapt the example, edit `mechanism.inductive.bridge.junctions`.

| Input | Meaning with a shared sink |
| --- | --- |
| `thermal_K_W` | Resistance from each junction to the sink, including the mounting interface |
| `shared_sink.thermal_K_W` | Resistance from the common sink to ambient |
| `shared_sink.capacity_J_K` | Heat capacity of the common sink |
| `shared_sink.links` | Optional direct paths between distinct switches. Each uses `from`, `to` and `thermal_K_W`. Specify each pair once. |
| `shared_sink.include_auxiliary` | Set to true if the sink also absorbs the snubber and gate resistor losses. Defaults to false. |
| `shared_sink.limit_C` | Optional sink temperature limit, separate from the junction limit |
| `shared_sink.energy_tolerance_J` | Maximum mismatch per interval between heat input, change in stored heat and heat released to ambient |

Use data for the actual mounting and cooling arrangement. A junction-to-ambient
rating already includes cooling beyond the junction. Using it for the first
path can count part of the cooling resistance twice. See [Infineon's example
of package and mounting heat paths](https://www.infineon.com/assets/row/public/documents/24/42/infineon-coolgan-how-to-use-gan-synchronous-rectifier-sr-for-higher-power-applicationnotes-en.pdf#page=5).

The [thermal model](../src/sim/bridge_cooling.py) starts at ambient and
solves all temperatures together using the electrical samples. It treats
each junction and the sink as uniform in temperature. It cannot resolve
hot spots within a device, airflow or contact quality from STEP geometry.
The optional `bridge_heat` study remains an independent estimate. Removing
`shared_sink` restores independent cooling to ambient.

## Test a switching device

Open [slide.step](examples/slide.step) and choose one of these scenarios.
Both use synthetic device parameters. The STEP file identifies the project.
The circuit runs independently of the motor bridge.

| Preset | What to inspect in **Device pulses** |
| --- | --- |
| [Double pulse](examples/double-pulse.json) | Select **Freewheel current (A)**. The first pulse builds load current. After it ends the diode carries that current. Look for reverse current as the second pulse starts. |
| [Inductive turn-off](examples/turn-off.json) | Select **Drain voltage (V)** and click **Peak magnitude**. Compare the voltage rise with **Reverse branch current (A)** as the inductor releases energy. |

Drag the slider to compare the command and actual gate voltage at any circuit
sample. **Summary** reports the total positive charge supplied to the gate
over the whole run. For a double pulse, reverse charge integrates negative
diode current from the start of the second rise to the start of its fall.
This includes junction capacitance and leakage. Check that the entire spike
fits in the window before comparing with a datasheet. See the [Tektronix
double-pulse guide](https://map-assets.tek.com/map-assets/amr/pdf/AMR_AN_PDF_75W-61623-4_AFG_Oscilloscope_Double_Pulse_Test_App_Note_040725.pdf#page=21)
for measurement context.

Edit `transient.device_test` in the scenario.

- Replace the device, gate drive, load inductance and source description.
  Set the load resistance in `transient.resistors` between nodes 1 and 2.
- Each `pulses_s` pair gives the start of the rise and start of the fall
  in seconds. Leave enough time for turn-off and current decay.
- Set `max_vds_V`, `max_breakdown_J`, and for double pulses
  `max_recovery_A` to flag excursions. Use `transient.limit_A` for peak
  absolute supply current. Omitted limits remain unchecked.
- Reduce `transient.max_step_s` and compare peaks and integrals.
  They use the adaptive ngspice samples. The regular timeline can miss spikes.

The [circuit](../src/sim/device_test.py) runs continuously so stored charge
carries across pulses. It uses [ngspice VDMOS capacitances](https://ngspice.sourceforge.io/docs/ngspice-46-manual.pdf#page=173)
and [diode transit time and reverse breakdown](https://ngspice.sourceforge.io/docs/ngspice-43-manual.pdf#page=134).
A separate parallel diode represents avalanche. Its reported energy includes
reverse leakage over the run. The model assumes an ideal supply and fixed
device parameters. It omits wiring parasitics, heating and damage. It cannot
establish an avalanche rating or safe operating area.

## Trip a drive when a connection breaks

A [breakable bond or link](high-priority-studies.md#breakable-bond) exposes the previous sample’s break state and trial load. For example, set the mechanism’s `signals` to

```json
{"source":"Synthetic release interlock","blocks":{},"routes":{"trip":"bond0.previous_broken"}}
```

The first bond is `bond0`. Use `link0.previous_load` for the first link’s trial tension in newtons. A release at sample k becomes visible to the controller at k + 1. The trip latches. An inductive drive can still brake after shutdown.

To inject a release, set `release_step` on a connector. To compare failures across connectors, remove explicit release steps and add `connector_release` to `campaign.fault_scan.families`. The [interlock regression](../tests/test_scenario.py) compares intact, single-release and combined-release cases. An injected break counts as a failure even if the interlock works. Inspect the event times and drive output to evaluate the response.

## Find combinations of operating conditions

The [PWM example](examples/pwm.json) deliberately forbids forward travel with the supply disconnected. Open **Summary** to see transitions and inspect **Timeline** at the first prohibited sample. A shorted winding can carry current while the supply is off.

In `modes.predicates`, name a condition and specify a path starting with the study name, followed by keys or indices inside one history sample. Use `lt`, `le`, `eq`, `ge` or `gt` to compare against a number in the output’s own units. Boolean readings use zero and one. The unit label documents your choice. Selected histories must have identical times.

Each `forbidden` entry matches when all its listed conditions have the specified truth values. A new entry into that state fails the check. Campaigns record the cases that visited each state in `mode_coverage`. An unobserved combination may be physically impossible or simply missing from the test set.

## Infer motion from a component

Open [slide.step](examples/slide.step) and load [components.json](examples/components.json). This example describes the motor on the component instead of entering a separate joint. Select **Run scenario** and **Replay motion**.

Under `interfaces.components`, give each part a source and named ports. Each connection needs one `out` and one `in` port in the same domain. Leave those connections out of `physical`. RealityCAD derives the physical connections from matching port names and checks them against the separate `agent` and `simulation` declarations.

Set `mechanism.from_components` to true. A single motor’s `feed`, `kind`, `axis`, and `per_amp` specify the electrical supply, slide or hinge, world axis and effort per ampere. Hinges need a pivot. Use `rigid: true` on both ends of a mechanical connection for a mounted child that follows its parent. The output side is the parent. Assign material density to every moving part. Geometry alone cannot establish electrical continuity or rigid attachment.

## Use trusted local FMUs

**An FMU runs native code with your account’s permissions.** Only install archives you independently trust. The library separates installation from scenario selection. The digest identifies a file and cannot establish its safety.

With the [FMI dependencies](technical-reference.md#m5-thermal-and-structural-co-simulation) installed, calculate the SHA-256 digest of each approved archive and place a copy at `.venv/trusted-fmus/<digest>.fmu`. In the `fmi` study, add `models` mapping each model alias to its lowercase `sha256` and a `source` label. Use the same aliases in the port routes and output tolerances. Omit `models` to build the bundled examples.

The [library adapter](../src/sim/fmi/library.py) accepts repeatable FMI 2.0 co-simulation units with Linux x86-64 binaries and unit-bearing real ports. Each iteration starts fresh. This path does not support Model Exchange, discrete events or motion feedback into the FMU. The [regression test](../tests/test_scenario.py) imports the bundled models as local archives and checks that altered files are rejected.

## Model a sampled controller and delayed messages

Within `mechanism.signals.blocks`, place a `link` between the encoder and a `pid` controller. The following entries use the synthetic values from the [control tests](../tests/test_scenario.py).

```json
{
  "wire": {"kind":"link","input":"encoder","period_steps":2,"delay_steps":1,"initial":0,"drop_steps":[2]},
  "driver": {"kind":"pid","input":"wire","setpoint":0.001,"unit":"m","output_unit":"V",
             "kp":1000,"ki":1,"kd":0,"maximum":4,"period_steps":2}
}
```

Route `driver` to `motor.voltage`. The link sends a sample every `period_steps`, starting at zero. The receiver holds `initial` until the first delivery. Dropping a transmission leaves any earlier messages in flight. **Summary** reports the missed transmissions. The model omits bus arbitration, packet contents and physical signaling.

The PID controller holds its last command between updates. It uses derivative on measurement and a rectangular integral in seconds. The first update has no derivative or integral increment. The symmetric output limit blocks integration further into saturation. Half-step comparisons retain the controller period, transmission delay and dropped-message times.
