"""Resolve point-to-point interfaces from explicit equipment port metadata."""

from src.sim.study import check_keys, number, vector
from src.sim.evidence import label


def discover(job, components, domains, edges):
    nets = {}
    drives = {}
    mounts = []
    for part, device in components.items():
        check_keys(device, "source ports", "motor")
        if part not in job.parts:
            raise ValueError(f"Unknown component {part}")
        label(device["source"])
        for net, port in device["ports"].items():
            check_keys(port, "domain role", "rigid")
            if label(net).startswith("contact/") or net in edges:
                raise ValueError(f"Duplicate or reserved connection {net}")
            if port["role"] not in ("out", "in") or port["domain"] not in domains:
                raise ValueError(f"Invalid port {part}.{net}")
            if "rigid" in port and (
                port["domain"] != "mechanical" or type(port["rigid"]) is not bool
            ):
                raise ValueError("Rigid attachment is only defined on mechanical ports")
            nets.setdefault(net, []).append((part, port))
        if "motor" in device:
            motor = device["motor"]
            check_keys(
                motor, "kind axis per_amp feed", "pivot_mm damping range frictionloss"
            )
            if motor["kind"] not in ("hinge", "slide") or motor["axis"] not in (
                "X",
                "Y",
                "Z",
            ):
                raise ValueError("Select a motor slide or hinge and world axis")
            if not number(motor["per_amp"]):
                raise ValueError("Motor effort constant cannot be zero")
            if motor["kind"] == "hinge":
                vector(motor["pivot_mm"])
            drives[part] = motor
    for net, ends in sorted(nets.items()):
        ports = {port["role"]: (part, port) for part, port in ends}
        if len(ends) != 2 or set(ports) != {"out", "in"}:
            job.findings.append(
                dict(
                    check="interface",
                    interface=net,
                    message=f"{net} requires one output and one input. Found {[p for p, _ in ends]}",
                )
            )
            continue
        a, src = ports["out"]
        b, dst = ports["in"]
        if src["domain"] != dst["domain"] or src.get("rigid", False) != dst.get(
            "rigid", False
        ):
            job.findings.append(
                dict(
                    check="interface",
                    interface=net,
                    parts=[a, b],
                    message=f"{net} connection mismatch between {a} and {b}: {src} vs {dst}",
                )
            )
            continue
        edges[net] = [a, b, src["domain"]]
        if src.get("rigid"):
            mounts.append(net)
    for part, motor in drives.items():
        if edges.get(motor["feed"], [])[1:] != [part, "electrical"]:
            job.findings.append(
                dict(
                    check="interface",
                    interface=motor["feed"],
                    parts=[part],
                    message=f"{part} has no matching electrical feed {motor['feed']}",
                )
            )
    job.gate["limits"].append(
        "Point-to-point ports joined by declared net names and directions. "
        "No physical continuity, ratings or connector compatibility inferred."
    )
    return dict(motors=drives, rigid_interfaces=mounts)


def infer(job, spec):
    if spec["from_components"] is not True or spec.keys() & {
        "motor_interface",
        "rigid_interfaces",
        "joints",
    }:
        raise ValueError(
            "Component inference replaces manual joints, motor feed and mounts"
        )
    inventory = getattr(job, "components", None)
    if not inventory or len(inventory["motors"]) != 1:
        raise ValueError("Choose exactly one component motor for inferred motion")
    part, motor = next(iter(inventory["motors"].items()))
    feed = motor["feed"]
    if getattr(job, "interfaces", {}).get(feed, [])[1:] != [part, "electrical"]:
        raise ValueError(f"Unconfirmed electrical supply to {part}")
    joint = dict(part=part, **{k: v for k, v in motor.items() if k != "feed"})
    return dict(
        spec,
        joints=[joint],
        motor_interface=feed,
        rigid_interfaces=inventory["rigid_interfaces"],
    )
