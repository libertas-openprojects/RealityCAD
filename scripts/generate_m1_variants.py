"""Generate controlled OL-000-001 faults from the supplied parametric source."""

import argparse
from dataclasses import replace
import json
from pathlib import Path

from build123d import Compound, Pos

from src.cad.kernel import save_step
from src.gate.contracts import ol_000_001 as ol
from src.provenance.run import Run

RECIPES = ol.ROOT / "variants/recipes.json"


def generate(output):
    output = Path(output)
    recipes = json.loads(RECIPES.read_text())
    p = ol.AssemblyParams()
    # Resolve only known recipe expressions. Never execute strings from JSON.
    values = {
        "0": 0,
        "rie_x - 2 * module_clearance": p.rie_x - 2 * p.module_clearance,
        "rie.bottom_flange_t": p.rie.bottom_flange_t,
        "-rie.bottom_flange_t": -p.rie.bottom_flange_t,
        "loadlock.bolt_hole_d": p.loadlock.bolt_hole_d,
        "-rail_y": -p.rail_y,
        "rie_door_top + access_h / 2": ol.planes(p)["rie_door_top"] + p.access_h / 2,
    }
    for name, recipe in recipes.items():
        path = output / f"{name}.step"
        with Run(output / "generation", RECIPES) as job:
            job.record["design_version"] = name
            job.record["assumptions"] = ["Synthetic fault generation only"]
            job.gate["skipped"]["gate"] = "Export only. Run the STEP gate separately."
            job.fingerprint(RECIPES)
            for source in sorted(ol.SOURCE.glob("*.py")):
                job.fingerprint(source)
            with job.stage("regenerate"):
                if recipe["method"] == "parametric":
                    change = {recipe["field"]: values[recipe["value"]]}
                    parts = ol.nominal(replace(p, **change))
                elif recipe["method"] == "post-regeneration rigid translation":
                    parts = ol.nominal(p)
                    delta = [values[key] for key in recipe["delta_mm"]]
                    group = recipe["group"]
                    change = {"group": group, "delta_mm": delta}
                    selected = [k for k in parts if k.startswith(group + "_")]
                    if not selected:
                        raise ValueError(f"No parts for {group}")
                    for key in selected:
                        parts[key] = Pos(*delta) * parts[key]
                else:
                    raise ValueError("Unknown fault generation method")
                job.record["inputs"]["parameters"] = change
                save_step(Compound(children=list(parts.values())), path)
                job.record["results"]["step_sha256"] = job.fingerprint(path)
            job.gate.update(verdict="PASS", failures=[])
        yield path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("build/m1"))
    for artifact in generate(parser.parse_args().output):
        print(artifact)
