from math import isfinite


def change(history):
    """Triples of characteristic length, node count and decision quantity."""
    if len(history) < 2 or any(
        not all(map(isfinite, row)) or min(row[:2]) <= 0 for row in history
    ):
        raise ValueError("invalid refinement history")
    for a, b in zip(history, history[1:]):
        if a[0] <= b[0] or a[1] >= b[1]:
            raise ValueError("mesh did not refine")
    previous, finest = history[-2][2], history[-1][2]
    if not finest:
        raise ValueError("zero finest response")
    return abs(previous - finest) / abs(finest)


def factor(value, allowable=None):
    if not isfinite(value) or not value:
        raise ValueError("undefined factor")
    if allowable is None:
        return value
    if not 0 < allowable < float("inf"):
        raise ValueError("invalid displacement allowance")
    return allowable / abs(value)


def margin_status(value, bounds, floor, retry=False):
    if value < floor:
        return "FAIL" if retry else "RECHECK"
    if retry or bounds[0] < floor <= bounds[1]:
        return "REVIEW_REQUIRED"
    return "PASS"
