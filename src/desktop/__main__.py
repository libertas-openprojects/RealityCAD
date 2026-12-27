"""Launch RealityCAD Desktop on the reference assembly or a trusted STEP file."""
import argparse
import os
from pathlib import Path
import sys


def shortcut():
    root = Path.cwd()
    dest = root/"build/gui/RealityCAD.desktop"
    dest.parent.mkdir(parents=True, exist_ok=True)
    executable = str(root/"realitycad-desktop")
    for ch in ('\\', '"', '$', '`'):
        executable = executable.replace(ch, '\\'+ch)
    executable = executable.replace('\\', '\\\\').replace('%', '%%')
    dest.write_text(
        "[Desktop Entry]\nType=Application\nName=RealityCAD\n"
        f'Exec="{executable}" %f\nIcon={root}/src/desktop/realitycad.svg\n'
        "Categories=Graphics;Engineering;\nTerminal=false\n"
    )
    dest.chmod(0o755)
    print(dest)


def main():
    parser = argparse.ArgumentParser(prog="realitycad-desktop", description=__doc__,
                                     epilog="Run ./realitycad-desktop --setup to install desktop dependencies.")
    parser.add_argument("step", nargs="?", type=Path)
    parser.add_argument("--shortcut", action="store_true", help="Generate a Linux desktop launcher")
    parser.add_argument("--check", action="store_true", help="Check imports without opening a window")
    args = parser.parse_args()
    if args.shortcut:
        return shortcut()
    try:
        from PySide6.QtWidgets import QApplication
        from .window import Window
        if args.check:
            import build123d
            print(f"Desktop imports OK with {sys.executable} (Python {sys.version.split()[0]})")
            return
    except ModuleNotFoundError as exc:
        parser.exit(1, f"{sys.executable} (Python {sys.version.split()[0]}) cannot import {exc.name}.\n"
                    f"Run ./realitycad-desktop --setup from {Path.cwd()}.\n")
    except (ImportError, OSError) as exc:
        parser.exit(1, f"Desktop dependency failed to load with {sys.executable}\n{exc}\n"
                    "Check the system libraries and Python environment in docs/README.md.\n")
    if not any(os.environ.get(key) for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")):
        parser.error("Open RealityCAD Desktop in a graphical Linux session.")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RealityCAD")
    app.setStyle("Fusion")
    window = Window()
    window.show()
    window.load(args.step or "baseline")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
