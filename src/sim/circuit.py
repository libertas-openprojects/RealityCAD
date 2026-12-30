"""Generated ngspice operating points. No user netlist or control language."""

from pathlib import Path
import numpy as np

from .study import native, number, check_keys


def circuit(job, request, *, motor=None):
    check_keys(request, "voltage_V resistors", "limit_A supply_class")
    voltage = number(request["voltage_V"])
    lines = ["RealityCAD DC", f"Vsupply 1 0 {voltage}"]
    nodes = {0, 1}
    if motor is not None:
        # One winding from the supply to a velocity-controlled voltage source.
        # The same SI constant maps current to effort and velocity to back EMF.
        step, speed, gain = motor
        lines.extend([f"Vspeed 3 0 {number(speed)}", f"Eback 2 0 3 0 {number(gain)}"])
        nodes.add(2)
    for i, resistor in enumerate(request["resistors"]):
        a, b, ohms = resistor
        if any(type(n) is not int or n < 0 for n in (a, b)) or a == b:
            raise ValueError("Expected distinct nonnegative integer nodes")
        if motor is not None:
            a, b = 1, 2
        nodes.update([a, b])
        lines.append(f"R{i} {a} {b} {number(ohms, positive=True)}")
    if len(lines) == 2:
        raise ValueError("Circuit requires resistors")
    signals = [f"v({n})" for n in sorted(nodes - {0})]
    lines.extend(
        [
            ".control",
            "set wr_singlescale",
            "set numdgt=16",
            "op",
            "wrdata result.dat i(vsupply) " + " ".join(signals),
            "quit",
            ".endc",
            ".end",
        ]
    )
    root = Path(job.output) / job.record["run_id"] / "circuit"
    if motor is not None:
        root = root / f"exchange-{step}"
    root.mkdir(parents=True)
    netlist = root / "circuit.cir"
    netlist.write_text("\n".join(lines) + "\n")
    job.fingerprint(netlist)
    log = native(job, root, "ngspice", ["-n", "-b", netlist.name])
    if any(error in log.lower() for error in ("singular matrix", "error:", "failed")):
        raise RuntimeError("Invalid circuit operating point")
    data = np.loadtxt(root / "result.dat")
    if data.shape != (2 + len(signals),) or not np.isfinite(data).all():
        raise ValueError("Incomplete DC result")
    current = -float(data[1])
    if (
        motor is None
        and "limit_A" in request
        and abs(current) > number(request["limit_A"], positive=True)
    ):
        job.findings.append(
            dict(check="overcurrent", message=f"Supply exceeds {request['limit_A']} A")
        )
    if motor is None:
        job.gate["limits"].append(
            "DC operating point with one ideal supply. Initial current assumes zero speed."
        )
    return dict(
        current_A=current,
        supply_W=voltage * current,
        node_V=dict(zip(signals, data[2:].tolist())),
    )
