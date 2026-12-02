"""R064 光与暗之龙: alternating mana field and target-scoped Divine Light."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.crow_d import CrowCutTargetStatus
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _cycle_trait(actor: Unit) -> LightDarkCycleTrait:
    return next(trait for trait in actor.traits if isinstance(trait, LightDarkCycleTrait))


class DarkNoRecoveryField(BattleFieldEffect):
    def __init__(self, owner_id: str) -> None:
        super().__init__("光与暗之龙：暗态禁回魔", "来源仍在场且为暗属性时，全场不能回魔。")
        self.owner_id = owner_id

    def modify_mana_gain_for_unit(self, battle: Battle, unit: Unit, amount: float) -> float:
        source = battle.units.get(self.owner_id)
        if (amount > 0 and _present(source) and source.attribute == "暗"
                and not source.innate_traits_suppressed()
                and any(isinstance(trait, LightDarkCycleTrait) for trait in source.traits)):
            return 0.0
        return amount

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        source = battle.units.get(self.owner_id)
        result["active"] = bool(_present(source) and source.attribute == "暗"
                                and not source.innate_traits_suppressed())
        return result


class LightDarkCycleTrait(Trait):
    def __init__(self) -> None:
        super().__init__("光暗交替", "每本人轮开始光暗互换；光态自然回魔，暗态令全场不能回魔。")
        self.chaos_active = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner) or owner.innate_traits_suppressed():
            return
        if not any(isinstance(effect, DarkNoRecoveryField) and effect.owner_id == owner.unit_id
                   for effect in battle.field_effects):
            battle.add_field_effect(DarkNoRecoveryField(owner.unit_id), source=owner)
        owner.attribute = "暗" if owner.attribute == "光" else "光"
        battle.log_public_event(f"{owner.name} 切换为{owner.attribute}属性。", source=owner)
        if owner.attribute == "光":
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 光态自然回魔{gained:g}。", source=owner)

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for effect in list(battle.field_effects):
            if isinstance(effect, DarkNoRecoveryField) and effect.owner_id == owner.unit_id:
                battle.remove_field_effect(effect)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["chaos_active"] = self.chaos_active
        result["attribute"] = self.owner.attribute if self.owner is not None else ""
        return result


class DivineLightProtectedStatus(CrowCutTargetStatus):
    def __init__(self, declaration_id: str, source_id: str) -> None:
        super().__init__(declaration_id, source_id)
        self.name = "神光：本次无效"
        self.description = "当前施技者的本次技能只对该受体无效。"


class DivineLightSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("divine_light", "神光",
                         "随时连锁；费当前血一半，没有伤害；命中施技者后只令本次技能对所选友军无效。",
                         timing="instant", target_mode="ally")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "神光只能在其他单位施技的连锁窗口使用。"

    def _protected(self, battle: Battle, actor: Unit, queued: QueuedAction) -> list[Unit]:
        return [battle.units[unit_id] for unit_id in dict.fromkeys(queued.reaction_target_unit_ids)
                if unit_id in battle.units and _present(battle.units[unit_id])
                and battle.units[unit_id].player_id == actor.player_id]

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.action_type != "skill" or queued_action.actor_id == actor.unit_id:
            return False, "只能针对其他单位刚声明的技能。"
        if not self._protected(battle, actor, queued_action):
            return False, "该技能未影响己方受体。"
        caster = battle.units.get(queued_action.actor_id)
        if not _present(caster):
            return False, "施技者已离场。"
        chaos = _cycle_trait(actor).chaos_active
        if not chaos and not battle.unit_target_in_range_and_line(actor, caster, actor.targeting_range()):
            return False, "施技者不在神光范围内。"
        if caster.magic_immunity and not chaos:
            return False, "施技者的魔免挡住神光。"
        return True, ""

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        protected = self._protected(battle, actor, queued_action)
        target_id = str((payload or {}).get("target_unit_id") or "")
        if not target_id and len(protected) == 1:
            return True, ""
        return ((True, "") if target_id in {unit.unit_id for unit in protected}
                else (False, "请选择本次技能影响的一个己方受体。"))

    def reaction_preview(self, battle: Battle, actor: Unit, queued_action: QueuedAction) -> dict[str, Any]:
        protected = self._protected(battle, actor, queued_action)
        return {"cells": [cell.to_dict() for unit in protected for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in protected],
                "secondary_cells": [], "requires_target": len(protected) > 1}

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        paid = actor.current_hp / 2
        actor.current_hp -= paid
        battle.log_public_event(f"{actor.name} 为神光支付现血一半（{paid:g}）。", source=actor)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any], queued_action: QueuedAction) -> None:
        caster = battle.units.get(queued_action.actor_id)
        protected = self._protected(battle, actor, queued_action)
        target_id = str(payload.get("target_unit_id") or (protected[0].unit_id if len(protected) == 1 else ""))
        target = next((unit for unit in protected if unit.unit_id == target_id), None)
        if not _present(caster) or target is None:
            return
        checked = battle.validate_target(actor, caster, action_name=self.name,
                                         is_skill=True, is_hostile=True, damage_target=False,
                                         ignore_magic_immunity=_cycle_trait(actor).chaos_active,
                                         tags={"skill", self.code})
        if checked.cancelled or checked.target.skill_non_damage_effects_blocked():
            battle.log_public_event(f"{actor.name} 的神光被 {caster.name} 挡住。", source=actor, target=caster)
            return
        declaration_id = str(queued_action.payload.get("declaration_id") or "")
        target.add_status(DivineLightProtectedStatus(declaration_id, caster.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 以神光命中 {caster.name}，保护 {target.name} 免受其本次技能。",
                                source=actor, target=target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("神光只能在连锁窗口使用。")

    def ai_reaction_payloads(self, battle: Battle, actor: Unit, queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code, "target_unit_id": unit.unit_id}
                for unit in self._protected(battle, actor, queued_action)]

    def _reaction_value(self, battle: Battle, actor: Unit, queued: QueuedAction, target: Unit) -> float:
        caster = battle.units.get(queued.actor_id)
        if caster is None:
            return -1000.0
        if caster.player_id == actor.player_id:
            return -1000.0
        damage = battle.damage_rule.calculate_damage(
            float(queued.payload.get("declared_source_attack") or caster.stat("attack")),
            target.stat("defense"))
        if not battle.queued_action_would_damage_unit(queued, target):
            damage = 0.0
        if target.total_shields() and not queued.payload.get("ignore_shield"):
            damage = 0.0
        rescue = min(target.current_hp, damage) * (150.0 if damage >= target.current_hp else 85.0)
        own_cost = actor.current_hp * (4.0 if target is not actor else 2.0)
        return rescue + (24.0 if queued.action_type == "skill" and damage == 0 else 0.0) - own_cost

    def ai_lightweight_reaction_candidates(self, battle: Battle, actor: Unit,
                                           queued_action: QueuedAction) -> list[tuple[float, dict[str, Any]]]:
        return [(score, payload) for payload in self.ai_reaction_payloads(battle, actor, queued_action, {})
                if (target := battle.units.get(payload["target_unit_id"])) is not None
                and (score := self._reaction_value(battle, actor, queued_action, target)) > 0]

    def ai_reaction_score(self, context: Any) -> float:
        target = context.battle.units.get(str(context.payload.get("target_unit_id") or ""))
        return (self._reaction_value(context.battle, context.actor, context.queued_action, target)
                if target is not None else -1000.0)

    def automatic_reaction_payload(self, battle: Battle, actor: Unit,
                                   queued_action: QueuedAction) -> dict[str, Any] | None:
        if not _cycle_trait(actor).chaos_active:
            return None
        candidates = self.ai_lightweight_reaction_candidates(battle, actor, queued_action)
        if not candidates or direct_scoring():
            return {"type": "chain_skip"}
        if battle.roll_chance(0.5, action_name="混沌秩序神光判定", beneficiary_player_id=actor.player_id):
            return max(candidates, key=lambda item: item[0])[1]
        return {"type": "chain_skip"}


class ChaosOrderSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("chaos_order", "混沌秩序",
                         "本场一次：神光永久全场无视魔免，不能手动使用；敌方施技时自动公开掷1/2尝试保护。",
                         max_uses_per_battle=1, target_mode="self")
        self.is_ultimate = True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if _cycle_trait(actor).chaos_active:
            return -1000.0
        enemies = sum(1 for unit in battle.enemy_units(actor.player_id) if _present(unit))
        return 32.0 + 12.0 * enemies if actor.current_hp >= 1 else 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        _cycle_trait(actor).chaos_active = True
        battle.log_public_event(f"{actor.name} 开启混沌秩序，神光改为全场自动回应。", source=actor)
