"""One reusable, player-selectable 2x2 ordinary attack area."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait, Unit
from wujiang.tactical.heroes.common import positions_to_dict


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class SquareAreaBasicAttackTrait(Trait):
    """One selected complete 2×2 area per ordinary attack."""

    def __init__(self, hero_name: str) -> None:
        self.hero_name = hero_name
        super().__init__("攻击2×2", "每次普通攻击选择当前范内一片完整2×2面积。")

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        origins = set(battle.unit_cells(actor))
        result = []
        for y in range(battle.height - 1):
            for x in range(battle.width - 1):
                anchor = Position(x, y)
                area = [Position(x + dx, y + dy) for dy in range(2) for dx in range(2)]
                if origins.intersection(area):
                    continue
                if any(battle.cells_are_straight_aligned(origin, cell)
                       and origin.distance_to(cell) <= actor.targeting_range()
                       for origin in origins for cell in area):
                    result.append((anchor, area))
        return result

    def area(self, battle: Battle, actor: Unit,
             payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        raw = data.get("cells")
        if not isinstance(raw, list) or len(raw) != 1:
            if data.get("reaction_attack"):
                target = battle.units.get(str(data.get("target_unit_id") or ""))
                if target is not None:
                    return next((area for _, area in self.patterns(battle, actor)
                                 if set(area).intersection(battle.unit_cells(target))), [])
            raise ActionError(f"{self.hero_name}普攻须选择一片2×2区域的角格。")
        anchor = battle.payload_positions(data, "cells")
        if len(anchor) == 1:
            for choice, area in self.patterns(battle, actor):
                if choice == anchor[0]:
                    return area
        raise ActionError("所选2×2面积不在合法普攻范围内。")

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self.area(battle, actor, payload)

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self.area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        if not data.get("cells") and not data.get("reaction_attack"):
            return {}
        return {"attack_cells": positions_to_dict(self.area(battle, actor, data)),
                "area_attack": True, "single_hit_per_recipient": True,
                "attack_name": f"{self.hero_name}2×2普攻"}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self.patterns(battle, actor)
        targets = sorted({unit.unit_id for _, area in patterns
                          for unit in battle.effect_units_at_cells(area)
                          if unit.player_id != actor.player_id
                          and battle.unit_can_be_selected(unit, actor=actor)[0]})
        return {"cells": positions_to_dict(anchor for anchor, _ in patterns),
                "target_unit_ids": targets, "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [{"pattern": [anchor.to_dict()],
                                          "destination_cells": positions_to_dict(area)}
                                         for anchor, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor, _ in patterns]}}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        ranked: list[tuple[float, Position]] = []
        for anchor, area in self.patterns(battle, actor):
            enemies = [unit for unit in battle.effect_units_at_cells(area)
                       if unit.player_id != actor.player_id and _present(unit)
                       and battle.unit_can_be_selected(unit, actor=actor)[0]]
            if not enemies:
                continue
            score = sum(12.0 if unit.total_shields() else
                        min(unit.current_hp, battle.damage_rule.calculate_damage(
                            actor.stat("attack"), unit.stat("defense"))) * 80.0
                        for unit in enemies if not unit.physical_immunity)
            ranked.append((score, anchor))
        if not ranked:
            return None
        _, anchor = max(ranked, key=lambda item: (item[0], -item[1].y, -item[1].x))
        return {"type": "attack", "unit_id": actor.unit_id,
                "cells": [anchor.to_dict()]}


