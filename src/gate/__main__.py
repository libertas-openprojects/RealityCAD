import argparse
import json
import sys
from pathlib import Path

from .runner import run


def main():
    parser = argparse.ArgumentParser(description="RealityCAD declaration and STEP gate")
    parser.add_argument("design", type=Path)
    parser.add_argument("--contract", choices=["ol-000-001", "generic"])
    parser.add_argument("--declarations", type=Path)
    parser.add_argument(
        "--scenario", type=Path, help="Model-bound scenario or saved motion program"
    )
    parser.add_argument("--systems", type=Path)
    parser.add_argument("--bom", type=Path)
    parser.add_argument(
        "--live-catalogue",
        action="store_true",
        help="Send requested and approved MPNs to Digi-Key for live pricing",
    )
    parser.add_argument("--coupled", action="store_true")
    parser.add_argument("--structural", type=Path)
    parser.add_argument("--nominate-final", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("manifests/runs"))
    args = parser.parse_args()
    try:
        path, gate = run(
            args.design,
            args.output,
            contract=args.contract,
            declarations=args.declarations,
            scenario=args.scenario,
            structural=args.structural,
            nominate_final=args.nominate_final,
            systems=args.systems,
            coupled=args.coupled,
            bom=args.bom,
            live_catalogue=args.live_catalogue,
        )
    except OSError:
        print("Manifest persistence failed. No verdict available.", file=sys.stderr)
        return 3
    print(json.dumps({"manifest": str(path), **gate}, indent=2))
    return {"PASS": 0, "FAIL": 1, "REVIEW_REQUIRED": 2, "ERROR": 3}[gate["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
