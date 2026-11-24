"""Reusable directional basic attack with one hit per unit in a straight line."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class DirectionalLineBasicAttack(Trait):
    overrides_basic_attack_shape = True

    def __init__(self, name: str, description: str, *, line_length: int) -> None:
        super().__init__(name, description)
        self.line_length = line_length

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        return [(cells[0], cells) for dx, dy in ALL_DIRECTIONS
                if (cells := [cell for step in range(1, self.line_length + 1)
                              if battle.in_bounds(cell := actor.position.offset(dx * step, dy * step))])]

    def area(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution") and data.get("attack_cells"):
            return battle.payload_positions(data, "attack_cells")
        if data.get("reaction_attack") and data.get("target_unit_id"):
            target = battle.units.get(str(data["target_unit_id"]))
            if target is not None:
                for _, cells in self.patterns(battle, actor):
                    if any(cell in battle.unit_cells(target) for cell in cells):
                        return cells
        selected = battle.payload_positions(data, "cells") if data.get("cells") else []
        for marker, cells in self.patterns(battle, actor):
            if selected == [marker]:
                return cells
        raise ActionError(f"{self.name}需要选择一个方向的首格。")

    def validate_declaration(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self.area(battle, actor, payload)

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self.area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not payload or (not payload.get("cells") and not payload.get("reaction_attack")):
            return {}
        return {"attack_cells": positions_to_dict(self.area(battle, actor, payload)),
                "area_attack": True, "single_hit_per_recipient": True,
                "attack_name": self.name}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self.patterns(battle, actor)
        markers = [marker for marker, _ in patterns]
        coverage = sorted({cell for _, cells in patterns for cell in cells},
                          key=lambda cell: (cell.y, cell.x))
        return {"cells": positions_to_dict(markers),
                "target_unit_ids": sorted({unit.unit_id for _, cells in patterns
                                           for unit in battle.effect_units_at_cells(cells)
                                           if unit.player_id != actor.player_id}),
                "secondary_cells": positions_to_dict(coverage), "requires_target": True,
                "pattern_destinations": [{"pattern": positions_to_dict([marker]),
                                          "destination_cells": positions_to_dict(cells)}
                                         for marker, cells in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False, "required_cells": 1,
                              "patterns": [positions_to_dict([marker]) for marker in markers]}}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best: tuple[float, Position] | None = None
        for marker, cells in self.patterns(battle, actor):
            score = sum(min(unit.current_hp, battle.damage_rule.calculate_damage(
                            actor.stat("attack"), unit.stat("defense"))) * 100.0
                        for unit in battle.effect_units_at_cells(cells)
                        if unit.player_id != actor.player_id and not unit.physical_immunity)
            if score > 0 and (best is None or score > best[0]):
                best = score, marker
        return ({"type": "attack", "unit_id": actor.unit_id,
                 "cells": positions_to_dict([best[1]])} if best is not None else None)
