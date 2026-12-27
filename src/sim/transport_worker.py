"""Private serial Geant4 worker. A fresh process owns each run manager."""
import json
from pathlib import Path
import sys

import geant4_pybind as g


class Detector(g.G4VUserDetectorConstruction):
    def Construct(self):
        nist = g.G4NistManager.Instance()
        origin = g.G4ThreeVector()
        extent = max(size)
        world = g.G4LogicalVolume(g.G4Box("world", extent, extent, extent),
                                  nist.FindOrBuildMaterial("G4_Galactic"), "world")
        physical = g.G4PVPlacement(None, origin, world, "world", None, False, 0)
        block = g.G4LogicalVolume(g.G4Box("block", *(x/2 for x in size)),
                                  nist.FindOrBuildMaterial(spec["nist"]), "block")
        g.G4PVPlacement(None, origin, block, "block", world, False, 0)
        return physical


class Physics(g.G4VModularPhysicsList):
    def __init__(self):
        super().__init__()
        self.em = g.G4EmStandardPhysics()
        self.RegisterPhysics(self.em)
        self.SetDefaultCutValue(spec["cut_mm"]*g.mm)



class Beam(g.G4VUserPrimaryGeneratorAction):
    def __init__(self):
        super().__init__()
        self.gun = g.G4ParticleGun(1)

    def GeneratePrimaries(self, event):
        deposits.append(0.)
        axis = ["X", "Y", "Z"].index(spec["axis"])
        direction = [int(i == axis) for i in range(3)]
        self.gun.SetParticleDefinition(g.G4Gamma.GammaDefinition())
        self.gun.SetParticleEnergy(spec["energy_keV"]*g.keV)
        self.gun.SetParticleMomentumDirection(g.G4ThreeVector(*direction))
        self.gun.SetParticlePosition(g.G4ThreeVector(*[-.75*size[axis]*v for v in direction]))
        self.gun.GeneratePrimaryVertex(event)


class Score(g.G4UserSteppingAction):
    def UserSteppingAction(self, step):
        if step.GetPreStepPoint().GetMaterial().GetName() == spec["nist"]:
            deposits[-1] += step.GetTotalEnergyDeposit()/g.keV


if __name__ == "__main__":
    spec = json.loads(sys.argv[1])
    size = [x*g.mm for x in spec["size_mm"]]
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
    Path("score.json").write_text(json.dumps(dict(deposits_keV=deposits, toolkit=g.G4Version), allow_nan=False))
