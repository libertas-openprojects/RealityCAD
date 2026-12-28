"""MuJoCo rigid bodies with exact rectangular collision geometry in SI units."""
import xml.etree.ElementTree as ET
import numpy as np

from .study import python_solver, check_keys, number, vector, block, material
from .program import Sample


def values(v):
    return " ".join(map(str, v))


def mechanism(job, spec):
    from src.gate.scenario import trajectories
    check_keys(spec, "steps dt_s gravity_m_s2 joints friction", "power_loss_step trip_on_overcurrent targets motor_interface refine")
    mj = python_solver(job, "mujoco")
    dt = number(spec["dt_s"], positive=True)
    steps = spec["steps"]
    if type(steps) is not int or steps < 1:
        raise ValueError("Expected positive integer steps")
    loss = spec.get("power_loss_step", steps+1)
    if "power_loss_step" in spec and (type(loss) is not int or not 0 <= loss < steps):
        raise ValueError("Power loss must occur before the final step")
    cause = "drive power lost"
    if type(spec.get("trip_on_overcurrent", False)) is not bool:
        raise ValueError("trip_on_overcurrent must be boolean")
    if spec.get("trip_on_overcurrent"):
        scenario = job.record["scenario"]
        current = scenario["studies"]["circuit"]["current_A"]
        limit = scenario["request"]["circuit"]["limit_A"]
        if abs(current) > limit:
            loss = 0
            cause = f"overcurrent trip ({current:g} A, limit {limit:g} A)"
    if type(spec.get("refine", False)) is not bool or (spec.get("refine") and "motor_interface" not in spec):
        raise ValueError("refine requires a motor interface and a boolean")
    feedback = None
    if "motor_interface" in spec:
        from .exchange import MotorExchange
        feedback = MotorExchange(job, spec)
    root = ET.Element("mujoco")
    ET.SubElement(root, "compiler", angle="radian")
    option = ET.SubElement(root, "option", timestep=str(dt), gravity=values(vector(spec["gravity_m_s2"])))
    ET.SubElement(option, "flag", filterparent="disable")
    world = ET.SubElement(root, "worldbody")
    drives = ET.SubElement(root, "actuator")
    boxes = {name: block(part) for name, part in job.parts.items()}
    centers = {n: (a+b)/2000 for n, (a, b) in boxes.items()}
    bodies, motors = {}, {}
    friction = number(spec["friction"])
    if friction < 0:
        raise ValueError("Negative friction")
    for joint in spec["joints"]:
        check_keys(joint, "part kind", "parent axis pivot_mm range damping effort per_amp")
        name, kind = joint["part"], joint["kind"]
        parent = joint.get("parent")
        if name in bodies or name not in boxes or kind not in ("slide", "hinge", "fixed", "free"):
            raise ValueError("Expected unique part and slide/hinge/free/fixed joint")
        if (parent is not None and parent not in bodies) or (kind == "free" and parent):
            raise ValueError("Declare the parent first. Free joints require the world frame.")
        pos = centers[name] - (centers[parent] if parent else 0)
        body = bodies[name] = ET.SubElement(bodies[parent] if parent else world, "body",
                                           name=name, pos=values(pos))
        if kind in ("fixed", "free"):
            check_keys(joint, "part kind", "parent")
            if kind == "free":
                ET.SubElement(body, "freejoint")
            continue
        axis = np.eye(3)[["X", "Y", "Z"].index(joint["axis"])]
        attrs = dict(name=name, type=kind, axis=values(axis), damping=str(number(joint.get("damping", 0))))
        if kind == "hinge":
            attrs["pos"] = values(np.array(vector(joint["pivot_mm"]))/1000-centers[name])
        elif "pivot_mm" in joint:
            raise ValueError("Slide joints do not rotate around pivots")
        if "range" in joint:
            low, high = map(number, joint["range"])
            if not low <= 0 <= high or low >= high:
                raise ValueError("Joint range must include the initial position")
            attrs.update(limited="true", range=values([low, high]))
        ET.SubElement(body, "joint", **attrs)
        if "per_amp" in joint:
            if "effort" in joint:
                raise ValueError("Choose only one motor input")
            current = job.record["scenario"]["studies"]["circuit"]["current_A"]
            effort = current * number(joint["per_amp"])
        else:
            effort = number(joint.get("effort", 0))
        motors[name] = effort
        ET.SubElement(drives, "motor", name=name, joint=name)
    if not bodies:
        raise ValueError("Declare moving bodies")
    for name, (a, b) in boxes.items():
        attrs = dict(name=name, type="box", size=values((b-a)/2000), priority="1",
                     friction=f"{friction} 0 0", condim="3")
        if name in bodies:
            attrs["density"] = str(material(job, name)["density_kg_m3"])
        else:
            attrs["pos"] = values(centers[name])
        ET.SubElement(bodies.get(name, world), "geom", **attrs)
    xml = ET.tostring(root, encoding="unicode")
    model = mj.MjModel.from_xml_string(xml)
    data = mj.MjData(model)
    if not model.nv:
        raise ValueError("No unconstrained degrees of freedom")
    target = job.record["scenario"]["request"].get("magnetic", {}).get("target")
    if target is not None and (not hasattr(job, "magnet") or job.magnet[0] not in bodies):
        raise ValueError("Magnetic drive requires a solved loop and moving target")
    targets = {}
    for goal in spec.get("targets", []):
        check_keys(goal, "part step bounds")
        part, step = goal["part"], goal["step"]
        lo, hi = map(number, goal["bounds"])
        if part not in motors or type(step) is not int or not 0 <= step <= steps or lo > hi:
            raise ValueError("Target requires a slide or hinge, valid step and ordered bounds")
        targets.setdefault(step, []).append((part, lo, hi))
    history, events, measurements = [], [], []
    if not targets:
        job.gate["skipped"]["joint targets"] = "No required position and time supplied"
    if loss < steps:
        affected = list(dict.fromkeys([*motors, *([job.magnet[0]] if target else [])]))
        events.append(dict(step=loss, time_s=loss*dt, cause=cause,
                           effect="zero actuator input", affected=affected))
    def samples():
        nonlocal loss, cause
        for k in range(steps+1):
            electrical = None
            if feedback:
                velocity = float(data.joint(feedback.part).qvel[0])
                electrical = feedback.exchange(k, velocity, k < loss)
                electrical["position"] = float(data.joint(feedback.part).qpos[0])
                if electrical["trip"]:
                    loss = k
                    cause = "overcurrent trip"
                    events.append(dict(step=k, time_s=k*dt, cause=cause,
                                       effect="zero actuator input", affected=list(motors)))
                motors[feedback.part] = electrical["effort"]
            for name, effort in motors.items():
                data.actuator(name).ctrl[0] = effort if k < loss else 0
            wrench = np.zeros(6)
            if target is not None:
                mj.mj_kinematics(model, data)
                name, load = job.magnet
                body = data.body(name)
                if k < loss:
                    wrench = load(body.xpos, body.xmat.reshape(3, 3))
                data.xfrc_applied[model.body(name).id] = wrench
            mj.mj_forward(model, data)
            if any(w.number for w in data.warning) or not np.isfinite(data.qpos).all():
                raise RuntimeError("MuJoCo stability warning")
            for part, lo, hi in targets.get(k, []):
                position = float(data.joint(part).qpos[0])
                reached = lo <= position <= hi
                measurements.append(dict(part=part, step=k, position=position, reached=reached))
                if not reached:
                    message = f"{part} at step {k}: position {position:g} outside [{lo:g}, {hi:g}]"
                    if k > loss:
                        message += f" after {cause}"
                    job.findings.append(dict(check="joint target", parts=[part], message=message))
            poses = {}
            for name in bodies:
                b = data.body(name)
                rotation = b.xmat.reshape(3, 3)
                offset = (b.xpos-rotation @ centers[name])*1000
                poses[name] = np.column_stack((rotation, offset)).tolist()
            contacts = []
            for index, c in enumerate(data.contact):
                force = np.zeros(6)
                mj.mj_contactForce(model, data, index, force)
                contacts.append(dict(parts=[model.geom(int(i)).name for i in c.geom],
                                     normal_N=float(force[0]), friction_N=force[1:3].tolist(),
                                     point_mm=(c.pos*1000).tolist()))
            history.append(dict(time_s=k*dt, q=data.qpos.tolist(), velocity=data.qvel.tolist(),
                                drive=data.ctrl.tolist(), contacts=contacts, magnetic_N_Nm=wrench.tolist()))
            if electrical is not None:
                history[-1]["electrical"] = electrical
            yield Sample(k*dt, poses, frozenset(bodies) if k else frozenset())
            if k < steps:
                mj.mj_step(model, data)
    job.gate["limits"].append("MuJoCo SI units, ideal effort motors, rectangular solids only. "
                              "Soft contacts can penetrate. Every dynamic interval requires review. "
                              "No damage model.")
    if not feedback:
        job.gate["limits"].append("Prescribed drive. Motion does not change supply current.")
    result = trajectories(job, samples())
    result.update(history=history, model_xml=xml, events=events, targets=measurements)
    return result
