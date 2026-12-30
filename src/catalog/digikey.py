import os
from decimal import Decimal, InvalidOperation

import requests

from .models import Offer, Part


class CatalogError(Exception):
    """Lookup failed. No stock or price inference is possible."""


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError
    return value.strip()


def _quantity(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError
    return value


def _price(row):
    price = Decimal(str(row["UnitPrice"]))
    if not price.is_finite() or price < 0:
        raise ValueError
    return _quantity(row["BreakQuantity"], 1), price


def matches(result, mpn):
    """Parse v4 KeywordResponse. Product stock sums all package variations."""
    if not isinstance(result, dict) or not {"Products", "ExactMatches"} & result.keys():
        raise ValueError("Missing keyword results")
    locale = result.get("SearchLocaleUsed", {})
    if not isinstance(locale, dict) or locale.get("Currency", "USD") != "USD":
        raise ValueError("Unexpected quote currency")
    parts = []
    for group in ("ExactMatches", "Products"):
        products = result.get(group, [])
        if not isinstance(products, list):
            raise ValueError("Invalid product list")
        for product in products:
            name = _text(product["ManufacturerProductNumber"])
            if name.casefold() != mpn.casefold():
                continue
            offers = []
            for variation in product["ProductVariations"]:
                stock = variation.get("QuantityAvailableforPackageType")
                minimum = variation.get("MinimumOrderQuantity")
                offers.append(
                    Offer(
                        _text(variation["DigiKeyProductNumber"]),
                        tuple(_price(row) for row in variation["StandardPricing"]),
                        None if stock is None else _quantity(stock),
                        None if minimum is None else _quantity(minimum, 1),
                    )
                )
            part = Part(
                name,
                _text(product["Manufacturer"]["Name"]),
                _quantity(product["QuantityAvailable"]),
                "USD",
                tuple(offers),
            )
            if part not in parts:
                parts.append(part)
    return parts


class DigiKey:
    def __init__(self, session=None):
        self.session = session or requests.Session()

    def _post(self, path, **kwargs):
        response = self.session.post(
            "https://api.digikey.com" + path,
            timeout=15,
            allow_redirects=False,
            **kwargs,
        )
        if response.status_code != 200:
            raise CatalogError(f"Digi-Key HTTP {response.status_code}")
        return response.json(parse_float=Decimal)

    def search(self, mpn):
        """Return exact MPN matches from the first KeywordSearch page (US/USD)."""
        mpn = _text(mpn)
        client = os.getenv("DIGIKEY_CLIENT_ID")
        secret = os.getenv("DIGIKEY_CLIENT_SECRET")
        if not client or not secret:
            raise CatalogError("Missing Digi-Key credentials")
        try:
            auth = self._post(
                "/v1/oauth2/token",
                data={
                    "client_id": client,
                    "client_secret": secret,
                    "grant_type": "client_credentials",
                },
            )
            token = _text(auth["access_token"])
            result = self._post(
                "/products/v4/search/keyword",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-DIGIKEY-Client-Id": client,
                    "X-DIGIKEY-Locale-Currency": "USD",
                    "X-DIGIKEY-Locale-Site": "US",
                },
                json={"Keywords": mpn},
            )
            return matches(result, mpn)
        except requests.RequestException:
            raise CatalogError("Digi-Key request failed") from None
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise CatalogError("Malformed Digi-Key response") from None
