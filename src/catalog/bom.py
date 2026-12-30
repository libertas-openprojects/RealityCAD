"""Read-only purchasing checks. The caller must explicitly select live access."""

from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from src.provenance.manifest import read_input
from .digikey import DigiKey, _quantity, _text, matches

SNAPSHOT = Path(__file__).resolve().parents[2] / "tests/fixtures/digikey/search.json"


def quote(parts, qty, reserved, *, synthetic):
    options = []
    for part in parts:
        for offer in part.offers:
            stock, minimum = offer.stock, offer.minimum
            # The frozen single-package example predates package-level fields.
            if synthetic and len(part.offers) == 1:
                stock = part.stock if stock is None else stock
                minimum = 1 if minimum is None else minimum
            if stock is None or minimum is None or qty < minimum:
                continue
            if min(stock, part.stock) < qty + reserved.get(offer.sku, 0):
                continue
            applicable = [(n, price) for n, price in offer.prices if n <= qty]
            if applicable:
                price = max(applicable)[1]
                options.append(
                    dict(
                        mpn=part.mpn,
                        manufacturer=part.manufacturer,
                        sku=offer.sku,
                        stock=stock,
                        minimum=minimum,
                        unit_usd=str(price),
                        quantity=qty,
                        total_usd=str(price * qty),
                    )
                )
    return min(options, key=lambda x: (Decimal(x["unit_usd"]), x["sku"]), default=None)


def check(job, path, *, live=False):
    with job.stage("catalogue"):
        data = read_input(job.record, path)
        report = job.record["catalogue"] = dict(
            lines=[],
            synthetic=not live,
            lookups=[],
            source="Digi-Key Product Information v4 KeywordSearch"
            if live
            else str(SNAPSHOT),
        )
        if live:
            client = DigiKey()
            job.gate["limits"].append(
                "First-page US/USD quotes only. Missing quotes do not "
                "establish nonexistence. Package stock and minimum required."
            )
        else:
            snapshot = read_input(job.record, SNAPSHOT)
            job.gate["skipped"]["live pricing"] = (
                "Offline mode selected. Synthetic US/USD snapshot only."
            )
        job.gate["limits"].append(
            "Only submitted purchased lines priced. No fabrication costs or ordering."
        )

        @lru_cache(maxsize=None)
        def lookup(mpn):
            parts = client.search(mpn) if live else matches(snapshot, mpn)
            report["lookups"].append(
                dict(
                    mpn=mpn,
                    matches=len(parts),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
            )
            return parts

        demand = {}
        for line in data["lines"]:
            mpn = _text(line["mpn"]).upper()
            demand[mpn] = demand.get(mpn, 0) + _quantity(line["quantity"], 1)
        if not demand:
            raise ValueError("Empty purchased parts list")
        approved = {}
        for key, values in data.get("approved", {}).items():
            if not isinstance(values, list):
                raise ValueError("Expected a list of approved part numbers")
            approved[_text(key).upper()] = [_text(n).upper() for n in values]
        reserved = {}
        for requested, qty in demand.items():
            options = []
            for mpn in dict.fromkeys([requested, *approved.get(requested, [])]):
                result = quote(lookup(mpn), qty, reserved, synthetic=not live)
                if result:
                    options.append(result)
            selected = options[0] if options else None
            report["lines"].append(
                dict(
                    requested=requested,
                    quantity=qty,
                    selected=selected,
                    available=options,
                )
            )
            if not selected:
                job.findings.append(
                    dict(
                        check="catalogue",
                        message=f"{requested} needs {qty} units. No qualifying quote for it or an approved substitute.",
                    )
                )
            else:
                sku = selected["sku"]
                reserved[sku] = reserved.get(sku, 0) + qty
        report["quoted_subtotal_usd"] = str(
            sum(
                Decimal(x["selected"]["total_usd"])
                for x in report["lines"]
                if x["selected"]
            )
        )
