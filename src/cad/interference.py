"""Conservative solid pairs and exact common volumes in bed coordinates.

Zero-volume face/edge/point seating is allowed. Report positive residuals
below the caller's upstream threshold separately. Never shrink bounds or
apply a fuzzy Boolean tolerance to avoid a finding.
"""

from itertools import combinations
from math import isfinite

import numpy as np
from build123d import Compound
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common


def bounds(shape):
    box = Bnd_Box()
    BRepBndLib.Add_s(shape.wrapped, box, False)  # includes topology tolerances
    return (*box.CornerMin().Coord(), *box.CornerMax().Coord())


def candidates(shapes):
    boxes = np.asarray([bounds(s) for s in shapes])
    left, right = np.triu_indices(len(boxes), 1)
    if not len(left):
        return []
    separated = (
        (boxes[left, 3:] < boxes[right, :3]) | (boxes[right, 3:] < boxes[left, :3])
    ).any(axis=1)
    return list(zip(left[~separated].tolist(), right[~separated].tolist()))


def common(a, b):
    op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    if not op.IsDone() or op.Shape().IsNull():
        raise RuntimeError("Boolean intersection failed")
    result = Compound(op.Shape())
    solids = result.solids()
    if not solids:
        return None
    if not result.is_valid or any(
        not isfinite(s.volume) or s.volume <= 0 for s in solids
    ):
        raise RuntimeError("Invalid intersection solid")
    box = result.bounding_box()
    return dict(
        volume_mm3=sum(s.volume for s in solids),
        min_mm=list(box.min),
        max_mm=list(box.max),
        extent_mm=list(box.size),
    )


def interference(parts, run, threshold, *, exhaustive=False):
    bodies = [
        (name, index, solid)
        for name, part in parts.items()
        for index, solid in enumerate(part.solids())
    ]
    total = len(bodies) * (len(bodies) - 1) // 2
    pairs = (
        list(combinations(range(len(bodies)), 2))
        if exhaustive
        else candidates([s for _, _, s in bodies])
    )
    run.counts.update(
        bodies=len(bodies),
        pairs=total,
        culled=total - len(pairs),
        candidates=len(pairs),
        completed=0,
    )
    residuals = run.record["results"].setdefault("residuals", [])
    for i, j in pairs:
        a, ia, sa = bodies[i]
        b, ib, sb = bodies[j]
        pair = f"{a}[{ia}] and {b}[{ib}]"
        item = dict(
            check="interference",
            parts=[a, b],
            bodies=[ia, ib],
            modules=[n.split("_")[0] for n in (a, b)],
            threshold_mm3=threshold,
        )
        try:
            overlap = common(sa, sb)
        except Exception as exc:
            run.findings.append(
                dict(
                    item,
                    error=True,
                    message=f"{pair} unresolved ({type(exc).__name__})",
                )
            )
            continue
        run.counts["completed"] += 1
        if overlap:
            target = residuals if overlap["volume_mm3"] < threshold else run.findings
            target.append(
                dict(
                    item,
                    **overlap,
                    message=f"{pair} overlap by {overlap['volume_mm3']} mm³",
                )
            )
