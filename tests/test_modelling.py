import math
import pytest
from src.cad.sketch import Parameters, solve


def test_parameters():
    p = Parameters({"dia": "2*r", "r": "sqrt(25)"})
    assert p("dia + sin(pi/2)") == 11
    for bad in [
        {"a": "b", "b": "a"},
        {"x": "open('secret')"},
        {"x": "pi.real"},
        {"x": "unknown"},
        {"x": "1e999"},
    ]:
        with pytest.raises(ValueError):
            Parameters(bad)


def test_constraint_network():
    s = dict(
        points={"a": [0, 0], "b": [4, 1], "c": [5, 6], "d": [6, 7]},
        free=["b", "c", "d"],
        constraints=[
            dict(kind="distance", points=["a", "b"], value="span"),
            dict(kind="horizontal", points=["a", "b"]),
            dict(kind="perpendicular", points=["a", "b", "b", "c"]),
            dict(kind="equal", points=["a", "b", "b", "c"]),
            dict(kind="coincident", points=["c", "d"]),
        ],
    )
    pts, dof = solve(s, Parameters({"span": 10}))
    assert dof == 0 and pts["d"] == pytest.approx((10, 10))
    s["constraints"].append(dict(kind="vertical", points=["a", "b"]))
    with pytest.raises(ValueError):
        solve(s, Parameters({"span": 10}))
