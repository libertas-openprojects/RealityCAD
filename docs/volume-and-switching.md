# Inspect field losses and motor switching

Run `./realitycad-desktop --setup-physics` after [desktop setup](installation.md).
Open [slide.step](examples/slide.step), choose **Validate → Simulation scenario… → Open JSON…**,
load an example below and click **Run scenario**. The inputs are synthetic.
The expected verdict is **REVIEW_REQUIRED**. For another assembly, insert
the corresponding preset and replace the example properties, dimensions,
boundary conditions and limits with sourced values.

| Question | Preset and example | Where to look |
|---|---|---|
| Where do induced currents heat the part? | [3D electromagnetic](examples/maxwell.json) | **Fields** → **Eddy heating**, then **Conductor temperature** |
| How much heat does a local magnetic loop add? | [Spatial hysteresis](examples/cell-loops.json) | **Cell B–H loops** starts on the cell with the greatest loss in watts. Compare **Hysteresis heating** in **Fields** for loss per volume. |
| How does switching affect the moving motor? | [Nonlinear switching bridge](examples/nonlinear-bridge.json) | Compare **AL recovery diode** and **AH reverse branch** in **Switching** with motor current in **Timeline**. |
| Where does a transistor heat up? | [Spatial die bridge](examples/die-bridge.json) | Select **Die AH temperature** in **Fields** and move the **Timeline** slider. Check the peak between motion samples in **Switching**. |

## Field and heat calculation

Select a single stationary STEP solid. Under `electromagnetic`, give
`surface_H_A_m` as a peak vector in model axes. The solver imposes its
tangential component on every boundary, including cavity walls. This is
useful when the driving field is known. There is no exterior mesh, radiation
calculation, coil loading or feedback into motion.

The [field worker](../src/sim/volume_worker.py) uses the
[NGSolve curl-conforming formulation](https://docu.ngsolve.org/latest/i-tutorials/unit-2.4-Maxwell/Maxwell.html).
For a homogeneous isotropic material and positive-frequency convention
`exp(iωt)`, it solves `curl curl H + iωμ(σ + iωε) H = 0` in SI units.
It recovers `E = curl H / (σ + iωε)`, `J = σE` and `B = μH`.
The manifest stores complex cell averages. The viewer shows their vector norms.
RMS current density and watts use integrals of squared magnitude within each
tetrahedron. Averaging the vectors first would lose heating from opposing currents.

With `hysteresis`, each cell drives its own [XSPICE core model](https://nmg.gitlab.io/ngspice-manual/mixed-modeandbehavioralmodelingwithxspice/analogmodels/magneticcore.html)
using H projected onto the specified axis. The [loop adapter](../src/sim/hysteresis.py)
conditions the path for two cycles, then integrates H dB around the third.
Multiplying by frequency and cell volume gives watts. Check `closure_T` and
repeat with more `steps_per_cycle`. Loop B is a separate material response.
It does not modify the linear field solution. Rotating magnetization and
magnetic domains are outside this model.

Optional `heat` combines both sources in a [finite element heat equation](https://docu.ngsolve.org/ngs24/tutorials/08_time_dep_problems.html)
at steady state. The same cooling film covers every surface. The gate
compares rejected and generated watts, checks the surface touch policy by
default and applies `max_C` to all nodes. Set `touchable` to false only
for an inaccessible part. Use `max_density_A_m2` for cell RMS current
density and `max_loss_W` for combined power.

Reduce `mesh_mm` and increase `order` separately. Inspect changes in local
peaks and total watts. A small algebraic residual and close agreement with
the CAD volume do not establish spatial convergence. Curved boundaries are
faceted. The run directory retains the STEP export, mesh, matrices and log.

## Choose a motor bridge

Both modes drive the motor through winding current and receive motion-induced
voltage. They answer different questions and cannot run together.

**Nonlinear switching** uses `mechanism.inductive.bridge.nonlinear`.
The [circuit](../src/sim/continuous_bridge.py) adds voltage-dependent
[VDMOS gate-drain capacitance](https://ngspice.sourceforge.io/docs/ngspice-46-manual.pdf#page=173),
a parallel recovery diode and a separate [breakdown branch](https://ngspice.sourceforge.io/docs/ngspice-43-manual.pdf#page=134).
Account for the intrinsic device diode when fitting both parallel branches.
Start with zero back EMF and fixed winding resistance and inductance.
The bus remains connected at shutdown. Gate and feedback transitions use
raised-cosine ramps. Check sensitivity to `max_step_s`, `feedback_rise_s`
and motion step size.

To preserve charge history, ngspice replays from the DC operating point
through each new motion sample. Long runs become expensive.
`replay_tolerance_A` checks earlier winding current endpoints.
`energy_tolerance_J` checks winding work. Use `max_reverse_A` and
`max_breakdown_J` to flag sampled reverse current and cumulative reverse
branch energy per switch. These include leakage and the recovery current
also includes displacement current. The energy reading cannot predict
device damage. External resistor loss excludes internal device losses.
Stored charge contributes to terminal work, so this mode excludes
`bridge_heat`, junction feedback, effective gate charge and passive loops.

**Spatial die heating** adds `junctions.die` to the [electrothermal bridge](control-and-faults.md#electrothermal-bridge).
Choose a solid as a template. Each transistor gets a separate thermal copy.
The [die model](../src/sim/die.py) distributes the specified heat capacity
by volume and cooling conductance over the entire surface. Use
`source_axis` of `uniform` or a signed model axis such as `Z+` for power
that increases linearly toward the positive Z face. Geometry alone cannot
identify the active layer.

The solver retains every mode of the thermal mesh and integrates linearly
interpolated power between electrical samples. **Active region** is the
source-weighted temperature used to update resistance and threshold at
the next motion step. **Junction** shows the hottest node at each electrical
sample and drives `limit_C`. The field viewer stores motion endpoints.
Optional shared-sink links connect active-region averages. Check thermal
energy balance, mesh sensitivity and time-step sensitivity. Fine meshes
require dense matrix storage. Unsampled peaks and temperature-dependent
thermal conductivity are unresolved.

## Verification

The [gate tests](../tests/test_scenario.py) use synthetic fixtures. Their
acceptance criteria are numerical regression checks, without hardware calibration.

| Capability | Evidence |
|---|---|
| 3D Maxwell | `test_volume_maxwell` requires positive loss. `test_unresolved_maxwell` requires ERROR when the residual exceeds tolerance. |
| Example resolution | `test_maxwell_example_refinement` compares integrated eddy loss at the example settings against separate changes to mesh size and order. The acceptance band is 0.5% for this fixture only. Peak cell RMS current density still changes with cell size. |
| Eddy heating | `test_spherical_eddy_limit` requires refinement to reduce error below 5% against its low-induction sphere integral. `test_field_thermal_limits` checks current, touch and internal temperature findings. |
| Local hysteresis | `test_volume_hysteresis` checks distinct cell paths, closure, saturated loop work within 1% of the analytical area and combined heat rejection. |
| Switching and motion | `test_continuous_bridge` checks back EMF, shutdown current, replay, sensitivity to diode transit time and gate capacitance, and both reverse-branch limits. |
| Spatial die feedback | `test_spatial_die` checks the gradient, peak, sink and energy balance. `test_die_limits_and_feedback` changes the heating profile and checks subsequent current and a device-specific failure. |

[Desktop tests](../tests/test_desktop.py) load all four examples through the
gate, validate the manifests and inspect the resulting controls and data.
