"""One isothermal gas chamber coupled to a MuJoCo slide."""

from .study import check_keys, number
from .evidence import label
from .networks import solve


class Piston:
    def __init__(self, job, mechanism):
        spec = mechanism["piston"]
        check_keys(
            spec,
            "joint area_m2 initial_m3 initial_Pa outside_Pa source",
            "pump_m3_s leak_Pa_m3_s max_Pa pump_off_step",
        )
        label(spec["source"])
        self.job, self.dt = job, mechanism["dt_s"]
        self.part = spec["joint"]
        if not any(
            j["part"] == self.part and j["kind"] == "slide" and "parent" not in j
            for j in mechanism["joints"]
        ):
            raise ValueError("Piston requires a world-mounted slide")
        self.area = number(spec["area_m2"], positive=True)
        self.initial = self.volume = number(spec["initial_m3"], positive=True)
        self.pressure = number(spec["initial_Pa"])
        self.outside = number(spec["outside_Pa"])
        self.speed = number(spec.get("pump_m3_s", 0))
        self.leak = number(spec.get("leak_Pa_m3_s", 0))
        if min(self.pressure, self.outside, self.speed, self.leak) < 0:
            raise ValueError(
                "Nonnegative pressures, pump speed and throughput required"
            )
        self.stop = spec.get("pump_off_step", mechanism["steps"])
        if type(self.stop) is not int or not 0 <= self.stop <= mechanism["steps"]:
            raise ValueError("Piston pump shutdown outside time grid")
        self.limit = number(spec["max_Pa"], positive=True) if "max_Pa" in spec else None
        self.failed = False
        job.gate["limits"].append(
            "Single isothermal piston. Positive displacement expands gas. "
            "ngspice stores pressure times volume, with linear volume between slide samples. "
            "Uniform pressure load held per MuJoCo step. No flow inertia, seal mechanics, "
            "temperature change, other vacuum network connections or step convergence claim."
        )

    def sample(self, k, position):
        volume = number(self.initial + self.area * position, positive=True)
        peak = self.pressure
        if k:
            # Capacitor charge = pV. Its voltage is pV/V0, and the controlled
            # pressure source divides by the instantaneous relative volume.
            lines = [
                "Piston gas inventory",
                ".options reltol=1e-7",
                f"Cgas mass 0 {self.initial} IC={self.pressure * self.volume / self.initial}",
                f"Vratio ratio 0 PWL(0 {self.volume / self.initial} {self.dt} {volume / self.initial})",
                "Bpressure gas 0 V=v(mass)/v(ratio)",
                f"Ileak 0 mass {self.leak}",
                f"Bpump mass 0 I={self.speed if k <= self.stop else 0}*v(gas)",
            ]
            run = solve(
                self.job,
                f"piston-{k}",
                dict(dt_s=self.dt, steps=1),
                lines,
                dict(pressure_Pa="v(gas)"),
                initial=True,
            )
            pressures = run["raw"]["pressure_Pa"]
            if min(pressures) < 0:
                raise ValueError("Negative piston gas pressure")
            self.pressure = pressures[-1]
            peak = max(peak, max(pressures))
        self.volume = volume
        if self.limit is not None and peak > self.limit and not self.failed:
            self.failed = True
            self.job.findings.append(
                dict(
                    check="piston pressure",
                    parts=[self.part],
                    message=f"{self.part} gas pressure {peak:g} Pa above {self.limit:g} Pa by step {k}",
                )
            )
        return dict(
            volume_m3=volume,
            pressure_Pa=self.pressure,
            force_N=(self.pressure - self.outside) * self.area,
            pump_m3_s=self.speed if k < self.stop else 0.0,
        )
