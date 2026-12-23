"""Price declared lines from a frozen Digi-Key response with direct approvals."""
from decimal import Decimal
from pathlib import Path
from src.provenance.manifest import read_input
from .digikey import _price, _quantity

SNAPSHOT = Path(__file__).resolve().parents[2]/"tests/fixtures/digikey/search.json"


def quote(products, mpn, qty):
    options = []
    for product in products:
        if product["ManufacturerProductNumber"].casefold() != mpn.casefold():
            continue
        stock = _quantity(product["QuantityAvailable"])
        if stock < qty:
            continue
        for offer in product["ProductVariations"]:
            breaks = [_price(row) for row in offer["StandardPricing"]]
            applicable = [(n, price) for n, price in breaks if n <= qty]
            if applicable:
                price = max(applicable)[1]
                options.append((price, offer["DigiKeyProductNumber"], stock))
    if options:
        price, sku, stock = min(options)
        return dict(mpn=mpn, sku=sku, stock=stock, unit_usd=str(price),
                    quantity=qty, total_usd=str(price*qty))


def check(job, path):
    with job.stage("catalogue"):
        data = read_input(job.record, path)
        products = read_input(job.record, SNAPSHOT)["Products"]
        job.gate["skipped"]["live pricing"] = "No live keys. Synthetic US/USD snapshot only."
        job.gate["limits"].append("Only submitted purchased lines priced. No fabrication costs or ordering.")
        report = job.record["catalogue"] = dict(lines=[], source=str(SNAPSHOT), synthetic=True)
        demand = {}
        for line in data["lines"]:
            mpn = line["mpn"].strip().upper()
            demand[mpn] = demand.get(mpn,0)+_quantity(line["quantity"],1)
        if not demand:
            raise ValueError("Empty purchased parts list")
        reserved = {}
        for requested, qty in demand.items():
            options = []
            for mpn in [requested, *data["approved"].get(requested,[])]:
                result = quote(products,mpn,qty)
                if result and result["stock"] >= qty+reserved.get(result["sku"],0):
                    options.append(result)
            selected = options[0] if options else None
            report["lines"].append(dict(requested=requested, quantity=qty,
                                        selected=selected, available=options))
            if not selected:
                job.findings.append(dict(check="catalogue",
                    message=f"{requested} needs {qty} units. No priced stock or approved substitute in snapshot."))
            else:
                sku = selected["sku"]
                reserved[sku] = reserved.get(sku,0)+qty
        report["quoted_subtotal_usd"] = str(sum(Decimal(x["selected"]["total_usd"])
                                                 for x in report["lines"] if x["selected"]))
