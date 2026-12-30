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


def solve(
    job,
    name,
    spec,
    lines,
    signals,
    initial=False,
    *,
    max_step=None,
    magnetic_models=False,
):
    dt, steps = grid(spec)
    root = Path(job.output) / job.record["run_id"] / name
    root.mkdir(parents=True)
    if magnetic_models:
        from .hysteresis import load_models

        load_models(job, root)
    names = " ".join(signals.values())
    lines.extend(
        [
            ".control",
            "set wr_singlescale",
            "set numdgt=16",
            f"tran {dt} {dt * steps} 0 {max_step or dt}" + (" uic" if initial else ""),
            "wrdata raw.dat " + names,
            "linearize",
            "wrdata grid.dat " + names,
            "quit",
            ".endc",
            ".end",
        ]
    )
    path = root / "network.cir"
    path.write_text("\n".join(lines) + "\n")
    job.fingerprint(path)
    log = native(job, root, "ngspice", ["-n", "-b", path.name])
    if any(
        x in log.lower() for x in ("error:", "singular matrix", "failed", "aborted")
    ):
        raise ValueError(f"Unresolved {name} network, see {root}/ngspice.log")

    def read(file):
        data = np.loadtxt(root / file, ndmin=2)
        if data.shape[1] != len(signals) + 1 or not np.isfinite(data).all():
            raise ValueError(f"Invalid {file}")
        return data

    raw, aligned = read("raw.dat"), read("grid.dat")
    if len(aligned) != steps + 1 or not np.allclose(
        aligned[:, 0], np.arange(steps + 1) * dt, rtol=1e-12, atol=0
    ):
        raise ValueError("Incomplete ngspice time grid")
    # With UIC the first raw sample follows t=0. Never display extrapolated initial values.
    history = [
        dict(time_s=i * dt, **dict(zip(signals, row[1:].tolist(), strict=True)))
        for i, row in enumerate(aligned)
        if i or not initial
    ]
    if not name.startswith(("winding-", "piston-")):
        job.gate["limits"].append(
            f"{name} uses ngspice linearize for display. Raw adaptive samples retained for checks."
        )
    return dict(
        history=history,
        raw_time_s=raw[:, 0].tolist(),
        raw={key: raw[:, i + 1].tolist() for i, key in enumerate(signals)},
    )


def core_curve(core):
    """Tabulate NI versus common flux at every material breakpoint.

    With no leakage, flux is identical in series sections. Ampere's law
    gives NI = sum(length * H(flux / area)). The union of knots preserves
    every linear segment within the intersection of the supplied domains.
    """
    if "sections" in core:
        check_keys(core, "nodes turns sections")
        sections = core["sections"]
        if not isinstance(sections, list) or not sections:
            raise ValueError("Supply at least one core section")
        for section in sections:
            check_keys(section, "area_m2 path_m bh source", "max_T")
    else:
        check_keys(core, "nodes turns area_m2 path_m bh source", "max_T")
        sections = [core]
    curves = []
    for section in sections:
        label(section["source"])
        area = number(section["area_m2"], positive=True)
        length = number(section["path_m"], positive=True)
        curve = [(number(h), number(b)) for h, b in section["bh"]]
        if (
            len(curve) < 2
            or curve[0] != (0, 0)
            or any(h1 >= h2 or b1 >= b2 for (h1, b1), (h2, b2) in zip(curve, curve[1:]))
        ):
            raise ValueError("Supply increasing H and B from the origin")
        h, b = np.array(curve).T
        curves.append((b * area, h * length))
    bound = min(x[-1] for x, _ in curves)
    flux = np.unique(np.concatenate([x[x <= bound] for x, _ in curves]))
    mmf = sum(np.interp(flux, x, y) for x, y in curves)
    if not np.all(np.isfinite(mmf)) or not np.all(np.diff(mmf) > 0) or len(flux) < 2:
        raise ValueError("Invalid magnetic path")
    return sections, list(zip(mmf.tolist(), (flux / sections[0]["area_m2"]).tolist()))


def transient(job, spec):
    if "device_test" in spec:
        from .device_test import pulse_study

        return pulse_study(job, spec)
    check_keys(
        spec,
        "dt_s steps voltage_V resistors",
        "capacitors inductors mutual waveform switches limit_A cores max_step_s",
    )
    dt, steps = grid(spec)
    voltage = number(spec["voltage_V"])
    lines = ["RealityCAD transient"]
    if "waveform" in spec:
        points = []
        last = -1
        for time, value in spec["waveform"]:
            if (
                not last < number(time) <= dt * steps
                or time < 0
                or abs(number(value)) > abs(voltage)
            ):
                raise ValueError(
                    "Invalid source time or voltage outside declared magnitude"
                )
            points.append(f"{time} {value}")
            last = time
        if not points or spec["waveform"][0][0] != 0:
            raise ValueError("Start source waveform at zero seconds")
        lines.append("Vsupply 1 0 PWL(" + " ".join(points) + ")")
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
            lines.append(f"{prefix}{i} {pair(a, b)} {number(value, positive=True)}")
            if prefix == "L":
                signals[f"L{i}_A"] = f"i(l{i})"
    paths = []
    hysteretic = any("hysteresis" in c for c in spec.get("cores", []))
    if hysteretic:
        from .hysteresis import winding, audit

        lines.extend([".control", "pre_codemodel ./xtradev.cm", ".endc"])
    for i, core in enumerate(spec.get("cores", [])):
        a, b = core["nodes"]
        pair(a, b)
        turns = core["turns"]
        if type(turns) is not int or turns < 1:
            raise ValueError("Positive integer turns required")
        if "hysteresis" in core:
            winding(core, i, lines, signals)
            paths.append(([core], None))
            continue
        sections, curve = core_curve(core)
        paths.append((sections, curve[-1][0]))
        area = sections[0]["area_m2"]
        scale = area * turns
        signed = [(-h, -v) for h, v in reversed(curve[1:])] + curve
        table = ",".join(f"{h},{v}" for h, v in signed)
        # Numerical voltage represents B. The measuring branch gives N*A*dB/dt
        # through ngspice's capacitive companion and current-controlled source.
        lines.extend(
            [
                f"Vsense{i} {a} pole{i} 0",
                f"Hcoil{i} pole{i} {b} Vmeter{i} 1",
                f"Bfield{i} induction{i} 0 V=pwl(i(Vsense{i})*{turns},{table})",
                f"Vmeter{i} induction{i} flux{i} 0",
                f"Cflux{i} flux{i} 0 {scale}",
            ]
        )
        signals[f"core{i}_A"] = f"i(vsense{i})"
        if "sections" in core:
            for j, section in enumerate(sections):
                ratio = area / section["area_m2"]
                lines.append(f"Esection{i}_{j} section{i}_{j} 0 induction{i} 0 {ratio}")
                signals[f"core{i}_section{j}_T"] = f"v(section{i}_{j})"
        else:
            signals[f"core{i}_T"] = f"v(induction{i})"
    for i, (a, b, k) in enumerate(spec.get("mutual", [])):
        if a == b or any(
            type(x) is not int or not 0 <= x < len(spec["inductors"]) for x in (a, b)
        ):
            raise ValueError("Invalid inductor indices")
        if not 0 < number(k) <= 1:
            raise ValueError("Invalid mutual coupling")
        lines.append(f"K{i} L{a} L{b} {k}")
    for i, (a, b, c, d, threshold, on, off) in enumerate(spec.get("switches", [])):
        if not number(on, positive=True) < number(off, positive=True):
            raise ValueError("Switch on resistance must be below off resistance")
        lines.extend(
            [
                f"S{i} {pair(a, b)} {pair(c, d)} sw{i}",
                f".model sw{i} SW(Ron={on} Roff={off} Vt={number(threshold)})",
            ]
        )
    signals.update({f"node_{n}_V": f"v({n})" for n in sorted(nodes - {0})})
    maximum = min(dt, number(spec.get("max_step_s", dt), positive=True))
    out = solve(
        job,
        "transient",
        spec,
        lines,
        signals,
        max_step=maximum,
        magnetic_models=hysteretic,
    )
    for row in out["history"]:
        row["supply_A"] *= -1
    out["raw"]["supply_A"] = [-v for v in out["raw"]["supply_A"]]
    for i, core in enumerate(spec.get("cores", [])):
        sections, max_mmf = paths[i]
        if (
            max_mmf is not None
            and max(map(abs, out["raw"][f"core{i}_A"])) * core["turns"] > max_mmf
        ):
            raise ValueError(f"Core {i} left supplied B-H curve")
        for j, section in enumerate(sections):
            key = f"core{i}_section{j}_T" if "sections" in core else f"core{i}_T"
            bmax = max(map(abs, out["raw"][key]))
            if "max_T" in section and bmax > number(section["max_T"], positive=True):
                job.findings.append(
                    dict(
                        check="core flux",
                        message=f"{key} reached {bmax:g} T above supplied limit",
                    )
                )
        if "hysteresis" in core:
            audit(job, out, core, i)
            job.gate["limits"].append(
                "XSPICE core mode 2. Lumped closed path with symmetric hysteresis, "
                "fixed saturation and smoothed corners. No spatial field, eddy losses or temperature feedback."
            )
            continue
        job.gate["limits"].append(
            "Closed magnetic path, common flux through uniform series sections. "
            "Odd, piecewise-linear B-H relation. No fringing, hysteresis, eddy losses, "
            "leakage field or return coupling to Magpylib."
        )
    peak = max(map(abs, out["raw"]["supply_A"]))
    if "limit_A" in spec and peak > number(spec["limit_A"], positive=True):
        job.findings.append(
            dict(
                check="overcurrent",
                message=f"Transient supply peak {peak:g} A exceeds limit",
            )
        )
    job.gate["limits"].append(
        "Lumped RLC and voltage-controlled switching. Mutual inductance only, no radiated EMI."
    )
    return dict(**out, peak_A=peak)


def joint_samples(job, spec, name):
    trace = job.record["scenario"]["studies"]["mechanism"]["history"]
    if len(trace) != spec["steps"] + 1 or any(
        row["time_s"] != i * spec["dt_s"] for i, row in enumerate(trace)
    ):
        raise ValueError("Motion and network clocks must match")
    if name not in trace[0]["joints"]:
        raise ValueError("A slide or hinge is required")
    return [row["joints"][name] for row in trace]


def valve_sources(job, spec, ids, lines):
    series = []
    for i, valve in enumerate(spec.get("valves", [])):
        check_keys(valve, "between joint curve")
        a, b = valve["between"]
        if a == b or valve["joint"] in ids:
            raise ValueError("Valve requires distinct voids and a separate moving part")
        points = [(number(x), number(y)) for x, y in valve["curve"]]
        if (
            len(points) < 2
            or any(y < 0 for x, y in points)
            or any(x >= z for (x, _), (z, _) in zip(points, points[1:]))
        ):
            raise ValueError(
                "Increasing valve positions and nonnegative conductance required"
            )
        x, y = zip(*points)
        positions = [s["position"] for s in joint_samples(job, spec, valve["joint"])]
        if min(positions) < x[0] or max(positions) > x[-1]:
            raise ValueError("Valve position outside supplied conductance curve")
        values = np.interp(positions, x, y).tolist()
        series.append(values)
        waveform = " ".join(f"{k * spec['dt_s']} {v}" for k, v in enumerate(values))
        lines.append(f"Vvalve{i} valve{i} 0 PWL({waveform})")
        lines.append(f"Bvalve{i} {ids[a]} {ids[b]} I=v(valve{i})*v({ids[a]},{ids[b]})")
    if series:
        job.gate["limits"].append(
            "Conductance interpolated at sampled joint positions, then linearly "
            "between samples. No pressure reaction on the actuator or flow regime correction."
        )
    return series


def resistor_losses(job, spec, indices, destination, assigned, lines):
    scenario = job.record["scenario"]
    circuit = scenario["request"]["transient"]
    if grid(circuit) != grid(spec):
        raise ValueError("Transient circuit and heat clocks must match")
    trace = scenario["studies"]["transient"]
    times = trace["raw_time_s"]
    if not isinstance(indices, list) or not indices:
        raise ValueError("List the transient resistor indices for this node")
    for index in indices:
        if (
            type(index) is not int
            or not 0 <= index < len(circuit["resistors"])
            or index in assigned
        ):
            raise ValueError("Use each valid transient resistor index at most once")
        assigned.add(index)
        a, b, resistance = circuit["resistors"][index]

        def voltage(n):
            return np.asarray(trace["raw"][f"node_{n}_V"]) if n else 0.0

        drop = voltage(a) - voltage(b)
        samples = zip(times, drop, strict=True)
        lines.append(f"Vdrop{index} drop{index} 0 PWL(")
        lines.extend(f"+ {time} {value}" for time, value in samples)
        lines.append("+ )")
        lines.append(f"Bloss{index} 0 {destination} I=v(drop{index})^2/{resistance}")
    job.gate["limits"].append(
        "Resistor heating uses linearly interpolated adaptive voltage drops squared "
        "over constant resistance. No return temperature dependence or switch losses."
    )


def winding_losses(job, spec, destination, key, lines):
    scenario = job.record["scenario"]
    raw = scenario["studies"].get("mechanism", {}).get("joule_history", {})
    if key + "_W" not in raw or grid(spec) != grid(scenario["request"]["mechanism"]):
        raise ValueError(
            f"{key} heat requires a solved inductive path and matching clocks"
        )
    lines.append(f"I{key}heat 0 {destination} PWL(")
    lines.extend(
        f"+ {time} {power}"
        for time, power in zip(raw["time_s"], raw[key + "_W"], strict=True)
    )
    lines.append("+ )")
    job.gate["limits"].append(
        f"{key} heat applied to one declared node. Linear interpolation of "
        "adaptive ngspice Joule power samples. No temperature feedback from this network."
    )


def network(job, spec, thermal):
    kind = "heat" if thermal else "vacuum"
    check_keys(
        spec,
        "steps dt_s nodes links source",
        "ambient_C radiation_links" if thermal else "valves",
    )
    label(spec["source"])
    dt, steps = grid(spec)
    lines = ["RealityCAD " + kind]
    signals, ids, initial = {}, {}, {}
    assigned = set()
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
            check_keys(
                node,
                "initial_C capacity_J_K loss_W_K",
                "watts motor circuit radiation_W_K4 touchable damping_heat dry_friction_heat ring_heat bridge_heat transient_resistors dew_point_C",
            )
            capacity = number(node["capacity_J_K"], positive=True)
            initial[part] = number(node["initial_C"])
            if initial[part] < -273.15:
                raise ValueError("Temperature below absolute zero")
            sink = number(node["loss_W_K"])
            power = number(node.get("watts", 0))
            studies = job.record["scenario"]["studies"]
            if any(
                type(node.get(k, False)) is not bool
                for k in (
                    "motor",
                    "circuit",
                    "touchable",
                    "damping_heat",
                    "dry_friction_heat",
                    "ring_heat",
                    "bridge_heat",
                )
            ):
                raise ValueError("Expected boolean heat options")
            if "transient_resistors" in node:
                resistor_losses(
                    job, spec, node["transient_resistors"], i, assigned, lines
                )
            if node.get("damping_heat") or node.get("dry_friction_heat"):
                scenario = job.record["scenario"]
                if (
                    "bearing" in scenario["request"]["mechanism"]
                    and scenario["exchange"]["motor"] == part
                ):
                    raise ValueError("Bearing already absorbs the driven joint losses")
                trace = joint_samples(job, spec, part)
                losses = [0.0] * len(trace)
                if node.get("damping_heat"):
                    losses = [s["damping_W"] for s in trace]
                if node.get("dry_friction_heat"):
                    if not all("dry_friction_W" in s for s in trace):
                        raise ValueError(
                            f"{part} requires joint frictionloss for dry friction heat"
                        )
                    losses = [
                        p + s["dry_friction_W"]
                        for p, s in zip(losses, trace, strict=True)
                    ]
                points = " ".join(f"{k * dt} {w}" for k, w in enumerate(losses))
                lines.append(f"Idamping{i} 0 {i} PWL({points})")
                job.gate["limits"].append(
                    f"{part} absorbs the selected joint losses. Positive dissipation "
                    "is interpolated between samples. Collision friction, wear and heat partition excluded."
                )
            if node.get("circuit"):
                power += studies["circuit"]["supply_W"]
            for key in ("ring", "bridge"):
                if node.get(key + "_heat"):
                    if key in assigned:
                        raise ValueError(f"Assign {key} heat to only one node")
                    winding_losses(job, spec, i, key, lines)
                    assigned.add(key)
            if node.get("motor"):
                if (
                    "winding" in job.record["scenario"]["request"]["mechanism"]
                    or node.get("circuit")
                    or job.record["scenario"]["exchange"]["motor"] != part
                ):
                    raise ValueError("Use motor losses only on the driven part")
                trace = studies["mechanism"]["history"]
                if len(trace) != steps + 1 or trace[1]["time_s"] != dt:
                    raise ValueError("Motor and heat clocks must match")
                if "inductive" in job.record["scenario"]["request"]["mechanism"]:
                    winding_losses(job, spec, i, "winding", lines)
                    assigned.add("winding")
                else:
                    resistance = job.record["scenario"]["request"]["circuit"][
                        "resistors"
                    ][0][2]
                    points = [
                        f"{r['time_s']} {resistance * r['electrical']['current_A'] ** 2}"
                        for r in trace
                    ]
                    lines.append(f"Imotor{i} 0 {i} PWL(" + " ".join(points) + ")")
            if "radiation_W_K4" in node:
                factor = number(node["radiation_W_K4"], positive=True)
                lines.append(
                    f"Brad{i} {i} 0 I={factor}*((v({i})+273.15)^4-(v(ambient)+273.15)^4)"
                )
        else:
            check_keys(
                node,
                "initial_Pa",
                "pump_m3_s pump_curve leak_Pa_m3_s outgas_Pa_m3_s outgas_profile "
                "max_final_Pa pump_off_step max_exposure_Pa_s",
            )
            if ("pump_m3_s" in node) == ("pump_curve" in node):
                raise ValueError("Choose constant pump speed or a pressure-speed curve")
            if "outgas_profile" in node:
                if "outgas_Pa_m3_s" in node:
                    raise ValueError("Choose one outgassing source")
                profile = [(number(t), number(q)) for t, q in node["outgas_profile"]]
                if (
                    not profile
                    or profile[0][0] != 0
                    or profile[-1][0] < steps * dt
                    or any(q < 0 for t, q in profile)
                    or any(a[0] >= b[0] for a, b in zip(profile, profile[1:]))
                ):
                    raise ValueError(
                        "Nonnegative outgas profile must span the simulation in increasing seconds"
                    )
                lines.append(
                    f"Igas{i} 0 {i} PWL("
                    + " ".join(f"{t} {q}" for t, q in profile)
                    + ")"
                )
            capacity = job.parts[part].volume * 1e-9
            initial[part] = number(node["initial_Pa"])
            sink = number(node.get("pump_m3_s", 0))
            loads = [number(node.get(k, 0)) for k in ("leak_Pa_m3_s", "outgas_Pa_m3_s")]
            if min(initial[part], *loads) < 0:
                raise ValueError("Negative pressure or gas load")
            power = sum(loads)
        if sink < 0:
            raise ValueError("Negative conductance")
        lines.extend(
            [f"C{i} {i} 0 {capacity} IC={initial[part]}", f"I{i} 0 {i} {power}"]
        )
        if not thermal and ("pump_off_step" in node or "pump_curve" in node):
            off = node.get("pump_off_step", steps)
            if type(off) is not int or not 0 <= off <= steps:
                raise ValueError("Pump shutdown must be on the requested time grid")
            speed = str(sink)
            if "pump_curve" in node:
                curve = [(number(p), number(s)) for p, s in node["pump_curve"]]
                if (
                    len(curve) < 2
                    or any(min(p, s) < 0 for p, s in curve)
                    or any(a[0] >= b[0] for a, b in zip(curve, curve[1:]))
                ):
                    raise ValueError(
                        "Increasing pressures and nonnegative pump speeds required"
                    )
                speed = f"pwl(v({i})," + ",".join(f"{p},{s}" for p, s in curve) + ")"
            enabled = f"(time < {off * dt})*" if "pump_off_step" in node else ""
            lines.append(f"Bpump{i} {i} 0 I={enabled}{speed}*v({i})")
        elif sink:
            lines.append(
                f"R{i} {i} " + ("ambient" if thermal else "0") + f" {1 / sink}"
            )
    if assigned:
        # Resolve sub-frame Joule energy against test_transient_loss_between_frames.
        job.gate["limits"].append(
            "Resistor heat solve uses ngspice reltol=1e-7, abstol=1e-12, vntol=1e-9. No error bound."
        )
        lines.append(".options reltol=1e-7 abstol=1e-12 vntol=1e-9")
    if not ids:
        raise ValueError("No network nodes")
    for j, (a, b, conductance) in enumerate(spec["links"]):
        if a == b:
            raise ValueError("Self-linked network node")
        lines.append(
            f"Rlink{j} {ids[a]} {ids[b]} {1 / number(conductance, positive=True)}"
        )
    for j, (a, b, factor) in enumerate(spec.get("radiation_links", [])):
        if a == b:
            raise ValueError("Self-linked radiation node")
        u, v = ids[a], ids[b]
        lines.append(
            f"Bpair{j} {u} {v} I={number(factor, positive=True)}*"
            f"((v({u})+273.15)^4-(v({v})+273.15)^4)"
        )
    if spec.get("radiation_links"):
        job.gate["limits"].append(
            "User-supplied pairwise radiation coefficients. No CAD view-factor calculation."
        )
    valves = valve_sources(job, spec, ids, lines)
    out = solve(job, kind, spec, lines, signals, initial=True)
    if valves:
        out["valves_m3_s"] = valves
    out["history"].insert(0, dict(time_s=0, **initial))
    for part, node in spec["nodes"].items():
        values = [initial[part], *out["raw"][part]]
        if not thermal and "pump_curve" in node:
            if (
                min(values) < node["pump_curve"][0][0]
                or max(values) > node["pump_curve"][-1][0]
            ):
                raise ValueError(f"{part} pressure left supplied pump curve")
        if not thermal and "max_exposure_Pa_s" in node:
            exposure = float(np.trapezoid(values, [0, *out["raw_time_s"]]))
            out.setdefault("exposure_Pa_s", {})[part] = exposure
            if exposure > number(node["max_exposure_Pa_s"], positive=True):
                job.findings.append(
                    dict(
                        check="gas exposure",
                        parts=[part],
                        message=f"{part} integrated pressure {exposure:g} Pa s exceeds supplied limit",
                    )
                )
            job.gate["limits"].append(
                "Pressure exposure by trapezoidal integration of adaptive samples. "
                "Single declared gas balance. No sticking coefficient or deposited film prediction."
            )
        if thermal:
            if min(values) < -273.15:
                raise ValueError("Network temperature below absolute zero")
            if "dew_point_C" in node:
                dew = number(node["dew_point_C"])
                if dew < -273.15:
                    raise ValueError("Invalid dew point")
                margin = min(values) - dew
                out.setdefault("dew_margin_C", {})[part] = margin
                job.gate["limits"].append(
                    "Dew-point comparison uses lumped temperatures and supplied "
                    "constant dew point. No surface film or condensation rate calculation."
                )
                if margin <= 0:
                    t = [0, *out["raw_time_s"]][values.index(min(values))]
                    job.findings.append(
                        dict(
                            check="condensation risk",
                            parts=[part],
                            message=f"{part} reaches {min(values):g} °C at {t:g} s, dew point {dew:g} °C",
                        )
                    )
            if (
                node.get("touchable", True)
                and max(values) > job.policy["maxima"]["touch_C"]
            ):
                job.findings.append(
                    dict(
                        check="touch temperature",
                        parts=[part],
                        message=f"{part} lumped temperature reaches {max(values):g} °C above touch limit",
                    )
                )
            if not node.get("touchable", True):
                job.gate["skipped"]["touch " + part] = "Declared inaccessible"
        elif min(values) < 0:
            raise ValueError("Nonphysical network pressure")
        elif "max_final_Pa" in node and values[-1] > number(
            node["max_final_Pa"], positive=True
        ):
            job.findings.append(
                dict(
                    check="vacuum",
                    parts=[part],
                    message=f"{part} final pressure {values[-1]:g} Pa exceeds target",
                )
            )
    job.gate["limits"].append(
        "Lumped heat balance, uniform nodes and one-way applied losses. No internal gradients."
        if thermal
        else "Isothermal linear gas balance. Solids represent voids. Piecewise linear pump curves and gas profiles when supplied. No regime transitions."
    )
    return dict(**out, units="°C" if thermal else "Pa")
