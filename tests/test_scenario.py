import hashlib
import json
from pathlib import Path

import pytest
from build123d import Box, Compound, Pos

from src.cad.kernel import save_step
from src.gate.runner import run
from src.provenance.manifest import validate
from src.sim.program import Move, Program


@pytest.fixture
def study(tmp_path):
    path = tmp_path / "blocks.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(4, 0, 0) * Box(2, 2, 2)]), path)

    def submit(**request):
        doc = dict(
            version=1, model_sha256=hashlib.sha256(path.read_bytes()).hexdigest()
        )
        spec = tmp_path / "study.json"
        spec.write_text(json.dumps({**doc, **request}))
        manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
        record = json.loads(manifest.read_text())
        validate(record)
        return record

    return submit


MATERIAL = dict(name="test", density_kg_m3=1000, source="synthetic unit test")


def test_combined_gate(study):
    program = Program([Move("solid_1", "X", 8, 0, 1, 8)]).encode()
    report = study(program=program, materials={"solid_1": MATERIAL})
    assert report["gate"]["verdict"] == "FAIL"
    assert report["gate"]["feedback"][0]["check"] == "motion"
    assert report["scenario"]["studies"]["materials"]["solid_1"][
        "mass_kg"
    ] == pytest.approx(8e-6)
    assert report["counts"]["completed"] == 0
    assert len(report["results"]["frames"]) == 9
    program["moves"][0]["steps"] = 1
    assert study(program=program)["gate"]["verdict"] == "FAIL"
    program["moves"][0]["amount"] = -2
    assert study(program=program)["gate"]["verdict"] == "PASS"


def test_policy_before_geometry(study):
    record = study(materials={"solid_1": dict(MATERIAL, name="HF")})
    assert record["gate"]["verdict"] == "FAIL"
    assert record["gate"]["checks_run"] == ["check_zero"]
    assert study(bogus={})["gate"]["verdict"] == "ERROR"
    assert study(model_sha256="wrong", materials={})["gate"]["verdict"] == "ERROR"


requires_ccx = pytest.mark.skipif(
    not Path("m2-assets/ccx/bin/CalculiX").exists(), reason="Optional CalculiX runtime"
)


@requires_ccx
def test_part_fem(study):
    mat = dict(
        MATERIAL,
        E_MPa=1000,
        nu=0,
        allowable_MPa=0.5,
        conductivity_W_mK=1,
        expansion_per_K=0,
    )
    report = study(
        materials={"solid_1": mat},
        part=dict(
            part="solid_1",
            mesh_mm=0.8,
            fixed="X-",
            loaded="X+",
            pressure_MPa=1,
            temperatures_C=[10, 30],
        ),
    )
    assert report["gate"]["verdict"] == "FAIL", report["gate"]["failures"]
    out = report["scenario"]["studies"]["part"]
    assert out["peak_surface_C"] == pytest.approx(30)
    assert out["max_displacement_mm"] == pytest.approx(0.002)
    assert out["peak_von_mises_MPa"] == pytest.approx(1)
    for pt, temp in zip(out["xyz_mm"], out["temperature_C"], strict=True):
        assert temp == pytest.approx(20 + 10 * pt[0], abs=1e-4)


def test_motor_and_fault(study):
    pytest.importorskip("mujoco")
    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional native runtime")
    scenario = dict(
        materials={"solid_1": MATERIAL},
        circuit=dict(voltage_V=4, resistors=[[1, 2, 1], [2, 0, 3]], limit_A=0.8),
        mechanism=dict(
            steps=12,
            dt_s=0.0001,
            gravity_m_s2=[0, 0, 0],
            power_loss_step=4,
            joints=[dict(part="solid_1", kind="slide", axis="X", per_amp=0.001)],
            friction=0.3,
        ),
    )
    r = study(**scenario)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    studies = r["scenario"]["studies"]
    assert studies["circuit"]["current_A"] == pytest.approx(1)
    trace = studies["mechanism"]["history"]
    assert trace[3]["drive"] == [0.001] and trace[4]["drive"] == [0.0]
    assert trace[5]["velocity"][0] > 0
    assert trace[-1]["velocity"] == trace[5]["velocity"]


def test_dynamic_contact(study):
    pytest.importorskip("mujoco")
    r = study(
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            steps=50,
            dt_s=0.0005,
            gravity_m_s2=[0, 0, 0],
            friction=0.4,
            joints=[dict(part="solid_1", kind="slide", axis="X", effort=0.0002)],
        ),
    )
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    history = r["scenario"]["studies"]["mechanism"]["history"]
    assert any(c["normal_N"] > 0 for row in history for c in row["contacts"])
    assert any(f["hits"] for f in r["results"]["frames"])


def test_magnetic_drive(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    r = study(
        materials={"solid_1": MATERIAL},
        magnetic=dict(
            center_mm=[0, 0, -4],
            diameter_mm=10,
            current_A=3,
            probes_mm=[[0, 0, -4]],
            target=dict(
                part="solid_1", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8
            ),
        ),
        mechanism=dict(
            steps=5,
            dt_s=0.0001,
            gravity_m_s2=[0, 0, 0],
            power_loss_step=3,
            joints=[dict(part="solid_1", kind="slide", axis="Z")],
            friction=0.4,
        ),
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    assert out["magnetic"]["B_T"][0][2] > 0
    trace = out["mechanism"]["history"]
    assert trace[0]["magnetic_N_Nm"][2] < 0 and trace[2]["q"][0] < 0
    assert trace[3]["magnetic_N_Nm"] == [0] * 6


def test_primary_photons(study):
    pytest.importorskip("xraylib")
    r = study(
        materials={"solid_1": MATERIAL},
        transmission=dict(part="solid_1", axis="X", compound="H2O", energy_keV=50),
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    assert 0 < r["scenario"]["studies"]["transmission"]["primary_fraction"] < 1


def test_cavity(study):
    if not Path(".venv/physics/usr/bin/icoFoam").exists():
        pytest.skip("Optional native runtime")
    r = study(
        flow=dict(
            part="solid_1",
            cells=[4, 4, 4],
            dt_s=0.001,
            steps=4,
            viscosity_m2_s=1e-6,
            lid_m_s=0.001,
        )
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["flow"]
    assert [sample["time_s"] for sample in out["history"]] == [
        0.001,
        0.002,
        0.003,
        0.004,
    ]
    assert out["history"][0]["velocity_m_s"] != out["velocity_m_s"]
    assert out["time_s"] == 0.004
    assert len(out["velocity_m_s"]) == 64
    assert 0 < out["max_speed_m_s"] < 0.001


def test_recipe(study):
    sample = dict(
        conditions={"setting": 2}, value=5, uncertainty=0.1, source="synthetic run"
    )
    spec = dict(
        id="test",
        conditions={"setting": 1},
        metric="length",
        unit="mm",
        bounds=[2, 4],
        samples=[sample],
        substances=[],
        processes=[],
    )
    report = study(recipe=spec)
    assert report["gate"]["verdict"] == "REVIEW_REQUIRED"
    assert "recipe comparison" in report["gate"]["skipped"]
    spec["conditions"] = sample["conditions"]
    assert study(recipe=spec)["gate"]["verdict"] == "FAIL"
    spec["substances"] = ["HF"]
    assert study(recipe=spec)["gate"]["checks_run"] == ["check_zero"]
    assert (
        study(moves=[], materials={"solid_1": MATERIAL})["gate"]["verdict"] == "ERROR"
    )


def test_growth(study):
    pytest.importorskip("py_fatigue")
    spec = dict(
        part="solid_1",
        width_axis="Y",
        half_crack_mm=0.1,
        C=1e-10,
        m=3,
        critical_MPa_sqrt_mm=1000,
        loads=[[0, 10, 100]],
        source="synthetic test",
    )
    for critical in (1000, 1):
        spec["critical_MPa_sqrt_mm"] = critical
        r = study(fracture=spec)
        out = r["scenario"]["studies"]["fracture"]
        if critical == 1:
            assert r["gate"]["verdict"] == "FAIL" and out["termination"] == "toughness"
        else:
            assert r["gate"]["verdict"] == "REVIEW_REQUIRED"
            assert out["history"][-1]["sizes"][0] > 0.1


def test_transport(study):
    from scripts.stage_transport import ROOT
    from importlib.util import find_spec

    if (
        not find_spec("geant4_pybind")
        or not (ROOT / "G4EMLOW9.0/.archive-pin").exists()
    ):
        pytest.skip("Optional transport runtime")
    spec = dict(
        part="solid_1",
        axis="X",
        nist="G4_Al",
        energy_keV=20,
        events=32,
        seed=123,
        cut_mm=0.01,
    )
    report = study(transport=spec)
    assert report["gate"]["verdict"] == "REVIEW_REQUIRED", report["gate"]["failures"]
    out = report["scenario"]["studies"]["transport"]
    assert 0 < out["mean_keV"] <= 20
    assert out == study(transport=spec)["scenario"]["studies"]["transport"]
    spec["spectrum"] = dict(source="synthetic", lines=[[10, 1], [20, 2]])
    assert study(transport=spec)["gate"]["verdict"] == "ERROR"
    del spec["energy_keV"]
    mixed = study(transport=spec)["scenario"]["studies"]["transport"]
    assert set(mixed["incident_keV"]) == {10, 20}
    assert mixed == study(transport=spec)["scenario"]["studies"]["transport"]
    for incident, deposited in zip(
        mixed["incident_keV"], mixed["deposits_keV"], strict=True
    ):
        assert 0 <= deposited <= incident + 1e-8
    spec["spectrum"]["lines"][0][1] = -1
    assert study(transport=spec)["gate"]["verdict"] == "ERROR"


def test_overcurrent_trip_prevents_travel(study):
    pytest.importorskip("mujoco")
    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional native runtime")
    inputs = dict(
        materials={"solid_1": MATERIAL},
        circuit=dict(voltage_V=4, resistors=[[1, 0, 4]], limit_A=2),
        mechanism=dict(
            steps=10,
            dt_s=0.0001,
            gravity_m_s2=[0, 0, 0],
            friction=0.3,
            joints=[dict(part="solid_1", kind="slide", axis="X", per_amp=0.001)],
            targets=[dict(part="solid_1", step=10, bounds=[0.00005, 0.0001])],
            trip_on_overcurrent=True,
        ),
    )
    ok = study(**inputs)
    assert ok["scenario"]["studies"]["mechanism"]["targets"][0]["reached"]
    inputs["circuit"]["limit_A"] = 0.5
    failed = study(**inputs)
    assert failed["gate"]["verdict"] == "FAIL"
    assert any("after overcurrent trip" in m for m in failed["gate"]["failures"])
    assert failed["scenario"]["studies"]["mechanism"]["targets"][0]["position"] == 0


def test_static_only(study):
    assert study(static=True)["gate"]["verdict"] == "PASS"
    assert study(static=False)["gate"]["verdict"] == "ERROR"


def test_slide_example(tmp_path):
    pytest.importorskip("mujoco")
    if not Path(".venv/physics/usr/bin/ngspice").exists():
        pytest.skip("Optional native runtime")
    path = Path("docs/examples/slide.step")
    spec = path.with_suffix(".json")
    for tripped in (True, False):
        if not tripped:
            request = json.loads(spec.read_text())
            request["circuit"]["limit_A"] = 2
            spec = tmp_path / "changed.json"
            spec.write_text(json.dumps(request))
        manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
        record = json.loads(manifest.read_text())
        validate(record)
        assert gate["verdict"] == ("FAIL" if tripped else "REVIEW_REQUIRED")
        assert (
            record["scenario"]["studies"]["mechanism"]["targets"][0]["reached"]
            != tripped
        )


@requires_ccx
def test_part_dispatch(study, monkeypatch):
    from src.gui import bookworm

    if bookworm.needs_worker():
        pytest.skip("This test runs the guest directly on Bookworm")
    monkeypatch.setattr(bookworm, "needs_worker", lambda: True)

    def invoke(uid, *, part_output):
        with monkeypatch.context() as guest:
            guest.setattr(bookworm, "needs_worker", lambda: False)
            guest.setattr("src.gui.worker.RUNS", part_output.parent)
            bookworm.guest("part-" + uid)

    monkeypatch.setattr(bookworm, "invoke", invoke)
    mat = dict(MATERIAL, E_MPa=1000, nu=0, allowable_MPa=0.5)
    record = study(
        materials={"solid_1": mat},
        part=dict(part="solid_1", mesh_mm=0.8, fixed="X-", loaded="X+", pressure_MPa=1),
    )
    assert record["gate"]["verdict"] == "FAIL", record["gate"]["failures"]
    assert record["scenario"]["part_worker"]["sha256"]
    assert record["scenario"]["studies"]["part"]["peak_von_mises_MPa"] == pytest.approx(
        1
    )


def test_incomplete_checkpoints_and_independent_findings(study, monkeypatch):
    from src.gate.scenario import ADAPTERS

    def broken(job, request):
        checkpoint = json.loads(job.path.read_text())
        validate(checkpoint)
        assert checkpoint["gate"]["verdict"] == "ERROR"
        assert "scenario completion" in checkpoint["gate"]["skipped"]
        raise ValueError("unavailable solver")

    monkeypatch.setitem(ADAPTERS, "circuit", broken)
    report = study(
        circuit={},
        recipe=dict(
            id="demo",
            conditions={"index": 1},
            metric="test",
            unit="mm",
            bounds=[0, 1],
            processes=[],
            substances=[],
            samples=[
                dict(
                    conditions={"index": 1}, value=2, uncertainty=0, source="synthetic"
                )
            ],
        ),
    )
    assert report["gate"]["verdict"] == "FAIL"
    assert "unavailable solver" in report["gate"]["skipped"]["circuit remainder"]
    assert report["scenario"]["studies"]["recipe"]["matched"][0]["outside"]


def test_conditional_failure_paths(study):
    links = [
        dict(
            id="feed",
            source="solid_1",
            target="solid_2",
            domain="mechanical",
            effect="travel obstructed",
        )
    ]
    graph = dict(links=links, top_events={"solid_2": "missed transfer"})
    clear = study(dependencies=graph)
    assert clear["scenario"]["studies"]["dependencies"]["triggered"] == []
    program = Program([Move("solid_1", "X", 4, 0, 1, 4)]).encode()
    report = study(program=program, dependencies=graph)
    (path,) = report["scenario"]["studies"]["dependencies"]["triggered"]
    assert path["event"] == "missed transfer"
    assert all(
        report["findings"][i]["check"] == "motion" for i in path["finding_indices"]
    )
    assert report["gate"]["verdict"] == "FAIL"
    links[0]["target"] = "missing"
    assert study(dependencies=graph)["gate"]["verdict"] == "ERROR"


def test_hinge_carries_child(study):
    pytest.importorskip("mujoco")
    r = study(
        materials={"solid_1": MATERIAL, "solid_2": MATERIAL},
        mechanism=dict(
            steps=5,
            dt_s=0.0001,
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[
                dict(
                    part="solid_1",
                    kind="hinge",
                    pivot_mm=[0, 0, 0],
                    axis="Z",
                    effort=0.000001,
                ),
                dict(part="solid_2", kind="fixed", parent="solid_1"),
            ],
        ),
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    poses = r["results"]["frames"][-1]["poses"]
    assert poses["solid_1"][1][0] > 0
    for a, b in zip(poses["solid_1"], poses["solid_2"], strict=True):
        assert a == pytest.approx(b, abs=1e-12)


def test_scenario_policy(study):
    for request in [
        dict(circuit=dict(voltage_V=v, resistors=[[1, 0, 1]])) for v in (30, -30)
    ] + [
        dict(circuit=dict(voltage_V=30, supply_class="HV", resistors=[[1, 0, 1]])),
        dict(part=dict(temperatures_C=[20, 50])),
    ]:
        report = study(**request)
        assert report["gate"]["verdict"] == "FAIL"
        assert report["gate"]["checks_run"] == ["check_zero"]
    assert (
        study(materials={"solid_1": MATERIAL})["gate"]["verdict"] == "REVIEW_REQUIRED"
    )


def interface_spec():
    edge = ["solid_2", "solid_1", "electrical"]
    return dict(
        source="synthetic wiring",
        physical={"feed": edge},
        agent={"feed": edge},
        simulation={"feed": edge},
    )


def test_generic_inventory(study):
    spec = interface_spec()
    r = study(interfaces=spec)
    assert r["scenario"]["studies"]["interfaces"]["matched"] == spec["physical"]
    spec["simulation"] = {}
    spec["agent"]["phantom"] = ["solid_1", "solid_2", "thermal"]
    r = study(interfaces=spec)
    assert r["gate"]["verdict"] == "FAIL"
    assert {f.get("interface") for f in r["findings"] if "interface" in f} == {
        "feed",
        "phantom",
    }


def test_missing_path(study):
    graph = dict(
        links=[
            dict(
                id="feed",
                source="solid_2",
                target="solid_1",
                domain="electrical",
                effect="power loss",
            )
        ],
        top_events={"solid_1": "stop", "solid_2": "reverse"},
    )
    report = study(interfaces=interface_spec(), dependencies=graph)
    assert report["gate"]["verdict"] == "FAIL"
    assert any(
        "No directed path reaches solid_2" in f for f in report["gate"]["failures"]
    )


def test_generic_systems_sidecar(tmp_path):
    path = tmp_path / "seated.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(2, 0, 0) * Box(2, 2, 2)]), path)
    spec = interface_spec()
    spec["model_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = tmp_path / "systems.json"
    for declared in (False, True):
        if declared:
            for layer in ("agent", "simulation"):
                spec[layer]["contact/solid_1/solid_2"] = [
                    "solid_1",
                    "solid_2",
                    "mechanical",
                ]
        sidecar.write_text(json.dumps(spec))
        manifest, gate = run(path, tmp_path, contract="generic", systems=sidecar)
        record = json.loads(manifest.read_text())
        validate(record)
        assert record["interfaces"]["observed"] == ["contact/solid_1/solid_2"]
        assert gate["verdict"] == ("REVIEW_REQUIRED" if declared else "FAIL")


def motor_inputs():
    return dict(
        interfaces=interface_spec(),
        materials={"solid_1": MATERIAL},
        circuit=dict(voltage_V=4, resistors=[[1, 0, 4]]),
        mechanism=dict(
            dt_s=0.0001,
            steps=6,
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="Y", per_amp=0.2)],
            motor_interface="feed",
        ),
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_velocity_feedback(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["mechanism"]["power_loss_step"] = 4
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    history = r["scenario"]["studies"]["mechanism"]["history"]
    assert len(history) == 7
    for sample in history[:4]:
        electrical = sample["electrical"]
        emf = 0.2 * sample["velocity"][0]
        assert electrical["back_emf_V"] == pytest.approx(emf)
        assert electrical["current_A"] == pytest.approx((4 - emf) / 4)
        assert sample["drive"][0] == pytest.approx(0.2 * electrical["current_A"])
    assert history[0]["drive"][0] > history[3]["drive"][0] > 0
    assert all(
        not row["electrical"]["powered"] and row["drive"] == [0] for row in history[4:]
    )
    spec["interfaces"]["simulation"] = {}
    bad = study(**spec)
    assert bad["gate"]["verdict"] == "FAIL"
    assert "mechanism" not in bad["scenario"]["studies"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_velocity_overload(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["circuit"]["limit_A"] = 1.01
    spec["mechanism"].update(gravity_m_s2=[0, -30000, 0], trip_on_overcurrent=True)
    report = study(**spec)
    assert report["gate"]["verdict"] == "FAIL", report["gate"]["failures"]
    study_out = report["scenario"]["studies"]["mechanism"]
    assert study_out["events"][0]["step"] == 1
    assert study_out["history"][1]["electrical"]["pre_trip_A"] > 1.01
    assert all(row["drive"] == [0] for row in study_out["history"][1:])


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_motor_refinement(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["mechanism"].update(
        refine=True,
        power_loss_step=4,
        targets=[dict(part="solid_1", step=5, bounds=[0, 0.1])],
    )
    report = study(**spec)
    assert report["gate"]["verdict"] == "REVIEW_REQUIRED", report["gate"]["failures"]
    evidence = report["scenario"]["refinement"]
    child = json.loads(Path(evidence["manifest"]).read_text())
    validate(child)
    assert child["scenario"]["request"]["mechanism"]["targets"][0]["step"] == 10
    assert len(evidence["samples"]) == 7
    assert all(c["power_agrees"] for c in evidence["samples"])
    assert evidence["samples"][2]["position"][0] < evidence["samples"][2]["position"][1]
    assert evidence["samples"][4]["current_A"] == [0, 0]


def test_mass_interval(study):
    inputs = dict(
        volume_mm3=[7, 9], density_kg_m3=[900, 1100], source="synthetic test interval"
    )
    material = dict(MATERIAL, mass_inputs=inputs)
    result = study(materials={"solid_1": material, "solid_2": MATERIAL})
    assert result["gate"]["verdict"] == "REVIEW_REQUIRED"
    uncertainty = result["results"]["uncertainty"]["materials"]
    assert uncertainty["missing"] == ["solid_2"]
    interval = uncertainty["intervals"]["solid_1"]
    assert interval["lower"] == pytest.approx(6.3e-6)
    assert interval["upper"] == pytest.approx(9.9e-6)
    inputs["volume_mm3"] = [5, 6]
    assert study(materials={"solid_1": material})["gate"]["verdict"] == "ERROR"


def test_conflicting_declarations(tmp_path):
    path = Path("docs/examples/slide.step")
    declarations = tmp_path / "declarations.json"
    declarations.write_text(
        json.dumps(
            dict(
                design_version="synthetic",
                planar=True,
                metal_method="none",
                processes=[],
                substances=[],
                selv_V_dc=5,
            )
        )
    )
    manifest, gate = run(
        path,
        tmp_path,
        contract="generic",
        declarations=declarations,
        scenario=Path("docs/examples/feedback.json"),
    )
    validate(json.loads(manifest.read_text()))
    assert gate["verdict"] == "FAIL"
    assert gate["checks_run"] == ["check_zero"]
    assert any("disagrees" in f for f in gate["failures"])


@requires_ccx
def test_surface_result_and_inaccessible_exclusion(study, monkeypatch):
    from src.sim import part

    original = part.nodal

    def synthetic_hot_surface(*args):
        data = original(*args)
        data[:] = 55
        return data

    monkeypatch.setattr(part, "nodal", synthetic_hot_surface)
    mat = dict(MATERIAL, conductivity_W_mK=1)
    request = dict(
        part="solid_1", mesh_mm=0.8, fixed="X-", loaded="X+", temperatures_C=[10, 30]
    )
    for exposed in (True, False):
        result = study(
            materials={"solid_1": mat}, part=dict(request, touchable=exposed)
        )
        assert result["gate"]["verdict"] == ("FAIL" if exposed else "REVIEW_REQUIRED")
        assert ("touch temperature" in result["gate"]["skipped"]) != exposed


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_only_finer_grid_misses_target(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["mechanism"].update(
        refine=True, targets=[dict(part="solid_1", step=1, bounds=[0.00024, 0.00026])]
    )
    report = study(**spec)
    assert report["scenario"]["studies"]["mechanism"]["targets"][0]["reached"]
    assert report["scenario"]["refinement"]["verdict"] == "FAIL"
    assert report["gate"]["verdict"] == "FAIL"
    assert any("Half-step run" in f for f in report["gate"]["failures"])


def test_clock_and_transmission(study):
    pytest.importorskip("mujoco")
    spec = dict(
        materials={"solid_1": MATERIAL, "solid_2": MATERIAL},
        clock=dict(steps=20, dt_s=0.0001),
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            power_loss_step=15,
            joints=[
                dict(
                    part="solid_1",
                    kind="slide",
                    axis="Y",
                    servo=dict(setpoint=0.001, kp=1, kv=0.001, max_effort=0.001),
                ),
                dict(part="solid_2", kind="slide", axis="Y", stiffness=1),
            ],
            transmissions=[dict(input="solid_1", output="solid_2", ratio=-2)],
        ),
    )
    report = study(**spec)
    assert report["gate"]["verdict"] == "REVIEW_REQUIRED", report["gate"]["failures"]
    out = report["scenario"]
    assert len(out["timeline"]) == 21
    trace = out["studies"]["mechanism"]["history"]
    assert trace[14]["q"][1] < 0 < trace[14]["q"][0]
    assert trace[15]["drive"] == [0, 0]
    spec["mechanism"]["steps"] = 1
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def test_round_primitives(tmp_path):
    pytest.importorskip("mujoco")
    from build123d import Cylinder, Sphere

    path = tmp_path / "round.step"
    save_step(Compound(children=[Cylinder(1, 2), Pos(4, 0, 0) * Sphere(1)]), path)
    spec = tmp_path / "round.json"
    spec.write_text(
        json.dumps(
            dict(
                version=1,
                model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                materials={"solid_1": MATERIAL},
                mechanism=dict(
                    steps=3,
                    dt_s=0.001,
                    gravity_m_s2=[0, 0, 0],
                    friction=0.2,
                    joints=[dict(part="solid_1", kind="free")],
                ),
            )
        )
    )
    manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
    record = json.loads(manifest.read_text())
    validate(record)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    xml = record["scenario"]["studies"]["mechanism"]["model_xml"]
    assert "cylinder" in xml and "sphere" in xml


@requires_ccx
def test_modes_and_plasticity(study):
    mat = dict(MATERIAL, E_MPa=1000, nu=0.25)
    r = study(
        materials={"solid_1": mat},
        part=dict(
            part="solid_1",
            mesh_mm=0.8,
            fixed="X-",
            loaded="X+",
            modes=3,
            avoid_Hz=[[0, 1e7]],
            pressure_MPa=1,
            nonlinear=True,
            plastic=[[5, 0], [10, 0.1]],
        ),
    )
    assert "part" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["part"]
    assert len(out["modes"]) == 3 and out["modes"][0]["frequency_Hz"] > 0
    assert out["max_displacement_mm"] > 0 and r["gate"]["verdict"] == "FAIL"


@requires_ccx
def test_perfect_bond(tmp_path):
    path = tmp_path / "bond.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(2, 0, 0) * Box(2, 2, 2)]), path)
    spec = tmp_path / "bond.json"
    mat = dict(MATERIAL, E_MPa=1000, nu=0)
    spec.write_text(
        json.dumps(
            dict(
                version=1,
                model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                materials={"solid_1": mat, "solid_2": mat},
                part=dict(
                    part="solid_1",
                    bonded=["solid_2"],
                    fixed="X-",
                    loaded="X+",
                    mesh_mm=1,
                    pressure_MPa=1,
                ),
            )
        )
    )
    manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
    record = json.loads(manifest.read_text())
    validate(record)
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    assert record["scenario"]["studies"]["part"][
        "max_displacement_mm"
    ] == pytest.approx(0.004)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_timed_networks(study):
    import numpy as np

    r = study(
        clock=dict(dt_s=0.001, steps=10),
        transient=dict(
            voltage_V=4,
            resistors=[[1, 2, 1000]],
            capacitors=[[2, 0, 0.000001]],
            waveform=[[0, 0], [0.001, 4]],
        ),
        heat=dict(
            source="synthetic",
            ambient_C=20,
            links=[["solid_1", "solid_2", 1]],
            nodes={
                "solid_1": dict(
                    initial_C=20,
                    capacity_J_K=0.01,
                    loss_W_K=0.1,
                    watts=100,
                    radiation_W_K4=1e-10,
                ),
                "solid_2": dict(initial_C=20, capacity_J_K=0.01, loss_W_K=0.1),
            },
        ),
        vacuum=dict(
            source="synthetic",
            links=[],
            nodes={"solid_1": dict(initial_Pa=100, pump_m3_s=8e-7, max_final_Pa=30)},
        ),
    )
    out = r["scenario"]["studies"]
    assert len(out) == 3, r["gate"]["failures"]
    assert 0 < out["transient"]["history"][1]["node_2_V"] < 4
    assert out["heat"]["history"][-1]["solid_2"] > 20
    assert out["vacuum"]["history"][-1]["solid_1"] == pytest.approx(
        100 * np.exp(-1), rel=0.01
    )
    assert {"touch temperature", "vacuum"} <= {f["check"] for f in r["findings"]}


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_induction_and_switch(study):
    r = study(
        transient=dict(
            dt_s=0.0001,
            steps=20,
            voltage_V=4,
            waveform=[[0, 0], [0.001, 4]],
            resistors=[[1, 2, 10], [3, 0, 10], [4, 0, 10]],
            inductors=[[2, 0, 0.001], [3, 0, 0.001]],
            switches=[[1, 4, 1, 0, 2, 0.1, 1e6]],
            mutual=[[0, 1, 0.5]],
        )
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["transient"]["history"]
    assert out[-1]["node_4_V"] > 3 and any(abs(row["L1_A"]) > 0 for row in out)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_motor_heat(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["heat"] = dict(
        ambient_C=20,
        source="synthetic",
        links=[],
        steps=6,
        dt_s=0.0001,
        nodes={
            "solid_1": dict(initial_C=20, capacity_J_K=0.001, loss_W_K=0.1, motor=True)
        },
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    assert r["scenario"]["studies"]["heat"]["history"][-1]["solid_1"] > 20
    assert len(r["scenario"]["timeline"][-1]["samples"]) == 2


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/icoFoam").exists(), reason="Optional OpenFOAM"
)
def test_pressure_channel(study):
    r = study(
        flow=dict(
            part="solid_1",
            cells=[6, 4, 4],
            dt_s=0.0001,
            steps=4,
            viscosity_m2_s=1e-6,
            pressure_drop_Pa=1,
            density_kg_m3=1000,
        )
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["flow"]
    assert sum(v[0] for v in out["velocity_m_s"]) > 0
    assert out["pressure_m2_s2"][0] > out["pressure_m2_s2"][-1]


def test_multi_transport(study):
    from scripts.stage_transport import ROOT
    from importlib.util import find_spec

    if (
        not find_spec("geant4_pybind")
        or not (ROOT / "G4EMLOW9.0/.archive-pin").exists()
    ):
        pytest.skip("Optional transport runtime")
    r = study(
        transport=dict(
            part="solid_1",
            axis="X",
            nist="G4_Al",
            additional={"solid_2": "G4_Cu"},
            energy_keV=100,
            events=80,
            seed=123,
            cut_mm=0.01,
        )
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["transport"]
    a, b = out["by_part_keV"].values()
    assert sum(a) > 0 and sum(b) > 0 and out["escaped"]
    assert out["deposits_keV"] == pytest.approx([x + y for x, y in zip(a, b)])


@requires_ccx
def test_electric_field(study):
    r = study(
        materials={"solid_1": MATERIAL},
        part=dict(part="solid_1", mesh_mm=1, fixed="X-", loaded="X+", potential_V=4),
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["part"]
    for field in out["field_V_mm"]:
        assert field == pytest.approx([-2, 0, 0], abs=1e-8)


def test_progressive_damage(study):
    pytest.importorskip("py_fatigue")
    r = study(
        fatigue=dict(
            part="solid_1",
            slope=3,
            intercept=6,
            damage_limit=1,
            source="synthetic",
            blocks=[[10, 500], [10, 600], [10, 100]],
        )
    )
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert r["scenario"]["studies"]["fatigue"]["cumulative_damage"] == pytest.approx(
        [0.5, 1.1, 1.2]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_pump_campaign(study):
    r = study(
        clock=dict(dt_s=0.001, steps=10),
        vacuum=dict(
            source="synthetic",
            links=[],
            nodes={
                "solid_1": dict(
                    initial_Pa=100, pump_m3_s=8e-7, pump_off_step=10, max_final_Pa=60
                )
            },
        ),
        campaign=dict(
            source="synthetic sweep",
            axes=[
                dict(
                    path=["vacuum", "nodes", "solid_1", "pump_off_step"], values=[0, 10]
                ),
                dict(
                    path=["vacuum", "nodes", "solid_1", "initial_Pa"], values=[100, 110]
                ),
            ],
            observe=["vacuum", "history", 10, "solid_1"],
            measurement=dict(value=100, uncertainty=1, source="synthetic"),
        ),
    )
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]["campaign"]
    assert out["complete"] and len(out["cases"]) == 4 and out["closest_case"] == 0
    assert out["effects"][0]["largest_observed_change"] > 50
    for case in out["cases"]:
        validate(json.loads(Path(case["manifest"]).read_text()))
    assert out["cases"][-1]["verdict"] == "REVIEW_REQUIRED"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_winding_feedback(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["mechanism"]["winding"] = dict(
        initial_C=20,
        ambient_C=20,
        capacity_J_K=0.0001,
        loss_W_K=0.01,
        alpha_per_K=0.01,
        trip_C=26,
        source="synthetic test",
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]["mechanism"]
    trace = [s["electrical"] for s in out["history"]]
    assert trace[1]["resistance_ohm"] > 4 and trace[1]["winding_C"] > 20
    assert out["events"][0]["cause"] == "winding temperature trip"
    assert trace[-1]["loss_W"] == 0 and trace[-1]["winding_C"] < max(
        x["winding_C"] for x in trace
    )


@requires_ccx
@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_timed_load_transfer(study):
    mat = dict(MATERIAL, E_MPa=1000, nu=0, conductivity_W_mK=1, expansion_per_K=0)
    r = study(
        clock=dict(dt_s=0.001, steps=4),
        materials={"solid_1": mat},
        vacuum=dict(
            source="synthetic",
            links=[],
            nodes={"solid_2": dict(initial_Pa=100, pump_m3_s=8e-7)},
        ),
        heat=dict(
            source="synthetic",
            ambient_C=20,
            links=[],
            nodes={
                k: dict(initial_C=20, capacity_J_K=0.1, loss_W_K=0.1, watts=p)
                for k, p in [("solid_1", 0), ("solid_2", 1)]
            },
        ),
        part=dict(
            part="solid_1",
            mesh_mm=1,
            fixed="X-",
            loaded="X+",
            loads_at_step=dict(
                step=4,
                vacuum_node="solid_2",
                outside_Pa=1e6,
                temperature_nodes=["solid_1", "solid_2"],
            ),
        ),
    )
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    assert max(out["part"]["temperature_C"]) > 20
    assert out["part"]["peak_von_mises_MPa"] == pytest.approx(
        1 - out["vacuum"]["history"][-1]["solid_2"] * 1e-6, rel=1e-5
    )


def test_convex_only(tmp_path):
    pytest.importorskip("mujoco")
    from build123d import Rot

    for name, body in [
        ("convex", Rot(0, 0, 30) * Box(2, 2, 2)),
        ("concave", Box(2, 2, 2) - Pos(1, 1, 0) * Box(2, 2, 3)),
    ]:
        path = tmp_path / (name + ".step")
        save_step(Compound(children=[body, Pos(5, 0, 0) * Box(1, 1, 1)]), path)
        spec = path.with_suffix(".json")
        spec.write_text(
            json.dumps(
                dict(
                    version=1,
                    model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    materials={"solid_1": MATERIAL},
                    mechanism=dict(
                        steps=2,
                        dt_s=0.001,
                        gravity_m_s2=[0, 0, 0],
                        friction=0.2,
                        joints=[dict(part="solid_1", kind="free")],
                    ),
                )
            )
        )
        manifest, gate = run(path, tmp_path, contract="generic", scenario=spec)
        record = json.loads(manifest.read_text())
        validate(record)
        if name == "convex":
            assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
            assert "<mesh " in record["scenario"]["studies"]["mechanism"]["model_xml"]
        else:
            assert gate["verdict"] == "ERROR" and "non-supporting" in str(
                gate["failures"]
            )


@requires_ccx
def test_transient_field(study):
    inputs = dict(
        clock=dict(dt_s=0.01, steps=4),
        materials={"solid_1": dict(MATERIAL, conductivity_W_mK=1)},
        part=dict(
            part="solid_1",
            mesh_mm=1,
            fixed="X-",
            loaded="X+",
            transient_heat=dict(initial_C=20, specific_heat_J_kgK=1000, watts=0.8),
        ),
    )
    r = study(**inputs)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    history = r["scenario"]["studies"]["part"]["history"]
    assert [row["peak_C"] for row in history] == pytest.approx([20, 21, 22, 23, 24])
    inputs["part"]["transient_heat"].update(ambient_C=10, film_W_m2K=100)
    cooled = study(**inputs)
    assert cooled["scenario"]["studies"]["part"]["history"][-1]["peak_C"] < 24


@requires_ccx
def test_face_heating(study):
    # Synthetic 2 mm cube. 4 mm² × 200 kW/m² = 0.8 W, plus 0.2 W bulk.
    heat = dict(
        initial_C=20, specific_heat_J_kgK=1000, watts=0.2, flux_W_m2={"X+": 200000}
    )
    inputs = dict(
        clock=dict(dt_s=0.025, steps=16),
        materials={"solid_1": dict(MATERIAL, conductivity_W_mK=10)},
        part=dict(
            part="solid_1", mesh_mm=0.5, fixed="X-", loaded="X+", transient_heat=heat
        ),
    )
    r = study(**inputs)
    assert r["gate"]["verdict"] == "FAIL" and "exterior node" in str(
        r["gate"]["failures"]
    )
    out = r["scenario"]["studies"]["part"]
    last = out["history"][-1]["temperature_C"]
    # Insulated slab has a quadratic temperature profile after the transient decays.
    # Average rise = Pt/(m cp), end-to-end difference = flux * length / (2 k).
    avg = 20 + 1 * 0.4 / (8e-6 * 1000)
    for (x, _, _), temp in zip(out["xyz_mm"], last, strict=True):
        assert temp == pytest.approx(avg + 20 * (((x + 1) / 2) ** 2 - 1 / 3), abs=0.05)
    heat["flux_W_m2"] = {"middle": 1}
    assert study(**inputs)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_weighted_fault_combinations(study):
    axes = [
        dict(
            path=["vacuum", "nodes", "solid_1", "pump_off_step"],
            values=[10, 5],
            weights=[3, 1],
        ),
        dict(
            path=["vacuum", "nodes", "solid_1", "initial_Pa"],
            values=[80, 110],
            weights=[1, 1],
        ),
    ]
    spec = dict(
        clock=dict(dt_s=0.001, steps=10),
        vacuum=dict(
            source="synthetic",
            links=[],
            nodes={
                "solid_1": dict(
                    initial_Pa=80, pump_m3_s=8e-7, pump_off_step=10, max_final_Pa=60
                )
            },
        ),
        campaign=dict(
            source="synthetic", axes=axes, observe=["vacuum", "history", 10, "solid_1"]
        ),
    )
    report = study(**spec)
    sweep = report["scenario"]["studies"]["campaign"]
    assert sweep["baseline_case"] == 0
    assert [row["case"] for row in sweep["minimal_failures"]] == [3]
    assert len(sweep["minimal_failures"][0]["changes"]) == 2
    stats = sweep["distribution"]
    assert stats["verdict_probability"] == {
        "FAIL": 0.125,
        "REVIEW_REQUIRED": 0.875,
        "PASS": 0,
    }
    samples = [case["value"] for case in sweep["cases"]]
    import statistics

    repeated = samples[:2] * 3 + samples[2:]
    assert stats["mean"] == pytest.approx(statistics.mean(repeated))
    assert stats["standard_deviation"] == pytest.approx(statistics.pstdev(repeated))
    del axes[0]["weights"]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_joint_heat_and_radiation(study):
    pytest.importorskip("mujoco")
    spec = dict(
        clock=dict(dt_s=0.001, steps=10),
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[
                dict(
                    part="solid_1", kind="slide", axis="Y", damping=0.001, effort=0.001
                )
            ],
        ),
        heat=dict(
            source="synthetic",
            ambient_C=20,
            links=[],
            radiation_links=[["solid_1", "solid_2", 1e-12]],
            nodes={
                "solid_1": dict(
                    initial_C=30, capacity_J_K=0.0001, loss_W_K=0, damping_heat=True
                ),
                "solid_2": dict(initial_C=20, capacity_J_K=0.0001, loss_W_K=0),
            },
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    studies = r["scenario"]["studies"]
    end = studies["heat"]["history"][-1]
    assert end["solid_2"] > 20
    power = [0.001 * row["velocity"][0] ** 2 for row in studies["mechanism"]["history"]]
    energy = sum((a + b) * 0.0005 for a, b in zip(power, power[1:]))
    assert (end["solid_1"] + end["solid_2"] - 50) * 0.0001 == pytest.approx(
        energy, rel=0.01
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_moving_valve(tmp_path):
    pytest.importorskip("mujoco")
    path = tmp_path / "valve.step"
    save_step(Compound(children=[Pos(x, 0, 0) * Box(2, 2, 2) for x in (0, 4, 8)]), path)
    valve = dict(
        joint="solid_1", between=["solid_2", "solid_3"], curve=[[0, 0], [0.001, 8e-7]]
    )
    joint = dict(part="solid_1", kind="slide", axis="Y", effort=0.0001)
    spec = dict(
        version=1,
        model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        clock=dict(dt_s=0.001, steps=10),
        materials={"solid_1": MATERIAL},
        mechanism=dict(gravity_m_s2=[0, 0, 0], friction=0, joints=[joint]),
        vacuum=dict(
            source="synthetic",
            links=[],
            valves=[valve],
            nodes={
                "solid_2": dict(initial_Pa=100, pump_m3_s=0),
                "solid_3": dict(initial_Pa=20, pump_m3_s=0),
            },
        ),
    )

    def submit():
        request = tmp_path / "valve.json"
        request.write_text(json.dumps(spec))
        manifest, gate = run(path, tmp_path, contract="generic", scenario=request)
        r = json.loads(manifest.read_text())
        validate(r)
        return r

    r = submit()
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["vacuum"]
    assert out["valves_m3_s"][0][-1] > 0
    assert 20 < out["history"][-1]["solid_3"] < 60
    for row in out["history"]:
        assert row["solid_2"] + row["solid_3"] == pytest.approx(120)
    joint["effort"] = 0
    closed = submit()["scenario"]["studies"]["vacuum"]
    assert closed["history"][-1]["solid_3"] == pytest.approx(20)
    joint["effort"] = -0.0001
    assert submit()["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_transient_loss_between_frames(study):
    # Synthetic triangular 4 V pulse across two series 2-ohm resistors.
    # Per resistor, integral(V²/R) = (2 V)² / (2 ohm) * pulse duration / 3.
    node = dict(initial_C=20, capacity_J_K=0.001, loss_W_K=0)
    spec = dict(
        clock=dict(dt_s=0.01, steps=2),
        transient=dict(
            voltage_V=4,
            resistors=[[1, 2, 2], [2, 0, 2]],
            waveform=[[0, 0], [0.001, 0], [0.004, 4], [0.007, 0], [0.02, 0]],
        ),
        heat=dict(
            source="synthetic",
            ambient_C=20,
            links=[],
            nodes={
                "solid_1": dict(node, transient_resistors=[0]),
                "solid_2": dict(node, transient_resistors=[1]),
            },
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    assert all(abs(row["supply_A"]) < 1e-10 for row in out["transient"]["history"])
    for part in spec["heat"]["nodes"]:
        assert out["heat"]["history"][-1][part] == pytest.approx(24, abs=0.01)
    spec["heat"]["nodes"]["solid_2"]["transient_resistors"] = [0]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def bearing_inputs():
    spec = motor_inputs()
    spec["mechanism"].update(
        winding=dict(
            initial_C=20,
            ambient_C=20,
            capacity_J_K=0.0001,
            loss_W_K=0.01,
            alpha_per_K=0.001,
            source="synthetic",
        ),
        bearing=dict(
            initial_C=20,
            capacity_J_K=0.0001,
            loss_W_K=0.01,
            winding_W_K=1,
            bore_mm=10.020,
            shaft_mm=10,
            closure_um_K=1,
            minimum_um=15,
            damping_curve=[[-30, 0.2], [15, 0.1], [20, 0], [30, 0]],
            source="synthetic",
        ),
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bearing_feedback(study):
    pytest.importorskip("mujoco")
    spec = bearing_inputs()
    spec["mechanism"]["refine"] = True
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert any(f["check"] == "bearing clearance" for f in r["findings"])
    history = r["scenario"]["studies"]["mechanism"]["history"]
    trace = [s["electrical"] for s in history]
    assert trace[1]["winding_C"] > trace[1]["bearing_C"] > 20
    assert trace[-1]["clearance_um"] < 15
    for sample, row in zip(history, trace):
        assert row["clearance_um"] == pytest.approx(40 - row["bearing_C"])
        assert row["bearing_loss_W"] == pytest.approx(
            row["damping_SI"] * sample["velocity"][0] ** 2
        )
        assert row["bearing_loss_W"] == sample["joints"]["solid_1"]["damping_W"]
    comparison = r["scenario"]["refinement"]
    validate(json.loads(Path(comparison["manifest"]).read_text()))
    assert trace[-1]["clearance_um"] in comparison["samples"][-1]["clearance_um"]
    spec["mechanism"].update(refine=False)
    spec["mechanism"]["bearing"]["closure_um_K"] = 0
    control = study(**spec)
    assert control["gate"]["verdict"] == "REVIEW_REQUIRED", control["gate"]["failures"]
    end = control["scenario"]["studies"]["mechanism"]["history"][-1]["electrical"]
    assert end["position"] > trace[-1]["position"]
    assert end["current_A"] < trace[-1]["current_A"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bearing_boundaries(study):
    pytest.importorskip("mujoco")
    spec = bearing_inputs()
    mech = spec["mechanism"]
    mech["bearing"].update(
        minimum_um=20, closure_um_K=0, damping_curve=[[0, 0.1], [20, 0]]
    )
    assert study(**spec)["gate"]["verdict"] == "REVIEW_REQUIRED"
    mech["bearing"]["bore_mm"] = 10.021
    bad = study(**spec)
    assert bad["gate"]["verdict"] == "ERROR" and "outside damping curve" in str(
        bad["gate"]["failures"]
    )
    mech["bearing"]["bore_mm"] = 10.020
    mech["joints"][0]["damping"] = 0.1
    assert study(**spec)["gate"]["verdict"] == "ERROR"
    del mech["joints"][0]["damping"]
    spec["heat"] = dict(
        ambient_C=20,
        source="synthetic",
        links=[],
        steps=6,
        dt_s=0.0001,
        nodes={
            "solid_1": dict(
                initial_C=20, capacity_J_K=0.001, loss_W_K=0, damping_heat=True
            )
        },
    )
    bad = study(**spec)
    assert bad["gate"]["verdict"] == "ERROR" and "already absorbs" in str(
        bad["gate"]["failures"]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bearing_tolerance_campaign(tmp_path):
    pytest.importorskip("mujoco")
    manifest, gate = run(
        Path("docs/examples/slide.step"),
        tmp_path,
        contract="generic",
        scenario=Path("docs/examples/bearing.json"),
    )
    report = json.loads(manifest.read_text())
    validate(report)
    sweep = report["scenario"]["studies"]["campaign"]
    assert sweep["complete"] and len(sweep["cases"]) == 9
    assert sweep["baseline_case"] == 4
    assert gate["verdict"] == "FAIL", sweep["observed_range"]
    assert sweep["cases"][4]["verdict"] == "REVIEW_REQUIRED", sweep["cases"][4]
    assert sweep["cases"][2]["inputs"] == [10.017, 10.003]
    assert sweep["cases"][2]["verdict"] == "FAIL"
    for case in sweep["cases"]:
        child = json.loads(Path(case["manifest"]).read_text())
        validate(child)
        motion = child["scenario"]["studies"]["mechanism"]
        assert case["value"] == min(
            s["electrical"]["clearance_um"] for s in motion["history"]
        )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_resolve_drive_and_mount(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["materials"]["solid_2"] = MATERIAL
    for layer in ("physical", "agent", "simulation"):
        spec["interfaces"][layer]["mount"] = ["solid_1", "solid_2", "mechanical"]
    spec["mechanism"].update(motor_interface="auto", rigid_interfaces=["mount"])
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    assert r["scenario"]["exchange"]["interface"] == "feed"
    poses = r["results"]["frames"][-1]["poses"]
    assert poses["solid_1"][1][3] > 0
    assert poses["solid_1"][1][3] == pytest.approx(poses["solid_2"][1][3])
    for layer in ("physical", "agent", "simulation"):
        spec["interfaces"][layer]["extra"] = ["solid_2", "solid_1", "electrical"]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def test_placement_deviations(study):
    pytest.importorskip("mujoco")
    r = study(
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            steps=2,
            dt_s=0.0001,
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="X")],
            placement_mm={"solid_1": [1, 0, 0], "solid_2": [-1, 0, 0]},
        ),
        campaign=dict(
            source="synthetic",
            axes=[
                dict(
                    path=["mechanism", "placement_mm", "solid_2", 0],
                    deviations=[-0.1, 0.1],
                )
            ],
            observe=["mechanism", "counts", "collisions"],
        ),
    )
    sweep = r["scenario"]["studies"]["campaign"]
    assert sweep["cases"][0]["value"] > 0 and sweep["cases"][0]["verdict"] == "FAIL"
    assert [row["value"] for row in sweep["cases"][1:]] == [0, 0]
    child = json.loads(Path(sweep["cases"][0]["manifest"]).read_text())
    validate(child)
    assert child["results"]["frames"][0]["hits"][0]["volume_mm3"] == pytest.approx(0.4)


def test_axial_preload_and_contact(study):
    pytest.importorskip("mujoco")
    bolt = dict(
        source="synthetic",
        stiffness_N_m=100,
        preload_N=0.01,
        minimum_N=0.009,
        maximum_N=0.02,
    )
    joint = dict(part="solid_1", kind="slide", axis="X", fastener=bolt)
    mech = dict(
        steps=8, dt_s=0.0001, gravity_m_s2=[0, 0, 0], friction=0, joints=[joint]
    )
    r = study(materials={"solid_1": MATERIAL}, mechanism=mech)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert any(f["check"] == "fastener tension" for f in r["findings"])
    for row in r["scenario"]["studies"]["mechanism"]["history"]:
        assert row["joints"]["solid_1"]["tension_N"] == pytest.approx(
            0.01 + 100 * row["q"][0]
        )
    joint["effort"] = 0.1
    mech.update(
        placement_mm={"solid_2": [-2, 0, 0]},
        contact_limits=[
            dict(parts=["solid_1", "solid_2"], max_N=0.00001, source="synthetic")
        ],
    )
    r = study(materials={"solid_1": MATERIAL}, mechanism=mech)
    assert any(f["check"] == "contact load" for f in r["findings"]), r["gate"][
        "failures"
    ]
    assert len(r["scenario"]["studies"]["mechanism"]["history"]) == 9


def encoder_spec():
    spec = motor_inputs()
    mech = spec["mechanism"]
    mech.update(
        motor_interface="auto",
        signals=dict(
            source="synthetic control model",
            blocks=dict(
                encoder=dict(kind="sensor", input="solid_1.position"),
                driver=dict(
                    kind="proportional",
                    input="encoder",
                    unit="m",
                    output_unit="V",
                    setpoint=0.001,
                    gain=4000,
                    maximum=4,
                ),
                travel=dict(
                    kind="threshold", input="solid_1.position", unit="m", maximum=0.003
                ),
            ),
            routes={"motor.voltage": "driver", "trip": "travel"},
        ),
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_encoder_voltage_and_trip(study):
    pytest.importorskip("mujoco")
    spec = encoder_spec()
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    motion = r["scenario"]["studies"]["mechanism"]
    assert motion["history"][1]["commands"]["motor.voltage"] < 4
    for row in motion["history"]:
        assert row["electrical"]["current_A"] == pytest.approx(
            (row["signals"]["driver"] - 0.2 * row["velocity"][0]) / 4
        )
    spec["mechanism"]["signals"]["blocks"]["encoder"].update(freeze_step=0)
    spec["mechanism"]["targets"] = [
        dict(part="solid_1", step=6, bounds=[-0.003, 0.003])
    ]
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    motion = r["scenario"]["studies"]["mechanism"]
    assert any(f["check"] == "signal trip" for f in r["findings"])
    assert any(f["check"] == "joint target" for f in r["findings"])
    assert motion["events"][0]["cause"] == "encoder sensor frozen"
    assert motion["events"][1]["cause"] == "latched trip from travel"
    assert all(
        not row["electrical"]["powered"]
        for row in motion["history"][motion["events"][1]["step"] :]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_route_transient_voltage(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    spec["transient"] = dict(
        steps=6, dt_s=0.0001, voltage_V=4, resistors=[[1, 2, 1], [2, 0, 1]]
    )
    spec["mechanism"].update(
        refine=True,
        signals=dict(
            source="test", blocks={}, routes={"motor.voltage": "transient.node_2_V"}
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    assert r["scenario"]["refinement"]["samples"][0]["current_A"] == pytest.approx(
        [0.5, 0.5]
    )
    spec["mechanism"]["signals"]["blocks"] = dict(
        boost=dict(kind="scale", input="transient.node_2_V", gain=3)
    )
    spec["mechanism"]["signals"]["routes"]["motor.voltage"] = "boost"
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_discover_sensor_freezes(tmp_path):
    pytest.importorskip("mujoco")
    manifest, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario="docs/examples/encoder.json",
    )
    report = json.loads(manifest.read_text())
    validate(report)
    sweep = report["scenario"]["studies"]["campaign"]
    assert sweep["complete"] and gate["verdict"] == "FAIL", report["gate"]["failures"]
    assert sweep["baseline_case"] == 0
    assert sweep["cases"][0]["verdict"] == "REVIEW_REQUIRED"
    assert [row["inputs"] for row in sweep["cases"]] == [
        [None],
        [0],
        [1],
        [2],
        [3],
        [4],
        [5],
    ]
    assert sweep["cases"][1]["failed_checks"] == ["joint target", "signal trip"]
    assert sweep["minimal_failures"][0]["changes"][0]["after"] == 0
    for case in sweep["cases"]:
        validate(json.loads(Path(case["manifest"]).read_text()))


def test_welded_contact_has_no_independent_reaction(study):
    pytest.importorskip("mujoco")
    mech = dict(
        steps=1,
        dt_s=0.0001,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        joints=[
            dict(part="solid_1", kind="slide", axis="Y"),
            dict(part="solid_2", kind="fixed", parent="solid_1"),
        ],
        contact_limits=[
            dict(parts=["solid_1", "solid_2"], max_N=1, source="synthetic")
        ],
    )
    r = study(materials={"solid_1": MATERIAL, "solid_2": MATERIAL}, mechanism=mech)
    assert r["gate"]["verdict"] == "ERROR" and "rigidly connected" in str(
        r["gate"]["failures"]
    )


@requires_ccx
def test_axial_force_transfer(study):
    pytest.importorskip("mujoco")
    bolt = dict(
        source="synthetic", stiffness_N_m=100, preload_N=4, minimum_N=0, maximum_N=5
    )
    request = dict(
        clock=dict(steps=2, dt_s=0.00001),
        materials={
            "solid_1": MATERIAL,
            "solid_2": dict(MATERIAL, E_MPa=1000, nu=0, allowable_MPa=0.5),
        },
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="X", fastener=bolt)],
        ),
        part=dict(
            part="solid_2",
            fixed="X-",
            loaded="X+",
            mesh_mm=1,
            loads_at_step=dict(step=1, fastener_joint="solid_1"),
        ),
    )
    r = study(**request)
    studies = r["scenario"]["studies"]
    assert "part" in studies, r["gate"]["failures"]
    out = studies["part"]
    force = studies["mechanism"]["history"][1]["joints"]["solid_1"]["tension_N"]
    assert out["tension_N"] == force < 4
    assert out["loaded_area_mm2"] == pytest.approx(4)
    assert out["peak_von_mises_MPa"] == pytest.approx(force / 4)
    assert max(u[0] for u in out["displacement_mm"]) == pytest.approx(
        force * 2 / (4 * 1000)
    )
    assert any(f["check"] == "strength" for f in r["findings"])
    request["part"].update(fixed="Y-", loaded="Y+")
    assert study(**request)["gate"]["verdict"] == "ERROR"


@requires_ccx
def test_separable_contact(tmp_path):
    path = tmp_path / "pair.step"
    save_step(Compound(children=[Box(2, 2, 2), Pos(2, 0, 0) * Box(2, 2, 2)]), path)
    request = tmp_path / "contact.json"
    mat = dict(MATERIAL, E_MPa=1000, nu=0, allowable_MPa=5)
    pair = dict(
        other="solid_2",
        closure_mm=0.004,
        penalty_MPa_mm=100000,
        max_reaction_N=3,
        source="synthetic compression fixture",
    )

    def submit():
        request.write_text(
            json.dumps(
                dict(
                    version=1,
                    model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    materials={"solid_1": mat, "solid_2": mat},
                    part=dict(
                        part="solid_1", fixed="X-", loaded="X+", mesh_mm=1, contact=pair
                    ),
                )
            )
        )
        manifest, gate = run(path, tmp_path, contract="generic", scenario=request)
        r = json.loads(manifest.read_text())
        validate(r)
        assert "part" in r["scenario"]["studies"], gate["failures"]
        return r["scenario"]["studies"]["part"], gate

    out, gate = submit()
    assert gate["verdict"] == "FAIL" and "reaction" in str(gate["failures"])
    assert out["reaction_N"] == pytest.approx(4, rel=0.01)
    assert sum(out["axial_reactions_N"]) == pytest.approx(0, abs=0.00001)
    pair["closure_mm"] = -0.004
    separated, gate = submit()
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    assert separated["reaction_N"] == pytest.approx(0, abs=1e-8)


def test_fmi_motion_exchange(study):
    pytest.importorskip("mujoco")
    fmi = dict(
        max_iterations=12,
        tolerances={"Heat.rise": 1e-10, "Spring.force": 1e-10},
        signals=dict(
            source="synthetic",
            blocks={},
            routes={"Heat.force": "Spring.force", "Spring.rise": "Heat.rise"},
        ),
    )
    spec = dict(
        clock=dict(dt_s=0.0001, steps=4),
        fmi=fmi,
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="Y")],
            signals=dict(
                source="synthetic",
                blocks={},
                routes={"solid_1.effort": "fmi.Spring.force"},
            ),
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    assert out["fmi"]["iterations"] > 1
    assert out["mechanism"]["history"][-1]["q"][0] > 0
    for a, b in zip(out["fmi"]["history"], out["mechanism"]["history"], strict=True):
        assert a["Spring.force"] == pytest.approx(a["Heat.rise"], abs=1e-10)
        assert b["drive"][0] == pytest.approx(a["Spring.force"])
    fmi["max_iterations"] = 1
    bad = study(**spec)
    assert bad["gate"]["verdict"] == "ERROR"
    assert not bad["scenario"]["fmi_exchange"]["converged"]
    assert "mechanism" not in bad["scenario"]["studies"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_combined_fault_search(study):
    pytest.importorskip("mujoco")
    spec = encoder_spec()
    spec["vacuum"] = dict(
        steps=6,
        dt_s=0.0001,
        source="synthetic",
        links=[],
        nodes={"solid_2": dict(initial_Pa=100, pump_m3_s=8e-6, max_final_Pa=80)},
    )
    spec["campaign"] = dict(
        source="synthetic failure search",
        fault_scan=dict(
            families=["sensor_freeze", "power_loss", "pump_off"],
            max_faults=2,
            onsets=[0],
        ),
        observe=["vacuum", "history", 6, "solid_2"],
    )
    r = study(**spec)
    sweep = r["scenario"]["studies"]["campaign"]
    assert sweep["complete"] and len(sweep["cases"]) == 7
    assert sweep["cases"][0]["verdict"] == "REVIEW_REQUIRED"
    assert sweep["cases"][5]["inputs"] == [0, None, 0]
    assert set(sweep["cases"][5]["failed_checks"]) == {"signal trip", "vacuum"}
    assert len(sweep["cases"][5]["injections"]) == 2
    assert {row["case"] for row in sweep["minimal_failures"]} == {1, 3}
    spec["campaign"]["fault_scan"]["onsets"] = [6]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_combined_fault_example(tmp_path):
    pytest.importorskip("mujoco")
    manifest, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario="docs/examples/combined-faults.json",
    )
    r = json.loads(manifest.read_text())
    validate(r)
    sweep = r["scenario"]["studies"]["campaign"]
    assert sweep["complete"] and gate["verdict"] == "FAIL"
    cases = {tuple(c["inputs"]): c for c in sweep["cases"]}
    assert len(cases) == 16
    assert cases[None, None]["verdict"] == "REVIEW_REQUIRED"
    assert cases[0, None]["failed_checks"] == ["joint target", "signal trip"]
    assert cases[0, 0]["failed_checks"] == ["joint target"]
    assert cases[0, 0]["value"] == 0


@requires_ccx
def test_forced_vibration(study):
    loads = [0, 1, 0, 0, 0, 0, 0]
    spec = dict(
        clock=dict(dt_s=5e-7, steps=6),
        materials={"solid_1": dict(MATERIAL, E_MPa=1000, nu=0)},
        part=dict(
            part="solid_1",
            mesh_mm=1,
            fixed="X-",
            loaded="X+",
            vibration=dict(
                pressure_MPa=loads, source="synthetic impulse", max_displacement_mm=1e-6
            ),
        ),
    )
    r = study(**spec)
    assert "part" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["part"]
    assert any(f["check"] == "vibration" for f in r["findings"])
    assert len(out["history"]) == 7 and out["history"][-1]["peak_mm"] > 0
    loads[1] = 2
    doubled = study(**spec)["scenario"]["studies"]["part"]
    assert doubled["max_displacement_mm"] == pytest.approx(
        2 * out["max_displacement_mm"], rel=1e-5
    )
    assert doubled["peak_von_mises_MPa"] == pytest.approx(
        2 * out["peak_von_mises_MPa"], rel=1e-5
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/gmshToFoam").exists(), reason="Optional OpenFOAM"
)
def test_step_pipe(tmp_path):
    from build123d import Cylinder, Rot
    import numpy as np

    path = tmp_path / "pipe.step"
    save_step(Rot(0, 90, 0) * Cylinder(1, 4), path)
    request = tmp_path / "pipe.json"
    request.write_text(
        json.dumps(
            dict(
                version=1,
                model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                flow=dict(
                    part="solid_1",
                    mesh_mm=0.5,
                    steps=3,
                    dt_s=1e-5,
                    viscosity_m2_s=1e-6,
                    pressure_drop_Pa=1,
                    density_kg_m3=1000,
                ),
            )
        )
    )
    manifest, gate = run(path, tmp_path, contract="generic", scenario=request)
    r = json.loads(manifest.read_text())
    validate(r)
    assert "flow" in r["scenario"]["studies"], gate["failures"]
    out = r["scenario"]["studies"]["flow"]
    xyz = np.asarray(out["centers_mm"])
    assert len(xyz) == len(out["velocity_m_s"])
    assert np.max(abs(xyz[:, 0])) > 1 and np.max(np.linalg.norm(xyz[:, 1:], axis=1)) < 1
    assert np.mean(np.asarray(out["velocity_m_s"])[:, 0]) > 0


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_pressure_curve_and_exposure(study):
    node = dict(initial_Pa=100, pump_curve=[[0, 0], [100, 8e-7]], max_exposure_Pa_s=0.5)
    spec = dict(
        dt_s=0.0001,
        steps=100,
        nodes={"solid_1": node},
        links=[],
        source="synthetic single gas",
    )
    r = study(vacuum=spec)
    assert "vacuum" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["vacuum"]
    # S proportional to p gives p(t) = 100/(1+100 t) in this synthetic 8 mm³ void.
    import math

    assert out["history"][-1]["solid_1"] == pytest.approx(50, rel=0.001)
    assert out["exposure_Pa_s"]["solid_1"] == pytest.approx(math.log(2), rel=0.001)
    assert any(f["check"] == "gas exposure" for f in r["findings"])
    node.update(
        outgas_profile=[[0, 0], [0.01, 0.000016]],
        pump_off_step=0,
        pump_curve=[[0, 0], [200, 8e-7]],
    )
    assert study(vacuum=spec)["scenario"]["studies"]["vacuum"]["history"][-1][
        "solid_1"
    ] == pytest.approx(110, rel=0.001)
    node["pump_curve"][1][0] = 105
    assert study(vacuum=spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_transient_coils(study):
    pytest.importorskip("magpylib")
    pytest.importorskip("mujoco")
    coil = dict(center_mm=[0, 0, -4], diameter_mm=10, turns=2, transient_A="supply_A")
    spec = dict(
        materials={"solid_1": MATERIAL},
        clock=dict(steps=4, dt_s=0.00001),
        transient=dict(
            voltage_V=3,
            resistors=[[1, 0, 1]],
            waveform=[[0, 3], [0.00002, -3], [0.00004, -3]],
        ),
        magnetic=dict(
            coils=[coil],
            probes_mm=[[0, 0, -4]],
            target=dict(
                part="solid_1", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8
            ),
        ),
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="Z")],
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    b = out["magnetic"]["history"]
    assert b[0]["B_T"][0][2] > 0
    assert b[-1]["B_T"][0][2] == pytest.approx(-b[0]["B_T"][0][2])
    w = out["mechanism"]["history"]
    assert w[0]["magnetic_N_Nm"][2] < 0 < w[-1]["magnetic_N_Nm"][2]
    spec["magnetic"]["coils"].append(dict(coil, rotation_deg=[180, 0, 0]))
    other = study(**spec)["scenario"]["studies"]["magnetic"]
    assert other["history"][0]["peak_T"] < 1e-15


@requires_ccx
def test_vibration_fatigue(study):
    pytest.importorskip("py_fatigue")
    r = study(
        materials={"solid_1": dict(MATERIAL, E_MPa=1000, nu=0)},
        part=dict(
            part="solid_1",
            mesh_mm=1,
            fixed="X-",
            loaded="X+",
            vibration=dict(
                dt_s=5e-7,
                steps=8,
                pressure_MPa=[0, 1, 0, -1, 0, 1, 0, -1, 0],
                source="synthetic",
                stress_probe=dict(element=1, point=1, axis="X"),
            ),
        ),
        fatigue=dict(
            part="solid_1",
            slope=3,
            intercept=6,
            source="synthetic",
            rainflow=True,
            damage_limit=1,
        ),
    )
    out = r["scenario"]["studies"]
    assert "fatigue" in out, r["gate"]["failures"]
    stress = [s["normal_MPa"] for s in out["part"]["history"]]
    assert max(out["fatigue"]["stress_ranges_MPa"]) == pytest.approx(
        max(stress) - min(stress)
    )
    assert out["fatigue"]["cumulative_damage"][-1] > 0


def test_wear_curve(study):
    pytest.importorskip("mujoco")
    spec = dict(
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            dt_s=0.0001,
            steps=4,
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[dict(part="solid_1", kind="slide", axis="Y", effort=0.01)],
        ),
        wear=dict(
            part="solid_1",
            source="synthetic",
            curve_m_um=[[0, 0], [0.001, 10]],
            limit_um=1,
        ),
    )
    r = study(**spec)
    assert any(f["check"] == "wear" for f in r["findings"])
    out = r["scenario"]["studies"]["wear"]
    assert out["final_wear_um"] == pytest.approx(out["history"][-1]["travel_m"] * 10000)
    spec["wear"]["curve_m_um"][1][0] = 1e-8
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def test_moving_beam_obstruction(study):
    beam = dict(
        start_mm=[2, -2, 0], end_mm=[2, 2, 0], radius_mm=0.1, source="synthetic"
    )
    buried = study(beam=dict(beam, start_mm=[0, 0, 0], end_mm=[0.1, 0, 0], radius_mm=0))
    assert buried["gate"]["verdict"] == "FAIL", buried["gate"]["failures"]
    clear = study(beam=beam)
    assert clear["scenario"]["studies"]["beam"][
        "minimum_clearance_mm"
    ] == pytest.approx(0.9)
    program = Program([Move("solid_1", "X", 1, 0, 1, 2)]).encode()
    r = study(program=program, beam=beam)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert [s["blocked"] for s in r["scenario"]["studies"]["beam"]["history"]] == [
        0,
        0,
        1,
    ]
    assert any(
        f["check"] == "beam obstruction" and f["parts"] == ["solid_1"]
        for f in r["findings"]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_condensation_risk(study):
    r = study(
        heat=dict(
            steps=5,
            dt_s=0.01,
            ambient_C=0,
            source="synthetic",
            links=[],
            nodes={
                "solid_1": dict(
                    initial_C=20, capacity_J_K=0.01, loss_W_K=1, dew_point_C=5
                )
            },
        )
    )
    assert r["scenario"]["studies"]["heat"]["dew_margin_C"]["solid_1"] < 0
    assert any(f["check"] == "condensation risk" for f in r["findings"])


def test_joint_weights_and_holdout(study):
    model = dict(MATERIAL, density_kg_m3=1000)
    campaign = dict(
        source="synthetic paired samples",
        axes=[
            dict(
                path=["materials", "solid_1", "density_kg_m3"],
                values=[1000, 1200, 1200],
            ),
            dict(
                path=["materials", "solid_2", "density_kg_m3"], values=[900, 1100, 1300]
            ),
        ],
        joint_weights=[2, 1, 1],
        observe=["materials", "solid_1", "mass_kg"],
        measurement=dict(value=8e-6, uncertainty=1e-8, source="synthetic fit"),
        holdout=dict(
            observe=["materials", "solid_2", "mass_kg"],
            value=8.8e-6,
            uncertainty=1e-8,
            source="synthetic check",
        ),
    )
    spec = dict(
        materials={"solid_1": model, "solid_2": dict(model, density_kg_m3=900)},
        campaign=campaign,
    )
    r = study(**spec)
    out = r["scenario"]["studies"]["campaign"]
    assert (
        len(out["cases"]) == 3 and not out["effects"] and "minimal_failures" not in out
    )
    assert out["distribution"]["mean"] == pytest.approx(8.8e-6)
    assert out["holdout"]["case"] == 0 and not out["holdout"]["within_measurement"]
    assert any(f["check"] == "holdout" for f in r["findings"])
    campaign["holdout"]["value"] = 7.2e-6
    assert study(**spec)["scenario"]["studies"]["campaign"]["holdout"][
        "within_measurement"
    ]
    campaign["joint_weights"].pop()
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def test_aperture_diffraction(study):
    pytest.importorskip("LightPipes")
    import numpy as np

    spec = dict(
        source="synthetic",
        wavelength_nm=500,
        diameter_mm=0.2,
        distance_mm=50,
        window_mm=2,
        samples=128,
        detector_radius_mm=0.1,
        min_fraction=1,
    )
    r = study(diffraction=spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]["diffraction"]
    assert out["power_ratio"] == pytest.approx(1)
    assert np.allclose(out["relative_intensity"], np.array(out["relative_intensity"]).T)
    spec["detector_radius_mm"] = 0.3
    assert (
        study(diffraction=spec)["scenario"]["studies"]["diffraction"][
            "captured_fraction"
        ]
        > out["captured_fraction"]
    )


def test_flexible_rotor(tmp_path):
    pytest.importorskip("ross")
    from build123d import Cylinder

    path = tmp_path / "shaft.step"
    save_step(Cylinder(50, 200), path)
    request = tmp_path / "shaft.json"
    rotor = dict(
        part="solid_1",
        source="synthetic",
        segments=4,
        speed_rad_s=100,
        unbalance=dict(station=2, kg_m=0.001, phase_rad=0),
        disks=[dict(station=2, mass_kg=1, Id_kg_m2=0.01, Ip_kg_m2=0.02)],
        journal=dict(
            length_mm=30,
            clearance_um=100,
            eccentricity_um=40,
            angle_rad=0.5,
            viscosity_Pa_s=0.01,
            density_kg_m3=860,
            nz=8,
            ntheta=32,
        ),
    )

    def submit():
        request.write_text(
            json.dumps(
                dict(
                    version=1,
                    model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    materials={
                        "solid_1": dict(
                            MATERIAL, E_MPa=200000, nu=0.3, density_kg_m3=7800
                        )
                    },
                    rotor=rotor,
                )
            )
        )
        manifest, gate = run(path, tmp_path, contract="generic", scenario=request)
        r = json.loads(manifest.read_text())
        validate(r)
        assert "rotor" in r["scenario"]["studies"], gate["failures"]
        return r["scenario"]["studies"]["rotor"], gate

    out, gate = submit()
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    assert max(map(max, out["pressure_Pa"])) > 0
    assert 0 < out["minimum_film_bound_um"] < 60
    assert out["orbit_um"][0] == pytest.approx(out["orbit_um"][-1])
    rotor["unbalance"]["kg_m"] *= 2
    rotor["journal"]["minimum_film_um"] = 60
    doubled, gate = submit()
    assert gate["verdict"] == "FAIL"
    assert doubled["peak_orbit_um"] == pytest.approx(2 * out["peak_orbit_um"])


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/pisoFoam").exists(), reason="Optional OpenFOAM"
)
def test_turbulent_channel(study):
    flow = dict(
        part="solid_1",
        cells=[6, 6, 6],
        dt_s=1e-6,
        steps=4,
        viscosity_m2_s=1e-6,
        pressure_drop_Pa=100,
        density_kg_m3=1000,
        turbulence=dict(
            k_m2_s2=0.01, epsilon_m2_s3=0.1, source="synthetic solver smoke"
        ),
    )
    r = study(flow=flow)
    assert "flow" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["flow"]
    assert out["max_speed_m_s"] > 0 and min(out["k_m2_s2"]) > 0
    assert len(out["epsilon_m2_s3"]) == 216 and max(out["nut_m2_s"]) > 0


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/dsmcFoam").exists(), reason="Optional OpenFOAM"
)
def test_sealed_argon(study):
    r = study(
        rarefied=dict(
            part="solid_1",
            cells=[2, 2, 2],
            dt_s=1e-7,
            steps=4,
            density_per_m3=1e18,
            molecules_per_parcel=1e7,
            drift_m_s=[10, 0, 0],
            temperature_K=300,
            wall_K=300,
            source="synthetic sealed cell",
        )
    )
    assert "rarefied" in r["scenario"]["studies"], r["gate"]["failures"]
    result = r["scenario"]["studies"]["rarefied"]
    history = result["history"]
    assert result["expected_molecules"] == pytest.approx(8e9)
    assert result["initial_parcels"] > 0
    assert len(history) == 4
    for row in history:
        assert row["molecules"] == pytest.approx(result["initial_parcels"] * 1e7)
        assert len(row["number_density_m3"]) == 8


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_saturable_core(study):
    core = dict(
        nodes=[2, 0],
        turns=100,
        area_m2=0.0001,
        path_m=0.1,
        bh=[[0, 0], [100, 0.1], [2000, 2]],
        source="synthetic",
    )
    spec = dict(
        voltage_V=1,
        resistors=[[1, 2, 1]],
        waveform=[[0, 0], [0.0001, 1]],
        steps=50,
        dt_s=0.0001,
    )
    linear = study(transient=dict(spec, inductors=[[2, 0, 0.01]]))["scenario"][
        "studies"
    ]["transient"]
    r = study(transient=dict(spec, cores=[core]))
    assert "transient" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["transient"]
    assert out["history"][-1]["core0_A"] == pytest.approx(
        linear["history"][-1]["L0_A"], rel=0.001
    )
    core.update(bh=[[0, 0], [100, 0.1], [2000, 0.29]], max_T=0.15)
    hot = study(transient=dict(spec, cores=[core]))
    assert hot["scenario"]["studies"]["transient"]["peak_A"] > out["peak_A"]
    assert any(f["check"] == "core flux" for f in hot["findings"])
    core["bh"] = [[0, 0], [100, 0.1]]
    assert study(transient=dict(spec, cores=[core]))["gate"]["verdict"] == "ERROR"


def test_edge_and_surface_growth(study):
    pytest.importorskip("py_fatigue")
    base = dict(
        part="solid_1",
        width_axis="X",
        C=1e-10,
        m=3,
        critical_MPa_sqrt_mm=1000,
        loads=[[0, 10, 100]],
        source="synthetic",
    )
    edge = study(fracture=dict(base, geometry="edge", length_mm=0.1))
    assert edge["scenario"]["studies"]["fracture"]["history"][-1]["sizes"][0] > 0.1
    surface = dict(
        base, geometry="surface", thickness_axis="Z", depth_mm=0.1, half_crack_mm=0.2
    )
    r = study(fracture=surface)
    assert "fracture" in r["scenario"]["studies"], r["gate"]["failures"]
    depth, half = r["scenario"]["studies"]["fracture"]["history"][-1]["sizes"]
    assert depth > 0.1 and half > 0.2
    surface["thickness_axis"] = "X"
    assert study(fracture=surface)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_multipoint_calibration(study):
    def reading(i, value):
        return dict(
            observe=["transient", "history", i, "supply_A"],
            source="synthetic",
            unit="A",
            value=value,
            uncertainty=0.01,
        )

    calibration = dict(
        fit=[reading(1, 0.5), reading(2, 1)],
        validation=[reading(3, 1.5), reading(4, 2)],
    )
    spec = dict(
        transient=dict(
            dt_s=0.001,
            steps=4,
            voltage_V=4,
            resistors=[[1, 0, 1]],
            waveform=[[0, 0], [0.004, 4]],
        ),
        campaign=dict(
            axes=[dict(path=["transient", "resistors", 0, 2], values=[1, 2, 4])],
            observe=["transient", "peak_A"],
            source="synthetic",
            calibration=calibration,
        ),
    )
    r = study(**spec)
    sweep = r["scenario"]["studies"]["campaign"]
    assert sweep["calibration"]["best_cases"] == [1]
    assert all(v["within"] for v in sweep["cases"][1]["validation"])
    calibration["validation"][0]["value"] = 3
    r = study(**spec)
    assert r["scenario"]["studies"]["campaign"]["calibration"]["best_cases"] == [1]
    assert any(f["check"] == "calibration validation" for f in r["findings"])
    calibration["validation"][0] = reading(1, 0.5)
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/dsmcFoam").exists(), reason="Optional OpenFOAM"
)
def test_argon_reservoir(study):
    gas = dict(
        face="X+",
        density_per_m3=0,
        temperature_K=300,
        drift_m_s=[-100, 0, 0],
        source="synthetic",
    )
    spec = dict(
        part="solid_1",
        cells=[2, 2, 2],
        dt_s=1e-7,
        steps=6,
        density_per_m3=1e18,
        molecules_per_parcel=1e7,
        drift_m_s=[100, 0, 0],
        temperature_K=300,
        wall_K=300,
        source="synthetic",
        reservoir=gas,
    )
    for density in (0, 2e18):
        gas["density_per_m3"] = density
        result = study(rarefied=spec)
        assert "rarefied" in result["scenario"]["studies"], result["gate"]["failures"]
        out = result["scenario"]["studies"]["rarefied"]
        rows = out["history"]
        entered = sum(row["incoming_molecules"] for row in rows)
        escaped = sum(row["escaped_molecules"] for row in rows)
        assert escaped > 0 and (entered > 0) == bool(density)
        assert rows[-1]["molecules"] == out["initial_parcels"] * 1e7 + entered - escaped
    gas["face"] = "X"
    assert study(rarefied=spec)["gate"]["verdict"] == "ERROR"


def test_breakable_tension_links(study):
    pytest.importorskip("mujoco")
    link = dict(
        parts=["solid_1", "solid_2"], rest_mm=4, stiffness_N_m=10, source="synthetic"
    )
    spec = dict(
        dt_s=0.00001,
        steps=40,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        links=[link],
        joints=[
            dict(part="solid_1", kind="slide", axis="X", effort=-0.01),
            dict(part="solid_2", kind="slide", axis="X"),
        ],
    )

    def simulate():
        r = study(mechanism=spec, materials=dict(solid_1=MATERIAL, solid_2=MATERIAL))
        assert "mechanism" in r["scenario"]["studies"], r["gate"]["failures"]
        return r["scenario"]["studies"]["mechanism"], r

    intact, _ = simulate()
    assert intact["history"][-1]["q"][1] < 0
    link["break_N"] = 0.0002
    broken, r = simulate()
    assert r["gate"]["verdict"] == "FAIL"
    assert [f["parts"] for f in r["findings"] if f["check"] == "link break"] == [
        link["parts"]
    ]
    (event,) = broken["events"]
    i = event["step"]
    rows = [s["links"]["link0"] for s in broken["history"]]
    assert 0 < i < spec["steps"] and rows[i]["trial_N"] >= link["break_N"]
    assert all(row["broken"] and row["tension_N"] == 0 for row in rows[i:])
    assert broken["history"][-1]["q"][1] > intact["history"][-1]["q"][1]
    link["rest_mm"] = 5
    slack, _ = simulate()
    assert not slack["events"] and slack["history"][-1]["q"][1] == 0


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_sectioned_core(study):
    wide = dict(
        area_m2=0.0001,
        path_m=0.05,
        bh=[[0, 0], [100, 0.1], [2000, 2]],
        source="synthetic",
    )
    narrow = dict(wide, area_m2=0.00005, max_T=0.15)
    core = dict(nodes=[2, 0], turns=100, sections=[wide, narrow])
    spec = dict(
        voltage_V=1,
        resistors=[[1, 2, 1]],
        waveform=[[0, 0], [0.0001, 1]],
        steps=50,
        dt_s=0.0001,
        cores=[core],
    )

    def submit():
        r = study(transient=spec)
        assert "transient" in r["scenario"]["studies"], r["gate"]["failures"]
        return r["scenario"]["studies"]["transient"], r

    linear, _ = submit()
    assert linear["history"][-1]["core0_A"] == pytest.approx(
        study(transient=dict(spec, cores=[], inductors=[[2, 0, 0.01 / 1.5]]))[
            "scenario"
        ]["studies"]["transient"]["history"][-1]["L0_A"],
        rel=0.001,
    )
    narrow["bh"] = [[0, 0], [100, 0.1], [2000, 0.29]]
    saturated, r = submit()
    assert saturated["peak_A"] > linear["peak_A"]
    assert any("core0_section1" in f["message"] for f in r["findings"])
    for row in saturated["history"]:
        assert row["core0_section1_T"] == pytest.approx(2 * row["core0_section0_T"])
    narrow["bh"] = [[0, 0], [100, 0.1]]
    assert study(transient=spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_csv_calibration(study):
    from src.sim.readings import embed, parse
    from hashlib import sha256

    doc = json.loads(Path("docs/examples/calibration.json").read_text())
    campaign = doc["campaign"]
    readings = campaign["calibration"] = embed(Path("docs/examples/readings.csv"))

    def submit():
        return study(transient=doc["transient"], campaign=campaign)

    r = submit()
    result = r["scenario"]["studies"]["campaign"]
    assert result["calibration"]["best_cases"] == [1]
    assert result["cases"][1]["validation"][0]["time_s"] == 0.003
    assert r["scenario"]["request"]["campaign"]["calibration"] == readings
    raw = readings["csv"]
    readings["csv"] = raw.replace("0.003", "0.0035")
    with pytest.raises(ValueError, match="content changed"):
        parse(readings)
    readings["sha256"] = sha256(readings["csv"].encode()).hexdigest()
    assert submit()["gate"]["verdict"] == "ERROR"
    readings["csv"] = raw.replace(",A,", ",V,")
    readings["sha256"] = sha256(readings["csv"].encode()).hexdigest()
    with pytest.raises(ValueError, match="units"):
        parse(readings)


def test_bond_release_and_separation(study):
    pytest.importorskip("mujoco")
    bond = dict(parts=["solid_1", "solid_2"], break_N=1, source="synthetic")
    spec = dict(
        dt_s=0.0001,
        steps=10,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        bonds=[bond],
        placement_mm={"solid_2": [-2, 0, 0]},
        joints=[dict(part="solid_1", kind="slide", axis="X", effort=-0.01)],
    )

    def simulate():
        r = study(mechanism=spec, materials={"solid_1": MATERIAL})
        assert "mechanism" in r["scenario"]["studies"], r["gate"]["failures"]
        return r["scenario"]["studies"]["mechanism"], r

    joined, _ = simulate()
    assert not joined["events"]
    bond["break_N"] = 0.001
    split, r = simulate()
    assert r["gate"]["verdict"] == "FAIL"
    assert [f["parts"] for f in r["findings"] if f["check"] == "bond break"] == [
        bond["parts"]
    ]
    (event,) = split["events"]
    assert event["effect"] == "bond released"
    assert all(
        row["bonds"]["bond0"]["broken"] for row in split["history"][event["step"] :]
    )
    assert split["history"][-1]["q"][0] < joined["history"][-1]["q"][0] < 0
    assert len(split["history"]) == spec["steps"] + 1


def test_bond_load_redistribution(tmp_path):
    pytest.importorskip("mujoco")
    path = tmp_path / "supports.step"
    save_step(
        Compound(children=[Pos(x, 0, 0) * Box(2, 2, 2) for x in (0, -2, 2)]), path
    )
    request = tmp_path / "bonds.json"
    bonds = [
        dict(parts=["solid_1", f"solid_{i}"], break_N=limit, source="synthetic")
        for i, limit in [(2, 0.001), (3, 0.007)]
    ]
    spec = dict(
        dt_s=0.0001,
        steps=2,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        bonds=bonds,
        joints=[dict(part="solid_1", kind="slide", axis="Y", effort=0.01)],
    )
    request.write_text(
        json.dumps(
            dict(
                version=1,
                model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                materials={"solid_1": MATERIAL},
                mechanism=spec,
            )
        )
    )
    manifest, gate = run(path, tmp_path, contract="generic", scenario=request)
    record = json.loads(manifest.read_text())
    validate(record)
    assert gate["verdict"] == "FAIL", gate["failures"]
    first = record["scenario"]["studies"]["mechanism"]["history"][0]["bonds"]
    assert first["bond0"]["trial_N"] < 0.007 <= first["bond1"]["trial_N"]
    assert all(state["broken"] for state in first.values())


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_section_saturation_changes_magnetic_drive(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    wide = dict(
        area_m2=0.0001,
        path_m=0.05,
        bh=[[0, 0], [100, 0.1], [2000, 2]],
        source="synthetic",
    )
    narrow = dict(wide, area_m2=0.00005)
    core = dict(nodes=[2, 0], turns=100, sections=[wide, narrow])

    def run_drive():
        r = study(
            materials={"solid_1": MATERIAL},
            clock=dict(dt_s=0.0005, steps=10),
            transient=dict(
                voltage_V=1,
                resistors=[[1, 2, 1]],
                waveform=[[0, 0], [0.0001, 1]],
                cores=[core],
            ),
            magnetic=dict(
                coils=[
                    dict(center_mm=[0, 0, -4], diameter_mm=10, transient_A="core0_A")
                ],
                probes_mm=[[0, 0, 0]],
                target=dict(
                    part="solid_1", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8
                ),
            ),
            mechanism=dict(
                gravity_m_s2=[0, 0, 0],
                friction=0,
                joints=[dict(part="solid_1", kind="slide", axis="Z")],
            ),
        )
        assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
        out = r["scenario"]["studies"]
        return (
            out["transient"]["history"][-1]["core0_A"],
            out["magnetic"]["history"][-1]["peak_T"],
            abs(out["mechanism"]["history"][-1]["q"][0]),
        )

    linear = run_drive()
    narrow["bh"] = [[0, 0], [100, 0.1], [2000, 0.29]]
    saturated = run_drive()
    assert all(0 < a < b for a, b in zip(linear, saturated))


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/dsmcFoam").exists(), reason="Optional OpenFOAM"
)
def test_multiple_argon_reservoirs(study):
    gas = dict(
        face="X-",
        density_per_m3=1e18,
        temperature_K=300,
        drift_m_s=[10, 0, 0],
        source="synthetic",
    )
    second = dict(gas, face="X+", temperature_K=350)
    spec = dict(
        part="solid_1",
        cells=[2, 2, 2],
        dt_s=1e-7,
        steps=6,
        density_per_m3=1e18,
        molecules_per_parcel=1e7,
        drift_m_s=[10, 0, 0],
        temperature_K=300,
        wall_K=300,
        source="synthetic",
        reservoirs=[gas, second],
    )
    report = study(rarefied=spec)
    assert "rarefied" in report["scenario"]["studies"], report["gate"]["failures"]
    out = report["scenario"]["studies"]["rarefied"]
    total = out["initial_parcels"] * 1e7
    for row in out["history"]:
        total += row["incoming_molecules"] - row["escaped_molecules"]
        assert total == row["molecules"]
    assert sum(row["incoming_molecules"] for row in out["history"]) > 0
    second["density_per_m3"] = 0
    assert study(rarefied=spec)["gate"]["verdict"] == "ERROR"
    spec["reservoirs"] = [gas, gas]
    assert study(rarefied=spec)["gate"]["verdict"] == "ERROR"


def test_flex_impact(study):
    pytest.importorskip("mujoco")
    spec = dict(
        part="solid_1",
        fixed="X-",
        cells=[2, 2, 2],
        gravity_m_s2=[0, 0, 0],
        source="synthetic",
        striker=dict(part="solid_2", velocity_m_s=[-10, 0, 0]),
        max_displacement_mm=0.00001,
    )
    r = study(
        materials=dict(solid_1=dict(MATERIAL, E_MPa=1, nu=0.3), solid_2=MATERIAL),
        clock=dict(steps=250, dt_s=1e-6),
        flex=spec,
    )
    assert "flex" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["flex"]
    assert any(f["check"] == "flex displacement" for f in r["findings"])
    assert max(row["normal_load_N"] for row in out["history"]) > 0
    assert out["history"][-1]["striker_velocity_m_s"][0] > -10
    for xyz, u in zip(out["xyz_mm"], out["history"][-1]["displacement_mm"]):
        if xyz[0] == -1:
            assert u == [0, 0, 0]


def test_flex_body_force(study):
    pytest.importorskip("mujoco")
    spec = dict(
        part="solid_1",
        fixed="Z+",
        cells=[2, 3, 2],
        gravity_m_s2=[0, 0, -10],
        source="synthetic",
        steps=100,
        dt_s=1e-6,
    )

    def displacement(E):
        r = study(materials=dict(solid_1=dict(MATERIAL, E_MPa=E, nu=0.3)), flex=spec)
        assert "flex" in r["scenario"]["studies"], r["gate"]["failures"]
        return r["scenario"]["studies"]["flex"]["max_displacement_mm"]

    assert displacement(1) > displacement(10) > 0


def test_through_crack_separation(study):
    pytest.importorskip("py_fatigue")
    from src.cad.kernel import load_step

    cut = dict(normal="X", fraction=0.25, source="synthetic failure plane")
    spec = dict(
        part="solid_1",
        width_axis="Y",
        half_crack_mm=0.1,
        C=1e-10,
        m=3,
        critical_MPa_sqrt_mm=1,
        loads=[[0, 10, 100]],
        source="synthetic",
        separation=cut,
    )
    r = study(fracture=spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert "fracture" in r["scenario"]["studies"], r["gate"]["failures"]
    out = r["scenario"]["studies"]["fracture"]["separation"]
    file = Path(out["path"])
    assert hashlib.sha256(file.read_bytes()).hexdigest() == out["sha256"]
    assert out["volumes_mm3"] == pytest.approx([2, 6])
    assert len(load_step(file).solids()) == 2 and out["coordinate_mm"] == -0.5
    spec["critical_MPa_sqrt_mm"] = 1000
    intact = study(fracture=spec)
    assert "separation" not in intact["scenario"]["studies"]["fracture"]
    assert "plate separation" in intact["gate"]["skipped"]
    cut["normal"] = "Y"
    assert study(fracture=spec)["gate"]["verdict"] == "ERROR"


def test_spatial_core(study):
    pytest.importorskip("magpylib_material_response")
    import numpy as np

    core = dict(
        part="solid_1",
        cells=[2, 2, 2],
        source="synthetic",
        max_T=0.001,
        bh=[[0, 0], [100, 0.02], [10000, 0.04], [100000, 0.16]],
    )
    spec = dict(
        center_mm=[0, 0, -2],
        diameter_mm=6,
        current_A=100,
        probes_mm=[[0, 0, 2]],
        core=core,
    )

    def submit():
        r = study(magnetic=spec)
        assert "magnetic" in r["scenario"]["studies"], r["gate"]["failures"]
        assert any(f["check"] == "spatial core flux" for f in r["findings"])
        return r["scenario"]["studies"]["magnetic"]

    low = submit()
    assert (
        len(low["core_xyz_mm"]) == 8
        and np.ptp(np.linalg.norm(low["core_B_T"], axis=1)) > 0
    )
    spec["current_A"] = 200
    high = submit()
    assert low["core_peak_T"] < high["core_peak_T"] < 2 * low["core_peak_T"]
    spec.pop("core")
    bare = study(magnetic=spec)["scenario"]["studies"]["magnetic"]
    assert high["B_T"][0][2] > bare["B_T"][0][2]
    core["bh"] = [[0, 0], [100, 0.02]]
    assert study(magnetic=dict(spec, core=core))["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_spatial_core_motor(study):
    pytest.importorskip("magpylib_material_response")
    pytest.importorskip("mujoco")
    core = dict(
        part="solid_1",
        cells=[2, 2, 2],
        source="synthetic",
        bh=[[0, 0], [100, 0.02], [10000, 0.04], [100000, 0.16]],
    )
    coil = dict(center_mm=[0, 0, -2], diameter_mm=6, transient_A="supply_A", turns=100)
    spec = dict(
        coils=[coil],
        probes_mm=[[0, 0, 2]],
        core=core,
        target=dict(part="solid_2", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8),
    )

    def run_drive():
        r = study(
            materials={"solid_2": MATERIAL},
            clock=dict(dt_s=0.00001, steps=4),
            transient=dict(
                voltage_V=1, resistors=[[1, 0, 1]], waveform=[[0, 0], [0.00004, 1]]
            ),
            magnetic=spec,
            mechanism=dict(
                gravity_m_s2=[0, 0, 0],
                friction=0,
                joints=[dict(part="solid_2", kind="slide", axis="Z")],
            ),
        )
        assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
        return r["scenario"]["studies"]

    out = run_drive()
    rows = out["magnetic"]["history"]
    assert rows[0]["core_peak_T"] == 0 < rows[-1]["core_peak_T"]
    spec.pop("core")
    bare = run_drive()
    assert out["mechanism"]["history"][-1]["q"] != bare["mechanism"]["history"][-1]["q"]


def test_published_coil_comparison(tmp_path):
    pytest.importorskip("magpylib")
    folder = Path("docs/examples")
    path, gate = run(
        folder / "slide.step",
        tmp_path,
        contract="generic",
        scenario=folder / "coil-measurements.json",
    )
    record = json.loads(path.read_text())
    validate(record)
    assert gate["verdict"] == "FAIL"
    sweep = record["scenario"]["studies"]["campaign"]
    assert sweep["calibration"]["best_cases"] == [0]
    best = sweep["cases"][0]
    assert best["inputs"] == [202]
    assert len(best["validation"]) == 4
    assert all(v["residual"] < -v["uncertainty"] for v in best["validation"])
    assert any(f["check"] == "calibration validation" for f in record["findings"])


def test_moving_core_rejected_for_coupled_drive(study):
    pytest.importorskip("magpylib_material_response")
    pytest.importorskip("mujoco")
    spec = dict(
        center_mm=[0, 0, -2],
        diameter_mm=6,
        current_A=100,
        probes_mm=[[0, 0, 2]],
        core=dict(
            part="solid_1",
            cells=[2, 2, 2],
            source="synthetic",
            bh=[[0, 0], [100, 0.02], [100000, 0.16]],
        ),
        target=dict(part="solid_2", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8),
    )
    r = study(
        materials=dict(solid_1=MATERIAL, solid_2=MATERIAL),
        magnetic=spec,
        mechanism=dict(
            steps=1,
            dt_s=0.00001,
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[
                dict(part=name, kind="slide", axis="Z")
                for name in ("solid_1", "solid_2")
            ],
        ),
    )
    assert r["gate"]["verdict"] == "ERROR"
    assert any("core fixed" in msg for msg in r["gate"]["failures"])


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_inductive_motor(study):
    pytest.importorskip("mujoco")
    import math

    spec = motor_inputs()
    mech = spec["mechanism"]
    mech.update(
        inductive=dict(
            inductance_H=0.001, source="synthetic", period_steps=4, on_steps=2
        ),
        power_loss_step=5,
        refine=True,
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    trace = [s["electrical"] for s in rows]
    assert [s["applied_V"] for s in trace] == [4, 4, 0, 0, 4, 0, 0]
    assert trace[0]["current_A"] == 0
    assert trace[1]["current_A"] == pytest.approx(1 - math.exp(-0.4), rel=0.005)
    assert trace[2]["current_A"] > trace[3]["current_A"] > 0
    assert trace[5]["current_A"] > trace[6]["current_A"] > 0 and not trace[6]["powered"]
    assert rows[-1]["drive"][0] == pytest.approx(0.2 * trace[-1]["current_A"])
    assert "samples" in r["scenario"]["refinement"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_inductive_trip_heating(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    mech = spec["mechanism"]
    mech.update(
        inductive=dict(
            inductance_H=0.001, source="synthetic", driver_ohm=0.1, limit_A=0.2
        ),
        trip_on_overcurrent=True,
        winding=dict(
            initial_C=20,
            ambient_C=20,
            capacity_J_K=0.0001,
            loss_W_K=0.01,
            alpha_per_K=0.01,
            source="synthetic",
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    sim = r["scenario"]["studies"]["mechanism"]
    row = sim["history"][1]["electrical"]
    assert row["trip"] and row["previous_driver_loss_W"] > 0 and row["winding_C"] > 20
    assert sim["events"][0]["effect"] == "shorted winding"
    assert sim["history"][-1]["electrical"]["stored_J"] < row["stored_J"]


def test_release_trips_drive_and_scans_both_connectors(study):
    pytest.importorskip("mujoco")
    spec = dict(
        dt_s=0.0001,
        steps=4,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        joints=[dict(part="solid_1", kind="slide", axis="Y", effort=0.001)],
        links=[
            dict(
                parts=["solid_1", "solid_2"],
                rest_mm=4,
                stiffness_N_m=0.1,
                source="synthetic",
            )
        ],
        bonds=[dict(parts=["solid_1", "solid_2"], break_N=1, source="synthetic")],
        signals=dict(
            source="synthetic", blocks={}, routes={"trip": "bond0.previous_broken"}
        ),
    )
    sweep = dict(
        source="synthetic",
        observe=["mechanism", "history", 3, "drive", 0],
        fault_scan=dict(families=["connector_release"], max_faults=2, onsets=[1]),
    )
    report = study(materials=dict(solid_1=MATERIAL), mechanism=spec, campaign=sweep)
    assert report["gate"]["verdict"] == "FAIL", report["gate"]["failures"]
    cases = report["scenario"]["studies"]["campaign"]["cases"]
    assert [row["value"] for row in cases] == [0.001, 0.001, 0, 0]
    assert [event["step"] for event in cases[2]["events"]] == [1, 2]
    assert cases[2]["events"][-1]["cause"] == "latched trip from bond0.previous_broken"
    assert len(cases[3]["injections"]) == 2


def test_mode_coverage_across_faults(study):
    pytest.importorskip("mujoco")
    spec = dict(
        dt_s=0.0001,
        steps=4,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        joints=[dict(part="solid_1", kind="slide", axis="Y", effort=0.001)],
    )
    sweep = dict(
        source="synthetic",
        observe=["mechanism", "history", 3, "drive", 0],
        fault_scan=dict(families=["power_loss"], max_faults=1, onsets=[0, 2]),
    )
    modes = dict(
        source="synthetic",
        predicates=dict(
            moving=dict(
                path=["mechanism", "velocity", 0], op="gt", value=0, unit="m/s"
            ),
            off=dict(path=["mechanism", "drive", 0], op="eq", value=0, unit="N"),
        ),
        forbidden={"unpowered travel": dict(moving=True, off=True)},
    )
    r = study(
        materials=dict(solid_1=MATERIAL), mechanism=spec, campaign=sweep, modes=modes
    )
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    assert out["modes"]["unobserved_combinations"] == 2
    coverage = out["campaign"]["mode_coverage"]
    assert coverage["complete"] and coverage["unobserved_combinations"] == 0
    assert [
        row["cases"] for row in coverage["visited"] if all(row["state"].values())
    ] == [[2]]
    assert any(f.get("state") == "unpowered travel" for f in r["findings"])


def test_as_built_geometry(study):
    spec = dict(
        source="synthetic",
        adjustments={"solid_1": dict(faces_mm={"X+": 1}, offset_mm=[0.5, 0, 0])},
        clearances=[dict(parts=["solid_1", "solid_2"], minimum_mm=0.6)],
    )
    r = study(fit=spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert r["scenario"]["studies"]["fit"]["minimum_gap_mm"] == pytest.approx(0.5)
    spec["adjustments"]["solid_2"] = dict(
        datum_mm=[4, 0, 0], rotation_deg=[0, 0, 45], offset_mm=[-0.2, 0, 0]
    )
    r = study(fit=spec)
    assert r["scenario"]["studies"]["fit"]["largest_overlap_mm3"] > 0
    assert any(f["check"] == "as-built fit" for f in r["findings"])
    spec["adjustments"]["solid_1"]["faces_mm"]["X+"] = -2
    assert study(fit=spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_thermal_fit(study):
    spec = dict(
        source="synthetic",
        adjustments={
            "solid_1": dict(datum_mm=[-1, 0, 0], thermal=dict(reference_C=20, step=2))
        },
    )
    r = study(
        fit=spec,
        materials={"solid_1": dict(MATERIAL, expansion_per_K=0.01)},
        heat=dict(
            dt_s=0.1,
            steps=2,
            ambient_C=20,
            source="synthetic",
            links=[],
            nodes={"solid_1": dict(initial_C=20, capacity_J_K=1, loss_W_K=0, watts=50)},
        ),
    )
    assert "fit" in r["scenario"]["studies"], r["gate"]["failures"]
    assert r["scenario"]["studies"]["fit"]["minimum_gap_mm"] == pytest.approx(
        1.8, rel=0.001
    )


def test_multi_metric_fit_envelopes(study):
    fit = dict(source="synthetic", adjustments={"solid_1": dict(faces_mm={"X+": 0})})
    campaign = dict(
        source="synthetic",
        observe=["fit", "minimum_gap_mm"],
        axes=[
            dict(
                path=["fit", "adjustments", "solid_1", "faces_mm", "X+"],
                values=[0, 1, 1.5],
                weights=[1, 2, 1],
            )
        ],
        metrics=dict(
            gap=dict(observe=["fit", "minimum_gap_mm"], unit="mm", minimum=0.75),
            overlap=dict(observe=["fit", "largest_overlap_mm3"], unit="mm³"),
        ),
    )
    r = study(fit=fit, campaign=campaign)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]["campaign"]["envelopes"]
    assert out["gap"]["observed"] == pytest.approx([0.5, 2])
    assert out["gap"]["mean"] == pytest.approx(1.125)
    assert out["gap"]["low_cases"] == [2]
    assert out["overlap"]["high_cases"] == [0, 1, 2]
    assert r["results"]["uncertainty"]["sampled_metrics"]["outputs"] == out
    campaign["metrics"]["gap"]["observe"] = ["fit", "missing"]
    r = study(fit=fit, campaign=campaign)
    assert r["gate"]["verdict"] == "ERROR"
    sweep = r["scenario"]["studies"]["campaign"]
    assert not sweep["complete"] and not sweep["envelopes"]
    assert "distribution" not in sweep


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_component_inference(study):
    pytest.importorskip("mujoco")
    spec = motor_inputs()
    mech = spec["mechanism"]
    motor = mech.pop("joints")[0]
    motor.pop("part")
    motor["feed"] = mech.pop("motor_interface")
    mech.update(from_components=True, refine=True)
    spec["materials"]["solid_2"] = MATERIAL
    ports = {}
    for part, role, other in (("solid_1", "in", "out"), ("solid_2", "out", "in")):
        ports[part] = dict(
            source="synthetic",
            ports=dict(
                feed=dict(domain="electrical", role=role),
                mount=dict(domain="mechanical", role=other, rigid=True),
            ),
        )
    ports["solid_1"]["motor"] = motor
    spec["interfaces"].update(components=ports, physical={})
    for key in ("simulation", "agent"):
        spec["interfaces"][key] = dict(
            feed=["solid_2", "solid_1", "electrical"],
            mount=["solid_1", "solid_2", "mechanical"],
        )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    poses = r["results"]["frames"][-1]["poses"]
    assert poses["solid_1"][1][3] == poses["solid_2"][1][3] > 0
    assert "samples" in r["scenario"]["refinement"]
    ports["solid_2"]["ports"]["feed"]["role"] = "in"
    r = study(**spec)
    assert (
        r["gate"]["verdict"] == "FAIL" and "mechanism" not in r["scenario"]["studies"]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_pressure_feedback(study):
    pytest.importorskip("mujoco")
    gas = dict(
        joint="solid_1",
        area_m2=1e-6,
        initial_m3=1e-9,
        initial_Pa=1000,
        outside_Pa=0,
        source="synthetic",
    )
    spec = dict(
        dt_s=0.0001,
        steps=6,
        gravity_m_s2=[0, 0, 0],
        friction=0,
        joints=[dict(part="solid_1", kind="slide", axis="Y")],
        piston=gas,
    )

    def simulate():
        r = study(materials=dict(solid_1=MATERIAL), mechanism=spec)
        assert "mechanism" in r["scenario"]["studies"], r["gate"]["failures"]
        return r["scenario"]["studies"]["mechanism"]["history"]

    rows = simulate()
    assert rows[-1]["q"][0] > 0
    assert rows[-1]["piston"]["pressure_Pa"] < 1000
    for row in rows:
        gas_state = row["piston"]
        assert gas_state["volume_m3"] * gas_state["pressure_Pa"] == pytest.approx(
            1e-6, rel=1e-6
        )
    gas["pump_m3_s"] = 1e-6
    pumped = simulate()
    assert pumped[-1]["q"][0] < rows[-1]["q"][0]
    gas["pump_off_step"] = 0
    assert simulate()[-1]["q"] == pytest.approx(rows[-1]["q"])


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_dry_friction_heat(study):
    pytest.importorskip("mujoco")
    spec = dict(
        clock=dict(dt_s=0.0001, steps=10),
        materials={"solid_1": MATERIAL},
        mechanism=dict(
            gravity_m_s2=[0, 0, 0],
            friction=0,
            joints=[
                dict(
                    part="solid_1",
                    kind="slide",
                    axis="Y",
                    frictionloss=0.001,
                    effort=0.003,
                )
            ],
        ),
        heat=dict(
            source="synthetic",
            ambient_C=20,
            links=[],
            nodes={
                "solid_1": dict(
                    initial_C=20, capacity_J_K=1e-6, loss_W_K=0, dry_friction_heat=True
                )
            },
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    rows = out["mechanism"]["history"]
    power = [row["joints"]["solid_1"]["dry_friction_W"] for row in rows]
    assert max(power) > 0 and min(power) == 0
    energy = sum((a + b) * 0.00005 for a, b in zip(power, power[1:]))
    assert (out["heat"]["history"][-1]["solid_1"] - 20) * 1e-6 == pytest.approx(
        energy, rel=0.01
    )
    del spec["mechanism"]["joints"][0]["frictionloss"]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def test_trusted_fmu_exchange(study, tmp_path, monkeypatch):
    from src.sim.fmi import library

    monkeypatch.setattr(library, "STORE", tmp_path)
    fmi = dict(
        max_iterations=12,
        tolerances={"Heat.rise": 1e-10, "Spring.force": 1e-10},
        signals=dict(
            source="synthetic",
            blocks={},
            routes={"Heat.force": "Spring.force", "Spring.rise": "Heat.rise"},
        ),
    )
    clock = dict(dt_s=0.0001, steps=4)
    baseline = study(fmi=fmi, clock=clock)
    fmi["models"] = {}
    for name in ("Heat", "Spring"):
        raw = (
            tmp_path / baseline["run_id"] / "routed-fmi" / (name + ".fmu")
        ).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        fmi["models"][name] = dict(sha256=digest, source="local regression build")
        (tmp_path / (digest + ".fmu")).write_bytes(raw)
    r = study(fmi=fmi, clock=clock)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    assert (
        r["scenario"]["studies"]["fmi"]["history"]
        == baseline["scenario"]["studies"]["fmi"]["history"]
    )
    (tmp_path / (digest + ".fmu")).write_bytes(b"modified")
    assert study(fmi=fmi, clock=clock)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_pid_message_refinement(study):
    pytest.importorskip("mujoco")
    spec = encoder_spec()
    spec["mechanism"]["refine"] = True
    blocks = spec["mechanism"]["signals"]["blocks"]
    blocks.update(
        wire=dict(
            kind="link",
            input="encoder",
            period_steps=2,
            delay_steps=1,
            initial=0,
            drop_steps=[2],
        ),
        driver=dict(
            kind="pid",
            input="wire",
            setpoint=0.001,
            unit="m",
            output_unit="V",
            kp=1000,
            ki=1,
            kd=0,
            maximum=4,
            period_steps=2,
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    child = json.loads(Path(r["scenario"]["refinement"]["manifest"]).read_text())
    for record in (r, child):
        (event,) = record["scenario"]["studies"]["mechanism"]["events"]
        assert event["time_s"] == 0.0002 and event["cause"] == "wire message dropped"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
@pytest.mark.parametrize(
    "example,expected", [("components", "REVIEW_REQUIRED"), ("pwm", "FAIL")]
)
def test_slide_feedback_examples(tmp_path, example, expected):
    pytest.importorskip("mujoco")
    manifest, gate = run(
        "docs/examples/slide.step",
        tmp_path,
        contract="generic",
        scenario=f"docs/examples/{example}.json",
    )
    report = json.loads(manifest.read_text())
    validate(report)
    assert gate["verdict"] == expected, gate["failures"]
    assert report["scenario"]["studies"]["mechanism"]["history"]
    if example == "pwm":
        assert any(row["check"] == "operating mode" for row in report["findings"])


def test_moving_target_magnetizes_core(study):
    pytest.importorskip("magpylib_material_response")
    pytest.importorskip("mujoco")
    core = dict(
        part="solid_1",
        cells=[2, 2, 2],
        source="synthetic",
        target_feedback=True,
        bh=[[0, 0], [100, 0.02], [10000, 0.04], [100000, 0.16]],
    )
    field = dict(
        center_mm=[0, 0, -2],
        diameter_mm=6,
        current_A=0,
        probes_mm=[[0, 0, 2]],
        core=core,
        target=dict(part="solid_2", polarization_T=[1, 0, 0], mesh=64, epsilon_m=1e-8),
    )

    def solve():
        return study(
            materials={"solid_2": MATERIAL},
            clock=dict(dt_s=0.0001, steps=4),
            magnetic=field,
            mechanism=dict(
                gravity_m_s2=[0, 0, 0],
                friction=0,
                power_loss_step=2,
                joints=[dict(part="solid_2", kind="slide", axis="X")],
            ),
        )

    r = solve()
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    rows = out["mechanism"]["history"]
    assert out["magnetic"]["core_peak_T"] == 0
    assert rows[-1]["q"][0] < 0
    assert (
        rows[-1]["coupled_field"]["core_peak_T"]
        > rows[0]["coupled_field"]["core_peak_T"]
        > 0
    )
    assert all(row["magnetic_N_Nm"][0] < 0 for row in rows)
    field["current_A"] = 1
    core["max_T"] = 0.0001
    r = solve()
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert any(f["check"] == "spatial core flux" for f in r["findings"])
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert [row["coupled_field"]["ampere_turns"][0] for row in rows] == [1, 1, 0, 0, 0]
    assert rows[-1]["magnetic_N_Nm"][0] < 0
    assert study(magnetic=field)["gate"]["verdict"] == "ERROR"


def spatial_inputs():
    spec = motor_inputs()
    spec["mechanism"]["joints"][0].update(axis="Z", per_amp="magnetic")
    spec["magnetic"] = dict(
        coils=[dict(center_mm=[0, 0, -4], diameter_mm=10, turns=100)],
        probes_mm=[[0, 0, -2], [2, 0, -2]],
        target=dict(part="solid_1", polarization_T=[0, 0, 1], mesh=64, epsilon_m=1e-8),
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_spatial_winding_generation(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = spatial_inputs()
    spec["circuit"]["voltage_V"] = 0
    spec["mechanism"].update(gravity_m_s2=[0, 0, 10], power_loss_step=4)
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert rows[0]["electrical"]["current_A"] == 0
    for row in rows[1:4]:
        e = row["electrical"]
        assert e["induced_V"] == pytest.approx(e["back_emf_V"])
        assert e["current_A"] == pytest.approx(-e["induced_V"] / 4)
        assert e["converted_W"] < 0
        assert row["magnetic_N_Nm"][2] * row["velocity"][0] == pytest.approx(
            e["converted_W"]
        )
        assert row["drive"] == [0]
    assert rows[4]["electrical"]["induced_V"] != 0
    assert rows[4]["electrical"]["current_A"] == 0
    assert rows[-1]["magnetic_N_Nm"] == [0] * 6


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_spatial_winding_pwm_and_refinement(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = spatial_inputs()
    spec["mechanism"].update(
        inductive=dict(
            inductance_H=0.001, source="synthetic", period_steps=3, on_steps=2
        ),
        power_loss_step=4,
        refine=True,
        motor_interface="auto",
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert rows[0]["electrical"]["current_A"] == 0
    assert rows[4]["electrical"]["applied_V"] == 0
    assert rows[4]["electrical"]["current_A"] > 0
    assert rows[4]["magnetic_N_Nm"][2] != 0
    assert (
        rows[-1]["electrical"]["field_gain_SI"]
        != rows[0]["electrical"]["field_gain_SI"]
    )
    for row in rows:
        e = row["electrical"]
        assert row["coupled_field"]["ampere_turns"] == pytest.approx(
            [100 * e["current_A"]]
        )
        assert row["magnetic_N_Nm"][2] == pytest.approx(e["effort"])
        assert e["back_emf_V"] == pytest.approx(e["induced_V"])
    assert "induced_V" in r["scenario"]["refinement"]["samples"][-1]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_spatial_winding_offset_hinge(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = spatial_inputs()
    spec["mechanism"]["joints"][0].update(kind="hinge", axis="Y", pivot_mm=[-1, 0, 0])
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    first = rows[0]
    force = first["magnetic_N_Nm"]
    assert first["electrical"]["effort"] == pytest.approx(force[4] - 0.001 * force[2])
    assert rows[1]["electrical"]["induced_V"] > 0
    spec["magnetic"]["coils"][0]["current_A"] = 1
    assert study(**spec)["gate"]["verdict"] == "ERROR"
    del spec["magnetic"]["coils"][0]["current_A"]
    spec["magnetic"]["core"] = dict(part="solid_2")
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_shorted_ring_induction(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = spatial_inputs()
    ring = spec["magnetic"]["shorted_ring"] = dict(
        center_mm=[0, 0, -2],
        diameter_mm=6,
        resistance_ohm=0.01,
        inductance_H=1e-6,
        coupling=0.3,
        source="synthetic loop",
    )
    assert study(**spec)["gate"]["verdict"] == "ERROR"
    spec["mechanism"].update(
        inductive=dict(inductance_H=0.001, source="synthetic"), refine=True
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    first = rows[1]["electrical"]
    assert first["ring_current_A"] < 0 < first["current_A"]
    assert (
        first["ring_induced_V"] == 0
    )  # Initial motion is zero. Only transformer coupling.
    assert first["ring_previous_loss_W"] > 0
    assert "ring_current_A" in r["scenario"]["refinement"]["samples"][-1]
    for row in rows:
        e = row["electrical"]
        assert e["stored_J"] >= 0
        assert e["effort"] == pytest.approx(row["magnetic_N_Nm"][2])
        assert e["converted_W"] == pytest.approx(row["velocity"][0] * e["effort"])
    ring["coupling"] = 0
    spec["mechanism"]["refine"] = False
    r = study(**spec)
    uncoupled = r["scenario"]["studies"]["mechanism"]["history"]
    assert uncoupled[1]["electrical"]["ring_current_A"] == 0
    assert uncoupled[1]["electrical"]["current_A"] != pytest.approx(first["current_A"])
    spec["circuit"]["voltage_V"] = 0
    spec["mechanism"]["gravity_m_s2"] = [0, 0, 10]
    r = study(**spec)
    moving = r["scenario"]["studies"]["mechanism"]["history"]
    assert moving[2]["electrical"]["ring_effort"] < 0
    assert moving[2]["electrical"]["ring_previous_loss_W"] > 0
    ring["coupling"] = 1
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_ring_and_winding_heat_balance(study):
    import numpy as np

    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = spatial_inputs()
    spec["magnetic"]["shorted_ring"] = dict(
        center_mm=[0, 0, -2],
        diameter_mm=6,
        resistance_ohm=0.01,
        inductance_H=1e-6,
        coupling=0.3,
        source="synthetic loop",
    )
    spec["mechanism"].update(
        inductive=dict(
            inductance_H=0.001, source="synthetic", period_steps=2, on_steps=1
        )
    )
    node = dict(initial_C=0, capacity_J_K=0.001, loss_W_K=0)
    spec["heat"] = dict(
        dt_s=0.0001,
        steps=6,
        ambient_C=0,
        links=[],
        source="synthetic",
        nodes=dict(solid_1=dict(node, motor=True), solid_2=dict(node, ring_heat=True)),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    raw = out["mechanism"]["joule_history"]
    for part, key in [("solid_1", "winding_W"), ("solid_2", "ring_W")]:
        energy = np.trapezoid(raw[key], raw["time_s"])
        assert energy > 0
        assert out["heat"]["history"][-1][part] * 0.001 == pytest.approx(
            energy, rel=1e-4
        )
    spec["heat"]["nodes"]["solid_1"]["ring_heat"] = True
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def bridge_inputs():
    spec = motor_inputs()
    bridge = dict(
        source="synthetic",
        gate_V=5,
        threshold_V=1,
        beta_A_V2=3,
        junction_A=1e-12,
        drain_ohm=0.01,
        source_ohm=0.01,
        snubber_ohm=2,
        snubber_F=1e-7,
        energy_tolerance_J=1e-8,
        rise_s=2e-6,
        fall_s=1e-6,
        dead_s=1e-6,
        max_step_s=5e-7,
    )
    spec["mechanism"].update(
        inductive=dict(
            inductance_H=0.001,
            source="synthetic",
            period_steps=4,
            on_steps=2,
            bridge=bridge,
        ),
        power_loss_step=5,
        refine=True,
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_switching_bridge(study):
    pytest.importorskip("mujoco")
    spec = bridge_inputs()
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["mechanism"]
    trace = out["switching_history"]
    rows = [s["electrical"] for s in out["history"]]
    assert len(trace) > len(rows)
    assert 0 < rows[1]["previous_terminal_V"] < 4
    assert rows[1]["previous_driver_loss_W"] > 0
    assert rows[6]["previous_bus_W"] < 0
    assert rows[6]["previous_peak_vds_V"] > 4
    assert out["events"][0]["effect"] == "gates disabled, bus connected"
    assert all(min(row["AH_Vgs"], row["AL_Vgs"]) < 1 for row in trace)
    assert any(0 < row["AH_Vgs"] < 5 for row in trace)
    assert r["scenario"]["refinement"]["samples"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bridge_peak_limits_and_balance(study):
    pytest.importorskip("mujoco")
    spec = bridge_inputs()
    mech = spec["mechanism"]
    mech["refine"] = False
    bridge = mech["inductive"]["bridge"]
    bridge.update(max_vds_V=4.2, max_bus_A=0.2)
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    hits = [f for f in r["findings"] if f["check"] == "bridge limit"]
    assert any(h["device"] == "bus" for h in hits)
    assert any(h["device"] == "AH" and h["time_s"] > 5 * mech["dt_s"] for h in hits)
    del bridge["max_vds_V"], bridge["max_bus_A"]
    bridge["energy_tolerance_J"] = 1e-18
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR"
    assert any(f["check"] == "bridge energy" for f in r["findings"])
    assert len(r["scenario"]["studies"]["mechanism"]["history"]) == 7
    bridge["dead_s"] = mech["dt_s"]
    assert study(**spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bridge_reverse_and_heat(study):
    import numpy as np

    pytest.importorskip("mujoco")
    spec = bridge_inputs()
    spec["mechanism"]["refine"] = False
    spec["circuit"]["voltage_V"] = -4
    spec["heat"] = dict(
        dt_s=0.0001,
        steps=6,
        ambient_C=0,
        links=[],
        source="synthetic",
        nodes=dict(
            solid_2=dict(initial_C=0, capacity_J_K=0.001, loss_W_K=0, bridge_heat=True)
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    rows = out["mechanism"]["history"]
    assert rows[1]["electrical"]["previous_terminal_V"] < 0
    assert rows[1]["electrical"]["current_A"] < 0
    assert rows[-1]["electrical"]["previous_bus_W"] < 0
    raw = out["mechanism"]["joule_history"]
    energy = np.trapezoid(raw["bridge_W"], raw["time_s"])
    assert energy > 0
    assert out["heat"]["history"][-1]["solid_2"] * 0.001 == pytest.approx(
        energy, rel=1e-4
    )


def hysteresis_inputs():
    core = dict(
        nodes=[2, 0],
        turns=100,
        area_m2=0.0001,
        path_m=0.1,
        source="synthetic loop",
        hysteresis=dict(
            slope_span_A_m=1000,
            offset_A_m=100,
            saturation_T=0.2,
            smoothing_A_m=10,
            flux_tolerance_Wb=1e-7,
        ),
    )
    return dict(
        voltage_V=1,
        resistors=[[1, 2, 1]],
        waveform=[[0, -1], [0.02, 1], [0.04, -1]],
        steps=400,
        dt_s=0.0001,
        max_step_s=1e-5,
        cores=[core],
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_hysteresis_loop(study):
    spec = hysteresis_inputs()
    r = study(transient=spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["transient"]
    assert out["history"][0]["core0_T"] == pytest.approx(-0.2)
    assert out["history"][200]["core0_T"] == pytest.approx(0.2)
    import numpy as np

    raw = out["raw"]
    h, b = np.array(raw["core0_H_A_m"]), np.array(raw["core0_T"])
    assert h == pytest.approx(np.array(raw["core0_A"]) * 1000)
    half = int(np.argmax(h))
    # The synthetic linear branch has slope .4/1000 and a signed offset of 100 A/m.
    assert np.interp(0, h[:half], b[:half]) == pytest.approx(-0.04, abs=1e-5)
    assert np.interp(0, h[half:][::-1], b[half:][::-1]) == pytest.approx(0.04, abs=1e-5)
    audit = out["hysteresis"]["core0"]
    assert audit["path_work_J"] == pytest.approx(
        2 * 100 * 0.4 * 0.1 * 0.0001, rel=0.001
    )
    assert audit["peak_flux_residual_Wb"] < 1e-7
    assert any(p.endswith("xtradev.cm") for p in r["inputs"]["sha256"])
    spec["cores"][0]["max_T"] = 0.1
    assert study(transient=spec)["gate"]["verdict"] == "FAIL"
    del spec["cores"][0]["max_T"]
    spec["cores"][0]["hysteresis"]["flux_tolerance_Wb"] = 1e-12
    bad = study(transient=spec)
    assert bad["gate"]["verdict"] == "ERROR"
    assert any(f["check"] == "flux balance" for f in bad["findings"])
    spec["cores"][0]["hysteresis"]["offset_A_m"] = -1
    assert "transient" not in study(transient=spec)["scenario"]["studies"]


def nonlinear_inputs():
    spec = spatial_inputs()
    spec["mechanism"].update(
        steps=4, inductive=dict(inductance_H=0.001, source="synthetic")
    )
    spec["magnetic"]["core"] = dict(
        part="solid_2",
        cells=[2, 2, 2],
        source="synthetic",
        target_feedback=True,
        bh=[[0, 0], [100, 0.02], [10000, 0.04], [100000, 0.16]],
        winding_feedback=dict(
            probe_A=0.002, quadrature_order=6, flux_tolerance_Wb=1e-6
        ),
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_nonlinear_winding(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib_material_response")
    spec = nonlinear_inputs()
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["mechanism"]
    rows = out["history"]
    assert rows[-1]["electrical"]["induced_V"] != 0
    assert rows[0]["electrical"]["current_A"] == 0
    assert rows[0]["electrical"]["differential_H"] > 0.001
    assert all(
        row["electrical"]["effort"] == pytest.approx(row["magnetic_N_Nm"][2])
        for row in rows
    )
    import math

    for before, after in zip(rows, rows[1:]):
        e = before["electrical"]
        expected_voltage = e["applied_V"] - e["induced_V"]
        expected = expected_voltage / 4 + (
            e["current_A"] - expected_voltage / 4
        ) * math.exp(-4 * 0.0001 / e["differential_H"])
        assert after["electrical"]["current_A"] == pytest.approx(expected, rel=0.002)
        assert e["induced_V"] == e["back_emf_V"]
        assert "stored_J" not in e
    assert rows[-1]["electrical"]["core_increment_H"] != pytest.approx(
        rows[0]["electrical"]["core_increment_H"]
    )
    assert rows[-1]["coupled_field"]["ampere_turns"] == pytest.approx(
        [100 * rows[-1]["electrical"]["current_A"]]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_core_winding_reciprocity(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib_material_response")
    spec = nonlinear_inputs()
    spec["mechanism"]["steps"] = 1

    # Compare force slope and flux displacement slope from separate solves at zero current.
    def at(z):
        spec["mechanism"]["placement_mm"] = {"solid_1": [0, 0, z]}
        r = study(**spec)
        assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
        return r["scenario"]["studies"]["mechanism"]["history"][0]["electrical"]

    slope = (
        at(0.001)["external_linkage_Wb"] - at(-0.001)["external_linkage_Wb"]
    ) / 2e-6
    assert slope == pytest.approx(at(0)["field_gain_SI"], rel=0.01)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_core_winding_limits_and_shutdown(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib_material_response")
    spec = nonlinear_inputs()
    spec["mechanism"].update(power_loss_step=2, refine=True)
    spec["mechanism"]["joints"][0]["axis"] = "X"
    spec["magnetic"]["target"]["polarization_T"] = [1, 0, 0]
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert rows[0]["electrical"]["effort"] > 0
    assert (
        rows[2]["electrical"]["applied_V"] == 0
        and rows[2]["electrical"]["current_A"] > 0
    )
    assert rows[2]["coupled_field"]["ampere_turns"][0] > 0
    assert "flux_residual_Wb" in r["scenario"]["refinement"]["samples"][-1]
    core = spec["magnetic"]["core"]
    spec["mechanism"]["refine"] = False
    core["winding_feedback"]["flux_tolerance_Wb"] = 1e-14
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR"
    assert len(r["scenario"]["studies"]["mechanism"]["history"]) == 5
    assert any(f["check"] == "flux balance" for f in r["findings"])
    core["winding_feedback"]["quadrature_order"] = 0
    assert study(**spec)["gate"]["verdict"] == "ERROR"


def pulse_inputs():
    return dict(
        voltage_V=12,
        resistors=[[1, 2, 0.25]],
        steps=400,
        dt_s=5e-8,
        max_step_s=2e-9,
        device_test=dict(
            source="Synthetic inductive switching test",
            gate_V=6,
            gate_ohm=10,
            rise_s=2e-8,
            fall_s=2e-8,
            inductance_H=50e-6,
            pulses_s=[[1e-6, 9e-6], [12e-6, 14e-6]],
            mosfet=dict(
                threshold_V=2,
                beta_A_V2=3,
                drain_ohm=0.01,
                source_ohm=0.01,
                cjo_F=300e-12,
                cgs_F=1e-9,
                cgd_min_F=50e-12,
                cgd_max_F=500e-12,
                slope_per_V=0.5,
            ),
            breakdown=dict(
                voltage_V=30, reference_A=0.001, saturation_A=1e-12, series_ohm=0.1
            ),
            freewheel=dict(
                cjo_F=100e-12, transit_s=50e-9, saturation_A=1e-12, series_ohm=0.1
            ),
        ),
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_inductive_device_pulses(study):
    spec = pulse_inputs()
    r = study(transient=spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["transient"]
    assert out["device"]["positive_gate_charge_C"] > 0
    assert out["device"]["peak_recovery_A"] > 0
    assert out["device"]["peak_vds_V"] < 30
    assert max(out["raw"]["gate_A"]) > 0 > min(out["raw"]["gate_A"])
    device = spec["device_test"]
    device["max_recovery_A"] = out["device"]["peak_recovery_A"] / 2
    spec["max_step_s"] /= 2
    limited = study(transient=spec)
    assert limited["gate"]["verdict"] == "FAIL"
    assert any(
        f["check"] == "device limit" and "peak_recovery_A" in f["message"]
        for f in limited["findings"]
    )
    refined = limited["scenario"]["studies"]["transient"]["device"]
    for key in ("peak_recovery_A", "positive_gate_charge_C", "reverse_charge_C"):
        assert refined[key] == pytest.approx(out["device"][key], rel=0.01)
    device["freewheel"]["transit_s"] = 0
    fast = study(transient=spec)
    assert (
        fast["scenario"]["studies"]["transient"]["device"]["reverse_charge_C"]
        < refined["reverse_charge_C"]
    )


def test_pulse_input_checks(study):
    spec = pulse_inputs()
    device = spec["device_test"]
    device["gate_V"] = 100
    gate = study(transient=spec)["gate"]
    assert gate["verdict"] == "FAIL" and gate["checks_run"] == ["check_zero"]
    device["gate_V"] = 6
    device["pulses_s"][1][0] = device["pulses_s"][0][1]
    assert study(transient=spec)["gate"]["verdict"] == "ERROR"


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_inductive_turn_off(study):
    import numpy as np

    spec = pulse_inputs()
    device = spec["device_test"]
    del device["freewheel"]
    device["pulses_s"].pop()
    device["max_breakdown_J"] = 1e-6
    device["max_vds_V"] = 29
    r = study(transient=spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    out = r["scenario"]["studies"]["transient"]
    assert out["device"]["peak_vds_V"] > device["breakdown"]["voltage_V"]
    assert out["device"]["reverse_branch_J"] > device["max_breakdown_J"]
    assert sum(f["check"] == "device limit" for f in r["findings"]) == 2
    i = np.array(out["raw"]["load_A"])
    t = out["raw_time_s"]
    stored = 0.5 * device["inductance_H"] * (i[-1] ** 2 - i[0] ** 2)
    assert np.trapezoid(i * out["raw"]["drain_V"], t) == pytest.approx(
        np.trapezoid(i * (spec["voltage_V"] - spec["resistors"][0][2] * i), t) - stored,
        rel=0.001,
    )


def sleeve_inputs():
    spec = spatial_inputs()
    spec["mechanism"].update(
        inductive=dict(inductance_H=0.001, source="synthetic"), power_loss_step=3
    )
    spec["magnetic"]["eddy_sleeve"] = dict(
        center_mm=[0, 0, -2],
        inner_radius_mm=2.5,
        outer_radius_mm=3.5,
        height_mm=1,
        resistivity_ohm_m=1e-8,
        radial_cells=2,
        axial_cells=2,
        quadrature_order=6,
        tolerance_H=1e-10,
        max_step_s=2e-7,
        source="Synthetic sleeve",
    )
    return spec


def test_coaxial_flux_integral():
    import numpy as np
    from scipy.integrate import quad

    mag = pytest.importorskip("magpylib")
    from src.sim.eddy import coaxial

    loop = mag.current.Circle(diameter=0.010, current=1.0)
    for height in (0.001, 0.02):
        flux = quad(
            lambda r: 2 * np.pi * r * loop.getB([r, 0, height])[2],
            0,
            0.004,
            epsabs=0,
            epsrel=1e-10,
        )[0]
        assert coaxial(np.array([0.005]), np.array([0.004]), np.array([height]))[
            0
        ] == pytest.approx(flux, rel=1e-8, abs=0)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_eddy_sleeve(study):
    import numpy as np
    from scipy.linalg import expm

    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = sleeve_inputs()
    spec["heat"] = dict(
        dt_s=0.0001,
        steps=6,
        ambient_C=0,
        links=[],
        source="insulated",
        nodes=dict(
            solid_2=dict(initial_C=0, capacity_J_K=0.001, loss_W_K=0, ring_heat=True)
        ),
    )
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]
    grid = out["magnetic"]["eddy_sleeve"]
    matrix = np.array(grid["inductance_H"])
    resistance = np.diag([4, *grid["resistance_ohm"]])
    rows = out["mechanism"]["history"]
    # Independent constant-voltage RL solution before the magnet starts moving.
    final = np.array([1.0, 0, 0, 0, 0])
    expected = final - expm(-np.linalg.solve(matrix, resistance) * 0.0001) @ final
    first = rows[1]["electrical"]
    assert np.array([first["current_A"], *first["eddy_current_A"]]) == pytest.approx(
        expected, rel=1e-4
    )
    assert len(set(first["eddy_current_A"])) == 4
    for row in rows:
        e = row["electrical"]
        currents = np.array([e["current_A"], *e["eddy_current_A"]])
        assert e["stored_J"] == pytest.approx(0.5 * currents @ matrix @ currents)
        assert e["converted_W"] == pytest.approx(row["velocity"][0] * e["effort"])
        assert e["effort"] == pytest.approx(row["magnetic_N_Nm"][2])
        assert e["ring_previous_loss_W"] == pytest.approx(
            sum(e["eddy_previous_loss_W"])
        )
    assert rows[-1]["electrical"]["ring_previous_loss_W"] > 0
    trace = out["mechanism"]["joule_history"]
    heat = np.trapezoid(trace["ring_W"], trace["time_s"])
    assert heat > 0
    assert out["heat"]["history"][-1]["solid_2"] * 0.001 == pytest.approx(
        heat, rel=1e-4
    )


@pytest.mark.parametrize(
    "change,message",
    [
        (dict(tolerance_H=1e-25), "quadrature spread"),
        (dict(center_mm=[1, 0, 0]), "coaxial"),
        (
            dict(inner_radius_mm=4, outer_radius_mm=6, center_mm=[0, 0, -4]),
            "intersects",
        ),
        (dict(radial_cells=0), "grid sizes"),
    ],
)
def test_eddy_sleeve_invalid(study, change, message):
    pytest.importorskip("magpylib")
    spec = sleeve_inputs()
    spec["magnetic"]["eddy_sleeve"].update(change)
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR"
    assert message in str(r["gate"]["failures"])


def test_sleeve_subdivision_conserves_uniform_linkage():
    import numpy as np
    from src.sim.eddy import inductances

    def grid(n):
        width = 0.001 / n
        cells = [
            (0.0025 + (i + 0.5) * width, (j + 0.5) * width)
            for i in range(n)
            for j in range(n)
        ]
        matrix = inductances(cells, width, width, [(0.005, -0.001, 100)], 0.001, 12)
        return matrix[1:, 0].mean(), matrix[1:, 1:].mean()

    assert np.array(grid(1)) == pytest.approx(grid(2), rel=2e-5, abs=0)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_sleeve_bridge_and_limit(study):
    pytest.importorskip("mujoco")
    pytest.importorskip("magpylib")
    spec = sleeve_inputs()
    spec["mechanism"]["inductive"] = bridge_inputs()["mechanism"]["inductive"]
    spec["magnetic"]["eddy_sleeve"]["max_density_A_m2"] = 1
    spec["magnetic"]["eddy_sleeve"]["max_step_s"] = 5e-8
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert {f["cell"] for f in r["findings"] if f["check"] == "sleeve density"} == {
        1,
        2,
        3,
        4,
    }
    assert not any(f["check"] == "bridge energy" for f in r["findings"])
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert len(rows) == 7
    assert max(rows[1]["electrical"]["eddy_peak_density_A_m2"]) > 1
    spec["mechanism"]["inductive"]["inductance_H"] = 1e-14
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR" and "Non-passive" in str(
        r["gate"]["failures"]
    )


def electrothermal_inputs():
    spec = bridge_inputs()
    spec["mechanism"]["refine"] = False
    bridge = spec["mechanism"]["inductive"]["bridge"]
    bridge.update(
        gate_charge=dict(
            source="Synthetic effective input capacitance",
            gate_ohm=50,
            input_F=2e-9,
        ),
        junctions=dict(
            source="Synthetic linear device coefficients",
            ambient_C=25,
            reference_C=25,
            thermal_K_W=50,
            capacity_J_K=1e-5,
            resistance_per_K=0.004,
            threshold_V_K=-0.002,
            min_C=-20,
            max_C=125,
        ),
        max_step_s=5e-8,
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_electrothermal_bridge(study):
    pytest.importorskip("mujoco")
    spec = electrothermal_inputs()
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["mechanism"]
    trace = out["switching_history"]
    assert max(row["AH_gate_A"] for row in trace) > 0
    assert min(row["AH_gate_A"] for row in trace) < 0
    assert max(row["AH_junction_C"] for row in trace) > 25
    bridge = spec["mechanism"]["inductive"]["bridge"]
    rows = [row["electrical"] for row in out["history"]]
    assert rows[-1]["previous_gate_W"] < 0
    assert rows[1]["gate_stored_J"] == pytest.approx(
        bridge["gate_charge"]["input_F"] * bridge["gate_V"] ** 2
    )
    assert rows[-1]["gate_stored_J"] < rows[1]["gate_stored_J"]
    assert rows[-1]["junction_C"]["AH"] != rows[-1]["junction_C"]["BH"]
    for a, b in zip(rows, rows[1:]):
        change = b["gate_stored_J"] - a["gate_stored_J"]
        supplied = (b["previous_gate_W"] - b["previous_gate_loss_W"]) * spec[
            "mechanism"
        ]["dt_s"]
        assert abs(supplied - change) == pytest.approx(b["gate_residual_J"], abs=1e-18)
        assert b["energy_residual_J"] <= bridge["energy_tolerance_J"]
    del bridge["junctions"]
    fixed = study(**spec)
    assert fixed["gate"]["verdict"] == "REVIEW_REQUIRED", fixed["gate"]["failures"]
    cold = fixed["scenario"]["studies"]["mechanism"]["history"]
    assert cold[1]["electrical"]["current_A"] == pytest.approx(rows[1]["current_A"])
    assert cold[4]["electrical"]["current_A"] != pytest.approx(rows[4]["current_A"])


def test_junction_rc_response():
    import numpy as np
    from src.sim.bridge_state import junction_trace

    t = np.array([0.0, 1e-10, 0.02, 0.1, 3.0])
    # C=2, R=0.5 -> unit time constant. Linear heating from zero.
    ramp = junction_trace(t, 2 * t, 20.0, 20.0, 0.5, 2.0)
    assert ramp == pytest.approx(20 + t - 1 + np.exp(-t), abs=1e-12)
    cooling = junction_trace(t, np.zeros_like(t), 25.0, 20.0, 0.5, 2.0)
    assert cooling == pytest.approx(20 + 5 * np.exp(-t), abs=1e-12)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bridge_charge_continuity_and_limits(study):
    from math import exp, expm1

    pytest.importorskip("mujoco")
    spec = electrothermal_inputs()
    mech = spec["mechanism"]
    bridge = mech["inductive"]["bridge"]
    gate = bridge["gate_charge"]
    mech["steps"] = 2
    del mech["power_loss_step"]
    gate.update(input_F=2e-6, max_gate_A=0.01, max_abs_vgs_V=2)
    bridge["junctions"]["limit_C"] = 25.001
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    hits = [f for f in r["findings"] if f["check"] == "bridge limit"]
    for key in ("max_gate_A", "max_abs_vgs_V", "limit_C"):
        assert any(key in f["message"] and f["device"] == "AH" for f in hits)
    out = r["scenario"]["studies"]["mechanism"]
    tau = gate["gate_ohm"] * gate["input_F"]
    # Independent end-of-ramp solution followed by exponential settling.
    duration = bridge["rise_s"]
    fraction = -expm1(-duration / tau) * tau / duration
    remaining = 2 * mech["dt_s"] - duration - bridge["fall_s"] - bridge["dead_s"]
    expected = bridge["gate_V"] * (1 - fraction * exp(-remaining / tau))
    assert out["switching_history"][-1]["AH_Vgs"] == pytest.approx(expected)
    assert len(out["history"]) == 3


def test_bridge_gate_supply_veto(study):
    spec = electrothermal_inputs()
    spec["mechanism"]["inductive"]["bridge"]["gate_V"] = 100
    gate = study(**spec)["gate"]
    assert gate["verdict"] == "FAIL" and gate["checks_run"] == ["check_zero"]


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_bridge_model_range_and_resolution(study):
    pytest.importorskip("mujoco")
    spec = electrothermal_inputs()
    bridge = spec["mechanism"]["inductive"]["bridge"]
    bridge["max_step_s"] = 2e-7
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR" and "gate RC" in str(r["gate"]["failures"])
    del bridge["gate_charge"]
    bridge["junctions"]["max_C"] = 25.01
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR" and "outside sourced" in str(
        r["gate"]["failures"]
    )


def shared_sink_inputs():
    spec = electrothermal_inputs()
    spec["mechanism"]["inductive"]["bridge"]["junctions"]["shared_sink"] = dict(
        source="Synthetic common mount and direct thermal path",
        thermal_K_W=10,
        capacity_J_K=2e-5,
        energy_tolerance_J=1e-14,
        include_auxiliary=True,
        links=[{"from": "AH", "to": "AL", "thermal_K_W": 5}],
    )
    return spec


def test_shared_sink_reference():
    from types import SimpleNamespace
    import numpy as np
    from scipy.linalg import expm
    from src.sim.bridge_state import Junctions
    from src.sim.bridge import Bridge

    job = SimpleNamespace(gate={"limits": []}, findings=[])
    spec = shared_sink_inputs()["mechanism"]["inductive"]["bridge"]["junctions"]
    model = Junctions(job, spec, Bridge.devices)
    # Independent state-space solution under constant and ramped loads,
    # including integrated heat leaving the common node.
    times = np.array([0.0, 1e-10, 1e-6, 5e-5, 1e-4])
    loads = {name: np.zeros_like(times) for name in Bridge.devices}
    loads["AH"][:] = 1.0
    loads["BH"][:] = times * 2000
    aux = np.full_like(times, 0.2)
    traces, extra = model.observe(1, times, loads, aux)
    network = np.zeros((8, 8))
    # states AH, AL, BH, BL, sink, rejected heat, time, constant
    for i in range(4):
        network[i, i] = -1 / 50
        network[i, 4] = network[4, i] = 1 / 50
    network[4, 4] = -4 / 50 - 1 / 10
    network[:2, :2] += np.array([[-1, 1], [1, -1]]) / 5
    network[0, 7] = 1.0
    network[2, 6] = 2000
    network[4, 7] = 0.2
    network[:4] /= 1e-5
    network[4] /= 2e-5
    network[5, 4] = 1 / 10
    network[6, 7] = 1.0
    expected = np.array([expm(network * t)[:, -1] for t in times])
    for i, name in enumerate(Bridge.devices):
        assert traces[name] == pytest.approx(25 + expected[:, i], abs=1e-11)
    assert extra["sink_C"] == pytest.approx(25 + expected[:, 4], abs=1e-11)
    assert model.sink.summary["previous_rejected_J"] == pytest.approx(
        expected[-1, 5], abs=1e-15
    )
    assert extra["BL_to_sink_W"][-1] < 0 < extra["AH_to_AL_W"][-1]
    assert not job.findings
    # Carry every node into the cooling interval.
    cold = {k: np.zeros_like(times) for k in loads}
    end, readings = model.observe(2, times, cold, np.zeros_like(times))
    assert readings["sink_C"][0] == pytest.approx(extra["sink_C"][-1])
    assert end["AH"][0] == pytest.approx(traces["AH"][-1])
    assert model.sink.summary["previous_thermal_input_J"] == 0
    assert not job.findings


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_shared_sink_feedback(study):
    pytest.importorskip("mujoco")
    spec = shared_sink_inputs()
    sink = spec["mechanism"]["inductive"]["bridge"]["junctions"]["shared_sink"]
    sink["limit_C"] = 25.001
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert any(
        f["check"] == "bridge limit" and f["device"] == "sink" for f in r["findings"]
    )
    assert not any(f["check"] == "bridge thermal energy" for f in r["findings"])
    out = r["scenario"]["studies"]["mechanism"]
    rows = [row["electrical"] for row in out["history"]]
    assert len(rows) == 7 and rows[-1]["sink_C"] > 25
    assert max(x["AH_to_AL_W"] for x in out["switching_history"]) > 0
    for a, b in zip(rows, rows[1:]):
        assert b["previous_thermal_input_J"] == pytest.approx(
            b["previous_driver_loss_W"] * spec["mechanism"]["dt_s"], abs=1e-15
        )
        assert b["thermal_stored_J"] - a["thermal_stored_J"] == pytest.approx(
            b["previous_thermal_input_J"] - b["previous_rejected_J"],
            abs=sink["energy_tolerance_J"],
        )
    independent = study(**electrothermal_inputs())["scenario"]["studies"]["mechanism"][
        "history"
    ]
    assert rows[1]["current_A"] == pytest.approx(
        independent[1]["electrical"]["current_A"]
    )
    assert rows[-1]["current_A"] != pytest.approx(
        independent[-1]["electrical"]["current_A"]
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(capacity_J_K=0),
        dict(include_auxiliary=1),
        dict(links={}),
        dict(thermal_K_W=-1),
        dict(links=[{"from": "AH", "to": "XX", "thermal_K_W": 5}]),
        dict(
            links=[
                {"from": "AH", "to": "AL", "thermal_K_W": 5},
                {"from": "AL", "to": "AH", "thermal_K_W": 5},
            ]
        ),
    ],
)
def test_shared_sink_bad_paths(bad):
    from types import SimpleNamespace
    from src.sim.bridge_state import Junctions
    from src.sim.bridge import Bridge

    spec = shared_sink_inputs()["mechanism"]["inductive"]["bridge"]["junctions"]
    spec["shared_sink"].update(bad)
    with pytest.raises(ValueError):
        Junctions(SimpleNamespace(gate={"limits": []}), spec, Bridge.devices)


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_shared_sink_energy_gate(study):
    pytest.importorskip("mujoco")
    spec = shared_sink_inputs()
    sink = spec["mechanism"]["inductive"]["bridge"]["junctions"]["shared_sink"]
    sink.update(energy_tolerance_J=1e-30, include_auxiliary=False, links=[])
    r = study(**spec)
    assert r["gate"]["verdict"] == "ERROR"
    assert any(f["check"] == "bridge thermal energy" for f in r["findings"])
    rows = r["scenario"]["studies"]["mechanism"]["history"]
    assert len(rows) == 7
    first = rows[1]["electrical"]
    assert (
        first["previous_thermal_input_J"]
        < first["previous_driver_loss_W"] * spec["mechanism"]["dt_s"]
    )


def em_inputs():
    return dict(
        part="solid_1",
        source="Synthetic conductor",
        mesh_mm=0.8,
        order=1,
        frequency_Hz=10000,
        conductivity_S_m=1e6,
        mu_r=1,
        epsilon_r=1,
        surface_H_A_m=[0, 0, 100],
        volume_tolerance_rel=0.01,
        residual_tolerance=1e-8,
    )


def test_volume_maxwell(study):
    require_fields()
    r = study(electromagnetic=em_inputs())
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["electromagnetic"]
    assert out["eddy_total_W"] > 0


def require_fields():
    from importlib.util import find_spec

    if not find_spec("ngsolve"):
        pytest.skip("Optional NGSolve")


def field_heat():
    return dict(
        source="Synthetic film",
        conductivity_W_mK=2,
        ambient_C=20,
        film_W_m2K=5,
        power_tolerance_W=1e-10,
    )


def cell_loop():
    return dict(
        source="Synthetic uniaxial path",
        axis=[0, 0, 1],
        slope_span_A_m=100,
        offset_A_m=10,
        saturation_T=0.1,
        smoothing_A_m=1,
        steps_per_cycle=128,
        closure_T=1e-5,
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_volume_hysteresis(study):
    require_fields()
    spec = dict(em_inputs(), heat=field_heat(), hysteresis=cell_loop())
    r = study(electromagnetic=spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["electromagnetic"]
    assert out["heat"]["released_W"] == pytest.approx(out["total_W"])
    # Saturated symmetric path area approaches 4*offset*saturation.
    import numpy as np

    loop = out["hysteresis"]
    assert loop["total_W"] == pytest.approx(
        4 * 10 * 0.1 * 8e-9 * spec["frequency_Hz"], rel=0.01
    )
    assert np.ptp(np.array(loop["B_T"])[:, 30]) > 0
    assert max(loop["closure_T"]) <= spec["hysteresis"]["closure_T"]
    assert out["heat"]["peak_C"] > 20


def test_spherical_eddy_limit(tmp_path):
    require_fields()
    from build123d import Sphere
    from scipy.constants import mu_0
    import numpy as np

    path = tmp_path / "sphere.step"
    save_step(Sphere(1), path)
    spec = dict(
        em_inputs(),
        frequency_Hz=1000,
        volume_tolerance_rel=0.05,
        heat=field_heat(),
        max_loss_W=1e-14,
    )
    # Low induction limit. E=-dB/dt cross r / 2 and mean transverse r²=2R²/5.
    r = 0.001
    expected = (
        spec["conductivity_S_m"]
        * (2 * np.pi * 1000 * mu_0 * 100) ** 2
        * (4 * np.pi * r**3 / 3)
        * r**2
        / 20
    )
    errors = []
    for size in [0.25, 0.15]:
        spec["mesh_mm"] = size
        config = tmp_path / "em.json"
        config.write_text(
            json.dumps(
                dict(
                    version=1,
                    model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    electromagnetic=spec,
                )
            )
        )
        report, gate = run(path, tmp_path, contract="generic", scenario=config)
        record = json.loads(report.read_text())
        validate(record)
        assert gate["verdict"] == "FAIL", gate["failures"]
        assert any(f["check"] == "electromagnetic limit" for f in record["findings"])
        out = record["scenario"]["studies"]["electromagnetic"]
        errors.append(abs(out["eddy_total_W"] / expected - 1))
    assert errors[1] < errors[0] and errors[1] < 0.05, errors


def die_inputs():
    spec = shared_sink_inputs()
    spec["mechanism"]["inductive"]["bridge"]["junctions"]["die"] = dict(
        source="Synthetic die with graded source",
        part="solid_2",
        mesh_mm=1,
        volume_tolerance_rel=0.01,
        conductivity_W_mK=0.3,
        source_axis="Z+",
        energy_tolerance_J=1e-14,
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_spatial_die(study):
    require_fields()
    pytest.importorskip("mujoco")
    import numpy as np

    spec = die_inputs()
    r = study(**spec)
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    out = r["scenario"]["studies"]["mechanism"]
    first = out["history"][1]["electrical"]
    z = np.array(out["die_mesh"]["xyz_mm"])[:, 2]
    temperatures = np.array(first["die_temperature_C"]["AH"])
    assert np.corrcoef(z, temperatures)[0, 1] > 0.8
    assert temperatures.min() < first["junction_C"]["AH"] < temperatures.max()
    assert first["sink_C"] > 25 and first["thermal_residual_J"] < 1e-14
    assert first["hottest_junction_C"] == pytest.approx(
        max(max(v) for v in first["die_temperature_C"].values())
    )
    assert (
        out["switching_history"][-1]["AH_active_C"]
        == out["history"][-1]["electrical"]["junction_C"]["AH"]
    )


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_die_limits_and_feedback(study):
    require_fields()
    pytest.importorskip("mujoco")
    spec = die_inputs()
    j = spec["mechanism"]["inductive"]["bridge"]["junctions"]
    del j["shared_sink"]
    j["limit_C"] = 25.001
    r = study(**spec)
    assert r["gate"]["verdict"] == "FAIL", r["gate"]["failures"]
    assert any(
        f["check"] == "bridge limit" and f["device"] == "AH" for f in r["findings"]
    )
    hot = r["scenario"]["studies"]["mechanism"]["history"]
    j["die"]["source_axis"] = "uniform"
    other = study(**spec)["scenario"]["studies"]["mechanism"]["history"]
    assert hot[1]["electrical"]["current_A"] == pytest.approx(
        other[1]["electrical"]["current_A"]
    )
    assert hot[-1]["electrical"]["current_A"] != pytest.approx(
        other[-1]["electrical"]["current_A"]
    )


def nonlinear_bridge_inputs():
    spec = bridge_inputs()
    mech = spec["mechanism"]
    mech.update(dt_s=1e-5, refine=False)
    b = mech["inductive"]["bridge"]
    b.update(
        max_step_s=1e-8,
        nonlinear=dict(
            source="Synthetic VDMOS bridge",
            gate_ohm=10,
            cgs_F=1e-9,
            cgd_min_F=50e-12,
            cgd_max_F=500e-12,
            slope_per_V=0.5,
            cjo_F=300e-12,
            diode=dict(
                saturation_A=1e-9, series_ohm=0.1, transit_s=50e-9, cjo_F=100e-12
            ),
            breakdown=dict(
                voltage_V=4.3, reference_A=0.001, saturation_A=1e-14, series_ohm=0.1
            ),
            feedback_rise_s=1e-7,
            replay_tolerance_A=1e-6,
        ),
    )
    return spec


@pytest.mark.skipif(
    not Path(".venv/physics/usr/bin/ngspice").exists(), reason="Optional ngspice"
)
def test_continuous_bridge(study):
    pytest.importorskip("mujoco")
    r = study(**nonlinear_bridge_inputs())
    assert r["gate"]["verdict"] == "REVIEW_REQUIRED", r["gate"]["failures"]
    import numpy as np

    out = r["scenario"]["studies"]["mechanism"]
    trace = out["switching_history"]
    assert np.all(np.diff([s["time_s"] for s in trace]) > 0)
    assert max(s["AL_diode_A"] for s in trace) > 0 > min(s["AL_diode_A"] for s in trace)
    assert max(s["AH_breakdown_W"] for s in trace) > 0
    assert max(abs(s["back_emf_V"]) for s in trace) > 0
    assert max(abs(s["AH_command_V"] - s["AH_Vgs"]) for s in trace) > 0
    last = out["history"][-1]["electrical"]
    assert not last["powered"] and last["current_A"] > 0
    assert last["replay_error_A"] < 1e-6 and last["breakdown_J"]["AH"] > 1e-7
    spec = nonlinear_bridge_inputs()
    device = spec["mechanism"]["inductive"]["bridge"]["nonlinear"]
    device.update(max_reverse_A=1e-4, max_breakdown_J=1e-7)
    device["diode"]["transit_s"] = 0
    fast = study(**spec)
    assert fast["gate"]["verdict"] == "FAIL", fast["gate"]["failures"]
    hits = [f for f in fast["findings"] if f["check"] == "bridge limit"]
    for key in ("max_reverse_A", "max_breakdown_J"):
        assert any(key in f["message"] for f in hits)
    other = fast["scenario"]["studies"]["mechanism"]["history"][-1]["electrical"]
    assert other["reverse_charge_C"]["AL"] < last["reverse_charge_C"]["AL"]
    spec = nonlinear_bridge_inputs()
    mech = spec["mechanism"]
    mech.update(steps=2)
    del mech["power_loss_step"]
    device = mech["inductive"]["bridge"]["nonlinear"]
    device["cgd_max_F"] = device["cgd_min_F"]
    linear = study(**spec)
    assert linear["gate"]["verdict"] == "REVIEW_REQUIRED", linear["gate"]["failures"]
    initial = out["history"][1]["electrical"]
    assert linear["scenario"]["studies"]["mechanism"]["history"][1]["electrical"][
        "current_A"
    ] != pytest.approx(initial["current_A"])


def test_field_thermal_limits(study):
    require_fields()
    spec = dict(
        em_inputs(), heat=dict(field_heat(), ambient_C=80, max_C=70), max_density_A_m2=1
    )
    report = study(electromagnetic=spec)
    assert report["gate"]["verdict"] == "FAIL"
    assert {"field temperature", "touch temperature", "electromagnetic limit"} <= {
        f["check"] for f in report["findings"]
    }
    spec["heat"]["touchable"] = False
    report = study(electromagnetic=spec)
    assert any(
        "electromagnetic touch" in str(item) for item in report["gate"]["skipped"]
    )
    assert "touch temperature" not in {f["check"] for f in report["findings"]}
    assert report["gate"]["verdict"] == "FAIL"


def test_unresolved_maxwell(study):
    require_fields()
    report = study(electromagnetic=dict(em_inputs(), residual_tolerance=1e-25))
    assert report["gate"]["verdict"] == "ERROR"
    assert "Unresolved Maxwell residual" in str(report["gate"]["failures"])


def test_maxwell_example_refinement(tmp_path):
    """Compare integrated loss separately from mesh-dependent cell peaks."""
    require_fields()
    spec = json.loads(Path("docs/examples/maxwell.json").read_text())

    def solve(mesh_mm, order):
        spec["electromagnetic"].update(mesh_mm=mesh_mm, order=order)
        config = tmp_path / f"maxwell-{mesh_mm}-{order}.json"
        config.write_text(json.dumps(spec))
        report, gate = run(
            "docs/examples/slide.step", tmp_path, contract="generic", scenario=config
        )
        record = json.loads(report.read_text())
        validate(record)
        assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
        return record["scenario"]["studies"]["electromagnetic"]

    settings = spec["electromagnetic"]
    example = solve(settings["mesh_mm"], settings["order"])
    coarse = solve(0.8, 3)
    lower = solve(0.45, 2)
    for result in (coarse, lower):
        assert result["eddy_total_W"] == pytest.approx(
            example["eddy_total_W"], rel=0.005
        )
    assert max(coarse["current_rms_A_m2"]) < max(example["current_rms_A_m2"])
