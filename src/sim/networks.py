"""Generate typed ngspice networks. SI values, no user-supplied SPICE expressions."""
from pathlib import Path
import numpy as np

from .study import native, number, check_keys
from .evidence import label


def grid(spec):
    steps = spec["steps"]
    if type(steps) is not int or steps <= 0:
        raise ValueError("Positive step count required")
    return number(spec["dt_s"], positive=True), steps


def solve(job, name, spec, lines, signals, initial=False):
    dt, steps = grid(spec)
    root = Path(job.output)/job.record["run_id"]/name
    root.mkdir(parents=True)
    names = " ".join(signals.values())
    lines.extend([".control", "set wr_singlescale", "set numdgt=16",
                  f"tran {dt} {dt*steps} 0 {dt}"+(" uic" if initial else ""),
                  "wrdata raw.dat "+names, "linearize", "wrdata grid.dat "+names,
                  "quit", ".endc", ".end"])
    path = root/"network.cir"
    path.write_text("\n".join(lines)+"\n")
    job.fingerprint(path)
    log = native(job, root, "ngspice", ["-n", "-b", path.name])
    if any(x in log.lower() for x in ("error:", "singular matrix", "failed", "aborted")):
        raise ValueError(f"Unresolved {name} network, see {root}/ngspice.log")
    def read(file):
        data = np.loadtxt(root/file, ndmin=2)
        if data.shape[1] != len(signals)+1 or not np.isfinite(data).all():
            raise ValueError(f"Invalid {file}")
        return data
    raw, aligned = read("raw.dat"), read("grid.dat")
    if len(aligned) != steps+1 or not np.allclose(aligned[:, 0], np.arange(steps+1)*dt,
                                                 rtol=1e-12, atol=0):
        raise ValueError("Incomplete ngspice time grid")
    # With UIC the first raw sample follows t=0. Never display extrapolated initial values.
    history = [dict(time_s=i*dt, **dict(zip(signals, row[1:].tolist(), strict=True)))
               for i, row in enumerate(aligned) if i or not initial]
    if not name.startswith("winding-"):
        job.gate["limits"].append(f"{name} uses ngspice linearize for display. Raw adaptive samples retained for checks.")
    return dict(history=history, raw_time_s=raw[:, 0].tolist(),
                raw={key: raw[:, i+1].tolist() for i, key in enumerate(signals)})


def transient(job, spec):
    check_keys(spec, "dt_s steps voltage_V resistors", "capacitors inductors mutual waveform switches limit_A")
    dt, steps = grid(spec)
    voltage = number(spec["voltage_V"])
    lines = ["RealityCAD transient"]
    if "waveform" in spec:
        points = []
        last = -1
        for time, value in spec["waveform"]:
            if not last < number(time) <= dt*steps or time < 0 or abs(number(value)) > abs(voltage):
                raise ValueError("Invalid source time or voltage outside declared magnitude")
            points.append(f"{time} {value}")
            last = time
        if not points or spec["waveform"][0][0] != 0:
            raise ValueError("Start source waveform at zero seconds")
        lines.append("Vsupply 1 0 PWL("+" ".join(points)+")")
    else:
        lines.append(f"Vsupply 1 0 {voltage}")
    nodes = {0, 1}
    def pair(a, b):
        if any(type(n) is not int or n < 0 for n in (a, b)) or a == b:
            raise ValueError("Invalid node pair")
        nodes.update([a, b])
        return f"{a} {b}"
    signals = {"supply_A": "i(vsupply)"}
    for key, prefix in [("resistors", "R"), ("capacitors", "C"), ("inductors", "L")]:
        for i, (a, b, value) in enumerate(spec.get(key, [])):
            lines.append(f"{prefix}{i} {pair(a,b)} {number(value, positive=True)}")
            if prefix == "L":
                signals[f"L{i}_A"] = f"i(l{i})"
    for i, (a, b, k) in enumerate(spec.get("mutual", [])):
        if a == b or any(type(x) is not int or not 0 <= x < len(spec["inductors"]) for x in (a, b)):
            raise ValueError("Invalid inductor indices")
        if not 0 < number(k) <= 1:
            raise ValueError("Invalid mutual coupling")
        lines.append(f"K{i} L{a} L{b} {k}")
    for i, (a, b, c, d, threshold, on, off) in enumerate(spec.get("switches", [])):
        if not number(on, positive=True) < number(off, positive=True):
            raise ValueError("Switch on resistance must be below off resistance")
        lines.extend([f"S{i} {pair(a,b)} {pair(c,d)} sw{i}",
                      f".model sw{i} SW(Ron={on} Roff={off} Vt={number(threshold)})"])
    signals.update({f"node_{n}_V": f"v({n})" for n in sorted(nodes-{0})})
    out = solve(job, "transient", spec, lines, signals)
    for row in out["history"]:
        row["supply_A"] *= -1
    out["raw"]["supply_A"] = [-v for v in out["raw"]["supply_A"]]
    peak = max(map(abs, out["raw"]["supply_A"]))
    if "limit_A" in spec and peak > number(spec["limit_A"], positive=True):
        job.findings.append(dict(check="overcurrent", message=f"Transient supply peak {peak:g} A exceeds limit"))
    job.gate["limits"].append("Lumped RLC and voltage-controlled switching. Mutual inductance only, no radiated EMI.")
    return dict(**out, peak_A=peak)


def network(job, spec, thermal):
    kind = "heat" if thermal else "vacuum"
    check_keys(spec, "steps dt_s nodes links source", "ambient_C" if thermal else "")
    label(spec["source"])
    dt, steps = grid(spec)
    lines = ["RealityCAD "+kind]
    signals, ids, initial = {}, {}, {}
    if thermal:
        ambient = number(spec["ambient_C"])
        if ambient < -273.15:
            raise ValueError("Invalid ambient temperature")
        lines.append(f"Vambient ambient 0 {ambient}")
    for i, (part, node) in enumerate(spec["nodes"].items(), 1):
        if part not in job.parts:
            raise ValueError(f"Unknown solid {part}")
        ids[part] = i
        signals[part] = f"v({i})"
        if thermal:
            check_keys(node, "initial_C capacity_J_K loss_W_K", "watts motor circuit radiation_W_K4 touchable")
            capacity = number(node["capacity_J_K"], positive=True)
            initial[part] = number(node["initial_C"])
            if initial[part] < -273.15:
                raise ValueError("Temperature below absolute zero")
            sink = number(node["loss_W_K"])
            power = number(node.get("watts", 0))
            studies = job.record["scenario"]["studies"]
            if any(type(node.get(k, False)) is not bool for k in ("motor", "circuit", "touchable")):
                raise ValueError("Expected boolean heat options")
            if node.get("circuit"):
                power += studies["circuit"]["supply_W"]
            if node.get("motor"):
                if "winding" in job.record["scenario"]["request"]["mechanism"] or node.get("circuit") or job.record["scenario"]["exchange"]["motor"] != part:
                    raise ValueError("Use motor losses only on the driven part")
                trace = studies["mechanism"]["history"]
                if len(trace) != steps+1 or trace[1]["time_s"] != dt:
                    raise ValueError("Motor and heat clocks must match")
                resistance = job.record["scenario"]["request"]["circuit"]["resistors"][0][2]
                points = [f"{r['time_s']} {resistance*r['electrical']['current_A']**2}" for r in trace]
                lines.append(f"Imotor{i} 0 {i} PWL("+" ".join(points)+")")
            if "radiation_W_K4" in node:
                factor = number(node["radiation_W_K4"], positive=True)
                lines.append(f"Brad{i} {i} 0 I={factor}*((v({i})+273.15)^4-(v(ambient)+273.15)^4)")
        else:
            check_keys(node, "initial_Pa pump_m3_s", "leak_Pa_m3_s outgas_Pa_m3_s max_final_Pa pump_off_step")
            capacity = job.parts[part].volume*1e-9
            initial[part] = number(node["initial_Pa"])
            sink = number(node["pump_m3_s"])
            loads = [number(node.get(k, 0)) for k in ("leak_Pa_m3_s", "outgas_Pa_m3_s")]
            if min(initial[part], *loads) < 0:
                raise ValueError("Negative pressure or gas load")
            power = sum(loads)
        if sink < 0:
            raise ValueError("Negative conductance")
        lines.extend([f"C{i} {i} 0 {capacity} IC={initial[part]}", f"I{i} 0 {i} {power}"])
        if not thermal and "pump_off_step" in node:
            off = node["pump_off_step"]
            if type(off) is not int or not 0 <= off <= steps:
                raise ValueError("Pump shutdown must be on the requested time grid")
            lines.append(f"Bpump{i} {i} 0 I=(time < {off*dt})*{sink}*v({i})")
        elif sink:
            lines.append(f"R{i} {i} "+("ambient" if thermal else "0")+f" {1/sink}")
    if not ids:
        raise ValueError("No network nodes")
    for j, (a, b, conductance) in enumerate(spec["links"]):
        if a == b:
            raise ValueError("Self-linked network node")
        lines.append(f"Rlink{j} {ids[a]} {ids[b]} {1/number(conductance, positive=True)}")
    out = solve(job, kind, spec, lines, signals, initial=True)
    out["history"].insert(0, dict(time_s=0, **initial))
    for part, node in spec["nodes"].items():
        values = [initial[part], *out["raw"][part]]
        if thermal:
            if node.get("touchable", True) and max(values) > job.policy["maxima"]["touch_C"]:
                job.findings.append(dict(check="touch temperature", parts=[part],
                    message=f"{part} lumped temperature reaches {max(values):g} °C above touch limit"))
            if not node.get("touchable", True):
                job.gate["skipped"]["touch "+part] = "Declared inaccessible"
        elif min(values) < 0:
            raise ValueError("Nonphysical network pressure")
        elif "max_final_Pa" in node and values[-1] > number(node["max_final_Pa"], positive=True):
            job.findings.append(dict(check="vacuum", parts=[part],
                message=f"{part} final pressure {values[-1]:g} Pa exceeds target"))
    job.gate["limits"].append("Lumped heat balance, uniform nodes and one-way applied losses. No internal gradients."
        if thermal else "Isothermal linear gas balance. Solids represent voids. Constant pump speeds and gas loads, no regime transitions.")
    return dict(**out, units="°C" if thermal else "Pa")
