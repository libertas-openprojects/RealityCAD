# RealityCAD user guide

**Will the door clear the frame? Can the rail slide past the base?** RealityCAD
lets you try movements like these on a 3D model before you build or change a
mechanism. You can look inside an assembly, measure its surfaces, and watch
several parts move together. When parts overlap, you can stop at that position
and see which ones are in the way.

You can try everything in the [first walkthrough](#find-and-investigate-a-collision)
with the machine included in the app. You don't need a model of your own.

| I want to… | Start here |
| --- | --- |
| Open RealityCAD for the first time | [Get started](#get-started) |
| Watch a collision and try a fix | [Door and rail walkthrough](#find-and-investigate-a-collision) |
| Bring in a design from another CAD app | [Open your own model](#open-your-own-model) |
| See inside a model or check its dimensions | [Explore the workspace](#explore-the-workspace) · [Measure a surface](#measure-a-surface) |
| Move a part or coordinate several parts | [Test one movement](#test-one-movement) · [Build a motion program](#build-a-motion-program) |
| Replay a test or understand a warning | [Playback](#control-playback) · [Results](#understand-the-results) |
| Run a check on the example machine | [Assembly checks](#check-the-example-machine) |
| Save or share something | [Files and reports](#save-and-share-your-work) · [Browser viewer](#use-the-browser-viewer) |
| Find a command or change a key | [Tool Finder and shortcuts](#find-tools-and-customize-shortcuts) |
| Check materials, costs, or system connections | [Additional checks](#additional-checks-from-the-terminal) |
| Get unstuck | [Troubleshooting](#troubleshooting) |

## Get started

Use **RealityCAD Desktop** on Linux for measurements, motion programming,
and collision playback. The [browser viewer](#use-the-browser-viewer)
has an X-ray view, an exploded view, and a way to share examples offline.

### Install and open the desktop app

If RealityCAD is already installed, open its desktop icon or run
`./realitycad-desktop` in the project folder.

For a first installation, use a computer with a graphical Linux desktop and
[Python 3.11 with virtual environment support or uv](realitycad-desktop).
Open a terminal in the folder containing `realitycad-desktop`. Run the
following command to download and install the required packages.

```bash
./realitycad-desktop --setup
```

When setup finishes, launch the app.

```bash
./realitycad-desktop
```

If you see **Desktop imports OK** followed by **Chamber buckling FINAL
unavailable**, go ahead and launch the app. That message concerns an
[optional chamber analysis](docs/installation.md#optional-chamber-analysis).
The walkthrough below works without it.

**Prefer an icon?** Run `./realitycad-desktop --shortcut`. In your file
manager, open `build/gui/RealityCAD.desktop` and allow launching if prompted.
Create the shortcut again if you move the project folder.

### How RealityCAD works

You start with a **STEP file**, a common way to exchange solid 3D shapes
between CAD programs. An **assembly** is a collection of parts positioned
relative to one another.

RealityCAD draws a model you can rotate and zoom. When you measure a face
or check for a collision, it uses the solid geometry in the STEP file.
Hiding parts, moving the camera, or turning off outlines only changes your view.

There are two different questions you can ask about an assembly.

- **Does it fit as drawn?** The included machine has a set of checks for
  its original position, mounting holes, clearances, and access space.
- **Does it fit as it moves?** You tell RealityCAD which parts to move and
  how far. The app checks a series of positions along that path. You can
  do this with your own multi-part models, too.

A machine can pass the first check and collide during the second. Try that next.

## Find and investigate a collision

### 1. Load the example

The desktop opens the reference machine automatically. If you've opened
another model, choose **File → Reference assembly**. Wait for the report
at the lower right to show **PASS**.

Choose **Validate → Motion program…**, then **Open…**. From the RealityCAD
folder, open [docs/examples/door-and-rail.json](docs/examples/door-and-rail.json).

![The door and window have matching rows. The rail starts later, while the other parts are turning.](docs/motion-program.png)

Read the blocks from left to right. The door and its window lift together,
then turn. The rail starts sliding as they turn. The table underneath gives
the distance or angle and timing for each block.

### 2. Watch what happens

Click **Use program**, then **Test motion**. The orange parts follow their
instructions. Playback pauses at the first position where the app detects
overlap. The rest of the test continues in the background.

![Playback paused at 2.2 seconds. The long orange rail reaches the red base on the right of the machine.](docs/program-playback.png)

In this [example run](tests/test_motion.py), the rail (`track_rail`) overlaps
the aligner base (`ma_base`) at **2.2 seconds** of programmed time. Look at
the top view to see where the rail crosses the edge of the base.

Click **Isolate** in the playback strip. Only the parts involved in that
frame's overlaps stay visible. Click **Prev**, then **Next**, to compare
the last clear position with the first detected overlap. Drag in the shaded
view to look from another angle.

### 3. Change one thing and repeat

1. Click **Show all**. When the test finishes, click **Program…**.
2. Find the `track_rail` row. Change **Distance / angle** from **50 mm**
   to **10 mm**. Leave **Duration** and the other rows alone.
3. Click **Use program**, then **Test motion** again.

With the shorter travel, the rail stops before it reaches the base. The
red marks disappear, but the report still says **REVIEW REQUIRED**. The
door and window rotate, and the app cannot rule out a collision between
the positions it checked. [See how to interpret this result](#understand-the-results).

If you want to keep your variation, click **Program… → Save as…** and give
it a new name. Click **Exit** to return to the original assembly and report.

## Open your own model

1. In your CAD software, export the assembly as a STEP file. Keep pieces
   that need to move independently as separate solids.
2. In RealityCAD, choose **File → Open STEP…** or press **Ctrl+O**. Select
   a trusted `.step` or `.stp` file.
3. Look at the **Assembly** list on the right. Select a row to see which
   piece it represents. Imported pieces may have names such as `solid_1`.
4. Check a familiar dimension in **Properties** before setting up movement.
   RealityCAD displays lengths in millimetres.

You can also open a file from a terminal with
`./realitycad-desktop "path/to/my assembly.step"`.

**“View only” in the report** means the model doesn't match the included
machine's automatic checks. You can still measure its surfaces. If the
assembly list contains at least two parts, you can also run motion tests.

RealityCAD keeps a working copy. To reshape a part, edit it in your CAD
software, export the revised STEP file, and open it again in RealityCAD.
A saved motion program belongs to the exact model it was created for.

## Explore the workspace

![The desktop has four views in the center, numbered buttons on the left, and the assembly list, measurements, and report on the right.](docs/desktop.png)

**Center.** The top, front, and right views show the machine from fixed
directions. The shaded **Isometric** view lets you look around it in 3D.
Selecting a part highlights it across the views.

**Right.** The **Inspector** contains the assembly list, tabs for
**Properties**, **Checks**, and **Measure**, and the current report.
Drag the dividers to give a section more space. If you close the panel,
choose **View → Inspector** to bring it back.

**Left.** The numbered buttons jump to common tasks. Use them in any order.
The same destinations are under **Window**.

| Button | Default key | What opens |
| --- | --- | --- |
| 1 · Model | Alt+1 | Properties of the assembly or selected part |
| 2 · Assembly | Alt+2 | Part search |
| 3 · Analysis | Alt+3 | Choice of checks for a compatible model |
| 4 · Inspect | Alt+4 | Measurement tools |
| 5 · Validate | Alt+5 | Check details and limitations |
| 6 · Report | Alt+6 | More room for the report and export controls |

**Top.** The menus contain the full set of commands. The toolbar puts common
tools one click away. Use the arrow at the upper right or **View → Toolbar**
to hide or restore it.

### Move the camera

| Goal | Mouse or menu | Default key |
| --- | --- | --- |
| Look around the assembly | Drag in the shaded view | |
| Pan across the model | Right-drag in any view, or drag in a fixed view | **P** toggles left-drag panning |
| Zoom | Scroll over a view or use **View → Zoom in / Zoom out** | **+** or **−** |
| Fit the visible parts in all views | **View → Fit all views** | **F** |
| Restore the original camera angles and zoom | **View → Reset cameras** | |
| Enlarge one view | Click its expand icon or choose its name under **View** | |
| Restore the four views | Click the restore icon or choose **View → Four views** | **4** |
| Toggle grid lines | **View → Grid** | **G** |
| Toggle outlines in the shaded view | **View → Edges** | **E** |

The fixed views keep their outlines. The grid helps you orient the model.
Use the measurement tools for dimensions.

### Find and isolate a part

- Press **Ctrl+F** or choose **Assembly → Find a part**. Enter part of a name.
  This filters the list. Clear the search to see the full list again.
- Click a row or a part in the drawing. **Properties** shows its size along
  each model axis and its volume. These are the dimensions of the box that
  encloses it along those axes.
- Uncheck a part to hide it. To hide everything except the selected part,
  press **I** or choose **Assembly → Isolate selection**.
- Press **A** or choose **Assembly → Show all** to reveal everything.
  Press **Esc** to return to the selection tool.

## Measure a surface

Choose a tool under **Inspect**, in the **Measure** tab, or in
[Tool Finder](#find-tools-and-customize-shortcuts). Follow the prompt in the
status bar. The result appears in the **Measure** tab.

| Tool | Where to click | How to read the result |
| --- | --- | --- |
| Distance | One point on each surface | Straight-line distance between the two clicks, in mm |
| Angle | A point on each of two faces | Angle in degrees between the directions pointing straight out of the faces |
| Radius | The curved wall of a cylinder or a spherical face | Radius in mm. Double it for the diameter |
| Area | Inside a face | Area of the entire selected face in mm² |

**To measure a hole**, zoom in until you can click its curved
inside wall. Choose **Inspect → Radius** and click that wall. Clicking the
flat plate beside the hole selects a different surface.

For a more reliable pick, turn the model until the face is clearly visible
and click away from seams and edges. Distance depends on the points you
choose. It does not automatically find the smallest gap between parts.
Press **Esc** to cancel. Exit motion playback before measuring.

## Test one movement

Use **Validate → Motion test…** when you want to try a straight slide
without building a sequence. Select the moving part, choose an axis, and
enter a distance. A negative distance reverses the direction.

For a quick example, open **File → Reference assembly**. Choose
`ll_chamber`, axis **Z**, travel **−5 mm**, and **5 steps**. Click
**Test motion**. This deliberately pushes the chamber into the base plate.

![The moving chamber is orange. The base plate is red. Dashed boxes mark the area where the solids overlap.](docs/motion.png)

**Steps** divides the path into equal intervals. With these settings,
RealityCAD checks the starting position and then each millimetre of travel.
All other parts stay in place, including any you previously hid.

Choose **Program…** to give a movement a duration, add rotation, or
coordinate multiple parts. **Single move** returns to the quick test.

[Back to the task list](#realitycad-user-guide)

## Build a motion program

Open **Validate → Motion program…**. Each row is an instruction for one
part. The time blocks above the table show when the instructions run.

| Field | What to enter |
| --- | --- |
| Part | The piece that should move |
| Motion | **Translate** for a straight slide or **Rotate** for a turn |
| Axis | X, Y, or Z in the model. The colored axes in each view show the directions |
| Distance / angle | Signed travel in mm or a signed angle in degrees |
| Start (s) | Seconds from the beginning of the program |
| Duration (s) | How long this movement takes |
| Steps | How many equal intervals to check during this movement |
| Pivot X, Y, Z | For rotation, the coordinates of a point on the rotation axis, in mm |

### Make a slide move out, wait, and return

Set the first row for the part you want to move. Click **Add move** for the
return journey. Try these values on the same part.

| Motion | Axis | Distance | Start | Duration | Steps |
| --- | --- | --- | --- | --- | --- |
| Translate | X | +20 mm | 0 s | 2 s | 20 |
| Translate | X | −20 mm | 3 s | 2 s | 20 |

The slide reaches its destination at 2 seconds, waits for 1 second, and
returns to its starting position at 5 seconds. Each distance is relative
to the previous position. Entering +20 mm again would move it farther out.

### Make a door swing on its hinge

Choose **Rotate**. If the hinge runs vertically along Z, choose **Z** and
enter the XYZ coordinates of a point on the hinge. Leaving the pivot at
zero makes the door turn about the model origin, which can make it swing
in a wide arc. Reverse the sign of the angle to reverse the turn.

The axes and pivot stay fixed in the model. If the hinge moves before the
door swings, use the hinge's coordinates at the start of the turn.

### Arrange and save a sequence

- Drag a block to change its start. Drag its right edge to change its
  duration. Use the table when timing needs to be precise.
- A gap makes a part wait. Different parts may move together. If two rows
  for the same part overlap in time, adjust their timing before continuing.
- Select a row and click **Remove** to delete that instruction.
- Use **Save as…** to keep a program for later. **Open…** loads a saved
  program. **Cancel** discards your edits in the window.
- **Use program** brings the sequence into the current session. Click
  **Test motion** to calculate and play it. To revise it, wait for the test
  to finish and click **Program…**.

Each instruction runs at a constant rate. Parts move only when instructed.
In the door example, the window stays with the door because both have
matching instructions. RealityCAD does not infer a hinge, motor, or rigid
attachment from the shapes touching.

## Control playback

A **frame** is one checked position of the whole assembly. RealityCAD checks
the parts together whenever any instruction reaches a scheduled step. The
display may slow down while the app calculates the next position.

| Control or marker | What it does |
| --- | --- |
| **Play / Pause** | Watch or hold the current frame. The test can keep calculating while paused |
| **Prev / Next** | Move one checked position backward or forward |
| Timeline | Drag to revisit a calculated frame. The time readout shows programmed seconds |
| Speed selector | Slow down or speed up viewing without changing the instructions |
| Red marks / **First overlap** | Identify frames with collisions or jump to the earliest one detected |
| Orange and red parts | Orange indicates programmed parts. Red highlights a part involved in an overlap |
| Dashed rectangles | Locate the overlap in each view. Small rectangles are enlarged for visibility |
| **Isolate / Show all** | Show only the parts involved in this frame's collisions, or restore the whole assembly |
| **Stop** | Request cancellation at a frame boundary. The run stays incomplete |
| **Exit** | Leave playback and restore the original positions, visibility, and assembly report |

The first detected overlap pauses playback. Pressing **Play** continues
along the requested path, even through an obstruction. The app shows where
the parts would overlap. It cannot tell you whether the motor would stall,
the part would bend, or the mechanism would break.

## Understand the results

A **gate** is a set of checks run together. Look at the report heading first.
**Gate report** describes the original assembly. **Motion test** describes
the path you just tried. Exiting playback brings back the original report.

| Result | Meaning | What to do next |
| --- | --- | --- |
| **PASS** | The listed checks passed for these inputs | Read what was checked and what was skipped |
| **FAIL** | At least one check found a problem | Inspect the named parts or failed condition, change the design or motion, and run again |
| **REVIEW REQUIRED** | The available checks leave an open question | Read the reason and investigate the uncertain part of the path or design |
| **ERROR** or **Incomplete** | A check could not finish or a calculation was unresolved | Read the message, correct the problem, and rerun |
| **View only** | The preset assembly checks do not apply to this model | Use the inspection, measurement, or available motion tools |

### How close was the collision?

In a motion test, two faces can touch without failing. A failure means the
solid parts occupy some of the same space. The report names the parts and
shows the volume they share in cubic millimetres. A number in brackets
after a name identifies a solid within that part.

The first red frame tells you **when overlap was first observed**. Contact
may have begun earlier. A thin obstruction could even fall between two clear
frames. RealityCAD checks whether the space covered by a straight move rules
out overlap between samples. If it cannot, the interval needs review.

Try increasing **Steps** to examine the path more closely. Rotations always
leave the interval between samples uncertain. A complete turn can start and
finish at the same position while sweeping through another part.

Motion tests check moving parts against one another and against stationary
parts. They skip pairs where neither part has a movement instruction.
A passing report covers only the work it lists. It cannot certify safety.

## Check the example machine

The reference assembly is called **OL-000-001**. It has known part positions,
mounting holes, and areas that must stay clear. RealityCAD uses those details
to check the machine automatically when you open it.

To choose a different set of checks, use the list beside **Run gate** or
**Validate → Choose gate profile**. Then click **Run gate** or press
**Ctrl+Enter**. Open **Validate → Check details** and read **Skipped** and
**Limits** for the scope of the result.

| Profile | What it checks |
| --- | --- |
| **Assembly checks** | Solid geometry, overlaps, seating, spacing, mounting holes, transfer heights, and access around the machine |
| **Assembly + systems** | Also compares declared connections and checks how failures might spread through the example system |
| **Chamber buckling · FINAL** | Examines the built-in reference chamber under the specified load. Requires [optional solver setup](docs/installation.md#optional-chamber-analysis) |

**FINAL** refers to that particular chamber assessment. It does not approve
the whole machine. When available, the verification and validation note
(**V&V note**) explains the evidence behind the assessment.

### Learn from the built-in examples

Choose **File → Examples**. The examples below illustrate why a part can
be in the wrong place even when it doesn't touch anything.

| Example | What to look for |
| --- | --- |
| Machine assembly | Original positions for comparison |
| Cross module interference | Two chambers overlap. Click the report's **Isolate** link to see them |
| Floating module | A module sits above its mounting surface |
| Sunk module | A module extends into the bed |
| Misaligned mount | The holes in the module and the bed no longer line up |
| Blocked access | The rail occupies space needed to reach a port |

Choose **File → Reference assembly** to return to the original machine.

## Save and share your work

| I want to keep… | Choose… | What I get |
| --- | --- | --- |
| The current arrangement of views | **File → Save viewport…** or **Ctrl+Shift+S** | A PNG picture |
| Instructions I can edit and replay | **Save as…** in the motion editor | A JSON program for the same STEP file |
| The motion test results | **Export motion manifest…** in the motion report | Checked positions, times, and findings |
| The stationary assembly results | **File → Export manifest…** | A record of the checks, inputs, and results |
| The structural assessment | **File → Save V&V note…** when available | A readable Markdown report |

A **manifest** is a record of a run. A **program** contains the instructions
for a future run. To let someone repeat your movement, share the program
and the exact STEP file. To show them what happened, include the motion
manifest and a screenshot.

Export a motion report before changing inputs or leaving playback. The app
also keeps run records in `manifests/runs/` and imported model copies in
`build/gui/`. **Use program** alone keeps your instructions only for the
current session. Save them before choosing **File → Quit** or **Ctrl+Q**.

## Find tools and customize shortcuts

Right-click without dragging over a view or press **Space** to open
**Tool Finder** at the pointer. Click a category and then a command.
You can also open it from **Inspect → Tool Finder**.

- **Search** with **/**. Try typing `measure dist`. Use the up and down
  arrows to highlight a result and **Enter** to run it.
- **Browse** with **Tab** to cycle categories. Press **Alt** and the letter
  on a tile to jump to it. Outside the search field, press a command's
  letter to run it. For instance, **Alt+M** followed by **R** selects Radius.
- **Close** with **Esc** or click outside the menu. The gear at the bottom
  left opens the display tools directly.

### Change a key binding

1. Choose **Window → Keyboard Shortcuts…**. Search by command, context, or key.
2. Select a row, click the shortcut field below the list, and press the
   combination you want.
3. If the app reports a duplicate, change or clear one of the conflicting
   bindings. Click **Save** to apply your changes immediately.

Workspace commands take a single key with optional modifiers. Finder tiles
use **Alt** plus a letter. Commands in different Finder categories can reuse
a letter. Menu access keys and Finder navigation stay fixed.

**Clear** removes a binding. **Restore default** resets the selected command.
**Reset all** restores every default. **Cancel** discards pending changes.
On Linux, saved overrides normally live in `~/.config/RealityCAD/shortcuts.json`.

Choose **Help → Workspace controls** for a reminder. If you customize the
app's appearance, **Window → Reload stylesheet** applies changes to the
[desktop stylesheet](docs/technical-reference.md#adjust-the-desktop-design).

[Back to the task list](#realitycad-user-guide)

## Use the browser viewer

The browser viewer is useful for showing an assembly to someone or looking
through its outer walls. For measurement tools and timed motion programs,
use the desktop app.

After [setting up the viewer](docs/web-viewer.md), run `./realitycad` in
the project folder. Open [RealityCAD on this computer](http://127.0.0.1:8765)
in a browser with WebGL 2 support. Leave the terminal open while you work.
Press **Ctrl+C** there to stop the viewer.

![The browser viewer has a searchable assembly list on the left, a central 3D view, and the gate report on the right.](docs/gui.png)

- **Load.** Click the assembly name to change examples or **Import STEP**
  to open a trusted solid model up to the [64 MiB import limit](src/gui/__main__.py).
- **Inspect.** Select a part to see its dimensions, location, and volume
  under **Properties**. Use **/** to search, the eye icons to hide parts,
  and **Isolate** or **Show all parts** to control visibility.
- **Navigate.** Drag to orbit, right-drag to pan, and scroll to zoom.
  The view menu offers isometric, front, top, right, back, and left views.
  Use the expand icon for more room, **F** to fit, and **Esc** to clear selection.
- **Look inside.** Press **X** for X-ray or **B** to spread the parts apart
  in an exploded view. Press the same key again to restore the display.
  **E** toggles edges and **G** toggles the grid. These controls affect only
  the picture. The checks use the original assembly.
- **Check.** Click **Run gate** to repeat the selected checks. Choosing a
  profile from its arrow starts a run immediately. Use **Inspect parts** on
  a finding, read **Scope & limits**, and export the manifest or available
  V&V note.

**Share an offline demo.** Run `./realitycad --archive` to create
`build/gui/RealityCAD.html`. The file includes the reference, collision,
floating module, and blocked access examples with saved reports. Open it
directly in a browser to explore them and download reports. Importing new
models or running fresh checks requires the local viewer.

## Additional checks from the terminal

The desktop covers the visual workflows. If you have supporting documents
such as a parts list or a description of a process, the command-line tools
can check those too. Each link below opens the relevant setup steps and
example commands.

| Task | What the tool does |
| --- | --- |
| [Screen a process](docs/technical-reference.md#design-declarations) | Flags prohibited materials and declarations that need review. The information comes from your declarations, so omitted substances cannot be checked |
| [Check a parts list](docs/technical-reference.md#catalogue) | Checks stock, prices, and approved alternatives. The example uses saved data. Live Digi-Key searches require credentials and send part numbers to the supplier. They never place orders |
| [Check fit and mounting](docs/technical-reference.md#m1-assembly-gate) | Runs the reference machine checks from a terminal and records which parts failed |
| [Assess the chamber](docs/technical-reference.md#m2-structural-verification) | Runs a structural calculation and checks how the result changes as the calculation becomes more detailed |
| [Review system connections](docs/technical-reference.md#m3-systems-contract) | Compares declared connections and traces possible paths from a fault to a larger failure |
| [Test fault detection](docs/technical-reference.md#m4-regression-harness) | Introduces known errors into example inputs to see whether the checks catch them |
| [Explore linked simulations](docs/technical-reference.md#m5-thermal-and-structural-co-simulation) | Runs a teaching example in which heating and mechanical force affect one another. It does not predict the temperature of your machine |
| [Run the combined example](docs/technical-reference.md#m6-end-to-end-submission) | Combines geometry, process, systems, structural, and purchasing checks with the linked simulation example |

## Troubleshooting

| What you see | What to try |
| --- | --- |
| The app won't start, or it mentions PySide6, Gmsh, or glibc | Follow [installation help](docs/installation.md). Check whether the message refers only to the optional chamber analysis |
| The drawing is empty or far off-screen | Press **A**, then **F**. Use **View → Reset cameras** if the angle is confusing |
| A tool is unavailable | Wait for loading or a test to finish. Exit motion playback to reopen files, measure surfaces, or run the stationary checks |
| The motion commands are unavailable | Check that the assembly list shows separate parts. A single solid has nothing else to collide with |
| A saved program won't open | Reopen the exact STEP file used to create it. A revised export may give different parts the same names |
| The machine appears to move too slowly | Wait for calculation to finish, then replay. Change the speed selector to watch faster or change **Duration** to alter the program |
| The report changed when you exited playback | The stationary assembly report is back. Export the motion report before exiting if you need both |
| The browser shows no 3D view | Enable WebGL 2 and reload. For a busy port, follow the [browser setup guide](docs/web-viewer.md#start-the-local-viewer) |

[Back to the task list](#realitycad-user-guide)
