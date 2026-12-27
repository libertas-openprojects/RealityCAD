# RealityCAD in a browser

Use the web viewer to inspect a STEP model or show someone a saved example
without installing the desktop interface. For measurements and programmable
motion, use [RealityCAD Desktop](README.md).

## Start the local viewer

From the project folder, create the Python environment if you have not
already set it up. You need Python 3.11 with venv support and the system
libraries used by OpenCASCADE. See the [runtime instructions](technical-reference.md#install-and-test)
if you are on a minimal system.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The first launch also needs Node.js, npm, and an internet connection to
download and build the viewer. Run `./realitycad`, leave the terminal open,
and visit [RealityCAD](http://127.0.0.1:8765) in a browser with WebGL 2
support on the same computer.

If the port is busy, run `./realitycad --port 8766` and open
[the alternate address](http://127.0.0.1:8766). Press **Ctrl+C** in the
terminal to stop the viewer. The server accepts local connections only.

## Inspect the example

![RealityCAD showing the reference assembly and its geometry report](gui.png)

1. The reference assembly opens and runs its geometry checks. Drag to orbit,
   right-drag to pan and scroll to zoom. Select a part in the tree or model
   to inspect its measured bounds, hide it or isolate it.
2. Choose **Machine assembly → Module collision** in the header. In the failed
   report, choose **Inspect parts** to isolate the offending pair. The outline
   marks overlap bounds. Display meshes, exploded views and visibility changes
   never affect the checks on the original STEP.
3. Click **Run gate** to repeat the checks. The arrow beside it lets you
   choose another set of checks, which starts immediately. **Assembly +
   systems** includes example connections between components. **Chamber
   buckling · FINAL** is an [optional structural analysis](installation.md#optional-chamber-analysis)
   for the built-in reference machine.
4. Read **Scope & limits** to see what the result covers. Click **Export
   manifest** to save a JSON record of the checks and findings.

## Open your own model

**Import STEP** accepts trusted solid models up to the [server limit](../src/gui/__main__.py)
of 64 MiB. Uploaded copies stay under `build/gui/` with random filenames.
Only models matching the included OL-000-001 assembly support the preset checks. The viewer cannot edit
geometry or infer materials from a STEP file.

## Share an offline copy

Run `./realitycad --archive` to generate `build/gui/RealityCAD.html`. Copy
that file to another computer and open it directly in a modern browser.
It contains the reference, collision, floating and blocked-access scenes and
their saved geometry reports. It supports interactive inspection and manifest
downloads offline. Importing files and running fresh checks require the server.
