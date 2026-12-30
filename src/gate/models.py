from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Decision:
    verdict: str
    reasons: list[str]


def validate_design(data):
    required = {"design_version", "substances", "processes", "planar", "metal_method"}
    if not isinstance(data, dict) or not required <= data.keys():
        raise ValueError("Missing required design declarations")
    if data.keys() - required - {"exhaust", "box_mm", "selv_V_dc", "touch_C", "hv"}:
        raise ValueError("Unsupported design field")
    for field in ("substances", "processes"):
        if not isinstance(data[field], list):
            raise ValueError(f"{field} must be a list")
    strings = [
        data["design_version"],
        data["metal_method"],
        data.get("exhaust", "absent"),
        *data["substances"],
        *data["processes"],
    ]
    if not all(isinstance(s, str) and s.strip() for s in strings):
        raise ValueError("Declarations must be nonempty strings")
    if type(data["planar"]) is not bool:
        raise ValueError("planar must be boolean")
    if "box_mm" in data:
        dims = data["box_mm"]
        if not (
            isinstance(dims, list)
            and len(dims) == 3
            and all(type(x) in (int, float) and isfinite(x) and x > 0 for x in dims)
        ):
            raise ValueError("box_mm requires three positive finite dimensions")
