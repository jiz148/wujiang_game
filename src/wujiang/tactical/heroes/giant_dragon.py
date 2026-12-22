"""R154 giant dragon: guarded dragon cohort and life-funded regeneration."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext, Position,
    Skill, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _dragon_friends(battle: Battle, actor: Unit) -> list[Unit]:
    cells = set(square_around_cells(battle, battle.unit_cells(actor), 2))
    return [unit for unit in battle.player_units(actor.player_id)
            if unit.alive and not unit.banished and unit.position is not None
            and not unit.is_summon and not unit.is_clone
            and (unit is actor or unit.race in {"古龙", "飞龙"})
            and any(cell in cells for cell in battle.unit_cells(unit))]


class GiantFreeBreath(RemoteDragonBreathSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "giant_remote_breath"
        self.name = "远程龙息"
        self.description = "每本人轮第一次免费，之后费2魔；每轮最多2次，范内选2×2区域。"

    def directly_damages_on_use(self) -> bool:
        return True

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else super().base_mana_cost_for_payload(battle, actor, payload)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_uses_remaining"] = int(self.uses_this_turn == 0)
        return result

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        value = -15.0 if self.mana_cost_for_payload(battle, actor, payload) == 0 else -32.0
        attack_power = actor.stat("attack")
        full_pierce = self.ignores_shield_for_payload(battle, actor, payload)
        half_pierce = any(getattr(component, "all_damage_half_pierce", False)
                          for component in actor.iter_components())
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            target_attack_power = attack_power
            if target.total_shields() and not full_pierce:
                if not half_pierce:
                    continue
                target_attack_power = max(0.0, attack_power - 1)
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                target_attack_power, target.stat("defense")))
            value += damage * (110.0 if target.player_id != actor.player_id else -140.0)
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class DragonGuardStatus(StatModifierStatus):
    all_damage_half_pierce = True
    half_pierce_damage_skills_only = True

    def __init__(self, *, self_cast: bool) -> None:
        super().__init__("龙吼。守", defense_delta=1, speed_delta=1,
                         duration=2 if self_cast else 1, tick_scope="owner_turn_end",
                         description="守、速各+1；至下本人轮末，普攻和伤害技能半破魔。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"half_ignore_shield": True} if actor is self.owner else {}

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and (ctx.damage_target or "attack" in ctx.tags):
            ctx.half_ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and (ctx.is_skill or "attack" in ctx.tags):
            ctx.half_ignore_shield = True


class DragonGuardRoarSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("giant_guard_roar", "龙吼。守",
                         "3本人轮一次；本人及周围5×5己方古龙/飞龙守、速各+1，普攻和伤害技能半破魔至下本人轮末。",
                         cooldown_turns=3, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return _dragon_friends(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"giant_roar_targets": [unit.unit_id for unit in _dragon_friends(battle, actor)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in _dragon_friends(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = set(payload.get("giant_roar_targets") or [unit.unit_id for unit in _dragon_friends(battle, actor)])
        for target in _dragon_friends(battle, actor):
            if target.unit_id not in declared:
                continue
            if target is not actor:
                ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                             is_hostile=False)
                if ctx.cancelled:
                    continue
            old = target.get_status("龙吼。守")
            if old is not None:
                target.remove_status(old, battle)
            target.add_status(DragonGuardStatus(self_cast=target is actor), source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 得到龙吼守护。", source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return sum(43.0 if not target.has_status("龙吼。守") else 0.0
                   for target in _dragon_friends(battle, actor)) - 18.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class GiantRegenerationStatus(StatusEffect):
    def __init__(self, *, self_cast: bool) -> None:
        super().__init__("超强再生能力", "本人轮初额外自然回血1/4、回魔1，持续4个本人轮。",
                         duration=5 if self_cast else 4, tick_scope="owner_turn_end")

    def on_owner_turn_start(self, battle: Battle) -> None:
        target = self.owner
        if target is None or not target.alive:
            return
        battle.heal(HealContext(source=target, target=target, amount=0.25,
                                action_name="超强再生能力"))
        mana = target.gain_mana(1)
        if mana:
            battle.log_public_event(f"{target.name} 的超强再生能力回魔+{mana:g}。", target=target)


class GiantRegenerationSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("giant_regeneration", "超强再生能力",
                         "消耗自身1/4血，选择范内一名单位（可选自身），没有伤害。目标接下来4个本人回合开始时额外回血1/4、回魔1。",
                         target_mode="unit")

    def directly_damages_on_use(self) -> bool:
        return False

    def _targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit.alive and not unit.banished and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.distance_between_units(actor, unit) <= actor.stat("attack_range")]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.current_hp <= 0.25:
            return False, "超强再生能力需要超过1/4的当前血。"
        if payload and payload.get("target_unit_id"):
            if str(payload["target_unit_id"]) not in {target.unit_id for target in self._targets(battle, actor)}:
                return False, "请选择范内单位。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self._targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target is None or target not in self._targets(battle, actor):
            return
        ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                     is_hostile=actor.player_id != target.player_id)
        if ctx.cancelled or actor.current_hp <= 0.25:
            return
        # The caster pays HP even when targeting itself. This is not a damage event.
        actor.current_hp = round(actor.current_hp - 0.25, 4)
        old = target.get_status("超强再生能力")
        if old is not None:
            target.remove_status(old, battle)
        target.add_status(GiantRegenerationStatus(self_cast=target is actor), source=actor)
        battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 血-1/4，{target.name} 获得额外自然回复。", source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self._targets(battle, actor)
                if unit.player_id == actor.player_id]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (target is None or target.player_id != actor.player_id
                or target not in self._targets(battle, actor) or target.has_status("超强再生能力")
                or actor.current_hp <= 0.25):
            return -1000.0
        missing_hp = max(0.0, target.max_health - target.current_hp)
        missing_mana = max(0.0, target.stat("mana") - target.current_mana)
        return missing_hp * 140.0 + missing_mana * 17.0 + 12.0 - (45.0 if actor.current_hp <= 0.5 else 28.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class GiantProtectionAura(BattleFieldEffect):
    def __init__(self, dragon_id: str) -> None:
        super().__init__("巨龙护卫", "巨龙周围己方单位每个英雄回合额外免费保护一次。")
        self.dragon_id = dragon_id
        self.used_turn_by_unit: dict[str, int] = {}

    def _eligible(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        dragon = battle.units.get(self.dragon_id)
        return bool(dragon is not None and dragon.alive and not dragon.banished
                    and dragon.position is not None and actor.alive and actor.position is not None
                    and actor.player_id == dragon.player_id and actor is not dragon
                    and skill.code == "protection" and any(
                        cell in square_around_cells(battle, battle.unit_cells(dragon), 1)
                        for cell in battle.unit_cells(actor)))

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return (self._eligible(battle, actor, skill)
                and self.used_turn_by_unit.get(actor.unit_id) != battle.turn_number)

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        self.used_turn_by_unit[actor.unit_id] = battle.turn_number
        battle.log_public_event(f"{actor.name} 在巨龙周围，额外免费使用一次保护。", source=actor)

class GiantProtectionTrait(Trait):
    def __init__(self) -> None:
        super().__init__("巨龙护卫", "周围己方单位每个英雄回合额外免费保护一次。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if owner is not None and not any(isinstance(effect, GiantProtectionAura)
                                         and effect.dragon_id == owner.unit_id
                                         for effect in battle.field_effects):
            battle.add_field_effect(GiantProtectionAura(owner.unit_id), source=owner)

    def on_owner_destruction_pending(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not owner.alive:
            for effect in list(battle.field_effects):
                if isinstance(effect, GiantProtectionAura) and effect.dragon_id == owner.unit_id:
                    battle.remove_field_effect(effect)
