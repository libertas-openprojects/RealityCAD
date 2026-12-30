"""Finite line-of-sight clearance against placed STEP solids."""

from build123d import Edge, Location
from OCP.gp import gp_Trsf
from OCP.Precision import Precision

from .study import check_keys, number, vector
from .evidence import label


def beam(job, spec):
    check_keys(spec, "start_mm end_mm radius_mm source", "transparent")
    label(spec["source"])
    start, end = vector(spec["start_mm"]), vector(spec["end_mm"])
    radius = number(spec["radius_mm"])
    if radius < 0 or start == end:
        raise ValueError("Beam needs distinct endpoints and nonnegative radius")
    ignored = set(spec.get("transparent", []))
    if not ignored <= job.parts.keys() or ignored == job.parts.keys():
        raise ValueError("Choose known transparent parts and at least one opaque part")
    if ignored:
        job.gate["skipped"]["transparent objects"] = (
            f"Declared transparent: {sorted(ignored)}"
        )
    line = Edge.make_line(start, end)
    frames = [dict(time_s=0, poses={})]
    scenario = job.record["scenario"]
    if scenario["request"].keys() & {"mechanism", "program"}:
        if not scenario["studies"].keys() & {"mechanism", "program"}:
            raise ValueError("Beam requires a completed motion study")
        frames = job.record["results"]["frames"]
    history = []
    worst = {}
    tolerance = Precision.Confusion_s()
    for frame in frames:
        gaps = {}
        for name, part in job.parts.items():
            if name in ignored:
                continue
            if name in frame["poses"]:
                pose = gp_Trsf()
                pose.SetValues(*(v for row in frame["poses"][name] for v in row))
                part = part.moved(Location(pose))
            # Distance to a solid's boundary can be positive for a wholly buried segment.
            inside = any(
                s.is_inside(start, tolerance) or s.is_inside(end, tolerance)
                for s in part.solids()
            )
            gap = (0.0 if inside else number(part.distance_to(line))) - radius
            gaps[name] = gap
            if gap <= tolerance and (name not in worst or gap < worst[name][0]):
                worst[name] = gap, frame["time_s"]
        history.append(
            dict(
                time_s=frame["time_s"],
                clearance_mm=min(gaps.values()),
                blocked=int(min(gaps.values()) <= tolerance),
                gaps_mm=gaps,
            )
        )
    for part, (gap, t) in worst.items():
        job.findings.append(
            dict(
                check="beam obstruction",
                parts=[part],
                message=f"{part} obstructs beam envelope at {t:g} s, clearance {gap:g} mm",
            )
        )
    job.gate["limits"].append(
        "Fixed straight segment with spherical end caps. Distance within OCP "
        "Precision.Confusion counts as blocked. Sampled poses only. No refraction, diffraction or power model."
    )
    return dict(
        history=history, minimum_clearance_mm=min(s["clearance_mm"] for s in history)
    )


def diffraction(job, spec):
    """Propagate an ideal monochromatic plane wave through a circular aperture."""
    import numpy as np
    from .study import python_solver

    check_keys(
        spec,
        "source wavelength_nm diameter_mm distance_mm window_mm samples",
        "detector_radius_mm min_fraction",
    )
    label(spec["source"])
    wavelength = number(spec["wavelength_nm"], positive=True) * 1e-9
    radius = number(spec["diameter_mm"], positive=True) / 2
    distance = number(spec["distance_mm"], positive=True) * 0.001
    window = number(spec["window_mm"], positive=True)
    n = spec["samples"]
    if (
        type(n) is not int
        or n < 4
        or n % 2
        or window <= 2 * radius
        or window / n >= radius
    ):
        raise ValueError(
            "Use an even grid resolving the aperture radius inside the window"
        )
    lp = python_solver(job, "LightPipes")
    field = lp.CircAperture(lp.Begin(window * 0.001, wavelength, n), radius * 0.001)
    incident = lp.Intensity(field)
    intensity = lp.Intensity(lp.Forvard(field, distance))
    if not np.isfinite(intensity).all() or intensity.sum() <= 0:
        raise ValueError("Invalid propagated intensity")
    x = field.xvalues * 1000
    xx, yy = np.meshgrid(x, x)
    result = dict(
        axis_mm=x.tolist(),
        relative_intensity=intensity.tolist(),
        power_ratio=float(intensity.sum() / incident.sum()),
    )
    if "detector_radius_mm" in spec or "min_fraction" in spec:
        detector = number(spec["detector_radius_mm"], positive=True)
        if detector >= window / 2 or detector <= window / n:
            raise ValueError("Detector must fit within and be resolved by the grid")
        fraction = float(
            intensity[xx**2 + yy**2 <= detector**2].sum() / intensity.sum()
        )
        result["captured_fraction"] = fraction
        if "min_fraction" in spec:
            limit = number(spec["min_fraction"])
            if not 0 <= limit <= 1:
                raise ValueError("Expected fractional capture limit")
            if fraction < limit:
                job.findings.append(
                    dict(
                        check="diffraction",
                        message=(
                            f"Centered detector captures {fraction:g} of sampled power below {limit:g}"
                        ),
                    )
                )
    job.gate["limits"].append(
        "LightPipes scalar FFT propagation, unit plane wave and ideal circular "
        "aperture in local coordinates. No STEP obstruction, vector polarization or absolute power. "
        "Finite periodic window. Check resolution and window convergence before use."
    )
    return result
