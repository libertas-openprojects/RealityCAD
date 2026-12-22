import argparse
import json
import sys
from pathlib import Path

from .runner import run


def main():
    parser = argparse.ArgumentParser(description="RealityCAD M0 declaration and STEP gate")
    parser.add_argument("design", type=Path)
    parser.add_argument("--output", type=Path, default=Path("manifests/runs"))
    args = parser.parse_args()
    try:
        path, gate = run(args.design, args.output)
    except OSError:
        print("Manifest persistence failed. No verdict available.", file=sys.stderr)
        return 3
    print(json.dumps({"manifest": str(path), **gate}, indent=2))
    return {"PASS": 0, "FAIL": 1, "REVIEW_REQUIRED": 2, "ERROR": 3}[gate["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
