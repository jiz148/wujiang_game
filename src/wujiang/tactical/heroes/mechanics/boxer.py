"""R206 ring taunt and block-counter skill."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
if TYPE_CHECKING:
    from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext

from wujiang.tactical.engine.core import (
    ActionError, Battle, HeroUnit, Position, QueuedAction, Skill,
    TemporaryDefenseStatus, Unit, battle_state_rollback,
)
from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.cat_taunt import (
    RequiredAttackStatus, replace_required_attack_status,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


def _resolve_boxer_opening_attack(battle: Battle, actor: HeroUnit, action: QueuedAction) -> None:
    status = actor.get_status("擂台嘲讽")
    if (not isinstance(status, BoxerTauntStatus)
            or status.required_attack_target_id != action.payload["taunt_source"]
            or status.requirement_satisfied):
        return
    status.requirement_active = True
    try:
        payload = status.opening_attack_payload(battle, actor)
        if payload is not None:
            battle.start_action_or_chain(payload)
    finally:
        status.requirement_active = False
        status.requirement_satisfied = True


class BoxerTauntStatus(RequiredAttackStatus):
    def __init__(self, boxer_unit_id: str) -> None:
        super().__init__(
            "擂台嘲讽",
            "下个本人轮开始时，若可直接普攻反击拳手，自动攻击一次并消耗攻击次数。",
            boxer_unit_id,
        )

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.requirement_active = False
        self.opening_pending = not self.requirement_satisfied

    def queue_turn_opening_action(self, battle: Battle) -> None:
        if not getattr(self, "opening_pending", False) or self.owner is None:
            return
        self.opening_pending = False
        battle.queue_skill_effect_action(
            actor=self.owner, display_name=self.name, effect_code="boxer_opening_attack",
            include_cell_units=False, hostile=False, payload={"taunt_source": self.required_attack_target_id},
            effect_resolver=_resolve_boxer_opening_attack,
        )

    def opening_attack_payload(self, battle: Battle, actor: HeroUnit) -> dict[str, Any] | None:
        if (not self.forces_attack_target(battle) or not actor.can_take_turn_actions(battle) or actor.cannot_attack
                or actor.attacks_used >= actor.attack_actions_per_turn()):
            return None
        from wujiang.tactical.rooms.ai import attack_payloads_for_action

        def reaches_required(payload: dict[str, Any]) -> bool:
            try:
                return self.required_attack_target_id in battle.build_queued_action(payload).target_unit_ids
            except ActionError:
                return False

        with isolated_ids(), battle_state_rollback(battle, ai_probe=False), battle.suppress_logs():
            for spec in battle.basic_attack_action_specs(actor):
                variant = spec.get("attack_payload") or {}
                if variant.get("attack_variant") == "allied_heal":
                    continue
                preview = battle.basic_attack_preview_for_payload(actor, variant)
                action = {"kind": "attack", "attack_payload": variant, "preview": preview}
                for candidate in attack_payloads_for_action(battle, actor, action):
                    if reaches_required(candidate):
                        return candidate
        return None


class BoxerAttackPolicy(HeroAIPolicy):
    def single_target_attack_bonus(self, battle: Battle, actor: HeroUnit, target: HeroUnit,
                                   payload: dict[str, Any], expected_damage: float) -> float:
        if expected_damage <= 0:
            return 0.0
        healing = 0.0 if actor.cannot_heal else min(0.25, max(0.0, actor.max_health - actor.current_hp))
        finishing = 30.0 if expected_damage + 1e-9 >= target.current_hp else 0.0
        return healing * 100.0 + finishing

    def skill_score_bonus(self, battle: Battle, actor: HeroUnit, action: dict[str, Any],
                          payload: dict[str, Any], score: float) -> float:
        if payload.get("skill_code") != "pierce":
            return 0.0
        skill = actor.get_skill("pierce")
        return -18.0 * skill.mana_cost_for_payload(battle, actor, payload)


class RingTauntSkill(Skill):
    ai_payload_value_owned = True

    def directly_damages_on_use(self) -> bool:
        return False

    @staticmethod
    def _target_value(battle: Battle, actor: Unit, target: Unit) -> float:
        if (target is actor or target.magic_immunity or target.direct_effects_blocked()
                or target.skill_non_damage_effects_blocked()):
            return 0.0
        friendly = target.player_id == actor.player_id
        sign = -1.0 if friendly else 1.0
        shields = target.total_shields()
        score = sign * 18.0 if shields else 0.0
        if shields and any(component.ignores_incoming_piercing for component in target.iter_components()):
            return score
        if target.dodge_charges:
            return score + sign * 18.0
        if target.is_clone:
            return score + sign * 42.0
        if any(isinstance(status, RequiredAttackStatus) and status.required_attack_target_id == actor.unit_id
               and not status.requirement_satisfied for status in target.statuses):
            return score
        if target.attack_actions_per_turn() <= 0 or not battle.attack_target_allowed(target, actor)[0]:
            return score

        # Only the later forced basic attack and an eligible counter can deal damage.
        damage = battle.damage_rule.calculate_damage
        incoming = 0.0 if actor.total_shields() or actor.physical_immunity else damage(
            target.stat("attack"), actor.stat("defense"))
        if friendly:
            return score - 52.0 - incoming * 55.0
        counter = 0.0
        if (shields <= 1 and not target.physical_immunity
                and ("counter" in actor.skill_map() or "boxer_block_counter" in actor.skill_map())
                and battle.attack_target_allowed(actor, target)[0]):
            counter = damage(actor.stat("attack"), target.stat("defense"))
        return score + 52.0 + min(counter, target.current_hp) * 70.0 - incoming * 45.0

    def ai_hostile_target_impact(self, battle, actor, payload, target) -> bool:
        return self._target_value(battle, actor, target) != 0.0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return sum(self._target_value(battle, actor, unit)
                   for unit in self.get_target_units_for_payload(battle, actor, payload))

    def ai_taunt_control_score(self, battle, actor, payload, targets, services, profile) -> float:
        score = sum(self._target_value(battle, actor, unit) for unit in targets)
        return score + profile.aggressive_bonus if score > 0 else -20.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.taunt_control_score(context)

    excludes_caster_from_effect = True

    def __init__(self) -> None:
        super().__init__(
            "ring_taunt",
            "擂台嘲讽",
            "每本人回合一次。周围一圈，破魔，没有伤害。命中的敌我单位在下个本人回合开始时，若能直接普攻拳手，自动攻击一次并消耗一次攻击。",
            max_uses_per_turn=1,
            target_mode="self",
        )

    def affected_cells(self, battle: Battle, actor: HeroUnit) -> list[Position]:
        body = set(battle.unit_cells(actor))
        return [cell for cell in square_around_cells(battle, body, radius=1) if cell not in body]

    def affected_units(self, battle: Battle, actor: HeroUnit) -> list[HeroUnit]:
        return battle.effect_units_at_cells(self.affected_cells(battle, actor), ignore=actor)  # type: ignore[return-value]

    def chosen_cells(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "declared_area_cells") or self.affected_cells(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_area_cells": positions_to_dict(self.affected_cells(battle, actor)),
                "ring_taunt_targets": [unit.unit_id for unit in self.affected_units(battle, actor)]}

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.direct_effects_blocked():
                continue
            recipient = piercing_nondamage_recipient(
                battle, actor, target, action_name=self.name, code=self.code,
                defend_all_targets=True, ignore_targeting_restrictions=True,
            )
            if recipient is None:
                continue
            status = BoxerTauntStatus(actor.unit_id)
            status.is_skill_effect = True
            replace_required_attack_status(battle, recipient, status)
            if status in recipient.statuses:
                battle.record_skill_effect(recipient)
                battle.log(f"{recipient.name} 被 {actor.name} 的【擂台嘲讽】锁定。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = self.affected_units(battle, actor)
        cells = self.affected_cells(battle, actor)
        return {
            "cells": positions_to_dict(cells),
            "target_unit_ids": [unit.unit_id for unit in targets],
            "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
            "requires_target": False,
        }

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        targets = battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)
        declared = payload.get("ring_taunt_targets")
        if declared is None:
            return targets
        original = set(declared)
        return [target for target in targets if target.unit_id in original]

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def ignores_shield_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return True


class BoxerBlockCounterSkill(Skill):
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__(
            "boxer_block_counter",
            "同时格挡反击",
            "被动技能：受到敌方速度1动作影响时，守+1并立即对范围内来源反击。",
            timing="passive",
            target_mode="self",
        )

    def ai_reaction_score(self, context: AIReactionScoreContext) -> float:
        battle, actor = context.battle, context.actor
        attacker = battle.get_unit(context.queued_action.actor_id)
        threat = context.threat(context.proxy_target())
        expected = context.damage(attacker, battle.basic_attack_preview_power(actor))
        prevention = context.temporary_defense_prevention()
        missing_hp = max(0.0, actor.max_health - actor.current_hp)
        lifesteal_value = min(0.25, missing_hp) * 100.0 if expected > 0 else 0.0
        score = threat + prevention + expected * 95.0 + lifesteal_value + 36.0
        if expected >= attacker.current_hp - 1e-9:
            score += 90.0
        score -= context.retaliation_penalty([attacker])
        return score

    def can_react_to(self, battle: Battle, actor: HeroUnit, queued_action: Any) -> tuple[bool, str]:
        if actor.innate_traits_suppressed():
            return False, "原生格挡反击特性已被封锁。"
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if queued_action.source_player_id == actor.player_id or queued_action.speed >= 2:
            return False, "只能连锁敌方速度 1 动作。"
        source = battle.units.get(queued_action.actor_id)
        if source is None or not battle.attack_target_allowed(actor, source)[0]:
            return False, "来源不在反击范围内。"
        return True, ""

    def react(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any], queued_action: Any) -> None:
        source = battle.units.get(queued_action.actor_id)
        if source is None:
            return
        actor.add_status(
            TemporaryDefenseStatus(
                "同时格挡反击",
                defense_delta=1,
                description="本次连锁伤害结算时守 +1。",
                expire_with_chain=True,
            )
        )
        if battle.attack_target_allowed(actor, source)[0]:
            battle.resolve_attack_damage(actor, source, action_name=self.name, tags={"counter", self.code})
        battle.log(f"{actor.name} 同时格挡并反击 {source.name}。")

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        raise ActionError("同时格挡反击只能通过连锁使用。")

    def reaction_preview(self, battle: Battle, actor: HeroUnit, queued_action: Any) -> dict[str, Any]:
        source = battle.units.get(queued_action.actor_id)
        return {
            "cells": positions_to_dict(battle.unit_cells(source)) if source is not None else [],
            "target_unit_ids": [source.unit_id] if source is not None else [],
            "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
            "requires_target": False,
        }


