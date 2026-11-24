"""R171 被压迫的人民：规则明确的区域投石器。

逐格生命与普攻额度尚待确认；本模块不自行定义这些规则。
"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def legal_growth_cells(battle: Battle, actor: Unit) -> list[Position]:
    """Return legal orthogonal extensions of the current connected body."""
    if not actor.alive or actor.banished or actor.position is None:
        return []
    body = set(battle.unit_cells(actor))
    original_offsets = list(actor.footprint_offsets)
    candidates = {cell.offset(dx, dy) for cell in body
                  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    legal: list[Position] = []
    try:
        for cell in sorted(candidates - body, key=lambda item: (item.y, item.x)):
            if not battle.in_bounds(cell):
                continue
            actor.set_footprint_cells([*body, cell])
            if battle.can_place_unit(actor, actor.position, ignore=actor, mover=actor):
                legal.append(cell)
    finally:
        actor.set_footprint_offsets(original_offsets)
    return legal


class RevolutionaryGrowthStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("革命军成长", "每个己方英雄回合开始时选择一个合法正交邻格扩展身体。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or active_unit.player_id != owner.player_id):
            return
        options = legal_growth_cells(battle, owner)
        if not options:
            return
        codes = [f"{cell.x},{cell.y}" for cell in options]
        selected = battle.optional_position_choice(
            owner, codes, action_name="革命军：选择增加一格身体",
            kind="required_placement", choice_context={"source_unit_id": owner.unit_id})
        if selected not in codes:
            raise ActionError("请选择一个与身体正交相连且可进入的格子。")
        x, y = (int(part) for part in selected.split(",", 1))
        owner.set_footprint_cells([*battle.unit_cells(owner), Position(x, y)])
        battle.log_public_event(f"{owner.name} 的革命军扩展至 ({x},{y})。", source=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_placement"
                or prompt.get("action_name") != "革命军：选择增加一格身体"):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (ValueError, AttributeError):
            return -1000.0
        cell = Position(x, y)
        if cell not in legal_growth_cells(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        approach = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=8)
        return 32.0 - approach * 3.0


class RevolutionaryArmySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("revolutionary_army", "革命军",
                         "本场一次；之后每个己方英雄回合开始时选择一个合法正交邻格扩展身体。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((False, "革命军已经发动。") if actor.has_status("革命军成长") else (True, ""))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(RevolutionaryGrowthStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 发动革命军。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return 64.0 + min(10, len(legal_growth_cells(battle, actor))) * 2.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class OppressedCatapultSkill(Skill):
    """在范5内选完整2×2区域，以固定威力2造成一次技能伤害。"""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("oppressed_catapult", "投石器",
                         "每本人轮一次；在范5内选择2×2区域，以固定威力2造成技能伤害。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2, attack_range=5)

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_oppressed_catapult_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_oppressed_catapult_cells": positions_to_dict(
            self.chosen_cells(battle, actor, payload))}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=2, is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -7.0
        enemy_impact = False
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            power = 2 + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            expected = max(0.0, battle.damage_rule.calculate_damage(power, target.stat("defense")))
            impact = min(target.current_hp, expected) * 65.0
            if target.total_shields():
                impact = 18.0
            if target.player_id == actor.player_id:
                value -= 1.5 * impact
            else:
                value += impact
                enemy_impact |= impact > 0
        return value if enemy_impact and value > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

