from pathlib import Path
import numpy as np
import pytest
from src.sim.calculix.models import Case, Mesh, Sets
from src.sim.calculix.deck import write
from src.sim.calculix.parse import parse
from src.sim.calculix.mesh import EDGES

DATA = Path(__file__).with_name("data")


@pytest.mark.parametrize(
    "kind,bad,value", [("buckling", "short", 12.34567), ("static", "nan", -0.00123)]
)
def test_contract(kind, bad, value):
    case = Case("test", kind, 210000, 0.3, 1, 1, -1, 0, -1)
    xyz = np.vstack((np.zeros(3), np.eye(3)))
    mesh = Mesh(
        np.vstack((xyz, [(xyz[a] + xyz[b]) / 2 for a, b in EDGES])), [range(1, 11)], ()
    )
    sets = Sets([1, 2, 3], [(1, 2)], {}, 4)
    assert write(mesh, sets, case) == (DATA / f"{kind}.inp").read_text()
    assert parse(DATA / f"{kind}.dat", case, 4) == [value]
    with pytest.raises(ValueError):
        parse(DATA / f"{bad}.dat", case, 4)
    with pytest.raises(ValueError):
        write(mesh, Sets([], [], {}), case)
