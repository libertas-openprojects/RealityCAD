import math
import re


def parse(path, case, probe=None):
    text = path.read_text()
    if case.regime == "buckling":
        _, rows = text.split("B U C K L I N G   F A C T O R   O U T P U T")
        lines = [line for line in rows.splitlines() if line.strip()]
        if len(lines) != case.nev + 2 or " ".join(lines[:2]).split() != [
            "MODE",
            "NO",
            "BUCKLING",
            "FACTOR",
        ]:
            raise ValueError("missing buckling factors")
        modes = []
        for i, line in enumerate(lines[2:], 1):
            if (
                line[:9] != f"{i:7d}  "
                or len(line) != 23
                or not re.fullmatch(r" *[+-]?\d\.\d{7}E[+-]\d{2}", line[9:])
            ):
                raise ValueError("bad mode row")
            modes.append(float(line[9:]))
        if modes != sorted(modes) or modes[0] <= 0:
            raise ValueError("nonpositive or unordered modes")
        return modes
    lines = [s for s in text.splitlines() if s.strip()]
    if " ".join(lines[:2]).split() == ["S", "T", "E", "P", "1", "INCREMENT", "1"]:
        lines = lines[2:]
    header, row = lines
    node, *values = row.split()
    if (
        "displacements (vx,vy,vz) for set PROBE" not in header
        or int(node) != probe
        or len(values) != 3
        or not all(math.isfinite(float(v)) for v in values)
        or case.component not in (1, 2, 3)
    ):
        raise ValueError("invalid displacement output")
    return [float(values[case.component - 1])]
