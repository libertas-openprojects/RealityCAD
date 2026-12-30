"""Private serial Geant4 worker. A fresh process owns each run manager."""

import json
from pathlib import Path
import sys
import random

import geant4_pybind as g


class Detector(g.G4VUserDetectorConstruction):
    def Construct(self):
        nist = g.G4NistManager.Instance()
        origin = g.G4ThreeVector()
        extent = 2 * spec["extent"] * g.mm
        world = g.G4LogicalVolume(
            g.G4Box("world", extent, extent, extent),
            nist.FindOrBuildMaterial("G4_Galactic"),
            "world",
        )
        physical = g.G4PVPlacement(None, origin, world, "world", None, False, 0)
        for i, item in enumerate(spec["boxes"], 1):
            box = g.G4Box("block", *(x * g.mm / 2 for x in item["size"]))
            volume = g.G4LogicalVolume(
                box, nist.FindOrBuildMaterial(item["material"]), f"solid{i}"
            )
            offset = g.G4ThreeVector(
                *[(x - y) * g.mm for x, y in zip(item["center"], center)]
            )
            g.G4PVPlacement(None, offset, volume, f"solid{i}", world, False, i)
        return physical


class Physics(g.G4VModularPhysicsList):
    def __init__(self):
        super().__init__()
        self.em = g.G4EmStandardPhysics()
        self.RegisterPhysics(self.em)
        self.SetDefaultCutValue(spec["cut_mm"] * g.mm)


class Beam(g.G4VUserPrimaryGeneratorAction):
    def __init__(self):
        super().__init__()
        self.gun = g.G4ParticleGun(1)

    def GeneratePrimaries(self, event):
        deposits.append(0.0)
        for series in by_part.values():
            series.append(0.0)
        axis = ["X", "Y", "Z"].index(spec["axis"])
        direction = [int(i == axis) for i in range(3)]
        self.gun.SetParticleDefinition(g.G4Gamma.GammaDefinition())
        self.gun.SetParticleEnergy(incident[len(deposits) - 1] * g.keV)
        self.gun.SetParticleMomentumDirection(g.G4ThreeVector(*direction))
        self.gun.SetParticlePosition(
            g.G4ThreeVector(*[-1.5 * spec["extent"] * g.mm * v for v in direction])
        )
        self.gun.GeneratePrimaryVertex(event)


class Score(g.G4UserSteppingAction):
    def UserSteppingAction(self, step):
        index = step.GetPreStepPoint().GetTouchable().GetCopyNumber()
        if index:
            energy = step.GetTotalEnergyDeposit() / g.keV
            deposits[-1] += energy
            by_part[spec["boxes"][index - 1]["part"]][-1] += energy
        end = step.GetPostStepPoint()
        if end.GetStepStatus() == g.fWorldBoundary:
            p = end.GetPosition()
            escaped.append(
                dict(
                    event=len(deposits) - 1,
                    particle=step.GetTrack().GetDefinition().GetParticleName(),
                    energy_keV=end.GetKineticEnergy() / g.keV,
                    xyz_mm=[v / g.mm + c for v, c in zip([p.x, p.y, p.z], center)],
                )
            )


if __name__ == "__main__":
    spec = json.loads(Path(sys.argv[1]).read_text())
    if "spectrum" in spec:
        energies, weights = zip(*spec["spectrum"]["lines"])
        incident = random.Random(spec["seed"]).choices(
            energies, weights, k=spec["events"]
        )
    else:
        incident = [spec["energy_keV"]] * spec["events"]
    center = spec["boxes"][0]["center"]
    by_part = {item["part"]: [] for item in spec["boxes"]}
    escaped = []
    deposits = []
    g.HepRandom.setTheSeed(spec["seed"])
    manager = g.G4RunManagerFactory.CreateRunManager(g.G4RunManagerType.Serial)
    detector, physics = Detector(), Physics()
    manager.SetUserInitialization(detector)
    manager.SetUserInitialization(physics)
    beam, score = Beam(), Score()
    manager.SetUserAction(beam)
    manager.SetUserAction(score)
    manager.Initialize()
    manager.BeamOn(spec["events"])
    Path("score.json").write_text(
        json.dumps(
            dict(
                incident_keV=incident,
                deposits_keV=deposits,
                toolkit=g.G4Version,
                by_part_keV=by_part,
                escaped=escaped,
            ),
            allow_nan=False,
        )
    )
