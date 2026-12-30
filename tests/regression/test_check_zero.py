import json
from pathlib import Path

import pytest

from src.gate.check_zero import POLICY, check_zero
from src.gate.models import validate_design


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, "PASS"),
        ({"substances": [" HF "]}, "FAIL"),
        ({"substances": ["Hydrofluoric Acid"]}, "FAIL"),
        ({"substances": ["SC1"]}, "FAIL"),
        ({"processes": ["sc-2"]}, "FAIL"),
        ({"substances": ["TMAH"]}, "FAIL"),
        ({"processes": ["nitride deposition"]}, "FAIL"),
        ({"substances": ["H₂"]}, "REVIEW_REQUIRED"),
        ({"substances": ["SiH4"]}, "REVIEW_REQUIRED"),
        ({"substances": ["HF", "silane"]}, "FAIL"),
        ({"substances": ["CF₄"]}, "FAIL"),
        ({"substances": ["CF4"], "exhaust": "wet"}, "FAIL"),
        ({"substances": ["CF4"], "exhaust": "dry-vented"}, "PASS"),
        ({"metal_method": "etch"}, "FAIL"),
        ({"metal_method": "lift-off"}, "PASS"),
        ({"planar": False}, "FAIL"),
    ],
)
def test_policy(changes, expected):
    design = json.loads(Path("tests/fixtures/clean_design.json").read_text()) | changes
    validate_design(design)
    result = check_zero(design, json.loads(POLICY.read_text()))
    assert result.verdict == expected
    assert bool(result.reasons) == (expected != "PASS")


@pytest.mark.parametrize(
    "change", [{"selv_V_dc": 25}, {"touch_C": 49}, {"hv": {"metal": True}}]
)
def test_device_limits(change):
    design = json.loads(Path("tests/fixtures/clean_design.json").read_text()) | change
    validate_design(design)
    assert check_zero(design, json.loads(POLICY.read_text())).verdict == "FAIL"
