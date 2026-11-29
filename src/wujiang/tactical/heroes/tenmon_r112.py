"""R112's source-confirmed time field; unresolved space rules stay out of this kit."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


class SpaceFistSkill(Skill):
    """The source's 3×3 spell, using the ordinary remote-area damage rule."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("tenmon_space_fist", "裂空拳",
                         "花1.5魔；在当前范内选择3×3区域，以当前攻伤害其中单位。",
                         mana_cost=1.5, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3)

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_space_fist_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有合法的3×3范围。"
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError, KeyError):
                return False, "请选择合法的3×3范围。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen_cells(battle, actor, payload)
        return {"declared_space_fist_cells": positions_to_dict(cells),
                "declared_space_fist_targets": [unit.unit_id for unit in
                    battle.effect_units_at_cells(cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("declared_space_fist_targets")
        if isinstance(ids, list):
            return [unit for unit_id in ids
                    if (unit := battle.units.get(str(unit_id))) is not None and unit.alive]
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0
        score, enemy_impact = -18.0, 0.0
        for target in battle.effect_units_at_cells(cells):
            if (target.player_id != actor.player_id
                    and not battle.unit_can_be_selected(target, actor=actor)[0]):
                continue
            if target.magic_immunity:
                continue
            if target.total_shields() > 0 and target.player_id != actor.player_id:
                impact = 20.0
            else:
                power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
                damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
                impact = min(target.current_hp, max(0.0, damage)) * 100.0
            if target.player_id == actor.player_id:
                score -= impact * 1.5
            else:
                enemy_impact += impact
                score += impact
        return score if enemy_impact > 0 and score > 0 else -1000.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        selected = set(cells)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if (not target.alive or target.position is None or target.banished
                    or not selected.intersection(battle.unit_cells(target))):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))


class TimeChaosField(BattleFieldEffect):
    """A live global speed penalty, including units entering after declaration."""

    def __init__(self, source: Unit) -> None:
        super().__init__("时间混沌", "本体以外的所有单位速−3，持续4个本人进攻回合。")
        self.source_unit_id = source.unit_id
        self.remaining_owner_turns = 4

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if (stat_name == "speed" and unit.unit_id != self.source_unit_id
                and not unit.magic_immunity and not unit.skill_non_damage_effects_blocked()):
            return value - 3
        return value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_unit_id)
        if source is None or not source.alive:
            battle.remove_field_effect(self)
        elif ended_player_id == source.player_id and battle.unit_belongs_to_current_turn(source):
            self.remaining_owner_turns -= 1
            if self.remaining_owner_turns <= 0:
                battle.remove_field_effect(self)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["remaining_owner_turns"] = self.remaining_owner_turns
        data["source_unit_id"] = self.source_unit_id
        return data


class TimeChaosSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("tenmon_time_chaos", "时间混沌",
                         "大招：全场除本体外速−3，持续4个本人进攻回合。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [{"x": x, "y": y} for y in range(battle.height)
                          for x in range(battle.width)],
                "target_unit_ids": [], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if any(isinstance(field, TimeChaosField) and field.source_unit_id == actor.unit_id
               for field in battle.field_effects):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished]
        if not enemies:
            return -1000.0
        allies = [unit for unit in battle.player_units(actor.player_id)
                  if unit is not actor and unit.alive and not unit.banished]
        def loss(unit: Unit) -> float:
            if unit.magic_immunity or unit.skill_non_damage_effects_blocked():
                return 0.0
            return min(3.0, max(0.0, unit.stat("speed") - 1.0))
        enemy_loss = sum(loss(unit) for unit in enemies)
        ally_loss = sum(loss(unit) for unit in allies)
        return 14.0 * (enemy_loss - ally_loss) - 12.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(TimeChaosField(actor), source=actor)
        battle.log_public_event(f"{actor.name} 发动时间混沌：全场其他单位速−3。", source=actor)
