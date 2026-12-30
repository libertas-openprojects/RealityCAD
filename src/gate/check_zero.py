from math import isfinite
from pathlib import Path
import re
import unicodedata

from src.sim.study import number
from .models import Decision

POLICY = Path(__file__).with_name("constraints.json")


def normalize(name):
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", name).casefold())


def check_zero(design, policy, scenario=None):
    names = {normalize(s) for s in design["substances"] + design["processes"]}
    reasons = []
    verdict = "PASS"
    for rule in policy["rules"]:
        if rule["aliases"] and names.isdisjoint(map(normalize, rule["aliases"])):
            continue
        if any(design.get(k) == v for k, v in rule.get("except", {}).items()):
            continue
        if "requires" in rule and all(
            design.get(k) == v for k, v in rule["requires"].items()
        ):
            continue
        reasons.append(f"{rule['reason']} ({policy['source']})")
        if verdict != "FAIL":
            verdict = rule["verdict"]
    for field, cap in policy.get("maxima", {}).items():
        if field in design:
            value = design[field]
            if (
                type(value) not in (int, float)
                or not isfinite(value)
                or (abs(value) if field == "selv_V_dc" else value) > cap
            ):
                verdict = "FAIL"
                reasons.append(
                    f"{field} must be finite and at most {cap} per {policy['source']}"
                )
    scenario = scenario or {}
    for key in ("circuit", "transient"):
        if key not in scenario:
            continue
        circuit = scenario[key]
        supply = circuit.get("supply_class", "SELV")
        voltage = circuit.get("voltage_V")
        if supply not in ("SELV", "HV"):
            raise ValueError("Expected supply_class SELV or HV")
        if supply == "HV" and "hv" not in design:
            verdict = "FAIL"
            reasons.append("HV supply requires explicit containment declarations")
        if "device_test" in circuit:
            gate = number(circuit["device_test"]["gate_V"])
            if abs(gate) > policy["maxima"]["selv_V_dc"]:
                verdict = "FAIL"
                reasons.append(
                    "Device test gate supply exceeds the supported SELV range"
                )
        if voltage is not None:
            voltage = abs(number(voltage))
            if supply == "SELV" and voltage > policy["maxima"]["selv_V_dc"]:
                verdict = "FAIL"
                reasons.append(
                    f"Supply magnitude {voltage:g} V exceeds SELV limit per {policy['source']}"
                )
            declared = design.get("selv_V_dc")
            if (
                supply == "SELV"
                and type(declared) in (int, float)
                and voltage != abs(declared)
            ):
                verdict = "FAIL"
                reasons.append("SELV supply disagrees with declared voltage")
    bridge = scenario.get("mechanism", {}).get("inductive", {}).get("bridge")
    if (
        bridge is not None
        and abs(number(bridge["gate_V"])) > policy["maxima"]["selv_V_dc"]
    ):
        verdict = "FAIL"
        reasons.append(f"Bridge gate supply exceeds SELV limit per {policy['source']}")
    for name, node in scenario.get("heat", {}).get("nodes", {}).items():
        if (
            node.get("touchable", True)
            and number(node["initial_C"]) > policy["maxima"]["touch_C"]
        ):
            verdict = "FAIL"
            reasons.append(
                f"{name} initial temperature exceeds touch limit per {policy['source']}"
            )
    part = scenario.get("part", {})
    if (
        "potential_V" in part
        and abs(number(part["potential_V"])) > policy["maxima"]["selv_V_dc"]
    ):
        verdict = "FAIL"
        reasons.append(
            f"Potential study restricted to SELV magnitude per {policy['source']}"
        )
    if type(part.get("touchable", True)) is not bool:
        raise ValueError("touchable must be boolean")
    if part.get("touchable", True) and "transient_heat" in part:
        if number(part["transient_heat"]["initial_C"]) > policy["maxima"]["touch_C"]:
            verdict = "FAIL"
            reasons.append(
                f"Initial surface temperature above limit per {policy['source']}"
            )
    if part.get("touchable", True) and "temperatures_C" in part:
        if any(number(t) > policy["maxima"]["touch_C"] for t in part["temperatures_C"]):
            verdict = "FAIL"
            reasons.append(
                f"Touchable boundary exceeds temperature limit per {policy['source']}"
            )
    if "hv" in design:
        for item in policy["hv_required"]:
            if not isinstance(design["hv"], dict) or design["hv"].get(item) is not True:
                verdict = "FAIL"
                reasons.append(f"HV requires {item} per {policy['source']}")
    return Decision(verdict, reasons)
