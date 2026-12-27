# RealityCAD user guide

RealityCAD opens STEP models, measures solid geometry, and checks for
collisions at rest and during programmed motion. Edit geometry in your
CAD application and export a new STEP file to test changes.

[Setup](#setup) · [Controls](#desktop-controls) · [Measurements](#measurements) ·
[Motion](#motion) · [Results](#results) · [Assembly checks](#assembly-checks) ·
[Export](#save-and-export) · [Shortcuts](#tools-and-shortcuts) ·
[Browser](#browser-viewer) · [Command line](#command-line)

## Setup

On a graphical Linux desktop, install Python 3.11 with virtual environment
support or `uv`. Run these commands from the RealityCAD folder.

```bash
./realitycad-desktop --setup    # First installation
./realitycad-desktop            # Launch
```

- **Desktop icon** — Run `./realitycad-desktop --shortcut` and open
  `build/gui/RealityCAD.desktop`. Regenerate it if you move the folder.
- **FINAL unavailable** — If setup also reports **Desktop imports OK**,
  you can use the app without the optional chamber analysis.
  See [installation help](docs/installation.md).

### Open a model

Choose **File → Open STEP…** (**Ctrl+O**) or run
`./realitycad-desktop "path/to/model.step"`. The app keeps a copy in
`build/gui/` and leaves the original unchanged.

**View only** means the preset assembly checks don't apply to your model.
Measurements still work. Motion requires at least two parts in the assembly
list. If the model appears as one solid, export the moving parts separately
within the same STEP file.

## Desktop controls

| Action | Control |
| --- | --- |
| Rotate the camera | Drag in the shaded Isometric view |
| Pan | Right-drag anywhere, drag in a fixed view, or press **P** to toggle left-drag panning |
| Zoom | Scroll over a view or use **+** and **−** |
| Fit visible parts | **F** |
| Restore camera angles and zoom | **View → Reset cameras** |
| Enlarge a view | Click its expand icon or choose Top, Front, Right, or Isometric under **View** |
| Restore four views | **4** or the restore icon |
| Toggle grid and shaded edges | **G** and **E** |
| Select a part | Click it in a view or the assembly list. **Properties** shows dimensions and volume |
| Search the assembly list | **Ctrl+F**. Clear the search to restore the list |
| Hide, isolate, or show parts | Uncheck a part to hide it. **I** isolates the selection. **A** shows all |
| Restore the right sidebar | **View → Inspector**. Drag dividers to resize sections |
| Hide or restore the toolbar | Top-right arrow or **View → Toolbar** |

The numbered buttons on the left match **Alt+1** through **Alt+6**.
They open properties, part search, check profiles, measurements, check
details, and the report, respectively.

[Desktop screenshot](docs/desktop.png)

## Measurements

Exit motion playback. Choose a tool from **Inspect** or the **Measure**
tab. Click inside a face, away from edges and seams. **Esc** cancels.

| Tool | Select | Result |
| --- | --- | --- |
| Distance | Two surface points | Straight-line distance between clicks in mm |
| Angle | Two surface points | Angle between the outward surface normals in degrees |
| Radius | A cylindrical or spherical face | Radius in mm. For a hole, click the inside wall |
| Area | One face | Area of the entire face in mm² |

Measurements use the original STEP surfaces. Distance depends on your
clicks and may differ from the minimum clearance. The grid has no fixed scale.

## Motion

### Test one movement

Select a part and choose **Validate → Motion test…**. Set the axis,
signed distance in mm, and number of steps. Click **Test motion**.
A negative distance reverses direction. All other parts stay fixed.

### Build a motion program

Choose **Validate → Motion program…** or **Program…** in the playback strip.

![Motion editor showing synchronized door and window movements and a later rail movement](docs/motion-program.png)

1. Select the part and choose **Translate** (mm) or **Rotate** (degrees).
   Set the model axis and signed distance or angle.
2. For rotation, enter **Pivot X, Y, Z** in mm. Use a point on the hinge
   at the start of the turn. Zero uses the model origin.
3. Enter **Start** and **Duration** in seconds. You can also drag a block
   to change its start or drag its right edge to change its duration.
4. Set **Steps** to divide the move into equal intervals. RealityCAD checks
   all moving parts together at every scheduled position.
5. Use **Add move** or select a row and click **Remove**. Click
   **Use program**, then **Test motion**.

Each move starts from the previous position. Axes and pivots stay fixed
in model coordinates. A part holds its position during gaps. Different
parts can move simultaneously. Moves on the same part cannot overlap in time.

For example, these instructions move a slide out, hold it for one second,
and return it to its starting position.

| Part | Movement | Start | Duration |
| --- | --- | --- | --- |
| Slide | X +20 mm | 0 s | 2 s |
| Slide | X −20 mm | 3 s | 2 s |

### Run the collision example

1. Choose **File → Reference assembly** and wait for the checks to finish.
2. Choose **Validate → Motion program… → Open…** and load
   [docs/examples/door-and-rail.json](docs/examples/door-and-rail.json).
3. Click **Use program → Test motion**. The first detected overlap is
   between `track_rail` and `ma_base` at [2.2 seconds](tests/test_motion.py).
4. Click **Isolate** and compare **Prev** and **Next**. After testing finishes,
   choose **Program…**, reduce rail travel from 50 mm to 10 mm, and rerun.
   The sampled overlaps disappear. Rotation still requires review.

[Collision screenshot](docs/program-playback.png)

### Control playback

| Control | Effect |
| --- | --- |
| **Play / Pause** | Start or hold playback. Calculations continue while paused |
| **Prev / Next** or timeline | Step or drag through calculated positions |
| Speed selector | Change viewing speed. Edit **Duration** to change programmed timing |
| **First overlap** | Jump to the earliest detected collision. Red timeline marks indicate overlapping positions |
| **Isolate / Show all** | Show the parts involved in the current overlap or restore all parts |
| **Stop** | Cancel calculations at a frame boundary. The result stays incomplete |
| **Exit** | Restore original positions, visibility, and the stationary report |

Playback pauses at the first detected overlap. Orange indicates programmed
parts. Red highlights an overlap partner. Dashed boxes mark the overlap area.
Press **Play** to continue along the prescribed path through the obstruction.

## Results

The **Gate report** covers the stationary assembly. **Motion test** covers
the programmed path. Hidden parts still count in both.

| Result | Meaning |
| --- | --- |
| **PASS** | The listed checks passed. Read **Skipped** and **Limits** for exclusions |
| **FAIL** | A check found a problem. Inspect the named parts or failed condition |
| **REVIEW REQUIRED** | The checks left an open question. Read the report for the reason |
| **ERROR / Incomplete** | A calculation failed or stopped. Resolve the cause and rerun |

Motion checks allow surfaces to touch. Overlap volume in mm³ measures how
much space two solids share. Brackets after a part name identify a solid
within that part.

**The first red frame may be later than first contact.** A thin obstacle can
fall between samples. Increase **Steps** to examine the path more closely.
Rotation always leaves uncertainty between samples, even after a full turn.

Motion checks skip pairs of stationary parts without instructions. They
follow the movements you specify at constant rates. They do not infer
attachments or calculate motor response, impact forces, or damage. A pass
does not certify safety.

## Assembly checks

The included OL-000-001 machine has preset checks, called a **gate**.
Choose a profile in the toolbar, click **Run gate** (**Ctrl+Enter**),
then open **Validate → Check details**.

- **Assembly checks** covers overlap, seating, spacing, mounting holes,
  transfer heights, and access.
- **Assembly + systems** also checks declared connections and traces
  possible failure paths.
- **Chamber buckling · FINAL** evaluates a specified load on the built-in
  reference chamber. It requires [additional setup](docs/installation.md#optional-chamber-analysis).

Under **File → Examples**, choose **Cross module interference** to inspect
overlapping chambers, **Floating module** or **Sunk module** for seating
errors, **Misaligned mount** for blocked holes, or **Blocked access** for
an obstructed port. **File → Reference assembly** restores the original.

## Save and export

| Keep | Command |
| --- | --- |
| Picture of the views | **File → Save viewport…** (**Ctrl+Shift+S**) saves a PNG |
| Editable movements | **Save as…** in the program editor. Reopen with **Open…** against the exact same STEP file |
| Motion results | **Export motion manifest…** before changing inputs or leaving playback |
| Stationary results | **File → Export manifest…** |
| Structural evidence | **File → Save V&V note…** when available |

A **program** contains instructions. **Use program** keeps them in memory
for this session. Save before quitting (**Ctrl+Q**). A **manifest** is a
JSON record of inputs, checks, and results. Run records stay in `manifests/runs/`.

## Tools and shortcuts

Right-click a view or press **Space** for **Tool Finder**. Choose a category
and command, or press **/** to search. Use the arrow keys and **Enter** to
select a result. **Esc** closes Finder.

**Tab** cycles categories. **Alt** plus a tile letter opens that category.
Outside search, press the command's letter. For Radius, press **Alt+M**,
then **R**. The lower-left gear opens display tools.

To reassign a key, open **Window → Keyboard Shortcuts…**, find the command,
select its row, click the shortcut field, and press the new combination.
Resolve conflicts and click **Save**. **Clear** removes a binding.
**Restore default** resets one command. **Reset all** restores all defaults.
**Cancel** discards edits. Different Finder categories can reuse letters.

**Help → Workspace controls** lists basic controls. **Window → Reload
stylesheet** applies [appearance changes](docs/technical-reference.md#adjust-the-desktop-design).

## Browser viewer

After [browser setup](docs/web-viewer.md), run `./realitycad` and open
[the local viewer](http://127.0.0.1:8765). Stop it with **Ctrl+C**.

- Choose an example from the header or **Import STEP** for trusted models
  up to [64 MiB](src/gui/__main__.py). Use **/** to search, the eye icons
  to hide parts, and **Properties** for dimensions, volume, and isolation.
- Drag to rotate, right-drag to pan, and scroll to zoom. Choose a camera
  angle from the view menu or expand the viewport. **F** fits the assembly,
  **E** toggles edges, **G** toggles the grid, and **Esc** clears selection.
- **X** toggles X-ray. **B** toggles the exploded view. Checks use the
  original positions.
- **Run gate** repeats the current checks. Choosing a profile from the
  arrow starts it immediately. Use **Inspect parts**, **Scope & limits**,
  and **Export manifest** to review and save results.
- Run `./realitycad --archive` to share `build/gui/RealityCAD.html` offline.
  It includes saved examples and reports. New imports and checks require
  the local viewer.

## Command line

The [technical reference](docs/technical-reference.md) covers setup and
commands for additional checks.

| Task | Instructions |
| --- | --- |
| Screen declared substances and processes | [Design declarations](docs/technical-reference.md#design-declarations) |
| Check stock, prices, and approved alternatives | [Parts catalogue](docs/technical-reference.md#catalogue). Live searches send part numbers to Digi-Key and never place orders |
| Check the reference machine | [Assembly fit](docs/technical-reference.md#m1-assembly-gate) · [Chamber analysis](docs/technical-reference.md#m2-structural-verification) |
| Trace failure paths and test detection | [System connections](docs/technical-reference.md#m3-systems-contract) · [Fault examples](docs/technical-reference.md#m4-regression-harness) |
| Run linked simulations or a combined check | [Thermal and mechanical example](docs/technical-reference.md#m5-thermal-and-structural-co-simulation) · [Combined example](docs/technical-reference.md#m6-end-to-end-submission) |

## Troubleshooting

- **Empty view** — Press **A**, then **F**. If needed, choose **View → Reset cameras**.
- **Disabled tools** — Wait for calculations to finish. Exit playback before
  opening another file, measuring, or running stationary checks.
- **Program won't load** — Reopen the original STEP file. A revised export
  has a different file identity.
- **Startup errors** — See [desktop installation help](docs/installation.md)
  or [browser setup](docs/web-viewer.md#start-the-local-viewer).
