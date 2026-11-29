"""Reusable dragon breath skills."""

from __future__ import annotations

from typing import Any
from wujiang.tactical.engine.core import ActionError, Battle
from wujiang.tactical.engine.core import DamageContext
from wujiang.tactical.engine.core import HeroUnit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.engine.core import Skill
from wujiang.tactical.engine.core import Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import match_payload_pattern
from wujiang.tactical.heroes.common import pattern_selection_preview
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect
from wujiang.tactical.heroes.mechanics.next_five_effects import damage_followup_effect_applies
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import nearby_rectangle_patterns


class DragonBreathSkill(Skill):
    ai_area_bonus_codes = frozenset({"dragon_breath", "remote_dragon_breath"})
    ai_payload_value_owned = True

    excludes_caster_from_effect = True

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.r18_effect_score(self)

    def __init__(self) -> None:
        super().__init__(
            "dragon_breath",
            "龙息",
            "普通技能：费 2 魔，每回合最多 2 次，近身选择 2*2 区域；按当前攻造成伤害。",
            mana_cost=2,
            max_uses_per_turn=2,
            target_mode="cell",
        )

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        return nearby_rectangle_patterns(battle, actor, 2, 2)

    def ai_payload_candidates(self, battle: Battle, actor: HeroUnit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)}
                for pattern in self.patterns(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: HeroUnit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, KeyError):
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            hostile = target.player_id != actor.player_id
            if target.total_shields() > 0:
                value += 7.0 if hostile else -12.0
                continue
            damage = battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense"))
            impact = max(0.0, float(damage)) * 8.0
            value += (35.0 if hostile else -55.0) * impact * max(
                1, battle.unit_hit_count_for_cells(target, cells))
        return value - self.mana_cost_for_payload(battle, actor, payload) * 7.0

    def chosen_cells(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_area_cells") if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload)
        for unit in self.declared_area_targets(battle, actor, payload, cells):
            battle.resolve_damage(
                DamageContext(
                    source=actor,
                    target=unit,
                    attack_power=actor.stat("attack"),
                    is_skill=True,
                    action_name=self.name,
                    area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                    tags={"skill", self.code},
                )
            )

    def declared_area_targets(self, battle: Battle, actor: HeroUnit,
                              payload: dict[str, Any], cells: list[Position]) -> list[Unit]:
        """Keep the reaction window tied to declaration, then recheck position."""
        if "declared_breath_target_ids" not in payload:
            return battle.effect_units_at_cells(cells, ignore=actor)
        selected = set(cells)
        targets: list[Unit] = []
        for target_id in payload["declared_breath_target_ids"]:
            unit = battle.units.get(str(target_id))
            if (unit is not None and unit is not actor and unit.alive
                    and not unit.banished and unit.position is not None
                    and selected.intersection(battle.unit_cells(unit))):
                targets.append(unit)
        return targets

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen_cells(battle, actor, payload)
        return {"declared_area_cells": positions_to_dict(cells),
                "declared_breath_target_ids": [unit.unit_id for unit in
                                               battle.effect_units_at_cells(cells, ignore=actor)]}

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        cell_keys = {(cell["x"], cell["y"]) for cell in preview["cells"]}
        targets = [
            unit.unit_id
            for unit in battle.effect_units_at_cells([Position(x, y) for x, y in cell_keys], ignore=actor)
            if battle.unit_can_be_selected(unit, actor=actor)[0]
        ]
        preview.update({"target_unit_ids": targets, "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)  # type: ignore[return-value]


class RemoteDragonBreathSkill(DragonBreathSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "remote_dragon_breath"
        self.name = "远程龙息"
        self.description = "普通技能：费 2 魔，每回合最多 2 次，远程选择 2*2 区域；按当前攻造成伤害。"

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2)


