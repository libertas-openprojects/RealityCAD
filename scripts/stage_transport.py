"""Install pinned electromagnetic data from CERN inside the project."""

from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
import tarfile
from urllib.request import urlopen


DATA = {
    "G4LEDATA": (
        "G4EMLOW.9.0",
        "G4EMLOW9.0",
        "413fbfee2a5bfbe3ca70e5947bdb3c8dc95dc8e90eb6636be96588363820c31f",
    ),
    "G4LEVELGAMMADATA": (
        "G4PhotonEvaporation.6.1.2",
        "PhotonEvaporation6.1.2",
        "02149c0ab91d88ee24e78532558777e39a068b9fcdd199136101ff58e635e742",
    ),
    "G4ENSDFSTATEDATA": (
        "G4ENSDFSTATE.3.0",
        "G4ENSDFSTATE3.0",
        "4bdc3bd40b31d43485bf4f87f055705e540a6557d64ed85c689c59c9a4eba7d6",
    ),
}
ROOT = Path(__file__).resolve().parents[1] / ".venv" / "physics"


def install():
    ROOT.mkdir(exist_ok=True, parents=True)
    for name, folder, digest in DATA.values():
        archive = ROOT.parent / (name + ".tar.gz")
        if not archive.exists():
            with urlopen(
                "https://cern.ch/geant4-data/datasets/" + archive.name, timeout=180
            ) as src:
                with archive.open("wb") as stream:
                    copyfileobj(src, stream)
        with archive.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Dataset pin failed: {archive}")
        with tarfile.open(archive) as dataset:
            for member in dataset:
                if member.isdir():
                    continue
                target = (ROOT / member.name).resolve()
                if not target.is_relative_to(ROOT / folder) or not member.isfile():
                    raise ValueError(f"Unexpected dataset member {member.name}")
                target.parent.mkdir(exist_ok=True, parents=True)
                with dataset.extractfile(member) as src, target.open("wb") as stream:
                    copyfileobj(src, stream)
        (ROOT / folder / ".archive-pin").write_text(digest)


if __name__ == "__main__":
    install()
