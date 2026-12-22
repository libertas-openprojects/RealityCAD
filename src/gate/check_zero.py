from pathlib import Path
import re
import unicodedata

from .models import Decision

POLICY = Path(__file__).with_name("constraints.json")


def normalize(name):
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", name).casefold())


def check_zero(design, policy):
    names = {normalize(s) for s in design["substances"] + design["processes"]}
    reasons = []
    verdict = "PASS"
    for rule in policy["rules"]:
        if rule["aliases"] and names.isdisjoint(map(normalize, rule["aliases"])):
            continue
        if any(design.get(k) == v for k, v in rule.get("except", {}).items()):
            continue
        if "requires" in rule and all(design.get(k) == v for k, v in rule["requires"].items()):
            continue
        reasons.append(f'{rule["reason"]} ({policy["source"]})')
        if verdict != "FAIL":
            verdict = rule["verdict"]
    return Decision(verdict, reasons)
