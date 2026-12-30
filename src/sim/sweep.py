"""Insert collision witnesses without dropping any commanded poses or kernel checks."""

from fractions import Fraction
from itertools import combinations
from .study import block


def interval(a, b, delta):
    """Intersect the strict overlap interval of each slab in relative coordinates."""
    start, stop = Fraction(0), Fraction(1)
    for i, speed in enumerate(delta):
        lower, upper = b[0][i] - a[1][i], b[1][i] - a[0][i]
        if not speed:
            if not lower < 0 < upper:
                return None
            continue
        x, y = sorted((lower / speed, upper / speed))
        start, stop = max(start, x), min(stop, y)
        if start >= stop:
            return None
    return start, stop


def samples(job, parts, program, cancelled=lambda: False):
    boxes = {}
    for name, part in parts.items():
        try:
            lo, hi = block(part)
        except ValueError:
            continue
        boxes[name] = tuple(
            tuple(Fraction(float(x)) for x in side) for side in (lo, hi)
        )
    pairs = [
        (a, b)
        for a, b in combinations(boxes, 2)
        if a in program.tracks or b in program.tracks
    ]
    extra = set()
    windows = []
    # All segment boundaries are in the requested grid. After the first turn
    # a body no longer qualifies for this translation-only calculation.
    positions = dict.fromkeys(boxes, (Fraction(0),) * 3)
    for t, u in zip(program.times, program.times[1:]):
        if cancelled():
            raise InterruptedError("Motion test cancelled")
        changes = dict.fromkeys(positions, (Fraction(0),) * 3)
        for part, track in program.tracks.items():
            for move in track:
                if move.start <= t < move.end:
                    distance = (
                        Fraction(str(move.amount)) * (u - t) / (move.end - move.start)
                    )
                    if move.kind == "Rotate":
                        positions.pop(part, None)
                        # Avoid losing whole turns to coincident endpoint poses.
                        # Extra half turns are samples only, never clearance proof.
                        if abs(distance) > 180:
                            extra.add(t + (u - t) * 180 / abs(distance))
                    elif part in positions:
                        changes[part] = tuple(
                            distance if k == move.axis else Fraction(0) for k in "XYZ"
                        )
                    break
        placed = {
            name: tuple(tuple(v + d for v, d in zip(side, pos)) for side in boxes[name])
            for name, pos in positions.items()
        }
        for a, b in pairs:
            if a not in positions or b not in positions:
                continue
            delta = [x - y for x, y in zip(changes[a], changes[b])]
            overlap = interval(placed[a], placed[b], delta)
            if overlap is None:
                continue
            left, right = overlap
            start, end = t + left * (u - t), t + right * (u - t)
            windows.append(dict(parts=[a, b], start_s=float(start), end_s=float(end)))
            # If neither endpoint has volume overlap, verify an interior pose.
            if all(
                not all(
                    placed[a][0][i] + k * delta[i] < placed[b][1][i]
                    and placed[a][1][i] + k * delta[i] > placed[b][0][i]
                    for i in range(3)
                )
                for k in (0, 1)
            ):
                extra.add((start + end) / 2)
        positions = {
            name: tuple(x + y for x, y in zip(pos, changes[name]))
            for name, pos in positions.items()
        }
    job.record["results"]["box_overlap_windows"] = windows
    job.gate["limits"].append(
        "Continuous slab intervals for translating STEP boxes before any rotation. "
        "Windows clipped to command intervals. Added interior poses receive ordinary Boolean checks. "
        "Other shapes and rotations remain sampled. No acceleration or impact response."
    )
    from .intervals import witnesses

    times = sorted(set(program.times) | extra)
    added = witnesses(parts, program, times, cancelled)
    job.record["results"]["bounds_probe_times_s"] = sorted(map(float, added))
    job.gate["limits"].append(
        "Continuous chord bounds on prescribed solid motion. For disjoint "
        "endpoint bounds, probe interior linear crossings and bisect possible turns up to eight "
        "levels. Bounds alone never prove collision. Unresolved intervals require review."
    )
    yield from program.samples(sorted(set(times) | added))
