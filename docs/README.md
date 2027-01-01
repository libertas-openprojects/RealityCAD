# Using RealityCAD Desktop

RealityCAD helps you inspect a 3D assembly and see whether its parts have
room to move. For example, you can lift a door, swing it open, and slide a
rail past it. If two parts overlap, you can pause at that position and look
at the problem from several angles.

You can follow this guide using the machine that opens with the app.

[Start the app](#start-realitycad) · [Open a model](#open-your-own-model) ·
[Measure](#measure-a-part) · [Try motion](#play-the-example-motion) ·
[Read a report](#read-the-results) · [Shortcuts](#find-tools-and-change-shortcuts)

For a full feature reference and a guided collision exercise, see the
[RealityCAD user guide](../USERGUIDE.md).

## Start RealityCAD

On a Linux desktop, open a terminal in the folder containing
`realitycad-desktop`. The [launcher](../realitycad-desktop) needs Python 3.11
with virtual environment support or `uv`. The first installation needs
internet access to download packages unless you have them cached.

Run this once on the computer where you want the window to appear.

```bash
./realitycad-desktop --setup
```

When setup finishes, launch the app.

```bash
./realitycad-desktop
```

**Did setup mention FINAL?** If you saw **Desktop imports OK** first, try
launching the app. FINAL is an optional analysis for the example chamber.
You can inspect models, measure parts, and test motion without it.
See [installation help](installation.md) for missing packages or display errors.

To launch by icon, run `./realitycad-desktop --shortcut` and open
`build/gui/RealityCAD.desktop` in your file manager. If you move the project
folder, run the shortcut command again.

## Explore the example machine

The app opens the included machine and checks how its parts fit together.
Wait for the report in the lower right. **PASS** means the machine passed
the checks listed in that report.

![The desktop shows top, front, right, and 3D views, with the tool menu open over the model.](desktop.png)

Click a part in the shaded 3D view. The same part is selected in the other
views and in the assembly list on the right. **Properties** shows its size
and volume. Try hiding a part with its checkbox to see what sits behind it.

| To do this | Use this control |
| --- | --- |
| Rotate your view of the machine | Drag in the shaded view |
| Pan or zoom | Right-drag to pan, scroll to zoom |
| Enlarge one view | Click its expand icon. Press **4** to restore all views |
| Bring the visible parts back into view | Press **F** |
| Find a part by name | Press **Ctrl+F** and type in the assembly search box |
| See only the selected part | Press **I** |
| Show every part again | Press **A** |
| Toggle the visual grid or shaded edges | Press **G** or **E** |
| Reopen the right sidebar | Choose **View → Inspector** |
| Save a picture of the current views | Choose **File → Save viewport…** |

The grid is a visual guide. Use the measurement tools for dimensions.

### Find a problem in a stationary assembly

Choose **File → Examples → Cross module interference**. This example places
two chambers so close together that their walls overlap. The **Gate report**
shows **FAIL**. Click the **Isolate** link in the report to see just those
chambers. Drag the shaded view to inspect them, then press **A** to show
the whole machine. Choose **File → Reference assembly** to return to the
original example.

## Open your own model

Choose **File → Open STEP…** or press **Ctrl+O** and select a trusted
`.step` or `.stp` file containing solid geometry. You can also open a model
from a terminal with `./realitycad-desktop path/to/model.step`.

The app keeps a working copy in `build/gui/`. It leaves your original file
unchanged. To design a part, press **Alt+1** and follow the
[parametric modelling guide](modelling.md). Save the editable project as
an `.rcad` file and choose **Send to inspection** to test a STEP snapshot.

**Why does the report say “View only”?** The automatic assembly checks
expect the parts and mounting layout of the included machine. You can still
inspect and measure other solid models. **Validate → Simulation scenario…**
opens [general STEP checks and physics studies](scenarios.md). If the assembly list shows at least
two parts, you can also test motion. If everything appears as one solid,
export the moving pieces as separate solids from your CAD software.

## Measure a part

Choose a tool from **Inspect** or the **Measure** tab on the right. Pick
points away from edges and seams so the app can tell which face you mean.

| Tool | What to click | What you get |
| --- | --- | --- |
| Distance | Two points on surfaces | Straight-line distance between the points |
| Angle | Two surface points | Angle between the outward directions perpendicular to the surfaces at those points |
| Radius | A cylindrical or spherical face | Radius of the cylinder or sphere |
| Area | A face | Area of that entire face |

RealityCAD measures the original STEP surfaces. The result depends on where
you click. Press **Esc** to cancel a measurement.

## Play the example motion

1. Choose **File → Reference assembly** and wait for the initial checks.
2. Open **Validate → Motion program…** and click **Open…**. In the RealityCAD
   folder, select [docs/examples/door-and-rail.json](examples/door-and-rail.json).
3. Click **Use program**, then **Test motion**. Watch the door and window rise
   and rotate together while the rail slides across the machine.
4. Playback pauses when the rail overlaps the aligner base. Click **Isolate**
   to see the pair. Use **Prev** and **Next** to compare nearby positions.

![Playback paused with the rail in orange, the base in red, and overlapping frames marked on the timeline.](program-playback.png)

**Try a change.** Click **Show all**, then **Program…**. Find the
`track_rail` row and reduce its travel. Click **Use program** and
**Test motion** again. Compare the red marks on the timeline. Reducing the
distance changes where the rail goes. Changing only the playback speed
changes how quickly you watch it.

## Test a single movement

For a quick clearance check, select a part and open **Validate → Motion test…**.
Choose **X**, **Y**, or **Z** and enter the distance in millimetres. Use a
negative distance to move in the opposite direction. **Steps** controls how
many intervals the app divides the move into. Click **Test motion**.

For example, on the reference assembly, select `ll_chamber`, choose **Z**,
and enter **−5 mm** and **5 steps**. This deliberately pushes the chamber
into the base plate.

![The chamber and base plate overlap. Dashed boxes mark the area to inspect.](motion.png)

| During playback | What it means |
| --- | --- |
| Orange part | The program moves this part |
| Red part | This part overlaps another part at the displayed position |
| Dashed box | The approximate screen area of the overlap, enlarged when small |
| Red timeline mark | A tested position with an overlap |
| **First overlap** | Jump to the earliest detected overlap |
| **Play** | Continue along the requested path, even through an obstruction |
| **Stop** | Cancel the remaining calculations after the current sample |
| **Exit** | Restore the original geometry, visibility, and stationary assembly report |

You can drag the timeline and rotate the view while the test runs. Pausing
playback lets you inspect a frame while the app keeps checking later positions.
Hidden parts still count in the test.

## Create a motion program

Open **Validate → Motion program…**. Each row describes one movement.
The blocks above the table show when each part moves.

![The program editor shows the door and window moving together on separate tracks, with a later start for the rail.](motion-program.png)

1. Select the part in the first row. Choose **Translate** to slide it or
   **Rotate** to turn it. Choose an axis and enter a signed distance in
   millimetres or angle in degrees.
2. For rotation, enter the **Pivot X**, **Y**, and **Z** coordinates in
   millimetres. For a hinged door, use a point on the hinge and choose the
   axis parallel to the hinge. Leaving the pivot at zero turns the part
   around an axis through the model origin.
3. Enter **Start** and **Duration** in seconds. You can also drag a block
   to change when it starts or drag its right edge to change how long it lasts.
4. Choose **Add move** for the next instruction. A part starts each move
   where its previous move ended. Leave a gap to make it wait. Different
   parts can move at the same time. Moves on the same part must take turns.
5. Click **Save as…** to keep an editable program for later. Click **Use
   program** to return to the model, then **Test motion** to run it.

Axes stay aligned to the model as parts turn. Each move runs at a constant
rate. The app checks all moving parts together at every scheduled sample.
Drawing or checking a complex assembly can take longer than the programmed
duration.

## Read the results

A **gate** is a set of checks. The stationary assembly report and the motion
report answer different questions. A machine can fit together at rest and
still collide when it moves.

| Result | What to do next |
| --- | --- |
| **PASS** | Read which checks ran. A pass applies only to those checks and inputs. |
| **FAIL** | Inspect the named parts or failed check. For motion, use **First overlap**. |
| **REVIEW REQUIRED** | Read what remains uncertain. For motion, inspect the path and try more steps around a narrow gap. |
| **ERROR** or **Incomplete** | Read the error message. Resolve the cause and rerun before relying on the result. |

**How precise is a collision time?** The first red frame is the first
*tested position* with overlapping solid material. Touching faces alone are
allowed. A thin obstacle can lie between samples. If the app cannot rule out
an overlap between translations, it flags the interval. Rotations always
leave some uncertainty between samples, even if you increase **Steps**.

**What happens on impact?** The app shows where the parts would overlap if
they followed your instructions. It does not calculate whether a motor stalls,
a part bends, or a mechanism stops. It also skips collisions between two
parts that have no movement instructions. A report cannot certify safety.

### Run the included machine checks

Select a profile in the toolbar and click **Run gate**. Open **Checks** to
see what ran, what was skipped, and the limits of the result.

- **Assembly checks** examines the example machine for problems such as
  overlapping parts, incorrect seating, and blocked mounting holes.
- **Assembly + systems** also checks the example's declared connections
  and possible paths for failures to spread.
- **Chamber buckling · FINAL** evaluates a specific structural case for the
  built-in reference chamber. It needs [additional setup](installation.md#optional-chamber-analysis).

## Save your work

| What you want to keep | How to save it |
| --- | --- |
| A picture of the current views | **File → Save viewport…** creates a PNG |
| A movement sequence you can change later | **Save as…** in the program editor creates a JSON file tied to the exact STEP file |
| The results of a motion test | **Export motion manifest…** in the inspector saves the checked positions and findings |
| The results of assembly checks | **Export manifest…** saves the report. Some structural runs also offer a verification note |

A *manifest* is a JSON record of the inputs, checks, and results. The app
keeps the original records in `manifests/runs/`. Export the motion report
before changing the program or exiting playback if you want a copy elsewhere.
**Use program** keeps the instructions in memory for the current session.
Use **Save as…** before closing the app to reopen them later.

## Find tools and change shortcuts

Tap **Right Alt** to open **Finder** at the cursor. Tap it again to close.
Right-click and **Space** also open the menu. Choose a category or type a name prefix such as `dist` for Distance.
Press **Enter** to run the highlighted tool or **Esc** to dismiss Finder.
The arrow at the top right hides or restores the toolbar.

The numbered buttons on the left jump to different tasks. By default,
**Alt+1** opens **Modelling**, **Alt+2** opens properties, **Alt+3** finds
parts, **Alt+4** selects a check profile, **Alt+5** opens measurements,
**Alt+6** shows check details and **Alt+7** expands the report. Your project,
camera and undo history stay in place when you switch phases.

To change a binding, open **Window → Keyboard Shortcuts…**. Search for a
command, select its row, click the field below the list, and press the new
combination. Resolve any conflict shown, then click **Save**.

- **Clear** removes a binding. **Restore default** resets the selected
  command. **Reset all** restores every default.
- In Finder, type the beginning of a tool name, then click a matching rotary button or
  hold **Right Alt** and press its displayed letter. Enter a single letter
  when customising a tool. If two matches share a letter, Finder shows a
  temporary replacement. **Left Alt+Shift** plus the tile letter always selects
  a category. Existing category shortcuts move to **Left Alt+Shift** automatically.
- **Cancel** discards your edits. Saved shortcuts normally live in
  `~/.config/RealityCAD/shortcuts.json` on Linux.

## More help

- [Installation and troubleshooting](installation.md)
- [View a model in your browser or share an offline example](web-viewer.md)
- [Motion program file format and calculation limits](motion-architecture.md)
- [Command-line checks, installation for development, and tests](technical-reference.md)
