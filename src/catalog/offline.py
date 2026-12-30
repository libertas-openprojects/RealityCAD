"""Compatibility entry points for the original snapshot-only catalogue."""

from .bom import SNAPSHOT, check as check_bom, quote as quote_parts
from .digikey import matches


def check(job, path):
    return check_bom(job, path, live=False)


def quote(products, mpn, qty):
    return quote_parts(matches({"Products": products}, mpn), qty, {}, synthetic=True)
