"""Run the same gate as the CLI in an isolated GUI worker process."""

import gzip
import json
from pathlib import Path
import sys

from src.gate.runner import run
from src.gui.worker import resolve_model


if __name__ == "__main__":
    model, contract, spec, dest = sys.argv[1:]
    path = Path(model) if model.startswith("build/gui/") else resolve_model(model)

    def emit(frame):
        print("SCENARIO_FRAME " + json.dumps(frame, allow_nan=False), flush=True)

    manifest, _ = run(
        path,
        contract=contract,
        scenario=spec,
        on_frame=emit,
        inspection_snapshot=path.with_suffix(".source.json").exists(),
    )
    output = dict(
        record=json.loads(manifest.read_text()),
        note=None,
        profile="Simulation scenario",
    )
    Path(dest).write_bytes(
        gzip.compress(json.dumps(output, allow_nan=False).encode(), 1)
    )
