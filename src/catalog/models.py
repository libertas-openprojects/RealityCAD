from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Offer:
    sku: str
    prices: tuple[tuple[int, Decimal], ...]
    stock: int | None = None
    minimum: int | None = None


@dataclass(frozen=True)
class Part:
    mpn: str
    manufacturer: str
    stock: int
    currency: str
    offers: tuple[Offer, ...]
