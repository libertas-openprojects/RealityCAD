import pytest

from src.cad.kernel import box_roundtrip, load_step
from src.provenance.manifest import new_manifest, write_manifest


def test_step(tmp_path):
    record = new_manifest()
    dimensions = [2, 3, 5]
    record["inputs"]["parameters"]["box_mm"] = dimensions
    write_manifest(record, tmp_path)
    try:
        result = box_roundtrip(dimensions, tmp_path / "box.step")
        record["results"]["quantities"] = result
        record["results"]["uncertainty"] = {"basis": "pytest.approx vs analytical box"}
        assert result["valid"]
        assert result["size_mm"] == pytest.approx(dimensions)
        assert result["volume_mm3"] == pytest.approx(2 * 3 * 5)
        record["gate"].update(
            verdict="PASS", checks_run=["STEP roundtrip"], failures=[]
        )
    finally:
        write_manifest(record, tmp_path)


def test_invalid_step(tmp_path):
    path = tmp_path / "missing.step"
    with pytest.raises(FileNotFoundError):
        load_step(path)
    path.write_text("invalid")
    with pytest.raises((ValueError, RuntimeError, IOError)):
        load_step(path)
