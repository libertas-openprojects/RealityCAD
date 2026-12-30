"""Conservative time windows for rigid solids during one constant-rate command."""

from fractions import Fraction


def padding(box, turn):
    """Bound each point's deviation from the chord joining its endpoint positions.

    For normalized time s the second derivative has magnitude r * theta².
    Integrating the linear interpolation error gives r * theta² * s(1-s)/2
    at most. The chord and arc also lie in the same disk (diameter 2r).
    Bound r by the L1 distance from the pivot and pi by 4, using rational
    arithmetic throughout. No deviation parallel to the rotation axis.
    """
    if not turn:
        return (0, 0, 0)
    axis, pivot, degrees = turn
    radius = sum(
        max(abs(box[i] - Fraction(pivot[i])), abs(box[i + 3] - Fraction(pivot[i])))
        for i in range(3)
        if i != axis
    )
    error = radius * min(2, (degrees * 4 / 180) ** 2 / 8)
    return tuple(0 if i == axis else error for i in range(3))


def window(a, b):
    """Clip the time range using simultaneous closed bounds on all axes.

    Each argument holds start and end kernel boxes followed by an optional
    (axis, world pivot, signed degrees) turn. None means proven separation.
    """
    lo, hi = Fraction(0), Fraction(1)
    pa, pb = padding(a[0], a[2]), padding(b[0], b[2])
    for i in range(3):
        for x, y in ((a, b), (b, a)):
            # Every point coordinate lies between linearly interpolated
            # box limits expanded by that body's chord deviation.
            start = x[0][i] - y[0][i + 3] - pa[i] - pb[i]
            end = x[1][i] - y[1][i + 3] - pa[i] - pb[i]
            if start > 0 and end > 0:
                return None
            if start > 0:
                lo = max(lo, start / (start - end))
            elif end > 0:
                hi = min(hi, start / (start - end))
            if lo > hi:
                return None
    return lo, hi


def rational(box):
    return tuple(map(Fraction, box))


def locations(poses):
    from build123d import Location
    from OCP.gp import gp_Trsf

    result = {}
    for name, matrix in poses.items():
        transform = gp_Trsf()
        transform.SetValues(*(x for row in matrix for x in row))
        result[name] = Location(transform)
    return result


def witnesses(parts, program, times, cancelled):
    """Seek internal bounds crossings. This adds samples, never clearance claims."""
    from itertools import combinations
    from src.cad.interference import bounds

    solids = {
        (name, i): body
        for name, part in parts.items()
        for i, body in enumerate(part.solids())
    }
    pairs = [
        (a, b)
        for a, b in combinations(solids, 2)
        if a[0] != b[0] and (a[0] in program.tracks or b[0] in program.tracks)
    ]
    fixed = {
        key: rational(bounds(s))
        for key, s in solids.items()
        if key[0] not in program.tracks
    }

    def boxes(sample):
        transforms = locations(sample.poses)
        return fixed | {
            key: rational(bounds(s.moved(transforms[key[0]])))
            for key, s in solids.items()
            if key[0] in transforms
        }

    def search(t, u, left, right, turns, candidates, depth):
        if cancelled():
            raise InterruptedError("Motion test cancelled")
        pending = []
        for a, b in candidates:
            first, second = turns.get(a[0]), turns.get(b[0])
            region = window((left[a], right[a], first), (left[b], right[b], second))
            if region is None:
                continue
            lo, hi = region
            if first or second:
                # A padded bound may include an endpoint even though the
                # actual endpoint boxes are disjoint. Test them separately.
                if any(
                    all(
                        side[a][i] <= side[b][i + 3] and side[b][i] <= side[a][i + 3]
                        for i in range(3)
                    )
                    for side in (left, right)
                ):
                    continue
                pending.append((a, b))
            elif lo > 0 and hi < 1:
                extra.add(t + (u - t) * (lo + hi) / 2)
        if not pending or depth == 0:
            return
        mid = (t + u) / 2
        middle = boxes(next(program.samples([mid])))
        half = {
            part: (axis, pivot, angle / 2)
            for part, (axis, pivot, angle) in turns.items()
        }
        for a, b in pending:
            if all(
                middle[a][i] <= middle[b][i + 3] and middle[b][i] <= middle[a][i + 3]
                for i in range(3)
            ):
                extra.add(mid)
                break
        search(t, mid, left, middle, half, pending, depth - 1)
        search(mid, u, middle, right, half, pending, depth - 1)

    extra = set()
    stream = program.samples(times)
    previous = boxes(next(stream))
    for t, u, sample in zip(times, times[1:], stream):
        current = boxes(sample)
        search(t, u, previous, current, sample.turns, pairs, 8)
        previous = current
    return extra
