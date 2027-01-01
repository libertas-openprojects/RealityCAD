# RealityCAD user guide

Use RealityCAD to [design a parametric part](docs/modelling.md), inspect a
STEP model, test motion or run a simulation.

[Setup](#setup) · [Controls](#desktop-controls) · [Measurements](#measurements) ·
[Motion](#motion) · [Results](#results) · [Assembly checks](#assembly-checks) ·
[Export](#save-and-export) · [Shortcuts](#tools-and-shortcuts) ·
[Browser](#browser-viewer) · [Command line](#command-line) · [Troubleshooting](#troubleshooting)

## Setup

On a Linux desktop with Python 3.11 and `venv`, or with `uv`, run these
commands from the RealityCAD folder.

```bash
./realitycad-desktop --setup    # Install once
./realitycad-desktop            # Launch
```

For a desktop icon, run `./realitycad-desktop --shortcut` and open
`build/gui/RealityCAD.desktop`. Recreate it if you move the folder.

### Create a part

Choose **1 · Modelling** on the left rail or press **Alt+1**. Choose
**New sketch**, draw a rectangle and choose **Extrude**. Press **Ctrl+S**
to save the editable `.rcad` project.

**Send to inspection** opens a STEP snapshot in **5 · Inspect**. Return
with **Alt+1** to keep editing. Click **Outdated** in the status bar to refresh the snapshot.

To replace a profile without deleting the solids that use it, select the
sketch and choose **Sketch → Edit sketch in draft**. Choose **Apply draft**
to rebuild, or **Cancel draft** to leave the model unchanged. Use **File →
Name current revision** to keep a version you can restore later.
**Ctrl+N** starts a new project. See [sketch controls, constraints and solid tools](docs/modelling.md).

Open [plate.rcad](docs/examples/plate.rcad) with **File → Open RealityCAD
project…** to try an existing model. Double-click **width** in History
to resize the plate and its dependent features.

For studies that follow design edits, open [linked-bar.rcad](docs/examples/linked-bar.rcad).
Choose **Project studies**, run **Mass**, change **length** and rerun to
[compare the results](docs/linked-studies.md). To modify an existing STEP
solid, use [Import STEP solid](docs/modelling.md#edit-imported-step-geometry)
in the modeller.

### Open a model

Outside Modelling, press **Ctrl+O** to open a STEP file, or
launch with `./realitycad-desktop "path/to/model.step"`. The app uses a
copy in `build/gui/`.

**View only** disables the example machine's preset checks. Measurements
still work. Motion requires separate solids in the same STEP file.

## Desktop controls

![The four model views with Tool Finder open. The right sidebar shows the parts list, Properties, Checks, Measure, and the report.](docs/desktop.png)

| Task | Control |
| --- | --- |
| Rotate the model on screen | Drag in the shaded **Isometric** view |
| Pan | Right-drag anywhere. **P** switches left-drag to panning |
| Zoom or fit | Scroll or use **+** and **−**. **F** fits visible parts |
| Restore the original angles | **View → Reset cameras** |
| Enlarge one view | Click its upper-right expand icon. **4** restores all four |
| Toggle grid or shaded edges | **G** for grid, **E** for edges |
| Find a part | **Ctrl+F** filters the list. Select a part to see dimensions and volume |
| See behind a part | Uncheck it in the list. **I** isolates the selection. **A** shows all |
| Restore hidden panels | **View → Inspector** or **View → Toolbar** |

Use **Alt** plus a sidebar number to jump directly to a panel.

| 1 | 2 | 3 | 4 | 5 | 6 |
| --- | --- | --- | --- | --- | --- |
| Properties | Part search | Check profiles | Measurements | Check details | Report |

## Measurements

Choose a tool under **Inspect** or in the **Measure** tab. Click away from
edges so the app picks the intended face. **Esc** cancels.

| Tool | Where to click | Result |
| --- | --- | --- |
| Distance | Two points | Straight-line distance in mm. The smallest gap may be elsewhere |
| Angle | Two faces | Angle between the directions pointing straight out of each face |
| Radius | A cylindrical or spherical face | Radius in mm. For a hole, click the curved inside wall |
| Area | Anywhere inside a face | Area of the entire face in mm² |

Measurements use the STEP surfaces. The grid has no fixed scale.

## Motion

For a straight slide, select a part and open **Validate → Motion test…**.
Set the axis, distance, and steps. Negative distances reverse direction.
Click **Test motion**. For turns or multiple moves, use **Motion program…**.

### Run the collision example

1. Choose **File → Reference assembly** and wait for the checks to finish.
2. In **Validate → Motion program…**, click **Open…** and select
   [docs/examples/door-and-rail.json](docs/examples/door-and-rail.json).
3. Click **Use program**, then **Test motion**. Playback pauses at
   [2.2 seconds](tests/test_motion.py) when the test detects the rail overlapping the base.

![At 2.2 seconds the orange rail overlaps the red base. Dashed boxes mark the overlap, easiest to see in the top view.](docs/program-playback.png)

In the top view, the orange rail crosses the edge of the red base. Click
**Isolate**, then **Prev** and **Next** to see where the overlap begins.

After the test, click **Show all**, then **Program…**. Reduce `track_rail`
travel from **50 mm** to **10 mm** and rerun. The red marks disappear.
The rotating door still [requires review](#results).

### Build a motion program

![Each row controls one move. The door and window have matching blocks because both must lift and turn together. The rail starts later.](docs/motion-program.png)

| Field | How to set it |
| --- | --- |
| Motion | **Translate** in mm or **Rotate** in degrees. Each move starts where the previous one ended |
| Axis and pivot | For a vertical hinge, select **Z** and enter the hinge's XYZ coordinates in mm. Zero turns the part around the model origin |
| Start and Duration | Enter seconds, drag a block to reschedule it, or drag its right edge to change its length |
| Steps | Divide the move into equal intervals. At each step, the app checks all moving parts together |

Use **Add move** for each instruction. Different parts can move together.
Moves on the same part cannot overlap in time. Here the slide waits one
second before returning.

| Part | Move | Start | Duration |
| --- | --- | --- | --- |
| Slide | X +20 mm | 0 s | 2 s |
| Slide | X −20 mm | 3 s | 2 s |

Click **Use program**, then **Test motion**. Save the program separately
to keep it after closing RealityCAD.

### Control playback

| Control | Effect |
| --- | --- |
| **Pause** | Hold the picture while calculations continue |
| **Play** | Continue along the requested path, even through an obstruction |
| **Prev / Next** or timeline | Step or drag through calculated positions |
| **First overlap** | Jump to the earliest detected collision |
| Speed selector | Change viewing speed. Edit **Duration** to change the move itself |
| **Stop** | Cancel after the current frame. The test stays incomplete |
| **Exit** | Restore original positions, visibility, and the stationary report |

## Simulation scenarios

Open **Validate → Simulation scenario…** to check your own STEP file. Run
it as is for stationary overlap, or assign materials and add a study.
Choose **Parameters…** to filter by part or setting and double-click a value
to edit it. Use the JSON editor to add or remove groups. **Save as…** keeps
the settings for that exact STEP file.

To try a feedback loop, open [slide.step](docs/examples/slide.step) and choose
**Open JSON…**. Load [components.json](docs/examples/components.json) to see
a motor drive the slide through its declared connections. Load
[pwm.json](docs/examples/pwm.json) to see why the slide keeps moving after
power loss. That example deliberately fails the operating rule. Compare
current and motion in **Timeline**.

To see a permanent magnet move after coil shutdown, load
[magnet-slide.json](docs/examples/magnet-slide.json) with the same STEP file.
Compare **Magnetic Fx** and coil current in **Timeline**. Scrub **Coupled core**
in **Fields** to see how the [magnet affects the core](docs/high-priority-studies.md#magnet-and-core).

To see motion change the winding current, load
[field-drive.json](docs/examples/field-drive.json). Compare **Induced voltage**,
**Motor current_A** and **Converted power** in **Timeline**. The
[air-core drive](docs/high-priority-studies.md#air-core-drive) uses the magnet's
position and speed to calculate the voltage opposing the supply.

Load [core-drive.json](docs/examples/core-drive.json) to see how a fixed
magnetic core affects a moving magnet and the supply current. In **Timeline**,
compare **Differential inductance**, **Induced voltage** and **Motor current_A**.
Open **Fields** to [inspect the core](docs/high-priority-studies.md#nonlinear-core-drive).

Load [shorted-ring.json](docs/examples/shorted-ring.json) to add a conducting
ring near the winding. Compare **Ring current** with **Coil 1** in **Timeline**.
The [ring example](docs/high-priority-studies.md#shorted-ring) routes the
resulting heat to the second part.

Load [eddy-sleeve.json](docs/examples/eddy-sleeve.json) to see how current
spreads through a conductive sleeve. Open **Sleeve** and drag the slider.
Blue and orange show opposite current directions. Choose **Mean loss** and
click **Peak magnitude** to find the cell and interval with the most heating.
The [sleeve guide](docs/high-priority-studies.md#eddy-current-sleeve)
explains how to check the grid resolution.

For a STEP solid, load [maxwell.json](docs/examples/maxwell.json).
In **Fields**, compare **Eddy heating** with **Conductor temperature**.
To include magnetic losses, load [cell-loops.json](docs/examples/cell-loops.json)
and select a cell in **Cell B–H loops**. The slider follows one field cycle.
See [field and heat calculation](docs/volume-and-switching.md#field-and-heat-calculation)
for the applied field and cooling assumptions.

Load [bridge.json](docs/examples/bridge.json) to inspect a PWM drive.
In **Switching**, choose the final interval and **Bus current (A)**.
**Peak magnitude** jumps to the largest absolute reading. Compare it with
**Mean bus power** in **Timeline** to see whether the supply received energy
during [shutdown](docs/control-and-faults.md#inspect-a-mosfet-bridge).

Load [electrothermal-bridge.json](docs/examples/electrothermal-bridge.json)
to see how switching heats each transistor. In **Switching**, compare
**AH gate command** with **AH gate-source** during turn-on. Select
**AH junction** and click **Peak magnitude** to find its hottest sample.
**Summary** identifies the hottest device in the whole bridge. The
[bridge guide](docs/control-and-faults.md#electrothermal-bridge) explains
how those temperatures affect the motor.

Load [shared-sink.json](docs/examples/shared-sink.json) to see how the
switches heat each other. In **Switching**, choose **AH → AL (W)**.
A positive value means heat moves from AH to AL. A negative value means
the flow has reversed. Compare **Shared sink** with each junction temperature
to [check the cooling model](docs/control-and-faults.md#shared-heat-sink).

For diode recovery during motion, load [nonlinear-bridge.json](docs/examples/nonlinear-bridge.json)
and choose **AL recovery diode** in **Switching**. Negative current indicates reversal.
For temperature feedback, load [die-bridge.json](docs/examples/die-bridge.json)
and select **Die AH temperature** in **Fields**. Move the **Timeline** slider
to see where the die heats up. These [bridge modes](docs/volume-and-switching.md#choose-a-motor-bridge)
run separately.

To inspect a single transistor, open [double-pulse.json](docs/examples/double-pulse.json).
In **Device pulses**, select **Freewheel current (A)** and click **Peak magnitude**.
The negative spike shows current reversing as the transistor turns on again.
For turn-off voltage, use [turn-off.json](docs/examples/turn-off.json) and select
**Drain voltage (V)**. Both [switching tests](docs/control-and-faults.md#test-a-switching-device)
run separately from motor motion.

Load [hysteresis.json](docs/examples/hysteresis.json) and open **B–H loop**.
Drag the slider to compare the flux density at the same field strength
as the current rises and falls. The [core guide](docs/high-priority-studies.md#hysteretic-core)
explains the loop and the flux check.

Choose **Driven joint** to apply a specified effort. Use
[Motor with feedback](docs/scenarios.md#try-a-motor-with-feedback) to
see current change as a slide or hinge moves. **Time-step comparison**
shows how much the result changes when the calculation step is halved.
Choose [Bearing tolerance sweep](docs/coupled-studies.md#check-a-bearing-fit-as-the-motor-warms-up)
to find which bore and shaft combinations lose clearance as the motor warms up.
**Summary** lists each case. **Timeline** follows the nominal fit.

Use [Encoder fault scan](docs/control-and-faults.md) to test a stuck position sensor.
Choose [Combined fault scan](docs/control-and-faults.md#find-interacting-faults) to test power loss at the same time.
**Case timelines** lets you compare the working controller with each injected fault.

[Separable contact and axial tension](docs/control-and-faults.md#inspect-fastener-deformation-and-contact)
show how loaded solids deform. [FMI slide](docs/control-and-faults.md#drive-a-slide-with-coupled-fmi-models)
demonstrates how a thermal model can drive motion through a spring.

Choose **Include current motion program** to check a path you specified.
During a scenario, the viewport follows computed motion and holds the first
detected overlap while the remaining checks run. The status bar shows the
simulation time. When the run finishes, the viewport returns to the original
model. Open **Scenario results** for a summary, field plots and motion replay.
Campaign variants and solver fields are available after the run.

[Try the drive failure example and set up other studies](docs/scenarios.md),
including heat, stress, flow, circuits, magnetic fields, fatigue, photon
transport and measured recipe data.

For a working example, [watch a motor overheat or compare pump shutdown times](docs/coupled-studies.md).
Open **Timeline** to compare signals at the same instant. **Fields** shows
spatial results, including natural modes and electric potential.

- [Replay a flexible impact](docs/high-priority-studies.md#flexible-impact) to compare deformation and contact load. [Plate separation](docs/high-priority-studies.md#plate-separation) exports a possible two-piece failure geometry.
- [Inspect a saturating core](docs/high-priority-studies.md#spatial-core) or [compare a coil with published measurements](docs/high-priority-studies.md#compare-a-coil-with-a-published-experiment).
- [Watch a connection fail](docs/high-priority-studies.md#breakable-bond). Use **Breakable bond** for joined parts or **Breakable link** for an elastic connection that can go slack.
- [Compare a circuit with measured data](docs/high-priority-studies.md#import-circuit-measurements). Import a CSV and reserve some readings for validation.
- [Explore additional studies](docs/high-priority-studies.md), including vibration, bearings, turbulent flow, argon exchange, core saturation, crack growth and diffraction.

## Results

The **Assembly checks** profile covers the assembly at rest. **Motion test** checks each
programmed part against all other parts, including hidden ones.

- **Fail.** Use **First overlap** to inspect a motion failure. Touching is
  allowed. Overlap volume (mm³) tells you how much space the solids share.
- **Review required.** The checker adds poses where a part may cross an obstacle,
  including during a turn. A brief overlap can still fall between checked
  poses. Increase **Steps** on the flagged move and inspect the replay.
- **Pass.** Read **Skipped** and **Limits** before relying on a result.
- **Error / Incomplete.** Check the message for a failed or stopped calculation.

Red timeline marks show overlap at checked positions. Contact may begin
earlier. Program attached parts together, as with the door and window.
The test cannot predict motor stalls or impact damage, or certify safety.

## Assembly checks

For the included machine, choose a profile beside **Run gate**, press
**Ctrl+Enter**, then open **Validate → Check details**.

| Profile | Scope |
| --- | --- |
| Assembly checks | Overlaps, seating, spacing, mounting holes, transfer heights, and access |
| Assembly + systems | Adds connection checks and traces how a failure could spread |
| Chamber buckling · FINAL | Tests a specified load on the reference chamber. Requires [additional setup](docs/installation.md#optional-chamber-analysis) |

Use **File → Examples** to inspect deliberate faults such as misaligned
mounts or blocked access. **File → Reference assembly** restores the original.

## Save and export

| To keep | Choose |
| --- | --- |
| A PNG of the current views | **File → Save viewport…** (**Ctrl+Shift+S**) |
| Editable moves | **Save as…** in the program editor. Reopen with the same STEP file |
| Motion results | **Export motion manifest…** before exiting playback or changing inputs |
| Stationary results | **File → Export manifest…** |
| Structural assessment | **File → Save V&V note…** when available |

A **manifest** records inputs, checks, and results in JSON. Copies stay in
`manifests/runs/`. To repeat a test, share the program and original STEP file.

## Tools and shortcuts

Press **Right Alt** to open **Tool Finder** at the cursor. Release it to
keep the menu open. Tap it again to close on release. You can also open
Finder with a right-click or **Space**.

- Type the beginning of any tool name. Matching tools replace the
  categories around the cursor. Clear the search to restore the categories.
- Hover over a button to see its full name, then click to run the tool.
  Or hold **Right Alt** and press the highlighted letter on the button.
  You can do this on the first press without releasing Right Alt.
  On keyboards marked **AltGr**, use that key. Other shortcuts use
  **Left Alt**. If shortcuts overlap, Finder shows temporary letters.
- Use **Tab** or **Left Alt+Shift** and a tile letter to switch categories.
  The arrow keys and **Enter** select tools in the side list.
- **Esc** closes Finder. The lower-left gear opens display tools.

![Matching tools around the cursor with Sweep highlighted](docs/rotary-search.png)

Use **View → Keyboard shortcuts…** in Modelling and **Window → Keyboard
Shortcuts…** in the other phases. Select a command, click the shortcut
field, and press the new keys. Resolve conflicts before saving. Finder
categories can reuse letters. **Restore default** resets one command.
**Reset all** resets every binding.

See **Help → Workspace controls** for a reminder or
[appearance settings](docs/technical-reference.md#adjust-the-desktop-design)
for stylesheet changes.

## Browser viewer

After [browser setup](docs/web-viewer.md), run `./realitycad` and open
[the local viewer](http://127.0.0.1:8765). **Ctrl+C** stops the server.

- **/** searches parts. **X** toggles X-ray. **B** spreads parts apart.
  Checks use the original positions.
- Choosing a profile from the **Run gate** arrow starts it immediately.
  **Inspect parts** isolates the problem.
- `./realitycad --archive` creates `build/gui/RealityCAD.html` for offline
  viewing. Imports and fresh checks require the server.

## Command line

The [technical reference](docs/technical-reference.md) covers process
screening, assembly fit, structural checks, failure paths, fault detection,
and linked simulations. [Live parts searches](docs/technical-reference.md#catalogue)
send part numbers to Digi-Key for stock and pricing. They never place orders.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Empty view | Press **A**, then **F** |
| Disabled tools | Wait for checks to finish. Exit playback before measuring or opening a file |
| Program won't load | Reopen the exact STEP file used to create it. A new export can have a different file identity |
| FINAL unavailable | If setup says **Desktop imports OK**, only the optional chamber analysis needs [additional setup](docs/installation.md) |
