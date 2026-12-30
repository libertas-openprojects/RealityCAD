"""Recover ordered exporter identities while retaining individual solids."""

from math import isclose

from .kernel import load_step


def identify(children, expected, volume_rel):
    if len(children) != len(expected):
        raise ValueError(f"BOM expected {len(expected)} parts, found {len(children)}")
    parts = {}
    for (name, ref), part in zip(expected.items(), children, strict=True):
        solids = part.solids()
        if not solids or not part.is_valid or any(s.volume <= 0 for s in solids):
            raise ValueError(f"Invalid solid in {name}")
        # Generic STEP labels require exporter order. Verify the body signature
        # independently of translations. Repeated identical parts retain order.
        if (
            len(solids) != len(ref.solids())
            or not isclose(part.volume, ref.volume, rel_tol=volume_rel)
            or len(part.faces()) != len(ref.faces())
        ):
            raise ValueError(f"STEP part signature disagrees with BOM at {name}")
        parts[name] = part
    return parts


def load_assembly(path, expected, volume_rel):
    return identify(load_step(path).children, expected, volume_rel)


def read_parts(path):
    """Use the same identities for inspection, motion and generic STEP checks."""
    from src.gate.contracts import ol_000_001 as ol

    shape = load_step(path)
    compatible = True
    try:
        parts = identify(shape.children, ol.nominal(ol.AssemblyParams()), ol.VOLUME_REL)
    except ValueError:
        compatible = False
        parts = {f"solid_{n}": s for n, s in enumerate(shape.solids(), 1)}
    if not parts:
        raise ValueError("No solid bodies in STEP")
    return parts, compatible
