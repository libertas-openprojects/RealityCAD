"""STEP export entry point for the OpenFab machine pipeline.

Regenerates every machine STEP artifact from the current parameters: one
compound per module, plus bed, track, and the full assembly. This is the
single exporter both the FreeCAD front end (tooling/freecad/view.sh) and the
assembly test suite use, so the viewer can never go stale against build/step
and the suite re-checks the export wiring on every parameter change.

Usage:
    PYTHONPATH=tooling .venv/bin/python -m fabmachine.export [--dest DIR]

Compound caveat: build123d ``Compound(children=...)`` re-parents its
children, so a part added to a second compound is silently removed from the
first. Each group compound is therefore exported immediately after creation,
and the full assembly (which takes every part) is exported last.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from build123d import Compound, export_step

from .assembly import make_machine_assembly
from .params import AssemblyParams

REPO = Path(__file__).resolve().parents[2]
STEP_DIR = REPO / "build" / "step"

GROUP_KEYS = (
    ("machine_bed", ("bed",)),
    ("machine_track", ("track_rail",)),
    ("machine_loadlock", "ll_"),  # prefix: part keys are ll_*
    ("machine_rie", "rie_"),  # prefix: part keys are rie_*
    ("machine_aligner", "ma_"),  # prefix: part keys are ma_*
    ("machine_assembly", None),  # every part, last (takes all)
)


def export_machine_step_files(
    dest: Path = STEP_DIR, p: AssemblyParams | None = None
) -> dict[str, Path]:
    """Export all machine STEP artifacts to ``dest``; return {stem: path}."""
    parts = make_machine_assembly(p or AssemblyParams())
    dest.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for stem, keys in GROUP_KEYS:
        if keys is None:
            keys = tuple(parts)
        elif isinstance(keys, str):
            keys = tuple(k for k in parts if k.startswith(keys))
        if not keys:
            raise RuntimeError(f"no parts for {stem}; assembly keys changed?")
        out = dest / f"{stem}.step"
        export_step(Compound(children=[parts[k] for k in keys]), str(out))
        written[stem] = out
    return written


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export OpenFab machine STEP artifacts."
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=STEP_DIR,
        help="output directory (default: build/step)",
    )
    args = parser.parse_args()
    for _stem, path in export_machine_step_files(args.dest).items():
        print(f"{path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
