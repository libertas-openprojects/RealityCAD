import json

import pytest
from build123d import Box, Compound, Pos

from src.cad.kernel import save_step
from src.provenance.manifest import validate
from src.sim.motion import run


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "pair.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0) * Box(2, 2, 2)]), path)
    return path


def test_motion_stream_and_manifest(model, tmp_path):
    frames = []
    record = run(model, "solid_1", "X", 8, 8, output=tmp_path, emit=frames.append)
    saved = json.loads((tmp_path / (record["run_id"] + ".json")).read_text())
    validate(saved)
    assert saved["results"]["frames"] == frames
    assert saved["gate"]["verdict"] == "FAIL"
    assert [f["index"] for f in frames if f["hits"]] == [3, 4, 5]
    hit = frames[4]["hits"][0]
    assert hit["parts"] == ["solid_1", "solid_2"]
    assert hit["volume_mm3"] == pytest.approx(8)
    assert hit["min_mm"] == pytest.approx([3, -1, -1])
    assert frames[-1]["offset_mm"] == [8, 0, 0]


def test_swept_gap_and_separation(model, tmp_path):
    skipped = run(model, "solid_1", "X", 8, 1, output=tmp_path)
    assert skipped["gate"]["verdict"] == "FAIL"
    assert skipped["results"]["frames"][1]["hits"][0]["volume_mm3"] == pytest.approx(8)
    (window,) = skipped["results"]["box_overlap_windows"]
    assert window["start_s"] == pytest.approx(0.025)
    assert window["end_s"] == pytest.approx(0.075)
    away = run(model, "solid_1", "X", -8, 2, output=tmp_path)
    assert away["gate"]["verdict"] == "PASS"


def test_invalidated_model(model, tmp_path):
    with pytest.raises(ValueError, match="changed"):
        run(model, "solid_1", "Z", 5, 2, expected_hash="old", output=tmp_path)
    assert (
        json.loads(next(tmp_path.glob("*.json")).read_text())["gate"]["verdict"]
        == "ERROR"
    )


def test_unresolved_boolean_is_not_clear(model, tmp_path, monkeypatch):
    from src.cad import interference

    def broken(*args):
        raise RuntimeError("Kernel failed")

    monkeypatch.setattr(interference, "common", broken)
    record = run(model, "solid_1", "X", 8, 2, output=tmp_path)
    assert record["gate"]["verdict"] == "ERROR"
    assert record["counts"]["frames"] == 3
    assert record["results"]["frames"][1]["errors"][0]["error"]


def test_cancel_retains_incomplete_record(model, tmp_path):
    frames = []
    with pytest.raises(InterruptedError):
        run(
            model,
            "solid_1",
            "X",
            8,
            8,
            output=tmp_path,
            emit=frames.append,
            cancelled=lambda: bool(frames),
        )
    record = json.loads(next(tmp_path.glob("*.json")).read_text())
    validate(record)
    assert record["gate"]["verdict"] == "ERROR"
    assert record["results"]["frames"] == frames


def test_program_clock_composition_and_holds():
    import numpy as np
    from src.sim.program import Move, Program

    source = Program(
        [
            Move("a", "Z", 90, 0.3, 0.4, 2, "Rotate", (1, 0, 0)),
            Move("a", "X", 2, 0.1, 0.2, 2),
            Move("b", "Y", -4, 0.3, 0.8, 2),
        ]
    )
    samples = list(Program.decode(source.encode()).samples())
    assert [s.time_s for s in samples] == [0, 0.1, 0.2, 0.3, 0.5, 0.7, 1.1]
    assert samples[2].poses["a"][0][3] == 1
    assert samples[-2].nonlinear == {"a"}
    assert not samples[-1].nonlinear
    np.testing.assert_allclose(np.array(samples[-1].poses["a"])[:, 3], [1, 1, 0])
    assert samples[-1].poses["b"][1][3] == -4


def test_synchronized_head_on_collision(model, tmp_path):
    from src.sim.program import Move, Program

    source = Program(
        [Move("solid_1", "X", 2, 0, 2, 2), Move("solid_2", "X", -2, 0, 2, 4)]
    )
    record = run(model, program=source.encode(), output=tmp_path)
    assert record["counts"]["pairs"] == 5
    assert [hit["frame"] for hit in record["findings"]] == [3, 4]
    assert record["findings"][-1]["volume_mm3"] == pytest.approx(8)
    assert record["results"]["frames"][3]["time_s"] == 1.5


def test_rotation_about_world_pivot(model, tmp_path):
    from src.sim.program import Move, Program

    def turn(steps):
        source = Program([Move("solid_2", "Z", 360, 0, 3, steps, "Rotate", (2, 0, 0))])
        return run(model, program=source.encode(), output=tmp_path)

    assert turn(1)["gate"]["verdict"] == "FAIL"
    result = turn(2)
    assert result["gate"]["verdict"] == "FAIL"
    assert result["findings"][0]["volume_mm3"] == pytest.approx(8)
    assert result["findings"][0]["min_mm"] == pytest.approx([-1, -1, -1])


def test_reject_ambiguous_commands():
    from src.sim.program import Move, Program

    with pytest.raises(ValueError, match="Overlapping"):
        Program([Move("a", "X", 1, 0, 1, 2), Move("a", "Z", 90, 0.5, 1, 2, "Rotate")])
    with pytest.raises(ValueError, match="positive duration"):
        Program([Move("a", "Y", 1, 0, 0, 2)])


def test_reference_door_and_rail(tmp_path):
    from pathlib import Path
    from src.gui.worker import resolve_model

    program = json.loads(Path("docs/examples/door-and-rail.json").read_text())
    record = run(resolve_model("baseline"), program=program, output=tmp_path)
    validate(record)
    assert record["gate"]["verdict"] == "FAIL"
    assert record["counts"]["unresolved"] == 0
    frames = record["results"]["frames"]
    first = next(frame for frame in frames if frame["hits"])
    assert first["time_s"] == pytest.approx(2.2)
    assert first["hits"][0]["parts"] == ["track_rail", "ma_base"]
    assert frames[-1]["time_s"] == 3


def test_sweep_relative_velocity_and_grazing(model, tmp_path):
    from src.sim.program import Move, Program

    def move(y):
        program = Program(
            [
                Move("solid_2", "Y", y, 0, 1, 1),
                Move("solid_1", "X", 40, 1, 1, 1),
                Move("solid_2", "X", -40, 1, 1, 1),
            ]
        )
        return run(model, program=program.encode(), output=tmp_path)

    result = move(1)
    (window,) = result["results"]["box_overlap_windows"]
    assert window["start_s"] == pytest.approx(1.025)
    assert window["end_s"] == pytest.approx(1.075)
    assert result["gate"]["verdict"] == "FAIL"
    assert result["results"]["frames"][2]["time_s"] == 1.05
    grazing = move(2)
    assert not grazing["results"]["box_overlap_windows"] and not grazing["findings"]


def test_curved_step_translation(tmp_path):
    from build123d import Cylinder

    path = tmp_path / "cylinder.step"
    save_step(
        Compound(children=[Cylinder(0.25, 2), Pos(13, 0, 0) * Box(0.2, 1, 1)]), path
    )
    record = run(path, "solid_1", "X", 100, 1, output=tmp_path)
    validate(record)
    assert record["gate"]["verdict"] == "FAIL"
    assert record["results"]["bounds_probe_times_s"] == pytest.approx([0.013])
    assert record["results"]["frames"][1]["hits"][0]["volume_mm3"] > 0


def test_arc_crossing_and_clearance(tmp_path):
    from build123d import Cylinder
    from src.sim.program import Move, Program

    source = Program([Move("solid_1", "Z", 180, 0, 1, 1, "Rotate")])
    for z, expected in [(0, "FAIL"), (4, "PASS")]:
        path = tmp_path / f"arc{z}.step"
        save_step(
            Compound(
                children=[
                    Pos(10, 0, 0) * Cylinder(0.1, 1),
                    Pos(50**0.5, 50**0.5, z) * Box(0.1, 0.1, 1),
                ]
            ),
            path,
        )
        result = run(path, program=source.encode(), output=tmp_path)
        validate(result)
        assert result["gate"]["verdict"] == expected
        if not z:
            assert 0.25 in result["results"]["bounds_probe_times_s"]
            assert result["results"]["frames"][1]["hits"]


def test_shared_translation_separates_in_time(model, tmp_path):
    from src.sim.program import Move, Program

    program = Program(
        [Move(part, "X", 100, 0, 1, 1) for part in ("solid_1", "solid_2")]
    )
    record = run(model, program=program.encode(), output=tmp_path)
    assert record["gate"]["verdict"] == "PASS"
    assert record["counts"]["uncertain_intervals"] == 0
