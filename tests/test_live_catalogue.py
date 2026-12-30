import json
from decimal import Decimal
from unittest.mock import Mock

from src.catalog.bom import quote
from src.catalog.digikey import DigiKey
from src.catalog.models import Offer, Part
from src.gate.contracts.ol_000_001 import STEP
from src.gate.runner import run
from src.provenance.manifest import validate

BOM = "tests/fixtures/bom.json"


def part(stock, minimum):
    offer = Offer("TEST-SKU", ((1, Decimal("3.00")),), stock, minimum)
    return Part("TEST-1", "Synthetic", 100, "USD", (offer,))


def test_require_package_evidence():
    for stock, minimum in [(None, 1), (10, None), (1, 1), (10, 3)]:
        assert quote([part(stock, minimum)], 2, {}, synthetic=False) is None
    assert quote([part(3, 1)], 2, {"TEST-SKU": 2}, synthetic=False) is None


def test_explicit_live_substitute(tmp_path, monkeypatch):
    spy = Mock(side_effect=[[], [part(3, 1)]])
    monkeypatch.setattr(DigiKey, "search", spy)
    path, gate = run(STEP, tmp_path, bom=BOM, live_catalogue=True)
    data = json.loads(path.read_text())
    validate(data)
    assert gate["verdict"] == "PASS"
    assert not data["catalogue"]["synthetic"]
    assert data["catalogue"]["quoted_subtotal_usd"] == "6.00"
    assert [c.args[0] for c in spy.call_args_list] == ["DEMO-SENSOR", "TEST-1"]


def test_no_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("DIGIKEY_CLIENT_SECRET", raising=False)
    path, gate = run(STEP, tmp_path, bom=BOM, live_catalogue=True)
    assert gate["verdict"] == "ERROR"
    assert "Missing Digi-Key credentials" in gate["failures"][0]
    assert not json.loads(path.read_text())["catalogue"]["synthetic"]


def test_no_unrequested_traffic(tmp_path, monkeypatch):
    spy = Mock()
    monkeypatch.setattr(DigiKey, "search", spy)
    assert run(STEP, tmp_path, bom=BOM)[1]["verdict"] == "PASS"
    assert (
        run(
            STEP,
            tmp_path,
            bom=BOM,
            live_catalogue=True,
            declarations="tests/fixtures/prohibited_hf.json",
        )[1]["verdict"]
        == "FAIL"
    )
    assert run(STEP, tmp_path, live_catalogue=True)[1]["verdict"] == "ERROR"
    spy.assert_not_called()
