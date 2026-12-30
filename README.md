# RealityCAD

> Simulate everything... Or that was the idea anyway. Unfortunately, laws of physics had to ruin all the fun. So you can only simulate almost everything.

RealityCAD is a Linux desktop app for inspecting mechanical assemblies and
checking how their parts move together. Open a STEP file, choose a part, and
give it a path. If it runs into another part, playback pauses so you can
rotate the model, isolate the pair, and see where they overlap.

![RealityCAD paused as the moving rail meets the base of the aligner. The two parts are highlighted in orange and red.](docs/program-playback.png)

## What can I do with it?

- **Inspect a design.** Compare four views of the same assembly, hide parts
  that block your view, and measure distances, angles, radii, and surface areas.
- **Try a movement.** Slide a part along an axis or rotate it around a pivot.
  Set start times and durations to see several parts move together.
- **Investigate a collision.** Step through the movement, inspect the overlap,
  and save a screenshot or a report to share with someone else.
- **Test a drive or load.** [Simulation scenarios](docs/scenarios.md) let you inspect motion under force, see how heat changes a part and trace a power failure to a missed target.

Bring a solid model exported from your CAD software, or start with the
included example. Geometry edits happen in your CAD software. RealityCAD
lets you test a movement without changing the original file.

## Get started on Linux

You need a graphical desktop and either Python 3.11 with virtual environment
support or `uv`. Open a terminal in the RealityCAD folder. Run the first
command once to install the desktop app's dependencies, then the second
whenever you want to open it.

```bash
./realitycad-desktop --setup
./realitycad-desktop
```

If setup says **Desktop imports OK** and then **Chamber buckling FINAL
unavailable**, you can still launch the app. That message concerns an
[optional structural analysis](docs/installation.md#optional-chamber-analysis).

## See a collision on your first launch

Wait for the included assembly to load. Choose **File → Examples → Cross
module interference**. This example deliberately places two parts too close
together. When the report shows **FAIL**, click **Isolate** in the report
to see the pair. Press **A** to bring the rest of the assembly back.

Next, [try the moving door and rail](docs/README.md#play-the-example-motion)
or [open your own STEP file](docs/README.md#open-your-own-model).

## What the results mean

RealityCAD checks for overlap at sampled positions along the path you
specify. A collision can occur between samples. The app flags uncertain
intervals for review. Programmed motion assumes the part follows your path.
Driven joints calculate motion from forces using a simplified model. The built-in fit and chamber checks are specific
to the example machine. A passing report does not certify a design as safe.

## Guides

[User guide](USERGUIDE.md) · [Desktop quick start](docs/README.md) · [Installation help](docs/installation.md) ·
[Browser viewer](docs/web-viewer.md) · [Command line and technical reference](docs/technical-reference.md)
