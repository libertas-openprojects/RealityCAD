"""Prescribed motion source. No CAD, UI, or collision dependencies."""

from dataclasses import asdict, dataclass
from fractions import Fraction
from math import cos, isfinite, radians, sin

import numpy as np


@dataclass(frozen=True)
class Move:
    part: str
    axis: str
    amount: float
    start_s: float
    duration_s: float
    steps: int
    kind: str = "Translate"
    pivot_mm: tuple = (0.0, 0.0, 0.0)

    @property
    def start(self):
        return Fraction(str(self.start_s))

    @property
    def end(self):
        return self.start + Fraction(str(self.duration_s))

    def validate(self):
        if (
            not isinstance(self.part, str)
            or not self.part
            or self.axis not in ("X", "Y", "Z")
        ):
            raise ValueError("Choose a part and model axis")
        if (
            self.kind not in ("Translate", "Rotate")
            or not isinstance(self.pivot_mm, (list, tuple))
            or len(self.pivot_mm) != 3
        ):
            raise ValueError("Expected translation or rotation and an XYZ pivot")
        numbers = (self.amount, self.start_s, self.duration_s, *self.pivot_mm)
        if any(type(n) not in (int, float) or not isfinite(n) for n in numbers):
            raise ValueError("Use finite numeric motion parameters")
        if not self.amount or self.start_s < 0 or self.duration_s <= 0:
            raise ValueError(
                "Use nonzero travel, nonnegative start and positive duration"
            )
        if type(self.steps) is not int or self.steps < 1:
            raise ValueError("Expected a positive interval count")

    def transform(self, fraction):
        """Relative displacement around a fixed model axis, using column vectors."""
        matrix = np.eye(4)
        i = "XYZ".index(self.axis)
        amount = self.amount * float(fraction)
        if self.kind == "Translate":
            matrix[i, 3] = amount
        else:
            a = radians(amount)
            j, k = (i + 1) % 3, (i + 2) % 3
            matrix[j, j] = matrix[k, k] = cos(a)
            matrix[k, j], matrix[j, k] = sin(a), -sin(a)
            matrix[:3, 3] = self.pivot_mm - matrix[:3, :3] @ self.pivot_mm
        return matrix


@dataclass(frozen=True)
class Sample:
    time_s: float
    poses: dict  # Part ID -> 3x4 world transform from original STEP coordinates.
    nonlinear: frozenset  # Parts with non-linear point paths since the previous sample.
    turns: dict | None = (
        None  # Unknown for dynamics. Never infer rotation from endpoints.
    )


class Program:
    def __init__(self, moves):
        if not moves:
            raise ValueError("Add at least one move")
        self.moves = tuple(moves)
        for move in self.moves:
            move.validate()
        if sum(m.steps for m in self.moves) > 10000:
            raise ValueError(
                "This editor supports up to 10,000 requested steps per program"
            )
        self.tracks = {}
        times = {Fraction(0)}
        for move in sorted(self.moves, key=lambda m: m.start):
            track = self.tracks.setdefault(move.part, [])
            if track and track[-1].end > move.start:
                raise ValueError(
                    f"Overlapping moves on {move.part}. Adjust start or duration."
                )
            track.append(move)
            step = (move.end - move.start) / move.steps
            times.update(move.start + i * step for i in range(move.steps + 1))
        self.times = sorted(times)

    def samples(self, times=None):
        # Every segment boundary is present, even when two clocks differ.
        previous = None
        for t in self.times if times is None else times:
            turns = {}
            poses, nonlinear = {}, set()
            for part, track in self.tracks.items():
                pose = np.eye(4)
                for move in track:
                    if t <= move.start:
                        break
                    if t <= move.end and move.kind == "Rotate":
                        nonlinear.add(part)
                        if previous is not None and previous >= move.start:
                            angle = (
                                Fraction(str(move.amount))
                                * (t - previous)
                                / (move.end - move.start)
                            )
                            turns[part] = ("XYZ".index(move.axis), move.pivot_mm, angle)
                    fraction = min(1, (t - move.start) / (move.end - move.start))
                    pose = move.transform(fraction) @ pose
                poses[part] = pose[:3].tolist()
            yield Sample(float(t), poses, frozenset(nonlinear), turns)
            previous = t

    def encode(self):
        return {"version": 1, "moves": [asdict(m) for m in self.moves]}

    @classmethod
    def decode(cls, data):
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or not isinstance(data.get("moves"), list)
        ):
            raise ValueError("Expected a version 1 motion program")
        try:
            return cls([Move(**row) for row in data["moves"]])
        except (TypeError, OverflowError) as exc:
            raise ValueError("Invalid motion parameters") from exc
