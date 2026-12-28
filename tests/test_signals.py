import pytest
from src.sim.signals import Signals


def test_order_and_units():
    spec = dict(source="synthetic", blocks={
        "last":dict(kind="scale", input="first", gain=-1),
        "first":dict(kind="scale", input="source", gain=2)}, routes={"drive":"last"})
    def build():
        return Signals(spec, {"source":"V"}, {"drive":"V"}, 1)
    assert build().evaluate(0, {"source":3})[1] == {"drive":-6}
    with pytest.raises(ValueError, match="units"):
        Signals(spec, {"source":"A"}, {"drive":"V"}, 1)
    for name in ("last", "missing"):
        spec["blocks"]["first"]["input"] = name
        with pytest.raises(ValueError):
            build()
