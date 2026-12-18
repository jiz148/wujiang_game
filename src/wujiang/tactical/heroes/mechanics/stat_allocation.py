"""Describe a point allocation without changing the battle's choice protocol."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from wujiang.tactical.engine.core import Stats


@dataclass(frozen=True, slots=True)
class StatAllocation:
    order: tuple[str, ...]
    total: int
    minimums: tuple[int, ...]
    maximums: tuple[int, ...]
    choice_mode: str

    @classmethod
    def attack_defense_range(cls, total: int, maximum: int) -> StatAllocation:
        return cls(("attack", "defense", "attack_range"), total, (1, 1, 1),
                   (maximum,) * 3, "choice_code")

    @classmethod
    def all_stats(cls, total: int) -> StatAllocation:
        minimums = (1, 1, 1, 1, 0)
        free = total - sum(minimums)
        return cls(("attack", "defense", "speed", "attack_range", "mana"), total,
                   minimums, tuple(low + free for low in minimums), "sequential_numbers")

    def from_base(self, stats: Stats, selected: Sequence[int] = ()) -> dict[str, Any]:
        return self.describe([getattr(stats, stat) for stat in self.order], selected)

    def describe(self, preferred: Sequence[float], selected: Sequence[int] = ()) -> dict[str, Any]:
        locked = len(selected)
        values = [*selected, *self.minimums[locked:]]
        # Each next point goes where it adds the least squared error. This keeps
        # the submitted prefix fixed and avoids enumerating legal combinations.
        for _ in range(self.total - sum(values)):
            available = (i for i in range(locked, len(values)) if values[i] < self.maximums[i])
            index = min(available, key=lambda i: values[i] - preferred[i])
            values[index] += 1
        return {"order": list(self.order), "total": self.total,
                "minimums": dict(zip(self.order, self.minimums)),
                "maximums": dict(zip(self.order, self.maximums)),
                "values": values, "choice_mode": self.choice_mode, "locked": locked}
