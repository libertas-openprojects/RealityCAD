import math

import pytest

from src.cad.features import side
from src.cad.kernel import load_step
from src.cad.project import Project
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


def draw(p, name, kind, a, b, plane="XY"):
    p.add(
        "sketch",
        name,
        plane=plane,
        points={"a": a, "b": b},
        entities=[dict(kind=kind, points=["a", "b"])],
    )


def block(recovery=None):
    p = Project(recovery=recovery)
    p.parameter("width", "10")
    draw(p, "base", "rectangle", [0, 0], ["width", 20])
    p.add("extrude", "pad", sketch="base", depth=5)
    return p


def test_transaction_and_export(tmp_path):
    recovery = tmp_path / "recovery.rcad"
    p = block(recovery)
    p.add("fillet", "round", body="pad", edges="Z+ X+", size=1)
    p.parameter("width", "30")
    assert side(p.model.solids["pad"], "X+").center().X == pytest.approx(30)
    assert Project.open(recovery).data == p.data
    original = p.data
    with pytest.raises(ValueError):
        p.parameter("width", 0)
    assert p.data == original
    p.undo()
    assert p.model.solids["pad"].volume == pytest.approx(1000)
    p.redo()
    assert p.data == original
    p.save(tmp_path / "part.rcad")
    q = Project.open(tmp_path / "part.rcad")
    q.export(tmp_path / "part.step")
    assert load_step(tmp_path / "part.step").volume == pytest.approx(
        p.model.shape().volume
    )
    q.undo()
    q.apply(dict(q.data, features=q.data["features"][:-1]))
    assert list(q.model.outputs) == ["pad"]


@pytest.mark.parametrize("kind", ["cut", "union", "intersect"])
def test_boolean(kind):
    p = block()
    draw(p, "circle", "circle", [5, 10], [7, 10])
    p.add("extrude", "pin", sketch="circle", depth=8)
    p.add(kind, "result", body="pad", tool="pin")
    assert p.model.shape().volume == pytest.approx(
        {
            "cut": 1000 - 20 * math.pi,
            "union": 1000 + 12 * math.pi,
            "intersect": 20 * math.pi,
        }[kind]
    )
    if kind == "union":
        with pytest.raises(ValueError, match="matches"):
            side(p.model.outputs["result"], "Z+")


def test_shell_chamfer():
    p = block()
    p.add("shell", "tray", body="pad", opening="Z+", thickness=1)
    assert p.model.shape().volume == pytest.approx(1000 - 8 * 18 * 4)
    p.undo()
    p.add("chamfer", "bevel", body="pad", edges="Z+", size=1)
    assert p.model.shape().volume < 1000
    assert not p.future


def test_revolve_loft_sweep():
    p = Project()
    draw(p, "section", "rectangle", [2, 0], [4, 5], "XZ")
    p.add("revolve", "tube", sketch="section", axis="Z", angle=360)
    assert p.model.shape().volume == pytest.approx(60 * math.pi)
    p = Project()
    draw(p, "start", "circle", [0, 0], [2, 0])
    draw(p, "path", "line", [0, 0], [0, 10], "XZ")
    p.add("sweep", "pipe", sketch="start", path="path")
    assert p.model.shape().volume == pytest.approx(40 * math.pi)
    p.undo()
    p.add("plane", "top", base="XY", offset=10)
    draw(p, "end", "circle", [0, 0], [3, 0], "top")
    p.add("loft", "cone", sections=["start", "end"])
    assert p.model.shape().volume == pytest.approx(190 * math.pi / 3)


def test_arc_and_construction():
    p = Project()
    p.add(
        "sketch",
        "s",
        plane="XY",
        points={"a": [0, 0], "b": [1, 1], "c": [2, 0]},
        entities=[
            dict(kind="arc", points=["a", "b", "c"]),
            dict(kind="line", points=["c", "a"]),
            dict(kind="line", points=["a", "b"], construction=True),
        ],
    )
    p.add("extrude", "half", sketch="s", depth=2)
    assert p.model.shape().volume == pytest.approx(math.pi)


def test_face_attached_features_follow_parameters():
    p = block()
    draw(p, "profile", "circle", [5, 10], [6, 10], "pad:Z+")
    p.add("extrude", "boss", sketch="profile", depth=2)
    p.add("union", "joined", body="pad", tool="boss")
    data = p.data
    data["features"][1]["depth"] = 12
    p.apply(data)
    assert p.model.solids["boss"].bounding_box().min.Z == pytest.approx(12)
    assert p.model.shape().volume == pytest.approx(2400 + math.pi * 2)
    with pytest.raises(ValueError, match="matches"):
        p.add("plane", "ambiguous", base="joined:Z+", offset=0)
    assert p.data == data


def test_invalid_edits_preserve_recovery(tmp_path):
    recovery = tmp_path / "recovery.rcad"
    p = block(recovery)
    before = recovery.read_bytes()
    for settings in (dict(depth=0), dict(draft=10), dict(sketch="absent")):
        data = p.data
        data["features"][-1].update(settings)
        with pytest.raises(ValueError):
            p.apply(data)
        assert recovery.read_bytes() == before
    p.recovery = tmp_path / "missing" / "autosave.rcad"
    with pytest.raises(OSError):
        p.parameter("width", "12")
    assert p.model.shape().volume == pytest.approx(1000)


def test_snapshot_interference_and_manifest(tmp_path):
    import json

    from src.gate.runner import run
    from src.gui.worker import preview
    from src.provenance.manifest import validate

    p = block()
    draw(p, "cylinder", "circle", [5, 10], [7, 10])
    p.add("extrude", "plug", sketch="cylinder", depth=8)
    for name, expected in [("interference", "FAIL"), ("united", "PASS")]:
        if name == "united":
            p.add("union", "joined", body="pad", tool="plug")
        path = tmp_path / f"{name}.step"
        p.export(path)
        view = preview(path, tmp_path)
        assert len(view["parts"]) == len(p.model.outputs)
        validate(json.loads((tmp_path / (view["preview"] + ".json")).read_text()))
        report, gate = run(path, tmp_path, contract="generic")
        record = json.loads(report.read_text())
        validate(record)
        assert gate["verdict"] == expected
        if expected == "FAIL":
            assert any(f["check"] == "interference" for f in record["findings"])


def test_persistent_picks_and_cache():
    from src.cad.topology import pick

    p = block()
    for kind in ("face", "edge", "vertex"):
        ref = pick(p.model.solids["pad"], kind, [[9.99, 19.98, 12], [0, 0, -1]], 0.1)
        p.add("anchor", kind, body="pad", reference=ref)
    p.add("fillet", "rim", body="pad", edges="edge", size=1)
    p.parameter("width", 25)
    assert p.model.points["vertex"].X == pytest.approx(25)
    assert p.model.reference("face").origin.Z == pytest.approx(5)
    assert p.model.reused == 0
    p.parameter("unused", 1)
    assert p.model.reused == 6
    assert p.rollback("pad").shape().volume == pytest.approx(2500)
    p.toggle("rim")
    assert list(p.model.outputs) == ["pad"]
    p.toggle("rim")
    assert p.model.shape().volume < 2500
    data = p.data
    data["features"][2]["reference"]["center"] = [1, 1, 1]
    with pytest.raises(ValueError, match="Repair"):
        p.apply(data)


def test_step_reconstruction_and_pattern(tmp_path):
    from src.cad.imported import embed, reconstruct

    p = block()
    p.add("hole", "drill", body="pad", plane="pad:Z+", x=5, y=3, diameter=2, depth=5)
    p.add("linear", "row", seed="drill", count=3, axis="Y", pitch=6)
    assert p.model.shape().volume == pytest.approx(1000 - 15 * math.pi)
    path = tmp_path / "holes.step"
    p.export(path)
    q = Project()
    q.add("imported", "Part", content=embed(path), index=1)
    reconstruct(q, "Part")
    assert len(q.model.tools) == 3
    assert q.model.shape().volume == pytest.approx(p.model.shape().volume)
    q.undo()
    assert q.data["features"][0]["kind"] == "imported"


def test_mirror_pocket_and_offset():
    from src.cad.topology import pick

    p = block()
    ref = pick(p.model.outputs["pad"], "face", [[5, 5, 20], [0, 0, -1]], 0.01)
    p.add("anchor", "top", body="pad", reference=ref)
    p.add("offsetFace", "lift", body="pad", face="top", distance=2)
    assert p.model.shape().volume == pytest.approx(1400)
    draw(p, "section", "rectangle", [1, 1], [3, 3], "lift:Z+")
    p.add("pocket", "recess", sketch="section", body="lift", depth=2)
    p.add("plane", "middle", base="YZ", offset=5)
    p.add("mirror", "pair", seed="recess", plane="middle")
    assert p.model.shape().volume == pytest.approx(1384)


def test_study_binding_and_invalidation(tmp_path):
    import json

    from src.cad.studies import attach, execute, revision
    from src.provenance.manifest import validate

    p = block()
    attach(
        p,
        "mass",
        dict(
            version=1,
            materials={
                "solid_1": dict(name="example", source="synthetic", density_kg_m3=1000)
            },
        ),
    )

    def run():
        path, gate = execute(p, "mass", tmp_path)
        r = json.loads(path.read_text())
        validate(r)
        assert any(k.endswith(".rcad") for k in r["inputs"]["sha256"])
        return gate, r

    before = revision(p.data)
    gate, r = run()
    assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
    mass = r["scenario"]["studies"]["materials"]["solid_1"]["mass_kg"]
    p.parameter("width", 20)
    assert revision(p.data) != before
    assert run()[1]["scenario"]["studies"]["materials"]["solid_1"][
        "mass_kg"
    ] == pytest.approx(2 * mass)
    p.add("fillet", "round", body="pad", edges="Z+", size=0.2)
    gate, _ = run()
    assert gate["verdict"] == "ERROR" and "identities changed" in str(gate["failures"])


@pytest.mark.skipif(
    not __import__("pathlib").Path("m2-assets/ccx/bin/CalculiX").exists(),
    reason="Optional CalculiX",
)
def test_bound_faces_regenerate(tmp_path):
    import json

    from src.cad.studies import attach, execute
    from src.cad.topology import pick
    from src.provenance.manifest import validate

    p = Project()
    p.parameter("length", 2)
    p.add("stock", "bar", origin=[0, 0, 0], size=["length", 2, 2])
    for name, x, direction in [("root", -1, 1), ("tip", 10, -1)]:
        ref = pick(p.model.solids["bar"], "face", [[x, 1, 1], [direction, 0, 0]], 0.01)
        p.add("anchor", name, body="bar", reference=ref)
    mat = dict(
        name="synthetic",
        source="unit test",
        density_kg_m3=1000,
        E_MPa=1000,
        nu=0,
        allowable_MPa=2,
    )
    attach(
        p,
        "load",
        dict(
            version=1,
            materials={"solid_1": mat},
            part=dict(
                part="solid_1",
                fixed="@root",
                loaded="@tip",
                mesh_mm=0.8,
                pressure_MPa=1,
            ),
        ),
    )
    for length in (2, 4):
        p.parameter("length", length)
        path, gate = execute(p, "load", tmp_path)
        report = json.loads(path.read_text())
        validate(report)
        assert gate["verdict"] == "REVIEW_REQUIRED", gate["failures"]
        assert report["scenario"]["studies"]["part"][
            "max_displacement_mm"
        ] == pytest.approx(length * 0.001)


def test_kernel_history_tracks_modified_but_not_split_faces():
    from src.cad.topology import pick

    p = block()
    ref = pick(p.model.outputs["pad"], "face", [[5, 10, 20], [0, 0, -1]], 0.01)
    p.add("anchor", "top", body="pad", reference=ref)
    p.add("hole", "drill", body="pad", plane="top", x=5, y=4, diameter=2, depth=5)
    assert p.model.anchor("top", "drill", "face").area == pytest.approx(200 - math.pi)
    p.add("fillet", "round", body="drill", edges="Z+ X+", size=1)
    assert p.model.anchor("top", "round", "face").area == pytest.approx(180 - math.pi)
    p.add("stock", "groove", origin=[-1, 8, 4], size=[12, 2, 2])
    p.add("cut", "split", body="round", tool="groove")
    with pytest.raises(ValueError, match="split"):
        p.model.anchor("top", "split", "face")
    assert p.rollback("pad").tracked["pad"] == {}


def test_direct_end_and_bore():
    from src.cad.topology import pick

    p = block()
    ref = pick(p.model.outputs["pad"], "face", [[5, 10, 20], [0, 0, -1]], 0.01)
    p.add("anchor", "top", body="pad", reference=ref)
    p.add("plane", "newEnd", base="XY", offset=8)
    p.add("replaceFace", "tall", body="pad", face="top", plane="newEnd")
    assert p.model.shape().volume == pytest.approx(1600)
    p.undo()
    p.add("rotateFace", "tilted", body="pad", face="top", axis="X", angle=5)
    assert p.model.shape().volume > 1000
    p.undo()
    p.add("hole", "drill", body="pad", plane="top", x=5, y=4, diameter=2, depth=5)
    ref = pick(p.model.outputs["drill"], "face", [[5, 4, 2], [1, 0, 0]], 0.01)
    p.add("anchor", "bore", body="drill", reference=ref)
    p.add("removeCylinder", "filled", body="drill", face="bore")
    assert p.model.shape().volume == pytest.approx(1000)


def test_projected_edge_and_datum_pattern():
    from src.cad.topology import pick

    p = block()
    edge = pick(p.model.solids["pad"], "edge", [[4, 19.99, 10], [0, 0, -1]], 0.03)
    p.add("anchor", "rim", body="pad", reference=edge)
    p.add("point", "basePoint", xyz=[5, 10, 5])
    p.add("point", "axisEnd", xyz=[5, 10, 10])
    p.add("point", "right", xyz=[6, 10, 5])
    p.add("axis", "spin", start="basePoint", end="axisEnd")
    p.add("frame", "centre", origin="basePoint", axis="spin", xpoint="right")
    p.add(
        "sketch",
        "guides",
        plane="centre",
        points={},
        projections={"a": "rim.start", "b": "rim.end"},
        entities=[dict(kind="line", points=["a", "b"], construction=True)],
    )
    p.add("hole", "feature", body="pad", plane="centre", diameter=1, x=2, y=0, depth=5)
    p.add("circular", "array", seed="feature", axis="spin", angle=90, count=4)
    assert p.model.shape().volume == pytest.approx(1000 - 5 * math.pi)
    p.parameter("width", 15)
    assert p.model.sketches["guides"].curves[0].length == pytest.approx(15)


def test_study_rejects_recycled_names_and_broken_documents(tmp_path):
    import json

    from src.cad.studies import attach, execute
    from src.provenance.manifest import validate

    p = block()
    attach(p, "check", dict(version=1, static=True))
    data = p.data
    data["features"].pop()
    p.apply(data)
    p.add("extrude", "pad", sketch="base", depth=5)
    broken = tmp_path / "broken.rcad"
    broken.write_text("{")
    for source in (p, broken):
        report, gate = execute(source, "check", tmp_path)
        validate(json.loads(report.read_text()))
        assert gate["verdict"] == "ERROR" and "interference" not in gate["checks_run"]


def test_pattern_reuses_boolean_tool():
    p = block()
    p.add("stock", "boss", origin=[2, 2, 5], size=[1, 1, 1])
    p.add("union", "joined", body="pad", tool="boss")
    p.add("linear", "array", seed="joined", axis="Y", count=4, pitch=4)
    assert p.model.shape().volume == pytest.approx(1004)
    data = p.data
    data["features"][-1]["pitch"] = 0
    with pytest.raises(ValueError, match="no effect"):
        p.apply(data)


def test_pattern_repair_and_dependencies():
    from src.cad import topology, history

    p = block()
    p.parameter("count", 3)
    p.add("hole", "hole", body="pad", plane="pad:Z+", x=4, y=3, diameter=2, depth=5)
    p.add("linear", "row", seed="hole", axis="Y", count="count", pitch=5)
    wall = next(
        f for f in p.model.solids["row"].faces() if f.geom_type.name == "CYLINDER"
    )
    p.add(
        "anchor",
        "wall",
        body="row",
        reference=topology.signature(p.model.solids["row"], "face", wall),
    )
    assert history.affected(history.graph(p.data, p.model), "$width") == [
        "base",
        "pad",
        "hole",
        "row",
        "wall",
    ]
    with pytest.raises(ValueError, match="Repair"):
        p.parameter("count", 2)
    assert p.data["parameters"]["count"] == 3


def test_sketch_feedback_and_relations():
    points = dict(a=[-4, 0], b=[4, 0], c=[0, 3], r=[0, 6], d=[0, 1], e=[0, 2], f=[2, 2])
    s = dict(
        points=points,
        free=["f"],
        constraints=[
            dict(kind="tangent", points=list("abcr")),
            dict(kind="symmetry", points=list("abde")),
            dict(kind="concentric", points=list("cf")),
            dict(kind="horizontal", points=list("cf")),
        ],
    )
    info = {}
    pts, dof = solve(s, Parameters({}), info)
    assert pts["f"] == pytest.approx((0, 3)) and dof == 0
    assert 3 in info["redundant"] and not info["moving"]
    s["constraints"].pop(2)
    assert solve(s, Parameters({}), info)[1] == 1 and info["moving"] == {"f"}
    points["c"] = [0, 4]
    with pytest.raises(ValueError, match="tangent"):
        solve(s, Parameters({}))


def test_circle_projection():
    from src.cad.topology import signature

    p = block()
    p.parameter("dia", 2)
    p.add("hole", "hole", body="pad", plane="pad:Z+", x=3, y=4, diameter="dia", depth=5)
    body = p.model.outputs["hole"]
    edge = next(e for e in body.edges() if e.geom_type.name == "CIRCLE")
    p.add("anchor", "ring", body="hole", reference=signature(body, "edge", edge))
    p.add(
        "sketch",
        "traced",
        plane="XY",
        points={},
        entities=[dict(kind="circle", points=["c", "r"], construction=True)],
        projections=dict(c="ring.centre", r="ring.rim"),
    )
    p.parameter("dia", 4)
    assert p.model.sketches["traced"].curves[0].radius == pytest.approx(2)
    data = p.data
    data["features"][-1]["plane"] = "XZ"
    with pytest.raises(ValueError, match="Oblique"):
        p.apply(data)


def test_branch_replay_matches_clean_rebuild(tmp_path):
    p = block()
    p.add("stock", "other", origin=[80, 0, 0], size=[20, 20, 10])
    p.add(
        "hole",
        "drill",
        body="other",
        plane="other:Z+",
        x=90,
        y=10,
        diameter=3,
        depth=10,
    )
    p.parameter("width", 15)
    assert p.model.reused == 2
    fresh = Project(p.data)
    assert list(p.model.outputs) == list(fresh.model.outputs) == ["pad", "drill"]
    for key, body in p.model.outputs.items():
        new = fresh.model.outputs[key]
        assert not body.cut(new).solids() and not new.cut(body).solids()
    p.export(tmp_path / "cached.step")
    fresh.export(tmp_path / "fresh.step")
    assert [s.volume for s in load_step(tmp_path / "cached.step").solids()] == [
        s.volume for s in load_step(tmp_path / "fresh.step").solids()
    ]
    with pytest.raises(ValueError, match="does not remove"):
        p.apply(
            dict(
                p.data,
                features=[*p.data["features"][:-1], dict(p.data["features"][-1], x=0)],
            )
        )


@pytest.mark.parametrize("rotate", [False, True])
def test_recognize_pocket_counterbore(tmp_path, rotate):
    import build123d as b
    from src.cad.imported import embed, reconstruct
    from src.cad.kernel import save_step

    stock = b.Solid.make_box(40, 20, 10)
    part = (
        stock.cut(b.Solid.make_box(8, 6, 6).translate((22, 3, 6)))
        .cut(b.Solid.make_cylinder(2, 8).translate((7, 8, 3)))
        .cut(b.Solid.make_cylinder(4, 4).translate((7, 8, 7)))
    )
    if rotate:
        part = part.rotate(b.Axis.Y, 27).rotate(b.Axis.Z, 31)
    path = tmp_path / "test.step"
    save_step(part, path)
    p = Project()
    p.add("imported", "Part", content=embed(path), index=1)
    original = p.model.solids["Part"]
    reconstruct(p, "Part")
    kinds = [f["kind"] for f in p.data["features"]]
    assert kinds.count("hole") == 2 and "pocket" in kinds
    rebuilt = Project(p.data).model.solids["Part"]
    assert not original.cut(rebuilt).solids() and not rebuilt.cut(original).solids()
    p.undo()
    assert p.data["features"][0]["kind"] == "imported"


def test_reject_unsupported_import(tmp_path):
    import build123d as b
    from src.cad.imported import embed, reconstruct
    from src.cad.kernel import save_step

    path = tmp_path / "ball.step"
    save_step(b.Solid.make_sphere(2), path)
    p = Project()
    p.add("imported", "Ball", content=embed(path), index=1)
    data = p.data
    with pytest.raises(ValueError, match="Keep"):
        reconstruct(p, "Ball")
    assert p.data == data


def test_named_revision_and_inspection_source(tmp_path):
    import json
    from src.cad.revisions import Archive, export_snapshot
    from src.cad.studies import revision
    from src.gate.runner import run
    from src.provenance.manifest import validate

    p = block()
    archive = Archive(tmp_path / "block.rcad")
    original = p.data
    archive.capture("baseline", p.data)
    with pytest.raises(ValueError):
        archive.capture("baseline", p.data)
    p.parameter("width", 40)
    archive.restore("baseline", p)
    assert p.data == original
    path = export_snapshot(p, tmp_path)
    manifest, _ = run(path, tmp_path, contract="generic", inspection_snapshot=True)
    record = json.loads(manifest.read_text())
    validate(record)
    assert revision(original) in " ".join(record["assumptions"])
    p.undo()
    assert p.data["parameters"]["width"] == 40
    p.export(path)
    _, gate = run(path, tmp_path, contract="generic", inspection_snapshot=True)
    assert gate["verdict"] == "ERROR" and "snapshot changed" in str(gate["failures"])


def test_solid_extents_regions_and_edges():
    from src.cad.topology import signature

    p = Project()
    p.parameter("height", 8)
    p.add("plane", "top", base="XY", offset="height")
    p.add(
        "sketch",
        "sk",
        plane="XY",
        points=dict(a=[0, 0], b=[10, 10], c=[15, 0], d=[18, 8], inside=[4, 3]),
        entities=[dict(kind="rectangle", points=list(pair)) for pair in ("ab", "cd")],
    )
    p.add(
        "extrude",
        "pad",
        sketch="sk",
        region="inside",
        extent="Up to plane",
        target="top",
    )
    p.parameter("height", 12)
    assert p.model.shape().volume == pytest.approx(1200)
    p.add(
        "hole", "bore", body="pad", plane="top", x=5, y=5, diameter=2, through_all=True
    )
    p.parameter("height", 15)
    assert p.model.shape().volume == pytest.approx(1500 - 15 * math.pi)
    body = p.model.outputs["bore"]
    for i, edge in enumerate(
        [e for e in body.edges() if e.geom_type.name == "LINE" and e.length == 10][:2]
    ):
        p.add("anchor", f"e{i}", body="bore", reference=signature(body, "edge", edge))
    p.add("fillet", "round", body="bore", edges="e0 e1", size=0.3)
    assert p.model.shape().volume < body.volume
    q = Project()
    draw(q, "section", "rectangle", [0, 0], [4, 2])
    q.add("extrude", "bar", sketch="section", extent="Symmetric", depth=8)
    assert q.model.shape().bounding_box().min.Z == pytest.approx(-4)


def test_grouped_array():
    p = Project()
    p.add("stock", "plate", size=[32, 32, 5], origin=[0, 0, 0])
    p.add(
        "hole", "pilot", body="plate", plane="plate:Z+", x=5, y=5, diameter=2, depth=5
    )
    p.add("hole", "seat", body="pilot", plane="plate:Z+", x=5, y=5, diameter=4, depth=1)
    p.parameter("rows", 2)
    p.add(
        "linear",
        "array",
        seed="seat",
        group=["pilot"],
        axis="X",
        count=3,
        pitch=10,
        axis2="Y",
        count2="rows",
        pitch2=10,
    )
    for count in (2, 3):
        p.parameter("rows", count)
        assert p.model.shape().volume == pytest.approx(
            32 * 32 * 5 - 3 * count * 8 * math.pi
        )
    data = p.data
    data["features"][-1]["axis2"] = "X"
    with pytest.raises(ValueError, match="independent"):
        p.apply(data)


def test_linked_editing_preserves_constraints():
    from src.cad.sketch import modify

    s = dict(
        points=dict(a=[0, 1], b=[10, 1], c=["x", 0], d=["x", 2]),
        entities=[dict(kind="line", points=list(pair)) for pair in ("ab", "cd")],
        constraints=[dict(kind="horizontal", points=["a", "b"])],
    )
    modify(s, 0, "trim", boundary=1, end="End")
    modify(s, 0, "offset", distance=2)
    modify(s, 2, "mirror", axis="X")
    for x in (4, 6):
        pts, _ = solve(s, Parameters({"x": x}))
        assert pts[s["entities"][3]["points"][1]] == pytest.approx((x, -3))
    assert pts["b"] == (10, 1)
    modify(s, 1, "extend", boundary=2, end="End")
    pts, _ = solve(s, Parameters({"x": 5}))
    assert pts[s["entities"][1]["points"][1]] == pytest.approx((5, 3))


def test_slot_profile():
    p = Project()
    p.add(
        "sketch",
        "sk",
        plane="XY",
        points=dict(a=[0, 0], b=[10, 0], c=[10, 2]),
        entities=[dict(kind="slot", points=list("abc"))],
    )
    p.add("extrude", "slot", sketch="sk", depth=1)
    assert p.model.shape().volume == pytest.approx(40 + 4 * math.pi)
