"""Portable, byte-preserving CSV inputs for transient circuit calibration."""

import csv
from hashlib import sha256
from io import StringIO

from .study import check_keys, number
from .evidence import label


def embed(path):
    raw = path.read_bytes()
    config = dict(
        filename=path.name, csv=raw.decode("utf-8"), sha256=sha256(raw).hexdigest()
    )
    parse(config)
    return config


def parse(config):
    check_keys(config, "filename csv sha256")
    label(config["filename"])
    text = label(config["csv"])
    if sha256(text.encode("utf-8")).hexdigest() != config["sha256"]:
        raise ValueError("Calibration CSV content changed. Import it again.")
    groups = {"fit": [], "validation": []}
    seen = set()
    try:
        reader = csv.reader(StringIO(text, newline=""), strict=True)
        if (
            next(reader, None)
            != "group signal sample time_s value uncertainty unit source".split()
        ):
            raise ValueError(
                "Expected group,signal,sample,time_s,value,uncertainty,unit,source"
            )
        for group, signal, index, stamp, value, uncertainty, unit, source in reader:
            i = int(index)
            time = number(float(stamp))
            if group not in groups or i < 0 or time < 0:
                raise ValueError(
                    "Expected fit or validation and nonnegative sample and time"
                )
            if unit not in ("A", "V", "T") or not signal.endswith("_" + unit):
                raise ValueError("Transient signal and units must agree (A, V or T)")
            if (i, signal) in seen:
                raise ValueError("Repeated sample for the same signal")
            seen.add((i, signal))
            groups[group].append(
                dict(
                    observe=["transient", "history", i, signal],
                    time_s=time,
                    value=number(float(value)),
                    uncertainty=number(float(uncertainty), positive=True),
                    unit=unit,
                    source=label(source),
                )
            )
    except csv.Error as exc:
        raise ValueError(f"Invalid calibration CSV: {exc}") from exc
    if not all(groups.values()):
        raise ValueError("Include fit and validation rows")
    return groups
