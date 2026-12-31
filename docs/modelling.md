# Parametric modelling

Open **File → New parametric model…** in RealityCAD Desktop or press
**Ctrl+N**. To modify an existing design, choose **File → Open RealityCAD
project…** and select an `.rcad` file. Try the [sample plate](examples/plate.rcad).

![The sample plate in the modeller. History shows four parameters, a sketch, the extrusion and a fillet.](modeller.png)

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

**Send to inspection** closes the modeller and opens a STEP snapshot in the
main workspace. Save the project when prompted to retain the editable history.
The snapshot stays independent. After changing a design, send it again and
check the inputs of any motion program or simulation before rerunning it.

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
| Find a command | Right-click in either view or press **Space**, then **/** to search. Customise modeller bindings under **View → Keyboard shortcuts…**. |

Click a sketch in History to return to its plane. Each new feature goes
at the end of the history. If an edit breaks a later feature, RealityCAD
keeps the previous model. Remove the dependent operation first if you need
to leave its profile open while editing.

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

The last two rows ignore **Value**. A partially constrained sketch can have
multiple solutions. Check the rebuilt shape before using it.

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
Faces are identified by their source feature and unique outward axial
direction. Missing or ambiguous matches stop the edit. Arbitrary curved
faces and persistent imported STEP topology are unsupported.

## Files and recovery

The native file stores parameters, point IDs, constraints and ordered
features. STEP carries the geometry. Opening a STEP file in the main
workspace does not reconstruct its construction history.

The desktop writes each successful edit to `build/gui/autosave.rcad`.
After an interruption, open the modeller and choose **Yes** to recover,
then save under a project name. **No** discards the recovery copy.
Undo history lasts for the editing session. One modelling window can own
the recovery folder at a time.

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
