"""Continuous ngspice inductive switching tests with typed input only."""

import numpy as np

from .study import check_keys, number
from .evidence import label
from .networks import grid, solve


def pulse_study(job, spec):
    check_keys(
        spec,
        "steps dt_s voltage_V resistors max_step_s device_test",
        "limit_A supply_class",
    )
    dt, steps = grid(spec)
    bus = number(spec["voltage_V"], positive=True)
    maximum = number(spec["max_step_s"], positive=True)
    test = spec["device_test"]
    check_keys(
        test,
        "source inductance_H gate_V gate_ohm rise_s fall_s pulses_s mosfet breakdown",
        "freewheel max_vds_V max_breakdown_J max_recovery_A",
    )
    label(test["source"])
    (resistor,) = spec["resistors"]
    a, b, r = resistor
    if type(a) is not int or type(b) is not int or (a, b) != (1, 2):
        raise ValueError("Use one series load resistor from node 1 to 2")
    resistance = number(r, positive=True)
    inductance = number(test["inductance_H"], positive=True)
    gate = number(test["gate_V"], positive=True)
    rg = number(test["gate_ohm"], positive=True)
    rise, fall = (number(test[k], positive=True) for k in ("rise_s", "fall_s"))
    if maximum > min(rise, fall, dt):
        raise ValueError(
            "Circuit step must resolve both command edges and the output clock"
        )
    device = test["mosfet"]
    check_keys(
        device,
        "threshold_V beta_A_V2 drain_ohm source_ohm cjo_F cgs_F cgd_min_F cgd_max_F slope_per_V",
    )
    vt, beta, rd, rs, cjo, cgs, cmin, cmax, slope = (
        number(device[k], positive=True)
        for k in (
            "threshold_V",
            "beta_A_V2",
            "drain_ohm",
            "source_ohm",
            "cjo_F",
            "cgs_F",
            "cgd_min_F",
            "cgd_max_F",
            "slope_per_V",
        )
    )
    if cmin > cmax:
        raise ValueError("Reversed gate-drain capacitance bounds")
    clamp = test["breakdown"]
    check_keys(clamp, "voltage_V reference_A saturation_A series_ohm")
    bv, ibv, isat, series = (
        number(clamp[k], positive=True)
        for k in ("voltage_V", "reference_A", "saturation_A", "series_ohm")
    )
    if bv <= bus:
        raise ValueError("Breakdown reference must exceed the DC bus")
    paired = "freewheel" in test
    if len(test["pulses_s"]) != (2 if paired else 1):
        raise ValueError(
            "Use two pulses with a freewheel diode or one for unclamped turn-off"
        )
    points = ["0 0"]
    end = 0.0
    for start, off in test["pulses_s"]:
        start, off = number(start), number(off)
        if not end < start < start + rise < off < off + fall < steps * dt:
            raise ValueError("Order both pulse edges and leave time for turn-off")
        end = off + fall
        points.extend(
            [f"{start} 0", f"{start + rise} {gate}", f"{off} {gate}", f"{end} 0"]
        )
    lines = [
        "Inductive switch characterization",
        ".options method=gear reltol=1e-7 abstol=1e-12 vntol=1e-9 itl4=100",
        f"Vsupply 1 0 {bus}",
        f"Rload 1 2 {resistance}",
        f"Lload 2 drain {inductance}",
        "Vcommand drive 0 PWL(" + " ".join(points) + ")",
        f"Rg drive gate {rg}",
        "Vsense drain chip 0",
        "Mpower chip gate 0 power",
        f".model power VDMOS (nchan vto={vt} kp={beta} rd={rd} rs={rs} "
        f"cjo={cjo} cgs={cgs} cgdmin={cmin} cgdmax={cmax} a={slope})",
        f"Rbreak drain junction {series}",
        "Dreverse 0 junction avalanche",
        f".model avalanche D (is={isat} bv={bv} ibv={ibv})",
    ]
    signals = dict(
        node_1_V="v(1)",
        node_2_V="v(2)",
        supply_A="i(vsupply)",
        load_A="i(lload)",
        gate_V="v(gate)",
        gate_A="i(vcommand)",
        command_V="v(drive)",
        drain_V="v(drain)",
        drain_A="i(vsense)",
        breakdown_A="v(drain,junction)",
    )
    if paired:
        diode = test["freewheel"]
        check_keys(diode, "transit_s saturation_A series_ohm cjo_F")
        junction = number(diode["cjo_F"], positive=True)
        transit = number(diode["transit_s"])
        if transit < 0:
            raise ValueError("Nonnegative diode transit time required")
        saturation = number(diode["saturation_A"], positive=True)
        rsd = number(diode["series_ohm"], positive=True)
        lines.extend(
            [
                f"Rfly drain anode {rsd}",
                "Dfly anode 1 catch",
                f".model catch D (tt={transit} cjo={junction} is={saturation})",
            ]
        )
        signals["diode_A"] = "v(drain,anode)"
    elif "max_recovery_A" in test:
        raise ValueError("Recovery limit needs a freewheel diode")
    job.gate["limits"].append(
        "Single continuous ngspice VDMOS solve with resistive gate drive. "
        "Fixed device parameters, ideal source, lumped load. Separate parallel diode represents "
        "avalanche. No self-heating, destruction, layout parasitics or safe operating area model. "
        "Peaks and integrals use adaptive circuit samples. Verify step sensitivity and pulse windows."
    )
    out = solve(job, "device-test", spec, lines, signals, max_step=maximum)
    # Report source currents into the test. Sense diode currents across
    # their explicit series resistances without additional ideal sources.
    factors = dict(gate_A=-1, supply_A=-1, breakdown_A=1 / series)
    if paired:
        factors["diode_A"] = 1 / rsd
    for key, factor in factors.items():
        for row in out["history"]:
            row[key] *= factor
        out["raw"][key] = [factor * v for v in out["raw"][key]]
    raw = {k: np.asarray(v) for k, v in out["raw"].items()}
    times = np.asarray(out["raw_time_s"])
    metrics = out["device"] = {}

    def peak(name, values, limit, unit):
        index = int(values.argmax())
        value = metrics[name] = float(values[index])
        limits = spec if limit == "limit_A" else test
        if limit in limits and value > number(limits[limit], positive=True):
            job.findings.append(
                dict(
                    check="device limit",
                    time_s=float(times[index]),
                    message=f"{name} reached {value:g} {unit} above {limits[limit]:g} {unit} at {times[index]:g} s",
                )
            )

    peak("peak_vds_V", raw["drain_V"], "max_vds_V", "V")
    peak("peak_supply_A", abs(raw["supply_A"]), "limit_A", "A")
    out["peak_A"] = metrics["peak_supply_A"]
    # Reverse branch current is positive from the drain to ground.
    power = np.maximum(raw["breakdown_A"], 0) * np.maximum(raw["drain_V"], 0)
    energy = metrics["reverse_branch_J"] = float(np.trapezoid(power, times))
    if "max_breakdown_J" in test and energy > number(
        test["max_breakdown_J"], positive=True
    ):
        job.findings.append(
            dict(
                check="device limit",
                message=f"Reverse branch absorbed {energy:g} J "
                f"above {test['max_breakdown_J']:g} J",
            )
        )
    metrics["positive_gate_charge_C"] = float(
        np.trapezoid(np.maximum(raw["gate_A"], 0), times)
    )
    metrics["gate_resistor_J"] = float(rg * np.trapezoid(raw["gate_A"] ** 2, times))
    if paired:
        start, stop = test["pulses_s"][1]
        active = (times >= start) & (times <= stop)
        if active.sum() < 2 or np.interp(start, times, raw["diode_A"]) <= 0:
            raise ValueError(
                "Second pulse needs forward diode conduction at its start and resolved samples"
            )
        reverse = np.maximum(-raw["diode_A"], 0)
        peak("peak_recovery_A", np.where(active, reverse, 0), "max_recovery_A", "A")
        metrics["reverse_charge_C"] = float(
            np.trapezoid(reverse[active], times[active])
        )
        job.gate["limits"].append(
            "Reverse charge covers negative freewheel current from second "
            "command rise to start of fall. Includes junction capacitance and leakage. No standardized recovery claim."
        )
    return out
