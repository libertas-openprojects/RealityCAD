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
