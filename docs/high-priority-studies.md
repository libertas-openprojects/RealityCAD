# Vibration, flow and environmental studies

Open [slide.step](examples/slide.step), then choose **Validate → Simulation scenario… → Open JSON…**. These examples use synthetic data. Select **Run scenario** and compare samples in **Timeline**. For a different model, use **Insert study** and replace the example parameters, part IDs and sources.

| Example | What to inspect |
|---|---|
| [Forced vibration](examples/vibration.json) | In **Fields**, drag the time slider to see displacement and stress change. **Timeline** shows signed probe stress. **Summary** reports the accumulated fatigue damage. |
| [Transient coil](examples/coil.json) | Compare supply current, magnetic force and slide position. The force changes direction with the current. **Fields** colors show field magnitude, so use the signed force in **Timeline** to see direction. |
| [Gas exposure](examples/gas-exposure.json) | **Summary** reports integrated pressure. This example deliberately fails its exposure limit. |

## Forced vibration and fatigue

Select **Forced vibration** and assign density, Young's modulus and Poisson ratio. Check the fixed and loaded faces. Set the shared clock, then enter one pressure in MPa per sample, including zero at the start. Positive pressure compresses the loaded face. The solver interpolates between samples. Include trailing zeros to see motion after release.

CalculiX uses direct time integration of a linear elastic solid starting at rest. The motion is undamped. Results cover the supplied time history. Check mesh and time-step sensitivity before using a peak. Set `part.vibration.max_displacement_mm` to flag excessive displacement. An assigned material stress limit applies to every computed step.

The optional `stress_probe` selects a one-based element, integration point and normal axis. The mesh belongs to that run. Recheck the probe location after remeshing. With `fatigue.rainflow` enabled, py-fatigue counts the signed history at that point, including residual half cycles. Supply a stress-life curve and damage limit. This excludes mean-stress correction, multiaxial fatigue, wear and crack propagation. Remove the fatigue section if you only want vibration.

## STEP flow channel and vacuum

For **STEP flow channel**, select one solid representing the fluid volume. Provide planar inlet and outlet faces at the smallest and largest X coordinates. All remaining faces are stationary walls. Supply `mesh_mm` instead of block cell counts. Gmsh creates linear tetrahedra, OpenFOAM checks the imported mesh, and the desktop displays solver cell centers. Check the curved-wall approximation with finer meshes. This study assumes laminar incompressible flow. It does not cover turbulence or molecular flow.

In **Gas exposure**, a vacuum node accepts either a constant pump speed or a `pump_curve` containing [pressure in Pa, speed in m³/s] pairs in increasing pressure order. Cover the full pressure range. An optional `outgas_profile` supplies [time in seconds, throughput in Pa·m³/s] pairs spanning the run. Both curves use linear interpolation.

Set `max_exposure_Pa_s` to integrate pressure over time and compare against a supplied limit. To assess one contaminant, model its partial pressure and use appropriate gas-specific data. Total pressure alone cannot identify a contaminant or its deposition rate.

## Magnetic drive and wear

**Transient coil** connects ngspice current samples to Magpylib and applies the resulting force and torque to a moving cuboid magnet in MuJoCo. Assign its density and check `polarization_T`. Coil centers and diameters use millimetres. Each circular filament starts in the XY plane. Optional `rotation_deg` gives extrinsic X, Y, Z rotations in degrees. `turns` represents coincident turns. Choose a constant `current_A` or name a transient current such as `supply_A` or `L0_A` in `transient_A`.

The model samples quasi-static source fields in free space. It omits core saturation, eddy currents and motion-induced voltage. Disconnecting the mechanical drive disables its applied wrench. The independent circuit and field histories continue.

**Joint wear** maps cumulative sampled travel to a supplied `curve_m_um` of [travel in metres, wear in micrometres]. Start at zero travel and cover the full run. For a hinge, also set the sliding radius in `radius_m`. Use measurements for the same materials, lubrication, loading and environment. The study flags the first sample reaching `limit_um`. It cannot see reversals between samples or change contact geometry.

## Optical clearance and condensation

**Beam clearance** checks a straight segment in assembly coordinates. Enter endpoints and a radius in millimetres. The envelope includes rounded ends. A zero radius checks a line. Each solid is opaque unless its ID is in `transparent`. Contact with the envelope counts as blocked. Motion studies test the sampled poses. This excludes refraction, diffraction, reflections and between-sample obstruction.

For condensation risk, add `dew_point_C` to a heat node. The check compares initial and adaptive ngspice temperatures with that constant dew point. A zero or negative margin triggers a finding. A lumped temperature can miss local cold spots.

## Correlated samples and held-out measurements

In a campaign, use `joint_weights` to keep measured inputs paired. Each axis supplies an equally long `values` list. Entries at the same index describe one case. Supply one positive relative weight per case. The results omit independent-axis effects and minimal fault sets because the missing combinations were never run.

To test a fitted case, add `holdout` with its own `observe` path, `value`, `uncertainty` and `source`. The ordinary `measurement` selects the closest case. Only then does the gate compare the separate output against the held-out measurement. A mismatch fails the check. Confirm the independence and units of both measurements. Agreement at one point cannot validate other operating conditions.

The [scenario tests](../tests/test_scenario.py) include a cylindrical channel, analytical pump-down, load scaling, field reversal, beam obstruction and paired measurements. Solver versions come from the [physics pins](../requirements-physics.txt), [native runtime](../src/sim/study.py) and [CalculiX inventory](../src/sim/calculix/toolchain.json).
