"""MuJoCo rigid bodies with analytic collision primitives in SI units."""

import xml.etree.ElementTree as ET
import numpy as np

from .study import python_solver, check_keys, number, vector, block, material
from .program import Sample


def values(v):
    return " ".join(map(str, v))


def primitive(part, name, assets, job):
    """Recognize closed analytic primitives. Keep the STEP solid for exact checks."""
    from build123d import GeomType

    faces = part.faces()
    if (
        len(part.solids()) == 1
        and len(faces) == 1
        and faces[0].geom_type == GeomType.SPHERE
    ):
        face = faces[0]
        return np.array(tuple(face.axis_of_rotation.position)) / 1000, dict(
            type="sphere", size=str(face.radius / 1000)
        )
    caps = [f for f in faces if f.geom_type == GeomType.PLANE]
    barrels = [f for f in faces if f.geom_type == GeomType.CYLINDER]
    if (
        len(faces) == 3
        and len(caps) == 2
        and len(barrels) == 1
        and len(part.solids()) == 1
    ):
        axis = np.array(tuple(barrels[0].axis_of_rotation.direction))
        if all(tuple(f.normal_at()) in (tuple(axis), tuple(-axis)) for f in caps):
            ends = np.array([tuple(f.center()) for f in caps]) / 1000
            return ends.mean(axis=0), dict(
                type="cylinder",
                zaxis=values(axis),
                size=values(
                    [barrels[0].radius / 1000, np.linalg.norm(ends[1] - ends[0]) / 2]
                ),
            )
    try:
        a, b = block(part)
        return (a + b) / 2000, dict(type="box", size=values((b - a) / 2000))
    except ValueError:
        pass
    if (
        len(part.solids()) != 1
        or len(caps) != len(faces)
        or any(edge.geom_type != GeomType.LINE for edge in part.edges())
    ):
        raise ValueError(
            f"{name} requires a box, full cylinder, sphere or convex polyhedron"
        )
    vertices = {tuple(v.center()) for v in part.vertices()}
    # A convex hull is admissible only when every face supports the entire solid.
    for face in caps:
        on_face = {tuple(v.center()) for v in face.vertices()}
        normal = np.array(tuple(face.normal_at()))
        origin = np.array(min(on_face))
        if any(
            np.dot(np.array(point) - origin, normal) > 0 for point in vertices - on_face
        ):
            raise ValueError(
                f"{name} has a non-supporting face. Cannot substitute its convex hull."
            )
    points = np.array(sorted(vertices)) / 1000
    center = points.mean(axis=0)
    local = points - center
    quantization = (
        np.linalg.norm(local.astype(np.float32).astype(float) - local, axis=1).max()
        * 1000
    )
    job.gate["limits"].append(
        f"{name} uses the full convex vertex set. Maximum float32 input rounding "
        f"{quantization:g} mm. No bound on solver contact error."
    )
    ET.SubElement(assets, "mesh", name=name, vertex=values(local.flatten()))
    return center, dict(type="mesh", mesh=name)


def resolve_connections(job, spec):
    """Use only confirmed directed interfaces. Contact alone cannot establish a rigid mount."""
    interfaces = getattr(job, "interfaces", {})
    joints = list(spec["joints"])
    if spec.get("motor_interface") == "auto":
        driven = {j["part"] for j in joints if "per_amp" in j}
        feeds = [
            key
            for key, (_, out, domain) in interfaces.items()
            if domain == "electrical" and out in driven
        ]
        if len(feeds) != 1:
            raise ValueError(
                "Automatic motor connection requires one matched electrical feed"
            )
        spec = dict(spec, motor_interface=feeds[0])
    known = {j["part"] for j in joints}
    pending = {}
    for key in spec.get("rigid_interfaces", []):
        edge = interfaces.get(key)
        if (
            not edge
            or edge[2] != "mechanical"
            or edge[1] in known
            or edge[1] in pending
        ):
            raise ValueError(
                f"{key} needs a matched mechanical interface to an unassigned child"
            )
        pending[edge[1]] = edge[0]
    while pending:
        ready = [child for child, parent in pending.items() if parent in known]
        if not ready:
            raise ValueError("Unrooted or cyclic rigid attachments")
        for child in ready:
            joints.append(dict(kind="fixed", part=child, parent=pending.pop(child)))
            known.add(child)
    return dict(spec, joints=joints)


def mechanism(job, spec):
    from src.gate.scenario import trajectories

    if "from_components" in spec:
        from src.systems.components import infer

        spec = infer(job, spec)
    check_keys(
        spec,
        "steps dt_s gravity_m_s2 joints friction",
        "from_components power_loss_step trip_on_overcurrent targets motor_interface refine transmissions winding bearing rigid_interfaces placement_mm contact_limits signals links bonds inductive piston",
    )
    spec = resolve_connections(job, spec)
    mj = python_solver(job, "mujoco")
    dt = number(spec["dt_s"], positive=True)
    steps = spec["steps"]
    if type(steps) is not int or steps < 1:
        raise ValueError("Expected positive integer steps")
    loss = spec.get("power_loss_step", steps + 1)
    if "power_loss_step" in spec and (type(loss) is not int or not 0 <= loss < steps):
        raise ValueError("Power loss must occur before the final step")
    cause = "drive power lost"
    if type(spec.get("trip_on_overcurrent", False)) is not bool:
        raise ValueError("trip_on_overcurrent must be boolean")
    if "inductive" in spec and "motor_interface" not in spec:
        raise ValueError("Inductive drive requires a feedback motor")
    if spec.get("trip_on_overcurrent") and "inductive" not in spec:
        scenario = job.record["scenario"]
        current = scenario["studies"]["circuit"]["current_A"]
        limit = scenario["request"]["circuit"]["limit_A"]
        if abs(current) > limit and "motor.voltage" not in spec.get("signals", {}).get(
            "routes", {}
        ):
            loss = 0
            cause = f"overcurrent trip ({current:g} A, limit {limit:g} A)"
    if type(spec.get("refine", False)) is not bool or (
        spec.get("refine") and "motor_interface" not in spec
    ):
        raise ValueError("refine requires a motor interface and a boolean")
    if "winding" in spec and "motor_interface" not in spec:
        raise ValueError("A thermal winding requires a feedback motor")
    if "bearing" in spec and "winding" not in spec:
        raise ValueError("Bearing feedback requires a motor winding")
    from .piston import Piston

    piston = Piston(job, spec) if "piston" in spec else None
    feedback = None
    if "motor_interface" in spec:
        from .exchange import MotorExchange

        feedback = MotorExchange(job, spec)
    root = ET.Element("mujoco")
    ET.SubElement(root, "compiler", angle="radian")
    option = ET.SubElement(
        root, "option", timestep=str(dt), gravity=values(vector(spec["gravity_m_s2"]))
    )
    ET.SubElement(option, "flag", filterparent="disable")
    world = ET.SubElement(root, "worldbody")
    drives = ET.SubElement(root, "actuator")
    assets = ET.SubElement(root, "asset")
    boxes = {
        name: primitive(part, name, assets, job) for name, part in job.parts.items()
    }
    original = {n: center for n, (center, _) in boxes.items()}
    offsets = {
        name: np.array(vector(v)) for name, v in spec.get("placement_mm", {}).items()
    }
    if not offsets.keys() <= boxes.keys():
        raise ValueError("Unknown placement part")
    centers = {n: center + offsets.get(n, 0) / 1000 for n, center in original.items()}
    if offsets:
        job.gate["limits"].append(
            "Placement deviations translate individual bodies in world mm at "
            "assembly. Hinge pivots remain at their declared world positions. Static checks use nominal STEP."
        )
    bodies, motors = {}, {}
    bolts, limits = {}, {}
    from .evidence import label

    for limit in spec.get("contact_limits", []):
        check_keys(limit, "parts max_N source")
        label(limit["source"])
        pair = tuple(sorted(limit["parts"]))
        if (
            len(pair) != 2
            or pair[0] == pair[1]
            or not set(pair) <= boxes.keys()
            or pair in limits
        ):
            raise ValueError("Contact limit needs a unique pair of distinct parts")
        limits[pair] = number(limit["max_N"], positive=True)
    friction = number(spec["friction"])
    if friction < 0:
        raise ValueError("Negative friction")
    for joint in spec["joints"]:
        check_keys(
            joint,
            "part kind",
            "parent axis pivot_mm range damping effort per_amp stiffness frictionloss servo fastener",
        )
        name, kind = joint["part"], joint["kind"]
        parent = joint.get("parent")
        if (
            name in bodies
            or name not in boxes
            or kind not in ("slide", "hinge", "fixed", "free")
        ):
            raise ValueError("Expected unique part and slide/hinge/free/fixed joint")
        if (parent is not None and parent not in bodies) or (kind == "free" and parent):
            raise ValueError(
                "Declare the parent first. Free joints require the world frame."
            )
        pos = centers[name] - (centers[parent] if parent else 0)
        body = bodies[name] = ET.SubElement(
            bodies[parent] if parent else world, "body", name=name, pos=values(pos)
        )
        if kind in ("fixed", "free"):
            check_keys(joint, "part kind", "parent")
            if kind == "free":
                ET.SubElement(body, "freejoint")
            continue
        axis = np.eye(3)[["X", "Y", "Z"].index(joint["axis"])]
        attrs = dict(
            name=name,
            type=kind,
            axis=values(axis),
            damping=str(number(joint.get("damping", 0))),
        )
        if number(joint.get("damping", 0)) < 0:
            raise ValueError("Negative joint damping")
        if kind == "hinge":
            attrs["pos"] = values(
                np.array(vector(joint["pivot_mm"])) / 1000 - centers[name]
            )
        elif "pivot_mm" in joint:
            raise ValueError("Slide joints do not rotate around pivots")
        if "range" in joint:
            low, high = map(number, joint["range"])
            if not low <= 0 <= high or low >= high:
                raise ValueError("Joint range must include the initial position")
            attrs.update(limited="true", range=values([low, high]))
        for key in ("stiffness", "frictionloss"):
            if key in joint:
                attrs[key] = str(number(joint[key], positive=True))
        if "fastener" in joint:
            bolt = joint["fastener"]
            check_keys(bolt, "source stiffness_N_m preload_N minimum_N maximum_N")
            label(bolt["source"])
            if kind != "slide" or "stiffness" in joint:
                raise ValueError(
                    "Axial fastener requires a slide without another joint spring"
                )
            stiffness = number(bolt["stiffness_N_m"], positive=True)
            preload = number(bolt["preload_N"], positive=True)
            lo, hi = number(bolt["minimum_N"]), number(bolt["maximum_N"])
            if not 0 <= lo < hi:
                raise ValueError("Invalid fastener tension interval")
            attrs.update(stiffness=str(stiffness), springref=str(-preload / stiffness))
            bolts[name] = (lo, hi)
            job.gate["limits"].append(
                f"{name} axial fastener uses a bilateral linear joint spring. "
                "Positive displacement opens the joint. No thread, shear or separation model."
            )
        ET.SubElement(body, "joint", **attrs)
        if "servo" in joint:
            if "effort" in joint or "per_amp" in joint:
                raise ValueError("Choose one actuator per joint")
            servo = joint["servo"]
            check_keys(servo, "setpoint kp kv max_effort")
            limit = number(servo["max_effort"], positive=True)
            ET.SubElement(
                drives,
                "position",
                name=name,
                joint=name,
                kp=str(number(servo["kp"], positive=True)),
                kv=str(number(servo["kv"], positive=True)),
                forcerange=values([-limit, limit]),
                forcelimited="true",
            )
            motors[name] = number(servo["setpoint"])
            continue
        if "per_amp" in joint:
            if "effort" in joint:
                raise ValueError("Choose only one motor input")
            if joint["per_amp"] == "magnetic":
                if not feedback or not feedback.spatial:
                    raise ValueError(
                        "A spatial winding needs a matching motor interface"
                    )
                effort = 0.0
            else:
                current = job.record["scenario"]["studies"]["circuit"]["current_A"]
                effort = current * number(joint["per_amp"])
        else:
            effort = number(joint.get("effort", 0))
        motors[name] = effort
        ET.SubElement(drives, "motor", name=name, joint=name)
    if limits:
        job.gate["limits"].append(
            "Contact checks sum sampled compressive normals per pair. "
            "Unobserved impacts between samples and static reactions are excluded."
        )
    if not bodies:
        raise ValueError("Declare moving bodies")
    for link in spec.get("transmissions", []):
        check_keys(link, "input output ratio", "backlash")
        a, b = link["input"], link["output"]
        ratio = number(link["ratio"])
        gap = number(link.get("backlash", 0))
        if not ratio or a == b or a not in motors or b not in motors or gap < 0:
            raise ValueError(
                "Transmission requires distinct scalar joints, nonzero ratio and nonnegative backlash"
            )
        if gap:
            tendon = ET.SubElement(
                ET.SubElement(root, "tendon"),
                "fixed",
                limited="true",
                range=values([-gap, gap]),
            )
            ET.SubElement(tendon, "joint", joint=b, coef="1")
            ET.SubElement(tendon, "joint", joint=a, coef=str(-ratio))
        else:
            ET.SubElement(
                ET.SubElement(root, "equality"),
                "joint",
                joint1=b,
                joint2=a,
                polycoef=values([0, ratio, 0, 0, 0]),
            )
    for name, (_, primitive_attrs) in boxes.items():
        attrs = dict(
            name=name,
            **primitive_attrs,
            priority="1",
            friction=f"{friction} 0 0",
            condim="3",
        )
        if name in bodies:
            attrs["density"] = str(material(job, name)["density_kg_m3"])
        else:
            attrs["pos"] = values(centers[name])
        ET.SubElement(bodies.get(name, world), "geom", **attrs)
    from .links import install, sample_links, install_bonds, sample_bonds

    bonds = install_bonds(job, spec.get("bonds", []), root, bodies)
    for connection in [*spec.get("links", []), *spec.get("bonds", [])]:
        if "release_step" in connection:
            step = connection["release_step"]
            if type(step) is not int or not 0 <= step < steps:
                raise ValueError(
                    "Choose a connector release step before the last sample"
                )
    links = install(job, spec.get("links", []), root, bodies, world, centers)
    xml = ET.tostring(root, encoding="unicode")
    model = mj.MjModel.from_xml_string(xml)
    for a, b in [link.parts for link in links] + [
        pair for pair, _, _ in bonds.values()
    ]:
        if (
            model.body_weldid[model.geom(a).bodyid[0]]
            == model.body_weldid[model.geom(b).bodyid[0]]
        ):
            raise ValueError("Link and bond endpoints must move independently")
    for a, b in limits:
        welds = [model.body_weldid[model.geom(name).bodyid[0]] for name in (a, b)]
        if welds[0] == welds[1]:
            raise ValueError(
                f"No contact reaction between rigidly connected parts {a} and {b}"
            )
    data = mj.MjData(model)
    if not model.nv:
        raise ValueError("No unconstrained degrees of freedom")
    magnetic = job.record["scenario"]["request"].get("magnetic", {})
    target = magnetic.get("target")
    if target is not None and "core" in magnetic:
        core = magnetic["core"]["part"]
        if model.body_weldid[model.geom(core).bodyid[0]] != 0 or np.any(
            offsets.get(core, 0)
        ):
            raise ValueError(
                "Magnetic drive requires the spatial core fixed at its original STEP position"
            )
    if target is not None and (
        not hasattr(job, "magnet") or job.magnet[0] not in bodies
    ):
        raise ValueError("Magnetic drive requires a solved loop and moving target")
    targets = {}
    for goal in spec.get("targets", []):
        check_keys(goal, "part step bounds")
        part, step = goal["part"], goal["step"]
        lo, hi = map(number, goal["bounds"])
        if (
            part not in motors
            or type(step) is not int
            or not 0 <= step <= steps
            or lo > hi
        ):
            raise ValueError(
                "Target requires a slide or hinge, valid step and ordered bounds"
            )
        targets.setdefault(step, []).append((part, lo, hi))
    from .signals import MotionPorts

    ports = MotionPorts(job, spec, feedback) if "signals" in spec else None
    history, events, measurements = [], [], []
    if not targets:
        job.gate["skipped"]["joint targets"] = "No required position and time supplied"
    shutdown = (
        "shorted winding" if feedback and feedback.drive else "zero actuator input"
    )
    if feedback and feedback.drive and feedback.drive.bridge:
        shutdown = (
            "gate commands off, capacitors discharging, bus connected"
            if feedback.drive.bridge.charge
            or getattr(feedback.drive.bridge, "continuous", False)
            else "gates disabled, bus connected"
        )
    if loss < steps:
        affected = list(dict.fromkeys([*motors, *([job.magnet[0]] if target else [])]))
        events.append(
            dict(
                step=loss,
                time_s=loss * dt,
                cause=cause,
                effect=shutdown,
                affected=affected,
            )
        )

    def samples():
        nonlocal loss, cause
        for k in range(steps + 1):
            electrical = None
            commands = {}
            if ports:
                readings, commands = ports.sample(k, data, history)
                for name, block in ports.graph.blocks.items():
                    if k in block.get("drop_steps", []):
                        events.append(
                            dict(
                                step=k,
                                time_s=k * dt,
                                cause=f"{name} message dropped",
                                effect="transmission skipped",
                                affected=[name],
                            )
                        )
                    if block.get("freeze_step") == k:
                        events.append(
                            dict(
                                step=k,
                                time_s=k * dt,
                                cause=f"{name} sensor frozen",
                                effect="hold sampled reading",
                                affected=[name],
                            )
                        )
                if commands.get("trip") and k < loss:
                    loss = k
                    source = ports.graph.routes["trip"]
                    cause = f"latched trip from {source}"
                    events.append(
                        dict(
                            step=k,
                            time_s=k * dt,
                            cause=cause,
                            effect=shutdown,
                            affected=list(motors),
                        )
                    )
                    job.findings.append(
                        dict(
                            check="signal trip",
                            parts=list(motors),
                            message=f"{cause} at step {k}, drive disconnected",
                        )
                    )
                for name in motors:
                    if name + ".effort" in commands:
                        motors[name] = commands[name + ".effort"]
            if feedback:
                pose = None
                if feedback.spatial:
                    mj.mj_kinematics(model, data)
                    body = data.body(feedback.part)
                    pose = (body.xpos, body.xmat.reshape(3, 3))
                velocity = float(data.joint(feedback.part).qvel[0])
                electrical = feedback.exchange(
                    k, velocity, k < loss, commands.get("motor.voltage"), pose
                )
                if feedback.bearing:
                    dof = model.joint(feedback.part).dofadr[0]
                    model.dof_damping[dof] = electrical["damping_SI"]
                electrical["position"] = float(data.joint(feedback.part).qpos[0])
                if electrical["trip"]:
                    loss = k
                    cause = electrical.get("cause", "overcurrent trip")
                    events.append(
                        dict(
                            step=k,
                            time_s=k * dt,
                            cause=cause,
                            effect=shutdown,
                            affected=list(motors),
                        )
                    )
                # Spatial drives apply the full force and torque at the magnet.
                # Do not also actuate the projected joint effort.
                motors[feedback.part] = (
                    0.0 if feedback.spatial else electrical["effort"]
                )
            for name, effort in motors.items():
                data.actuator(name).ctrl[0] = effort if k < loss else 0
            if k >= loss:
                # A position actuator with zero setpoint still produces force.
                model.actuator_gainprm[:] = 0
                model.actuator_biasprm[:] = 0
                if feedback and feedback.drive and not feedback.spatial:
                    # Removing supply voltage cannot instantly clear winding current.
                    actuator = model.actuator(feedback.part)
                    model.actuator_gainprm[actuator.id, 0] = 1
                    data.actuator(feedback.part).ctrl[0] = electrical["effort"]
            if piston:
                if k == piston.stop and "pump_off_step" in spec["piston"]:
                    events.append(
                        dict(
                            step=k,
                            time_s=k * dt,
                            cause="piston pump shutdown",
                            effect="zero pumping speed",
                            affected=[piston.part],
                        )
                    )
                gas = piston.sample(k, float(data.joint(piston.part).qpos[0]))
                data.qfrc_applied[model.joint(piston.part).dofadr[0]] = gas["force_N"]
            wrench = np.zeros(6)
            field = None
            if feedback and feedback.spatial:
                wrench, field = feedback.spatial.apply(electrical, velocity)
                data.xfrc_applied[model.body(feedback.part).id] = wrench
            elif target is not None:
                mj.mj_kinematics(model, data)
                name, load = job.magnet
                body = data.body(name)
                if k < loss or magnetic.get("core", {}).get("target_feedback"):
                    wrench, field = load(
                        body.xpos, body.xmat.reshape(3, 3), k, k < loss
                    )
                data.xfrc_applied[model.body(name).id] = wrench
            mj.mj_forward(model, data)
            if links:
                before = len(events)
                link_values = sample_links(job, links, model, data, events, k, k * dt)
                if len(events) != before:
                    mj.mj_forward(model, data)
            if bonds:
                bond_values = sample_bonds(
                    job, mj, model, data, bonds, events, k, k * dt
                )
            if any(w.number for w in data.warning) or not np.isfinite(data.qpos).all():
                raise RuntimeError("MuJoCo stability warning")
            for part, lo, hi in targets.get(k, []):
                position = float(data.joint(part).qpos[0])
                reached = lo <= position <= hi
                measurements.append(
                    dict(part=part, step=k, position=position, reached=reached)
                )
                if not reached:
                    message = f"{part} at step {k}: position {position:g} outside [{lo:g}, {hi:g}]"
                    if k > loss:
                        message += f" after {cause}"
                    job.findings.append(
                        dict(check="joint target", parts=[part], message=message)
                    )
            poses = {
                name: np.column_stack((np.eye(3), delta)).tolist()
                for name, delta in offsets.items()
                if name not in bodies
            }
            for name in bodies:
                b = data.body(name)
                rotation = b.xmat.reshape(3, 3)
                offset = (b.xpos - rotation @ original[name]) * 1000
                poses[name] = np.column_stack((rotation, offset)).tolist()
            contacts = []
            for index, c in enumerate(data.contact):
                force = np.zeros(6)
                mj.mj_contactForce(model, data, index, force)
                contacts.append(
                    dict(
                        parts=[model.geom(int(i)).name for i in c.geom],
                        normal_N=float(force[0]),
                        friction_N=force[1:3].tolist(),
                        point_mm=(c.pos * 1000).tolist(),
                    )
                )
            history.append(
                dict(
                    time_s=k * dt,
                    q=data.qpos.tolist(),
                    velocity=data.qvel.tolist(),
                    command=data.ctrl.tolist(),
                    drive=data.actuator_force.tolist(),
                    contacts=contacts,
                    magnetic_N_Nm=wrench.tolist(),
                )
            )
            if field is not None:
                history[-1]["coupled_field"] = field
            if piston:
                history[-1]["piston"] = gas
            if bonds:
                history[-1]["bonds"] = bond_values
            if links:
                history[-1]["links"] = link_values
            history[-1]["joints"] = {
                name: dict(
                    position=float(data.joint(name).qpos[0]),
                    damping_W=float(
                        model.dof_damping[model.joint(name).dofadr[0]]
                        * data.joint(name).qvel[0] ** 2
                    ),
                )
                for name in motors
            }
            # The friction-loss row excludes drive, contact, and limit reactions.
            for index in np.flatnonzero(
                data.efc_type == mj.mjtConstraint.mjCNSTR_FRICTION_DOF
            ):
                dof = int(data.efc_id[index])
                name = model.joint(int(model.dof_jntid[dof])).name
                if name in motors:
                    effort = float(data.efc_force[index])
                    loss_W = max(0.0, -effort * float(data.qvel[dof]))
                    history[-1]["joints"][name].update(
                        dry_friction_W=loss_W, friction_effort_SI=effort
                    )
                    if feedback and feedback.bearing and feedback.part == name:
                        feedback.bearing.power += loss_W
                        electrical.update(
                            bearing_loss_W=feedback.bearing.power, dry_friction_W=loss_W
                        )
            for name in bolts:
                dof = model.joint(name).dofadr[0]
                history[-1]["joints"][name]["tension_N"] = -float(data.qfrc_spring[dof])
            if ports:
                history[-1].update(signals=readings, commands=commands)
            if electrical is not None:
                history[-1]["electrical"] = electrical
            yield Sample(k * dt, poses, frozenset(bodies) if k else frozenset())
            if k < steps:
                mj.mj_step(model, data)

    job.gate["limits"].append(
        "MuJoCo SI units, ideal actuators, analytic primitives and convex polyhedra. Transmissions use soft constraints. "
        "Soft contacts can penetrate. Every dynamic interval requires review. "
        "No solid damage model."
    )
    if not feedback:
        job.gate["limits"].append(
            "Prescribed drive. Motion does not change supply current."
        )
    result = trajectories(job, samples())
    for name, (low, high) in bolts.items():
        loads = [s["joints"][name]["tension_N"] for s in history]
        for k in sorted({loads.index(min(loads)), loads.index(max(loads))}):
            if not low <= loads[k] <= high:
                job.findings.append(
                    dict(
                        check="fastener tension",
                        parts=[name],
                        message=f"{name} at step {k}: {loads[k]:g} N outside [{low:g}, {high:g}] N",
                    )
                )
    peaks = []
    for pair, maximum in limits.items():
        loads = [
            sum(
                c["normal_N"]
                for c in row["contacts"]
                if tuple(sorted(c["parts"])) == pair
            )
            for row in history
        ]
        peak = max(loads)
        peaks.append(dict(parts=list(pair), step=loads.index(peak), peak_N=peak))
        if peak > maximum:
            job.findings.append(
                dict(
                    check="contact load",
                    parts=list(pair),
                    message=f"{pair} at step {loads.index(peak)}: normal load {peak:g} N exceeds {maximum:g} N",
                )
            )
    if peaks:
        result["contact_peaks"] = peaks
    if feedback and feedback.drive and feedback.drive.bridge:
        result["switching_history"] = feedback.drive.bridge.history
        thermal = feedback.drive.bridge.thermal
        if thermal and thermal.die:
            result["die_mesh"] = thermal.die.meta
    if feedback and feedback.drive and feedback.drive.joule is not None:
        result["joule_history"] = feedback.drive.joule
    if feedback and feedback.bearing:
        worst = min(history, key=lambda row: row["electrical"]["clearance_um"])
        result["minimum_clearance_um"] = worst["electrical"]["clearance_um"]
        result["minimum_clearance_time_s"] = worst["time_s"]
    result.update(
        history=history,
        resolved_joints=spec["joints"],
        model_xml=xml,
        events=events,
        targets=measurements,
    )
    return result
