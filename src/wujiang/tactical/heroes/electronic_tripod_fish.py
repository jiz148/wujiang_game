"""R235 Electronic Tripod Fish: mobility, self blast, and return growth."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import DashMoveSkill, StatModifierStatus, payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


class ElectricPulseSkill(DashMoveSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True

    def __init__(self) -> None:
        super().__init__("electric_pulse", "电器脉冲", "每个本人回合一次，沿合法路径移动至多5格。",
                         max_distance=5, mana_cost=0, max_uses_per_turn=1)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float | None:
        if actor.position is None:
            return None
        try:
            destination = payload_position(payload)
        except (KeyError, TypeError, ValueError):
            return None
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies:
            return 0.0
        current = min(battle.unit_distance_to_cell(unit, actor.position) for unit in enemies)
        after = min(battle.unit_distance_to_cell(unit, destination) for unit in enemies)
        reach = actor.targeting_range()
        gap_gain = max(0, current - reach) - max(0, after - reach)
        current_threat = sum(battle.unit_distance_to_cell(unit, actor.position) <= unit.targeting_range()
                             for unit in enemies)
        after_threat = sum(battle.unit_distance_to_cell(unit, destination) <= unit.targeting_range()
                           for unit in enemies)
        return 10.0 * gap_gain + 13.0 * (current_threat - after_threat) - 5.0

    def ai_move_score(self, context: AISkillScoreContext, base_score: float,
                      destination: Position) -> float:
        value = self.ai_payload_value(context.battle, context.actor, destination.to_dict())
        return base_score + 0.5 * value if value is not None and value > 0 else -1000.0


class TripodSelfDestructSkill(Skill):
    ai_payload_value_owned = True
    excludes_caster_from_effect = True

    def __init__(self) -> None:
        super().__init__("tripod_self_destruct", "自爆",
                         "以自身为中心的5×5内其他双方单位受到威力5半破魔技能伤；全部结算后自身破坏。",
                         target_mode="self")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), radius=2)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": [], "target_unit_ids": [unit.unit_id for unit in self.targets(battle, actor)],
                "secondary_cells": positions_to_dict(cells), "requires_target": False}

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return battle.effect_units_at_cells(self.cells(battle, actor), ignore=actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def half_ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        return True

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return any(unit.player_id != actor.player_id and not unit.magic_immunity
                   and battle.damage_rule.calculate_damage(5 - int(unit.total_shields() > 0),
                                                           unit.stat("defense")) > 0
                   for unit in self.targets(battle, actor))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.position is None:
            return -1000.0
        value = -125.0 * actor.current_hp
        for unit in self.targets(battle, actor):
            if unit.magic_immunity:
                continue
            power = 5 - int(unit.total_shields() > 0)
            damage = min(unit.current_hp, battle.damage_rule.calculate_damage(power, unit.stat("defense")))
            shield_value = 9.0 if unit.total_shields() > 0 else 0.0
            effect = (125.0 if not unit.is_summon and not unit.is_clone else 65.0) * damage + shield_value
            value += effect if unit.player_id != actor.player_id else -1.4 * effect
        return value

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in list(self.targets(battle, actor)):
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=5, is_skill=True,
                    half_ignore_shield=True, action_name=self.name,
                    tags={"skill", self.code},
                ))
        if actor.alive:
            battle.log_public_event(f"{actor.name} 的自爆结算完毕，本体被破坏。",
                                    source=actor, target=actor)
            actor.current_hp = 0.0
            actor.alive = False
            battle.cleanup_dead_units()


class TripodReturnGrowth(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("电子三脚鱼复入进化", description="真正被破坏后重新召入时攻、守、范各+2，最高4。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name in {"attack", "defense", "attack_range"}:
            return min(4.0, value + 2.0)
        return value


class TripodReturnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("破坏后进化", "本体从真正被破坏状态重新召回场上时，攻、守、范各+2，最高4。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or not getattr(owner, "destruction_count", 0):
            return
        if owner.has_status("电子三脚鱼复入进化"):
            return
        owner.add_status(TripodReturnGrowth(), source=owner)
        battle.log_public_event(f"{owner.name} 毁后复入，攻守范各提升至最多4。",
                                source=owner, target=owner)
