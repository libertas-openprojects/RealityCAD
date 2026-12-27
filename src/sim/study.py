"""Strict, typed inputs for exploratory adapters. Never accept executable solver decks."""
from math import isfinite


def check_keys(data, required, optional=""):
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    missing = set(required.split()) - data.keys()
    extra = data.keys() - set((required+" "+optional).split())
    if missing or extra:
        raise ValueError(f"Missing {sorted(missing)}, unsupported {sorted(extra)}")


def number(value, *, positive=False):
    if type(value) not in (int, float) or not isfinite(value) or (positive and value <= 0):
        raise ValueError("Expected a finite " + ("positive " if positive else "") + "number")
    return value


def material(job, part):
    scenario = job.record["scenario"]
    if part not in scenario["studies"].get("materials", {}):
        raise ValueError(f"Assign a valid sourced material to {part}")
    return scenario["request"]["materials"][part]
