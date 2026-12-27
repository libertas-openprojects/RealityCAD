# Installation help

For the usual Linux installation, follow [Start RealityCAD](README.md#start-realitycad).
Open a terminal in the folder containing `realitycad-desktop` before running
any of the commands below.

| What happened? | Where to start |
| --- | --- |
| Python cannot find PySide6 or the environment is incomplete | [Repair the desktop installation](#repair-the-desktop-installation) |
| The app cannot connect to a display or reports library conflicts | [Check your desktop session](#check-your-desktop-session) |
| Qt libraries are missing on a minimal Debian installation | [Minimal Debian runtime](#minimal-debian-runtime) |
| Setup says FINAL is unavailable, or reports a missing Gmsh or incompatible glibc | [Optional chamber analysis](#optional-chamber-analysis) |

## Repair the desktop installation

If Python cannot import PySide6, run `./realitycad-desktop --setup` from the
RealityCAD folder on the computer that will display the window. Setup installs
the required packages and checks that Python can load them. It needs Python 3.11
with venv support or `uv` to create a new environment. When a copied `.venv`
points to another Python version, setup preserves it and creates
`.venv/desktop`. Subsequent launches prefer that environment. Keep virtual
environments local to each host. If a previous install left an incomplete
`.venv/desktop`, move that subdirectory aside before retrying setup.

## Check your desktop session

Normal desktop startup uses host libraries. If a shell already exports
`LD_LIBRARY_PATH` with Debian staging paths, run the launcher from a fresh shell
without those exports.

To launch by icon, run `./realitycad-desktop --shortcut`. Open the generated
`build/gui/RealityCAD.desktop` in your file manager. Your desktop may ask you
to allow launching it. The shortcut points to this folder.
Create a new shortcut if you move the folder. The application requires a graphical
Linux session on the machine running RealityCAD. A shell in a headless container
alone cannot display the window.

## Minimal Debian runtime

First follow the [base installation instructions](technical-reference.md#install-and-test)
to create the project environment and stage its CAD libraries.

On Debian Bookworm amd64 systems missing Qt's X11 libraries, run
`.venv/bin/python scripts/cad_runtime.py --qt`. This stages checksum-pinned
Debian libraries under `.venv/qtlibs/`. On this minimal system use
`REALITYCAD_STAGED_LIBS=1 ./realitycad-desktop --setup` and
`REALITYCAD_STAGED_LIBS=1 ./realitycad-desktop`. Leave this option unset on
other distributions to avoid overriding host libraries. To run native tests without a display, use the following.

```bash
export LD_LIBRARY_PATH="$PWD/.venv/qtlibs/usr/lib/x86_64-linux-gnu:$PWD/.venv/qtlibs/lib/x86_64-linux-gnu:$PWD/.venv/native/usr/lib/x86_64-linux-gnu"
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q tests/test_desktop.py
```

## Optional chamber analysis

If setup prints **Desktop imports OK** followed by **Chamber buckling FINAL
unavailable**, you can still open the desktop with `./realitycad-desktop`.
The chamber analysis and selected-part pressure and heat studies need this setup.
For other solvers, see [simulation scenarios](scenarios.md).

If the desktop reports a missing `gmsh` module, close the app and run
`./realitycad-desktop --setup` from the project root. With the
[solver files](../m2-assets/README.md) present, setup checks the inventory
and installs the pinned Gmsh wheel offline into the same environment as the
desktop worker. Restart the app after setup.

The [pinned solver runtime](../src/sim/calculix/toolchain.json) requires
Debian Bookworm amd64 with glibc 2.36. The desktop can stay on a different
host glibc. On such a host, install a local Podman or Docker engine and run
the following once after setting up the desktop environment.

```bash
./realitycad-desktop --setup-final
./realitycad-desktop
```

Setup uses Podman when available, otherwise Docker. Run it as the same
user who launches the GUI. A local engine with access to the project directory
and network access for the initial image build are required. The build uses
the [Bookworm recipe](../src/gui/Bookworm.Dockerfile), Python requirements and
verified Gmsh wheel. It leaves the host glibc and staged solver files untouched.
Run setup again if the recipe, requirements or solver inventory changes.

Run `./realitycad-desktop --check` to verify the desktop packages and solver files. Neither
setup nor verification runs a simulation. On a compatible host the launcher
verifies the existing local toolchain directly. A failed FINAL check returns
a nonzero status. If the desktop imports passed, you can still launch the
other profiles separately.

**Running FINAL** on a different glibc starts a network-disabled worker for
the built-in chamber case. Selected-part studies also use this worker on incompatible hosts.
They pass a private copy of the input STEP and the selected study to the local engine. It receives
read-only access to the code, example files and solver packages
and reruns the same checks as [local verification](technical-reference.md#m2-structural-verification).
Each dispatch writes its own status manifest and a private output directory
under `manifests/runs/`. The gate record, V&V note and solver outputs live
inside that directory. The GUI displays the engineering verdict from the
worker. A successful dispatch alone says nothing about the engineering verdict.
