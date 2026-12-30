import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from src.catalog.digikey import CatalogError, DigiKey


def response(payload, status=200):
    obj = Mock(status_code=status)
    obj.json.return_value = payload
    return obj


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DIGIKEY_CLIENT_ID", "client")
    monkeypatch.setenv("DIGIKEY_CLIENT_SECRET", "secret")
    return DigiKey(Mock())


def test_search(client):
    payload = json.loads(Path("tests/fixtures/digikey/search.json").read_text())
    client.session.post.side_effect = [
        response({"access_token": "token"}),
        response(payload),
    ]
    (part,) = client.search(" test-1 ")
    assert part.stock == 7 and part.currency == "USD"
    assert part.offers[0].prices == ((1, Decimal("1.25")), (5, Decimal("0.90")))
    auth, search = client.session.post.call_args_list
    assert auth.args[0].endswith("/v1/oauth2/token")
    assert auth.kwargs["data"]["grant_type"] == "client_credentials"
    assert search.args[0].endswith("/products/v4/search/keyword")
    assert search.kwargs["headers"]["Authorization"] == "Bearer token"
    assert search.kwargs["json"] == {"Keywords": "test-1"}


def test_missing_credentials(client, monkeypatch):
    monkeypatch.delenv("DIGIKEY_CLIENT_SECRET")
    with pytest.raises(CatalogError):
        client.search("TEST")
    client.session.post.assert_not_called()


def test_no_results(client):
    client.session.post.side_effect = [
        response({"access_token": "token"}),
        response({"Products": []}),
    ]
    assert client.search("TEST") == []


@pytest.mark.parametrize(
    "responses",
    [
        [response({}, 401)],
        [requests.Timeout("secret")],
        [response({"access_token": "token"}), response({}, 429)],
        [response({"access_token": "token"}), response({"Products": [{}]})],
    ],
)
def test_lookup_errors(client, responses):
    client.session.post.side_effect = responses
    with pytest.raises(CatalogError) as error:
        client.search("TEST")
    assert "secret" not in str(error.value)


def test_exact_package_stock(client):
    payload = json.loads(Path("tests/fixtures/digikey/search.json").read_text())
    product = payload["Products"][-1]
    product["ProductVariations"][0].update(
        QuantityAvailableforPackageType=2, MinimumOrderQuantity=2
    )
    payload["ExactMatches"] = [product]
    client.session.post.side_effect = [
        response({"access_token": "token"}),
        response(payload),
    ]
    (part,) = client.search("TEST-1")
    assert part.stock == 7
    assert part.offers[0].stock == part.offers[0].minimum == 2


def test_exact_only(client):
    payload = json.loads(Path("tests/fixtures/digikey/search.json").read_text())
    client.session.post.side_effect = [
        response({"access_token": "token"}),
        response({"ExactMatches": payload["Products"]}),
    ]
    assert client.search("TEST-1")[0].mpn == "TEST-1"


def test_reject_other_currency(client):
    payload = {"Products": [], "SearchLocaleUsed": {"Currency": "EUR"}}
    client.session.post.side_effect = [
        response({"access_token": "token"}),
        response(payload),
    ]
    with pytest.raises(CatalogError):
        client.search("TEST-1")
