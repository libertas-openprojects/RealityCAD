"""One physical time grid for participating adapters. Preserve original samples."""

from .study import check_keys, number


def bind(request):
    if "clock" not in request:
        return
    clock = request["clock"]
    check_keys(clock, "steps dt_s")
    number(clock["dt_s"], positive=True)
    if type(clock["steps"]) is not int or clock["steps"] < 1:
        raise ValueError("Positive integer clock steps required")
    participants = request.keys() & {
        "flex",
        "rarefied",
        "fmi",
        "mechanism",
        "flow",
        "transient",
        "vacuum",
        "heat",
    }
    targets = {key: request[key] for key in participants}
    for key in ("transient_heat", "vibration"):
        if key in request.get("part", {}):
            targets["part." + key] = request["part"][key]
    if not targets:
        raise ValueError("Clock needs a timed study")
    for name in sorted(targets):
        for key, value in clock.items():
            if targets[name].setdefault(key, value) != value:
                raise ValueError(f"{name}.{key} conflicts with shared clock")


def timeline(job):
    scenario = job.record["scenario"]
    tracks = {}
    for name, result in scenario["studies"].items():
        for i, row in enumerate(result.get("history", [])):
            if "time_s" in row:
                tracks.setdefault(row["time_s"], {})[name] = i
    if tracks:
        scenario["timeline"] = [
            dict(time_s=t, samples=tracks[t]) for t in sorted(tracks)
        ]
        job.gate["limits"].append(
            "Timeline references computed samples only. Equal timestamps alone do not exchange loads."
        )
