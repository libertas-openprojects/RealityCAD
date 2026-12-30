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

The default model samples quasi-static source fields in free space. For a saturating block, add a spatial core. Both omit eddy currents and motion-induced voltage. In the default model, disconnecting the mechanical drive disables its applied wrench. The independent circuit and field histories continue.

**Joint wear** maps cumulative sampled travel to a supplied `curve_m_um` of [travel in metres, wear in micrometres]. Start at zero travel and cover the full run. For a hinge, also set the sliding radius in `radius_m`. Use measurements for the same materials, lubrication, loading and environment. The study flags the first sample reaching `limit_um`. It cannot see reversals between samples or change contact geometry.

## Optical clearance and condensation

**Beam clearance** checks a straight segment in assembly coordinates. Enter endpoints and a radius in millimetres. The envelope includes rounded ends. A zero radius checks a line. Each solid is opaque unless its ID is in `transparent`. Contact with the envelope counts as blocked. Motion studies test the sampled poses. This excludes refraction, diffraction, reflections and between-sample obstruction.

For condensation risk, add `dew_point_C` to a heat node. The check compares initial and adaptive ngspice temperatures with that constant dew point. A zero or negative margin triggers a finding. A lumped temperature can miss local cold spots.

## Correlated samples and held-out measurements

In a campaign, use `joint_weights` to keep measured inputs paired. Each axis supplies an equally long `values` list. Entries at the same index describe one case. Supply one positive relative weight per case. The results omit independent-axis effects and minimal fault sets because the missing combinations were never run.

To test a fitted case, add `holdout` with its own `observe` path, `value`, `uncertainty` and `source`. The ordinary `measurement` selects the closest case. Only then does the gate compare the separate output against the held-out measurement. A mismatch fails the check. Confirm the independence and units of both measurements. Agreement at one point cannot validate other operating conditions.

The [scenario tests](../tests/test_scenario.py) include a cylindrical channel, analytical pump-down, load scaling, field reversal, beam obstruction and paired measurements. Solver versions come from the [physics pins](../requirements-physics.txt), [native runtime](../src/sim/study.py) and [CalculiX inventory](../src/sim/calculix/toolchain.json).

## Additional desktop studies

Run `./realitycad-desktop --setup-physics` to update the [optional dependencies](../requirements-physics.txt), including LightPipes, ROSS and a compatible Plotly version. Open **Validate → Simulation scenario…**, choose a preset and click **Insert study**. The inputs come from [synthetic regression cases](../tests/test_scenario.py). Replace them with data for your design and record its source. Results still require independent review.

### Flexible impact

Select a rectangular STEP block and insert **Flexible impact**. Assign density, Young’s modulus and Poisson’s ratio. Choose a clamped face in `fixed` and the number of grid cells along each axis. If a second part is present, the preset uses it as a free rigid striker. Check that it is also a rectangular block, assign its density and set its starting velocity toward the flexible part. Remove `striker` for gravity alone. Set `max_displacement_mm` to check a travel limit.

In **Fields**, scrub **Flexible displacement** at a deformation scale of one to see the computed motion of the grid vertices. In **Timeline**, compare the total normal load and the striker’s velocity. The [MuJoCo adapter](../src/sim/flex.py) couples a tetrahedral elastic grid and a rigid body through frictionless soft contact. Other solids and separate motion programs do not participate. It checks for inverted elements at each sample. It does not calculate fracture or stress. Compare finer grids and smaller time steps before interpreting results. The [synthetic tests](../tests/test_scenario.py) cover impact and gravity.

### Breakable bond

Use **Breakable bond** to see how an assembly moves after a connection fails. Model the pieces as separate STEP solids first. Verify both part IDs, the initial placement and the allowed motion. The example drives the selected part along X and holds the second part stationary. Assign density to each moving part. Set `break_N` from evidence for the connection.

A soft MuJoCo weld resists changes in relative pose. The check uses the magnitude of the translational reaction, including compression. A threshold crossing releases the weld permanently and rechecks the remaining bonds for overload at the same sample. **Timeline** shows the trial force, remaining reaction and broken state. Inspect the subsequent motion in replay.

The [separation test](../tests/test_scenario.py) uses a synthetic load. This model assumes the initial attachment even across a gap. It omits failure due to moments and cannot split a single solid, predict a fracture surface or infer strength from a crack study. Check sensitivity to time step and weld compliance.

### Breakable link

Choose two parts and assign their densities. In **Breakable link**, check both part IDs, the slide directions and the drive force. Each entry in `mechanism.links` attaches a straight elastic link between two part centers. Use `offsets_mm` for two body-local attachment offsets. Set the relaxed length, stiffness and a sourced tensile breaking force. Omit `break_N` for an unbreakable link.

In **Timeline**, a slack link carries zero tension. At the first sample reaching the threshold, the link releases permanently. **Summary** reports the cause and the motion continues with the remaining loads. The manifest retains the pre-release force in `trial_N`. Check the event time with smaller steps. This [MuJoCo model](../src/sim/links.py) omits link mass, bending, collisions and fracture of the connected solids. See the [synthetic two-slide test](../tests/test_scenario.py).

### Flexible rotor

Select a solid cylindrical shaft parallel to Z and assign density, Young’s modulus and Poisson’s ratio. Set the speed, disk properties and unbalance. Station zero is the low Z end. The final station equals the number of segments.

Enter the journal clearance, eccentricity, attitude and lubricant properties. [ROSS](../src/sim/rotor.py) calculates pressure and uses the resulting stiffness and damping at both ends of the flexible shaft. **Summary** reports the largest synchronous orbit and a lower bound on film thickness. The bound subtracts the larger bearing orbit from the static minimum gap. A bound at or below `journal.minimum_film_um` triggers a finding. This screen assumes identical journals and a prescribed operating point. It cannot establish equilibrium, stability, heating or transient rubbing.

### Turbulent channel and sealed argon

Select a rectangular solid representing the **fluid volume**. Scrub **Fields** to inspect individual cells. A blank frame means the solver has no sample at that time.

- **Turbulent channel** uses [OpenFOAM k–ε](../src/sim/flow.py) with wall functions. Supply initial and inlet turbulent kinetic energy and dissipation. Inspect the energy field alongside speed and pressure. Check near-wall resolution and time-step convergence separately. The turbulence option also works in a rectangular lid-driven cavity. Arbitrary meshed channels remain laminar.
- **Sealed argon** uses [direct simulation Monte Carlo](../src/sim/rarefied.py). Set gas and wall temperatures, initial drift and number density. Estimate parcel count by multiplying density by volume in cubic metres and dividing by molecules per parcel. Large volumes can require substantial memory. Initialization is stochastic. The gate checks conservation against the actual starting count. Inspect number density and repeat with finer cells, shorter steps and more parcels before interpreting variations. This closed box excludes pumping, chemistry and open boundaries. Argon parameters follow the [OpenFOAM v1912 examples](https://deb.debian.org/debian/pool/main/o/openfoam/openfoam-examples_1912.200626-1_all.deb), file `discreteMethods/dsmcFoam/supersonicCorner/constant/dsmcProperties`.

- **Open argon** replaces one wall with a free-stream boundary. Set `reservoir.face` to an axis and sign such as `X+`. Zero reservoir density lets molecules escape into vacuum. For incoming gas, supply a positive number density, temperature and drift vector in world coordinates. **Timeline** reports incoming and escaped molecule counts per step. Escapes are inferred from the change in parcel count and logged insertions. The reservoir stays constant and has no pump dynamics. See the [synthetic exchange test](../tests/test_scenario.py).

**Argon reservoirs** opens several distinct box faces. Each entry in `rarefied.reservoirs` sets its own face, temperature and drift. The installed OpenFOAM FreeStream model uses a common number density. Different supplied densities are rejected. Use zero for vacuum on every open face. Counts in **Timeline** combine all openings. The [exchange test](../tests/test_scenario.py) checks the inventory at each step. This preset replaces the single `reservoir` field.

### Saturable core

Enter the winding turns, magnetic path length, cross section and a B–H curve under `transient.cores`. Each pair gives H in A/m followed by B in tesla. Start at the origin and increase both values strictly. The [ngspice circuit](../src/sim/networks.py) mirrors the curve for negative excitation. Compare winding current and flux density in **Timeline**. A run outside the curve is incomplete. Set `max_T` to check a design limit. The lumped model omits hysteresis and eddy currents and does not change the separate free-space field calculation.

**Sectioned core** puts several materials or cross sections in series on one closed flux path. Each section supplies its own area, length, B–H curve, source and optional `max_T`. Compare `core0_section0_T` and `core0_section1_T` in **Timeline**. The [example](../tests/test_scenario.py) deliberately exceeds the narrower section’s limit. The circuit uses the sum of magnetomotive drops at each common flux, retaining every curve breakpoint up to the first section’s data limit. It assumes uniform flux density within each section and excludes branches, leakage, fringing and a three-dimensional field solution.

### Hysteretic core

Open [slide.step](examples/slide.step) and load [hysteresis.json](examples/hysteresis.json).
Choose **B–H loop** in the results. The horizontal axis is magnetic field
strength H. The vertical axis is flux density B. Drag the slider through
a current reversal. The highlighted trace shows the path already traveled.
At zero field, the difference between the two branches shows how previous
excitation affects the remaining flux.

Use **Hysteretic core** to insert the circuit in another scenario. The core
is a lumped magnetic path, independent of STEP geometry. Enter winding turns,
cross-sectional area, magnetic path length and the source of the parameters.
The [XSPICE core model](https://nmg.gitlab.io/ngspice-manual/mixed-modeandbehavioralmodelingwithxspice/analogmodels/magneticcore.html)
uses a symmetric loop and reflects winding voltage back into the circuit.

| Input | Meaning |
|---|---|
| `slope_span_A_m` | Field range traversed on the sloping branch between saturation levels |
| `offset_A_m` | Horizontal shift of each branch from the center |
| `saturation_T` | Magnitude of either saturation plateau |
| `smoothing_A_m` | Smoothing range at the corners |
| `flux_tolerance_Wb` | Allowed mismatch between flux change and integrated winding voltage divided by turns |

The plot uses ngspice’s internal samples. The main **Timeline** uses the
requested output grid. Reduce `transient.max_step_s` and compare the loop,
path work and peak flux mismatch. If the mismatch exceeds your tolerance,
the study reports an error. Use `max_T` on the core to check a flux limit.

Path work includes changes in stored energy. Only interpret it as cycle loss
when the magnetic state returns to its starting point. The [regression test](../tests/test_scenario.py)
uses a full synthetic cycle. The model starts from the circuit's DC operating
point. It excludes distributed eddy currents, temperature dependence and
spatial field feedback. Check minor loops and remanence against measurements.

### Spatial core

Update the physics packages with `./realitycad-desktop --setup-physics`. The [pinned solver](../requirements-physics.txt) uses [Magpylib Material Response](https://pypi.org/project/magpylib-material-response/0.16.0/) with Magpylib 6.

Choose a fixed rectangular STEP core. In **Spatial core**, check the coil location, diameter, current, probes and the grid in `magnetic.core.cells`. Replace the synthetic B–H curve and source. H is in A/m and B in tesla. Use a curve covering all cell centers. **Fields** shows the magnitude of the local B vector. An optional `max_T` checks the highest cell-center magnitude over the computed samples. Repeat with finer grids to check resolution.

The solver computes each cuboid’s polarization in response to the coils and other cells. The resulting field contributes to probe readings and to the force on a separate moving target. With a transient coil, the solver repeats this calculation at each time sample. By default the target does not magnetize the core in return. The field solution does not update the circuit. A sectioned circuit core and a spatial core are separate inputs. See the [static and transient tests](../tests/test_scenario.py).

### Air-core drive

Open [slide.step](examples/slide.step) and load [field-drive.json](examples/field-drive.json).
Use **Timeline** to compare induced voltage, coil excitation and the force along Z.
Watch what happens to current when the PWM supply turns off. Select **Coupled probes**
in **Fields** to see the winding and moving magnet together. The reference plot
shows the fixed winding alone at unit current.

For a new study, select the moving rectangular magnet, insert **Air-core drive**
and assign its material. Verify the electrical feed and winding resistance.
Set the coil positions, orientations, diameters and turns, magnet polarization,
joint axis and force evaluation mesh. The fixed coils share one series current.
Omit individual current settings. Replace the example winding inductance and
driver parameters with sourced values. Keep the ideal wire paths outside the
moving magnet throughout travel. RealityCAD does not check wire clearance.

With `per_amp` set to `"magnetic"`, [Magpylib supplies the force and torque
per ampere](../src/sim/spatial_drive.py) at each pose. A slide uses the axial
force. A hinge uses the torque about its pivot, including the moment of the
force. Multiplying that coefficient by joint speed gives the opposing voltage
for ngspice. See [MIT 6.007, lecture 3](https://ocw.mit.edu/courses/6-007-electromagnetic-energy-from-motors-to-lasers-spring-2011/b4132ccb7c2a99ab241ce8c934003642_MIT6_007S11_lec03.pdf#page=23)
for the reciprocal motor relationship. Positive converted power drives
motion. Negative power means motion is supplying electrical energy.

The [tests](../tests/test_scenario.py) cover generation, shutdown, an offset
hinge and half-step comparison. Force and voltage are held over each step.
The model assumes a single world-mounted slide or hinge, fixed magnet
polarization and no magnetizable core. For circular eddy currents, add a
[conductive sleeve](#eddy-current-sleeve). The default drive omits
hysteresis and switching transients. For gate transitions, use the [MOSFET bridge](control-and-faults.md#inspect-a-mosfet-bridge). The time-step comparison cannot establish
physical accuracy.

### Nonlinear core drive

Open [slide.step](examples/slide.step) with [core-drive.json](examples/core-drive.json).
Compare **Differential inductance** and **Induced voltage** in **Timeline**.
The former describes how the winding responds to a small change in current.
The latter comes from motion. The **Coupled core** plot in **Fields** includes
the current flowing after shutdown. The zero-current reference omits the magnet.

To configure your own drive, select the moving rectangular magnet and insert
**Nonlinear core drive**. Check the electrical feed and the fixed core part ID.
Set the winding geometry, air inductance, target polarization, material data
and joint axis. The inductance input must exclude the core contribution.
Supply a reversible B–H curve that covers the operating range and the
additional current probes.

The [adapter](../src/sim/core_drive.py) solves force and torque at the actual
winding current. It also solves nearby currents to estimate the local slope
of force or torque. Multiplying that slope by joint speed gives motion EMF
from the [magnetic coenergy relationship](https://www.ocw.mit.edu/courses/6-061-introduction-to-electric-power-systems-spring-2011/6_061_s11_textbook.pdf#page=106).
The circuit uses the resulting voltage and differential inductance over the
next interval. Mechanical power and motion EMF times current are reported
separately. Energy can also move into and out of the magnetic field.

Under `magnetic.core.winding_feedback` set the following values.

| Setting | Meaning |
|---|---|
| `probe_A` | Current increment for centered slope checks. The solver repeats at half the increment. |
| `quadrature_order` | Radial integration order for flux through the circular turns. The adapter repeats with twice the order. |
| `flux_tolerance_Wb` | Maximum mismatch in external flux linkage, integration spread or estimated effect of changing the probe width and integration order. |

**Winding flux mismatch** compares the measured change in flux linkage through
the winding surfaces with the change predicted from current and motion.
An excess gives an error. Inspect the core mesh, current probes, integration
order and time step. The [tests](../tests/test_scenario.py) compare the
voltage coefficient with a separate displacement calculation and check the
circuit current against the local RL response.

This study uses one world-mounted slide or hinge and the ideal inductive
driver. It excludes the transistor bridge, shorted rings, hysteresis,
eddy currents and total stored magnetic energy. Keep winding paths clear
of the solids. The numerical comparisons cannot establish physical accuracy.

### Shorted ring

Open [slide.step](examples/slide.step) with [shorted-ring.json](examples/shorted-ring.json).
In **Timeline**, compare **Ring current**, **Ring force** and **Ring loss, previous
interval**. The first current pulse comes from the changing winding current.
As the magnet moves, it also induces a voltage in the ring. Set
`magnetic.shorted_ring.coupling` to zero and rerun to isolate the effect of
motion. **Coupled probes** includes the ring field.

The **Shorted ring** preset extends the air-core drive with a fixed circular
conducting path. Set its location, orientation, resistance, inductance and
coupling to the series winding. Supply the source for those values. Orient
the loops so positive currents correspond to positive mutual coupling.
The [adapter](../src/sim/spatial_drive.py) accepts zero for independent
inductors and positive coefficients below unity for the [ngspice coupled
inductors](https://ngspice.sourceforge.io/docs/ngspice-46-manual.pdf#page=87).
It does not derive coupling from geometry. Stored energy includes both
inductors and their mutual term. **Converted power** includes both forces.

Check which STEP part receives heat. Set `ring_heat` on a single thermal
node to deposit all ring losses there. The winding and heat study must share
a clock. The [thermal adapter](../src/sim/networks.py) interpolates Joule
power from the circuit solver's internal time samples. This also applies
to `motor` heat from an inductive drive. See the [insulated energy balance
test](../tests/test_scenario.py).

Use this model for a known closed conducting path. It cannot resolve current
distribution in a metal plate, skin effects or changes in ring resistance
with temperature. The selected thermal node represents the heat destination.
Its shape does not define the ring geometry.

### Eddy-current sleeve

Open [slide.step](examples/slide.step) and load [eddy-sleeve.json](examples/eddy-sleeve.json).
Run the study and open **Sleeve**. Each box represents a circular path through
a cross-section of the metal. Read from the bore outward across a row and
from the bottom up along the sleeve. The headers give cell centers relative
to the sleeve center. Cells are numbered from the bottom left across each row.

- **Current density** shows the signed value at the selected motion sample.
  The scale stays fixed while you scrub. Compare with coil excitation in
  **Timeline** and the combined field in **Fields**.
- **Peak |density|** includes the circuit solver's internal samples during
  the preceding interval. **Peak magnitude** jumps to the end of the
  interval containing the largest reading. A limit finding gives the
  individual circuit sample time.
- **Mean loss** shows the average heating power per cell over the preceding
  interval. Check **Sleeve loss** in **Timeline** for the total. The example
  sends that power to one thermal node via `ring_heat`. The table does
  not predict local temperatures.

For a new study, select the moving magnet and insert **Eddy-current sleeve**.
Assign density and replace the synthetic inputs. Under `magnetic.eddy_sleeve`,
set the center, inner and outer radii, height, resistivity and source. Coils
must share the sleeve's Z axis, face +Z and stay outside the metal. Enter
the winding self-inductance in `mechanism.inductive.inductance_H`. Optionally
set `max_density_A_m2` to flag each cell exceeding your specified limit.

The [sleeve model](../src/sim/eddy.py) averages the [coaxial loop inductance
kernel](https://dlmf.nist.gov/19.34) over each cell cross-section in SI units.
The matrix starts with the winding, followed by the cells in table numbering
order. ngspice solves these mutually coupled paths together. The magnet's
motion induces voltage in each path. The current in each path contributes
to the force, probe field and stored energy.

Check resolution before interpreting a peak.

1. Increase `radial_cells` and `axial_cells`. Compare total heat, peak
   density and winding current. A coarse grid can hide surface concentrations.
2. Reduce `max_step_s` for electrical transients. Use `mechanism.refine`
   for a separate comparison at half the motion step.
3. Increase `quadrature_order` for the inductance integrals. RealityCAD
   compares the requested order with twice that order, uses the finer
   matrix and rejects a difference above `tolerance_H` in any entry.
   Agreement alone cannot establish physical accuracy.

This model assumes a stationary, nonmagnetic, continuous sleeve with fixed
resistivity. Current is uniform within each cell and flows around the axis.
Force and probe readings use center filaments. Slots, noncircular paths,
magnet clearance and sleeve fit to the STEP model are unchecked. See the
[regression tests](../tests/test_scenario.py) for the independent flux,
circuit, subdivision and heating checks.

### Magnet and core

Open [slide.step](examples/slide.step) and load [magnet-slide.json](examples/magnet-slide.json).
In **Timeline**, compare coil excitation, **Magnetic Fx**, **Coupled core peak** and
slide position. The example cuts coil current during the run. The permanent
magnet still attracts the core. In **Fields**, drag the time slider to see
where flux density changes. The plots marked **reference** show the original
excitation without the moving magnet or the mechanical power cut.

For your own assembly, select the moving rectangular magnet and insert
**Magnet and core**. Assign its material and check the fixed core part ID,
joint axis, polarization, coil geometry and B–H data. Replace the synthetic
values. Vary the force mesh, core cell grid and time step to check sensitivity.

With `magnetic.core.target_feedback` enabled, [the field adapter](../src/sim/fields.py)
uses the current MuJoCo pose and a fixed polarization in the magnet's local
frame. Magpylib Material Response solves for the core cells. Magpylib then
computes the force and torque from the cells and coils alone. Probe readings
include the magnet as well. The optional core limit `max_T` applies to the
coupled samples in `mechanism.history[].coupled_field`.

This model assumes instantaneous core response and immediate removal of coil
current on shutdown. It excludes eddy currents, hysteresis, demagnetization
of the moving magnet and voltage induced in the circuit. The [regression
cases](../tests/test_scenario.py) use synthetic inputs.


### Edge crack and surface crack

Select a rectangular specimen and set the width direction. For **Edge crack**, enter crack length. For **Surface crack**, choose a separate thickness direction and enter depth and half-length. Replace the load blocks and material growth constants. **Summary** reports the last dimensions and why [growth stopped](../src/sim/evidence.py). This study tracks dimensions under tensile loading. It leaves the STEP shape and load path unchanged.

### Plate separation

Choose **Plate separation** to export a possible failure geometry for a rectangular specimen with a center or edge through crack. Specify a plane perpendicular to the tensile direction with `separation.normal` and give its position as a fraction of the plate length measured from the low coordinate. Include a source for the assumption. The [example test](../tests/test_scenario.py) checks the two fragment volumes.

Only a toughness termination triggers the split. **Summary** gives the location of `separated.step`. Open it as a new model to inspect the two touching fragments and define new loads or motion. Only the specimen is exported. The original assembly stays intact. The plane and complete separation are assumptions. Crack paths, fracture energy and fragment motion are outside this calculation.

### Aperture diffraction

Set the wavelength, aperture diameter and propagation distance. **Fields** shows relative intensity in the local detector plane. Add a centered detector radius and `min_fraction` to check captured power. Repeat with a larger window and finer sampling to check for periodic wraparound and resolution errors. [LightPipes](../src/sim/optics.py) propagates a monochromatic plane wave through an ideal circular aperture. STEP obstructions, polarization and absolute power are outside this calculation.

### Calibration sweep

Open [slide.step](examples/slide.step) and load [calibration.json](examples/calibration.json). The example compares candidate resistance values against synthetic current samples. **Summary** identifies the best case. In the manifest, inspect each case’s `fit` residuals and the selected cases’ `validation` residuals.

Replace the readings with sourced values and positive uncertainties in matching units. Use distinct observation paths for fitting and validation. The [campaign](../src/sim/campaign.py) minimizes the root mean square of residuals divided by their uncertainties using only the fit readings. It checks every tied winner against the held-out readings. A selected case outside any supplied interval fails. Selection is limited to the sampled cases. Verify measurement independence and units separately. The example provides no experimental validation.

### Import circuit measurements

1. Open a transient circuit with a campaign, or insert **Calibration sweep**.
2. Use [readings.csv](examples/readings.csv) as the format. Replace the synthetic values, uncertainties and source labels. Use one row per signal and sample. Mark each row `fit` or `validation` and include both groups.
3. Choose **Import readings…**. This replaces the calibration entries in the editor. Save the scenario to keep a copy. The imported UTF-8 CSV and its SHA-256 digest travel with the scenario and its manifest.
4. Run the study and inspect the winning cases in **Summary**. Each case’s fit data includes predictions and residuals. The selected cases also include the held-out comparisons.

Use the transient history’s zero-based sample index and grid time in seconds. Every case must use matching times. The import accepts ampere, volt and tesla channels ending in `_A`, `_V` and `_T`. It performs no unit conversion or time interpolation. The digest checks content consistency. It cannot verify instrument accuracy or independence of the readings.

### Compare a coil with a published experiment

Open [slide.step](examples/slide.step) and load [coil-measurements.json](examples/coil-measurements.json). The STEP file identifies the example project. Only the circular coil and probe coordinates enter the field calculation. The [experiment and Figure 2](https://arxiv.org/pdf/1704.01686) supply the winding count, current, mean radius and measured axial field markers. The example rotates the experimental axis from y to Z.

**Expect a failed comparison.** The [regression test](../tests/test_scenario.py) checks that the fitted diameter is 202 mm among the three candidates derived from the reported radius of 10.3(2) cm. All four held-out positive-axis readings exceed predictions by more than the graphical comparison interval. These are points from the same experiment. They do not establish independent instrument calibration or validate a magnetic core.

The readings are approximate. To reproduce them, render the last page at 1.5 pixels per PDF point. In the main plot, the origin is approximately (505, 806.5) pixels from the top left. The horizontal axis spans 600 pixels over 600 mm and the vertical axis spans 267 pixels over 2.5 mT. The selected experimental marker centers in pixels are (459, 627), (479, 586), (505, 562) for fitting and (553, 616), (602, 697), (653, 746), (705, 767) for validation. The campaign uses a three-pixel vertical half-width as an explicit graphical screening choice based on the marker size. This is not a statistical uncertainty estimate. It excludes position uncertainty, correlated measurement errors and model bias.
