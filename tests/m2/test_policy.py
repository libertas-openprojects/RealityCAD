import pytest
from src.validate import audit, credibility, report
from src.validate.refinement import change, margin_status, factor


def test_thresholds():
    assert change([(12, 1, 120), (8, 2, 101), (6, 3, 100)]) == 0.01
    for row in [(14, 3, 100), (6, 1, 10), (6, 3, 0), (6, 3, float("nan"))]:
        with pytest.raises(ValueError):
            change([(8, 2, 101), row])
    assert factor(-2, 6) == 3
    assert margin_status(3, [3, 4], 3) == "PASS"
    assert margin_status(3, [2, 4], 3) == "REVIEW_REQUIRED"
    assert margin_status(2, [1, 2], 3) == "RECHECK"
    assert margin_status(2, [1, 2], 3, True) == "FAIL"
    assert margin_status(4, [4, 5], 3, True) == "REVIEW_REQUIRED"


def test_history_is_not_current():
    assert (
        credibility("buckling", dict(name="Euler", passed=True), "high")["status"]
        == "insufficient"
    )


@pytest.mark.parametrize(
    "damage", [{"lower": 3}, {"confidence": ""}, {"method": "historical"}, None]
)
def test_rejection(damage):
    results = dict(quantities={}, uncertainty={})
    report(results, "q", 2, 3, "mm", "adjacent mesh", ["a", "b"])
    assert not audit(results)
    if damage:
        results["uncertainty"]["q"].update(damage)
    else:
        results["uncertainty"].clear()
    assert "q" in audit(results)
    assert not results["quantities"]
