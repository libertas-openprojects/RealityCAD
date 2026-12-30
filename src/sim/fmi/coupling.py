"""FMI 2.0 CS master for synthetic force-dependent heater control."""

from contextlib import contextmanager
from importlib.metadata import version
from math import exp
import os
from pathlib import Path
import subprocess

from src.provenance.manifest import read_input
from src.provenance.run import Run
from src.validate.credibility import POLICY, PATH, report, audit, CONFIDENCE

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OM = ROOT / ".venv/om"


def build(job, work, policy):
    from fmpy import extract, read_model_description

    for name in ("fmpy", "cmake"):
        if version(name) != policy[name]:
            raise ValueError(f"{name} pin mismatch")
    for path, digest in policy["pins"].items():
        if job.fingerprint(OM / path) != digest:
            raise ValueError(f"{path} pin mismatch")
    env = dict(
        os.environ,
        OPENMODELICAHOME=str(OM / "usr"),
        HOME=str(OM),
        CC="gcc",
        PATH=f"{OM}/usr/bin:{ROOT}/.venv/bin:" + os.environ["PATH"],
        LD_LIBRARY_PATH=f"{OM}/usr/lib/x86_64-linux-gnu/omc:{OM}/usr/lib/x86_64-linux-gnu:"
        f"{ROOT}/m2-assets/ccx/lib:" + os.environ["LD_LIBRARY_PATH"],
    )
    stamp = subprocess.check_output(["omc", "--version"], env=env, text=True).strip()
    if stamp != policy["version"]:
        raise ValueError("Unexpected OpenModelica version")
    job.record["solvers"].append(
        dict(
            name="OpenModelica",
            version=stamp,
            pin=policy["pins"]["usr/bin/omc"],
            fmpy=policy["fmpy"],
            fmi="2.0",
        )
    )
    models = {}
    for name in ("Heat", "Spring"):
        source = HERE / (name + ".mo")
        job.fingerprint(source)
        with (work / (name + ".log")).open("w") as log:
            subprocess.run(
                [
                    "omc",
                    "--target=gcc",
                    "--export-fmu",
                    "-i",
                    name,
                    "--fmiVersion=2.0",
                    "--fmuType=cs",
                    source,
                ],
                cwd=work,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=180,
            )
        fmu = work / (name + ".fmu")
        job.fingerprint(fmu)
        description = read_model_description(str(fmu))
        variables = {var.name: var for var in description.modelVariables}
        for variable, unit in (("force", "N"), ("rise", "K")):
            if variables[variable].unit != unit:
                raise ValueError(f"FMI unit mismatch {variable}")
        models[name] = (
            description,
            variables,
            extract(str(fmu), unzipdir=str(work / name)),
        )
    return models


@contextmanager
def slave(model):
    from fmpy.fmi2 import FMU2Slave

    desc, variables, directory = model
    fmu = FMU2Slave(
        guid=desc.guid,
        unzipDirectory=directory,
        modelIdentifier=desc.coSimulation.modelIdentifier,
        instanceName=desc.modelName,
    )
    fmu.instantiate()
    try:
        fmu.setupExperiment(startTime=0)
        fmu.enterInitializationMode()
        fmu.exitInitializationMode()
        yield fmu, {key: v.valueReference for key, v in variables.items()}
        fmu.terminate()
    finally:
        fmu.freeInstance()


def exchange(models, duration, count):
    dt = duration / count
    with slave(models["Heat"]) as (heat, h), slave(models["Spring"]) as (spring, s):
        force = 0.0
        for i in range(count):
            heat.setReal([h["force"]], [force])
            heat.doStep(currentCommunicationPoint=i * dt, communicationStepSize=dt)
            (rise,) = heat.getReal([h["rise"]])
            spring.setReal([s["rise"]], [rise])
            spring.doStep(currentCommunicationPoint=i * dt, communicationStepSize=dt)
            (force,) = spring.getReal([s["force"]])
    return {"rise": rise, "force": force}


def couple(job):
    work = (Path(job.output) / job.record["run_id"] / "fmi").resolve()
    work.mkdir(parents=True)
    policy = read_input(job.record, HERE / "policy.json")
    job.fingerprint(PATH)
    job.fingerprint(HERE / "pins.json")
    job.gate["limits"].append(
        "Synthetic linear thermal expansion and proportional heater feedback. "
        "No fixture calibration, nonlinear effects or physical validation."
    )
    with job.stage("FMI build"):
        models = build(job, work, policy)
    observations = []
    for steps in policy["steps"]:
        with job.stage(f"FMI exchange {steps}"):
            observations.append(exchange(models, policy["duration_s"], steps))
            job.counts[f"FMI steps {steps}"] = steps
    # Analytic reference after substituting F=k*alpha*T in the heat balance.
    heat, spring = models["Heat"][1], models["Spring"][1]
    slope = float(spring["stiffness"].start) * float(spring["expansion"].start)
    loss = float(heat["conductance"].start) + slope * float(heat["speed"].start)
    target = (
        float(heat["power"].start)
        / loss
        * (1 - exp(-loss * policy["duration_s"] / float(heat["capacity"].start)))
    )
    results = {"quantities": {}, "uncertainty": {}}
    job.record["coupling"] = dict(
        results=results,
        policy=policy,
        confidence=CONFIDENCE,
        correlation="uncorrelated",
        status="insufficient",
    )
    failures = []
    for field, unit, reference in [
        ("rise", "K", target),
        ("force", "N", target * slope),
    ]:
        for i, current in enumerate(observations):
            j = i + 1 if i + 1 < len(observations) else i - 1
            report(
                results,
                f"{field}/{policy['steps'][i]}",
                current[field],
                observations[j][field],
                unit,
                "adjacent communication steps",
                [policy["steps"][i], policy["steps"][j]],
            )
        fine = observations[-1][field]
        report(
            results,
            field,
            fine,
            reference,
            unit,
            "analytic comparison",
            ["Heat.mo", "Spring.mo"],
        )
        if max(abs(fine - reference), abs(fine - observations[-2][field])) > POLICY[
            "change"
        ] * abs(fine):
            failures.append(
                f"{field} communication refinement or analytic comparison failed"
            )
    rejected = audit(results)
    if rejected:
        job.record["coupling"]["rejected"] = rejected
        failures.extend(v["reason"] for v in rejected.values())
    if not failures:
        job.record["coupling"]["status"] = "numerically checked"
    for failure in failures:
        job.findings.append(dict(check="FMI", message=failure))
    return failures


def run(output="manifests/runs"):
    with Run(output, HERE / "policy.json") as job:
        job.gate["skipped"] = {
            "assembly": "Independent synthetic benchmark",
            "calibration": "No measurements available",
        }
        job.gate["limits"].append(
            "Novel failures remain possible. No TCAD or DIY assessment. "
            "Critical paths need expert review and physical testing."
        )
        failures = couple(job)
        job.gate.update(verdict="FAIL" if failures else "PASS", failures=failures)
    return job.path, job.gate
