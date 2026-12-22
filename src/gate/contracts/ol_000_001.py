"""Contract derived from the operator-supplied OL-000-001 fixture."""
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "tests/fixtures/ol-000-001"
STEP = ROOT / "machine_assembly.step"
SOURCE = ROOT / "source/fabmachine"
assembly = import_module("tests.fixtures.ol-000-001.source.fabmachine.assembly")
params = import_module("tests.fixtures.ol-000-001.source.fabmachine.params")
AssemblyParams = params.AssemblyParams

# All test citations refer to tests/fixtures/ol-000-001/reference/test_assembly.py.
# test_assembly_compound_roundtrip:261 and test_step_roundtrip_preserves_volume:252
VOLUME_REL = 1e-3


def nominal(p):
    return assembly.make_machine_assembly(p)

# test_no_cross_module_interference:124
OVERLAP = 1e-6
