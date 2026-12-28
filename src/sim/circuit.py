"""Generated ngspice operating points. No user netlist or control language."""
from pathlib import Path
import numpy as np

from .study import native, number, check_keys


def circuit(job, request):
    check_keys(request, "voltage_V resistors", "limit_A supply_class")
    voltage = number(request["voltage_V"])
    lines = ["RealityCAD DC", f"Vsupply 1 0 {voltage}"]
    nodes = {0, 1}
    for i, resistor in enumerate(request["resistors"]):
        a, b, ohms = resistor
        if any(type(n) is not int or n < 0 for n in (a, b)) or a == b:
            raise ValueError("Expected distinct nonnegative integer nodes")
        nodes.update([a, b])
        lines.append(f"R{i} {a} {b} {number(ohms, positive=True)}")
    if len(lines) == 2:
        raise ValueError("Circuit requires resistors")
    signals = [f"v({n})" for n in sorted(nodes-{0})]
    lines.extend([".control", "set wr_singlescale", "set numdgt=16", "op",
                  "wrdata result.dat i(vsupply) "+" ".join(signals), "quit", ".endc", ".end"])
    root = Path(job.output)/job.record["run_id"]/"circuit"
    root.mkdir(parents=True)
    netlist = root/"circuit.cir"
    netlist.write_text("\n".join(lines)+"\n")
    job.fingerprint(netlist)
    log = native(job, root, "ngspice", ["-n", "-b", netlist.name])
    if any(error in log.lower() for error in ("singular matrix", "error:", "failed")):
        raise RuntimeError("Invalid circuit operating point")
    data = np.loadtxt(root/"result.dat")
    if data.shape != (2+len(signals),) or not np.isfinite(data).all():
        raise ValueError("Incomplete DC result")
    current = -float(data[1])
    if "limit_A" in request and abs(current) > number(request["limit_A"], positive=True):
        job.findings.append(dict(check="overcurrent", message=f"Supply exceeds {request['limit_A']} A"))
    job.gate["limits"].append("DC resistors with one ideal supply. No transients, winding inductance or back EMF.")
    return dict(current_A=current, supply_W=voltage*current,
                node_V=dict(zip(signals, data[2:].tolist())))
