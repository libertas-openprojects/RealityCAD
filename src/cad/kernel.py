from pathlib import Path

from build123d import Box, export_step, import_step


def load_step(path):
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    shape = import_step(str(path))
    if not shape.vertices():
        raise ValueError("STEP file contains no usable geometry")
    return shape


def save_step(shape, path):
    if not export_step(shape, str(path)):
        raise OSError("STEP export failed")


def geometry(shape):
    return {
        "valid": shape.is_valid,
        "size_mm": list(shape.bounding_box().size),
        "volume_mm3": shape.volume,
    }


def box_roundtrip(dimensions, path):
    save_step(Box(*dimensions), path)
    return geometry(load_step(path))
