# Test a part as you edit it

Open [linked-bar.rcad](examples/linked-bar.rcad) in RealityCAD Desktop and
choose **Project studies**. The project includes a bar, a row of holes and
two studies with synthetic material data.

![A patterned bar with its loaded end outlined in blue and the compression study open.](linked-bar.png)

## Compare two designs

1. Select **Mass** and click **Run study**. The panel shows which output
   solid each material assignment refers to. In this example, `solid_1`
   is the feature named `Row`.
2. Double-click **length** in History. Enter a different length. The
   first hole and the spacing both follow the length parameter.
3. **Outdated** means that the last run belongs to another project state.
   Click **Run study** again, or enable **Rerun after edits**. Compare
   **Latest** and **Previous** in the panel.
4. To check the effect of the holes under load, choose **Compression**.
   This study requires the [CalculiX runtime](installation.md).
   Choose **Run study → View current results** and inspect the fields.
   Select **Root** or **Tip** in History to see the corresponding face.

The example requires review. Its material and loads are illustrative and
the mesh has no convergence study. No physical validation is implied.
A mesh quality error requires attention to the geometry or mesh settings.
An earlier result cannot validate the changed part.

## Attach a study to your own part

Choose **New study**, enter a name and use the [scenario editor](scenarios.md).
Assign materials using the displayed solid IDs. For the structural part
study, pick the end faces in the modeller first. Use their History names
with an `@` prefix in the scenario. The following excerpt is from the
[bar example](examples/linked-bar.rcad).

```json
{
  "part": {
    "part": "solid_1",
    "fixed": "@Root",
    "loaded": "@Tip",
    "mesh_mm": 0.6,
    "pressure_MPa": 0.1
  }
}
```

The structural solver accepts unique planar Cartesian end faces. An angled
face may host a sketch but cannot be used as a support or load here.
Existing `X-`, `X+`, `Y-`, `Y+`, `Z-` and `Z+` selectors also work.
The gate stops if a picked boundary splits or disappears. Pick a replacement
on the final body and use **Edit / rebind** to update the study.

**Save study** updates the open document. Press **Ctrl+S** to keep its
inputs in the project. Changing the output bodies, their order or their
saved identities requires a review of solid IDs and assignments. Reusing an
old name for a new feature does not restore its previous identity.

## What gets rerun

The desktop runs studies in a worker process. You can continue modelling
while a study runs. Each run uses its own snapshot. An edit during a run
leaves that result associated with the earlier revision. Automatic reruns
apply to the selected study and are off when you open a project.

Every project edit invalidates the displayed result until the project
matches the last run again. A new run rebuilds the model, exports STEP,
checks that the exported solids correspond to the bound bodies, resolves
the scenario and runs the existing gate. Studies regenerate their meshes.
The panel remembers the latest two completed reports per study for a saved
project at the same path. Moving the project or removing the local report
files breaks that history. Unsaved projects keep their results in this session.
Hover over the comparison to see the report paths. The desktop stores
manifests and run inputs under `build/gui/studies/`.

## Run from the terminal

From the repository root in the [configured environment](installation.md),
run either command.

```bash
.venv/bin/python -m src.cad.studies docs/examples/linked-bar.rcad Mass
.venv/bin/python -m src.cad.studies docs/examples/linked-bar.rcad Compression
```

The command prints the gate manifest path. It returns zero only for PASS.
The [binding code](../src/cad/studies.py) and [regression tests](../tests/test_modelling.py)
show the identity checks and how to run a study from Python.
