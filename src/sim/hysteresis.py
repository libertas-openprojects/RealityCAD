"""Lumped XSPICE magnetic path with hysteresis and reflected winding voltage."""

from pathlib import Path

import numpy as np

from .study import check_keys, number
from .evidence import label


def load_models(job, root):
    path = (
        Path(__file__).resolve().parents[2]
        / ".venv/physics/usr/lib/x86_64-linux-gnu/ngspice/xtradev.cm"
    )
    if (
        job.fingerprint(path)
        != "ba5df23e1b01dbc3a90c583d9cc90d040cf208fdae963710939502c0bbdf440a"
    ):
        raise ValueError("Mismatched XSPICE magnetic model library")
    # Keep workspace path text out of the ngspice command interpreter.
    (root / "xtradev.cm").symlink_to(path)


def winding(core, i, lines, signals):
    check_keys(core, "nodes turns area_m2 path_m source hysteresis", "max_T")
    label(core["source"])
    spec = core["hysteresis"]
    check_keys(
        spec, "slope_span_A_m offset_A_m saturation_T smoothing_A_m flux_tolerance_Wb"
    )
    span = number(spec["slope_span_A_m"], positive=True)
    offset = number(spec["offset_A_m"], positive=True)
    saturation = number(spec["saturation_T"], positive=True)
    smoothing = number(spec["smoothing_A_m"], positive=True)
    number(spec["flux_tolerance_Wb"], positive=True)
    length = number(core["path_m"], positive=True)
    area = number(core["area_m2"], positive=True)
    turns = core["turns"]
    if 2 * smoothing >= span or offset >= span / 2:
        raise ValueError(
            "Smoothing and hysteresis offsets must be below half the slope span"
        )
    if smoothing / span < 1e-12:
        raise ValueError("Smoothing fraction below the XSPICE core input_domain range")
    a, b = core["nodes"]
    mmf = number(span * length / 2, positive=True)
    flux = number(saturation * area, positive=True)
    # ngspice 39 requires the mode-1 path parameters even with mode=2.
    # Mode 2 takes magnetomotive force and flux, not H and B directly.
    lines.extend(
        [
            f"Vsense{i} {a} pole{i} 0",
            f"Acouple{i} (pole{i} {b}) (mmf{i} 0) winding{i}",
            f".model winding{i} lcouple (num_turns={turns})",
            f"Acore{i} (mmf{i} meter{i}) iron{i}",
            f".model iron{i} core (mode=2 area={area} length={length} "
            f"h_array=[{-span / 2} {span / 2}] b_array=[{-saturation} {saturation}] in_low={-mmf} in_high={mmf} "
            f"out_lower_limit={-flux} out_upper_limit={flux} hyst={number(offset * length, positive=True)} "
            f"input_domain={number(smoothing / span)} fraction=true)",
            f"Vflux{i} meter{i} 0 0",
            f"Hinduction{i} induction{i} 0 Vflux{i} {number(1 / area)}",
            f"Efield{i} field{i} 0 mmf{i} 0 {number(1 / length)}",
        ]
    )
    signals.update(
        {
            f"core{i}_A": f"i(vsense{i})",
            f"core{i}_T": f"v(induction{i})",
            f"core{i}_H_A_m": f"v(field{i})",
        }
    )


def audit(job, out, core, i):
    """Compare flux change to winding volt-seconds on the native time grid."""
    raw = out["raw"]
    a, b = core["nodes"]

    def potential(node):
        return np.asarray(raw[f"node_{node}_V"]) if node else 0.0

    volts = potential(a) - potential(b)
    dt = np.diff(out["raw_time_s"])
    flux = np.asarray(raw[f"core{i}_T"]) * core["area_m2"]
    field = np.asarray(raw[f"core{i}_H_A_m"])
    integrated = np.cumsum(dt * (volts[1:] + volts[:-1]) / 2) / core["turns"]
    residual = number(float(np.abs(integrated - (flux[1:] - flux[0])).max()))
    work = number(float(np.trapezoid(field, flux) * core["path_m"]))
    out.setdefault("hysteresis", {})[f"core{i}"] = dict(
        path_work_J=work, peak_flux_residual_Wb=residual
    )
    tolerance = core["hysteresis"]["flux_tolerance_Wb"]
    if residual > tolerance:
        job.findings.append(
            dict(
                check="flux balance",
                severity="ERROR",
                message=f"Core {i} flux mismatch {residual:g} Wb above {tolerance:g} Wb. Refine the circuit step.",
            )
        )
    job.gate["limits"].append(
        "Trapezoidal integration on native circuit samples. Path work includes "
        "stored energy changes unless the magnetic state returns to its starting point. "
        "Initial state from XSPICE DC operating point. Minor loops and remanence need measured validation."
    )


def spatial(job, spec, frequency, H, volumes):
    """Drive independent mode-2 XSPICE paths by projected local phasors."""
    from .networks import solve
    from .study import vector

    check_keys(
        spec,
        "source axis slope_span_A_m offset_A_m saturation_T smoothing_A_m steps_per_cycle closure_T",
    )
    label(spec["source"])
    axis = np.array(vector(spec["axis"]))
    if not np.linalg.norm(axis):
        raise ValueError("Hysteresis axis must be nonzero")
    axis = axis / np.linalg.norm(axis)
    span, offset, sat, smoothing, tolerance = (
        number(spec[key], positive=True)
        for key in (
            "slope_span_A_m",
            "offset_A_m",
            "saturation_T",
            "smoothing_A_m",
            "closure_T",
        )
    )
    if 2 * max(smoothing, offset) >= span or smoothing / span < 1e-12:
        raise ValueError("Invalid XSPICE hysteresis path")
    steps = spec["steps_per_cycle"]
    if type(steps) is not int or steps < 4:
        raise ValueError("At least four phase samples required")
    dt = 1 / (steps * frequency)
    phasors = H @ axis
    signals = {}
    lines = [
        "Cell hysteresis",
        ".control",
        "pre_codemodel ./xtradev.cm",
        ".endc",
        f".model path core (mode=2 area=1 length=1 h_array=[{-span / 2} {span / 2}] b_array=[{-sat} {sat}] in_low={-span / 2} in_high={span / 2} out_lower_limit={-sat} out_upper_limit={sat} hyst={offset} input_domain={smoothing / span} fraction=true)",
    ]
    # Unit area and path length make mmf and flux numerically H and B.
    for i, angle in enumerate(phasors):
        lines.extend(
            [
                f"Vh{i} h{i} 0 SIN(0 {abs(angle)} {frequency} 0 0 {90 + np.angle(angle, deg=True)})",
                f"Apath{i} (h{i} m{i}) path",
                f"Vb{i} m{i} 0 0",
            ]
        )
        signals[f"B{i}"] = f"i(vb{i})"
        signals[f"H{i}"] = f"v(h{i})"
    trace = solve(
        job,
        "cell-loops",
        dict(dt_s=dt, steps=steps * 3),
        lines,
        signals,
        max_step=dt,
        magnetic_models=True,
    )
    b, h = (
        np.array(
            [
                [row[f"{key}{i}"] for row in trace["history"][-steps - 1 :]]
                for i in range(len(H))
            ]
        )
        for key in "BH"
    )
    mismatch = abs(b[:, -1] - b[:, 0])
    if mismatch.max() > tolerance:
        raise ValueError(
            f"Local loop did not close in cell {mismatch.argmax()} ({mismatch.max():g} T)"
        )
    work = np.trapezoid(h, b, axis=1)
    if np.any(work < 0):
        raise ValueError(f"Negative local hysteresis work in cell {work.argmin()}")
    watts = work * frequency * volumes
    job.gate["limits"].append(
        "One-way XSPICE uniaxial hysteresis at cell-average harmonic H. Two conditioning cycles then trapezoidal loop work on uniform phase samples. Check phase resolution and loop closure. Magnetic memory does not alter the linear Maxwell solution. No vector rotation loss or domain-wall resolution."
    )
    return dict(
        B_T=b.tolist(),
        H_A_m=h.tolist(),
        closure_T=mismatch.tolist(),
        loss_W=watts.tolist(),
        total_W=float(watts.sum()),
    )
