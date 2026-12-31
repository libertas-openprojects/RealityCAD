# RealityCAD

> Simulate everything... Or that was the idea anyway. Unfortunately, laws of physics had to ruin all the fun. So you can only simulate almost everything.

RealityCAD is a Linux desktop app for designing parts and testing mechanical
assemblies. Build a parametric model or open a STEP file, move its parts,
and see where they collide. You can also simulate
a drive under load, watch a motor overheat, or check how a component deforms
on impact.

![Motion playback paused with the orange rail overlapping the red base.](docs/program-playback.png)

## Start on Linux

You need a graphical desktop and either Python 3.11 with virtual environment
support or `uv`. Open a terminal in the project folder. Run setup once to
download the desktop dependencies, then launch the app.

```bash
./realitycad-desktop --setup
./realitycad-desktop
```

If setup reports **Desktop imports OK** followed by **Chamber buckling FINAL
unavailable**, you can still inspect models and test motion. See
[installation help](docs/installation.md) for the optional chamber analysis
and troubleshooting.

## Design a part

Select **1 · Modelling** or press **Alt+1** to [sketch and build a solid](docs/modelling.md). To try
a finished example, open [plate.rcad](docs/examples/plate.rcad) with
**File → Open RealityCAD project…** and double-click **width** to resize it.
Use **Send to inspection** to measure a STEP snapshot. To keep simulation
inputs with your design, try [Project studies](docs/linked-studies.md).

## Try a collision

1. Choose **File → Reference assembly** and wait for the checks to finish.
2. Choose **Validate → Motion program… → Open…** and select
   [door-and-rail.json](docs/examples/door-and-rail.json).
3. Click **Use program**, then **Test motion**. Playback pauses when the
   rail overlaps the base. Click **Isolate** and step through the collision
   with **Prev** and **Next**.

To try a shorter movement, click **Show all → Program…** and reduce
`track_rail` travel from **50 mm** to **10 mm**. In the
[example run](USERGUIDE.md#run-the-collision-example), the overlap disappears
but the rotating door still needs review. A collision can occur between
sampled positions.

You can also [open your own STEP file](docs/README.md#open-your-own-model),
measure features, and program several parts to move together. RealityCAD
leaves the original STEP file unchanged.

## Run a physics simulation

A motion program follows the path you specify. A simulation can tell you
whether a drive can actually follow it under the loads you supply.

For the drive example, install the optional physics tools on Linux x86-64.
The installer uses `pip` and `dpkg-deb`.

```bash
./realitycad-desktop --setup-physics
./realitycad-desktop docs/examples/slide.step
```

Choose **Validate → Simulation scenario… → Open JSON…**, select
[slide.json](docs/examples/slide.json), and click **Run scenario**.
Open **Scenario results → Summary**. The example deliberately trips the
current limit, so the slide misses its target. The
[drive walkthrough](docs/scenarios.md#try-a-drive-failure) shows how to
change the limit and replay the result.

| What would you like to test? | Where to start |
| --- | --- |
| Can a motor keep running as it heats up? | [Motor temperature and shutdown](docs/coupled-studies.md#watch-a-motor-overheat) |
| What happens when a sensor stops updating? | [Controller faults](docs/control-and-faults.md#scan-sensor-faults) |
| How does a part deform on impact? | [Flexible impact](docs/high-priority-studies.md#flexible-impact) |
| What happens when a connection breaks? | [Bond failure and separation](docs/high-priority-studies.md#breakable-bond) |
| How closely does a model match an experiment? | [Coil measurements and predictions](docs/high-priority-studies.md#compare-a-coil-with-a-published-experiment) |

## Read a report

- **PASS** applies only to the checks that ran. Read **Skipped** and **Limits**
  to see what the report leaves out.
- **FAIL** means a check found a problem. Inspect the affected parts or the
  limit that was exceeded.
- **REVIEW_REQUIRED** flags unresolved questions, such as motion between
  frames or a simulation without independent validation.
- **ERROR** means a calculation could not finish. Check the report for the cause.

The built-in fit and chamber checks are specific to the reference machine.
Simulation studies use the inputs and connections you define. See
[model capabilities and limits](docs/coupled-studies.md#roadmap-coverage)
before applying results to a design. A passing report does not certify safety.

> **Use RealityCAD as a sanity check only.** Its simulations are not certified
> for design approval. Treat every result with skepticism, even a **PASS**.
> Never use RealityCAD as the final go-ahead to build. Have a qualified person
> review the design and independently verify the results before building.

## Guides

[User guide](USERGUIDE.md) · [Desktop quick start](docs/README.md) ·
[Simulation scenarios](docs/scenarios.md) · [Browser viewer](docs/web-viewer.md) ·
[Command line and technical reference](docs/technical-reference.md)
