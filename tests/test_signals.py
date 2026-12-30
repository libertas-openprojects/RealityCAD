import pytest
from src.sim.signals import Signals


def test_order_and_units():
    spec = dict(
        source="synthetic",
        blocks={
            "last": dict(kind="scale", input="first", gain=-1),
            "first": dict(kind="scale", input="source", gain=2),
        },
        routes={"drive": "last"},
    )

    def build():
        return Signals(spec, {"source": "V"}, {"drive": "V"}, 1)

    assert build().evaluate(0, {"source": 3})[1] == {"drive": -6}
    with pytest.raises(ValueError, match="units"):
        Signals(spec, {"source": "A"}, {"drive": "V"}, 1)
    for name in ("last", "missing"):
        spec["blocks"]["first"]["input"] = name
        with pytest.raises(ValueError):
            build()


def test_encoder_delay_and_stuck_reading():
    blocks = dict(
        sensor=dict(
            kind="sensor",
            input="x",
            bias=0.01,
            resolution=0.1,
            delay_steps=1,
            freeze_step=2,
        ),
        control=dict(
            kind="proportional",
            input="sensor",
            unit="m",
            output_unit="N",
            setpoint=0.5,
            gain=10,
            maximum=3,
        ),
    )
    graph = Signals(
        dict(source="test", blocks=blocks, routes={"drive": "control"}),
        {"x": "m"},
        {"drive": "N"},
        3,
    )
    samples = [graph.evaluate(i, {"x": x}) for i, x in enumerate([0, 0.27, 0.5, 0.9])]
    assert [r["sensor"] for r, c in samples] == pytest.approx([0, 0, 0.3, 0.3])
    assert [c["drive"] for r, c in samples] == pytest.approx([3, 3, 2, 2])


def test_unconnected_sensor_cannot_be_scanned_as_a_working_connection():
    spec = dict(
        source="synthetic",
        blocks={"unused": dict(kind="sensor", input="x")},
        routes={"drive": "x"},
    )
    with pytest.raises(ValueError, match="no path"):
        Signals(spec, {"x": "V"}, {"drive": "V"}, 1)


def test_pid_hold_and_drop():
    link = dict(
        kind="link", input="x", period_steps=2, delay_steps=1, initial=0, drop_steps=[2]
    )
    pid = dict(
        kind="pid",
        input="wire",
        setpoint=1,
        unit="m",
        output_unit="V",
        kp=1,
        ki=2,
        kd=0.1,
        maximum=2,
        period_steps=2,
    )
    spec = dict(
        source="synthetic",
        blocks=dict(wire=link, control=pid),
        routes=dict(drive="control"),
    )
    graph = Signals(spec, {"x": "m"}, {"drive": "V"}, 6, 0.1)
    rows = [graph.evaluate(i, dict(x=i / 4))[0] for i in range(7)]
    assert [r["wire"] for r in rows] == [0, 0, 0, 0, 0, 1, 1]
    assert [r["control"] for r in rows] == pytest.approx(
        [1, 1, 1.4, 1.4, 1.8, 1.8, 0.3]
    )
    link["drop_steps"] = [1]
    with pytest.raises(ValueError):
        Signals(spec, {"x": "m"}, {"drive": "V"}, 6, 0.1)
