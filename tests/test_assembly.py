import pytest
from build123d import Box, Compound

from src.cad.assembly import identify, load_assembly
from src.cad.kernel import save_step, load_step
from src.gate.contracts import ol_000_001 as ol
from src.provenance.run import Run


def test_baseline(tmp_path):
    with Run(tmp_path, ol.STEP) as run:
        run.fingerprint(ol.STEP)
        with run.stage("BOM and roundtrip"):
            expected = ol.nominal(ol.AssemblyParams())
            parts = load_assembly(ol.STEP, expected, ol.VOLUME_REL)
            assert parts.keys() == expected.keys()
            assert len(parts["ma_lamp_head"].solids()) == 5
            total = sum(s.volume for s in parts.values())
            # reference/test_assembly.py test_assembly_mass_sane:242
            assert 30 < total * ol.params.STEEL_DENSITY_G_CM3 / 1e6 < 90
            for part in (parts["bed"], Compound(children=list(parts.values()))):
                path = tmp_path / "roundtrip.step"
                save_step(part, path)
                back = load_step(path)
                assert back.is_valid
                assert back.volume == pytest.approx(part.volume, rel=ol.VOLUME_REL)
        run.gate.update(verdict="PASS", failures=[])


def test_missing_or_wrong_part():
    expected = {"a": Box(1, 1, 1)}
    for children in ([], [Box(2, 1, 1)], [Compound()]):
        with pytest.raises(ValueError):
            identify(children, expected, ol.VOLUME_REL)
