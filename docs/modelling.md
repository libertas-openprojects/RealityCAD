# Parametric modelling

Choose **1 · Modelling** on the left rail or press **Alt+1**. The sketch
canvas, feature history and 3D view open in the main window. Switch to
any other phase and return with **Alt+1** to resume the same project.

Use **Ctrl+N** to start a new project or **File → Open RealityCAD project…**
to open an `.rcad` file. Try the [sample plate](examples/plate.rcad).
**File → Close project** ends the editing session.

![The sample plate in the modeller. History shows four parameters, a sketch, the extrusion and a fillet.](modeller.png)

To compare simulations after changing a dimension, open
[linked-bar.rcad](examples/linked-bar.rcad) and follow
[Test a part as you edit it](linked-studies.md).

## Make a plate with a hole

1. Choose **New sketch**. Keep the XY plane. Click **Rectangle**, then click
   two opposite corners on either side of the origin.
2. Choose **Circle**. Click the origin and a second point inside the rectangle.
   The inner contour will become the hole.
3. Choose **Add parameter**, name it `thickness` and enter `8`.
4. Choose **Extrude**. Enter `thickness` for **Depth** and click **OK**.
   Drag in the 3D view to rotate the plate.
5. Double-click `thickness` under **Parameters** and change it. The model
   rebuilds through the last feature. **Ctrl+Z** undoes a change and
   **Ctrl+Shift+Z** restores it.
6. Press **Ctrl+S** and save an `.rcad` project. **File → Export STEP…**
   creates a separate solid model for other applications.

**Send to inspection** switches to **5 · Inspect** with a STEP snapshot of
the current solids, including unsaved edits. Your project stays open.
Switching phases alone keeps the previous inspection model. After changing
the design, click **Outdated** to refresh the snapshot and check the inputs of
any motion program or simulation before rerunning it.

## Sketch controls

| Task | Action |
|---|---|
| Draw a line, rectangle or circle | Use **L**, **R** or **C**. Click the endpoints, opposite corners or centre and rim. |
| Draw an arc | Click the start, a point on the arc and the end. |
| Close a polygon | Click the first vertex again. |
| Join geometry | Click an existing point to reuse its ID. |
| Make a guide | Turn on **Construction** before drawing. Dashed guides are excluded from solid operations. |
| Move a point | Press **Esc**, then drag a numbered point. Edit points with expressions in History. |
| Set exact coordinates | Double-click a point in History and enter X and Y in sketch coordinates. |
| Pan, zoom or fit | Middle-drag, scroll or press **F**. Use **Reference → Snap to 1 mm** to toggle grid snapping. |
| Edit or remove | Double-click a history row to edit it. Select a row and press **Delete** to remove it. Remove dependent features first. |
| Find a command | Tap **Right Alt** to open or close Finder. Type a tool name prefix, then click its button or hold **Right Alt** and press its letter. Right-click and **Space** also open Finder. Customise modeller bindings under **View → Keyboard shortcuts…**. |

Click a sketch in History to return to its plane. To open a profile while
editing it, use [Edit sketch in draft](#replace-a-profile-used-by-later-features).
New features go at the end unless you [insert them earlier](#insert-or-move-a-feature).

## Dimensions and constraints

Lengths use millimetres. Revolve, plane and constraint angles use degrees.
Expressions support parameter names, arithmetic, `**`, `pi`, `abs`, `sqrt`,
`sin`, `cos`, `tan` and `radians`. Trigonometric functions take radians.
For example, enter `width / 2` or `length * cos(radians(30))`.

A point starts fixed to its coordinates. **Free** lets the solver move it,
using those coordinates as the starting guess. **Add constraint** frees
the last listed point by default. If that point should continue following
a formula, clear **Release last point** and free another point instead.
The free DOF count estimates how many independent coordinates can still change.

| Constraint | Enter in **Points** | Meaning |
|---|---|---|
| Distance | `p1 p2` | Length between points. For a circle, use centre and rim to set the radius. |
| dx, dy | `p1 p2` | Signed change in X or Y. Use both to size a rectangle. |
| Angle | `p1 p2` | Direction from the first point to the second, measured from positive X. |
| Horizontal, vertical, coincident | `p1 p2` | Match Y, X or both coordinates. |
| Parallel, perpendicular, equal | `p1 p2 p3 p4` | Compare the segment from p1 to p2 with the segment from p3 to p4. Equal matches lengths. |

Only dimensions and angles use **Value**. A partially constrained sketch can have
multiple solutions. Check the rebuilt shape before using it.

## Pick geometry and create references

Choose **Pick face**, **Pick edge** or **Pick vertex** and click the
geometry in the 3D view. For an edge or vertex, click just inside the
solid. A blue outline marks the selection. Its History name, such as
`Face1`, is available to later features. Use a picked planar face to
sketch at an angle or a picked edge to round just that edge.

- **Reference → Datum point** takes three space-separated coordinates.
  **Datum axis** connects two points. A picked straight edge also defines
  an axis.
- **Coordinate frame** uses a point for the origin, an axis for the local
  Z direction and a second point toward local X. Select its name as a
  sketch plane.
- Create references before the sketch that uses them. In the sketch,
  choose **Reference → Project point**. Pick a datum, vertex or edge
  endpoint. Choosing a straight edge projects both ends and adds a
  construction line. Edit the source to move the projection.

The modeller matches a pick on its source feature using geometric type,
relative centre and, where available, face normal or adjacent surface types.
It follows surviving and modified geometry through operations with kernel
history. A missing or ambiguous match can require manual repair.
Double-click a pick to select its replacement. Check the highlighted
geometry after a major topology change. A geometric match alone cannot
guarantee the original design intent.

## Change feature history

A solid feature dialog previews the proposed result while you edit its
fields. Cancel to leave the model unchanged. A failed rebuild keeps the
last accepted design. For conflicting constraints, check the numbered
rules in the error message and the highlighted entries in History.

Select a feature and choose **Edit → Suppress / resume** to toggle it.
Suppression fails if another active feature still needs that input.
**Edit → View history here** displays the output at an earlier step.
Choose **Edit → Show final model** to resume editing. Unchanged branches
can reuse earlier geometry when their inputs match.

## Solid tools and references

- **Plane** offsets a base plane along its normal and optionally rotates
  it about local X, Y and Z. A sketch can use XY, XZ, YZ, a named plane
  or a face such as `Pad:Z+`. A face plane projects the world origin onto
  that face. Its local X follows world X, or world Y on X-facing faces.
- **Extrude** takes a signed depth along the sketch normal. **Revolve**
  rotates a section around a global axis. Keep the section on one side of it.
- **Sweep** follows one connected path sketch. Start the path on the
  profile plane. **Loft** connects the listed sketch IDs in order.
- **Fillet** rounds edges and **Chamfer** bevels them. Enter `Z+` to
  treat the perimeter of the upward-facing planar face, including inner
  edges. Enter `Z+ X+` for the single edge shared by those faces.
- **Shell** removes the chosen planar face and offsets the walls inward.
- **Boolean** offers **Union**, **Cut** and **Intersect**. Cut subtracts
  the tool from the body. For a hole in an existing part, extrude a circle
  through it as a separate solid, then cut.

Each operation must produce one connected solid. Separate branches can
produce several output solids. Earlier inputs remain editable in History.

### Holes, pockets and patterns

Choose **Solid → Hole** to specify the body, plane, centre coordinates,
diameter and depth. **Pocket** uses a closed sketch. Both cut opposite
the plane normal. Preview the direction before confirming.

In **Boolean**, choose **Linear pattern**, **Circular pattern** or
**Mirror**. The seed can be a hole, pocket, union or cut. A Boolean seed
repeats the tool operand. Count includes the original. Linear pitch is
the distance between copies and circular angle is the step between copies.
All instances must change the solid.

### Edit imported STEP geometry

**File → Import STEP solid…** embeds the chosen solid from a STEP file.
The imported body remains available if you move the original file.

- Pick a planar face and use **Finish → Offset planar face** for a
  signed extrusion or cut. This does not extend neighbouring angled walls.
- On a straight extrusion, pick an end face and choose **Rotate end face**
  about a datum or global axis, or **Replace end face** with another plane.
- Pick a complete cylindrical wall and use **Remove bore / boss** to fill
  a bore or trim a boss. Partial cylinders and compound features may fail.
- Select the imported feature and choose **Finish → Recognize stock and bores**.
  This tries local frames for rotated rectangular stock, parallel through
  or blind bores, counterbores and rectangular blind pockets. Unsupported
  shapes stay embedded. Undo restores the original STEP after recognition. It rejects a replacement if either solid has
  residual material when subtracted from the other. The reconstructed
  history is one possible model. It cannot recover the designer's intent.

## Files and recovery

The native file stores parameters, point IDs, constraints and ordered
features. STEP carries the geometry. Opening a STEP file in the main
workspace does not reconstruct its construction history.

The desktop writes each successful edit to `build/gui/autosave.rcad`.
After an interruption, open the modeller and choose **Yes** to recover,
then save under a project name. **No** discards the recovery copy.
Undo history lasts for the editing session. Only one RealityCAD instance can use
the modelling recovery folder at a time.

## Scripting

From the repository root, use the [desktop Python environment](installation.md).
This exports a resized copy without changing the sample project.

```bash
.venv/bin/python -m src.cad.project docs/examples/plate.rcad plate.step --set width=80
```

The [Python API](../src/cad/project.py) uses the same rebuild path as the desktop.

```python
from src.cad.project import Project

plate = Project.open("docs/examples/plate.rcad")
plate.parameter("width", "80")
plate.parameter("thickness", "width / 10")
plate.save("my-plate.rcad")
plate.export("my-plate.step")
```

Use `Project.add(kind, id, **settings)` to append features. For a grouped
edit, change a copy from `project.data` and pass it to `project.apply(data)`.
See the [example file](examples/plate.rcad) and [modelling tests](../tests/test_modelling.py)
for feature settings, reference failures and regeneration checks.

## Replace a profile used by later features

Select the sketch in History and choose **Sketch → Edit sketch in draft**.
Delete the old entities and draw their replacements. Later features are
temporarily hidden from History. If the profile cannot build, the draft bar
names the failing feature and the 3D tab shows the last committed solid.

**Apply draft** rebuilds the whole model as one undoable edit. If it fails,
correct the draft and try again. **Cancel draft** drops the changes. Drafts
have local undo and redo. Save, recovery, export, inspection and studies
use committed models only. A draft is lost if the app crashes.

## Repair a selection

Hover over a feature name to see its inputs and affected features and studies.
If a pick no longer resolves, review the affected items in the repair window.
Click the replacement on the indicated body or choose it by centre coordinates
from the list. Check the highlighted outline and confirm.
For a split reference used by a finishing operation the editor adds a new
pick immediately before that operation, preserving earlier uses. Replacing
a study-bound pick requires reviewing the study binding.

New circular edge and cylindrical face picks also record the number of
similar surfaces or curves. Pattern changes can therefore request review
even when the intended instance survived. Older picks lack this check.
Identical geometry at the same relative position can still be indistinguishable.

## Insert or move a feature

Choose a history row and use **Edit → Insert after selected**. The editor
opens a draft up to that row. Add the new feature and check the preview
before applying. For example, insert a hole after Pad in the plate example.
Rim will use the drilled body. Automatic replacement supports one downstream
body operation. Ambiguous branches, tool replacements and pattern seed
replacements need explicit editing.

Use **Edit → Move earlier** or **Move later** to move a row. Inputs must
precede their users. If a dependency blocks a move, deletion or suppression,
the error names the affected features.

## Pick points and edit dimensions

In Select mode click the points in order, then choose **Reference → Add
constraint**. Click empty space to clear the selection. Double-click a
constraint label on the sketch to edit it. A small ring indicates possible
movement near the current solution. A dependent rule adds no independent
restriction at that solution. These indicators use the local solver Jacobian.

- **Concentric** takes the two centre points.
- **Symmetry** takes the pair to mirror, then two points on the mirror axis.
- **Tangent** takes two points on the supporting line, then a circle centre
  and rim. Tangency can fall outside the drawn segment.

With snapping on, straight segment midpoints and crossings can be picked
while drawing. These snaps set coordinates without adding constraints.
**Project point** also accepts picked circles and arcs parallel to the sketch.
An oblique projection would require a conic and is refused.

Feature dialogs calculate their preview in the background. Editing a field
or closing the dialog discards the old result. A running kernel operation
can finish before cancellation takes effect. Apply and draft validation
still rebuild synchronously. An unchanged branch can reuse geometry only
when its authored settings, evaluated inputs and referenced objects match.

## Keep and compare revisions

**File → Name current revision** stores the committed model in a
`.rcad.history` folder next to the saved project. Copy that folder with
the file to keep its history. **Restore revision** loads a snapshot as an
undoable change. Save the project to make it the version that opens next time.

When inspecting an exported snapshot, the status bar shows its revision.
After changing the source, click **Outdated** to refresh from the open
project. This replaces the inspection model. Review the scenario assignments
and rerun checks. Older reports still describe the earlier geometry.

## Choose extrusion limits and edges

- **Symmetric** splits the total extrusion depth across the sketch plane.
  **Up to plane** follows a parallel datum or the plane of a planar face.
  The face boundary does not clip the extrusion.
- **Through all** cuts a hole or pocket from its plane through the far side
  of the current body. Place the plane outside or on the entry face.
- For separate or nested closed contours, enter an interior sketch point
  ID in **Region** on Extrude or Pocket. Use a construction line endpoint
  inside the desired region. Touching or intersecting contours are rejected.
- Enter multiple picked edge names separated by spaces in Fillet or Chamfer.

## Repeat a group of tools

For a counterbore, make a pilot hole, then a wider shallow cut on the
drilled body. Choose the shallow cut as **Seed** and enter the pilot hole
ID in **Group**. For more tools, list earlier IDs in order, separated by
spaces. Each must operate on the previous result. Linear, circular and
mirror patterns replay those tools at every instance.

For an array choose **Linear pattern**. Set **Count2** above one and choose
a second axis and pitch. Both counts include the original location.

## Edit a sketch entity

Choose **Sketch → Slot**, click the two end centres, then a point on the
rim at the second end. To edit an existing entity, select its row under
the sketch in History and choose a tool from **Sketch**.

- **Trim** or **Extend** moves the chosen end of a straight segment to
  the intersection with another line, continued infinitely.
- **Offset** creates a parallel line or concentric circle. Positive values
  mean left along the line or outward from the circle.
- **Mirror entity** copies an entity across the local X or Y axis.

Generated points follow the source points. Trim and Extend retain the old
endpoint and its constraints as inputs. Use a draft when changing a
profile that already drives a solid.
