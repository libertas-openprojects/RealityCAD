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
        job.gate["skipped"]["transparent objects"] = f"Declared transparent: {sorted(ignored)}"
    line = Edge.make_line(start,end)
    frames = [dict(time_s=0,poses={})]
    scenario = job.record["scenario"]
    if scenario["request"].keys() & {"mechanism","program"}:
        if not scenario["studies"].keys() & {"mechanism","program"}:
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
            inside = any(s.is_inside(start,tolerance) or s.is_inside(end,tolerance) for s in part.solids())
            gap = (0. if inside else number(part.distance_to(line)))-radius
            gaps[name] = gap
            if gap <= tolerance and (name not in worst or gap < worst[name][0]):
                worst[name] = gap, frame["time_s"]
        history.append(dict(time_s=frame["time_s"], clearance_mm=min(gaps.values()),
                            blocked=int(min(gaps.values()) <= tolerance), gaps_mm=gaps))
    for part, (gap,t) in worst.items():
        job.findings.append(dict(check="beam obstruction",parts=[part],
            message=f"{part} obstructs beam envelope at {t:g} s, clearance {gap:g} mm"))
    job.gate["limits"].append("Fixed straight segment with spherical end caps. Distance within OCP "
        "Precision.Confusion counts as blocked. Sampled poses only. No refraction, diffraction or power model.")
    return dict(history=history, minimum_clearance_mm=min(s["clearance_mm"] for s in history))
