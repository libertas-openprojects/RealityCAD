"""Route trusted FMI 2.0 co-simulation outputs with iterative waveform exchange."""

from pathlib import Path
from src.provenance.manifest import read_input
from .coupling import build, slave, HERE
from ..study import check_keys, number
from ..networks import grid
from ..signals import Signals


def ports(models, causality):
    result = {}
    for model, (_, variables, _) in models.items():
        for key, var in variables.items():
            if var.causality == causality:
                if var.type != "Real" or not var.unit:
                    raise ValueError(
                        f"{model}.{key} needs a real-valued FMI port with units"
                    )
                result[f"{model}.{key}"] = var.unit
    return result


def exchange(job, spec):
    check_keys(spec, "steps dt_s signals tolerances max_iterations", "models")
    dt, steps = grid(spec)
    limit = spec["max_iterations"]
    if type(limit) is not int or limit < 1:
        raise ValueError("Positive integer iteration limit required")
    work = (Path(job.output) / job.record["run_id"] / "routed-fmi").resolve()
    work.mkdir(parents=True)
    job.gate["limits"].append(
        "Reinitialize each pass and hold routed interval-end "
        "inputs constant during each step. Fixed-point residuals exclude physical and time discretization error."
    )
    job.checkpoint()
    policy = read_input(job.record, HERE / "policy.json")
    if "models" in spec:
        from .library import approved_models

        models = approved_models(job, spec["models"], work, policy)
    else:
        job.gate["limits"].append("Synthetic bundled FMUs.")
        models = build(job, work, policy)
    sources = ports(models, "output")
    sinks = ports(models, "input")
    if (
        set(spec["tolerances"]) != sources.keys()
        or set(spec["signals"]["routes"]) != sinks.keys()
    ):
        raise ValueError(f"Supply tolerances for {sources} and routes for {sinks}")
    tolerances = {k: number(v, positive=True) for k, v in spec["tolerances"].items()}
    report = job.record["scenario"]["fmi_exchange"] = dict(
        residuals=[], units=sources, converged=False
    )
    previous = [dict.fromkeys(sources, 0.0) for _ in range(steps + 1)]
    for iteration in range(limit):
        router = Signals(spec["signals"], sources, sinks, steps, dt)
        inputs = [router.evaluate(i, row)[1] for i, row in enumerate(previous)]
        current = [dict(time_s=i * dt) for i in range(steps + 1)]
        for model, instance in models.items():
            incoming = [k for k in sinks if k.startswith(model + ".")]
            outgoing = [k for k in sources if k.startswith(model + ".")]
            with slave(instance) as (unit, refs):

                def ids(keys):
                    return [refs[k.split(".", 1)[1]] for k in keys]

                for i, row in enumerate(current):
                    unit.setReal(ids(incoming), [inputs[i][key] for key in incoming])
                    if i:
                        unit.doStep(
                            currentCommunicationPoint=(i - 1) * dt,
                            communicationStepSize=dt,
                        )
                    values = unit.getReal(ids(outgoing))
                    row.update(
                        {
                            key: number(v)
                            for key, v in zip(outgoing, values, strict=True)
                        }
                    )
        delta = {
            key: max(
                abs(a[key] - b[key]) for a, b in zip(current, previous, strict=True)
            )
            for key in sources
        }
        report["residuals"].append(delta)
        if all(delta[key] <= tolerances[key] for key in sources):
            report["converged"] = True
            return dict(
                history=current,
                inputs=inputs,
                port_units=sources,
                iterations=iteration + 1,
            )
        previous = [{key: row[key] for key in sources} for row in current]
        job.checkpoint()
    raise ValueError(f"FMI exchange failed to converge in {limit} passes")
