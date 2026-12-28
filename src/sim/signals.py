"""Typed sampled signal routing. Only registered sources and sinks can cross adapters."""
from graphlib import TopologicalSorter, CycleError

from .study import check_keys, number
from .evidence import label


class Signals:
    def __init__(self, spec, sources, sinks, steps):
        check_keys(spec, "source blocks routes")
        label(spec["source"])
        self.blocks = spec["blocks"]
        self.routes = spec["routes"]
        if not isinstance(self.blocks, dict) or not isinstance(self.routes, dict) or not self.routes:
            raise ValueError("Provide signal blocks and at least one route")
        self.units = dict(sources)
        graph = TopologicalSorter()
        for name, block in self.blocks.items():
            if label(name) in sources:
                raise ValueError(f"Signal {name} shadows a solver output")
            graph.add(name, block["input"])
        try:
            order = list(graph.static_order())
        except CycleError as exc:
            raise ValueError("Instantaneous signal cycle") from exc
        self.order = []
        self.steps = steps
        self.memory = {}
        for name in order:
            if name in sources:
                continue
            if name not in self.blocks:
                raise ValueError(f"Unknown signal {name}")
            block = self.blocks[name]
            unit = self.units[block["input"]]
            self.units[name] = self.validate(name, block, unit)
            self.order.append(name)
        for dest, name in self.routes.items():
            if dest not in sinks or name not in self.units or self.units[name] != sinks[dest]:
                raise ValueError(f"Unknown endpoint or incompatible units for {name} → {dest}")

    def validate(self, name, block, unit):
        if block["kind"] == "scale":
            check_keys(block, "kind input gain")
            number(block["gain"])
            return unit
        raise ValueError(f"Unsupported signal block {name}")

    def evaluate(self, step, readings):
        values = {key: number(value) for key, value in readings.items()}
        for name in self.order:
            block = self.blocks[name]
            x = values[block["input"]]
            values[name] = number(self.compute(step, name, block, x))
        return values, {dest: values[name] for dest, name in self.routes.items()}

    def compute(self, step, name, block, x):
        return x*block["gain"]
